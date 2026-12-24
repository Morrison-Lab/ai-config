#!/usr/bin/env python3
"""PreToolUse guard: a worktree session editing a file in its own main checkout.

ai-config#1765.

## The incident

A session rooted in a linked git worktree called `Edit` on
`<main-checkout>/hooks/no-stale-pr-status.py`.
The main checkout is a real, valid path, and the system prompt's "Additional
working directories" field lists it, which reads as an invitation.
It is on whatever branch another session left it on, so the edit lands on that
branch (ai-config#1765 records this as the third occurrence, after two `cd`
variants that `flag-cd-into-main-checkout.py` now covers for Bash).
Nothing errors, and a later `git status` in the worktree shows a clean tree, so
the stray edit reads as no edit at all.

## What it does

When the session's working directory is inside a linked worktree and the target
of `Edit`, `Write`, `MultiEdit` or `NotebookEdit` resolves into the MAIN
checkout of that same repository (the checkout whose `.git` directory the
worktree's `.git` file points into), the call is denied.
The reason names the same file under the worktree, so the retry is one edit.

Every resolution step reads the filesystem and no `git` process runs.
A target in the worktree itself, in a sibling worktree, in an unrelated
repository, or outside any repository passes.
A session that is not in a linked worktree passes, as does anything the hook
cannot resolve: it fails OPEN on every parse or filesystem trouble.

## Override

`ALLOW_MAIN_CHECKOUT_EDIT=1` in the session's environment lifts the deny, for
the occasional deliberate edit there, such as reverting a stray change.
An `Edit` call has no command prefix to carry the variable, so the person sets
it for the session.

## Why a hook rather than a rule

`memories/git-worktrees.md` carried the rule at all three occurrences.
The mistake is made at composition time, when the main checkout's path is the
one the prompt lists.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
PATH_KEYS = ("file_path", "notebook_path", "path")
MESSAGE_FILE = Path(os.path.realpath(__file__)).parent / "messages" / "no-edit-main-checkout-from-worktree.md"
MESSAGE_FALLBACK = (
    "This edit targets the MAIN checkout of this session's repository, not its "
    "worktree ({path}); make it at {suggested} (ai-config#1765)."
)


def find_git_entry(start: Path) -> Path | None:
    """Return the nearest `.git` entry at or above `start`, or None."""
    for directory in (start, *start.parents):
        entry = directory / ".git"
        if entry.exists():
            return entry
    return None


def main_git_dir_of_worktree(entry: Path) -> Path | None:
    """For a linked worktree's `.git` file, return the main `.git` directory."""
    if not entry.is_file():
        return None
    first = entry.read_text(encoding="utf-8", errors="replace").splitlines()[:1]
    if not first or not first[0].startswith("gitdir:"):
        return None
    gitdir = Path(first[0][len("gitdir:"):].strip())
    if not gitdir.is_absolute():
        gitdir = entry.parent / gitdir
    gitdir = Path(os.path.realpath(gitdir))
    # A linked worktree's gitdir is `<main>/.git/worktrees/<name>`; a
    # submodule's is `.git/modules/<name>`, which is not a worktree.
    if gitdir.parent.name != "worktrees":
        return None
    return gitdir.parent.parent


def evaluate(target: str, cwd: str) -> str | None:
    """Return the deny reason when `target` is in the main checkout of cwd's repo."""
    session_entry = find_git_entry(Path(os.path.realpath(cwd)))
    if session_entry is None:
        return None
    main_git = main_git_dir_of_worktree(session_entry)
    if main_git is None:
        return None
    worktree_root = session_entry.parent

    path = Path(target)
    if not path.is_absolute():
        path = Path(cwd) / path
    path = Path(os.path.realpath(path))
    target_entry = find_git_entry(path.parent)
    if target_entry is None or not target_entry.is_dir():
        return None
    if Path(os.path.realpath(target_entry)) != main_git:
        return None

    main_root = target_entry.parent
    try:
        relative = path.relative_to(main_root)
    except ValueError:
        return None
    return (
        message()
        .replace("{path}", str(path))
        .replace("{worktree}", str(worktree_root))
        .replace("{suggested}", str(worktree_root / relative))
    )


def message() -> str:
    """The deny text, read from MESSAGE_FILE (shared/coding/prose-in-files.md)."""
    try:
        return MESSAGE_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return MESSAGE_FALLBACK


def target_of(tool_input: dict) -> str | None:
    for key in PATH_KEYS:
        value = tool_input.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict) or payload.get("tool_name") not in EDIT_TOOLS:
            return 0
        if os.environ.get("ALLOW_MAIN_CHECKOUT_EDIT") == "1":
            return 0
        tool_input = payload.get("tool_input")
        target = target_of(tool_input) if isinstance(tool_input, dict) else None
        if not target:
            return 0
        cwd = payload.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        reason = evaluate(target, str(cwd))
    except (json.JSONDecodeError, ValueError, OSError):
        return 0
    if not reason:
        return 0
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
