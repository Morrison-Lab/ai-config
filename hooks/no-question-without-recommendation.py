#!/usr/bin/env python3
"""PreToolUse: a decision question to the user carries a recommendation.

ai-config#7762. AGENTS.md, "Always give recommendations with questions": every
question put to the user for a genuine decision says which answer the agent
recommends. Nothing checked an outgoing post for it (Ezra, 2026-12-29, asked
whether a check should).

Scope: the user-visible text tools (post_message, reply, update_message,
edit_message) and request_decision, in every session. Messages to other sessions
are not matched. Denies:

- a request_decision with no `recommended` index;
- a post with a question sentence that asks the user to decide ("Should we ...?",
  "Do you want me to ...?", "Which option ...?") when no sentence of the post
  recommends, defaults to or states a preference.

A question the post answers itself in the next sentence ("Should we split it?
Yes, ...") passes, and so does one that only asks for a fact ("Which repo did you
mean?"). Code, blockquotes and quoted text are ignored, for the question and for the
recommendation. A deny is possible because the failing shape is lexical
(ai-config#4741). `ALLOW_NO_RECOMMENDATION=1` overrides. Fails open on any parse
trouble.
"""
import json
import os
import re
import sys

OVERRIDE = "ALLOW_NO_RECOMMENDATION"
TEXT_TOOL = re.compile(r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message)$")
CARD_TOOL = "mcp__hearthbot__request_decision"

IGNORED = re.compile(
    r"```.*?```"                    # fenced code
    r"|`[^`\n]*`"                   # inline code
    r"|^[ \t]*>[^\n]*"              # blockquote
    r"|\u201c[^\u201d]*\u201d"      # curly quotation
    r"|\"[^\"\n]*\"",               # straight quotation
    re.S | re.M)
SENTENCE = re.compile(r"[^.?!\n]+[.?!]*")
DECISION = re.compile(
    r"\b(?:should|shall)\s+(?:I|we)\b"
    r"|\b(?:do|would)\s+you\s+(?:want|prefer|like|rather)\b"
    r"|\bwant\s+(?:me|us)\s+to\b"
    r"|\bwhich\s+(?:option|approach|route)\b"
    r"|\b(?:is\s+it\s+|are\s+you\s+)?(?:ok|okay|fine)\s+(?:if|to|with)\b", re.I)
PREFERENCE = re.compile(
    r"\brecommend"
    r"|\bI(?:'d|\u2019d| would)\s+(?!like\b)\w+"
    r"|\bI\s+(?:suggest|prefer|favor|lean|propose|advise)\b"
    r"|\bmy\s+(?:pick|choice|preference|suggestion|advice|vote)\b"
    r"|\bdefault(?:s|ing)?\b"
    r"|\bunless\s+you\b", re.I)
SELF_ANSWER = re.compile(r"^\W*(?:yes|no|not\s+yet|both|neither)\b", re.I)

RULE = "AGENTS.md, \"Always give recommendations with questions\" (ai-config#7762)"
NO_INDEX = (
    "[hook: no-question-without-recommendation] This decision card has no `recommended` "
    f"index. {RULE}: say which option you would pick. Set `recommended` and give the "
    "`reason` in one line.")
NO_PREFERENCE = (
    "[hook: no-question-without-recommendation] This post asks the user to decide "
    f"(\"{{question}}\") and recommends nothing. {RULE}. Add a sentence that starts "
    "\"I recommend\" and gives the reason and what it costs, or drop the question and do "
    "the work when it is already authorized. Set ALLOW_NO_RECOMMENDATION=1 only for a "
    "question of fact.")


def open_question(text: str):
    """The first decision question the post leaves unanswered, or None."""
    sentences = [s.strip() for s in SENTENCE.findall(IGNORED.sub(" ", text)) if s.strip()]
    if any(PREFERENCE.search(s) and not s.endswith("?") for s in sentences):
        return None
    for sentence, following in zip(sentences, sentences[1:] + [""]):
        if (sentence.endswith("?") and DECISION.search(sentence)
                and not SELF_ANSWER.search(following)):
            return sentence
    return None


def denial(payload):
    """The reason to deny this tool call, or None to let it through."""
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    tool, tool_input = str(payload.get("tool_name") or ""), payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    if tool == CARD_TOOL:
        return NO_INDEX if tool_input.get("recommended") is None else None
    text = tool_input.get("text")
    if not TEXT_TOOL.search(tool) or not isinstance(text, str):
        return None
    question = open_question(text)
    return NO_PREFERENCE.format(question=question[:160]) if question else None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    reason = denial(payload)
    if reason:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
