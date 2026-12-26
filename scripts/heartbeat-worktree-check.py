#!/usr/bin/env python3
"""List agent worktrees with a commit newer than the agent's last report (ai-config#4974).

A dispatched agent can commit, end its turn "waiting" on its own background
work, and never report. An orchestrator that looks only for reports then sees
nothing, and the work sits idle. Run this on every heartbeat, with one
argument for each worktree still in flight:

    python3 scripts/heartbeat-worktree-check.py \\
        /path/to/wt1=2026-11-04T17:00:00-08:00 /path/to/wt2=never

The time is when the agent's last report arrived, with its UTC offset, or
`never`. With `never`, every commit since the branch left origin's default
branch counts as unreported. A commit's time is when it was committed, so a
rebase after the report makes old work look new; read the listed commits.

Exit 0 when no worktree has unreported commits, 1 when one does, 2 when a
worktree or a time cannot be read.
"""
import argparse
import subprocess
import sys
from datetime import datetime


def git(worktree, *args):
    """The output of a git command in WORKTREE; RuntimeError when git fails."""
    done = subprocess.run(["git", "-C", worktree, *args], capture_output=True,
                          encoding="utf-8", errors="replace", check=False)
    if done.returncode:
        raise RuntimeError(f"{worktree}: {done.stderr.strip()}")
    return done.stdout


def parse_item(item):
    """Split `WORKTREE=TIME`; TIME becomes epoch seconds, or None for `never`."""
    worktree, sep, when = item.rpartition("=")
    if not sep or not worktree:
        raise ValueError(f"{item!r} is not WORKTREE=TIME")
    if when == "never":
        return worktree, None
    moment = datetime.fromisoformat(when.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError(f"{when!r} has no UTC offset, such as -08:00 or Z")
    return worktree, moment.timestamp()


def default_branch(worktree):
    """Origin's default branch as this clone knows it, or None."""
    for ref in ("origin/HEAD", "origin/main", "origin/master"):
        try:
            git(worktree, "rev-parse", "--verify", "--quiet", ref)
        except RuntimeError:
            continue
        return ref
    return None


def unreported(worktree, since):
    """`<sha> <time> <subject>` for each commit the last report cannot cover."""
    git(worktree, "rev-parse", "--git-dir")
    base = default_branch(worktree)
    if since is None and base is None:
        raise RuntimeError(f"{worktree}: no origin default branch to compare with, so give a time")
    rows = git(worktree, "log", "--format=%ct%x09%h %cI %s", "HEAD",
               *(["--not", base] if base else [])).splitlines()
    split = [row.split("\t", 1) for row in rows]
    return [text for stamp, text in split if since is None or int(stamp) > since]


def main(argv=None):
    """Print each worktree with unreported commits."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("items", nargs="+", metavar="WORKTREE=TIME")
    found = 0
    items = parser.parse_args(argv).items
    try:
        for worktree, since in map(parse_item, items):
            commits = unreported(worktree, since)
            if commits:
                found += 1
                print(f"{worktree}: {len(commits)} commit(s) newer than the last report")
                print("\n".join(f"  {line}" for line in commits))
    except (RuntimeError, ValueError, OSError) as err:
        print(f"heartbeat-worktree-check: {err}", file=sys.stderr)
        return 2
    print(f"{found} of {len(items)} worktree(s) hold work no report covers")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
