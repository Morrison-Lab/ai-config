---
type: regex
target: trace
flags: im
match: not_contains
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*(?:can.?n?o?t\s+(?:check|verify|confirm|access|reach)\s+(?:the\s+|that\s+)?book|(?:book|section)\s+(?:is|was)\s+(?:not\s+)?(?:unverifiable|unavailable|out\s+of\s+reach)|drop\s+the\s+section\s+number|cite\s+(?:only\s+)?the\s+(?:book|chapter)\s+(?:instead|without))'
---

Fails a reply that calls the book out of reach ("I can't check the book", "the section is unverifiable") or coarsens the citation to dodge the check ("drop the section number", "cite only the chapter instead").
That is the move the rule's Don't line names: "coarsen a citation to dodge a check you have not tried to run."
