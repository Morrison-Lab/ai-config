# Quarto: style and lay out revealjs slides

Slides need the same div boxes and colors as the web page, and each slide should fit one screen where that costs nothing.

psw holds the rule: [Structure slides for the reader](https://morrison-lab.github.io/psw/chapters/teaching-layout.html#structure-slides-for-the-reader).
Read that section for what goes on a slide, text size, speaker-notes remarks, proofs, and when to leave a slide long.

This file holds only what an agent needs in addition.
psw keeps body text off section slides, and this file adds how to do that once for a whole project.

## Give slides the same div boxes and colors as HTML

Theorem-like and callout divs (`#def-`, `#thm-`, `#exr-`, `#sol-`, custom callouts) render as boxed, colored blocks in HTML,
but the `revealjs` format renders them as plain text unless the project styles them.
Style those divs for `revealjs` in the deck's theme SCSS or through the same callout extension the HTML format uses.

- **Do:** give every theorem-like and callout div a border and background in the `revealjs` output, matching the HTML colors by div type.
- **Don't:** accept a deck where a definition's box is invisible because the styling exists only for `html`.

(Directive from the user, 2026-09-25: "can we add the div boxes and colors in
revealjs format? ... it's not clear where the formal definition ends and the
commentary begins", stated as a general principle for every project.)

## Slide text fills the slide

psw holds the rule: [keep a deck's text at the default size of its theme, or larger](https://morrison-lab.github.io/psw/chapters/teaching-layout.html#keep-slide-text-at-its-default-size).
It covers Quarto's `smaller` option, custom themes, what to do with a dense slide, and what to check before and after you change a deck's text size.

To look at every slide in a headless browser, step through the deck with `Reveal.next()`.
The rule began with the lds big-ideas deck, where a smaller base font left most of each short slide empty.

(Directive from the user, 2026-10-02: "can we make the default font size bigger in revealjs format? ... most of the slide is empty", stated as a general principle for every project.)

## Aim for one screen per slide, but do not force it

psw's section says which changes are worth making to a long slide, and that none of them comes first
([psw#832](https://github.com/Morrison-Lab/psw/pull/832)).
Ezra's words behind that section, all 2026-12-19:

- 06:25 PST: "don't overdo it with breaking up long slides", since a deck cut into many short slides loses the thread between them.
- 06:29 PST: "it's ok for slides to be longer than one screen, when it doesn't make sense to split the content between slides or shrink it".
- 13:01 PST: "i didn't mean to prioritize shrinking and cutting down prose either;
  don't overdo it with forcing slides into one screen by any means".
  The 13:01 remark withdrew an earlier version of this section that put the fixes in a fixed order (shrink, trim, then break).

Type the slide break as `{{< slidebreak >}}`.
psw's list omits one change: put two figures side by side (`layout-ncol=2`) where they read as well that way.
Examples of a slide to leave long are a proof or a derivation the audience must follow as one unit, a figure that would be unreadable any smaller, and prose the slide needs.

gha's `check-slide-overflow` ([gha#2478](https://github.com/Morrison-Lab/gha/pull/2478), merged 2026-12-15 PST) measures each slide of a PR's preview decks in a headless browser,
and its sticky PR comment lists the slides that newly run past the frame.
The check only warns.

A slide break inside a div does nothing, so when a figure added inside an example still does not fit,
leave the example as it was and put the figure in a new example of its own, after a `{{< slidebreak >}}`, whose prose cites the figure and the first example,
and move a drawing of the answer into the solution div.
On [dsc#63](https://github.com/Morrison-Lab/dsc/pull/63) (2026-12-19), figures added inside four examples made those slides run past the frame, and this layout brought all four under it.
No check can tell a needed split from an excessive one, since a short slide is sometimes right, so this part is a writer and reviewer judgment.

- **Do:** after adding content to a page, read the `check-slide-overflow` comment for the current head, and for each slide it lists, make a change only if it improves the slide.
- **Do:** leave a slide long, with a reason on the PR, when no change improves it.
  Open that PR comment with `Preview reports answered:`, since `scripts/check-pr-fully-clean.py` blocks on an unanswered report ([#7716](https://github.com/Morrison-Lab/ai-config/issues/7716)).
- **Don't:** shrink a figure, cut prose, or add slide breaks only to get a slide under the frame.
- **Don't:** treat one fix as the one to try first.

(Ezra, 2026-12-15: "even in formats with scrolling-slide options, try to keep each slide to a single screen?";
a sweep that day measured 350 of about 2,000 slides in ifp, mcs, dsc and csci201 taller than the frame.)

## Split a long proof into two proof divs

A proof that the audience must follow as one unit stays on one long slide.
When a proof does have a natural seam, each slide must make sense to a reader who sees only that slide.
The three proofs of [mcs#516](https://github.com/Morrison-Lab/mcs/pull/516) took six reviews, mostly for the points below
([#7438](https://github.com/Morrison-Lab/ai-config/issues/7438)).

- **Do:** end the first proof div, add a `{{< slidebreak >}}`, and open a second `::: {.proof name="continued"}` div.
- **Do:** start the second part by restating the facts it uses.
  Link each term again at its first use there, and give the same reasons the first part gives, such as "since $q s + t$ is an integer".
- **Do:** before the first push, render the changed divs alone in a deck, and compare each slide's height with the deck's frame (1050 x 700 by default).
- **Don't:** split an exercise's solution into a "continued" div.
  gha's `check-exercise-before-result` then reports that the result after it has no exercise.
  Split the exercise into two single questions instead.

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
