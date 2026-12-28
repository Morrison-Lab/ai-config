#!/usr/bin/env python3
"""PreToolUse guard: refuse a file tool that writes inside a system directory.

CC Safety Net v2.7.12, the base guard, denies a file tool that reads a secret
but passes a `Write` of `/etc/passwd` at its standard level (ai-config#5479,
part of #5317). `Write` and `Edit` run no shell, so no Bash guard sees them.

DENIES a call that `is_write_tool` recognises when its target, or the file its
target links to, is inside a system tree or one of its kernel file systems:
`protected_path_reason` in `scripts/lib/system_paths.py` (`/usr`, `/etc`,
`/bin`, `/lib`, `/boot`, the package state under `/var/lib`, macOS's `/System`
and `/Library`), plus `/proc` and `/sys`. A relative target is read from the
session's `cwd`.

`/usr/local` and `/usr/src` pass: a machine's own software goes in the first,
and a container often keeps its application in `/usr/src/app`. One new file
there is ordinary, unlike the recursive changes the other two guards refuse.

A file tool's call has no command to put an override in front of, so a person
sets `ALLOW_SYSTEM_FILE_WRITE=1` in the session's environment, as with
`no-edit-main-checkout-from-worktree.py`.

NOT READ, by choice: a patch text that names its files inside it, a Windows
system directory, another spelling of a name on a file system that ignores
case, and a file written from Bash. Fails open on input it cannot parse.
"""
from __future__ import annotations

import json
import os
import posixpath
import sys

try:
    _LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                        "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from system_paths import protected_path_reason, shell_path
    from tool_names import is_write_tool, write_target
except Exception as _exc:  # broken install: say so, then allow
    print(f"no-system-path-file-write: cannot load scripts/lib ({_exc}); "
          "not evaluating", file=sys.stderr)
    protected_path_reason = None

OVERRIDE = "ALLOW_SYSTEM_FILE_WRITE"
KERNEL_TREES = ("/proc", "/sys")
OWN_TREES = ("/usr/local/", "/usr/src/")
MESSAGE_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                            "messages", "no-system-path-file-write.md")
MESSAGE_FALLBACK = ("Refused: this {tool} call would write `{target}`, {why}. Show the user the "
                    "exact change instead. Only the user lifts this, with `{override}=1`.")


def reason(path):
    """Why PATH, absolute and normalized, is a system file, or None."""
    if path.startswith(OWN_TREES):
        return None
    for tree in KERNEL_TREES:
        if path.startswith(tree + "/"):
            return f"inside the kernel's file system `{tree}`"
    return protected_path_reason(path, home=None)


def hit(target, cwd):
    """`(path, why)` for a TARGET that is, or links to, a system file, or None."""
    full = os.path.join(cwd, os.path.expanduser(target))
    for native in (os.path.normpath(full), os.path.realpath(full)):
        # POSIX lets a path start with two slashes, and normpath keeps them.
        path = posixpath.normpath(shell_path(native)).replace("//", "/")
        why = reason(path)
        if why:
            return path, why
    return None


def message(**fields):
    """The deny text from MESSAGE_FILE, or the short one when that file is missing or broken."""
    try:
        with open(MESSAGE_FILE, encoding="utf-8") as handle:
            return handle.read().strip().format(**fields)
    except (OSError, ValueError, LookupError):
        return MESSAGE_FALLBACK.format(**fields)


def main() -> int:
    if protected_path_reason is None or os.environ.get(OVERRIDE) == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
        tool = payload.get("tool_name")
        target = write_target(payload.get("tool_input")) if is_write_tool(tool) else ""
        found = hit(target, payload.get("cwd") or os.getcwd()) if target else None
    except Exception as exc:
        print(f"no-system-path-file-write: unreadable hook input ({exc})", file=sys.stderr)
        return 0
    if not found:
        return 0
    path, why = found
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": message(
            tool=tool, target=path, why=why, override=OVERRIDE),
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
