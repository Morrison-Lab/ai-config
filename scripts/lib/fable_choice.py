"""What counts as a stated reason for running something on Fable.

Ezra, 2026-12-24: "use fable without my approval when appropriate; just explain
your reasoning". The launch hooks share this so one place decides what a reason
is, and which switch brings back the older ask-first rule.
"""
import os
import re

# Set to 1 to go back to asking the user before each Fable launch.
ASK_FIRST_ENV = "AI_CONFIG_FABLE_ASK_FIRST"
MIN_REASON_WORDS = 4
# Anchored at the start, so no negation before it needs listing, and a reason may
# say that some other model is not the best fit.
_BEST_BECAUSE = re.compile(r"^\s*(?:the\s+)?best\s+fit\s+because\b(.*)", re.I | re.S)


def ask_first():
    return os.environ.get(ASK_FIRST_ENV) == "1"


def is_reason(text):
    """True when `text`, template slots removed, has enough words to say something."""
    unslotted = re.sub(r"<[^<>]*>", " ", text or "")
    return len(re.findall(r"[A-Za-z0-9]+", unslotted)) >= MIN_REASON_WORDS


def says_best_fit(field):
    """True when a Model-fit `Fable:` field reads `best fit because <reason>`."""
    m = _BEST_BECAUSE.match(field or "")
    return bool(m) and is_reason(m.group(1))
