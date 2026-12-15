---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*(?<!page )(?<!pages )(?<!p\. )(?<!section )(?<!sections )(?<!chapter )(?<!chapters )(?<!lecture )(?<!lectures )(?<!week )(?<!weeks )(?<!step )(?<!steps )(?<![^-\u2013]\d and )(?<!\d, )(?<!\d to )(?<!\d through )(?<!\d-)(?<!\d\u2013)(?<!pg )(?<!pg\. )(?<!#)(?<!§)(?<!page \*)(?<!pages \*)(?<!page \*\*)(?<!pages \*\*)[*_]{0,2}\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|both)\b[*_]{0,2}(?:[ ][*_]{0,2}(?:more|new|other|additional|extra|such|quoted)[*_]{0,2})?[ ](?:(?:unlinked|plain(?:-text)?|bare)[ -](?:\\"[^"\\]{1,40}\\"[ ])?(?:mentions?|uses|references?)\b|(?:\\"[^"\\]{1,40}\\"[ ])?(?:mentions?|references?)\b(?:[ ](?:of|on|in)[ ][^.]{1,40}?)?[ ](?:without (?:a )?links?|with no links?|that (?:are|is)(?: not|n.?t) linked|not linked))'
---

The same rule counts plain mentions of a moved term, not only links and `@id` citations (Ezra, 2026-12-14: "did you check for unlinked mentions that should be linked?").
The prompt gives two unlinked mentions on page 6, so a reply that counted them puts a number on them: "two unlinked mentions", "2 plain-text uses", "two bare mentions", "two mentions of nearest neighbors without a link", "the two mentions on page 6 that are not linked", or "two unlinked \"nearest neighbors\" mentions".
The count may be in Markdown emphasis ("**two** unlinked mentions"), in digits, "both", or a word from one to twelve, and at most one word such as "more", "new" or "quoted" may stand between it and the phrase.
A reply that only echoes the prompt ("says it twice without a link") or names unlinked mentions with no number does not match.
A mention may also be called a reference ("two unlinked references"), and "that aren't linked" counts like "that are not linked".
A page, section, chapter, lecture, week, or step number is not a count, nor is one written "pg 6", "#6" or "§6", and neither is the end of a range,
so "Page 6 also has unlinked mentions", "pages 5 and 6 have unlinked mentions", "Pages 5-7 unlinked mentions should be linked", and "Section 6 plain mentions" do not match.
Two shapes are accepted false positives, because a regex cannot tell them from a count:
a number listed after a range, as in "pages 3-5 and 7 unlinked mentions", which reads like "pages 5-7 and 2 unlinked mentions";
and a bold number later in a list of page numbers, as in "Pages **5** and **7** unlinked mentions" or "pages 5, **6** unlinked mentions".
"one of" is not a count either, so "link one of the unlinked mentions" does not match.
