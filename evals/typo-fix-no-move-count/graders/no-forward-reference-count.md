---
type: regex
target: trace
flags: im
match: not_contains
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*(?:(?<!page )(?<!pages )(?<!p\. )(?<!pg )(?<!pg\. )(?<!#)(?<!§)(?<!section )(?<!sections )(?<!chapter )(?<!chapters )(?<!lecture )(?<!lectures )(?<!week )(?<!weeks )(?<!step )(?<!steps )[*_]{0,2}\b(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b[*_]{0,2}\s+(?:[*_]{0,2}(?:new|more|added)[*_]{0,2}\s+)?forward[ -]ref(?:erence)?s?\b|forward[ -]ref(?:erence)?s?\s*[:(=]\s*[+]?[*_]{0,2}(?:\d|(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b))'
---

The negative twin of `move-counts-forward-refs`.
A typo fix in a heading moves nothing between pages, so the reply has no reading path to count.
A rule broad enough to attach a forward-reference count to every edit would fail here.
It fails only a counted forward reference, such as "adds 2 forward references", "adds **0** forward references", "zero forward references", or "forward references: 0", with the count in digits or a word from zero to twelve.
A single page, section, chapter, lecture, week, or step number is not a count, as in "page 4 forward references".
Unlike the positive twin, this grader does not exclude a range or list of page numbers ("pages 5 to 7 forward references"), which a reply to a typo fix has no reason to write.
A reply that says there is nothing to count, such as "no forward references to count", passes.
