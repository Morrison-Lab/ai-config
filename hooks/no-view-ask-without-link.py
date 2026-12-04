#!/usr/bin/env python3
"""PreToolUse block: a project post asks the user to look at something without linking it.

On 2026-12-03 (Machine Learning course project) the coordinator asked Ezra to
view a PR preview with no URL, because the preview was not published yet.
Ezra asked "why no hyperlink?", then "should you have said that explicitly?",
then called the promise to link next time an empty promise.
link-forge-artifacts.md already says to link every artifact a message names,
and warn-bare-forge-reference.py only warns, so the ask went out anyway.

Why a deny: the defect is lexically decidable (an ask-to-view phrase plus an
artifact noun in a paragraph with no URL and no markdown link), and the fix is
one resend, so a warning that a session reads past is not enough (ai-config#4741).

What counts:
  - An ask is "look at", "take a look", "have a look", a request frame
    ("please", "can you", "you can", "to") before "view / open / check / review /
    read / see the", a sentence-initial "View / Open / Check / Review the",
    "for you to view", "ready for you to" and the like,
    in a paragraph or list item that also names an artifact noun (preview,
    page, render, deck, slides, handout, PR, pull request, figure, document,
    artifact, file, draft, chapter, site).
  - A link is an http(s) URL or a Markdown link target, `](...)`, in the same unit.
  - A unit that says the artifact is not available yet ("isn't up yet",
    "not published yet", "queued", "waiting on", "once it is built") passes:
    that is the explicit statement Ezra asked for.
  - Fenced code and inline code are removed first.
ALLOW_UNLINKED_VIEW_ASK=1 overrides. Fails open on any parse trouble.
"""
import json
import os
import re
import sys

REPLY_TOOL = re.compile(r"(^|__)(reply|post_message|update_message|edit_message)$")
FENCE = re.compile(
    r"^ {0,3}(```+|~~~+).*?(?:^ {0,3}\1[`~]*[ \t]*$|\Z)", re.M | re.S)
INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", re.S)
UNIT_BREAK = re.compile(r"\n[ \t]*\n|\n(?=(?:[-*+]|\d+[.)])[ \t])")
FRAME = r"(?:please|can you|could you|would you|will you|you can|you may|you should|to)"
OBJ = r"(?:the|this|that|its|each|your)\b"
ASK = re.compile(
    r"\b(?:look at|take a look|have a look|"
    rf"{FRAME}\s+(?:also\s+)?(?:view|open|check|review|read|see)\s+{OBJ}|"
    r"for you to (?:see|view|look|check|review|open)|ready for you to|"
    r"ready for your (?:look|review|view)|awaiting your (?:look|review|view))", re.I)
SENTENCE_IMPERATIVE = re.compile(
    rf"(?:^|[.!?]\s+|\n)\s*(?:view|open|check|review)\s+{OBJ}", re.I)
NOUN = re.compile(
    r"\b(?:previews?|pages?|renders?|decks?|slides?|handouts?|PRs?|pull requests?|"
    r"figures?|documents?|docs?|artifacts?|files?|drafts?|chapters?|sites?)\b", re.I)
LINK = re.compile(r"https?://\S+|\]\([^)\s]+\)")
UNAVAILABLE = re.compile(
    r"\b(?:isn'?t|is not|not|aren'?t|are not)\s+(?:up|published|built|deployed|"
    r"available|live|ready)(?:\s+yet)?\b|\bnot yet (?:up|published|built|deployed|"
    r"available|live)\b|\bqueued\b|\bwaiting on\b|\bwaits on\b|\bonce it(?:'s| is) "
    r"(?:built|published|up|deployed)\b", re.I)

REASON = """\
[hook: no-view-ask-without-link] This post asks the user to look at something \
("{phrase}") in a paragraph or list item with no link.
The user cannot open what is not linked (2026-12-03: "why no hyperlink?", then \
"should you have said that explicitly?").
Resend with the direct URL beside the ask, live-checked first.
If the artifact is not up yet, say so in the same paragraph and name what it \
waits on (for example "the preview build is queued").
Override for a false positive: ALLOW_UNLINKED_VIEW_ASK=1."""


def unlinked_ask(text: str):
    """The first ask phrase in a unit with no link and no not-yet-up note, or None."""
    text = FENCE.sub(" ", text.replace("\r\n", "\n"))
    for unit in UNIT_BREAK.split(text):
        unit = INLINE_CODE.sub(" ", unit)
        m = ASK.search(unit) or SENTENCE_IMPERATIVE.search(unit)
        if not m or not NOUN.search(unit):
            continue
        if LINK.search(unit) or UNAVAILABLE.search(unit):
            continue
        return m.group(0)
    return None


def main() -> int:
    if os.environ.get("ALLOW_UNLINKED_VIEW_ASK") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict):
        return 0
    if not REPLY_TOOL.search(str(payload.get("tool_name") or "")):
        return 0
    tool_input = payload.get("tool_input")
    text = tool_input.get("text") if isinstance(tool_input, dict) else None
    if not isinstance(text, str):
        return 0
    phrase = unlinked_ask(text)
    if not phrase:
        return 0
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON.format(phrase=phrase),
        }
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
