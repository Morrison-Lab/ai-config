#!/usr/bin/env python3
"""PreToolUse deny: a prerequisite goes before the list it gates, not after it.

Ezra, 2026-12-07 22:48 PST, Machine Learning course project: "why didn't you
put this paragraph before the previous one?", about a reply that listed PRs
to merge and then added "merge mcs#242 first" in a paragraph below the list.
A reader works down a list as it is written, so a prerequisite stated after
it is read after the steps it gates have already been done. The project chat
had copied the order of a thread's report; relaying a report is no exception.

Decidable from the post's text: after the last list item (a line opening
with "-", "*", "+" or "1." / "1)"), a prose line states a prerequisite:

  * an action verb (merge, land, run, install, approve, finish, apply, open,
    review, read, fetch, complete, restart, update, rebase, wait for, do)
    followed in the same clause by "first" that ends the clause
    ("merge mcs#242 first.", "land it first, then ...");
  * a line opening with "First," or "First:"; or
  * "before any/all/each of these|those|them|the above" or
    "before these|those|the above steps|items|merges|PRs".

"The first PR merged." does not match: "first" there does not end its
clause. DENIES an mcp__hearthbot__ post_message, reply, update_message,
edit_message, message_coordinator or message_thread (whose body is in `message`) with such a line.
Fenced code and blockquotes are skipped. The fix is to move the line above
the list. ALLOW_TRAILING_PREREQUISITE=1 overrides. Fails open on any parse
trouble.
"""
import json
import os
import re
import sys

OVERRIDE = "ALLOW_TRAILING_PREREQUISITE"
TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message"
    r"|message_coordinator|message_thread)$")
FENCE_RX = re.compile(r"^\s*(```|~~~)")
BLOCKQUOTE_RX = re.compile(r"^\s*>")
LIST_ITEM_RX = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")
CONTINUATION_RX = re.compile(r"^\s{2,}\S")
PREREQ_RX = re.compile(
    r"\b(?:merge|land|run|install|approve|finish|apply|open|review|read|fetch|complete"
    r"|restart|update|rebase|wait\s+for|do)\b[^.\n;]{0,80}?\bfirst\b(?!-)"
    r"(?=\s*(?:[.,;:!)]|$|-{2,3}|\u2014|\b(?:then|so|because|since|or|and\s+then)\b))"
    r"|^\W*first\s*[,:]"
    r"|\bbefore\s+(?:any|all|each|either|both)\s+of\s+(?:these|those|them|the\s+above)\b"
    r"|\bbefore\s+(?:these|those|the\s+above)\s+(?:steps|items|merges|PRs)\b",
    re.I | re.M)
HERE = os.path.dirname(os.path.realpath(__file__))
MESSAGE = os.path.join(HERE, "messages", "no-trailing-prerequisite-in-chat.md")
FALLBACK = (
    "[hook: no-trailing-prerequisite-in-chat] A prerequisite goes before the list it "
    "gates (Ezra, 2026-12-07). Move this line above the list.")


def trailing_prerequisites(text):
    """Prose lines after the last list item that state a prerequisite."""
    lines, fenced, kept = text.split("\n"), False, []
    for line in lines:
        if FENCE_RX.match(line):
            fenced = not fenced
            continue
        if fenced or BLOCKQUOTE_RX.match(line):
            continue
        kept.append(line)
    last_item = max((i for i, ln in enumerate(kept) if LIST_ITEM_RX.match(ln)), default=None)
    if last_item is None:
        return []
    out = []
    for line in kept[last_item + 1:]:
        if CONTINUATION_RX.match(line):
            continue  # still part of the last list item
        if PREREQ_RX.search(line):
            out.append(line.strip())
    return out


def reason(found):
    try:
        with open(MESSAGE, encoding="utf-8") as handle:
            text = handle.read().strip()
    except OSError:
        text = FALLBACK
    shown = "\n".join(f"  {line[:200]}" for line in found[:5])
    return f"{text}\n\nAfter the list:\n{shown}"


def main() -> int:
    if os.environ.get(OVERRIDE) == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
        if not TOOL_RX.match(str(payload.get("tool_name") or "")):
            return 0
        inp = payload.get("tool_input")
        if not isinstance(inp, dict):
            return 0
        found = trailing_prerequisites(str(inp.get("text") or inp.get("message") or ""))
    except Exception:
        return 0
    if found:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason(found),
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
