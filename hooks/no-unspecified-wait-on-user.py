#!/usr/bin/env python3
"""PreToolUse guard: "waiting on you" must say what the user has to do.

Ezra, 2026-12-04 00:50 PST, after the coordinator posted "waiting on you for
mds#960 and pds#569": "waiting on me to do what?", then `cai`: "whenever you
say a thread is waiting on me, always specify what it's waiting for me to
do". The coordinator had also said the Hammond thread was waiting on him when
it was not. A bare "waiting on you" costs the reader a hunt for the action,
and when no action exists it is false.

The condition is decidable from the outgoing text:

    a paragraph says something is waiting on / for / awaiting the user
    AND that paragraph names no action for the user (type a merge word,
        tap a card, answer, reply, approve, choose, decide) and no
        negation ("not waiting on you")

Quoted text, code spans and blockquote lines are a report of someone's words
and are skipped. Runs on the outgoing hearthbot text tools (post_message,
reply, update_message, edit_message, message_thread, message_coordinator),
because a relay to the coordinator reaches the person in the coordinator's
summary. The honest forms are "type `merge repo#N` in that PR's thread",
"answer the decision card", or "this is not waiting on you".

There is no override variable. Fails OPEN on any parse trouble.
"""
import json
import os
import re
import sys

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"
)
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

try:
    from sibling import load_sibling

    _offer = load_sibling(__file__, "no-offer-to-file.py", "no_offer_to_file", required=True)
    strip_code = _offer.strip_code
except Exception:
    sys.exit(0)

TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message"
    r"|message_thread|message_coordinator)$"
)
WAIT_RX = re.compile(
    r"\b(?:wait(?:s|ing)?|await(?:s|ing)?)\b[^.!?\n]{0,30}?\b(?:on|for)\s+(?:you|ezra)\b"
    r"|\bawaiting\s+(?:your|ezra\W?s)\b"
    r"|\bwait(?:s|ing)?\s+for\s+your\b",
    re.I,
)
NEGATION_RX = re.compile(r"(?:\bnot|n't|\bno longer|\bnever)\W+(?:\w+\W+){0,2}$", re.I)
ACTION_RX = re.compile(
    r"\b(?:type|typing|tap|tapping|click|answer|reply|respond|choose|pick|approve|decide"
    r"|merge\s+(?:word|line)|merge\s+`?[\w.-]+#\d+|decision\s+card|card|pick\s+an?\s+option"
    r"|say\s+`?merge|no action)\b",
    re.I,
)
# The curly quotes are written as escapes: the repo keeps non-ASCII punctuation out of source.
QUOTED_RX = re.compile(
    r'"[^"\n]*"|\N{LEFT DOUBLE QUOTATION MARK}[^\N{RIGHT DOUBLE QUOTATION MARK}\n]*'
    r'\N{RIGHT DOUBLE QUOTATION MARK}|^[ \t]*>.*$',
    re.M,
)

REASON = (
    "[hook: no-unspecified-wait-on-user] This message says something is waiting on the user "
    "(\"{phrase}\") and names no action for them. Say what they have to do: type "
    "`merge <repo>#N` in that PR's thread, tap a decision card, or answer a named question. "
    "If no action exists, say it is not waiting on them (Ezra, 2026-12-04: \"whenever you "
    "say a thread is waiting on me, always specify what it's waiting for me to do\"). "
    "shared/workflow/name-what-the-user-must-do.md."
)


def find_unspecified(text):
    """The first waiting-on-the-user phrase in a paragraph with no action, or None."""
    for paragraph in re.split(r"\n\s*\n", text):
        prose = QUOTED_RX.sub(" ", strip_code(paragraph))
        for match in WAIT_RX.finditer(prose):
            if NEGATION_RX.search(prose[max(0, match.start() - 24):match.start()]):
                continue
            if not ACTION_RX.search(prose):
                return match.group(0)
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not TOOL_RX.match(str(payload.get("tool_name") or "")):
            return 0
        inp = payload.get("tool_input")
        text = inp.get("text") if isinstance(inp, dict) else None
        if not isinstance(text, str) or not text.strip():
            return 0
        phrase = find_unspecified(text)
    except Exception:
        return 0
    if not phrase:
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": REASON.replace("{phrase}", phrase.strip()),
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
