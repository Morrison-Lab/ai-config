#!/usr/bin/env python3
"""PreToolUse deny: move a job refused for billing instead of waiting for minutes.

Ezra, 2026-12-25 (ai-config#7500): "never wait for github minutes". A thread
whose hosted jobs were refused for billing had said the work was "waiting for
minutes" and planned to come back when the account's minutes reset. The rule
is in shared/workflow/lab-operating-rules.md#actions-budget.

WHAT IT DENIES
--------------
A project post (post_message, reply, update_message, edit_message,
message_thread, message_coordinator, update_progress_checklist) or a scheduled
reminder (send_later, create_trigger, update_trigger) with a sentence that
puts work off until GitHub-hosted minutes or billing come back:

  * a wait word ("waiting for", "blocked on", "until", "once", "when",
    "after") before "Actions minutes", "hosted minutes" and the like;
  * the same wait word before a billing reset, renewal or new cycle;
  * those minutes followed by "reset", "return", "renew" or "are back",
    when the sentence also has "when", "once", "until" or "after".

It passes when the sentence denies the wait ("nothing is waiting for ..."),
when it only quotes the phrase, and when that sentence, or a later one in the
same paragraph, says where the job went: "moved", "ran" or "now runs" with the
cluster, private-runner, a self-hosted runner or a manual trigger (a plain
"runs" counts only in a later sentence). A planned
move ("I'll run it on private-runner when the minutes reset") is still a wait.

RELEASE
-------
A reminder the person asked for: `initiation: human_request` or
`human_schedule` on the scheduling call.

Fails OPEN on any parse trouble.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.realpath(__file__))
_LIB = os.path.join(os.path.dirname(ROOT), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

try:
    from sibling import load_sibling

    strip_code = load_sibling(
        __file__, "no-offer-to-file.py", "no_offer_to_file",
        required=True).strip_code
except Exception:
    sys.exit(0)

POST_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message"
    r"|message_thread|message_coordinator|update_progress_checklist)$"
)
REMINDER_RX = re.compile(
    r"^mcp__claude[-_]code[-_]remote__(send_later|create_trigger|update_trigger)$",
    re.I,
)
TEXT_KEYS = ("text", "message", "prompt", "name")
ASKED_FOR = frozenset({"human_request", "human_schedule"})

MINUTES = (
    r"\b(?:github(?:-hosted)?|actions|hosted(?:[- ]runner)?|runner|ci|free|included)"
    r"\s+minutes\b"
)
BILLING = (
    r"\b(?:billing|spending[- ]limit|minutes|quota)\s+(?:cycle\s+)?"
    r"(?:resets?|renews?|renewal|rolls? over|refills?)\b"
    r"|\b(?:new|next)\s+billing\s+(?:cycle|month|period)\b"
)
WAIT = (
    r"\b(?:wait(?:s|ing)?|blocked|held|paused|on hold|until|till|once|when|after)\b"
)
BACK = (
    r"(?:resets?|returns?|renews?|refills?|come back|are back|are available)\b"
)
WAIT_RX = re.compile(
    WAIT + r"[^.!?\n]{0,60}?(?:" + MINUTES + "|" + BILLING + ")", re.I)
# "minutes" alone is a duration ("wait 5 minutes"), so it counts only when it
# comes back: "when the minutes return".
BARE_RX = re.compile(
    WAIT + r"[^.!?\n\d]{0,60}?\bminutes\s+" + BACK, re.I)
AFTER_RX = re.compile(
    MINUTES + r"\s+(?:\w+\s+){0,2}?" + BACK, re.I)
DEFER_RX = re.compile(r"\b(?:until|till|once|when|after)\b", re.I)
# "when" and "after" also describe what already happened ("when the hosted
# minutes ran out"), so the clause about running out is cut before the search,
# and the rest of its sentence is still read.
RAN_OUT_RX = re.compile(
    r"(?:" + WAIT + r"[^.!?,;\n]{0,40}?)?"
    r"\bminutes\s+(?:\w+\s+){0,2}?(?:ran out|run out|used up|exhausted|gone)\b", re.I)
# After such a clause the minutes are often only "they": "wait until they reset".
THEY_RX = re.compile(WAIT + r"[^.!?\n]{0,60}?\bthey\s+" + BACK, re.I)
NEGATION_RX = re.compile(
    r"(?:\bnot|n't|\bno longer|\bnever|\bnothing|\bwithout|\binstead of"
    r"|\brather than|\bno)\W+(?:\w+\W+){0,2}$", re.I)
# Settled forms only: "run it on private-runner when ..." is a plan to wait.
HOME = (r"\b[^.!?\n]{0,80}?\b(?:cluster|condor(?:-batch)?|private-runner"
        r"|self-hosted|workflow_dispatch|manual(?:ly)?)\b")
MOVED_RX = re.compile(
    r"\b(?:moved|switched|ran|reran|sent|now runs?|now running)" + HOME, re.I)
# "It runs on private-runner." settles it from a later sentence only: beside the
# wait, "it runs on private-runner once the minutes reset" is still a plan.
RUNS_RX = re.compile(r"\b(?:runs|is running)" + HOME, re.I)
# Curly quotes are named, not typed: the repo keeps them out of source.
QUOTED_RX = re.compile(
    r'"[^"\n]*"|\N{LEFT DOUBLE QUOTATION MARK}[^\N{RIGHT DOUBLE QUOTATION MARK}\n]*'
    r'\N{RIGHT DOUBLE QUOTATION MARK}|^[ \t]*>.*$', re.M)

MESSAGE = os.path.join(ROOT, "messages", "no-wait-for-hosted-minutes.md")
FALLBACK = (
    "[hook: no-wait-for-hosted-minutes] Never wait for GitHub-hosted minutes: "
    "move the job now (lab-operating-rules.md#actions-budget).")


def sentence_wait(sentence):
    """The phrase in one sentence that waits for hosted minutes, or None."""
    patterns = [WAIT_RX, BARE_RX, AFTER_RX]
    if RAN_OUT_RX.search(sentence):
        sentence = RAN_OUT_RX.sub(" ", sentence)
        patterns.append(THEY_RX)
    for rx in patterns:
        for match in rx.finditer(sentence):
            before = sentence[max(0, match.start() - 30):match.start()]
            if NEGATION_RX.search(before):
                continue
            if rx is AFTER_RX and not DEFER_RX.search(sentence):
                continue
            return match.group(0)
    return None


def find_wait(text):
    """The first such phrase with no new home for the job named from there on."""
    prose = QUOTED_RX.sub(" ", strip_code(text))
    for item in re.split(r"\n\s*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])", prose):
        sentences = re.split(r"(?<=[.!?])\s+", item.replace("\n", " "))
        for i, sentence in enumerate(sentences):
            phrase = sentence_wait(sentence)
            later = sentences[i + 1:]
            if phrase and not (any(MOVED_RX.search(s) for s in sentences[i:])
                               or any(RUNS_RX.search(s) for s in later)):
                return phrase
    return None


def reason(phrase):
    try:
        with open(MESSAGE, encoding="utf-8") as fh:
            text = " ".join(fh.read().split())
    except (OSError, ValueError):
        text = FALLBACK
    return text + ' Matched: "' + phrase.strip() + '".'


def decide(payload):
    if not isinstance(payload, dict):
        return None
    tool = str(payload.get("tool_name") or "")
    inp = payload.get("tool_input")
    if not isinstance(inp, dict):
        return None
    if REMINDER_RX.match(tool):
        if inp.get("initiation") in ASKED_FOR:
            return None
    elif not POST_RX.match(tool):
        return None
    for key in TEXT_KEYS:
        value = inp.get(key)
        phrase = find_wait(value) if isinstance(value, str) else None
        if phrase:
            return {"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason(phrase),
            }}
    return None


def main() -> int:
    try:
        out = decide(json.load(sys.stdin))
    except Exception:
        return 0
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
