#!/usr/bin/env python3
"""PreToolUse: ask a multiple-choice question on a decision card, not in plain text.

ai-config#5826. Ezra, 2026-11-18: "anytime you ask me a multiple choice question,
can you use a multiple choice card?" Any agent that asks him a question with a fixed
set of answers (lettered or numbered options, "Option A or B") uses
`request_decision`. A "start now or file?" question is never asked at all:
hooks/no-start-or-file-question.py denies it (Ezra, 2026-12-09).

Scope: the user-visible text tools (post_message, reply, update_message,
edit_message), in every session. `request_decision` itself and agent-to-agent
messages are not matched. Denies a text that holds a question and either two or
more option lines / "Option N" labels, and any
text that asks for a go-ahead in prose ("Reply 'push it' and I'll push", "I need
your OK", "I need you to approve X", "this would need your OK", "your call: A or B",
"say the word"), which is a yes-or-no choice too (Ezra, 2026-11-20, lds
thread: "why didn't you post a card?"). A deny is
possible because the failing shape is lexical (ai-config#4741). An open-ended
question with no fixed answers is left alone. Fenced code is ignored.

The statements ("I need you to approve X", "this would need your OK", "your call:")
are read in one place only: the start of a sentence, line, list item or table cell,
or after a colon. They pass in a blockquote or after a quote mark, and in a message
that also asks for a line to type. Known limits, left to the reviewer checklist in
adversarial-reviewer.md: a statement after a comma or "and" ("Also, I need you to
approve X") passes, and so does any wording not listed here.

`ALLOW_PLAIN_CHOICE=1` overrides. Fails open on any parse trouble.
"""
import json
import os
import re
import sys

OVERRIDE = "ALLOW_PLAIN_CHOICE"
TOOL = re.compile(r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message)$")

FENCE = re.compile(r"```.*?```", re.S)
OPTION_LINE = re.compile(
    r"^\s*(?:[-*]\s+)?(?:\(?[A-Da-d]\)|[A-Da-d][.):]|\(?[1-4]\)|[1-4][.):]|"
    r"\*{0,2}option\s+[A-D1-4]\b)\s*\S", re.M | re.I)
OPTION_LABEL = re.compile(r"\boption\s+([A-D1-4])\b", re.I)
QUOTE_OPEN = "\"'\u201c\u2018`*"
QUOTE_CLOSE = "\"'\u201d\u2019`*"
APPROVAL_ASK = re.compile(
    rf"\breply\s+[{QUOTE_OPEN}]+[^{QUOTE_CLOSE}\n]{{1,30}}[{QUOTE_CLOSE}]+\s+and\s+I(?:'|\u2019)?ll\b"
    r"|\bsay\s+the\s+word\b"
    r"|\bI\s+need\s+your\s+(?:OK|okay|go-?ahead|approval|sign-?off)\b"
    r"|\b(?:give|send)\s+me\s+(?:the|a)\s+go-?ahead\b", re.I)
# Read only where a sentence starts, so that "Nothing here would need your OK" and
# "That was your call: A or B" pass.
APPROVAL_STATEMENT = re.compile(r"""
    (?: ^ [^\w\n>"'`\u201c\u2018]*          # any mark opens the line, except a quote mark
          (?: \d+ [.)] [ ]+ )?              # a list number
      | (?<= [.!?:] ) [ ]+                  # after a sentence or a lead-in's colon
      | (?<= \| ) [ ]* )                    # a table cell
    (?: so,? [ ] )?
    (?: I [ ] need [ ] you [ ] to [ ] (?: OK|okay|approve|sign [ ] off ) \b
      | (?: this|that|it ) (?: 'd|\u2019d|[ ]would )      # "this would need your OK"
        [ ] need [ ] your [ ] (?: OK|okay|go-?ahead|approval|sign-?off ) \b
      | (?: it (?: 's|\u2019s|[ ]is ) [ ] )?              # "your call:", "it's your call."
        your [ ] call (?= [:.!] | [ \t]* $ )
    )
""", re.I | re.M | re.VERBOSE)
# A line to type is asked for in the message itself (shared/workflow/lab-operating-rules.md).
TYPED_LINE = re.compile(r"""
    \b typ(?:e|ing) \b                      # "type", "by typing"
    [^.!?\n]{0,40}
    \b (?: line|below|here ) \b             # "the line below", "this here"
""", re.I | re.VERBOSE)
CHOICE_CUE = re.compile(
    r"\b(?:which|choose|pick|prefer|select)\b|\bor\b", re.I)

REASON = (
    "[hook: no-plain-text-choice] This message asks a multiple-choice question in plain "
    "text ({shape}) (ai-config#5826, Ezra 2026-11-18: \"anytime you ask me a multiple "
    "choice question, can you use a multiple choice card?\"). Post it with "
    "mcp__hearthbot__request_decision: one question, 2 to 4 options, one recommended. "
    "That covers \"which option?\" questions. Set "
    "ALLOW_PLAIN_CHOICE=1 only for a question with no fixed set of answers."
)


def user_text(tool_input: dict) -> str:
    text = tool_input.get("text")
    return FENCE.sub(" ", text) if isinstance(text, str) else ""


def choice_shape(text: str):
    """Describe the plain-text multiple-choice shape found in the text, or None."""
    statement = APPROVAL_STATEMENT.search(text) and not TYPED_LINE.search(text)
    if APPROVAL_ASK.search(text) or statement:
        return "a request for a go-ahead"
    questions = [s for s in re.split(r"(?<=[?])\s+|\n+", text) if s.strip().endswith("?")]
    if not questions:
        return None
    if len(OPTION_LINE.findall(text)) >= 2 and any(CHOICE_CUE.search(q) for q in questions):
        return "a list of lettered or numbered options"
    if len({m.upper() for m in OPTION_LABEL.findall(text)}) >= 2:
        return "labelled Option A, Option B"
    return None


def denial(payload: dict):
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    if not TOOL.search(str(payload.get("tool_name") or "")):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    shape = choice_shape(user_text(tool_input))
    return REASON.format(shape=shape) if shape else None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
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
