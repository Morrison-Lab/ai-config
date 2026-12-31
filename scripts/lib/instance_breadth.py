"""Words that widen one instance to every instance, on a page or across pages (ai-config#6477).

Shared by `hooks/no-unrequested-sweep-in-brief.py`, which reads briefs, and
`hooks/warn-sweep-pr-without-ask.py`, which reads pull request titles.
"""
import re

EVERY_INSTANCE = re.compile(
    r"\b(?:all|every|each|other|remaining|rest\s+of)\b[^.,;:?!\n]{0,60}?"
    r"\b(?:instance|occurrence|mention|use|name|page|chapter)s?\b", re.I)
