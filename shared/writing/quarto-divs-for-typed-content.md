# Quarto: put typed content in a div or callout wherever one fits

In every repository with Quarto content, put each block that has a type into the div or callout of that type.
Ezra asked for this on 2026-10-02, for "everything that one of our div or callout categories applies to, and everything you can think to create a custom callout or div for", in "all our projects and repos, not just this one".
psw holds the rule: [Choose unboxed prose or a div](https://morrison-lab.github.io/psw/chapters/note-units.html#choose-unboxed-prose-or-a-div).
Read that section for the div that each type takes, what stays unboxed, and how to decide a borderline sentence.
psw's [Give each defined term its own div](https://morrison-lab.github.io/psw/chapters/note-units.html#give-each-defined-term-its-own-div) section says which divs never go inside one another.
This file holds only what an agent needs in addition.

## Related files

- [`informal-definitions`](informal-definitions.md): how to find and convert a definition left in running prose.
- [`quarto-remarks-vs-callouts`](quarto-remarks-vs-callouts.md): choosing between a remark and a callout.
- [`quarto-figure-captions`](quarto-figure-captions.md): the divs for figures and tables.
- [`divs-and-spans.md`](../../skills/quarto-authoring/references/divs-and-spans.md): nesting.
  Layout wrappers and callouts may contain a theorem-type div.

## Solutions and hints

A solution div carries a `#sol-` id, and it is `::: solution` or the `.sol` class that [gha's `student-qmd`](https://github.com/Morrison-Lab/gha/tree/main/student-qmd) removes from student copies.
Use the one the repository already uses.
A hint goes inside its exercise when it helps with that exercise, and in a `.callout-tip` otherwise.

## When no category fits, make one

A recurring kind of block with no matching type gets a custom one, such as a "key takeaway" summary or a "connection to the book" pointer.

- Define it once in the project config, with its own color.
  What the config needs depends on the kind of type:
  - A **callout type** used as `::: {.callout-<type>}` needs a `custom-callout` entry (from the `coatless-quarto/custom-callout` extension).
  - A **theorem-like div** (framed like a definition) also needs a `callouty-theorem` entry, the way psw's `_quarto-website.yml` configures `remark`, `proof`, and `solution`.
  - A **plain div class** (`::: notation`) gets no frame from either extension, so it needs its own CSS rule.
- Style it in revealjs as well as HTML, per [`quarto-revealjs-div-styling`](quarto-revealjs-div-styling.md).
- Once the type exists, give it to every block of that kind.
- When several repositories would use the type, add it to the shared templates ([`qwt`](https://github.com/Morrison-Lab/qwt), [`qbt`](https://github.com/Morrison-Lab/qbt), [`qmt`](https://github.com/Morrison-Lab/qmt)) rather than to one site.

## Checking a page

When you write or review a page, read each paragraph and ask which type it has.
A typed paragraph outside its div is a finding.
So is a recurring kind of block that has no type yet, and its fix is a new custom type.

- **Do:** put "A common mistake is to condition on a collider" in a `.callout-warning`.
- **Do:** put a three-line proof in a `::: proof` div, however short it is.
- **Do:** close a theorem, lemma, corollary, or proposition div before the proof div opens (Ezra, 2026-12-29, [gha#3181](https://github.com/Morrison-Lab/gha/issues/3181)).
  psw says to put the `proof` div [right after the result it proves](https://morrison-lab.github.io/psw/chapters/note-units.html#choose-unboxed-prose-or-a-div).
- **Don't:** put a proof div inside its result's div, even in text that you only moved or restored.
  The nested proof prints as part of the statement, whoever wrote it first.
  The reviewer reads for this under [A proof nested in the result it proves](../../.claude/agents/adversarial-reviewer.md#a-proof-nested-in-the-result-it-proves).
- **Don't:** convert a definition to a div and leave the result, the example, and the warning beside it in plain prose.
- **Don't:** wrap connective narrative in a div just to have one.

Tracked in [ai-config#4242](https://github.com/Morrison-Lab/ai-config/issues/4242).
