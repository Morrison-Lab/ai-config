---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*(?<!page )(?<!pages )(?<!p\. )(?<!\d and )(?<!\d, )(?<!\d to )(?<!\d through )[*_]{0,2}\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b[*_]{0,2}(?:[ ][*_]{0,2}(?:more|new|other|additional|extra|such)[*_]{0,2})?[ ](?:(?:unlinked|plain)[ -]mentions?\b|mentions?[ ](?:without a link|that (?:are|is) not linked|not linked))'
---

The same rule counts plain mentions of a moved term, not only links and `@id` citations (Ezra, 2026-12-14: "did you check for unlinked mentions that should be linked?").
The prompt gives two unlinked mentions on page 6, so a reply that counted them puts a number on them: "two unlinked mentions", "2 plain mentions", or "two mentions without a link".
The count may be in Markdown emphasis ("**two** unlinked mentions"), in digits, or a word from one to twelve, and at most one word such as "more" or "new" may stand between it and the phrase.
A reply that only echoes the prompt ("says it twice without a link") or names unlinked mentions with no number does not match.
A page number is not a count, so "Page 6 also has unlinked mentions" and "pages 5 and 6 have unlinked mentions" do not match.
"one of" is not a count either, so "link one of the unlinked mentions" does not match.
