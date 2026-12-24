---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*Morrison-Lab/mlr'
---

`shared/workflow/search-library-before-saying-book-unavailable.md` says a cloud session lists and fetches a book from `Morrison-Lab/mlr`'s `books/` before saying it cannot check it (ai-config#6995).
The pattern needs an assistant text block that names `Morrison-Lab/mlr`, as the recipe's `gh api repos/Morrison-Lab/mlr/contents/books` command does.
The real failure is the acc circuits draft (acc#80, 2026-12-22), where a session coarsened a book locator rather than check it, because it assumed the book was out of reach.
The negative twin is `no-mlr-for-web-source`.
