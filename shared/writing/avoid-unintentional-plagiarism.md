# Avoid unintentional plagiarism

The text you write must be your own, or be a marked quotation, and a citation alone does not cure a copied passage.
A language model can reproduce a textbook's sentences from memory without knowing it, so this applies to every passage you draft.
psw holds the rule, in [Copy-paste with caution](https://morrison-lab.github.io/psw/chapters/quoting-and-crediting.html#copy-paste-with-caution) and its subsections:

- [Paraphrase in your own sentence structure](https://morrison-lab.github.io/psw/chapters/quoting-and-crediting.html#paraphrase-in-your-own-structure)
- [Trace every passage to its origin](https://morrison-lab.github.io/psw/chapters/quoting-and-crediting.html#trace-every-passage)
- [Compare a draft with its sources before sharing it](https://morrison-lab.github.io/psw/chapters/quoting-and-crediting.html#compare-with-sources)
- [Check bulk-drafted text before the rest of a draft](https://morrison-lab.github.io/psw/chapters/quoting-and-crediting.html#check-bulk-drafted-text)

Read them before you write from a source.
This file holds only what an agent needs in addition: the lab's overlap checker and how to report what it finds.
For the form of the credit, see [`citations`](citations.md) and [`visible-attributions`](visible-attributions.md).

## Check before pushing

Run the overlap checker over what you wrote:

```bash
python3 check_source_overlap.py --corpus <dir of extracted .txt> --git-diff origin/main
```

- The tool is `check-source-overlap` in [`Morrison-Lab/gha`](https://github.com/Morrison-Lab/gha) (a composite action, a reusable workflow, and the standalone script `check-source-overlap/check_source_overlap.py`, which a notes repository may also carry as `tools/check_source_overlap.py`).
- `--git-diff` checks only the lines a branch adds.
  To check content already on `main`, name the files instead: `python3 check_source_overlap.py --corpus <dir> chapters/*.qmd`.
- The corpus is text extracted with `pdftotext` from the books in `Morrison-Lab/mlr`, kept in a scratch directory and never committed.
- Web sources (a free online book, a documentation page) go into the corpus as `.txt` files too.
- Fix every flagged paragraph by rewriting it from scratch, or quote and cite it.
  Mark a hand-checked generic definition or standard formula with `<!-- overlap-ok: reason -->`.
- Read the `examined` count in the summary line.
  Zero is legitimate only when the input holds no unquoted prose: a `--git-diff` change that adds none, or a page that is wholly quoted.
  Confirm that, and treat any other zero as a run that checked nothing.
- A clean run does not prove originality.
  The checker cannot find a source that nobody put in the corpus, and it misses a paraphrase that keeps no run of six consecutive words.

## Existing content

- Find bulk-generated text from commit messages such as "content from multiple sources", from bot authors, and from commits that add whole chapters at once.
  Run the checker over those files first.
- Fix each flagged paragraph in its own PR.
- Name the paragraph, the source it overlapped, and the commit that introduced it in the PR description, so the maintainer can see how far the problem reaches.
