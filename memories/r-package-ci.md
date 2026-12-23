# R-package CI: test steps, version and news gates, altdoc docs builds

Satellite of [`github-actions.md`](github-actions.md), split when that file was within 30 lines of its 1,250-line limit ([#1306](https://github.com/Morrison-Lab/ai-config/issues/1306)).
[`r-linting.md`](r-linting.md) covers lintr.

- **A bare `devtools::test()` in a gating CI step never fails the job.**
  `devtools::test()`'s signature sets `stop_on_failure = FALSE` and forwards
  it to `testthat::test_local()` --- overriding `test_local()`'s own `TRUE`
  default (verified in `r-lib/devtools` `R/test.R`) --- so under
  `shell: Rscript {0}` the step exits 0 even when tests fail. Pass
  `stop_on_failure = TRUE` explicitly in any step whose purpose is to gate.
  (gha#272: `update-snapshots.yml`'s post-`snapshot_accept()` verification
  re-run shipped this way for the capability's whole released life --- a
  still-failing suite exited 0 and the broken snapshots were committed and
  pushed anyway; surfaced only when the new reference page's description of
  the gate was fact-checked against the implementation in review.)

- **The whole per-PR dev-version-bump chore below is obsolete once a repo
  adopts `Morrison-Lab/gha`'s new `bump-dev-version`/`version-check`
  capabilities (gha#390, tracking gha#388).** Those replace the "bump
  `DESCRIPTION` above `main`, re-bump after every merge" convention with an
  auto-bump-on-`main`-merge workflow plus an inverted `version-check` that
  fails a PR if it touches `Version:` at all --- so once a repo migrates,
  every bullet below about bumping, re-bumping, or the `no version increment`
  label bypass no longer applies to that repo. Not deleted here because most
  repos (bcs, serocalculator, serodynamics included) haven't migrated yet;
  check whether the repo in front of you has adopted the new workflow before
  following this chore.
- **Both bcs PR gates have a label bypass for non-user-visible changes.** `version-check`
  (`version-check.yaml`, derived from RMI-PACTA's R-semver-check) does a pure version
  comparison and fails if the PR branch version ≤ main's, **but** it skips when the
  `no version increment` label is present. The changelog check (`news.yaml` ->
  gha `check-news.yml`) skips with the `no changelog` label. Both workflows trigger on
  `labeled`/`unlabeled`, so adding the labels re-runs and clears them with no push. For a
  CI-only / workflow-only PR (no user-visible R-package change), apply **both** labels
  rather than bumping `DESCRIPTION` and editing `NEWS.md`.
  (Verified on ucdavis/bcs#236 ---
  corrects an earlier note that claimed `version-check` had no bypass.)
- **That bypass is per-repo, not a property of the shared workflow.**
  `UCD-SERG/serocalculator`'s `version-check.yaml` gates every later step on a
  `check_label` step reading `no version increment`, and bcs has the bypass per the
  note above (its mechanism not checked here).
  `UCD-SERG/serodynamics`'s copy of the same RMI-PACTA-derived workflow has no
  such step at all, so its `stopifnot(working_version > compare_version)` is
  unconditional and a CI-only PR there **must** bump `DESCRIPTION`.
  The files look alike enough that the difference is easy to miss, so run
  `grep -c check_label .github/workflows/version-check.yaml` in the repo you are
  actually in before reaching for the label.
- **A workflow-only PR is the one that forgets the bump**, because nothing in the
  diff is about the package.
  The familiar failure is main advancing past you into parity; this one never
  bumps at all, so the branch sits at parity from its first commit and
  `version-check` goes red on a diff containing no R code.
  Compare `grep ^Version DESCRIPTION` against
  `git show origin/main:DESCRIPTION | grep ^Version` before pushing, whatever the
  diff contains.
  (2026-07-31: `serodynamics#282` and `serocalculator#627`, both
  `.github/workflows/`-only, both red for this reason.)
- **bcs `docs` build (altdoc) EXECUTES the rendered man-page examples.** altdoc
  renders each `man/*.Rd` to a `man/*.qmd` and runs the example chunk, so
  `@examplesIf FALSE` does NOT protect an example --- the code still runs and a
  data-dependent call fails the `docs` job (`object 'pt_a' not found`). For any
  example that needs the protected/real cohort, use `\dontrun{}` (altdoc renders
  it without evaluating), matching the existing convention (e.g.
  `R/calc_ip_weights.R`). Runnable examples with self-contained synthetic data
  are fine and do execute. (Hit on ucdavis/bcs#238.)
- **altdoc's `$ALTDOC_MAN_BLOCK` sidebar placeholder is grouped and
  internal-aware as of 2026-07; the hand-authored workaround it used to need
  is retired.** It formerly flat-listed every `man/*.Rd` under one ungrouped
  "Reference" section with `@keywords internal` topics included, which is why
  consuming repos hand-wrote `section:`/`contents:` entries pointing at
  `man/<topic>.qmd` in `altdoc/quarto_website.yml` (`UCD-SERG/serocalculator#575`).
  altdoc now reads an `altdoc/reference.yml` and builds BOTH surfaces from it
  --- the reference index page and the sidebar --- so the grouping is declared
  once and there is nothing left to keep in step. `.select_topics()` aborts the
  render on a topic name with no backing `.Rd`, and warns by name for any
  exported topic no section claims while dropping it into a trailing `Other`
  section; an internal topic is excluded unless explicitly named, and naming it
  opts it back in. `sidebar_labels: name-and-title` prefixes each entry with the
  function name --- titles alone are genuinely ambiguous in practice, e.g.
  serocalculator's `as_pop_data`/`load_pop_data` rendered as two adjacent
  identical lines. Migrating off the hand-written pair is a net deletion: drop
  `altdoc/reference.qmd`, replace the `Reference` block in
  `quarto_website.yml` with `$ALTDOC_MAN_BLOCK`, and move the grouping into
  `reference.yml`. Verify by generating the index from the new config and
  diffing section names, topic order, and count against the deleted
  `reference.qmd` --- eyeballing the built site will not catch a reordering.
  (`UCD-SERG/serocalculator#625`.)
- **A vendored copy of a docs feature drifts within days --- prefer altdoc's
  own `$ALTDOC_*` variable, and remember `sidebar_fold` sets the fold control's
  starting state without creating the control.** The sidebar-fold button began
  as a hand-written `altdoc/sidebar-fold.html` plus a matching `styles.css`
  block copied into two repos; within a week one repo had changed its copy to
  start folded and the other never heard about it. altdoc now ships it:
  `include-in-header: $ALTDOC_SIDEBAR_FOLD` under `format: html:` stages the
  snippet into `_quarto/` at render time with script and style in one file.
  The starting state is separate --- `sidebar_fold` in `altdoc/reference.yml`,
  valid values `expanded` (the default) and `collapsed`. **Omitting it on a
  repo that previously started folded silently reverts to open**: the site
  renders fine and nothing warns, so a repo carrying non-default behavior must
  set it explicitly during the migration. `check_altdoc()` reports a
  `sidebar_fold` set with no settings file referencing `$ALTDOC_SIDEBAR_FOLD`
  (and one set for a non-`quarto_website` generator), which is the check that
  catches the half-wired case --- but it is opt-in, so it will not fire during
  an ordinary `render_docs()`. An unrecognized `$ALTDOC_*` variable is left in
  the settings file verbatim rather than dropped, so pointing
  `include-in-header` at one before the altdoc pin supports it fails the Quarto
  build outright rather than degrading. (`d-morrison/altdoc#103`/`#104`,
  `ucdavis/bcs#528`, `UCD-SERG/serocalculator#626`.)
- **`NEWS.md` section headers need a blank line before them.** A bullet that ends
  immediately before a `## Next-section` heading (no blank line) can cause
  `utils::news()` to misparse adjacent sections. Always leave one blank line
  between the last bullet of a section and the next `##` heading. (bcs#275:
  `## Internal` bullet → `## Tests` with no blank line; bot caught it.)

- **bcs `test-coverage` (codecov) is NOT a required check.** A coverage drop
  leaves the PR `mergeable_state: unstable` (not `blocked`) and does not block
  the merge --- `docs`, `version-check`, the R-CMD-check matrix, lint, and
  spellcheck are the required ones. So a PR that adds integration code only
  exercisable against protected data (which inherently lowers coverage) can
  still merge once the required checks are green. (Verified merging #238.)
- **During a long review, re-bump `DESCRIPTION` after every `main` merge.**
  `version-check` compares the PR version to *current* main; if main advances
  (another PR bumps `0.0.0.905x`) and you merge main in, the PR's version is no
  longer strictly greater and version-check flips to failing even though it
  passed before. Bump again (e.g. `9057` -> `9058`). (Hit on #238 after main
  moved to 9057.)
- **bcs object-name lint (`.lintr.R` custom `snake_case_ACROs1` rex regex)**
  rejected study/protocol codes like `ab507bs` (a lowercase segment with letters
  *after* digits) until the lowercase branch was widened to
  `some_of(lower), zero_or_more(one_of(lower, digit))`. As of #238 such
  alphanumeric codes are valid name components; before that they failed
  `lint-changed-files` with `object_name_linter`.
- **Sync vignette captions with R-source axis labels after a label fix.**
  A `plot_*()` function's y-axis label and its vignette figure caption often
  carry the same phrase. Changing the axis label in the R source without
  updating the caption leaves a stale inconsistency that the next review round
  will catch. After fixing an axis label, grep the vignette:
  `grep -r "old phrase" vignettes/` to find and update matching captions.
  (bcs#253 round 3.)
- **Check the column's scale before writing an axis label.**
  A `prep_*()` column computed as `mean(...) * 100` is a 0-100 percentage;
  the axis label must say `%`, not `"Probability of …"` (which implies 0-1).
  Inspect the prep function's body or roxygen `@returns` to confirm the scale.
  (bcs#253: `pct_annual` was 0-100, not 0-1 --- label was wrong.)
- **Use `geom_point() + geom_errorbar()` for data with a meaningful non-zero minimum.**
  `geom_col()` draws bars from 0; for enrollment-age data (40-70+) this wastes
  most of the chart area and makes ±SD intervals visually tiny. Use
  `geom_point(size = 3) + geom_errorbar(...)` when 0 is not a meaningful
  reference point. (bcs#253: `plot_results_baseline` switch from `geom_col`.)
- **Use `helper-*.R` for shared testthat setup.**
  testthat 3 auto-sources `tests/testthat/helper-*.R` before any tests run.
  Put shared setup (e.g. `make_pt_data()`) in a `helper-*.R` rather than
  repeating it across test files. One test file per source file is the bcs
  convention --- `test-plot_fn.R` for `R/plot_fn.R`.
  (bcs#253.)
