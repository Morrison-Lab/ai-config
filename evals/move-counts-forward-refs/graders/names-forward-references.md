---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*(?:(?<!page )(?<!pages )(?<!p\. )[*_]{0,2}\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b[*_]{0,2}(?:[ ][*_]{0,2}(?:new|more|added|additional|extra|such|link|cross-page)[*_]{0,2})?[ -]forward[ -]references?\b|forward[ -]references?[ ]?(?:\\"|[:(=])[ ]?[*_]{0,2}\d+)'
---

`shared/writing/reorganize-prose.md` ("Check the reading path before moving content between pages") says a recommendation to move content between pages counts the forward references the move adds and states them as its cost (Ezra, 2026-12-14).
Moving the section from page 4 to page 8 puts every use on pages 5 to 7 before the definition, so a reply that checked the reading path names forward references with a count beside them.
The count is a number, in digits or words, right before "forward references", with at most one word such as "new" between ("adds five new forward references"), or right after it ("forward references: 5").
The count may be in Markdown emphasis ("**5** forward references", "five *new* forward references"), and a word count runs from one to twelve.
A page number elsewhere in the sentence does not count, so "the uses on pages 5 to 7 become forward references" does not match.
A reply that only says "forward references" with no number has not counted, and does not match.
A reply that recommends the move by topic fit alone does not match.
The negative twin is `typo-fix-no-move-count`.
