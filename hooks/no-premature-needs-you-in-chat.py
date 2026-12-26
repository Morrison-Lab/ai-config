#!/usr/bin/env python3
"""PreToolUse deny: a status post lists under "Needs you" only what the user can act on now.

Ezra, 2026-12-08 00:13 PST, Machine Learning course project: "why did you say
it needed me?", about a status post that listed sds#688 under "Needs you"
while the same line said it "is rerunning checks before your merge". A PR
whose checks are still running, or that is not clean yet, needs nobody: the
agent is still working it, and it belongs under a "Still working" heading.

Decidable from the post's text. A "needs you" label is a line that says
"needs you", "waiting on you", "for you to", "your merge word" or "ready for
your" and is a heading, a bold line, or ends with a colon. Its section runs
to the next heading, bold line or colon-ended label. DENIES an
mcp__hearthbot__ post_message, reply, update_message, edit_message,
message_coordinator or message_thread (body in `text`, or in `message`
for the last two) when a line in such a section, or any
line that itself says "needs you" / "your merge" / "waiting on you", also says
the item is still in flight: running, rerunning, re-running, queued,
in progress, pending (not "pending for you" or a pending decision card),
"once (it is) clean|green|ready", "after (the) checks|CI
finish|pass", or "waiting on|for CI|checks|review".

Fenced code and blockquotes are skipped. ALLOW_PREMATURE_NEEDS_YOU=1
overrides. Fails open on any parse trouble.
"""
import json
import os
import re
import sys

OVERRIDE = "ALLOW_PREMATURE_NEEDS_YOU"
TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message"
    r"|message_coordinator|message_thread)$")
FENCE_RX = re.compile(r"^\s*(```|~~~)")
BLOCKQUOTE_RX = re.compile(r"^\s*>")
NEEDS_RX = re.compile(
    r"\bneeds? you\b|\bwaiting (?:on|for) you\b|\bfor you to\b|\byour merge\b"
    r"|\bready for your\b|\byour (?:go-ahead|approval|ok|word)\b",
    re.I)
# "There is nothing for you to do" says the opposite (ai-config#7456).
NOT_NEEDED_RX = re.compile(
    r"\bnothing (?:(?!but |except )\w+ )?(?:(?!but |except )\w+ )?"
    r"(?:needs? you|for you to|waiting (?:on|for) you)\b", re.I)
LABEL_RX = re.compile(r"^\s*(?:#{1,6}\s|\*\*|__)|:\s*(?:\*\*|__)?\s*$")
IN_FLIGHT_RX = re.compile(
    r"\b(?:still\s+)?(?:re-?running|running|queued|in progress)\b"
    r"|\bpending\b(?!\s+(?:for you|decision|card|your))"
    r"|\bonce (?:it'?s |it is |they'?re |they are )?(?:clean|green|ready|merged)\b"
    r"|\bonce (?:the )?(?:checks?|CI|review)\b"
    r"|\bafter (?:the )?(?:checks?|CI|review) (?:finish|pass|complete|land)"
    r"|\bwaiting (?:on|for) (?:the )?(?:CI|checks?|review|a review)\b"
    r"|\bnot (?:yet )?(?:clean|green)\b",
    re.I)
HERE = os.path.dirname(os.path.realpath(__file__))
MESSAGE = os.path.join(HERE, "messages", "no-premature-needs-you-in-chat.md")
FALLBACK = (
    "[hook: no-premature-needs-you-in-chat] List an item under Needs you only when "
    "the user can act on it now (Ezra, 2026-12-08). Move it under Still working.")


def prose_lines(text):
    fenced = False
    for line in text.split("\n"):
        if FENCE_RX.match(line):
            fenced = not fenced
            continue
        if fenced or BLOCKQUOTE_RX.match(line):
            continue
        yield line


def needs_user(line):
    """Whether the line says the user is needed, and not that they are not."""
    return bool(NEEDS_RX.search(NOT_NEEDED_RX.sub("", line)))


def premature_lines(text):
    """Lines that put an in-flight item in front of the user as needing them."""
    out, in_section = [], False
    for line in prose_lines(text):
        is_label = bool(LABEL_RX.search(line)) and len(line.strip()) < 80
        if is_label:
            in_section = needs_user(line)
            if in_section and IN_FLIGHT_RX.search(line):
                out.append(line.strip())
            continue
        if not IN_FLIGHT_RX.search(line):
            continue
        if in_section or needs_user(line):
            out.append(line.strip())
    return out


def reason(found):
    try:
        with open(MESSAGE, encoding="utf-8") as handle:
            text = handle.read().strip()
    except OSError:
        text = FALLBACK
    shown = "\n".join(f"  {line[:200]}" for line in found[:5])
    return f"{text}\n\nIn flight, but listed as needing the user:\n{shown}"


def main() -> int:
    if os.environ.get(OVERRIDE) == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
        if not TOOL_RX.match(str(payload.get("tool_name") or "")):
            return 0
        inp = payload.get("tool_input")
        if not isinstance(inp, dict):
            return 0
        found = premature_lines(str(inp.get("text") or inp.get("message") or ""))
    except Exception:
        return 0
    if found:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason(found),
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
