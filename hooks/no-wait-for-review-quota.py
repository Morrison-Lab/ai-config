#!/usr/bin/env python3
"""PreToolUse deny: take the next review route instead of waiting for a quota reset.

Ezra, 2026-12-26 (ai-config#7582): "never don't wait for an opencode reset in
any thread", read as "never wait for an OpenCode reset in any thread". A
thread had parked a PR until OpenCode Go's usage limit reset. The rule is in
shared/workflow/adversarial-self-review.md#waiver-when-no-cross-model-reviewer-can-run.

WHAT IT DENIES
--------------
A project post or an own reminder (the same tools as
no-wait-for-hosted-minutes.py) with a sentence that names a reviewer or model
route (OpenCode, OpenCode Go, Zen, a free model such as iceman or beam, agy or
Argon, the cross-model or non-Claude read) or a usage limit, and puts work off
until it comes back:

  * a wait word ("waiting for", "parked", "blocked on", "until", "once",
    "when", "after") before a reset, refill or new window;
  * "resets" or "is back" with "until", "once", "when" or "after" in the
    sentence, as in "OpenCode resets Monday, and I'll get the read after".

It passes when the sentence denies the wait, when it only quotes the phrase,
and when that sentence or a later one in its paragraph says the work went on
by another route: the waiver, an adversarial or Claude review, Argon, another
model, or "merged" or "reviewed". A planned route ("I'll post the waiver once
OpenCode resets") is still a wait.

RELEASE
-------
A reminder the person asked for: `initiation: human_request` or
`human_schedule`.

Fails OPEN on any parse trouble.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.realpath(__file__))
_LIB = os.path.join(os.path.dirname(ROOT), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

try:
    from sibling import load_sibling

    minutes = load_sibling(
        __file__, "no-wait-for-hosted-minutes.py", "no_wait_for_hosted_minutes",
        required=True)
except Exception:
    sys.exit(0)

# The post tools, reminder tools, release and quoting are the sibling's, so
# both hooks read the same calls the same way.
POST_RX = minutes.POST_RX
REMINDER_RX = minutes.REMINDER_RX
TEXT_KEYS = minutes.TEXT_KEYS
ASKED_FOR = minutes.ASKED_FOR
NEGATION_RX = minutes.NEGATION_RX
QUOTED_RX = minutes.QUOTED_RX
strip_code = minutes.strip_code

ROUTE = (
    r"\b(?:open ?code(?: go| zen)?|zen|go plan|iceman|beam|kimi|deepseek|agy|argon"
    r"|gemini|codex|cross[- ](?:model|harness)|non-claude|free[- ]model"
    r"|usage limit|weekly limit|rate limit|quota|go ?usage ?limit ?error)"
)
# A reset word that names a quota coming back on its own; "returns" and
# "is back" also describe CI and renders, so they count only right after a
# route word ("until OpenCode is back"), never in "merge when CI returns".
RESET = r"(?:resets?|refills?|rolls? over|lifts?|new (?:window|week)|next (?:window|week))\b"
BACK = r"(?:returns?|comes? back|is back|are back|clears?|renews?)\b"
WAIT = (
    r"\b(?:wait(?:s|ing)?|parked|parking|park|blocked|held|paused|on hold"
    r"|until|till|once|when|after)\b"
)
WAIT_RX = re.compile(
    WAIT + r"[^.!?\n]{0,80}?(?:\b" + RESET + "|" + ROUTE
    + r"(?:'s)?(?:\s+\w+){0,3}?\s+" + BACK + ")", re.I)
DEFER_RX = re.compile(r"\b(?:until|till|once|when|after|then)\b", re.I)
RESET_RX = re.compile(r"\b" + RESET, re.I)
ROUTE_RX = re.compile(ROUTE, re.I)
# Settled forms only: "I'll post the waiver once it resets" is a plan to wait.
WENT_ON_RX = re.compile(
    r"\b(?:posted|used|took|ran|applied|invoked|switched|routed|sent|moved"
    r"|merged|reviewed|asked|got|now runs?)\b[^.!?\n]{0,80}?"
    r"\b(?:waiver|adversarial|claude review|subagent|argon|agy|another model"
    r"|other model|next route|instead|it|the pr|the head|read|review)\b"
    r"|\bwaiver (?:is |was )?(?:posted|on the pr|recorded)\b"
    r"|\bwaived\b", re.I)

MESSAGE = os.path.join(ROOT, "messages", "no-wait-for-review-quota.md")
FALLBACK = (
    "[hook: no-wait-for-review-quota] Never wait for an OpenCode or reviewer "
    "quota reset: take the next route now, ending at the waiver "
    "(adversarial-self-review.md#waiver-when-no-cross-model-reviewer-can-run).")


def sentence_wait(sentence):
    """The phrase in one sentence that waits for a review quota, or None."""
    if not ROUTE_RX.search(sentence):
        return None
    for match in WAIT_RX.finditer(sentence):
        before = sentence[max(0, match.start() - 30):match.start()]
        if not NEGATION_RX.search(before):
            return match.group(0)
    match = RESET_RX.search(sentence)
    if match and DEFER_RX.search(sentence):
        before = sentence[max(0, match.start() - 40):match.start()]
        if not NEGATION_RX.search(before):
            return sentence.strip()
    return None


def find_wait(text):
    """The first such phrase with no other route named from there on."""
    prose = QUOTED_RX.sub(" ", strip_code(text))
    for item in re.split(r"\n\s*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])", prose):
        sentences = re.split(r"(?<=[.!?])\s+", item.replace("\n", " "))
        for i, sentence in enumerate(sentences):
            phrase = sentence_wait(sentence)
            if not phrase:
                continue
            # The waiting sentence itself settles only with a past form;
            # a later sentence may settle with any route word.
            if any(WENT_ON_RX.search(s) for s in sentences[i + 1:]):
                continue
            if WENT_ON_RX.search(sentence) and not re.search(
                    r"\b(?:i'll|i will|will|going to|plan to)\b", sentence, re.I):
                continue
            return phrase
    return None


def reason(phrase):
    try:
        with open(MESSAGE, encoding="utf-8") as fh:
            text = " ".join(fh.read().split())
    except (OSError, ValueError):
        text = FALLBACK
    return text + ' Matched: "' + phrase.strip()[:160] + '".'


def decide(payload):
    if not isinstance(payload, dict):
        return None
    tool = str(payload.get("tool_name") or "")
    inp = payload.get("tool_input")
    if not isinstance(inp, dict):
        return None
    if REMINDER_RX.match(tool):
        if inp.get("initiation") in ASKED_FOR:
            return None
    elif not POST_RX.match(tool):
        return None
    for key in TEXT_KEYS:
        value = inp.get(key)
        phrase = find_wait(value) if isinstance(value, str) else None
        if phrase:
            return {"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason(phrase),
            }}
    return None


def main() -> int:
    try:
        out = decide(json.load(sys.stdin))
    except Exception:
        return 0
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
