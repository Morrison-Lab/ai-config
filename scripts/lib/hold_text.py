"""Read an issue's text for a written hold (ai-config#7876).

A hold says that nobody starts the issue yet, as "Not started, by Ezra's
instruction" and "A plan only: nothing here starts until Ezra says so" do.
Only the listed wordings are read. A caller shows the sentence it matched, so
a person or agent can judge it, and reads the issue itself for any other
wording.
"""
from __future__ import annotations

import re

HOLD = re.compile(
    r"\bnot started,? (?:by|on|per|at) \w+['\u2019]s? (?:instructions?|request|word)\b"
    r"|\bnothing (?:here |in this (?:issue|plan) )?starts (?:until|before|without)\b"
    r"|\b(?:do not|don['\u2019]t) start (?:(?:on )?(?:this|it|any of (?:this|these)|work)"
    r"(?: issue| plan)? )?(?:until|before|without)\b"
    r"|\b(?:this|the) (?:issue|plan|work) is on hold\b"
    r"|^\W*(?:status:\W*)?on hold\b", re.I)
# Fenced code, inline code, block quotes and double-quoted words report what
# someone wrote somewhere else, so a hold there is not this issue's own.
QUOTED = re.compile(r"^```.*?^```[^\n]*$|`[^`\n]*`|^[ \t]*>[^\n]*$"
                    r"|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", re.M | re.S)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")


def written_hold(text: str | None) -> str:
    """The first sentence of `text` that holds the issue, or ''."""
    for sentence in SENTENCE_END.split(QUOTED.sub(" ", text or "")):
        if HOLD.search(sentence):
            return sentence.strip()
    return ""
