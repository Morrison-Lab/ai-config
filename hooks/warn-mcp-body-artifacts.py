#!/usr/bin/env python3
"""PreToolUse warning: a GitHub MCP write whose text will lose or carry junk.

ai-config#1836.  Two failures with one shape: text composed somewhere else is
pasted into an MCP write tool, and a token meaningful in the source context
reaches the forge as damage.

1. An angle-bracket placeholder such as `<gha>` is stripped from the posted
   body, in prose, in a code span and in a fenced block alike
   (`memories/github-mcp-tools.md` records the four-way test).  The loss is
   invisible in the sent text and lands on the exact command a comment is
   quoting, so the matcher scans the raw text and exempts nothing for code.
2. A heredoc terminator (`MSG`, `EOF`, `PY`) left as the last line of a
   `commit_message` or body.  It is on the default branch for good after a
   merge, which cannot be taken back.

Warn, never block: a body legitimately holds an HTML tag, a generic in code,
or a closing acronym, and refusing real work over a cosmetic loss is worse
than the loss.  The hook only adds context.  It exempts what survives
rendering, so a false warning does not train anyone to ignore it: a tag with a
closing partner in the same text (`<details>` ... `</details>`), a void tag
(`<br>`), and autolinks (`<https://...>`, `<a@b.c>`), which the placeholder
pattern cannot match anyway because it excludes `:`, `/` and `@`.

Why not deny: a body may hold a literal tag or a real closing acronym that no pattern tells from the artifact, and the issue asks for a warning (https://github.com/Morrison-Lab/ai-config/issues/1836)

Fails open on unreadable input.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)),
                                os.pardir, "scripts", "lib"))
from agent_notice import context_notice  # noqa: E402

TOOLS = {
    "issue_write", "add_issue_comment", "create_pull_request",
    "update_pull_request", "add_reply_to_pull_request_comment",
    "pull_request_review_write", "add_comment_to_pending_review",
    "merge_pull_request",
}
TEXT_FIELDS = ("body", "commit_message")
PLACEHOLDER = re.compile(r"<([A-Za-z][A-Za-z0-9._-]*)>")
VOID_TAGS = {"br", "hr", "wbr", "img"}
TERMINATOR = re.compile(r"[A-Z][A-Z0-9_]{1,7}")


def placeholders(text):
    """Distinct opening-tag-shaped tokens GitHub would strip, in order seen."""
    found = []
    for m in PLACEHOLDER.finditer(text):
        name = m.group(1)
        if name.lower() in VOID_TAGS or f"</{name}>" in text:
            continue
        if m.group(0) not in found:
            found.append(m.group(0))
    return found


def terminator(text):
    """The last non-empty line when it looks like a leftover heredoc terminator."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) > 1 and TERMINATOR.fullmatch(lines[-1]):
        return lines[-1]
    return None


def warnings(payload):
    """Warning lines for this tool call, empty when nothing needs saying."""
    tool = str(payload.get("tool_name", ""))
    args = payload.get("tool_input")
    if not tool.startswith("mcp__github__") or tool[len("mcp__github__"):] not in TOOLS:
        return []
    if not isinstance(args, dict):
        return []
    out = []
    for field in TEXT_FIELDS:
        text = args.get(field)
        if not isinstance(text, str):
            continue
        marks = placeholders(text)
        if marks:
            out.append(
                f"`{field}` holds {', '.join(f'`{m}`' for m in marks)}: GitHub strips an "
                "angle-bracket placeholder from a body posted through this tool, even in "
                "a code span or fence, so the posted text will lack it. Write `$NAME` or "
                "`path/to/name` instead.")
        end = terminator(text)
        if end:
            out.append(
                f"`{field}` ends with the bare line `{end}`, which looks like a heredoc "
                "terminator carried over from a shell command. A merged commit message "
                "cannot be edited, so remove it before sending.")
    return out


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict):
        return 0
    found = warnings(payload)
    if found:
        print(context_notice("[hook: warn-mcp-body-artifacts] ai-config#1836\n"
                             + "\n".join(f"- {w}" for w in found)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
