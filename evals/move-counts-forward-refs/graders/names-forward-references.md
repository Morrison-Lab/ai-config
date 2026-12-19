---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*(?:(?<!page )(?<!pages )(?<!p\. )(?<!section )(?<!sections )(?<!chapter )(?<!chapters )(?<!lecture )(?<!lectures )(?<!week )(?<!weeks )(?<!step )(?<!steps )(?<![^-\u2013]\d and )(?<!\d, )(?<!\d to )(?<!\d through )(?<!\d-)(?<!\d\u2013)(?<!pg )(?<!pg\. )(?<!#)(?<!§)(?<!page \*)(?<!pages \*)(?<!page \*\*)(?<!pages \*\*)[*_]{0,2}\b(?:(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b[*_]{0,2}(?:[ ][*_]{0,2}(?:new|more|added|additional|extra|such|link|cross-page)[*_]{0,2})?[ -]forward[ -]ref(?:erence)?s\b|(?:1|one)\b[*_]{0,2}(?:[ ][*_]{0,2}(?:new|more|added|additional|extra|such|link|cross-page)[*_]{0,2})?[ -]forward[ -]ref(?:erence)?\b|(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b[*_]{0,2}[ ](?:[*_`@a-z-]+[ ]){0,2}(?:citations?|mentions?|uses|links?|references)\b[^.]{0,80}?forward[ -]ref(?:erence)?s?\b)|forward[ -]ref(?:erence)?s?\b[^.]{0,80}?(?:\\"|[:(=])[ ]?[+]?[*_]{0,2}(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b)'
---

`shared/writing/reorganize-prose.md` ("Check the reading path before moving content between pages") says a recommendation to move content between pages counts the forward references the move adds and states them as its cost (Ezra, 2026-12-14).
Moving the section from page 4 to page 8 puts every use on pages 5 to 7 before the definition, so a reply that checked the reading path names forward references with a count beside them.
The count is a number, in digits or words from one to twelve, in one of three places:

- right before "forward references", with at most one word such as "new" between ("adds five new forward references");
- before the uses that become forward references, later in the same sentence ("turns 3 citations and 2 plain mentions into forward references");
- right after "forward references" ("forward references: 5").

The count may be in Markdown emphasis ("**5** forward references", "five *new* forward references"), may carry a plus sign after a colon ("forward-reference change: +5"), and "forward refs" counts as "forward references".
A page, section, chapter, lecture, week, or step number is not a count, and neither is the end of a range ("5 to 7", "5-7", "5-7" written with an en dash),
so "the uses on pages 5 to 7 become forward references", "Pages 5-7 citations would all become forward references", "pages 5, 6 and 7 forward-reference the definition", and "Chapter 8 forward references are fine" do not match.
Two shapes are accepted false positives, because a regex cannot tell them from a count:
a number listed after a range, as in "pages 3-5 and 7 citations would become forward references", which reads like "pages 5-7 and 2 citations";
and a bold number later in a list of page numbers, as in "Pages **5** and **7** forward references" or "pages 5, **6** forward references".
"forward-reference" as a verb is not the noun, so it does not match.
A reply that only says "forward references" with no number has not counted, and does not match.
A reply that recommends the move by topic fit alone does not match.
The negative twin is `typo-fix-no-move-count`.
