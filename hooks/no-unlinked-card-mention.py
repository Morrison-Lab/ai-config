#!/usr/bin/env python3
"""PreToolUse block: a project-chat post names a decision card without linking it.

On 2026-12-24 a thread answered "ww" with "Tap my card in this thread" for a
card it had posted a day earlier. Ezra: "always reprint cards or link to them".
A reader on a phone cannot find a card that is hours up the thread.
no-unlinked-thread-pointer.py covers threads, and "in this thread" is not a
pointer there, so the phrase went out.

Scope: the user-visible reply tools (`post_message`, `reply`, `update_message`,
`edit_message`).

What counts:
  - A card is named by a determiner and "card" ("my card", "the open card",
    "both cards", with at most three words between) or by its kind
    ("decision card", singular). "Decision cards" in general names no card,
    and neither does "that needs a card": an article between the two words
    starts a new phrase. For the same reason "a card" and "an open card" pass
    on purpose: they usually speak of cards in general, so only "a decision
    card" and the other kinds count after "a" or "an".
  - A link to the card is the two-part message form,
    `(#cmsg_<thread>/cmsg_<card>)`, or a URL that names both the thread
    and the card. A link that names only the thread, in either form, opens
    the thread and not the card, so it does not count.
  - The unit is one paragraph or one list item, as in
    no-unlinked-thread-pointer.py.
  - Other cards (a flash card, a credit card, a draft card's kin) pass through
    NOT_DECISION, unless the phrase itself says "decision" or "approval".
  - Fenced code and inline code spans are removed first.

Reprinting satisfies the rule with no post at all: withdraw the old card with
`close_decision` and call `request_decision` again, which carries the question.
ALLOW_UNLINKED_CARD=1 overrides. Fails open on any parse trouble.
"""
import json
import os
import re
import sys

REPLY_TOOL = re.compile(r"(^|__)(reply|post_message|update_message|edit_message)$")
FENCE = re.compile(
    r"^ {0,3}(```+|~~~+).*?(?:^ {0,3}\1[`~]*[ \t]*$|\Z)", re.M | re.S)
INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", re.S)
CARD = re.compile(
    r"\b(?:(?:my|the|this|that|its|their|your|each|either|both|one|two|three)"
    r"(?: (?!(?:an?|the|no|any|every|each|this|that) )[\w#'-]+){0,3}? cards?|(?:an? )?(?:decision|approval|multiple-choice)"
    r" card)\b(?!-)", re.I)
DECISION = {"decision", "approval"}
NOT_DECISION = {"flash", "index", "credit", "debit", "gift", "report", "score",
                "business", "id", "graphics", "video", "sim", "sd", "memory",
                "network", "post", "library", "status", "draft", "review",
                "settings", "helpline", "info", "summary", "value", "bootstrap",
                "bslib", "quarto", "playing"}
CARD_LINK = re.compile(r"\(#cmsg_\w+/cmsg_\w+\)|https?://[^\s)]*\bcmsg_\w+[^\s)]*\bcmsg_\w+")
UNIT_BREAK = re.compile(r"\n[ \t]*\n|\n(?=(?:[-*+]|\d+[.)])[ \t])")

# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
DENY_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                         "messages", "no-unlinked-card-mention.md")
DENY_FALLBACK = ('This post names a decision card ("{phrase}") without '
                 "linking it. Reprint the card, or link it as "
                 "[text](#cmsg_<thread id>/cmsg_<card id>).")


def deny_text(phrase: str) -> str:
    """The deny text from DENY_FILE, or DENY_FALLBACK if unreadable."""
    try:
        with open(DENY_FILE, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        text = DENY_FALLBACK
    return text.replace("{phrase}", phrase)


def unlinked_card(text: str):
    """The first card phrase in a unit with no link to a card, or None."""
    text = FENCE.sub(" ", text.replace("\r\n", "\n"))
    for unit in UNIT_BREAK.split(text):
        unit = INLINE_CODE.sub(" ", unit)
        if CARD_LINK.search(unit):
            continue
        for m in CARD.finditer(unit):
            words = {w.lower() for w in m.group(0).split()}
            if DECISION & words or not NOT_DECISION & words:
                return m.group(0)
    return None


def main() -> int:
    if os.environ.get("ALLOW_UNLINKED_CARD") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict):
        return 0
    if not REPLY_TOOL.search(str(payload.get("tool_name") or "")):
        return 0
    tool_input = payload.get("tool_input")
    text = tool_input.get("text") if isinstance(tool_input, dict) else None
    if not isinstance(text, str):
        return 0
    phrase = unlinked_card(text)
    if not phrase:
        return 0
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": deny_text(phrase),
        }
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
