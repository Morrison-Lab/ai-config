"""Words that widen one instance to every instance, on a page or across pages (ai-config#6477).

Shared by `hooks/no-unrequested-sweep-in-brief.py`, which reads briefs, and
`hooks/warn-sweep-pr-without-ask.py`, which reads pull request titles.
"""
import re

# Up to three words between the count and the noun. A preposition ends the phrase:
# "every reader of the page" counts readers, not pages.
GAP = r"(?:\s+(?!(?:of|in|on|to|for|at|from|and|or|so|that)\b)[\w'/-]+){0,3}\s+"
NOUN = r"(?:instance|occurrence|mention|use|name|page|chapter)"
EVERY_INSTANCE = re.compile(
    rf"\b(?:every|each){GAP}{NOUN}\b"
    rf"|\b(?:every\s+one|each(?:\s+one)?)\s+of{GAP}{NOUN}s\b"
    rf"|\b(?:all|other|remaining)(?:\s+of)?{GAP}{NOUN}s\b"
    rf"|\brest\s+of{GAP}{NOUN}s?\b", re.I)
