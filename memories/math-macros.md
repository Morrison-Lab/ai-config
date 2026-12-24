# Use the shared math-macros library for all LaTeX math

Split out of [`preferences.md`](preferences.md) at the 1250-line gate (ai-config#1306, ai-config#694 pattern).

Write math in lab Quarto/LaTeX manuscripts with the shared [`Morrison-Lab/macros`](https://github.com/Morrison-Lab/macros) submodule (formerly `d-morrison/macros`, vendored at `inst/analyses/macros`, included via `{{< include .../macros/macros.qmd >}}`), not ad-hoc raw LaTeX --- it gives every document the same polished, condensed notation from one versioned source.
This applies to LaTeX math in any project, repo, or format (Quarto, R Markdown, LaTeX, roxygen, slides, docs), not only manuscripts, and is mandatory for every equation, not a polish pass: use the semantic macro wherever one names the concept (an expectation is `\E`, not a raw `\mathbb{E}`).
Keep the submodule up to date, and add new semantic macros to it (via a PR to `Morrison-Lab/macros`, which carries a standing `mwc` grant) whenever a needed concept has no macro, rather than defining one-off commands inline.
(Directive from the user, 2026-10-02, on a manuscript equation that wrote out an expectation in raw LaTeX: "you're supposed to always use semantic macros wherever applicable, and add new semantic macros as needed";
then "anytime we're writing latex math in any project/repo/etc, use the macros repo".)
More generally, there should be very few instances where it's necessary to use `\cb` or `\sb` directly;
instead write and use command versions of operator macros that take arguments and wrap them in delimiters automatically (e.g. `\Expf{X}` / `\E{X}`, `\Var{X}`, `\Prf{A}`, `\expf{x}`), rather than manually chaining bare operators with delimiter macros like `\Ep\sb{X}`.
Direct use of `\cb`, `\sb`, `\paren` is reserved for raw sets, manual brackets, or arithmetic groupings that do not denote standard operators.
(Directive from the user, 2026-10-07: "more generally, there should be very few instances where it's necessary to use \cb or \sb directly;
instead we should write command versions of operator macros that take arguments and wrap them in delimiters, like `\expf` does".)
When the macros PR can't happen in the session, a repo-local macro file is the stopgap, and every macro added to one gets an issue in `Morrison-Lab/macros` in the same turn, listing its definition and meaning, so it reaches the shared library.
(Directive from the user, 2026-10-05, after [Morrison-Lab/sds#54](https://github.com/Morrison-Lab/sds/pull/54) added 13 repo-local macros without one: "any time you create new macros like that, you should file an issue in macros".
Filed afterwards as [Morrison-Lab/macros#103](https://github.com/Morrison-Lab/macros/issues/103).)
Write a product of two vectors that gives a number as a dot product (`\dprod{\vx}{\vbeta}`), not a transpose product or inner-product brackets, wherever feasible;
the transpose stays for matrix products, outer products and quadratic forms (see `skills/use-math-macros/SKILL.md`, "Prefer dot products").
(Directive from the user, 2026-10-08, on `Morrison-Lab/lds#488`: "let's use dot products over transpose products and inner products where feasible".)
A semantic macro is named for meaning, not for the letter it prints: outside a passage about the notation itself, write no Greek letter in math, raw (`\delta`) or inside a letter-named macro (`\vdelta`, `\hb`, `\eps`), except a one-off with no semantic category (see `skills/use-math-macros/SKILL.md`, "No Greek letters in math source").
(Directive from the user, 2026-10-08: "I don't want any hardcoded greek letters in latex expression, even in compounds like \vdelta;
that's still not a semantic macro".)
The same holds for literal Latin letters: outside a passage about the notation itself, write none in math except a one-off with no semantic category, because the library has macros for outcome variables, covariates and generic parameters, so one-offs should almost never be needed;
add macros whenever helpful.
New macros always go in `Morrison-Lab/macros`, never in an applied repo, unless the repo explicitly overrides one specific macro.
(Directive from the user, 2026-10-16: "all agents must always use semantic macros;
never use literal latin or greek symbols in math expressions except for one-offs that don't correspond to a semantic category.
and we even have semantic macros for outcome variables, covariates, and generic parameters, so one-offs should almost never be necessary.
add more macros whenever helpful", and "new macros should always go into our macros repo, never into applied repos (unless you're explicitly overriding the default macros repo for a specific semantic macro)".)
`scripts/check-raw-math.py` lints for raw operators, and `hooks/warn-raw-math-notation.py` warns at write time.
The `use-math-macros` (alias `macroize`) skill is the executable procedure.

Two gotchas: `git submodule update --remote` bumps the tracked gitlink, which dirties `git diff HEAD` --- do it in a worktree, never a checkout running provenance-stamped SLURM jobs.
And custom macro command-names leak into `spelling::spell_check_package()` for `.qmd` files under `vignettes/` (the spelling filter strips common LaTeX like `\text`/`\frac` but not custom macros), so add every macro name used, plus genuine terms, to `inst/WORDLIST`;
files under `inst/analyses/` are not spell-checked.
For the PMF/PDF/event-probability notation macros lab probability manuscripts use (`\P(...)`, `\p(...)`, `\Pr(...)`) and the `\mA`/`\vw`/`\vb` macro-collision gotchas in `macros.qmd`, see [`memories/quarto-sites.md`](quarto-sites.md)'s "Notation macros in probability course sites" entry.

This is the author-side half;
the review-side counterpart is `Morrison-Lab/gha`'s `claude-code-review.yml` `check-latex-macros` opt-in input (gha#204), which flags PR-diff LaTeX simplifiable via an existing macro and nontrivial expressions repeated 3+ times as new-macro candidates.
It needs `checkout-submodules: true` alongside it (the reviewer has no network-fetch tools, so it can only read macro definitions from a locally checked-out submodule).
