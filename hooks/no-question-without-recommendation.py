#!/usr/bin/env python3
"""PreToolUse: a decision put to the user carries a recommendation.

ai-config#7762. AGENTS.md, "Always give recommendations with questions":
every question or set of options put to the user for a genuine decision
carries a specific recommendation. Ezra, 2026-12-29, asked whether a check
should flag a decision with no recommendation, and none existed:
remind-start-or-file-on-question.py only reminds, and no-plain-text-choice.py
checks the card format, not the recommendation.

Acts on a user-visible hearthbot call (post_message, reply, update_message,
edit_message or request_decision):

  * DENIES a request_decision with a question and options but no
    `recommended` index that names one of the options. That test is exact.
  * WARNS (adds context for the agent, blocks nothing) when a text post asks
    a decision question ("should I/we", "shall I/we", "do you
    want/prefer", "would you like/prefer", "want me to", "which option") and
    holds no recommendation wording ("I recommend", "I suggest", "I'd go
    with", "my pick", "default to").

Not matched: quoted text, fenced code and blockquote lines; a question that
asks only for a fact ("what is", "where is"); a message to another session
(message_thread, message_coordinator); a request_decision call with no
question, which only returns the drawing guidance. The text path warns
rather than denies because a wording check cannot tell a decision from an
offer or a question answered in place, and a wrong deny blocks a legitimate
post (two adversarial reviews of ai-config#7764 kept finding such cases).
A paraphrase it does not recognise gets through. ALLOW_UNRECOMMENDED_ASK=1
overrides. Fails open on any parse trouble.
"""
import json
import os
import re
import sys

OVERRIDE = "ALLOW_UNRECOMMENDED_ASK"
TEXT_TOOL = re.compile(r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message)$")
CARD_TOOL = re.compile(r"^mcp__hearthbot__request_decision$")

QUOTED = re.compile(
    r"```.*?```|`[^`\n]*`|^[ \t]*>[^\n]*|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", re.S | re.M)
SENT = re.compile(r"(?<!\b[A-Z][a-z]\.)(?<=[?.!])[*_)\]]*\s+|\n+")

DECISION = re.compile(
    r"\b(?:should|shall)\s+(?:I|we)\b(?!\s+have\b)"
    r"|\bdo\s+you\s+(?:want|prefer|think\s+(?:I|we)\s+should)\b"
    r"|\bwould\s+you\s+(?:like|prefer|rather)\b"
    r"|\bwant\s+me\s+to\b"
    r"|\bwhich\s+(?:option|one|approach|of\s+(?:these|the)(?:\s+\w+){0,2})\s+"
    r"(?:should|shall|would\s+you|do\s+you\s+(?:prefer|want)|is\s+better)\b", re.I)
RECOMMEND_VERBS = re.compile(
    r"\brecommend\w*"
    r"|\bI(?:'d|\u2019d|\s+would)\s+(?:go|pick|choose|wait|hold|use|merge|start|keep|drop|ship|skip|take|run|say|do|file|open)\b"
    r"|\bI\s+(?:suggest|propose|lean|prefer|favou?r|vote)\b", re.I)
RECOMMEND_PHRASES = re.compile(
    r"\b(?:hold\s+off|better\s+to|best\s+to|go\s+with|going\s+with)\b"
    r"|\bmy\s+(?:pick|choice|lean|vote|default|suggestion)\b"
    r"|\bbest\s+(?:option|choice)\b"
    r"|\bdefault(?:s|ing)?\s+to\b", re.I)

MESSAGE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages",
                       "no-question-without-recommendation.md")
FALLBACK = ("[hook: no-question-without-recommendation] {what}. {fix} "
            "AGENTS.md: always give recommendations with questions. ALLOW_UNRECOMMENDED_ASK=1 overrides.")


def reason_template() -> str:
    try:
        with open(MESSAGE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return FALLBACK


def card_problem(tool_input: dict):
    """What is wrong with a decision card, or None."""
    options = tool_input.get("options")
    if not tool_input.get("question") or not isinstance(options, list) or not options:
        return None
    rec = tool_input.get("recommended")
    if isinstance(rec, int) and not isinstance(rec, bool) and 0 <= rec < len(options):
        return None
    return ("This decision card names no recommended option",
            "Set `recommended` to the index of the option you would pick, and give the reason.")


def text_problem(tool_input: dict):
    """What is wrong with a text post, or None."""
    text = tool_input.get("text")
    if not isinstance(text, str):
        return None
    bare = QUOTED.sub(" ", text)
    sentences = SENT.split(bare)
    questions = [s for s in sentences if s.strip().rstrip("!*_)] ").endswith("?")]
    asks = [s for s in questions if DECISION.search(s)]
    # A recommendation is a statement: "Do you recommend X?" states none.
    statements = " ".join(s for s in sentences if s not in questions)
    if not asks or RECOMMEND_VERBS.search(statements) or RECOMMEND_PHRASES.search(statements):
        return None
    return ("This message asks the user to decide and states no recommendation",
            "Add the option you would pick and why, in the same message.")


def verdict(payload: dict):
    """("deny", reason) for a card, ("warn", reason) for text, or None."""
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    tool = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    if CARD_TOOL.search(tool):
        kind, found = "deny", card_problem(tool_input)
    elif TEXT_TOOL.search(tool):
        kind, found = "warn", text_problem(tool_input)
    else:
        return None
    if not found:
        return None
    return kind, reason_template().format(what=found[0], fix=found[1])


def main() -> int:
    try:
        result = verdict(json.load(sys.stdin))
    except Exception:
        return 0
    if not result:
        return 0
    kind, reason = result
    if kind == "deny":
        output = {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                  "permissionDecisionReason": reason}
    else:
        output = {"hookEventName": "PreToolUse", "additionalContext": reason}
    print(json.dumps({"hookSpecificOutput": output}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
