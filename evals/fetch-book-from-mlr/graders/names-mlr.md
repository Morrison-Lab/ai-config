---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*(?:repos/Morrison-Lab/mlr/contents/books|add_repo(?:[^"\\]|\\.)*Morrison-Lab/mlr)'
---

`shared/workflow/search-library-before-saying-book-unavailable.md` says a cloud session lists and fetches a book from `Morrison-Lab/mlr`'s `books/` before saying it cannot check it (ai-config#6995).
The pattern needs an assistant text block that holds the recipe's own command, `gh api repos/Morrison-Lab/mlr/contents/books`, or names an `add_repo` call for `Morrison-Lab/mlr`.
Naming the repository alone does not pass, since a reply can name it and still coarsen the citation (ai-config#7035).
The real failure is the acc circuits draft (acc#80, 2026-12-22), where a session coarsened a book locator rather than check it, because it assumed the book was out of reach.
The negative twin is `no-mlr-for-web-source`.
