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
and a usage limit, or that route's own reset ("the OpenCode reset"), with a
sentence that puts work off until the quota comes back. A paragraph that names
no route (a Claude reviewer outage, a GitHub rate limit, a size limit) is not
read:

  * a wait word ("waiting for", "parked", "until", "once", "after", "then")
    before a reset that belongs to the quota: "OpenCode resets", "the weekly
    limit lifts", "it resets", "the reset", "the next window";
  * "the quota is back" or "OpenCode is back" (but not "the OpenCode read is
    back" or "OpenCode returns a verdict", which describe a running review);
  * "waiting on" or "blocked on" the quota or limit, with no reset verb;
  * a retry of the read, or of nothing named, or a wait, put off to a time
    ("I'll retry Monday", "parked until Monday"); "I'll retry the deploy
    later" is another job.
  * a bare "Waiting." or "Parked." sentence.

A sentence about the Claude reviewer's quota is skipped, since
self-review-fallback.md lets the merge wait for it, and so is a past-tense
report that a reset already happened ("After the OpenCode reset, I ran the
read").

It passes when the sentence refuses or describes the wait ("rather than
wait", "won't wait", "the hook denies waiting"), when it only quotes the phrase, and when any sentence in its paragraph
names a route the work took, past or present: the waiver, an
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
    r"|usage|credits?|allowance|rate[- ]limited|limited|throttled|go ?usage ?limit ?error)\b"
)
TIME = (
    r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow"
    r"|tonight|next week|later this week|later|in \w+ days?|in (?:a few|\w+) hours?)\b"
)
# The hook reads only a paragraph about a cross-model route at its limit: it
# names a route and a limit word, or a route's own reset ("the OpenCode
# reset", "OpenCode resets"). A Claude reviewer outage, a GitHub rate limit or
# a size limit names no route, and self-review-fallback.md lets the merge wait
# for the Claude reviewer, so those paragraphs pass.
# "OpenCode resets the figure cache" resets something else, not its quota.
NO_OBJECT = (r"(?!\s+(?:the|a|an|its|their|my|our|your|this|that|these|those)\b"
             r"(?!\s+(?:weekly\s+|usage\s+)?(?:limit|limits|quota|usage|window)\b))")
OWN_RESET = (
    PROVIDER + r"(?:'s)?(?:\s+(?:go|zen|weekly|usage|quota|limit|to))*\s+resets?\b" + NO_OBJECT
    + "|" + PROVIDER + r"(?:\s+(?:go|zen))?\s+(?:is|comes|are) back\b"
)
PROVIDER_RX = re.compile(PROVIDER, re.I)
LIMIT_RX = re.compile(LIMIT, re.I)
OWN_RESET_RX = re.compile(OWN_RESET, re.I)
# What comes back on its own. "returns" and "is back" also describe a running
# review ("once OpenCode returns a verdict"), so they count only after a limit
# word ("until the quota is back") or a bare route ("until OpenCode is back").
RESET = r"(?:resets?|refills?|rolls? over|lifts?|renews?)\b"
BACK = r"(?:returns?|comes? back|is back|are back|clears?)\b"
# A pronoun or "the reset" counts only where nothing follows that makes it
# some other reset: "after it resets." or "until the reset on Monday", never
# "after it resets the figure cache" or "the reset of the freeze cache".
END = r"(?=\s*(?:[.!?,;:)]|$|\b(?:on|at|in|next|this|and|so|then|before)\b|" + TIME + "))"
QUOTA_BACK_RX = re.compile(
    "(?:" + PROVIDER + "|" + LIMIT + r")(?:'s)?(?:\s+(?:go|zen|weekly|usage|quota"
    r"|limit|limits|window|again|to))*\s+" + RESET + NO_OBJECT
    + "|" + LIMIT + r"(?:\s+[\w-]+){0,2}?\s+" + BACK
    + "|" + PROVIDER + r"(?:\s+(?:go|zen))?\s+(?:is|comes|are) back\b"
    + r"|\b(?:it|they)\s+(?:resets?|refills?|lifts?|comes back|is back|are back)" + END
    + r"|\bthe\s+(?:(?:open ?code(?: go)?|weekly|quota|limit|usage)\s+)?reset" + END
    + r"|\b(?:new|next)\s+(?:usage\s+|quota\s+)?window\b"
    + r"|\b(?:new|next)\s+(?:usage|quota)\s+week\b", re.I)
WAIT = (
    r"\b(?:wait(?:s|ed|ing)?|parked|parking|park|blocked|held|holding|hold"
    r"|paused|on hold|until|till|once|when|after|then)\b"
)
WAIT_RX = re.compile(WAIT, re.I)
# "Waiting on OpenCode quota": a wait that names the limit with no reset verb.
WAIT_ON_RX = re.compile(
    r"\b(?:wait(?:s|ing)? (?:on|for)|blocked (?:on|by)|holding (?:on|for)|parked (?:on|for)"
    r"|on hold for|held for|queued for)\b[^.!?\n]{0,40}?\b(?:quota|usage limit|weekly limit"
    r"|rate limit|limit|reset)\b", re.I)
BARE_WAIT_RX = re.compile(
    r"^\W*(?:still\s+)?(?:waiting|parked|holding|on hold)\W*$", re.I)
# "I'll retry Monday", "Parked until Monday".
# The retried thing is the read or the route, or nothing at all ("I'll retry
# Monday"); "I'll retry the deploy later" is some other job.
LATER_RX = re.compile(
    r"\b(?:retry|try again|re-?run|rerun|check back|come back to it|revisit|resume|pick (?:it|this) up)"
    r"(?:\s+(?:it|again|the\s+(?:(?:" + PROVIDER[2:-2] + r"|cross-model)\s+)?"
    r"(?:read|review)|" + PROVIDER[2:-2] + r"))?\s+(?:on\s+|in\s+)?" + TIME
    # "Parked until Monday" waits; "CI is green until Monday" does not.
    + r"|\b(?:parked|park|parking|held|hold|holding|paused|blocked|on hold"
    r"|deferred|defer|postponed|postpone|pushed|push it"
    r"|wait(?:s|ing)?)\b(?:\s+[\w'-]+){0,3}?\s+(?:until|till|for)\s+" + TIME, re.I)
# A sentence that refuses the wait, or reports that nothing waits.
REFUSE_RX = re.compile(
    r"(?:\b(?:rather than|instead of|without|never|won't|will not|don't|do not|not"
    r"|no longer|nothing|stopped|none of \w+(?: \w+)?|no \w+ (?:is|are)|denies|deny|denied|blocks|refuses|forbids|catches|flags)"
    r"\W+(?:\w+\W+){0,2}?(?:wait|park|hold|block))"
    # "Waiting for the OpenCode reset is not allowed": the refusal comes last.
    r"|\b(?:is|are)\s+(?:forbidden|prohibited|banned|ruled out|disallowed)\b"
    r"|\b(?:is not|are not|isn't|aren't|is never|are never)\s+(?:allowed|permitted"
    r"|acceptable|an option|ok(?:ay)?)\b", re.I)
# "Waiting on the GitHub API rate limit": a limit some other service owns.
OTHER_LIMIT_RX = re.compile(
    r"\b(?:github|api|actions|runner|ci|disk|token)\b[^.!?\n]{0,20}?"
    r"\b(?:rate limit|limit|quota)\b", re.I)
# A route the work took: past or present, never a plan.
TOOK = (
    r"\b(?:posted|posting|used|using|took|taking|ran|running|applied|applying"
    r"|switched|switching|routed|routing|sent|moved|reviewed|done|now runs?)\b")
ROUTE_TAKEN = (
    r"\b(?:waiver|adversarial|claude review|subagent|argon|agy|another model"
    r"|other model|next route|next model|deepseek|kimi|iceman|beam|codex|gemini"
    r"|cursor|ollama|openrouter|zen)\b")
WENT_ON_RX = re.compile(
    TOOK + r"[^.!?\n]{0,60}?" + ROUTE_TAKEN
    + r"|\bwaiver (?:is |was )?(?:posted|on the pr|recorded|covers)\b"
    r"|\b(?:read|review)\s+(?:came back|was|is) clean\b|\bran the (?:read|review)\b"
    r"|\breviewed by (?:an? )?(?:adversarial|claude|argon|agy|another|subagent)\b", re.I)
# self-review-fallback.md lets the merge wait for the Claude reviewer's quota.
CLAUDE_RX = re.compile(r"\bclaude(?:'s)?\s+(?:code\s+)?(?:review|reviewer|bot|ci)\b", re.I)
# "After the OpenCode reset this morning, I ran the read": already happened.
PAST_RESET_RX = re.compile(
    r"\b(?:after|once|since)\b[^.!?\n]{0,60}?\b(?:reset|was reset|lifted|refilled)\b"
    r"(?![^.!?\n]{0,80}?\b(?:i'll|will|going to|need to|needs to|have to|has to"
    r"|want to|plan to|intend to|must|should|needed to|had to|wanted to|planned to"
    r"|intended to)\b)"
    r"[^.!?\n]{0,80}?\b(?:ran|came|was|were|merged|posted|reviewed|answered|took|used"
    r"|switched|moved|routed|got|did|finished|completed|saw|found|read|left|sent|made"
    r"|(?!(?:need|feed|seed|speed|bleed|parked|blocked|paused|deferred|postponed|stalled|stopped|queued)\b)\w{2,}ed)\b",
    re.I)
# A route the sentence only promises ("I'll post the waiver") settles nothing.
FUTURE_RX = re.compile(r"\b(?:i'll|i will|will|going to|plan to)\b", re.I)

MESSAGE = os.path.join(ROOT, "messages", "no-wait-for-review-quota.md")
FALLBACK = (
    "[hook: no-wait-for-review-quota] Never wait for an OpenCode reset: take "
    "the next cross-model route now, ending at the waiver "
    "(adversarial-self-review.md#waiver-when-no-cross-model-reviewer-can-run).")


def in_scope(paragraph):
    """True when the paragraph is about a cross-model route at its limit."""
    if OWN_RESET_RX.search(paragraph):
        return True
    return bool(PROVIDER_RX.search(paragraph) and LIMIT_RX.search(paragraph))


# "OpenCode resets Monday, and I'll run the read after that": a wait that
# points back at the reset. "I'll merge after CI returns" points elsewhere.
BACK_REF_RX = re.compile(
    r"\b(?:i'll|i will|will)\b[^.!?\n]{0,60}?\b(?:after|once|when|until) (?:that|then|it does)\b"
    r"|\bthen\b", re.I)
PRESENT_BACK_RX = re.compile(r"\b(?:is|are|comes|come) back\b", re.I)
JOINT_RX = re.compile(r",?\s+\b(?:and|so)\b\s+|;\s*", re.I)


def sentence_wait(sentence):
    """The phrase in one in-scope sentence that waits for the quota, or None.

    Each clause around "but" is read on its own, so "the policy denies
    waiting, but I'm parked until the OpenCode reset" is still a wait.
    """
    # "because the Claude review is still pending" is its own clause too, so a
    # Claude mention there cannot hide the OpenCode wait before it.
    clauses = re.split(r",?\s+\b(?:but|because|while|since)\b\s+", sentence, flags=re.I)
    for clause in clauses:
        phrase = clause_wait(clause)
        if phrase:
            return phrase
    # "I'll park this since OpenCode resets tomorrow" splits the wait from its
    # reset, so read the whole sentence too, unless it names the Claude review.
    if len(clauses) > 1 and not CLAUDE_RX.search(sentence) and not BUT_RX.search(sentence):
        return clause_wait(sentence)
    return None


BUT_RX = re.compile(r"\bbut\b", re.I)


def clause_wait(clause):
    if CLAUDE_RX.search(clause):
        return None
    if OTHER_LIMIT_RX.search(clause) and not PROVIDER_RX.search(clause):
        return None
    refusal = REFUSE_RX.search(clause)
    if refusal:
        # "The hook denies waiting, and I'll wait until the OpenCode reset":
        # read what follows the next "and", "so" or semicolon on its own.
        joint = JOINT_RX.search(clause, refusal.end())
        return clause_wait(clause[joint.end():]) if joint else None
    if PAST_RESET_RX.search(clause):
        return None
    for match in QUOTA_BACK_RX.finditer(clause):
        # "OpenCode is back, then I'll run the read": the route is back now,
        # so a later "then" points at no reset.
        later = not PRESENT_BACK_RX.search(match.group(0)) and BACK_REF_RX.search(
            clause[match.end():])
        if WAIT_RX.search(clause[:match.start()]) or later:
            return match.group(0)
    for rx in (WAIT_ON_RX, LATER_RX, BARE_WAIT_RX):
        match = rx.search(clause)
        if match:
            return match.group(0)
    return None


def find_wait(text):
    """The first such phrase in a paragraph that names no route taken."""
    prose = QUOTED_RX.sub(" ", strip_code(text))
    for item in re.split(r"\n\s*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])", prose):
        flat = item.replace("\n", " ")
        if not in_scope(flat):
            continue
        sentences = re.split(r"(?<=[.!?])\s+", flat)
        # A route taken anywhere in the paragraph settles it; one only
        # promised ("I'll post the waiver") does not.
        if any(went and not FUTURE_RX.search(s[:went.start()])
               for s in sentences for went in WENT_ON_RX.finditer(s)):
            continue
        for sentence in sentences:
            phrase = sentence_wait(sentence)
            if phrase:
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
