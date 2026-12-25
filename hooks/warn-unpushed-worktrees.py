#!/usr/bin/env python3
"""SessionStart: name old worktrees that hold commits on no remote (ai-config#5902).

Five commits of finished work sat for nine days in a locked, abandoned agent
worktree and were found by accident. `no-unshipped-commit.py` reads only the
session's own checkout, and the cleanup skills skip locked worktrees.

It lists worktrees of the session's repository whose newest unpushed commit is
at least MIN_AGE_DAYS old, except the one the session is in. Younger work is
more often another session still running. The finder, and what counts as
unpushed, are in scripts/lib/unpushed_worktrees.py.

Why not deny: #5902 asks for a report, and SessionStart has nothing to refuse.
It stays silent outside a git repository or when git fails or is slow;
`scripts/check-unpushed-worktrees.py` reports those errors.
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                                "scripts", "lib"))
from unpushed_worktrees import describe, find_unpushed, must  # noqa: E402

MIN_AGE_DAYS = 2
SHOWN = 5
GIT_TIMEOUT = 3


def message(cwd):
    here = os.path.realpath(must(cwd, "rev-parse", "--show-toplevel", timeout=GIT_TIMEOUT))
    _, rows = find_unpushed(cwd, MIN_AGE_DAYS, timeout=GIT_TIMEOUT)
    rows = [row for row in rows if os.path.realpath(row["path"]) != here]
    if not rows:
        return None
    lines = [f"- {describe(row)}" for row in rows[:SHOWN]]
    if len(rows) > SHOWN:
        lines.append(f"- and {len(rows) - SHOWN} more")
    return "\n".join([
        "UNPUSHED WORK IN OLD WORKTREES (ai-config#5902), as of this clone's last fetch:",
        *lines,
        "This work exists only on this machine. Tell the user once, and read the commits "
        "before pushing them. Do not remove or unlock a worktree without the user's word. "
        "The full list: scripts/check-unpushed-worktrees.py in ai-config.",
    ])


def main():
    try:
        payload = json.load(sys.stdin)
        cwd = payload.get("cwd") or os.getcwd()
        text = message(cwd)
    except (OSError, RuntimeError, ValueError, AttributeError, subprocess.SubprocessError):
        return 0
    if text:
        json.dump({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                          "additionalContext": text}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
