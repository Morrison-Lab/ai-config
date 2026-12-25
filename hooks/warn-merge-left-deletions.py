#!/usr/bin/env python3
"""PostToolUse and PostToolUseFailure: a merge that failed partway left tracked files deleted.

Incident, 2026-11-20 (lds, a cloud clone made with `--filter=blob:none`):
`git merge origin/main` had to fetch blobs from the promisor remote, and that
fetch failed. Git stopped without writing `MERGE_HEAD`, and four tracked files
were gone from the working tree. Nothing in the output said so, and there was
no merge to abort (ai-config#6007, memories/git-fetch.md).

Fires after a Bash command that runs `git merge` or `git pull` when all hold:

  1. its output mentions `promisor remote`;
  2. the repository has no `MERGE_HEAD`;
  3. a tracked file is missing from the working tree (`git ls-files --deleted`).

A failed command reaches `PostToolUseFailure`, with its output in `error`.
A command that ends well, such as `git merge ... | tail`, reaches
`PostToolUse`, with its output in `tool_response`. So it is registered on both.

Why not deny: the command has already run when either event fires (ai-config#6007).

It cannot tell a file the merge removed from one deleted by hand before it, so
the note says to restore only files the reader did not delete.
A `git` run through `GIT_DIR`, `--git-dir` or a wrapper such as `timeout` is
not read. Fails open: any trouble prints a line to stderr and adds nothing.
"""
import json
import os
import shlex
import subprocess
import sys

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
from shellcmd import move_dir, simple_commands_with_scope, unreachable_cd, walk_dirs  # noqa: E402

# The note's text lives in hooks/messages/ (shared/coding/prose-in-files.md).
MESSAGE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages",
                       "warn-merge-left-deletions.md")
MARKER = "promisor remote"
MAX_PATHS = 20
GIT_TIMEOUT = 5  # seconds for each git read


def output_text(payload):
    """What the command printed, from either event's payload."""
    response = payload.get("tool_response")
    if isinstance(response, dict):
        response = "\n".join(str(response.get(k) or "") for k in ("stdout", "stderr"))
    return f"{payload.get('error') or ''}\n{response or ''}"


def merge_dirs(command, cwd):
    """The directory of each `git merge` or `git pull` in `command`."""
    dirs = []
    cmds = simple_commands_with_scope(command) or []
    for _argv, _env, rest, cur in walk_dirs(cmds, "", ignore_cd=unreachable_cd(command)):
        if not rest or rest[0] != "git":
            continue
        i = 1
        while i < len(rest) and rest[i].startswith("-"):
            if rest[i] == "-C" and i + 1 < len(rest):
                cur = move_dir(["cd", "--", rest[i + 1]], cur)
            i += 2 if rest[i] in ("-C", "-c") else 1
        if rest[i:i + 1] in (["merge"], ["pull"]) and cur is not None:
            path = os.path.join(cwd, cur)
            # The payload's cwd can already include the command's own `cd`.
            dirs.append(path if os.path.isdir(path) else cwd)
    return dirs


def git(directory, *args):
    return subprocess.run(["git", "-C", directory, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=GIT_TIMEOUT, check=True).stdout


def lost_files(directory):
    """(top level, tracked files missing from the tree) when no merge is in progress."""
    top = git(directory, "rev-parse", "--show-toplevel").rstrip("\n")
    merge_head = git(top, "rev-parse", "--git-path", "MERGE_HEAD").rstrip("\n")
    if os.path.exists(os.path.join(top, merge_head)):
        return top, []
    return top, [p for p in git(top, "ls-files", "--deleted", "-z").split("\0") if p]


def note(top, paths):
    shown = "\n".join(f"    {shlex.quote(p)}" for p in paths[:MAX_PATHS])
    more = f"\n    and {len(paths) - MAX_PATHS} more" if len(paths) > MAX_PATHS else ""
    with open(MESSAGE, encoding="utf-8") as fh:
        return fh.read().rstrip("\n").replace("{top}", top).replace("{files}", shown + more)


def main():
    try:
        payload = json.load(sys.stdin)
        command = (payload.get("tool_input") or {}).get("command") or ""
        if payload.get("tool_name") != "Bash" or MARKER not in output_text(payload):
            return 0
        found = dict(lost_files(d) for d in merge_dirs(command, payload.get("cwd") or os.getcwd()))
        notes = [note(top, paths) for top, paths in found.items() if paths]
        if notes:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": payload.get("hook_event_name") or "PostToolUse",
                "additionalContext": "\n\n".join(notes)}}))
    except Exception as exc:  # fail open: a note must never break a tool call
        print(f"warn-merge-left-deletions: could not check ({exc})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
