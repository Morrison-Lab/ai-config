#!/usr/bin/env python3
"""PreToolUse warning: a post says a link target never existed, with no history search behind it.

ai-config#6560. Ezra, 2026-12-08: "are you sure? did you check mds and mcs
history?" An issue said two mds links pointed at mcs ids that "never existed",
after a search of mcs alone. mds itself had defined both ids, so the fix was to
repoint the links. The rule is in shared/workflow/verify-the-right-artifact.md,
"A link target is a lookup with two candidate holders".

Warns when a sentence of a posted body says a link target (an anchor, a section
id, an id beside the word "link", a label such as `def-mean`, or a `page.html#id`)
does not exist or never did, and no earlier command in the session searched
history for it. A search is `git log` with `-S` or `-G`; when the sentence names
the id, the search has to name it too.

It reads project posts, GitHub MCP calls, and `gh` commands that post a comment
or open an issue or a pull request.

Why not deny: the claim can be true, and a search made in another session is invisible here (ai-config#6560).

It cannot tell which repository a search ran in, so the note names both. A
session with no readable transcript gets the note every time. A missing commit
SHA is a different claim (ai-config#3666). Fails open: trouble prints a line to
stderr and adds nothing.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))

# The note's text lives in hooks/messages/ (shared/coding/prose-in-files.md).
MESSAGE = os.path.join(HERE, "messages", "warn-link-target-nonexistence.md")
SLUG = re.compile(
    r"\b(?:(?:sec|def|thm|lem|cor|prp|cnj|exm|exr|sol|rem|fig|tbl|eq|lst|nte|tip|wrn)-[\w-]*\w"
    r"|(?<=\.html#)[\w-]+)")
TARGET = re.compile(
    r"\blink\s+targets?\b|\banchors?\b|\b(?:section|heading|div|crossref)\s+ids?\b"
    r"|\blink\w*\b.*\bids?\b|\bids?\b.*\blink\w*\b", re.I)
GONE = re.compile(
    r"\b(?:never\s+existed|exists?\s+nowhere|no\s+longer\s+exists?"
    r"|(?:do|does|did)(?:\s+not|n't)\s+exist|(?:was|were)\s+never\s+defined"
    r"|(?:is|are)\s+(?:defined\s+nowhere|not\s+defined\s+anywhere))\b", re.I)
FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,}).*?^[ \t]*\1", re.S | re.M)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n\s*\n|\n(?=\s*[-*] )")
HISTORY_SEARCH = re.compile(r"\bgit\b[^\n;|&]*\blog\b[^\n;|&]*\s-[SG]")


def posted_bodies(payload):
    """Every text the call would post."""
    from sibling import load_sibling
    tool = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input") or {}
    if tool.startswith("mcp__hearthbot__"):  # a post, an edit, or a message to another thread
        return [str(tool_input.get("text") or "")]
    posts = load_sibling(__file__, "no-unlinked-style-guide-citation.py")
    if posts is None:
        return []
    if tool.startswith("mcp__github__"):
        return list(posts.strings(tool_input))
    # That hook reads comments only; this claim is also made in new issues and pull requests.
    posts.GH_POST = posts.GH_POST | {("issue", "create"), ("pr", "create")}
    posts.API_PATH = re.compile(posts.API_PATH.pattern + r"|(?:^|/)repos/[^/]+/[^/]+/(?:issues|pulls)/?$")
    return posts.bash_bodies(str(tool_input.get("command") or ""),
                             str(payload.get("cwd") or os.getcwd()))


def claims(body):
    """(sentence, ids it names) for each claim that a link target does not exist."""
    for sentence in SENTENCE_END.split(FENCE.sub(" ", body)):
        flat = " ".join(sentence.split())
        ids = set(SLUG.findall(flat))
        if GONE.search(flat) and (ids or TARGET.search(flat)):
            yield flat, ids


def history_searches(path):
    """The commands in the transcript that search Git history for a string."""
    if not path or not os.path.isfile(path):
        return []
    found = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"tool_use"' not in line:
                continue
            content = (json.loads(line).get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                command = (block.get("input") or {}).get("command") if isinstance(block, dict) else None
                if isinstance(command, str) and HISTORY_SEARCH.search(command):
                    found.append(command)
    return found


def main():
    try:
        payload = json.load(sys.stdin)
        found = [claim for body in posted_bodies(payload) for claim in claims(body)]
        searches = history_searches(payload.get("transcript_path")) if found else []
        unbacked = [sentence for sentence, ids in found
                    if not searches or not all(any(i in command for command in searches) for i in ids)]
        if unbacked:
            with open(MESSAGE, encoding="utf-8") as fh:
                note = fh.read().rstrip("\n").replace("{sentence}", unbacked[0][:200])
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "additionalContext": note}}))
    except Exception as exc:  # fail open: a note must never break a tool call
        print(f"warn-link-target-nonexistence: could not check ({exc!r})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
