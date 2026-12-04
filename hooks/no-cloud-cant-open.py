#!/usr/bin/env python3
"""PreToolUse: do not report a page, host or file as unreachable from the cloud before trying Ezra's computers.

Ezra, 2026-12-04: "never say you can't open something from the cloud; always use
one of my computers instead." A cloud session's proxy blocks some hosts (403
from acm.org, reuters.com, stat.umn.edu) and has no browser, but his computers
(cf463-02 first, then the MacBook Pro and the XPS8950) reach them. The rule sits
in shared/workflow/lab-operating-rules.md, beside the unavailable-computer rule
that hooks/no-single-computer-blocker.py enforces.

Denies an outgoing hearthbot message (post_message, edit_message,
message_thread, message_coordinator, request_decision, post_widget) that says
a page, host or file cannot be opened, reached or fetched from the cloud
(a cloud session, the proxy, the sandbox, a 403 from the cloud), unless the
session transcript shows a `start_remote_control` call, which is the attempt
through one of his computers. The denial points at `list_devices` and
`start_remote_control` on cf463-02.

The attempt is decidable from the tool calls, the claim only from wording, so
the hook reads the transcript for the first and the message for the second.
Quoted text (double quotes, fences, blockquotes, backticks) mentions the words
without making the claim. Fails open on any parse trouble, including a missing
transcript.
"""
import json
import re
import sys

TOOL = re.compile(
    r"^mcp__hearthbot__(?:post_message|edit_message|message_thread|message_coordinator|request_decision|post_widget)$")

QUOTED = re.compile(
    r"```.*?```|^>.*$|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d|`[^`\n]*`", re.S | re.M)
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+|\n+")

CLOUD = (r"(?:(?:from|in|inside|on) (?:the|this|a|my) (?:cloud|sandbox|container)(?: (?:session|container|sandbox|environment))?|"
         r"cloud (?:session|proxy|container|sandbox|network|environment)|"
         r"(?:from|by|through) (?:the|this) (?:agent |egress |cloud )?(?:proxy|sandbox)|"
         r"the (?:agent |egress )?proxy|egress)")
CANT = (r"(?:can'?t|cannot|couldn'?t|could not|unable to|not able to|isn'?t able to|wasn'?t able to|failed to|"
        r"won'?t be able to|blocked from|no way to)")
ACT = r"(?:open|reach|access|fetch|load|read|download|view|get to|connect to|browse|render|see|retrieve)"
# "can't open X from the cloud", in either order, in one sentence.
CANT_OPEN = re.compile(
    r"\b" + CANT + r"\b[^!?\n]{0,40}?\b" + ACT + r"\b[^!?\n]{0,80}?\b" + CLOUD + r"\b"
    r"|\b" + CLOUD + r"\b[^!?\n]{0,60}?\b(?:" + CANT + r"|blocks?|blocked|refuses?|denies|denied|returns? (?:a )?40[137])\b",
    re.I)
HTTP_BLOCK = re.compile(
    r"\b40[137]\b[^!?\n]{0,60}\b" + CLOUD + r"\b|\b" + CLOUD + r"\b[^!?\n]{0,60}\b40[137]\b", re.I)
# A message that reports its own attempt on one of his computers has made it.
TRIED = re.compile(
    r"\b(?:tried|ran|used|fetched|opened|started|read it|got it|loaded)\b[^!?\n]{0,50}"
    r"\b(?:cf463-0\d|MacBook|Mac|XPS|Remote Control|Ezra'?s (?:computer|machine|device))\b", re.I)

REASON = (
    "[hook: no-cloud-cant-open] This message says something cannot be opened or reached from the cloud, "
    "but this session has not tried one of Ezra's computers. Ezra, 2026-12-04: \"never say you can't open "
    "something from the cloud; always use one of my computers instead.\" Call mcp__hearthbot__list_devices, "
    "then start_remote_control on cf463-02 (/home/morri313/Documents/GitHub; fall back to the MacBook Pro or "
    "the XPS8950) and fetch the page, host or file there, with curl, since threads use no browser. "
    "Report in the past tense which computer you used. shared/workflow/lab-operating-rules.md."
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


def claims_cant_open_from_cloud(text: str) -> bool:
    text = QUOTED.sub(" ", text)
    sentences = [s for s in SENTENCE_BREAK.split(text) if s.strip()]
    for i, sentence in enumerate(sentences):
        if not (CANT_OPEN.search(sentence) or HTTP_BLOCK.search(sentence)):
            continue
        if any(TRIED.search(s) for s in sentences[max(i - 1, 0):i + 2]):
            continue
        return True
    return False


def tried_a_computer(transcript_path: str) -> bool:
    """True when a start_remote_control call appears in this session's tool calls."""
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
                    return True
    return False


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
    if not any(claims_cant_open_from_cloud(t) for t in strings(tool_input)):
        return 0
    path = payload.get("transcript_path")
    if not path:
        return 0
    try:
        if tried_a_computer(path):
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
