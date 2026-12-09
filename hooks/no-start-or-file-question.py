#!/usr/bin/env python3
"""PreToolUse deny: never ask the user whether to start now or file for later.

Ezra, 2026-12-09, Machine Learning course project: "instead of asking whether
to file or start, say which one you choose, start doing it, and I'll tell you
if I disagree." This reverses the 2026-11-10 rule (ai-config#5287) that had an
agent stop after a whether-or-how question and ask "start now, or file it for
later?". The new rule: recommend, choose start or file yourself, say which in
the reply, and act (shared/workflow/start-or-file.md).

The failing shape is lexical, so a deny works (ai-config#4741): a question
that offers "now or file/defer/later" as the choice, in a plain-text post or on
a decision card (a card whose options are a start-now label and a file-for-later
label). A statement of the choice ("I chose to start now") passes, because
only a sentence ending in "?" or a card is an ask.

Scope: the user-visible text tools (post_message, reply, update_message,
edit_message), `request_decision`, and the agent-to-agent tools
(message_coordinator, message_thread), since a relay that asks the same
question reaches the user next. Fenced code is ignored.
ALLOW_START_OR_FILE_ASK=1 overrides. Fails open on any parse trouble.
"""
import json
import os
import re
import sys

OVERRIDE = "ALLOW_START_OR_FILE_ASK"
TOOL = re.compile(
    r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message|"
    r"request_decision|message_coordinator|message_thread)$")

FENCE = re.compile(r"```.*?```", re.S)
ASK = re.compile(
    r"\b(?:now|immediately|right\s+away|today)\b[,;]?\s+or\s+"
    r"(?:(?:should|shall|would)\s+(?:I|you|we)\s+|do\s+you\s+want\s+me\s+to\s+)?"
    r"(?:file|defer|park|queue|later|leave\s+it|wait)\w*"
    r"|\bor\s+(?:should\s+I\s+|shall\s+I\s+|would\s+you\s+rather\s+(?:I\s+)?)?"
    r"(?:file|defer|park|queue)\b[^.?\n]{0,50}\b(?:later|issue|instead)\b"
    r"|\b(?:should|shall|would|want|rather|or)\b[^.?\n]{0,40}"
    r"\bfile\s+(?:it|that|this|an?\s+issue|one)?\s*(?:for\s+)?later\b"
    r"|\bstart\b[^.?\n]{0,50}\bor\s+(?:file|defer)\b",
    re.I)
NOW_LABEL = re.compile(r"\bnow\b|^\W*(?:start|do\s+it|begin)\b", re.I)
LATER_LABEL = re.compile(r"^\W*(?:file|defer|park|queue)\b|\b(?:for\s+)?later\b", re.I)

REASON = (
    "[hook: no-start-or-file-question] This message asks the user whether to "
    "start now or file for later ({shape}). Ezra, 2026-12-09: \"instead of "
    "asking whether to file or start, say which one you choose, start doing "
    "it, and I'll tell you if I disagree.\" Pick one yourself: say \"I "
    "recommend X, so I'm starting it now\" or \"I'm filing it as an issue "
    "because ...\", then do it in the same turn. See "
    "shared/workflow/start-or-file.md. Set ALLOW_START_OR_FILE_ASK=1 only if "
    "the text quotes the old question rather than asking it."
)


def questions(text: str):
    text = FENCE.sub(" ", text)
    return [s for s in re.split(r"(?<=[?])\s+|\n+", text) if s.strip().endswith("?")]


def card_shape(tool_input: dict):
    options = tool_input.get("options")
    if not isinstance(options, list):
        return None
    labels = [str(o.get("label", "")) for o in options if isinstance(o, dict)]
    if any(NOW_LABEL.search(x) for x in labels) and any(LATER_LABEL.search(x) for x in labels):
        return "a decision card with a start-now option and a file-for-later option"
    return None


def shape_of(tool_name: str, tool_input: dict):
    if tool_name.endswith("request_decision"):
        shape = card_shape(tool_input)
        if shape:
            return shape
        text = str(tool_input.get("question") or "")
        return "a start-now-or-file question" if ASK.search(text) else None
    text = tool_input.get("text")
    if not isinstance(text, str):
        return None
    return ("a start-now-or-file question"
            if any(ASK.search(q) for q in questions(text)) else None)


def denial(payload: dict):
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    name = str(payload.get("tool_name") or "")
    if not TOOL.search(name):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    shape = shape_of(name, tool_input)
    return REASON.format(shape=shape) if shape else None


def main() -> int:
    try:
        reason = denial(json.load(sys.stdin))
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
