#!/usr/bin/env python3
"""UserPromptSubmit reminder: a whether-or-how question gets a recommendation,
a start-or-file choice made by the agent, and action.

Ezra (2026-11-10, ai-config#5287) first wanted a start-or-file ask; on
2026-12-09 he reversed it: "instead of asking whether to file or start, say
which one you choose, start doing it, and I'll tell you if I disagree."  The
rule is shared/workflow/start-or-file.md.

It also reminds when Ezra's own words say "file it" and not to start: the
issue gets the label `file-only`, and nobody starts it until he says so
(ai-config#7767: "yes, file it" became eight PRs on 2026-12-29). There it reads
only what the user wrote, a message cited in a coordinator's relay included.

Injects, never blocks, on the prompt: whether a prompt is a question or an
instruction ("can you push that?") is a reading of intent, so no deny can
decide it. The deny half lives where it is lexical: hooks/
no-start-or-file-question.py blocks the ask itself. Fails OPEN and SILENT on
any parse trouble.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))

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


# "file" must open its clause: "the config file that sets it" names a file.
FILE_IT = re.compile(
    r"(?:(?P<asked>\b(?:(?:can|could|will|would) you(?: please| just)?|please))"
    r"|^|[.!;:,\n(]|\b(?:yes|yep|yeah|ok|okay|no|sure|just|and|then|so|also|instead|you should|let's)\b)"
    r" ?(?P<ask>file (?:it|that|this|them|these|those|both|all"
    r"|(?:an?|the|one) (?:[\w-]+ ){0,2}issues?|issues?)\b[^.!?\n]*(?P<end>[.!?\n]|$))", re.I)
# The work itself, named after the ask: "file it and fix it", "file an issue, then open a PR".
START_TOO = re.compile(
    r"\b(?:start|begin|do|fix|implement|build|address|tackle|handle|work on|take care of) "
    r"(?:on )?(?:it|that|this|them|these|those|both|now|right away|today)\b"
    r"|\b(?:start|begin|get started|go ahead|do both)(?= ?(?:[.!,;\n]|$))|\bgo ahead and (?!file)"
    # Any second verb after a pronoun, as in "file it and move the figures", but not "file it and label it".
    r"|^\W*(?:\w+ )*?file (?:it|that|this|them|these|those|both|all),? (?:and|then|and then) "
    r"(?!(?:also |just )?(?:label|link|tag|assign|mark|leave|stop|wait|move on|tell|let|make it P\d|come back|get back))\w"
    r"|\b(?:open|send|write|make|start|and) (?:an? |the )?PRs?\b", re.I)
DONT_START = re.compile(r"\b(?:don'?t|(?:do )?not|never|without)\b[^.!?,;\n]*", re.I)


def file_only(prompt):
    """The user's words that ask for an issue to be filed and not started, or None."""
    from sibling import load_sibling
    words = load_sibling(__file__, "remind-plain-english-merge-word.py", required=True)
    for body in words.user_bodies(prompt):
        text = re.sub(r"[ \t]+", " ", words.typed(body))
        for ask in FILE_IT.finditer(text):
            told = ask["asked"] or ask["end"] != "?"  # "could you file it?" is an instruction
            if told and not START_TOO.search(DONT_START.sub(" ", text[ask.start():])):
                return ask["ask"].strip()[:80]
    return None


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
    try:
        ask = file_only(prompt) if isinstance(prompt, str) else None
    except Exception as exc:
        print(f"remind-start-or-file-on-question: file-only check skipped ({exc!r})", file=sys.stderr)
        ask = None
    if ask:
        print(
            f'File-only reminder: the user wrote "{ask}". Unless the same '
            "message also asks for the work, that authorizes filing the issue "
            "and nothing after it. Put the label `file-only` on the issue in "
            "the call that creates it, and say in its body that it waits for "
            "Ezra to say start. Do not start it, count it as open work, or "
            "tell a thread to; a relay says only to file it "
            "(shared/workflow/start-or-file.md, ai-config#7767)."
        )
        # The question that this answers was put to the user, so "choose start or file" would contradict it.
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
