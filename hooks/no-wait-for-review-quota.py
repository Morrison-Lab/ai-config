#!/usr/bin/env python3
"""PreToolUse deny: take the next cross-model route instead of waiting for an OpenCode reset.

Ezra, 2026-12-26 (ai-config#7582): "never don't wait for an opencode reset in
any thread", read as "never wait for an OpenCode reset in any thread". A
thread had parked a PR until OpenCode Go's usage limit reset. The rule is in
shared/workflow/adversarial-self-review.md#waiver-when-no-cross-model-reviewer-can-run.

WHAT IT DENIES
--------------
A project post or an own reminder (the same tools as
no-wait-for-hosted-minutes.py) in a paragraph that names a cross-model route
(OpenCode, OpenCode Go, Zen, a free model such as iceman or beam, agy or
Argon, Gemini, Codex, Cursor, Ollama Cloud, the cross-model or non-Claude read)
or a usage limit, with a sentence that puts work off until the quota comes back:

  * a wait word ("waiting for", "parked", "until", "once", "after", "then")
    before a reset that belongs to the quota: "OpenCode resets", "the weekly
    limit lifts", "it resets", "the reset", "the next window";
  * "the quota is back" or "OpenCode is back" (but not "the OpenCode read is
    back" or "OpenCode returns a verdict", which describe a running review);
  * "waiting on" or "blocked on" the quota or limit, with no reset verb;
  * a retry put off to a day ("I'll retry Monday").

It passes when the sentence refuses the wait ("rather than wait", "won't
wait"), when it only quotes the phrase, and when that sentence or a later one
in its paragraph names a route the work took, past or present: the waiver, an
adversarial or Claude review, Argon, another model. A promised route ("I'll
post the waiver once OpenCode resets") is still a wait.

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


PROVIDER = (
    r"\b(?:open ?code(?: go| zen)?|zen|go plan|iceman|beam|kimi|deepseek|agy|argon"
    r"|gemini|codex|cursor|ollama(?: cloud)?|openrouter|cross[- ](?:model|harness)"
    r"|non-claude|free[- ]models?|go ?usage ?limit ?error)\b"
)
LIMIT = (
    r"\b(?:usage limits?|weekly limits?|daily limits?|rate limits?|limits?|quotas?"
    r"|usage|credits?|allowance|windows?)\b"
)
# What comes back on its own. "returns" and "is back" also describe a running
# review ("once OpenCode returns a verdict"), so they count only after a limit
# word ("until the quota is back"), never after a provider alone.
RESET = r"(?:resets?|refills?|rolls? over|lifts?|renews?)\b"
BACK = r"(?:returns?|comes? back|is back|are back|clears?)\b"
# A reset belongs to the quota: the provider or limit word, or a pronoun for
# one named earlier in the paragraph, sits just before the verb; or it is the
# noun "the reset" (or "the OpenCode reset").
OWNER = r"(?:" + PROVIDER + "|" + LIMIT + r"|\b(?:it|they|its|their))"
QUOTA_BACK_RX = re.compile(
    OWNER + r"(?:'s)?(?:\s+(?!(?:verdict|review|read|branch|check|head|status|state)\b)"
    r"[\w-]+){0,3}?\s+" + RESET
    + "|" + LIMIT + r"(?:\s+[\w-]+){0,2}?\s+" + BACK
    + "|" + PROVIDER + r"(?:\s+(?:go|zen))?\s+(?:is|comes|are) back\b"
    + r"|\bthe\s+(?:" + PROVIDER[2:-2] + r"\s+|weekly\s+|quota\s+|limit\s+)?reset\b"
    + r"|\b(?:new|next)\s+(?:usage\s+)?(?:window|week)\b", re.I)
MENTION_RX = re.compile(PROVIDER + "|" + LIMIT, re.I)
WAIT = (
    r"\b(?:wait(?:s|ed|ing)?|parked|parking|park|blocked|held|holding|hold"
    r"|paused|on hold|until|till|once|when|after|then)\b"
)
WAIT_RX = re.compile(WAIT, re.I)
# "Waiting on OpenCode quota": a wait that names the limit with no reset verb.
WAIT_ON_RX = re.compile(
    r"\b(?:wait(?:s|ing)? (?:on|for)|blocked (?:on|by)|holding (?:on|for)|parked (?:on|for)"
    r"|on hold for|held for)\b[^.!?\n]{0,40}?\b(?:quota|usage limit|weekly limit"
    r"|rate limit|limit|reset)\b", re.I)
# "I'll retry Monday" after a limit was named.
RETRY_RX = re.compile(
    r"\b(?:retry|try again|re-?run|rerun|check back|resume|pick (?:it|this) up)\b"
    r"[^.!?\n]{0,30}?\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday"
    r"|tomorrow|next week|later this week|in \w+ days?)\b", re.I)
# A sentence that refuses the wait.
REFUSE_RX = re.compile(
    r"\b(?:rather than|instead of|without|never|won't|will not|don't|do not|not"
    r"|no longer|nothing|no thread)\W+(?:\w+\W+){0,2}?(?:wait|park|hold|block)", re.I)
# A route the work took: past or present, never a plan.
WENT_ON_RX = re.compile(
    r"\b(?:posted|posting|used|using|took|taking|ran|running|applied|applying"
    r"|switched|switching|routed|routing|sent|moved|reviewed|now runs?)\b"
    r"[^.!?\n]{0,60}?\b(?:waiver|adversarial|claude review|subagent|argon|agy"
    r"|another model|other model|next route|next model|deepseek|kimi|iceman|beam"
    r"|codex|gemini|cursor|ollama)\b"
    r"|\bwaiver (?:is |was )?(?:posted|on the pr|recorded)\b"
    r"|\breviewed by (?:an? )?(?:adversarial|claude|argon|agy|another|subagent)\b", re.I)
PLAN_RX = re.compile(
    r"\b(?:i'll|i will|will|going to|plan to|once|when|after|until)\b", re.I)

# A route the sentence only promises ("I'll post the waiver") settles nothing.
FUTURE_RX = re.compile(r"\b(?:i'll|i will|will|going to|plan to)\b", re.I)

MESSAGE = os.path.join(ROOT, "messages", "no-wait-for-review-quota.md")
FALLBACK = (
    "[hook: no-wait-for-review-quota] Never wait for an OpenCode reset: take "
    "the next cross-model route now, ending at the waiver "
    "(adversarial-self-review.md#waiver-when-no-cross-model-reviewer-can-run).")


def sentence_wait(sentence, context):
    """The phrase in one sentence that waits for a review quota, or None.

    `context` is True once the paragraph has named a provider or a limit, so
    "Parked until the reset." after "OpenCode is at its limit." still counts.
    """
    if REFUSE_RX.search(sentence):
        return None
    named = context or MENTION_RX.search(sentence)
    if not named:
        return None
    for match in QUOTA_BACK_RX.finditer(sentence):
        if WAIT_RX.search(sentence[:match.start()]) or (
                PLAN_RX.search(sentence) and WAIT_RX.search(sentence)):
            return match.group(0)
    for rx in (WAIT_ON_RX, RETRY_RX):
        match = rx.search(sentence)
        if match:
            return match.group(0)
    return None


def find_wait(text):
    """The first such phrase with no route taken named from there on."""
    prose = QUOTED_RX.sub(" ", strip_code(text))
    for item in re.split(r"\n\s*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])", prose):
        sentences = re.split(r"(?<=[.!?])\s+", item.replace("\n", " "))
        context = False
        for i, sentence in enumerate(sentences):
            phrase = sentence_wait(sentence, context)
            context = context or bool(MENTION_RX.search(sentence))
            if not phrase:
                continue
            if any(WENT_ON_RX.search(s) for s in sentences[i + 1:]):
                continue
            went = WENT_ON_RX.search(sentence)
            if went and not FUTURE_RX.search(sentence[:went.start()]):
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
