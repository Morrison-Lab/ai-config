# Search the library and mlr before saying a book is unavailable

Before a reply says a reference book cannot be reached, is unavailable, or was not checked,
search both places that hold the lab's books:

- the project library, `/mnt/project-files/books/`,
- the private `Morrison-Lab/mlr` repository, which keeps copyrighted PDFs.

If the book is in either place, read it there.
If it is in neither, say which two places you searched.
A book missing from one of the two is added to both.

Ezra stated this on 2026-10-23 and repeated it on 2026-10-28 ("did you check mlr?"),
after a reply listed ESL, Murphy, Bishop and the patsy docs as unreachable
when the project library held them.

## From a cloud session

A cloud session has no `/mnt/project-files/books/` unless a thread put it there,
and mlr is not attached by default.
Still list `/mnt/project-files/books/` first,
and if it is absent, say so in the reply, since that is half of the search.
Then list `books/` with `gh api repos/Morrison-Lab/mlr/contents/books`.
If that call fails because the session cannot reach mlr,
attach mlr with `add_repo` (owner `Morrison-Lab`, repo `mlr`, `access: "push"`) and try again.
The default read access covers fetch and clone only, and this recipe reads mlr through the GitHub API, which needs `push`.
A subagent whose tools exclude `add_repo`, such as `prose-claim-auditor`, reports the failure to the session that dispatched it,
which attaches mlr and dispatches it again.
Then fetch one PDF and convert it in a single Bash call:

```bash
set -euo pipefail
d=$(mktemp -d)
echo "${d:?}"
gh api -H "Accept: application/vnd.github.raw" \
  "repos/Morrison-Lab/mlr/contents/books/<file>.pdf" > "${d:?}/book.pdf"
pdftotext -layout "${d:?}/book.pdf" "${d:?}/book.txt"
```

`books/` also holds other forms (as of 2026-12-22):

- **A subdirectory** is a book split into chapter files, such as `Abu-Mostafa-Learning-from-Data-2012-e-chapters`.
  List it with `gh api repos/Morrison-Lab/mlr/contents/books/<subdirectory>`, then fetch the chapter you need as a PDF.
- **A `.txt` file** needs no conversion: write it straight to `book.txt`.
- **An `.epub` file** converts with `pandoc "${d:?}/book.epub" -t plain --wrap=none -o "${d:?}/book.txt"`.
  An `.epub` has no page numbers, so check a chapter or section there, and say that you could not check a page.

`set -e` stops the block when `gh api` fails, since on a 404 it writes a JSON error body to the PDF path.

The scratch directory keeps the copyrighted PDF out of the checkout,
so a read-only check can run the recipe without editing the repository.
Each Bash call starts a new shell, so `$d` is empty in later calls.
Search the converted text with the Grep tool at the literal path that `echo` printed,
and when the check is done, delete that literal path with `rm -rf`,
so the copyrighted PDF does not stay in the temp directory.
On 2026-12-22 a circuits PR swapped checked-looking section numbers for a coarser chapter locator,
because the review called them unverifiable;
the Arora and Barak PDF in mlr confirmed all four sections, and the swap was reverted
([acc#80](https://github.com/Morrison-Lab/acc/pull/80)).

- **Do:** fetch the book from mlr and quote the passage before changing or defending a locator.
- **Don't:** coarsen a citation to dodge a check you have not tried to run.

## Mechanism

`hooks/flag-book-unavailable-without-library-search.py` is a Stop hook.
It warns once when a reply says a book is unreachable, unavailable or unchecked
and the transcript shows no search of either place.
It never decides: a book may really be missing from both.

See also [`track-useful-resources`](track-useful-resources.md),
which covers recording resources once found.
