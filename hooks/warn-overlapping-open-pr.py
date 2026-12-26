#!/usr/bin/env python3
"""PreToolUse: name an open PR that changes mostly the same files as the new one.

Two project threads made the same change twice in one hour on 2026-12-25
(ai-config#7416 and #7422, ai-config#7439), and a thread and its Remote Control
session did it twice on 2026-12-24 (#7248). Neither second agent had listed the
open PRs.

On a call that opens a PR, this compares the branch with its base on GitHub,
and warns when an open PR of the same repository shares at least SHARE of the
files that either one changes. The share is the count of files both change
over the count that either changes.

Measured 2026-12-26 on the last 300 PRs of each repository, over the pairs open
at the same time, at SHARE = 0.6:

* ai-config: 4 pairs, 3 of them the duplicates above and 1 PR that replaced
  another. The nearest other pair had 0.42, a third copy of #7416.
* lds: 10 pairs, 5 of them different edits of one page.
* psw: at least 13 pairs, nearly all different rules added to the same pages.

Why not deny: in the psw count above (ai-config#7439), almost every hit is two
different changes, and only a reader can tell. The note names the other PR and
its title, so reading it costs one look.

Quiet when the PR's body already names the other PR, as a stacked PR's does.
Not seen: a PR opened through curl, a branch on a fork, and a second PR in a
repository with more than MAX_OPEN open ones. Fails open on any trouble, and
prints the reason to stderr.

Writer rule: shared/workflow/pr-on-claim.md.
"""
import concurrent.futures
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
MESSAGE = os.path.join(ROOT, "hooks", "messages", "warn-overlapping-open-pr.md")
sys.path.insert(0, os.path.join(ROOT, "scripts", "lib"))

SHARE = 0.6
MAX_OPEN = 40
ORIGIN = re.compile(r"[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$")


def run(cwd, *argv):
    """A command's output; raises when it fails."""
    done = subprocess.run(argv, cwd=cwd, capture_output=True, encoding="utf-8",
                          errors="replace", timeout=10)
    if done.returncode != 0:
        raise RuntimeError(f"{' '.join(argv[:3])}: {done.stderr.strip()[:200]}")
    return done.stdout


def get(cwd, path):
    return json.loads(run(cwd, "gh", "api", path))


def share(ours, theirs):
    """Files both change over files either changes."""
    return len(ours & theirs) / len(ours | theirs) if ours and theirs else 0.0


def names(body, number):
    """Whether the PR's own text already points at PR `number`."""
    return re.search(rf"(?:#|/pull/){number}(?!\d)", body) is not None


def overlapping(cwd, repo, base, head, body):
    """[(share, number, title)] of the open PRs that change mostly the same files."""
    base = base or get(cwd, f"repos/{repo}")["default_branch"]
    ours = {f["filename"] for f in get(cwd, f"repos/{repo}/compare/{base}...{head}").get("files", [])}
    if not ours:
        return []
    others = [p for p in get(cwd, f"repos/{repo}/pulls?state=open&per_page=100")
              if p["head"]["ref"] != head and not names(body, p["number"])]
    if len(others) > MAX_OPEN:
        raise RuntimeError(f"{repo} has {len(others)} open PRs, more than {MAX_OPEN}")

    def files(pull):
        return {f["filename"] for f in get(cwd, f"repos/{repo}/pulls/{pull['number']}/files?per_page=100")}

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        shares = [share(ours, theirs) for theirs in pool.map(files, others)]
    found = [(s, p["number"], p["title"]) for s, p in zip(shares, others) if s >= SHARE]
    return sorted(found, reverse=True)


def opened(payload):
    """(repo, base, head, body, cwd) of the PR a call opens, or None."""
    import pr_create
    from sibling import load_sibling
    calls = pr_create.created_pr_branches(payload.get("tool_name"), payload["tool_input"])
    if not calls:
        return None
    cwd = str(payload.get("cwd") or os.getcwd())
    repo, base, head = calls[0]
    if not repo:
        found = ORIGIN.search(run(cwd, "git", "remote", "get-url", "origin").strip())
        repo = found.group(1) if found else None
    head = head or run(cwd, "git", "branch", "--show-current").strip()
    if not repo or not head or ":" in head and head.split(":")[0].lower() != repo.split("/")[0].lower():
        return None
    bodies = load_sibling(__file__, "warn-github-math-macro.py").bodies_of(payload)
    return repo, base, head.split(":")[-1], "\n".join(bodies or []), cwd


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload.get("tool_input"), dict):
            return 0
        call = opened(payload)
        if not call:
            return 0
        repo, base, head, body, cwd = call
        found = overlapping(cwd, repo, base, head, body)
        if not found:
            return 0
        rows = [f"- https://github.com/{repo}/pull/{number} ({round(100 * s)}% of the files): {title}"
                for s, number, title in found]
        with open(MESSAGE, encoding="utf-8") as fh:
            text = fh.read().strip().replace("{pulls}", "\n".join(rows))
    except Exception as exc:
        print(f"warn-overlapping-open-pr: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text}},
              sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
