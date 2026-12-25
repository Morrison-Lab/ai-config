#!/usr/bin/env python3
"""PreToolUse: do not ask the user to approve each step of a job already asked for.

ai-config#4726; shared/workflow/lab-operating-rules.md. Ezra, 2026-10-25: "stop
making me give so many manual orders". An ask for a deliverable (for example
"post the key") authorizes its whole follow-through, including re-uploads and
replacements of the same item. Only merges and irreversible student-facing
changes need his word, and `mwc` is that word.

Blocks (deny) a user-visible reply tool call (mcp__hearthbot__reply,
post_message, update_message, edit_message) whose text

  * asks the user to type an approval word (yes, approve, confirm, proceed,
    continue, okay, allow) so that a step can go ahead; or
  * asks whether to do the follow-through of a deliverable (re-upload,
    replace, repost, resend) instead of doing it.

The denial points at the substitute: do the step, report it in the past tense,
and make any real approval ask one line that covers the whole remaining job.

Also blocks a post, a decision card, a message to another session or the brief
of a new one that asks
him to give a grant again ("send your merge grant again, worded as before").
Ezra, 2026-12-17, asked that way 74 minutes after his `mwc pr 14`: "always
just give it to me directly" (ai-config#6881). Whoever holds his message
passes it on. A sentence that says not to ask, or that names a commit SHA (a
new head needs its own merge line), passes. The hook cannot know whether he
gave the grant before; the word "again" is the writer's own statement that he
did. Fails open on parse trouble.
"""
import json
import re
import sys

REPLY_TOOL = re.compile(r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message)$")
# A grant can also be asked for on a card, or through another session.
RELAY_TOOL = re.compile(
    r"^mcp__(?:hearthbot__(?:request_decision|message_thread|message_coordinator)"
    r"|claude[-_]code[-_]remote__(?:send_message|create_session))$", re.I)

APPROVAL = r"(?:yes|approve[ds]?|approval|confirm(?:ed)?|proceed|continue|ok(?:ay)?|allow(?:ed)?)"
DELIVERABLE = r"(?:pdf|key|sheet|upload(?:ed)?|posted|answers?|canvas|attachment|announcement)"
FOLLOW = (
    r"(?:re-?upload(?:ing)?|re-?post(?:ing)?|re-?send(?:ing)?|replac(?:e|ing))"
    r"\s+(?:it\b|(?:the\s+|that\s+|this\s+)?(?:\w+\s+){0,2}" + DELIVERABLE + r")"
)

ASKS = (
    ("a typed approval word to continue a step", re.compile(
        r"\b(?:type|say|reply(?:\s+with)?|answer(?:\s+with)?|respond(?:\s+with)?|send)\b"
        r"\s+[`'\"*]*" + APPROVAL + r"\b[`'\"*]*"
        r"[^.\n]{0,60}\b(?:to|and\s+I(?:'ll|\s+will)|so\s+(?:I|that))\b",
        re.I)),
    ("a question whether to do a deliverable's follow-through", re.compile(
        r"\b(?:shall\s+I|should\s+I|do\s+you\s+want\s+me\s+to|want\s+me\s+to|"
        r"would\s+you\s+like\s+me\s+to|may\s+I|can\s+I)\s+"
        + FOLLOW + r"\b",
        re.I)),
)

# Who is asked: the start of a clause, or a word that hands the verb to someone else.
ASKED = r"(?:^|[.:;,!?(]\s*|\b(?:please|just|you|(?:you|him|her|them|ezra|user)\s+to|and|then)\s+)"
GRANT = (
    r"(?:\w+\s+){0,4}?[`'\"*]*"
    r"(?:mwc|mwr|merge\s+(?:word|line)|(?:grant|approval|permission|authorization|go-ahead|sign-off)s?)\b"
)
GRANT_AGAIN = re.compile(
    ASKED + r"(?:(?:re-?(?:send|type|post|paste|state|issue|write)|repeat)\s+" + GRANT
    + r"|(?:send|type|give|say|write|paste|post|grant)\s+" + GRANT + r"[^.!?\n]{0,80}\b(?:again|once\s+more|(?:a\s+second|one\s+more)\s+time)\b)", re.I)
NEGATED = re.compile(r"(?:\b(?:no|not|never|without|nobody)\b|n't\b)[^,;:]*$", re.I)
SHA = re.compile(r"\b(?=[a-f]*\d)[0-9a-f]{7,40}\b")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")

GRANT_REASON = (
    "[hook: no-stepwise-approval-ask] This message asks the user to give a grant again: \"{sentence}\". "
    "A grant he gave stands, and he should not type it twice. Find his message and act on it. "
    "If the session that must act cannot see it, attach it by id (cmsg_...) in context_message_ids, "
    "through message_coordinator or message_thread, so the server copies his own words. If he never "
    "gave it, ask for it once, without \"again\". shared/workflow/lab-operating-rules.md; ai-config#6881."
)

REASON = (
    "[hook: no-stepwise-approval-ask] This message asks the user to approve each step: {what}. "
    "An ask for a deliverable authorizes its whole follow-through, including re-uploads and "
    "replacements of the same item. Do the step and report it in the past tense. If a real "
    "approval is needed (a merge, or an irreversible student-facing change), ask once, in one "
    "line that covers the entire remaining job; for a merge ask for plain `mwc`. "
    "shared/workflow/lab-operating-rules.md; ai-config#4726."
)


def deny(reason) -> int:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))
    return 0


def written(tool_input):
    """The prose of the call: a post, a message, a new session's brief, or a card with its options."""
    parts = [tool_input.get(k) for k in ("text", "message", "question", "reason", "prompt")]
    options = tool_input.get("options")
    for option in options if isinstance(options, list) else []:
        if isinstance(option, dict):
            parts += [option.get("label"), option.get("consequence")]
    return "\n".join(p for p in parts if isinstance(p, str))


def grant_again(text):
    """The first sentence that asks for a grant a second time, or None."""
    for sentence in SENTENCE_END.split(text):
        ask = GRANT_AGAIN.search(sentence)
        # A "not" counts only in the ask's own clause: "it was not read, so type it again" asks.
        if ask and not NEGATED.search(sentence[:ask.start()]) and not SHA.search(sentence):
            return sentence.strip()
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict):
        return 0
    tool = str(payload.get("tool_name") or "")
    reply = REPLY_TOOL.search(tool)
    tool_input = payload.get("tool_input")
    if not (reply or RELAY_TOOL.search(tool)) or not isinstance(tool_input, dict):
        return 0
    text = written(tool_input)
    sentence = grant_again(text)
    if sentence:
        return deny(GRANT_REASON.replace("{sentence}", sentence[:160]))
    for what, pattern in ASKS if reply else ():
        if pattern.search(text):
            return deny(REASON.format(what=what))
    return 0


if __name__ == "__main__":
    sys.exit(main())
