#!/usr/bin/env python3
"""PreToolUse: posted text answers the questions it raises.

Ezra, 2026-12-02, on a review comment on lds#3507 that ended "Whether the
earlier findings are still open is not settled by this review.": "should we
apply psw rules to review comments (for example, to disallow sentence
structures like [that])?" The sentence makes a clause its subject, puts the
verb in the passive, names no actor, and reports a question as open instead
of answering it or saying who will. psw#734 added two sections for it:
"Make the actor the subject, not a clause" (Conciseness) and "Settle each
question you raise" (Writing for code review and software).

Blocks (deny) an outgoing reply, relay, PR body, review, or forge comment
holding either shape, outside quoted text (code, double quotes, blockquote
lines):

- a sentence that opens with "Whether", has no comma, and ends by calling
  the question open: "is not settled", "is unclear", "remains open", and the
  like;
- a phrase that hands the question to nobody in particular: "not settled by
  this review", "remains for the author to settle".

A clause that sets a condition and ends in a comma ("Whether or not the test
passes, we merge on Friday") is not the subject, so it passes. A wording
check; a paraphrase it does not recognise gets through. Fails open.
"""
import json
import os
import re
import sys

TOOL = re.compile(
    r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message|message_thread|message_coordinator)$"
    r"|^mcp__github__(?:add_issue_comment|update_issue_comment|add_reply_to_pull_request_comment"
    r"|add_comment_to_pending_review|pull_request_review_write|create_pull_request|update_pull_request"
    r"|issue_write)$")

QUOTED = re.compile(
    r"```.*?```|`[^`\n]*`|^[ \t]*>[^\n]*|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", re.S | re.M)

_OPEN = (
    r"(?:is|are|was|were|has been|have been|remains?)\s+(?:still\s+|yet\s+)?"
    r"(?:not\s+(?:yet\s+)?(?:settled|known|clear|decided|determined|resolved|verified|checked|decidable)"
    r"|unsettled|unclear|unknown|undecided|undetermined|unresolved|unverified|unchecked|undecidable|open"
    r"|an open question|left open)\b")
CLAUSAL = re.compile(
    r"(?:^|[.!?:][*_)]*\s+|^[ \t]*(?:[-*+]|\d+[.)])\s+)[*_]*Whether\b[^,.!?\n]*?\s" + _OPEN, re.M)
HANDOFF = re.compile(
    r"\bnot (?:been )?(?:settled|answered|resolved|decided) (?:by|in) (?:this|the) "
    r"(?:review|round|comment|reply|PR|pull request|pass)\b"
    r"|\bremains? for (?:the |a )?(?:author|maintainer|reviewer|user|someone|whoever|reader)s? to "
    r"(?:settle|decide|check|verify|confirm|resolve|answer)\b",
    re.I)

MESSAGE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages",
                       "no-unsettled-question-prose.md")
FALLBACK = ("[hook: no-unsettled-question-prose] This text reports a question as open, "
            "or makes a Whether clause its subject. Settle the question or name who will. "
            "See shared/writing/plain-prose.md.")


def reason():
    try:
        with open(MESSAGE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return FALLBACK


def unsettled(text: str) -> bool:
    bare = QUOTED.sub(" ", text)
    return bool(CLAUSAL.search(bare) or HANDOFF.search(bare))


def strings(value, depth=0):
    if isinstance(value, str):
        yield value
    elif depth < 4 and isinstance(value, dict):
        for item in value.values():
            yield from strings(item, depth + 1)
    elif depth < 4 and isinstance(value, list):
        for item in value:
            yield from strings(item, depth + 1)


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
    try:
        hit = any(unsettled(t) for t in strings(tool_input))
    except Exception:
        return 0
    if hit:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason(),
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
