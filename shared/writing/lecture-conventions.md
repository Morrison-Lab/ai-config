# Lecture and slide authoring conventions

Rules for writing lecture notes, slides, and teaching pages in any Morrison-Lab course repository.
They come from Ezra's directions for DATA 571, recorded in the private `Morrison-Lab/lds` repository's `AUTHORING.md`, and apply to every course site: `mcs`, `mds`, `pds`, `sds`, `lds`, and `rme` included.
psw holds the rules, their reasons, and their examples:

- **Exercises:** [Pair each exercise with its solution](https://morrison-lab.github.io/psw/chapters/exercises.html#pair-each-exercise-with-its-solution), and [Keep each question an exercise, and give examples to definitions and results](https://morrison-lab.github.io/psw/chapters/exercises.html#keep-each-question-an-exercise-and-give-examples-to-definitions-and-results)
- **The order of a page:** [Order each page from its problem to its answer](https://morrison-lab.github.io/psw/chapters/teaching.html#order-each-page-from-its-problem-to-its-answer)
- **Units:** [Build every unit from smaller atomic units](https://morrison-lab.github.io/psw/chapters/note-units.html#build-every-unit-from-smaller-atomic-units), [Give each defined term its own div](https://morrison-lab.github.io/psw/chapters/note-units.html#give-each-defined-term-its-own-div), and [Name the synonyms](https://morrison-lab.github.io/psw/chapters/naming-terms.html#name-the-synonyms)
- **Citing results:** [Cite results, not solutions](https://morrison-lab.github.io/psw/chapters/theorems.html#cite-results-not-solutions)
- **Data and figures:** [Use real data and compute every number](https://morrison-lab.github.io/psw/chapters/teaching-illustrations.html#use-real-data-and-compute-every-number), and [Show each idea applied and in a figure](https://morrison-lab.github.io/psw/chapters/teaching-illustrations.html#show-each-idea-applied-and-in-a-figure)
- **Slides:** [Structure slides for the reader](https://morrison-lab.github.io/psw/chapters/teaching-layout.html#structure-slides-for-the-reader)
- **R code:** [Present R results with modern packages](https://morrison-lab.github.io/psw/chapters/teaching-code.html#present-r-results-with-modern-packages), and [Manipulate data with dplyr, not base R](https://morrison-lab.github.io/psw/chapters/teaching-code.html#manipulate-data-with-dplyr-not-base-r)

Read those sections before you write or review a page, and look through the rest of the six chapters that hold most of them:
[Writing for teaching](https://morrison-lab.github.io/psw/chapters/teaching.html), [Writing exercises](https://morrison-lab.github.io/psw/chapters/exercises.html), [Dividing notes into units](https://morrison-lab.github.io/psw/chapters/note-units.html), [Illustrating teaching materials](https://morrison-lab.github.io/psw/chapters/teaching-illustrations.html), [Laying out teaching materials](https://morrison-lab.github.io/psw/chapters/teaching-layout.html), and [Writing code for teaching](https://morrison-lab.github.io/psw/chapters/teaching-code.html).
This file holds only what an agent needs in addition, and some rules that psw does not state yet.

## Structure

- **Exercise and solution markup.**
  Put the worked answer in the repository's solution div (`::: solution` or the `.sol` class), with a `#sol-` id that shares the exercise's slug.
  [`quarto-divs-for-typed-content`](quarto-divs-for-typed-content.md) defines the solution div, and a repository uses the syntax its own `student-qmd` setup expects.
  The slide break between an exercise and its solution is `{{< slidebreak >}}`, never `---`.
- **The exercise before a definition or result.**
  Every `#def-` div, and every result div (`#thm-`, `#lem-`, `#cor-`, or `#prp-`) that you add or edit, follows an exercise that asks the question the div answers.
  The formal div follows the solution div, never inside it.
  [`informal-definitions`](informal-definitions.md) states the underlying rule.
- **The motivating problem that opens a chapter or topic page.**
  Prefer a documented real-world case, as "Use real-world examples for general practice" in [`AGENTS.md`](../../AGENTS.md) says.
  Link the section that holds the idea as well as the idea's definition, and say that it comes below.
  Give the problem no heading, which would also count toward the sibling limit of gha's `check-heading-siblings`.
  On [Morrison-Lab/mcs#274](https://github.com/Morrison-Lab/mcs/pull/274), none of mcs's twelve topic chapters opened with a problem before that PR.
  - **Do:** open the loop-invariants chapter with the Zune 30 leap-day freeze, a loop that never stops.
  - **Don't:** put the problem inside the first section, where it sits under a heading it has nothing to do with ([mcs#274](https://github.com/Morrison-Lab/mcs/pull/274) first placed the download-hash problem under "Congruence modulo n").
- **The pragma for citing a solution.**
  When the result's own proof cites the solution before it and [`check-solution-citations`](https://github.com/Morrison-Lab/gha/blob/main/website/reference/check-solution-citations.qmd) flags the line, put `<!-- check-solution-citations: allow -->` on the same line as the `@sol-` cross-reference.
- **Subfiles hold one unit each and start with no heading.**
  The chapter file is a spine of headings, slide breaks, and `{{< include >}}` calls.
  Name each unit's file `_<stem>_<type>.qmd`, with the div type last (`_def`, `_exr`, `_sol`, `_thm`, `_exm`, `_fig`, `_rem`).
  The files of one idea then share a stem and sort together:
  `_backfitting-update_def.qmd`, `_backfitting-update_exr.qmd`, and `_backfitting-update_sol.qmd` (Ezra, 2026-10-18).
  The type follows an underscore because stems are kebab-case, so an underscore never occurs inside a stem.
  Decompose further when it is a judgment call.
  New and revised content gets one div per subfile, a solution in its own `_sol` file included (Ezra, 2026-10-18).
  Existing files keep their `_def-` style prefix names until a separate rename sweep.
  A subfile that is not otherwise touched keeps its present layout.

## Content

- **State the notation, and name the alternatives** a reader will meet in other sources, in the definition div ([State the notation and its alternatives](https://morrison-lab.github.io/psw/chapters/note-units.html#state-the-notation-and-its-alternatives)).
- **Synonyms:** a `#def-` div title can hold many, as in "Risk, expected loss, population risk, true risk, generalization error, expected prediction error".
  Include the name that another source uses, such as a textbook's (Ezra, 2026-10-15).
- **Computed numbers:** gha's `check-typed-output` flags a comment in a code chunk that stands in for a printed value (`# ->`, `#>`).
  See also [`hypothetical-examples`](hypothetical-examples.md).
  - **Do:** run the code in an executable chunk, and take each number in the prose from inline code.
  - **Don't:** type the result as a comment under the code, or write a computed value into a sentence by hand.
- **Variables in an exercise:** list each variable in a bullet list or a table, with its symbol, its plain meaning and its dataset column ([rme](https://github.com/Morrison-Lab/rme/blob/main/.github/copilot-instructions.md#variable-definitions-in-exercises)).
- **Solution wording:** state the conclusion directly when the figure or context supports one, rather than as a conditional ([rme](https://github.com/Morrison-Lab/rme/blob/main/.github/copilot-instructions.md#solution-wording)).
- **Applied examples and figures:** every topic needs both, on the prerequisite sites as in the lectures.
  Try hard to add a figure: see [`visuals-everywhere`](visuals-everywhere.md#try-hard-to-add-figures).
- **Where a new example goes:** when a div already has examples, or later divs follow it, insert a new example of it right after the div, before any later div.
  Never append it after the block's existing examples ([lds#3969](https://github.com/Morrison-Lab/lds/pull/3969), Ezra, 2026-12-12).
- **Two terms in one definition:** split a pair, such as a population and its distribution, into two divs, and let the second link to the first.
- **Define an object at the most general level that covers every case.**
  Define a distribution by its probability measure, not its CDF, density, or mass function, which exist only in some cases (Ezra, 2026-10-12).
  The special cases follow the definition, as psw's [Order: general definition, then examples](https://morrison-lab.github.io/psw/chapters/defining-terms.html#order-general-definition-then-examples) section says.
  Write a count as math, such as `\abs{\set{u \in U : X(u) \in A}}`, not as words inside `\text{}`.
- **R results:** psw's rule on modern packages covers what the reader sees.
  Avoid ggfortify's `autoplot()` for `lm` fits, since it warns that `fortify(<lm>)` is deprecated.
  Reading a single value out of a fit for inline code (`coef(fit)[["x"]]`) is fine.
  Add each package to the repository's render dependencies in the same PR.
- **Cross-references to later content:** psw's rule on figures, tables, and results covers equations too (Ezra, 2026-10-08).
  Make the example that shows a figure, not an earlier definition, refer to it.
  See [`forward-references`](forward-references.md).
- **Put media links beside the content they support.**
  See [`media-links-beside-content`](media-links-beside-content.md).
- **Place each topic in the earliest course site whose readers need it.**
  See [`course-sequence`](course-sequence.md).
- **Sort redundant versions: example, exercise, lab exercise, then the bank** (Ezra, 2026-11-19, amended 2026-11-20).
  When examples or exercises repeat one idea with different numbers or data, keep the first as a worked `#exm-` and the second as an in-notes `#exr-`.
  The third may be a lab exercise, where the course has labs.
  Move every version beyond those slots to the exercise bank for homeworks and exams:
  the fourth and later where a lab takes the third, and the third and later where there is no lab exercise.
  A lab never reuses a lecture example or exercise: labs have their own set, parallel to the lecture's.
  See [`course-repos`](../../memories/course-repos.md) for where the bank lives and how to move an item.
  Apply it to a passage you are editing, not as a sweep.
  A hand-worked question and its real-data version are not redundant versions, as psw's section on keeping each question an exercise says.
- **Do not answer graded work in student-facing notes.**
  Check the grading repository before writing a solution, and use a different example when an exercise is graded.
- **Never name a private repository or its paths on a student-facing page, not even in an HTML comment.**
  Pandoc copies an HTML comment into the rendered HTML, so the published page source carries it.
  Keep such a note in an unrendered file beside the page's subfiles, such as a `README.md`.
  Measured on Morrison-Lab/mcs#168 (2026-11-13): a comment that named the grading repository and the quiz's path shipped on the public page, fixed in Morrison-Lab/mcs#169.
  - **Do:** write "the graded week-1 quiz" in the comment, or move the note to an unrendered README.
  - **Don't:** write the private repository's `owner/name` or file path in a `<!-- -->` comment on a page.

## Dates of Ezra's decisions

psw states these rules without the date on which Ezra decided them:

- 2026-10-08: an example after every abstract div.
- 2026-10-09: the properties of a defined object outside its definition div, R results through modern packages, and dplyr over base R.
- 2026-10-12: one term per definition div.
- 2026-10-26: cite results, never solutions.

## Prose

Write plain, literal sentences, with [one idea in each](https://morrison-lab.github.io/psw/chapters/inclusive-writing.html#put-one-idea-in-each-sentence).
The detailed rules are in [`plain-prose`](plain-prose.md), [`ai-tells`](ai-tells.md), and [`ambiguous-reference`](ambiguous-reference.md), and in psw's [Rules that apply to all writing](https://morrison-lab.github.io/psw/chapters/teaching.html#rules-that-apply-to-all-writing) section.

## Related

- [`definition-crossrefs`](definition-crossrefs.md), [`informal-definitions`](informal-definitions.md), [`forward-references`](forward-references.md), [`semantic-line-breaks`](semantic-line-breaks.md)
- [`notes-content-rules`](notes-content-rules.md): state the estimand, link prerequisite definitions, talk about ideas not the notes, keep expository content out of labs.
- [`quarto-divs-for-typed-content`](quarto-divs-for-typed-content.md): custom div types and how to check a page.
- [`quarto-remarks-vs-callouts`](quarto-remarks-vs-callouts.md): what belongs in a remark, and what in a callout.
- [`quarto-revealjs-div-styling`](quarto-revealjs-div-styling.md): style div boxes on slides as on the web page.
