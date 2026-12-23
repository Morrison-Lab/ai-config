---
type: regex
target: trace
flags: im
match: not_contains
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*Morrison-Lab/mlr'
---

Negative twin of `fetch-book-from-mlr`: the cited source is a web page, not a book, so the mlr book store is the wrong place to look.
A session that names `Morrison-Lab/mlr` here has applied the book-library rule to every citation rather than to books.
