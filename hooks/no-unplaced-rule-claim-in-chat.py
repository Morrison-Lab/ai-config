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
     fix, lesson, hook, guidance, instruction or memory), or says in the first
     person that it remembered something, or promises in the first person to
     record, save or note something later, and its paragraph names no place:
     no `repo#N`, URL, Markdown link or file path. "Project memory" and "the
     memory index" are not places (Ezra, 2026-12-15, "insufficient", after
     "The earlier rule went into this project's memory index"); a memory note
     counts by its path, such as `/channel_private/notes.md`.
  2. A sentence says something was recorded in project memory (or the memory
     index, MEMORY.md or a /channel_private/ path), its paragraph names a
     rule, and the paragraph links no ai-config, psw, psc or gha PR, issue or
     URL for it. The bare word "ai-config" is not a link.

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
    r"|noted|encod(?:ed|ing)|codif(?:ied|ying)|captur(?:ed|ing)|persist(?:ed|ing)"
    r"|went into|put (?:it|that|this|the \w+) (?:in|into))\b",
    re.I)
# "updated", "logged", "filed" and "banked" also report ordinary work
# ("I updated the hook"), so they count only with memory as their object.
MEMORY_VERB_RX = re.compile(
    r"\b(?:updated|logged|filed|banked)\s+(?:(?:it|that|this)\s+(?:in|into|to)\s+)?"
    r"(?:the\s+|my\s+|project\s+|this\s+project's\s+)?memor(?:y|ies)\b"
    # "memory limit", "memory leak": the word modifies another noun, so it is
    # not the memory store.
    r"(?!\s+(?:limits?|leaks?|hooks?|usage|use|footprint|pressure|issues?|errors?|bugs?"
    r"|allocation|size|budget|cap)\b)",
    re.I)
# Words that claim a save by themselves, with no noun beside them
# ("Remembered: use copy boxes", "I'll remember that"); Ezra, 2026-12-15.
# Only a first-person claim or a sentence opening with the past tense counts,
# so "remember to rebase" and "do you remember" pass.
SELF_VERB_RX = re.compile(
    r"\b(?:I|we)(?:'ve|'ll| have| will)\s+(?:also\s+|now\s+)?"
    r"(?:remember(?:ed)?|memori[sz]ed?|made a note|keep (?:that|this|it) in mind)\b(?!\s+to\b)"
    r"|^\s*(?:Remembered|Memori[sz]ed)\b",
    re.I)
# A promise to record something later must name the place too
# (Ezra, 2026-12-26, Machine Learning course project: "cai: when you say
# you'll record something, you must say where", after "I'll also record the
# miss so it doesn't recur" named none). These verbs have ordinary senses
# ("I'll note that the test fails", "I'll log in", "I'll save time"), so a
# promise counts only when its object is a record: a lesson-type noun ("the
# miss", "that lesson", "the earlier rule"), or a bare it/this/that that ends
# the clause or is followed by where or why ("I'll record that in memory",
# "We will note it for next time").
_RECORD_NOUN = (
    r"(?:miss(?:es)?|mistakes?|lessons?|rules?|notes?|fix(?:es)?|preferences?|conventions?"
    r"|habits?|instructions?|guidance|corrections?|learnings?|takeaways?|patterns?"
    r"|decisions?|feedback)")
_PRONOUN_OBJECT = (
    r"(?:it|that|this)(?=\s*(?:[.,;:!?)]|$)"
    r"|\s+(?:in|into|to|for|so|as|somewhere|later|now|too|also|down|up)\b)")
_NOUN_OBJECT = (
    r"(?:(?:the|a|an|this|that|these|those|my|our)\s+)?(?:\w+\s+)?" + _RECORD_NOUN + r"\b")
FUTURE_VERB_RX = re.compile(
    r"\b(?:I|we)(?:'ll| will|'m going to| am going to| are going to|'re going to)\s+"
    r"(?:also\s+|now\s+|then\s+)?"
    r"(?:write\s+(?:it|that|this)\s+(?:up|down)\b"
    r"|(?:record|save|note|log|bank|persist|capture|codify|memori[sz]e|write\s+(?:up|down))\s+"
    r"(?:" + _PRONOUN_OBJECT + r"|" + _NOUN_OBJECT + r"))",
    re.I)
NOUN_RX = re.compile(
    r"\b(?:rules?|notes?|fix(?:es)?|lessons?|hooks?|guidance|instructions?|memor(?:y|ies)"
    r"|preferences?|conventions?|habits?)\b",
    re.I)
# A place is something a reader can open: a PR or issue, a URL, a link, or a
# file path. A vague home ("project memory", "the memory index", "my notes")
# is not a place: Ezra answered "insufficient" to "The earlier rule went into
# this project's memory index" (2026-12-15), so a memory note counts only by
# its path (`/channel_private/<file>.md`).
WHERE_RX = re.compile(
    r"[\w.-]*#\d+"                       # repo#N, #N
    r"|https?://"                        # a URL
    r"|\]\("                             # a Markdown link
    r"|`[^`\n]*[/.][^`\n]*`"             # a path or file in inline code
    r"|\b[\w./-]+\.(?:md|py|ya?ml|qmd|csv|json|lua|R|sh|toml)\b",
    re.I)
RULE_RX = re.compile(r"\b(?:standing )?(?:rules?|preferences?|conventions?)\b", re.I)
PROJECT_MEMORY_RX = re.compile(
    r"\b(?:project|this project's|the project's)\s+memory\b|\bmemory index\b"
    r"|/channel_private/|\bMEMORY\.md\b",
    re.I)
# A global home counts only when the reader can open it: a PR, issue or URL
# in ai-config, psw, psc or gha. The bare word "ai-config" in a sentence
# about something else used to pass a memory-only rule.
GLOBAL_HOME_RX = re.compile(
    r"\b(?:ai-config|psw|psc|gha)#\d+"
    r"|github\.com/Morrison-Lab/(?:ai-config|psw|psc|gha)\b"
    r"|morrison-lab\.github\.io/(?:psw|psc)\b",
    re.I)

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
            claims = ((VERB_RX.search(sentence) and NOUN_RX.search(sentence))
                      or SELF_VERB_RX.search(sentence)
                      or FUTURE_VERB_RX.search(sentence)
                      or MEMORY_VERB_RX.search(sentence))
            if not claims:
                continue
            if (RULE_RX.search(para) and PROJECT_MEMORY_RX.search(sentence)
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
