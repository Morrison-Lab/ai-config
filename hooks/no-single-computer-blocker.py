#!/usr/bin/env python3
"""PreToolUse: do not wait on, or ask Ezra about, an unavailable device before trying another.

Ezra, 2026-12-04, "cai: when one computer is unavailable try another". A thread
requested Remote Control on the MacBook with the app closed, then waited for it
while cf463-02 was online and would have served. Ezra has three devices
(MacBook Pro, cf463-02, XPS8950); `list_devices` shows which are reachable.
shared/workflow/lab-operating-rules.md records the rule.

Denies an outgoing hearthbot message (post_message, message_thread,
message_coordinator, request_decision, post_widget) that says a device is
offline, closed or unreachable and then says the work is waiting on it or asks
Ezra to bring it back, unless the session transcript shows
`start_remote_control` aimed at two different devices (Mac, cf463-02, XPS).
The denial points at `list_devices` and `start_remote_control` on cf463-02,
which is usually online.

Why a hook that reads the transcript: the unavailability claim is a state
claim a wording check cannot judge alone, but "did this session try a second
device" is decidable from the tool calls. Quoted text (double quotes, fences,
blockquotes) mentions the words without making the claim. Fails open on any
parse trouble, including a missing transcript.
"""
import json
import re
import sys

TOOL = re.compile(
    r"^mcp__hearthbot__(?:post_message|edit_message|message_thread|message_coordinator|request_decision|post_widget)$")

QUOTED = re.compile(
    r"```.*?```|^>[^\n]*|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d|`[^`\n]*`", re.S | re.M)
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+|\n+")

DEVICE = (r"(?:MacBook(?: Pro)?|Mac|cf463-0\d|XPS(?:8950)?|laptop|(?:the|this|that|your) (?:computer|device|machine)|desktop app)")
DOWN = (r"(?:offline|closed|unreachable|unavailable|not (?:connected|reachable|online|running)|"
        r"isn'?t (?:connected|reachable|online|running)|can'?t (?:reach|connect)|couldn'?t (?:reach|connect)|"
        r"did not pick up|didn'?t pick up|is down|asleep|not responding)")
# The device and its state in one sentence, in either order.
UNAVAILABLE = re.compile(
    r"\b" + DEVICE + r"\b[^.!?\n]{0,60}?\b" + DOWN + r"\b"
    r"|\b" + DOWN + r"\b[^.!?\n]{0,40}?\b" + DEVICE + r"\b", re.I)
WAITING = re.compile(
    r"\b(?:waiting (?:on|for)|wait(?:s|ing)? until|until (?:it|the|your|you)|once (?:it|the|your|you)|"
    r"when (?:it|the|your|you)[^.!?\n]{0,30}(?:back|online|open|reconnect)|is back|comes? back|"
    r"come back|bring (?:it )?(?:back )?online|re-?open|open the (?:Claude )?(?:desktop )?app|"
    r"turn(?:ed)? (?:it )?on|reconnect|blocked|blocker|parked|can'?t (?:proceed|continue)|cannot (?:proceed|continue)|"
    r"(?:please|can you|could you|I need you to|you(?:'ll| will)? need to)\b[^.!?\n]{0,40}\b(?:open|start|turn|wake|connect|bring))\b",
    re.I)
# A message that names another computer with its result has tried it (ai-config#6499).
SECOND_TRIED = re.compile(
    r"\b(?:also tried|then tried|instead|fell back to|fall back to|used|ran (?:it )?on|started (?:a )?(?:session )?on)\b"
    r"[^.!?\n]{0,40}\b(?:MacBook|Mac|cf463-0\d|XPS)"
    r"|\bno other (?:computer|device|machine)\b|\bonly (?:computer|device|machine)\b", re.I)

TARGETS = {
    "mac": re.compile(r"/Users/|MacBook|\bMac\b", re.I),
    "cf463-02": re.compile(r"cf463-02|/home/morri313", re.I),
    "xps": re.compile(r"\bXPS", re.I),
}

REASON = (
    "[hook: no-single-computer-blocker] This message says a device is unavailable and that work waits on it "
    "or on Ezra, but this session has not tried a second device. Ezra, 2026-12-04: \"when one computer is "
    "unavailable try another.\" He has the MacBook Pro, cf463-02 and the XPS8950. Call "
    "mcp__hearthbot__list_devices, then start_remote_control on another reachable one (prefer cf463-02, "
    "/home/morri313/Documents/GitHub, which is usually online) before waiting or asking. "
    "Report in the past tense which device you used. shared/workflow/lab-operating-rules.md."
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


def claims_wait_on_down_device(text: str) -> bool:
    text = QUOTED.sub(" ", text)
    sentences = [s for s in SENTENCE_BREAK.split(text) if s.strip()]
    for i, sentence in enumerate(sentences):
        if not UNAVAILABLE.search(sentence):
            continue
        # The wait may be in the same sentence or the next one.
        if any(SECOND_TRIED.search(s) for s in sentences[max(i - 1, 0):i + 2]):
            return False
        if any(WAITING.search(s) for s in sentences[i:i + 2]):
            return True
    return False


def devices_tried(transcript_path: str) -> int:
    """Distinct devices that a start_remote_control call in this session was aimed at."""
    seen = set()
    with open(transcript_path, encoding="utf-8") as handle:
        for line in handle:
            if "start_remote_control" not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            content = (entry.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if (isinstance(block, dict) and block.get("type") == "tool_use"
                        and str(block.get("name", "")).endswith("start_remote_control")):
                    blob = json.dumps(block.get("input") or {})
                    for name, pattern in TARGETS.items():
                        if pattern.search(blob):
                            seen.add(name)
    return len(seen)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict) or not TOOL.search(str(payload.get("tool_name") or "")):
        return 0
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    if not any(claims_wait_on_down_device(t) for t in strings(tool_input)):
        return 0
    path = payload.get("transcript_path")
    if not path:
        return 0
    try:
        if devices_tried(path) >= 2:
            return 0
    except OSError:
        return 0
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON,
        }
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
