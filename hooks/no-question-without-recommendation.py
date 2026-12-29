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
WRAPPED = re.compile(r"\n(?=[a-z])")   # a line break inside a sentence
CLOSERS = "*_)]'\"\u201d\u2019 \t"     # Markdown and brackets that can follow a full stop
SENTENCE_END = re.compile(
    r"(?<=[?!])[*_)\]'\"]*\s+"                                        # ? or !
    r"|(?<=\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bvs\.)[*_)\]'\"]*\s+(?![a-z])"  # a full stop
    r"|\n|;\s+", re.I)
DECISION = re.compile(
    r"\b(?:should|shall)\s+(?:I|we)\b"
    r"|\b(?:do|would)\s+you\s+(?:want|prefer|like|rather)\b"
    r"|\bwant\s+(?:me|us)\s+to\b"
    r"|\bwhich\s+(?:option|approach|route)\b"
    r"|\b(?:is\s+it\s+|are\s+you\s+)?(?:ok|okay|fine)\s+(?:if|to|with)\b", re.I)
# A first-person preference: enough even inside the question's own sentence.
OWN_PREFERENCE = (
    r"\bI\s+(?:\w+\s+)?(?:recommend|suggest|prefer|favor|lean|propose|advise)\b"
    r"|\bI(?:'d|\u2019d| would)\s+(?!(?:like|need)\b)\w+"
    r"|\bmy\s+(?:recommendation|pick|choice|preference|suggestion|advice|vote|default)\b"
    r"|\bI(?:'ll|\u2019ll| will)\b.*\b(?:default\s+to|unless\s+you)\b"
    r"|\bI(?:'m|\u2019m| am)\s+defaulting\s+to\b")
IN_QUESTION = re.compile(OWN_PREFERENCE, re.I)
IN_STATEMENT = re.compile(OWN_PREFERENCE + r"|\brecommend", re.I)
# The answer word stands alone: "No, ..." answers, and "No tests cover it" does not.
SELF_ANSWER = re.compile(
    r"^\W*(?:yes|no|not\s+yet|both|neither)[*_]*(?:\s*[,.;:!\u2014]|\s+-|\s*$)", re.I)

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


def split_sentences(text: str):
    """The sentences of a post, without its code and quotations."""
    prose = WRAPPED.sub(" ", IGNORED.sub(" ", text))
    pieces = (p.strip() for p in SENTENCE_END.split(prose))
    return [p for p in pieces if p.strip(CLOSERS)]


def states_preference(sentence: str) -> bool:
    """Whether the sentence says what the agent would choose.

    A question names a recommendation without giving one ("what do you recommend?"),
    so there only a first-person preference outside the question phrase counts.
    """
    if not sentence.rstrip(CLOSERS).endswith("?"):
        return bool(IN_STATEMENT.search(sentence))
    return any(IN_QUESTION.search(part) for part in DECISION.split(sentence))


def open_question(text: str):
    """The first decision question the post leaves unanswered, or None."""
    sentences = split_sentences(text)
    if any(states_preference(s) for s in sentences):
        return None
    for sentence, following in zip(sentences, sentences[1:] + [""]):
        if (sentence.rstrip(CLOSERS).endswith("?") and DECISION.search(sentence)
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
