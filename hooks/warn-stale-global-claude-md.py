#!/usr/bin/env python3
"""SessionStart: warn when ~/.claude/CLAUDE.md resolves into a stale git checkout.

WHY THIS EXISTS (ai-config#6430)
--------------------------------
A machine set up before the plugin route often symlinks
`~/.claude/CLAUDE.md` to an ai-config checkout's `CLAUDE.md`. Every session on
that machine then loads whatever that checkout has checked out, and nothing
says which version that is.

Measured 2026-12-03 on Ezra's Linux machine: the checkout sat on a feature
branch whose upstream was deleted, 2553 commits behind `origin/main`, from
2026-09-23. Its `CLAUDE.md` was 133,662 bytes and still `@`-imported five
fragments that `main` had stopped importing in c8f4c8c2, so Claude Code
warned at every launch that the instruction files totalled 227.1k characters
against its 150k limit. `main` itself was 89,738 characters.

WHAT IT CHECKS
--------------
It resolves `~/.claude/CLAUDE.md` (following symlinks) and asks git, in the
directory holding the resolved file, for:

- the current branch, against the default branch `origin/HEAD` names (or
  `main` when `origin/HEAD` is unset);
- how many commits `origin/<default>` has that HEAD lacks, from refs already
  on disk. It does not fetch, so the count is a floor: it is as fresh as the
  checkout's last fetch.

It warns when HEAD is not on the default branch, or is behind it, and gives
the fast-forward command. A file that is not inside a git checkout, or a
checkout with no `origin/<default>` ref, is not reported.

WHY A WARNING AND NOT A DENY
----------------------------
SessionStart cannot refuse anything: the instructions are already loaded by
the time it runs, so the only remedy it can offer is to name the fix. It
never blocks and always exits 0.

`AI_CONFIG_CLAUDE_HOME` overrides `~/.claude` for tests.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

GIT_TIMEOUT = 3


def claude_home() -> Path:
    override = os.environ.get("AI_CONFIG_CLAUDE_HOME")
    return Path(override) if override else Path.home() / ".claude"


def git(cwd: Path, *args: str) -> str | None:
    """Run git in `cwd`; return stripped stdout, or None on any failure."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def default_branch(top: Path) -> str:
    ref = git(top, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if ref and ref.startswith("origin/"):
        return ref[len("origin/"):]
    return "main"


def stale_message(claude_md: Path) -> str | None:
    """Return the warning text for `claude_md`, or None when there is nothing to report."""
    if not claude_md.exists():
        return None
    target = claude_md.resolve()
    top_text = git(target.parent, "rev-parse", "--show-toplevel")
    if not top_text:
        return None
    top = Path(top_text)
    default = default_branch(top)
    if git(top, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{default}") is None:
        return None
    branch = git(top, "branch", "--show-current") or ""
    behind_text = git(top, "rev-list", "--count", f"HEAD..origin/{default}")
    behind = int(behind_text) if behind_text and behind_text.isdigit() else 0
    off_default = branch != default
    if not off_default and behind == 0:
        return None

    where = f"on branch `{branch}`" if branch else "on a detached HEAD"
    state = f"{where}, {behind} commit(s) behind `origin/{default}` as of its last fetch"
    if off_default:
        fix = (
            f"`git -C {top} switch {default} && git -C {top} pull --ff-only`"
            " (switching keeps the other branch and its commits)"
        )
    else:
        fix = f"`git -C {top} pull --ff-only`"
    return (
        f"STALE GLOBAL CLAUDE.md (ai-config#6430): {claude_md} resolves to {target}, "
        f"in a checkout {state}. Every session on this machine loads that version "
        "of the instructions, including any `@` imports it still has, which can "
        "push the instruction files past Claude Code's 150k-character limit. "
        f"Run {fix} if the tracked tree is clean, then restart the session."
    )


def main() -> int:
    try:
        json.load(sys.stdin)
    except (ValueError, OSError):
        pass
    text = stale_message(claude_home() / "CLAUDE.md")
    if not text:
        return 0
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": text,
            }
        },
        sys.stdout,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
