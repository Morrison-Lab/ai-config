#!/usr/bin/env python3
"""PreToolUse: deny a thread-visible post while a decision card waits for an answer.

Ezra, 2026-11-19: "if you want to post something after a card, delete the card
and repost it last". Covers the TOOL list (an edit changes height too).
Open: a request_decision whose own tool_result names its message_id. Closed: a
close_decision with that id whose tool_result is not an error; a
`decision_id=<id>` in any non-assistant record (the tap wake; a quoting tool
result errs toward allowing); or a later wake, not a tool result, carrying the
person's typed message. A deny since the state is decidable (ai-config#4741).
Layers: lab-operating-rules.md, adversarial-reviewer.md. ALLOW_POST_UNDER_CARD=1
overrides. Fails open on parse trouble.

A card question already posted twice since the person last answered is not
posted a third time, and the deny stops suggesting a withdrawal (ai-config#6487:
one card posted three times in a few minutes, each one a notification).
"""
import json
import os
import re
import sys
from collections import Counter

MESSAGES = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages")
MAX_POSTS = 2
OVERRIDE = "ALLOW_POST_UNDER_CARD"
TOOL = re.compile(
    r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message|"
    r"update_progress_checklist|post_widget|request_decision)$")
REQUEST = re.compile(r"^mcp__hearthbot__request_decision$")
CLOSE = re.compile(r"^mcp__hearthbot__close_decision$")
MESSAGE_ID = re.compile(r'"message_id"\s*:\s*"(cmsg_[A-Za-z0-9]+)"')
CHOSEN = re.compile(r"decision_id=(cmsg_[A-Za-z0-9]+)")
# A wake carrying the person's own typed message: <message ... from="human" trust="principal">.
# Raw transcript lines hold it JSON-escaped, so the quotes may carry a backslash.
HUMAN = re.compile(r'from=\\?"human\\?"[^>]*trust=\\?"principal\\?"')

REASON = (
    "[hook: no-post-under-open-card] Decision card {card} is still waiting for an answer, and this "
    "call would put something under it, so the card moves under Ezra's tap (2026-11-19).\n"
    "Keep the card last: mcp__hearthbot__close_decision (message_id {card}, no `chose`), make this post, "
    "then mcp__hearthbot__request_decision again as the turn's last thread-visible call. "
    "ALLOW_POST_UNDER_CARD=1 overrides."
)


def read_text(path):
    try:  # the whole file: a card closed past any cutoff would stay open for good
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except (OSError, TypeError, ValueError):
        return ""


def message(name, **values):
    text = read_text(os.path.join(MESSAGES, name))
    for key, value in values.items():
        text = text.replace("{" + key + "}", str(value))
    return text.strip()


def question_of(tool_input):
    question = tool_input.get("question") if isinstance(tool_input, dict) else None
    return " ".join(question.split()) if isinstance(question, str) else ""


def blocks(node):
    """Yield every dict with a `type` key nested anywhere in a parsed transcript line."""
    if isinstance(node, dict):
        if "type" in node:
            yield node
        for value in node.values():
            yield from blocks(value)
    elif isinstance(node, list):
        for value in node:
            yield from blocks(value)


def result_text(block) -> str:
    content = block.get("content")
    if isinstance(content, list):
        return "\n".join(str(c.get("text") or "") for c in content if isinstance(c, dict))
    return content if isinstance(content, str) else ""


def scan_cards(transcript: str):
    """Return (open cards, posts).

    open cards: [(id, question)] opened by request_decision and not closed since, in order.
    posts: how many cards each question has had since the person last answered or wrote.
    """
    requests = {}
    posts = Counter()
    close_ids = {}
    opened = []
    closed = set()
    for line in transcript.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        for block in blocks(record):
            kind = block.get("type")
            if kind == "tool_use":
                name = str(block.get("name") or "")
                if REQUEST.search(name):
                    requests[block.get("id")] = question_of(block.get("input"))
                elif CLOSE.search(name):
                    card = (block.get("input") or {}).get("message_id")
                    if isinstance(card, str):
                        close_ids[block.get("id")] = card
            elif kind == "tool_result" and not block.get("is_error"):
                if block.get("tool_use_id") in close_ids:
                    closed.add(close_ids[block.get("tool_use_id")])
                if block.get("tool_use_id") in requests:
                    m = MESSAGE_ID.search(result_text(block))
                    if m:
                        question = requests[block.get("tool_use_id")]
                        opened.append((m.group(1), question))
                        posts[question] += 1
        # The tap wake can be any non-assistant record type (measured 2026-11-19).
        if not (isinstance(record, dict) and record.get("type") == "assistant"):
            tapped = CHOSEN.findall(line)
            closed.update(tapped)
            is_result = any(b.get("type") == "tool_result" for b in blocks(record))
            typed = not is_result and HUMAN.search(line)  # a typed answer, not a quoted one
            if typed:
                closed.update(card for card, _question in opened)
            if typed or tapped:
                posts.clear()
    return [c for c in opened if c[0] not in closed], posts


def denial(payload: dict):
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict) \
            or not TOOL.search(str(payload.get("tool_name") or "")):
        return None
    still_open, posts = scan_cards(read_text(payload.get("transcript_path")))
    if still_open:
        card, question = still_open[-1]
        if question and posts[question] >= MAX_POSTS:
            return message("no-post-under-open-card-reposted.md", card=card, count=posts[question])
        return REASON.format(card=card)
    if REQUEST.search(payload["tool_name"]):
        question = question_of(payload.get("tool_input"))
        if question and posts[question] >= MAX_POSTS:
            return message("no-post-under-open-card-third.md", count=posts[question])
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    try:
        reason = denial(payload)
    except Exception:  # fail open: a hook bug must never block a reply
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
