#!/usr/bin/env python3
"""UserPromptSubmit reminder: a whether-or-how question gets a recommendation,
a start-or-file choice made by the agent, and action.

Ezra (2026-11-10, ai-config#5287) first wanted a start-or-file ask; on
2026-12-09 he reversed it: "instead of asking whether to file or start, say
which one you choose, start doing it, and I'll tell you if I disagree."  The
rule is shared/workflow/start-or-file.md.

Injects, never blocks, on the prompt: whether a prompt is a question or an
instruction ("can you push that?") is a reading of intent, so no deny can
decide it. The deny half lives where it is lexical: hooks/
no-start-or-file-question.py blocks the ask itself. Fails OPEN and SILENT on
any parse trouble.
"""
import json
import re
import sys

QUESTION_RE = re.compile(
    r"""(
      \b(should|shall)\s+(we|i)\b
    | \bhow\s+(should|would|could|can|do|might)\s+(we|i)\b
    | \b(can|could)\s+we\b
    | \bis\s+it\s+worth\b
    | \bwould\s+it\s+(make\s+sense|help|be\s+(better|worth))\b
    | \bwhat(\s+do|\s+would)?\s+you\s+(think|recommend|suggest)\b
    | \bwhat'?s\s+the\s+best\s+way\b
    | \bwhat\s+if\s+we\b
    | \bany\s+(ideas|suggestions|thoughts)\b
    | \bwhy\s+don'?t\s+we\b
    | \bdo\s+you\s+think\b
    | \bwhether\s+(we|i|to)\b
    | ^\s*should\b
    | \bhow\s+about\b
    | \bgood\s+idea\b
    | \bdo\s+you\s+recommend\b
    | \bwhy\s+not\b
    )""",
    re.I | re.X | re.M,
)
FENCE = re.compile(r"```.*?```", re.S)
QUOTED = re.compile(r"^\s*>.*$", re.M)
TICKED = re.compile(r"`[^`\n]*`")
REMINDER_BLOCK = re.compile(r"<system-reminder>.*?</system-reminder>", re.S | re.I)


# Preventing an agent mistake from recurring is owed under UMS without asking
# (Ezra, 2026-11-24), so such a question gets no start-or-file reminder.
RECURRENCE_RE = re.compile(
    r"\b(prevent|stop|avoid)\b[^.?!\n]{0,60}\b(happen\w* again|repeat\w*)\b"
    r"|\b(mistake|error|failure|bug|slip)s?\b[^.?!\n]{0,40}\brecurr\w*"
    r"|\brecurr\w*\b[^.?!\n]{0,40}\b(mistake|error|failure|bug|slip)s?\b"
    r"|\b(prevent|stop|avoid)\b[^.?!\n]{0,40}\brecurr\w*",
    re.I,
)


def question(text):
    prose = TICKED.sub(" ", QUOTED.sub(" ", FENCE.sub(" ", REMINDER_BLOCK.sub(" ", text))))
    if RECURRENCE_RE.search(prose):
        return None
    m = QUESTION_RE.search(prose)
    return " ".join(m.group(0).split()) if m else None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        prompt = payload.get("prompt") if isinstance(payload, dict) else None
        found = question(prompt) if isinstance(prompt, str) else None
    except Exception:
        return 0
    if found and re.match(r"(can|could)\s+we$", found, re.I):
        print(
            f'Can-we reminder: the prompt asks "{found}". Read it as "can and '
            'should we": check whether it is feasible, and give an honest '
            "recommendation on whether we should, with the reason, not "
            "feasibility alone. Then choose start now or file an issue "
            "yourself, say which you chose, and do it in the same turn. Never "
            "ask the user which (shared/workflow/start-or-file.md)."
        )
    elif found:
        print(
            f'Start-or-file reminder: the prompt asks "{found}".\n'
            "If that is a whether-or-how question rather than a declarative "
            "instruction, research as needed, give a recommendation, then "
            "choose start now or file an issue yourself, say which you chose, "
            "and do it in the same turn. Never ask whether to start now or "
            "file it for later: Ezra (2026-12-09) will object if he "
            "disagrees. A deny hook rejects that question "
            "(shared/workflow/start-or-file.md)."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
