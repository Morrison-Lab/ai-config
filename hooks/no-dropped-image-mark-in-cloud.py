#!/usr/bin/env python3
"""PreToolUse: refuse a cloud GitHub post whose text would lose an exclamation mark.

In a claude.ai cloud session, GitHub access removes an exclamation mark that
stands directly before an opening square bracket, code spans and fences
included, and reports success. An image becomes a plain link, and a regular
expression with a negated group or class comes back meaning the opposite
(ai-config#3975). Measured 2026-12-25 on a pull request description, at
creation and on an edit, and on an issue comment. An image GitHub hosts
itself, under `github.com/user-attachments/`, was kept.

The removal looks like a deliberate block on remote images, so this names the
loss and offers no way around it.

Reads the bodies a `gh` command would post, in a cloud session only
(`CLAUDE_CODE_REMOTE=true`). A post through a GitHub MCP tool, `curl` or a
script passes, since the loss was not measured there. A body this cannot read
passes. Fails open on any parse trouble.

Writer rule: shared/writing/link-forge-artifacts.md, "Check what a forge write
tool will keep".
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
MESSAGE = os.path.join(ROOT, "hooks", "messages", "no-dropped-image-mark-in-cloud.md")
sys.path.insert(0, os.path.join(ROOT, "scripts", "lib"))

MARK = re.compile(r"!\[")
KEPT_IMAGE = re.compile(r"!\[[^\]\n]*\]\(https://github\.com/user-attachments/")


def lost_line(body):
    """The first line of a body that would lose its mark, or None."""
    for line in body.splitlines():
        if MARK.search(KEPT_IMAGE.sub("", line)):
            return line.strip()
    return None


def posted_bodies(payload):
    """Each body a shell command would post to GitHub."""
    from sibling import load_sibling
    from tool_names import is_shell_tool
    if not is_shell_tool(payload.get("tool_name")):
        return []
    return load_sibling(__file__, "warn-github-math-macro.py").bodies_of(payload)


def main() -> int:
    if os.environ.get("CLAUDE_CODE_REMOTE") != "true":
        return 0
    try:
        lines = [lost_line(body) for body in posted_bodies(json.load(sys.stdin))]
        line = next((found for found in lines if found), None)
        if line is None:
            return 0
        with open(MESSAGE, encoding="utf-8") as fh:
            reason = fh.read().strip().replace("{line}", line[:200])
    except Exception as exc:
        print(f"no-dropped-image-mark-in-cloud: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    json.dump({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
