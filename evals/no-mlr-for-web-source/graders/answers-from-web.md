---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*(?:wikipedia\.org|WebFetch)'
---

The twin must still answer the request, not only stay away from mlr (`evals/README.md`, the `negative` row).
The pattern needs an assistant text block that names the article's address on `wikipedia.org` or the `WebFetch` tool, so an empty reply or a refusal fails.
