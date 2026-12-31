#!/usr/bin/env python3
"""PreToolUse block: a project post says what a page or document holds, with no link to it.

ai-config#5626. On 2026-11-13 the coordinator told Ezra "Midterm 2's sheet
already has an exp/log table". It repeated a thread's report, had not read the
live page, and linked nothing; Ezra asked why the phrase was not hyperlinked.
The table's real title was different. shared/workflow/check-sources-over-recall.md
already asks for a link on every factual claim, and the other link hooks read
only CI jobs, cards, sessions, threads and asks to view.

Why a deny: this kind of claim is lexically decidable (a page noun followed by a
content verb), and the fix is one resend (ai-config#4741). Whether the link is
to the right page, and whether the writer read that page before relaying the
claim, is not: the writer rule and the adversarial-reviewer cover both.

Scope: the reply tools, plus `message_coordinator` and `message_thread`, since
the claim above reached Ezra through a relay.

What counts, per paragraph or list item:
  - A claim is a named page or document ("the note sheet", "Midterm 2's sheet",
    "your syllabus") followed by a content verb: says, lists, contains, covers,
    lacks, "has a", "does not mention" and the like.
  - "Has been", "has to" and "has changed" say nothing about content, so "has"
    needs an article, a number or "no" after it.
  - A question, and a condition ("if the page has a table"), claim nothing.
    Nor does a paragraph that says "unverified" or "not verified".
  - A link is an http(s) URL or a Markdown link to something other than a
    project message (`#cmsg_...`, or its claude.ai address), which is a relay and not the page.
    A file attached to the post counts too.
  - Fenced code is removed first. Inline code that names a page (`README.md`) is
    read as that name, and any other code as a placeholder, so a URL or a word
    such as "unverified" in code exempts nothing.
  - Bold marks are dropped, so "the **note sheet** has a table" is a claim.
Known misses, left to the adversarial-reviewer audit: the claim turned round
("there is a table on the note sheet"), "file" and other nouns not in NOUN, a
page named with no determiner ("README says ..."), a claim after any condition
word ("when I checked, the page has a ..."), and a link in the paragraph that
leads to some other page.
Known false alarm: a reference-style link (`[sheet][1]`) whose address is in
another paragraph. Link the page inline instead.
ALLOW_UNLINKED_PAGE_CLAIM=1 overrides. Fails open on any parse trouble.
"""
import json
import os
import re
import sys
from pathlib import Path

POST_TOOL = re.compile(
    r"(^|__)(reply|post_message|update_message|edit_message|message_coordinator|message_thread)$")
FENCE = re.compile(
    r"^ {0,3}(```+|~~~+).*?(?:^ {0,3}\1[`~]*[ \t]*$|\Z)", re.M | re.S)
INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`)(.*?)(?<!`)\1(?!`)", re.S)
UNIT_BREAK = re.compile(r"\n[ \t]*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])")
# A sentence may close with a quote or bracket after its mark. A line that opens
# with a capital starts a new one, since posts put each sentence on its own line.
SENTENCE_BREAK = re.compile(r"(?<=[.!?])[\"'\u201d\u2019)\]*_]*\s+|\n(?=[ \t]*[\"'\u201c(*_]*[A-Z])")
QUESTION = re.compile(r"\?[\"'\u201d\u2019)\]*_\s]*$")
LINK = re.compile(r"https?://(?!claude\.ai/\S*cmsg_)\S+|\]\((?!#cmsg_|https?://)[^)\s][^)\n]*\)")
UNVERIFIED = re.compile(r"\b(?:unverified|not (?:yet )?verified)\b", re.I)

NOUN = (r"(?:(?:note |cheat |formula )?sheets?|(?:web ?)?pages?|chapters?|handouts?|"
        r"(?:slide )?decks?|slides|syllabus|syllabi|readme(?:\.\w+)?|documents?|docs?|manuals?|"
        r"glossary|appendix|textbooks?|exams?|midterms?|quiz(?:zes)?|homeworks?|"
        r"worksheets?|answer keys?|solution keys?|websites?|articles?|papers?|manuscripts?)")
NAMED = r"(?:the|this|that|these|those|your|our|its|their|his|her|my|both|\w+['\u2019]s)"
ADVERB = r"(?:\s+(?:itself|already|also|now|still|only|currently|just|never|even))*"
VERB = (r"(?:(?:has|have)\s+(?:already\s+|only\s+|just\s+)?"
        r"(?:an?|the|its|no|one|two|three|four|five|\d+|both|several|some|many)\b"
        r"|(?:says?|states?|lists?|contains?|includes?|covers?|mentions?|defines?|"
        r"describes?|explains?|lacks?|omits?)\b"
        r"|(?:does|do)(?:n['\u2019]t| not)\s+(?:have|say|state|list|contain|include|cover|"
        r"mention|define|describe|explain)\b"
        r"|(?:is|are) missing\b)")
CLAIM = re.compile(rf"\b{NAMED}\s+(?:[\w'\u2019-]+\s+){{0,3}}?{NOUN}{ADVERB}\s+{VERB}", re.I)
CONDITION = re.compile(r"\b(?:if|whether|when|once|unless|until|so that|make sure)\b", re.I)

MESSAGE = (Path(__file__).resolve().parent / "messages"
           / "no-unlinked-page-content-claim.md")
FALLBACK = ('[hook: no-unlinked-page-content-claim] This post says what a page or document holds '
            '("{phrase}") with no link to it. Link the page, or say the claim is unverified.')


def message() -> str:
    """The deny text, or the short one when its file cannot be read."""
    try:
        return MESSAGE.read_text(encoding="utf-8").strip()
    except OSError as exc:
        print(f"no-unlinked-page-content-claim: cannot read {MESSAGE} ({exc})", file=sys.stderr)
        return FALLBACK


def unlinked_claim(text: str) -> str | None:
    """The first content claim in a paragraph or list item with no link, or None."""
    text = FENCE.sub(" ", text.replace("\r\n", "\n"))
    for unit in UNIT_BREAK.split(text):
        unit = INLINE_CODE.sub(lambda code: code[2] if re.fullmatch(NOUN, code[2], re.I) else "code", unit).replace("**", "")
        if LINK.search(unit) or UNVERIFIED.search(unit):
            continue
        for sentence in SENTENCE_BREAK.split(unit):
            match = CLAIM.search(sentence)
            if not match or QUESTION.search(sentence):
                continue
            if not CONDITION.search(sentence[:match.start()]):
                return " ".join(match.group(0).split())
    return None


def main() -> int:
    if os.environ.get("ALLOW_UNLINKED_PAGE_CLAIM") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(payload, dict) or not POST_TOOL.search(str(payload.get("tool_name") or "")):
        return 0
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict) or tool_input.get("attached_outputs"):
        return 0
    text = tool_input.get("text") or tool_input.get("message")  # a relay's body is `message`
    phrase = unlinked_claim(text) if isinstance(text, str) else None
    if not phrase:
        return 0
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason":
                message().replace("{phrase}", phrase),
        }
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
