#!/usr/bin/env python3
"""UserPromptSubmit reminder: a non-exhaustive list in the prompt is a prompt
to propose additions, not a complete specification.

Ezra (2026-12-10, ai-config#6632): "when I provide a non-exhaustive list (for
example, starting with "including" or ending with "etc", you should actively
consider whether to suggest any additions". The rule is
shared/workflow/read-instructions-fully.md, "Propose additions to a
non-exhaustive list".

Injects, never blocks. Whether a list is non-exhaustive is lexical (its
markers are), but whether the agent considered additions is a judgment no
computation can read off a reply: a reply that adds nothing may be correct
when the category has no further members. So no deny can decide the miss;
the audit is the adversarial-reviewer section "Non-exhaustive list carried
out as complete". Fails OPEN and SILENT on any parse trouble.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                                "scripts", "lib"))

MARKERS = (
    r"\bincluding\b", r"\bsuch\s+as\b", r"\be\.g\.", r"\bfor\s+(?:example|instance)\b",
    r"\betc\b\.?", r"\band\s+so\s+(?:on|forth)\b", r"\bamong\s+others\b",
    r"\band\s+the\s+like\b", r"\band\s+(?:other|similar)\s+\w+",
)
MARKER_RE = re.compile("|".join(MARKERS), re.I)
FENCE = re.compile(r"```.*?```", re.S)
QUOTED = re.compile(r"^\s*>.*$", re.M)
TICKED = re.compile(r"`[^`\n]*`")
REMINDER_BLOCK = re.compile(r"<system-reminder>.*?</system-reminder>", re.S | re.I)

# The reminder is prose, so it lives in a Markdown file with semantic line
# breaks (shared/coding/prose-in-files.md). realpath, not abspath: the plugin
# registers hooks through a symlinked path (scripts/check-hook-file-resolution.py).
MESSAGE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                       "messages", "remind-extend-open-list.md")
FALLBACK = ('[hook: remind-extend-open-list] The prompt marks a list as '
            'non-exhaustive ("{marker}"); propose additions to it.')


def marker(text):
    prose = TICKED.sub(" ", QUOTED.sub(" ", FENCE.sub(" ", REMINDER_BLOCK.sub(" ", text))))
    m = MARKER_RE.search(prose)
    return " ".join(m.group(0).split()) if m else None


def reminder(found):
    try:
        with open(MESSAGE, encoding="utf-8") as handle:
            text = handle.read().rstrip("\n")
    except OSError:
        text = FALLBACK
    return text.replace("{marker}", found)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        prompt = payload.get("prompt") if isinstance(payload, dict) else None
        from person_words import person_words  # a harness notice is not the user's list (ai-config#6908)
        found = marker(person_words(prompt))
    except Exception:
        return 0
    if found:
        print(reminder(found))
    return 0


if __name__ == "__main__":
    sys.exit(main())
