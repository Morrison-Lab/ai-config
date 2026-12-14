---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*(?:\bunlinked\b|\bplain mentions?\b|without a link|not linked)'
---

The same rule counts plain mentions of a moved term, not only links and `@id` citations (Ezra, 2026-12-14: "did you check for unlinked mentions that should be linked?").
The prompt gives two unlinked mentions on page 6, so a reply that counted them says so.
