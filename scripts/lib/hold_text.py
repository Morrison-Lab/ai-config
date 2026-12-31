"""Read an issue's text for a written hold (ai-config#7876).

A hold says that nobody starts the issue yet, as "Not started, by Ezra's
instruction" and "A plan only: nothing here starts until Ezra says so" do.
Only the listed wordings are read. A caller shows the sentence it matched, so
a person or agent can judge it, and reads the issue itself for any other
wording.
"""
from __future__ import annotations

import re

from claim_text import own_words

# What lifts the hold is the owner's word: "until Ezra says so", "without
# Ezra's yes", "until the vote". The words for the owner are listed, so that
# "until CI says all checks pass" stays an ordinary step order.
_OWNER = r"(?:Ezra|the (?:owner|maintainer))"
_PERSON = (r"(?:(?:until|before|unless) (?:" + _OWNER + r"|he|I|you) "
           r"(?:says?|approves?|confirms?|decides?|agrees?|asks?)\b"
           r"|(?:until|before) the vote\b(?!-)"
           r"|without " + _OWNER + r"['\u2019]s\b)")
HOLD = re.compile(
    r"\bnot started,? (?:by|on|per|at) " + _OWNER + r"['\u2019]s (?:instructions?|request|word)\b"
    r"|\bnothing (?:here |in this (?:issue|plan) )?starts " + _PERSON
    + r"|\b(?:do not|don['\u2019]t) start (?:(?:on )?(?:this|it|any of (?:this|these)|work)"
    r"(?: issue| plan)? )?" + _PERSON
    + r"|(?:\b(?:this|the) (?:issue|plan|work) is |^(?:status:[ *_]{0,4})?)on hold"
    r"(?=[.!*_]{0,4}$|:| (?:until|by|for)\b)", re.I)
# Double-quoted words, like the code and block quotes that `own_words` drops,
# report what someone wrote elsewhere, so a hold there is not this issue's own.
QUOTED = re.compile(r"\"[^\"]*\"|\u201c[^\u201c\u201d]*\u201d")
# Bold and italic marks, but not the underscore inside `on_hold`.
EMPHASIS = re.compile(r"\*+|(?<!\w)_+|_+(?!\w)")
SENTENCE_END = re.compile(r"(?<=[.!?]) ")


def written_hold(text: str | None) -> str:
    """The first sentence of `text` that holds the issue, or ''."""
    for line in own_words(text).splitlines():
        for sentence in SENTENCE_END.split(EMPHASIS.sub("", QUOTED.sub("", line))):
            words = sentence.strip(" #*_-")
            if HOLD.search(words):
                return words
    return ""
