#!/usr/bin/env python3
"""PreToolUse deny: a chat post that says a rule, note or fix was recorded says where.

Ezra, 2026-12-07 22:58 PST, Machine Learning course project: "always say
where", after a reply said a rule had been added without naming the file,
repository or PR. The same night he asked "why do you keep doing that?" and
"stop making this mistake" when the project chat reported a standing rule as
saved "only in this project's memory": project memory is read by no other
project (shared/workflow/global-by-default.md).

Both misses are decidable from the post's text, paragraph by paragraph:

  1. A sentence says something was recorded (added, saved, recorded, wrote,
     stored, noted, encoded, codified, captured) and names what (a rule, note,
     fix, lesson, hook, guidance, instruction or memory), and its paragraph
     names no place: no `repo#N`, URL, Markdown link, file path, or memory.
  2. A sentence says a rule was recorded in project memory (or a
     /channel_private/ path) and its paragraph names no ai-config, psw or gha
     home for it.

DENIES an mcp__hearthbot__ post_message, reply, update_message, edit_message,
message_coordinator or message_thread (whose body is in `message`) whose text has either. Blockquotes,
fenced code and quotations are someone else's words and are skipped.
A negated claim ("I didn't save it") is still checked: saying where it is not
is cheap and the rule has no exception for it. ALLOW_UNPLACED_RULE_CLAIM=1
overrides. Fails open on any parse trouble.
"""
import json
import os
import re
import sys

OVERRIDE = "ALLOW_UNPLACED_RULE_CLAIM"
TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message"
    r"|message_coordinator|message_thread)$")
FENCE_RX = re.compile(r"^\s*(```|~~~)")
BLOCKQUOTE_RX = re.compile(r"^\s*>")
QUOTED_RX = re.compile(r'"[^"\n]*"|\u201c[^\u201d\n]*\u201d')
SENTENCE_SPLIT_RX = re.compile(r"(?<=[.!?])\s+|\n")
VERB_RX = re.compile(
    r"\b(?:add(?:ed|ing)?|sav(?:ed|ing)|record(?:ed|ing)|wr(?:ote|itten)|stor(?:ed|ing)"
    r"|noted|encod(?:ed|ing)|codif(?:ied|ying)|captur(?:ed|ing)|persist(?:ed|ing))\b",
    re.I)
NOUN_RX = re.compile(
    r"\b(?:rules?|notes?|fix(?:es)?|lessons?|hooks?|guidance|instructions?|memor(?:y|ies))\b",
    re.I)
WHERE_RX = re.compile(
    r"[\w.-]*#\d+"                       # repo#N, #N
    r"|https?://"                        # a URL
    r"|\]\("                             # a Markdown link
    r"|`[^`\n]*[/.][^`\n]*`"             # a path or file in inline code
    r"|\b[\w./-]+\.(?:md|py|ya?ml|qmd|csv|json|lua|R|sh|toml)\b"
    r"|\bproject memory\b|/channel_private/"
    r"|\bmemory (?:file|index|document)\b",
    re.I)
RULE_RX = re.compile(r"\b(?:standing )?rules?\b", re.I)
PROJECT_MEMORY_RX = re.compile(
    r"\b(?:project|this project's|the project's)\s+memory\b|/channel_private/|\bMEMORY\.md\b",
    re.I)
GLOBAL_HOME_RX = re.compile(r"ai-config|\b(?:psw|psc|gha)\b", re.I)

HERE = os.path.dirname(os.path.realpath(__file__))
MESSAGE = os.path.join(HERE, "messages", "no-unplaced-rule-claim-in-chat.md")
FALLBACK = (
    "[hook: no-unplaced-rule-claim-in-chat] Ezra, 2026-12-07: \"always say where\". "
    "Name the file, repository, PR or memory path, and record a standing rule in "
    "ai-config, not only project memory.")


def paragraphs(text):
    """Prose paragraphs, without fenced code, blockquotes or quotations."""
    out, current, fenced = [], [], False
    for line in text.split("\n"):
        if FENCE_RX.match(line):
            fenced = not fenced
            continue
        if fenced or BLOCKQUOTE_RX.match(line):
            continue
        if not line.strip():
            if current:
                out.append("\n".join(current))
            current = []
            continue
        current.append(QUOTED_RX.sub("Q", line))
    if current:
        out.append("\n".join(current))
    return out


def findings(text):
    """[(kind, sentence)] for each unplaced or memory-only rule claim."""
    found = []
    for para in paragraphs(text):
        for sentence in SENTENCE_SPLIT_RX.split(para):
            if not (VERB_RX.search(sentence) and NOUN_RX.search(sentence)):
                continue
            if (RULE_RX.search(sentence) and PROJECT_MEMORY_RX.search(sentence)
                    and not GLOBAL_HOME_RX.search(para)):
                found.append(("memory-only", sentence.strip()))
            elif not WHERE_RX.search(para):
                found.append(("no-where", sentence.strip()))
    return found


def reason(found):
    try:
        with open(MESSAGE, encoding="utf-8") as handle:
            text = handle.read().strip()
    except OSError:
        text = FALLBACK
    shown = "\n".join(f"  [{kind}] {sentence[:200]}" for kind, sentence in found[:5])
    return f"{text}\n\nFlagged:\n{shown}"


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
        found = findings(str(inp.get("text") or inp.get("message") or ""))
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
