#!/usr/bin/env python3
"""PostToolUse: say when a commit brings the branch near the pull request size cap.

Two cases (ai-config#5359): on 2026-11-11 a branch grew to 22 files and 488
lines over six self-review rounds, and on 2026-12-24 another reached 43 files
and 1469 lines after seven. `no-oversized-pr-push.py` refused each one at its
first push, so the split came after all the review work.

After a `git commit`, the branch is measured as that hook measures it, against
the merge base with the default branch of `origin`. The note is given when the
last commit takes the branch past three quarters of the file or line cap, and
again when it takes the branch over a cap. A later commit that stays in the
same band adds nothing.

Why not deny: the commit has already run when this event fires (ai-config#5359).

Not seen: a stacked branch is measured against the default branch here, not
against its parent, so the note asks the reader to check. Fails open: any
trouble prints a line to stderr and adds nothing.
"""
import json
import os
import sys

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
from shellcmd import commands_with_dir, git_target, strip_env  # noqa: E402
from sibling import load_sibling  # noqa: E402

# `no-oversized-pr-push.py`, whose caps and `measure` decide a branch's size.
_SIZE = load_sibling(__file__, "no-oversized-pr-push.py", "no_oversized_pr_push")
if _SIZE is None:
    print(f"{os.path.basename(__file__)}: cannot load no-oversized-pr-push.py; adding no note",
          file=sys.stderr)

NEAR = 0.75  # the share of a cap at which a split is still cheap


def commit_dirs(command, cwd):
    """The directory of each `git commit` in `command` that names one."""
    dirs = []
    for argv, cur in commands_with_dir(command, cwd) or []:
        _env, rest = strip_env(argv)
        if not rest or rest[0] != "git":
            continue
        rest, where = git_target(rest, cur)
        if rest[1:2] == ["commit"] and where and os.path.isdir(where) and where not in dirs:
            dirs.append(where)
    return dirs


def band(size):
    """0 under three quarters of both caps, 1 past that, 2 over a cap."""
    if size is None:
        return 0
    if _SIZE.over_cap(size):
        return 2
    return int(size[0] > NEAR * _SIZE.MAX_FILES or size[1] > NEAR * _SIZE.MAX_LINES)


def note(where):
    """The note for the last commit in `where`, or None."""
    base = _SIZE.default_base(where)
    branch = _SIZE.git(where, "rev-parse", "--abbrev-ref", "HEAD")
    if not base or branch in (None, "HEAD", base.split("/", 1)[-1]):
        return None
    size = _SIZE.measure(where, base)
    now = band(size)
    if now == 0 or now <= band(_SIZE.measure(where, base, "HEAD~1")):
        return None
    state = "is over" if now == 2 else "is near"
    return (f"The branch {branch} in {where} {state} the pull request size cap: {size[0]} files and "
            f"{size[1]} lines against {base} (cap {_SIZE.MAX_FILES} files, {_SIZE.MAX_LINES} lines). "
            "The push hook refuses a branch over the cap, so split a second concern out now, before "
            "the next review round. A branch stacked on another one is measured against its parent "
            "at the push. How to split: shared/workflow/small-prs.md, \"Measure early, and split by "
            "patch\" (ai-config#5359).")


def main():
    try:
        payload = json.load(sys.stdin)
        command = (payload.get("tool_input") or {}).get("command") or ""
        if payload.get("tool_name") != "Bash" or "commit" not in command or _SIZE is None:
            return 0
        notes = [text for text in map(note, commit_dirs(command, payload.get("cwd") or os.getcwd())) if text]
        if notes:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PostToolUse", "additionalContext": "\n\n".join(notes)}}))
    except Exception as exc:  # fail open: a note must never break a tool call
        print(f"warn-branch-near-size-cap: could not check ({exc})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
