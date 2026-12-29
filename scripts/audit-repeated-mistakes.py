#!/usr/bin/env python3
"""Weekly audit: would each guard still catch the mistake it was written for?

Hooks and pull request checks fail quietly: a pattern is narrowed, a workflow
stops calling the check, a repository never called it (ai-config#7498). This
audit looks from outside, in three parts:

* Replay: run the shared gha check named in each row of
  memories/past-mistakes.csv on the commits that held the mistake. The check
  must report it again: in the row's `file`, with a message that holds `says`.
* Last week: run the checks that the registry names on what reached each
  repository's default branch in the last days, with that repository's own
  settings, or a check's defaults where the settings turn it off.
* Reach: list the repositories where no pull request workflow calls gha's
  content-checks, the bundle that brings each new check to a repository, and
  those whose Claude review does not start when a pull request opens, so that
  a new pull request waits for a review that never comes (ai-config#6509).

It reads public repositories only: the report is public, and the built-in
token sees no others. Private repositories have the pull request check alone.

The report goes to stdout. Exit status: 0 for nothing to report, 1 when there
is something, 2 when a part could not be read, which is never a pass, and 3 when
a past mistake would get through today, which a pull request here must not merge with.
"""
import argparse
import csv
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ORG = "Morrison-Lab"
MISTAKES = Path(__file__).resolve().parent.parent / "memories" / "past-mistakes.csv"
COLUMNS = ("date", "mistake", "repo", "base", "commit", "check", "file", "says")
FINDING_RX = re.compile(r"^::(?:error|warning)\b")
PLACE_RX = re.compile(r"title=([^,:]+).*?file=([^,:]+),line=(\d+)")
CALLER_RX = re.compile(
    r"^\s*(?:-\s+)?uses:\s*[\"']?Morrison-Lab/gha/(?:\.github/workflows/)?content-checks(?:\.ya?ml)?@", re.I | re.M
)
PULL_REQUEST_RX = re.compile(r"^\s*(?:-\s+)?pull_request\b|^on:[^#\n]*\bpull_request\b", re.M)
REVIEW_RX = re.compile(
    r"^\s*uses:\s*[\"']?Morrison-Lab/gha/\.github/workflows/claude-code-review\.ya?ml@", re.I | re.M
)
# Repositories that need no caller, each with the reason.
NO_CALLER = {"gha": "its self-tests run every check on its own pull requests"}
MAX_REPORT = 60_000  # GitHub refuses an issue body over 65,536 characters
# Checks that read the shared math macros, which each site holds as a submodule.
NEEDS_MACROS = {"check-macro-expansions"}
MACROS_URL_RX = re.compile(r"^submodule\.(.+)\.url=\S*/macros(?:\.git)?/?$", re.M)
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


def checkout_macros(where):
    """Checks out the shared macros submodule, and returns whether the site has one."""
    if not (Path(where) / ".gitmodules").exists():
        return False
    found = MACROS_URL_RX.search(git(where, "config", "-f", ".gitmodules", "--list"))
    if not found:
        return False
    path = git(where, "config", "-f", ".gitmodules", f"submodule.{found[1]}.path").strip()
    git(where, "submodule", "--quiet", "update", "--init", "--force", "--", path)
    # The check looks in latex-macros unless a site's settings say otherwise, and
    # a site that turned the check off has no such setting.
    usual = Path(where) / "latex-macros"
    if not usual.exists():
        usual.symlink_to(path)
    return True


def findings(gha, where, commit, base, check, own_settings):
    """The finding lines that one of gha's checks prints for `base`..`commit`.

    A finding names a file. A check that could not look prints an annotation
    without one, and a check that crashed fails with no finding at all.
    Settings that turn the check off are ignored: it runs at its defaults.
    A check of the shared macros finds nothing in a site that has no macros.

    Raises:
      AuditError: the runner or the check did not do its work.
    """
    git(where, "checkout", "-q", "--force", commit)
    if check in NEEDS_MACROS and not checkout_macros(where):
        return []
    command = [
        sys.executable, str(Path(gha) / "content-checks" / "run-content-checks.py"),
        "--base-ref", base, "--only", check,
    ]
    if not own_settings:
        command += ["--config", str(Path(where) / "no-such-config.yml")]
    # The checks read other repositories' files, so they get no token; without
    # GITHUB_STEP_SUMMARY they add no tables of their own to the job summary.
    env = {k: v for k, v in os.environ.items() if k != "GH_TOKEN" and not k.startswith("GITHUB_")}
    done = subprocess.run(
        command, cwd=where, capture_output=True, encoding="utf-8", errors="replace", env=env
    )
    said = (done.stdout + done.stderr).strip()[-300:]
    if done.returncode not in (0, 1) or "check(s) to run" not in done.stdout:
        raise AuditError(f"{check} did not run: {said}")
    if own_settings and "turned off by the config" in done.stdout:
        return findings(gha, where, commit, base, check, own_settings=False)
    lines = [
        line for line in done.stdout.splitlines()
        if FINDING_RX.match(line) and "title=content-checks::" not in line
    ]
    if done.returncode == 1 and not lines:
        raise AuditError(f"{check} failed with no finding: {said}")
    if "Traceback (most recent call last)" in done.stderr:
        raise AuditError(f"{check} crashed: {said}")
    for line in lines:
        if not PLACE_RX.search(line):
            raise AuditError(f"{check} could not look: {line[:200]}")
    return lines


def fetch_commits(where, row):
    """Fetches a row's commits, which a squash merge leaves on no branch."""
    for ref in (row["base"], row["commit"]):
        git(where, "fetch", "-q", "--filter=blob:none", "origin", ref)


def replay(gha, row, folder, source):
    """Why the row's mistake would get through today, or None when it is caught."""
    where = clone(row["repo"], folder, source)
    fetch_commits(where, row)
    found = findings(gha, where, row["commit"], row["base"], row["check"], own_settings=False)
    if any(PLACE_RX.search(line)[2] == row["file"] and row["says"] in line for line in found):
        return None
    return f"{quoted(row['mistake'])}: `{row['check']}` no longer reports {row['repo']}@{row['commit'][:8]}"


def names(value):
    """The names in a YAML value that may be a single name or a list of them.

    Raises:
      AuditError: it is neither.
    """
    listed = value if isinstance(value, list) else [value]
    if not all(isinstance(name, str) for name in listed):
        raise AuditError(f"a workflow has {value!r} where a list of names belongs")
    return listed


def starts_on_new_prs(text):
    """Whether a workflow's `pull_request` trigger covers `opened`, as it does by default.

    Raises:
      AuditError: the workflow is not readable YAML, or its triggers have the wrong shape.
    """
    try:
        workflow = yaml.safe_load(text)
    except yaml.YAMLError as err:
        raise AuditError(f"a workflow is not readable YAML: {err}") from err
    if not isinstance(workflow, dict):
        raise AuditError("a workflow is not a YAML mapping")
    triggers = workflow.get("on", workflow.get(True))  # YAML 1.1 reads a bare `on` as true
    if not isinstance(triggers, dict):  # `on: pull_request` or a list of events
        return "pull_request" in names(triggers)
    if "pull_request" not in triggers:
        return False
    settings = {} if triggers["pull_request"] is None else triggers["pull_request"]
    if not isinstance(settings, dict):
        raise AuditError("a workflow's `pull_request` trigger is not a YAML mapping")
    return "opened" in names(settings.get("types", "opened"))


def misses_new_prs(texts):
    """Whether workflows call gha's Claude review, and none of them on a new pull request."""
    callers = [text for text in texts if REVIEW_RX.search(text)]
    return bool(callers) and not any(starts_on_new_prs(text) for text in callers)


def last_week(gha, name, checks, days, folder, source):
    """What the last `days` days brought to a repository's default branch.

    Returns:
      (finding lines, why each unread check was not read, whether a pull
      request workflow calls content-checks, whether the Claude review misses
      new pull requests, whether the repository has a single commit, so that
      there is no change to read).
    """
    where = clone(name, folder, source)
    head = git(where, "rev-parse", "origin/HEAD").strip()
    git(where, "checkout", "-q", "--force", head)
    workflows = Path(where) / ".github" / "workflows"
    texts = [path.read_text(encoding="utf-8") for path in workflows.glob("*.y*ml")]
    called = any(CALLER_RX.search(text) and PULL_REQUEST_RX.search(text) for text in texts)
    base = git(where, "rev-list", "-1", "--first-parent", f"--before={days} days ago", head).strip()
    young = not base
    if young:  # younger than `days`: compare with its first commit
        base = git(where, "rev-list", "--first-parent", "--reverse", head).split()[0]
    lines, unread = [], []
    for check in checks if base != head else []:
        found, why = attempt(lambda check=check: findings(gha, where, head, base, check, own_settings=True))
        lines += found or []
        unread += [why] if why else []
    return lines, unread, called, misses_new_prs(texts), young and base == head


def read_mistakes(path):
    """The rows of past mistakes."""
    with open(path, encoding="utf-8", newline="") as handle:
        try:
            rows = list(csv.DictReader(handle, strict=True))
        except csv.Error as err:
            raise AuditError(f"{path} is not a readable CSV file: {err}") from err
    if not rows:
        raise AuditError(f"{path} lists no mistake")
    for number, row in enumerate(rows, start=2):
        empty = [column for column in COLUMNS if not (row.get(column) or "").strip()]
        if empty:
            raise AuditError(f"{path} line {number} has no {', '.join(empty)}")
        if None in row:
            raise AuditError(f"{path} line {number} has too many cells: quote a cell that holds a comma")
    return rows


def attempt(job):
    """(result, None), or (None, why) when the audit could not read something."""
    try:
        return job(), None
    except (AuditError, OSError, ValueError, LookupError) as err:
        return None, str(err)


def quoted(text):
    """Text of unknown content as one line of Markdown code, so that it cannot mention or format."""
    return "`" + " ".join(text.replace("`", "'").split()) + "`"


def section(title, lines):
    """A titled bullet list, or nothing for no lines."""
    return [f"## {title}", "", *[f"- {line}" for line in lines], ""] if lines else []


def grouped(name, lines):
    """One report line per check for a repository: how many findings, and the first few places."""
    places = {}
    for line in lines:
        check, file, number = PLACE_RX.search(line).groups()
        places.setdefault(check, []).append(f"{file}:{number}")
    return [
        f"{name}: {len(at)} from `{check}`, at " + ", ".join(quoted(place) for place in at[:N_PLACES])
        + (", ..." if len(at) > N_PLACES else "")
        for check, at in sorted(places.items())
    ]


def audit(gha, rows, repos, days, folder, source):
    """(report lines, what could not be read, exit status)."""
    unread, missed, got_past, no_caller, no_review, one_commit = [], [], [], [], [], []
    for row in rows:
        reason, why = attempt(lambda row=row: replay(gha, row, folder, source))
        if why:
            unread.append(f"replay of {row['repo']}@{row['commit'][:8]}: {quoted(why)}")
        elif reason:
            missed.append(reason)
    checks = sorted({row["check"] for row in rows})
    with ThreadPoolExecutor(N_WORKERS) as pool:
        results = pool.map(
            lambda name: attempt(lambda: last_week(gha, name, checks, days, folder, source)), repos
        )
        for name, (result, why) in zip(repos, results):
            if why:
                unread.append(f"{name}: {quoted(why)}")
                continue
            found, whys, called, late_review, single = result
            unread += [f"{name}: {quoted(why)}" for why in whys]
            got_past += grouped(name, found)
            if not called and name not in NO_CALLER:
                no_caller.append(name)
            if late_review:
                no_review.append(name)
            if single:
                one_commit.append(name)
    report = [
        *section("Not read", unread),
        *section("Past mistakes that would get through today", missed),
        *section(f"Reported by these checks on default branches, from the last {days} days", got_past),
        *section("Repositories where no pull request workflow calls content-checks", no_caller),
        *section("Repositories whose Claude review does not start when a pull request opens", no_review),
        *section("Repositories with a single commit, whose files no check here has read", one_commit),
        f"Replayed {len(rows)} past mistakes and read {len(repos)} public repositories. "
        "Private repositories are not covered here.",
    ]
    if unread:
        status = 2
    elif missed:
        status = 3
    else:
        status = int(bool(got_past or no_caller or no_review or one_commit))
    return report, unread, status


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
    except (AuditError, OSError, ValueError, LookupError) as err:
        print(f"::error::{err}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as folder:
        report, _, status = audit(args.gha, rows, repos, args.days, folder, args.source)
    text = "\n".join(report)
    print(text if len(text) <= MAX_REPORT else text[:MAX_REPORT] + "\n\nCut short here.")
    return status


if __name__ == "__main__":
    sys.exit(main())
