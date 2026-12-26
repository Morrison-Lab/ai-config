#!/usr/bin/env python3
"""Weekly audit: would each guard still catch the mistake it was written for?

Hooks and pull request checks fail quietly: a pattern is narrowed, a workflow
stops calling the check, a repository never called it (ai-config#7498). This
audit looks from outside, in three parts:

* Replay: run the shared gha check named in each row of
  memories/past-mistakes.csv on the commits that held the mistake. The check
  must report it again, in a line that holds the row's `expect` text.
* Last week: run the same checks on what reached each repository's default
  branch in the last days, with that repository's own settings. A finding got
  past every guard.
* Reach: list the repositories whose workflows do not call gha's
  content-checks, so none of these checks runs on their pull requests.

It reads public repositories only: the report is public, and the built-in
token sees no others. Private repositories have the pull request check alone.

The report goes to stdout. Exit status: 0 for nothing to report, 1 when there
is something, 2 when a part could not be read, which is never a pass.
"""
import argparse
import csv
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ORG = "Morrison-Lab"
MISTAKES = Path(__file__).resolve().parent.parent / "memories" / "past-mistakes.csv"
FINDING_RX = re.compile(r"^::(?:error|warning)\b")
PLACE_RX = re.compile(r"title=([^,:]+).*?file=([^,:]+),line=(\d+)")
CALLER_RX = re.compile(r"Morrison-Lab/gha/(?:\.github/workflows/)?content-checks(?:\.ya?ml)?@", re.I)
N_WORKERS = 4
N_PLACES = 3  # how many findings a report line names


class AuditError(Exception):
    """A part of the audit could not be read, so it has no verdict."""


def run(command, where=None):
    """Runs a command and returns its output, or raises AuditError."""
    done = subprocess.run(
        command, cwd=where, capture_output=True, encoding="utf-8", errors="replace"
    )
    if done.returncode != 0:
        raise AuditError(f"`{' '.join(map(str, command[:4]))}` failed: {done.stderr.strip()[-300:]}")
    return done.stdout


def git(where, *args):
    """Runs git in `where`."""
    return run(["git", "-C", str(where), *args])


def public_repos():
    """The organization's public repositories that are neither archived nor forks."""
    pages = json.loads(run([
        "gh", "api", "--paginate", "--slurp", f"orgs/{ORG}/repos?type=public&per_page=100"
    ]))
    names = [
        repo["name"] for page in pages for repo in page
        if not (repo["archived"] or repo["fork"] or repo["private"])
    ]
    if not names:
        raise AuditError("GitHub listed no public repository")
    return sorted(names)


def clone(name, folder, source):
    """Clones a repository without its file contents, which git fetches as needed."""
    where = Path(folder) / name
    if not where.exists():
        run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", f"{source}/{name}", str(where)])
    return where


def findings(gha, where, commit, base, checks, own_settings):
    """The finding lines that gha's checks print for `base`..`commit`.

    Raises:
      AuditError: the runner did not finish, which prints no summary line.
    """
    git(where, "checkout", "-q", "--force", commit)
    command = [sys.executable, str(Path(gha) / "content-checks" / "run-content-checks.py"), "--base-ref", base]
    if not own_settings:
        command += ["--config", str(Path(where) / "no-such-config.yml")]
    for check in checks:
        command += ["--only", check]
    done = subprocess.run(command, cwd=where, capture_output=True, encoding="utf-8", errors="replace")
    if done.returncode not in (0, 1) or "check(s) to run" not in done.stdout:
        raise AuditError(f"gha's checks did not run: {(done.stdout + done.stderr).strip()[-300:]}")
    return [
        line for line in done.stdout.splitlines()
        if FINDING_RX.match(line) and "title=content-checks::" not in line
    ]


def fetch_commits(where, row):
    """Fetches a row's commits, which a squash merge leaves on no branch."""
    for ref in (row["base"], row["commit"]):
        git(where, "fetch", "-q", "--filter=blob:none", "origin", ref)


def replay(gha, row, folder, source):
    """Why the row's mistake would get through today, or None when it is caught."""
    where = clone(row["repo"], folder, source)
    fetch_commits(where, row)
    found = findings(gha, where, row["commit"], row["base"], [row["check"]], own_settings=False)
    if any(row["expect"] in line for line in found):
        return None
    return f"{row['mistake']}: `{row['check']}` no longer reports {row['repo']}@{row['commit'][:8]}"


def last_week(gha, name, checks, days, folder, source):
    """(findings on the default branch from the last `days` days, whether pull requests run content-checks)."""
    where = clone(name, folder, source)
    head = git(where, "rev-parse", "origin/HEAD").strip()
    git(where, "checkout", "-q", "--force", head)
    workflows = Path(where) / ".github" / "workflows"
    called = any(CALLER_RX.search(path.read_text(encoding="utf-8")) for path in workflows.glob("*.y*ml"))
    base = git(where, "rev-list", "-1", "--first-parent", f"--before={days} days ago", head).strip()
    if base in ("", head):
        return [], called
    return findings(gha, where, head, base, checks, own_settings=True), called


def read_mistakes(path):
    """The rows of past mistakes."""
    with open(path, encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise AuditError(f"{path} lists no mistake")
    return rows


def attempt(job):
    """(result, None), or (None, why) when the audit could not read something."""
    try:
        return job(), None
    except (AuditError, OSError, ValueError) as err:
        return None, str(err)


def section(title, lines):
    """A titled bullet list, or nothing for no lines."""
    return [f"## {title}", "", *[f"- {line}" for line in lines], ""] if lines else []


def grouped(name, lines):
    """One report line per check for a repository: how many findings, and the first few places."""
    places = {}
    for line in lines:
        found = PLACE_RX.search(line)
        check, place = (found[1], f"{found[2]}:{found[3]}") if found else ("a check", line[:200])
        places.setdefault(check, []).append(place)
    return [
        f"{name}: {len(at)} from `{check}`, at " + ", ".join(f"`{place}`" for place in at[:N_PLACES])
        + (", ..." if len(at) > N_PLACES else "")
        for check, at in sorted(places.items())
    ]


def audit(gha, rows, repos, days, folder, source):
    """(report lines, whether anything was found, what could not be read)."""
    unread, missed, got_past, no_caller = [], [], [], []
    for row in rows:
        reason, why = attempt(lambda row=row: replay(gha, row, folder, source))
        if why:
            unread.append(f"replay of {row['repo']}@{row['commit'][:8]}: {why}")
        elif reason:
            missed.append(reason)
    checks = sorted({row["check"] for row in rows})
    with ThreadPoolExecutor(N_WORKERS) as pool:
        results = pool.map(
            lambda name: attempt(lambda: last_week(gha, name, checks, days, folder, source)), repos
        )
        for name, (result, why) in zip(repos, results):
            if why:
                unread.append(f"{name}: {why}")
                continue
            found, called = result
            got_past += grouped(name, found)
            if not called:
                no_caller.append(name)
    report = [
        *section("Past mistakes that would get through today", missed),
        *section(f"Found on default branches, from the last {days} days", got_past),
        *section("Repositories whose pull requests run none of these checks", no_caller),
        *section("Not read", unread),
        f"Replayed {len(rows)} past mistakes and read {len(repos)} public repositories. "
        "Private repositories are not covered here.",
    ]
    return report, bool(missed or got_past or no_caller), unread


def main():
    """Run the audit and print its report."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gha", required=True, help="a checkout of Morrison-Lab/gha at v3")
    parser.add_argument("--days", type=int, default=8, help="how far back to look on default branches")
    parser.add_argument("--mistakes", type=Path, default=MISTAKES)
    parser.add_argument("--repos", nargs="*", help="repositories to read, instead of every public one")
    parser.add_argument("--source", default=f"https://github.com/{ORG}", help="where the repositories are cloned from")
    args = parser.parse_args()
    try:
        rows = read_mistakes(args.mistakes)
        repos = public_repos() if args.repos is None else args.repos
    except (AuditError, OSError, ValueError) as err:
        print(f"::error::{err}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as folder:
        report, found, unread = audit(args.gha, rows, repos, args.days, folder, args.source)
    print("\n".join(report))
    return 2 if unread else int(found)


if __name__ == "__main__":
    sys.exit(main())
