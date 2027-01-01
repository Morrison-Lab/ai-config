#!/usr/bin/env python3
"""PreToolUse: do not wait on, or ask Ezra about, an unavailable device before trying another.

Ezra, 2026-12-04, "cai: when one computer is unavailable try another". A thread
requested Remote Control on the MacBook with the app closed, then waited for it
while cf463-02 was online and would have served. Ezra has three devices
(MacBook Pro, cf463-02, XPS8950); `list_devices` shows which are reachable.
shared/workflow/lab-operating-rules.md records the rule.

Denies an outgoing hearthbot message (post_message, message_thread,
message_coordinator, request_decision, post_widget) that says one of those
computers is offline, asleep or unreachable (`DOWN`) and, in that sentence or the
next, that the work is parked or waits for it (`PARKED`). The message passes when

  - the recorded `start_remote_control` calls and the message together name two
    computers, since the rule asks the report to name each one with its result; or
  - it says what another place to run the step could not do, or that no other can (`ELSEWHERE`).

Both patterns are narrow on purpose: "I closed the XPS issue. Waiting on CI" and "the
Mac was asleep and is back" have the same words (ai-config#6499). Whether each result
is given, and true, is left to the reviewer. Quoted text mentions the words without
making the claim. In a project thread, which has no transcript, the calls come from the
thread's own record, which starts again at each message from the person. Fails open on any parse trouble.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from call_ledger import evidence_path  # noqa: E402
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

TOOL = re.compile(
    r"^mcp__hearthbot__(?:post_message|edit_message|message_thread|message_coordinator|request_decision|post_widget)$")

QUOTED = re.compile(
    r"```.*?```|^>[^\n]*|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d|`[^`\n]*`", re.S | re.M)
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+|\n+")

DEVICE = r"(?:MacBook(?: Pro)?|Mac|cf463-0\d|XPS(?:8950)?|desktop app)"
NAME_IN_CODE = re.compile(r"`([\w./-]+(?: [\w./-]+)?)`")  # one or two words: a name, not a quote
DOWN = re.compile(
    r"\b" + DEVICE + r"(?: app)?(?:\s+is|'s|\u2019s)\s+(?:still\s+|currently\s+|now\s+)?"
    r"(?:offline|closed|asleep|down|unreachable|unavailable|not (?:connected|reachable|online|responding))\b"
    r"|\b" + DEVICE + r"(?: app)?\s+isn['\u2019]t\s+(?:connected|reachable|available|online|responding)\b"
    r"|\b" + DEVICE + r"\s+(?:did not|didn['\u2019]t) pick up\b", re.I)
PARKED = re.compile(
    r"\b(?<!nothing is )(?<!not )(?<!not a )(?:parked|blocked|blocker)\b"
    r"|\bwait(?:ing)? (?:on|for|until) (?:it|you|the (?:computer|device|" + DEVICE + r"))\b"
    r"|\bso (?:I am|I'm|I\u2019m|this is) waiting\b"
    r"|\b(?:can['\u2019]t|cannot) (?:continue|proceed)\b|\bbring (?:it|(?:the |your )?" + DEVICE + r") back\b"
    r"|\b(?:until|once|when) (?:it(?: is|'s|\u2019s| comes)? (?:back|awake|reconnects)"
    r"|(?:the |your )?" + DEVICE + r"(?: is|'s|\u2019s| comes)? (?:back|online|awake|open|reconnects))\b"
    r"|\bturn it (?:back )?on\b|\b(?:please|you) (?:open|start|wake|reconnect) it\b"
    r"|\b(?:open|start|wake|turn on|reconnect) (?:the (?:Claude |desktop )?app|(?:the |your )?" + DEVICE + r")\b", re.I)
ELSEWHERE = re.compile(
    r"\b(?:no other|another|any other|other) (?:computers?|devices?|machines?)\b|\bnothing else can\b"
    r"|\bonly (?:on|there|computer|device|machine)\b"
    r"|\b(?:cloud session|runner|cluster|head node|lab box|csci-[\w-]+)\b[^.!?\n]{0,40}?"
    r"\b(?:can['\u2019]t|cannot|could not|couldn['\u2019]t|did not|didn['\u2019]t|has no|lacks|failed|refused|got|returned|timed out)\b", re.I)

TARGETS = {
    "mac": re.compile(r"/Users/|MacBook|\bMac\b", re.I),
    "cf463-01": re.compile(r"cf463-01", re.I),
    "cf463-02": re.compile(r"cf463-02|/home/morri313", re.I),
    "xps": re.compile(r"\bXPS", re.I),
}

REASON = (
    "[hook: no-single-computer-blocker] This message parks work on one computer and names no other. Ezra, "
    "2026-12-04: \"when one computer is unavailable try another.\" Call mcp__hearthbot__list_devices, then "
    "start_remote_control on another reachable one (prefer cf463-02, /home/morri313/Documents/GitHub, which is "
    "usually online), and say which one you used. If the others failed too, name each one with what it returned. "
    "If the step can run nowhere else, say \"no other computer can do it\" and why. "
    "shared/workflow/lab-operating-rules.md."
)


def strings(value, depth=0):
    if isinstance(value, str):
        yield value
    elif depth < 4 and isinstance(value, dict):
        for item in value.values():
            yield from strings(item, depth + 1)
    elif depth < 4 and isinstance(value, list):
        for item in value:
            yield from strings(item, depth + 1)


def own_words(text: str) -> str:
    """TEXT without what it quotes, but with a short name in backticks kept."""
    return QUOTED.sub(" ", NAME_IN_CODE.sub(r"\1", text))


def parks_work(text: str) -> bool:
    """Whether TEXT says that a computer is down and that the work waits for it."""
    sentences = [s for s in SENTENCE_BREAK.split(text) if s.strip()]
    return any(DOWN.search(sentence) and PARKED.search(" ".join(sentences[i:i + 2]))
               for i, sentence in enumerate(sentences))


def devices_in(text: str) -> set:
    return {name for name, pattern in TARGETS.items() if pattern.search(text)}


def devices_started(path: str) -> set:
    """The computers that start_remote_control calls in the record at PATH aimed at."""
    seen = set()
    for entry in transcript_records(path):
        content = (entry.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if (isinstance(block, dict) and block.get("type") == "tool_use"
                    and str(block.get("name", "")).endswith("start_remote_control")):
                seen |= devices_in(json.dumps(block.get("input") or {}))
    return seen


def parked_on_one(payload) -> bool:
    if not TOOL.search(str(payload.get("tool_name") or "")):
        return False
    texts = [own_words(text) for text in strings(payload.get("tool_input"))]
    if not any(parks_work(text) for text in texts):
        return False
    whole = "\n".join(texts)
    record = evidence_path(payload)
    started = devices_started(record) if record and os.path.exists(record) else set()
    return not ELSEWHERE.search(whole) and len(started | devices_in(whole)) < 2


def main() -> int:
    try:
        denies = parked_on_one(json.load(sys.stdin))
    except Exception as exc:
        print(f"no-single-computer-blocker: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    if denies:
        json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                          "permissionDecision": "deny",
                                          "permissionDecisionReason": REASON}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
