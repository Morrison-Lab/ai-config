#!/usr/bin/env python3
"""PreToolUse warning: a post says a link target or a commit never existed, with no lookup behind it.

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

Warns too when a sentence says a commit SHA does not exist, or was made up, and
no earlier command or call asked the forge for that SHA (ai-config#3666). Three
such claims, one of them told to the user, rested on `git cat-file` or `git log`
in a clone that did not hold the commit. A sentence that speaks of the clone
("not in this clone", "locally") passes.

It reads project posts, GitHub MCP calls, and `gh` commands that post a comment
or open an issue or a pull request.

Why not deny: the claim can be true, and a search made in another session is invisible here (ai-config#6560).

It cannot tell which repository a search ran in, so the note names both. A
session with no readable transcript gets the note every time. Fails open:
trouble prints a line to stderr and adds nothing.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

# The note's text lives in hooks/messages/ (shared/coding/prose-in-files.md).
MESSAGE = os.path.join(HERE, "messages", "warn-link-target-nonexistence.md")
COMMIT_MESSAGE = os.path.join(HERE, "messages", "warn-commit-nonexistence.md")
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
# A digit and a letter are both required, so neither a run id nor a word such as "defaced" is a SHA.
SHA = re.compile(r"\b(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b")
COMMIT_GONE = re.compile(
    GONE.pattern + r"|\bno\s+such\s+commit\b|\bnot\s+a\s+real\s+commit\b"
    r"|\b(?:is|was|are|were)\s+(?:fabricated|invented|made[- ]up|hallucinated|not\s+real)\b", re.I)
LOCAL = re.compile(r"\b(?:clone|checkout|worktree|local(?:ly)?)\b", re.I)
FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,}).*?^[ \t]*\1", re.S | re.M)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n\s*\n|\n(?=\s*[-*] )")
HISTORY_SEARCH = re.compile(r"\bgit\b[^\n;|&]*\blog\b[^\n;|&]*\s-[SG]")
# `gh api .../commits/<sha>` (also under `git/` and `pulls/N/`), or a fetch of the SHA itself.
FORGE_COMMIT = re.compile(r"\bcommits?/|\bgit\b[^\n;|&]*\bfetch\b")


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


def commit_claims(body):
    """(sentence, SHAs it names) for each claim that a commit does not exist anywhere."""
    for sentence in SENTENCE_END.split(FENCE.sub(" ", body)):
        flat = " ".join(sentence.split())
        shas = set(SHA.findall(flat))
        if shas and COMMIT_GONE.search(flat) and not LOCAL.search(flat):
            yield flat, shas


def forge_lookup(name, tool_input):
    """The text of a call that asks the forge for a commit, else None."""
    if name.startswith("mcp__github__") and name.endswith("get_commit"):
        return str(tool_input.get("sha") or "")
    command = tool_input.get("command")
    return command if isinstance(command, str) and FORGE_COMMIT.search(command) else None


def lookups(path):
    """(commands that search Git history for a string, calls that ask the forge for a commit)."""
    if not path or not os.path.isfile(path):
        return [], []
    searches, asked = [], []
    for entry in transcript_records(path):
        content = (entry.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            tool_input = block.get("input") or {}
            command = tool_input.get("command")
            if isinstance(command, str) and HISTORY_SEARCH.search(command):
                searches.append(command)
            asked.append(forge_lookup(str(block.get("name") or ""), tool_input))
    return searches, [text for text in asked if text]


def note(path, sentence):
    with open(path, encoding="utf-8") as fh:
        return fh.read().rstrip("\n").replace("{sentence}", sentence[:200])


def main():
    try:
        payload = json.load(sys.stdin)
        bodies = posted_bodies(payload)
        found = [claim for body in bodies for claim in claims(body)]
        commits = [claim for body in bodies for claim in commit_claims(body)]
        searches, asked = lookups(payload.get("transcript_path")) if found or commits else ([], [])
        unbacked = [sentence for sentence, ids in found
                    if not searches or not all(any(i in command for command in searches) for i in ids)]
        # Seven characters, since the claim and the lookup can abbreviate the SHA differently.
        unasked = [sentence for sentence, shas in commits
                   if not all(any(sha[:7] in text for text in asked) for sha in shas)]
        notes = [note(MESSAGE, s) for s in unbacked[:1]] + [note(COMMIT_MESSAGE, s) for s in unasked[:1]]
        if notes:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "additionalContext": "\n\n".join(notes)}}))
    except Exception as exc:  # fail open: a note must never break a tool call
        print(f"warn-link-target-nonexistence: could not check ({exc!r})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
