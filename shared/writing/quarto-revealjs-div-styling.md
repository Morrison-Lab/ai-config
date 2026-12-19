# Quarto: style and lay out revealjs slides

## Give slides the same div boxes and colors as HTML

Theorem-like and callout divs (`#def-`, `#thm-`, `#exr-`, `#sol-`, custom
callouts) render as boxed, colored blocks in HTML, but the `revealjs` format
renders them as plain text unless the project styles them.
On a slide the reader then cannot see where a formal definition ends and the
commentary begins.

Style those divs for `revealjs` as well, in the deck's theme SCSS or through
the same callout extension the HTML format uses, so each div is visibly boxed
and colored by type in every format.
Check the rendered deck, not only the HTML page.

- **Do:** give every theorem-like and callout div a border and background in
  the `revealjs` output, matching the HTML colors by div type.
- **Don't:** accept a deck where a definition's box is invisible because the
  styling exists only for `html`.

(Directive from the user, 2026-09-25: "can we add the div boxes and colors in
revealjs format? ... it's not clear where the formal definition ends and the
commentary begins", stated as a general principle for every project.)

## Slide text fills the slide

Do not shrink the base font of a `revealjs` deck (for example with
`smaller: true`).
A shrunken base leaves most of a short slide empty, as on the lds big-ideas deck.
Keep the default size, and split a dense slide rather than shrinking the font.
Check the rendered deck in the light and dark palettes: sweep every slide with
`Reveal.next()`, count the slides that scroll, and look at the densest ones
(long solutions, figures, code).

- **Do:** render the deck and check slide density before and after any change to its font size.
- **Don't:** set `smaller: true` to avoid scrolling on a few dense slides.

(Directive from the user, 2026-10-02: "can we make the default font size bigger in revealjs format? ... most of the slide is empty", stated as a general principle for every project.)

## Each slide fits one screen, even in a scrolling deck

`scrollable: true` is a fallback for a slide that could not be shortened, not a way to fit more on one.
The audience sees one screen at a time, so a slide that scrolls hides its lower half while the speaker talks about the upper half.
Where a slide runs past the bottom of the screen, put a `{{< slidebreak >}}` between two of its blocks,
or split a long box into two boxes, or into a short box plus a speaker-notes remark (`::: {#rem-name .remark .notes}`).
gha's `check-slide-overflow` ([gha#2478](https://github.com/Morrison-Lab/gha/pull/2478), merged 2026-12-15) measures each slide of a PR's preview decks in a headless browser,
and its sticky PR comment lists the slides that newly run past the frame.
psw states the rule in [Structure slides for the reader](https://morrison-lab.github.io/psw/chapters/teaching.html#structure-slides-for-the-reader)
([psw#832](https://github.com/Morrison-Lab/psw/pull/832)).

A slide break inside a div does nothing, so a figure added inside an example cannot be split from the example's text.
Leave the example as it was, and put the figure in a new example of its own, after a `{{< slidebreak >}}`, whose prose cites the figure and the first example.
Set wide strip subfigures side by side (`layout-ncol=2`) rather than stacked, and move a drawing of the answer into the solution div.
On [dsc#63](https://github.com/Morrison-Lab/dsc/pull/63) (2026-12-19), figures added inside four examples made those slides 1,302 to 2,027px tall against the 700px frame, and this layout brought all four under the frame.

- **Do:** after adding content to a page, read the `check-slide-overflow` comment for the current head, and split any slide it lists.
- **Do:** give a figure that does not fit beside its example's text an example and slide of its own.
- **Don't:** rely on `scrollable: true` to show a slide that is taller than the screen.

(Ezra, 2026-12-15: "even in formats with scrolling-slide options, try to keep each slide to a single screen?";
a sweep that day measured 350 of about 2,000 slides in ifp, mcs, dsc and csci201 taller than the frame.)

## A section header gets its own slide

Put a slide break between every section (level 1) header and the content after it,
so the header is a title slide and the content starts on the next slide.
Do this once for the whole project, in a Lua filter listed under `revealjs: filters:`
(lds uses `filters/section-slide-break.lua`),
not by typing a break after each header in every chapter.
Register the filter with `at: post-quarto`, so a break already typed after a header is not doubled into an empty slide.
The [`slidebreak`](https://github.com/Morrison-Lab/slidebreak) shortcode inserts one break where it is typed,
so it suits a one-off break but not this every-header rule.

- **Do:** check in the rendered deck that each section header stands alone on its slide.
- **Don't:** leave a section header sharing a slide with its first paragraph or box.

(Directive from the user, 2026-10-02:
"put a slide break between every section slide header and the following content",
stated as a general principle for every project.)
