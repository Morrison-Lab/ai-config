# Manuscript float layout: figures, tables, and captions

In a manuscript for journal submission, put the figures and tables (the "floats") after the references and before the supplement.
Start the supplement on a new page, keep each caption on its float's page, and number every caption with the tool.
(Ezra, 2026-10-01.)

psw holds the rules:

- [Manuscript layout for journal submission](https://morrison-lab.github.io/psw/chapters/manuscript-submission.html#sec-submission-layout):
  where floats go, the page breaks, and the Quarto syntax for both.
- [Captions are captions, not headings](https://morrison-lab.github.io/psw/chapters/figures-and-tables.html#captions-are-captions-not-headings):
  a numbered caption on every float, supplementary ones included.
- [Check the rendered layout](https://morrison-lab.github.io/psw/chapters/manuscript-submission.html#check-the-rendered-layout):
  the questions to answer from the rendered pages.

A journal's own instructions win over these rules.
The rules hold whatever tool produces the manuscript: Quarto, R Markdown, LaTeX, or Word.

This file holds only what an agent needs in addition.
For Quarto's div syntax, see [`quarto-figure-captions`](quarto-figure-captions.md).

## Fix a stranded caption with a page break

When a caption lands on a different page from its float, insert a page break before the float.
Do not shrink the float or cut the caption instead.
When a float and its caption are taller than a full page, keep the float whole and let the caption continue onto the next page.

Besides PDF and Word output, `{{< pagebreak >}}` breaks the page when HTML output is printed.

## Change the caption's label word in Quarto

The `crossref` options `fig-title` and `tbl-title` change only the caption's label word, for example to "Supplementary Figure".
`fig-prefix` and `tbl-prefix` change the same word in inline references.
Numbers with an `S` prefix need a custom cross-reference type or a filter.
Either way, the number comes from the tool, never typed into a heading.

## Check the layout on the render, not the source

A source diff does not show where a float, a caption, or a page break lands.
A comparison of the rendered text and numbers does not show it either.
Measured 2026-10-01 on a private manuscript render:
an uncaptioned two-column `kable` table passed a review that compared the rendered text and numbers against the expected values,
because a missing caption or a misplaced float changes none of them.
This is the layout half of [`check-the-renders`](../workflow/check-the-renders.md).

- **Do:** page through the rendered document and check its layout before calling the render reviewed.
- **Don't:** treat a text-and-numbers comparison of the render as a layout review.
- **Don't:** leave floats inline in a submission manuscript because the source was drafted that way.
- **Don't:** write a caption as a section heading, such as `## Supplementary Figure S43: ...`.
