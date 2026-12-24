#!/usr/bin/env python3
"""PreToolUse deny: a chat reply puts each sentence on a line of its own.

Ezra, 2026-12-02, Machine Learning course project: in chat replies, start each
sentence on a new line (a single line break); paragraph breaks between
paragraphs are still fine. Before this hook the rule lived only in that
project's memory index, which no other project reads (ai-config#6332).

The miss is decidable from the text: a prose line that holds two or more
sentences. Sentence boundaries come from the same splitter CI's
check-new-line-breaks uses (scripts/lib/nlb_gate.py loads the vendored copy
validate.yml pins), so a line this hook flags is one CI would flag in a file.
Only the sentence rule applies; the clause rule CI adds for files is not part
of Ezra's chat rule.

DENIES an mcp__hearthbot__ post_message, reply, update_message or
edit_message whose text has such a line. Not checked: fenced code, headings,
tables, horizontal rules, HTML comments and blockquote lines (a quotation is
someone else's words), text in inline code, link targets and bare URLs (the
checker's own strip_inline_markup), and text inside double or curly quotes.

A deny is fixed by breaking the line at the sentence boundary, so it is not
capped. ALLOW_PACKED_SENTENCES=1 overrides. Fails open on parse trouble or a
missing checker.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
_LIB = os.path.join(os.path.dirname(HERE), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

OVERRIDE = "ALLOW_PACKED_SENTENCES"
TOOL_RX = re.compile(r"^mcp__hearthbot__(reply|post_message|update_message|edit_message)$")
BLOCKQUOTE_RX = re.compile(r"^\s*>")
# A quotation inside a line is someone else's words; replace it with one word
# so the sentence around it still reads as one sentence.
QUOTED_RX = re.compile(r'"[^"\n]*"|\u201c[^\u201d\n]*\u201d')
# The checker protects "Vol. 2" but not the plurals, so "Vols. I and II" read as
# two sentences (ai-config#6474). A number or roman numeral must
# follow, and a lone "I" counts only in a list or range, since it is also a word.
PLURAL_ABBREV_RX = re.compile(
    r"\b(Vols|Figs|Eqs|Refs|Secs|Chs|Nos)\.(?=\s+(?:\d|(?!I\b)[IVX]+\b|I(?:,|-|\s+(?:and|or|to)\b)))")
MESSAGE = os.path.join(HERE, "messages", "no-packed-sentences-in-chat.md")
FALLBACK = (
    "[hook: no-packed-sentences-in-chat] Line {line} holds {count} sentences: "
    "{excerpt}. Ezra, 2026-12-02: start each sentence on a new line. "
    "ai-config#6332."
)
EXCERPT_MAX = 160


def _checker():
    import nlb_gate
    return nlb_gate.load_nlb_checker()


def packed_lines(text, checker=None):
    """[(line number, sentence count, line)] for each prose line with 2+ sentences."""
    chk = checker or _checker()
    lines = text.split("\n")
    out = []
    for n in sorted(chk.prose_line_numbers(text)):
        line = lines[n - 1]
        if BLOCKQUOTE_RX.match(line):
            continue
        content = chk.strip_inline_markup(chk.line_content(line))
        content = QUOTED_RX.sub("Q", content)
        content = PLURAL_ABBREV_RX.sub(r"\1", content)
        count = len(chk.split_sentences(content))
        if count > 1:
            out.append((n, count, line.strip()))
    return out


def reason_for(hits):
    n, count, line = hits[0]
    excerpt = line if len(line) <= EXCERPT_MAX else line[:EXCERPT_MAX - 3] + "..."
    try:
        with open(MESSAGE, encoding="utf-8") as fh:
            template = fh.read().strip()
    except Exception:
        template = FALLBACK
    more = f" ({len(hits) - 1} more line(s) like it)" if len(hits) > 1 else ""
    return (template.replace("{line}", str(n)).replace("{count}", str(count))
            .replace("{excerpt}", excerpt).replace("{more}", more))


def denial(payload):
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    if not TOOL_RX.match(str(payload.get("tool_name") or "")):
        return None
    inp = payload.get("tool_input")
    text = inp.get("text") if isinstance(inp, dict) else None
    if not isinstance(text, str) or not text.strip():
        return None
    hits = packed_lines(text)
    return reason_for(hits) if hits else None


def main():
    try:
        payload = json.load(sys.stdin)
        reason = denial(payload)
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
