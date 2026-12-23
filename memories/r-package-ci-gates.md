# R-package PR CI gates

Split out of [`r-quarto.md`](r-quarto.md) at the 1250-line gate (ai-config#1306, ai-config#694 pattern).

Scope: R-package PR CI gates (the repository owner / UCD-SERG R packages, e.g. `bcs`)

- These repos gate PRs on a **changelog check** (`news.yaml` / "Check Changelog Action") and a **version-check**.
  Historically a user-visible PR needed **both** a `NEWS.md` entry under `# <pkg> (development version)` **and** a `DESCRIPTION` `Version:` dev-bump (e.g. `0.0.0.9053` → `.9054`), or CI failed.
  Add them up front rather than waiting for the red check.
  (Observed on [ucdavis/bcs#223](https://github.com/ucdavis/bcs/issues/223).)
  For a **non-user-visible** PR (CI/workflow-only), the `no changelog` + `no version increment` labels may skip both, but that bypass is per-repo and serodynamics has none: see the label-bypass note in `memories/r-package-ci.md`.
  **This per-PR dev-bump convention is what `Morrison-Lab/gha`'s new `bump-dev-version`/`version-check` capabilities ([gha#390](https://github.com/Morrison-Lab/gha/pull/390), tracking [gha#388](https://github.com/Morrison-Lab/gha/issues/388)) exist to retire** --- both were engineered as a direct fix for the merge-conflict-on-`DESCRIPTION` problem this convention structurally guarantees (every PR bumping the same `Version:` line collides with every other open PR doing the same).
  Once a repo migrates: `DESCRIPTION`'s `Version:` is bumped automatically by a bot PR after every merge to `main`, never by hand in a feature PR;
  `version-check` inverts to fail a PR if its `DESCRIPTION` differs from `main`'s **at all** (rather than requiring it to exceed `main`'s), with the same `no version increment` label as an escape hatch for a genuine manual release-version bump (`usethis::use_version()`, which still exists outside this automation);
  and the whole "bump above main, re-bump after every merge" chore described above and in `memories/r-package-ci.md`/`memories/claude-bot-workflows.md` no longer applies.
  As of this writing (2026-07-31) no lab repo has migrated yet --- check a given repo's own `.github/workflows/version-check.yml` / `version-check.yaml` before assuming which regime it's under.
  The `news.yaml`/changelog-entry half above is unaffected until a separate `news.d`-fragment capability ships (deferred;
  see [gha#388](https://github.com/Morrison-Lab/gha/issues/388)).
- **`read.dcf()` does not error on a DCF file with a duplicate top-level field;
  it silently keeps whichever occurrence comes LAST.**
  Confirmed with a live call, not assumed: a two-line `Version: 1.2.3` / `Version: 1.2.4` stanza parses cleanly and returns `1.2.4`.
  This is the general fact behind `configure-gitattributes`'s never-`merge=union`-on-`DESCRIPTION` row (`skills/configure-gitattributes/SKILL.md`) --- a union-merged `DESCRIPTION` with two `Version:` lines is not a loud parse failure, it's a silent pick of one side, which is worse.
  Watch for the same trap anywhere else a merged or hand-edited DCF file (`DESCRIPTION`, a `Packages` index) gets read back: a check that assumes malformed DCF would be caught by the parser is assuming the wrong failure mode.
  ([ai-config#979](https://github.com/Morrison-Lab/ai-config/pull/979), 2026-07-31: an earlier draft of that SKILL.md row claimed a duplicate `Version:` field "breaks every DCF parser (`read.dcf()`, ...)", which a live `Rscript` call showed to be backwards.)
- The **Spellcheck** job (`spelling::spell_check_package()`) fails on any word not in `inst/WORDLIST`.
  For one-off non-dictionary words in NEWS/prose, prefer rewording (e.g. "uncaptioned" → "without captions") over polluting WORDLIST;
  add to WORDLIST only for real domain terms you'll reuse.
  - **When the offending token is a code identifier or a literal log/warning message** (e.g. quoting `non-integer #successes in a binomial glm!` in a NEWS entry, which tripped on `glm`), wrap it in backticks as inline code instead, because the spellcheck parses markdown and skips code spans, and backticking a `pkg::fn()`/identifier/message is the correct markdown style anyway.
    Cleaner than both rewording and a WORDLIST add.
    ([ucdavis/ettbc#30](https://github.com/ucdavis/ettbc/pull/30).)
  - **Cross-repo issue refs and bare domain names are spellable-token sources too, not just code identifiers.**
    The checker splits on punctuation, so an unbackticked `d-morrison/altdoc#26` flags `morrison`, and `rdrr.io` flags both `rdrr` and `io`.
    Backtick them (existing NEWS entries already backtick cross-repo refs, so this matches convention), and reword genuinely-prose words instead of listing them (`undiscoverable` → "cannot discover").
    ([ucdavis/bcs#375](https://github.com/ucdavis/bcs/issues/375): four tokens flagged from one NEWS entry, fixed with zero WORDLIST additions.)
  - **A Quarto `{{< include >}}` path is a spellable-token source too, and the backtick remedy above cannot be applied to it.**
    The two bullets above are both tokens someone typed as prose;
    an include path is machinery, so the natural assumption is that the checker skips it.
    It does not.
    Hunspell splits on hyphens, so every dash-separated segment of a kebab-case filename becomes a word: `{{< include methodology/_checking-nlm-convergence.qmd >}}` flags `nlm`.
    Backticking the shortcode would disable the transclusion, so where a repo's convention is underscore-prefixed kebab-case subfiles (as in UCD-SERG repos and the lab manual's "Using Includes for Modular Content"), the **filename itself** has to be composed of dictionary words.
    Prefer renaming the subfile over adding the token to `inst/WORDLIST`, which puts a path artifact into a word list and then silently permits that bare token everywhere else in the prose.
    ([UCD-SERG/serocalculator#635](https://github.com/UCD-SERG/serocalculator/pull/635), 2026-08-07: `nlm` failed Spellcheck at `methodology.qmd:1014`.
    Every other `nlm` in that article sat inside backticks or a code chunk, so the only bare occurrence came from a filename rather than from anything the prose said.
    Renamed to `_checking-convergence-codes.qmd`, with no WORDLIST addition.)
  - **When a whole page is a stack of includes, strip the shortcode lines before checking instead of renaming.**
    `spelling::spell_check_files()` (2.3.x) parses `.qmd` as Markdown and skips code spans, so a sweep over `chapters/**/*.qmd` works --- but a chapter file that is forty `{{< include ai-tools/<slug>.qmd >}}` lines reports `ai`, `qmd`, `claude`, and every other path segment dozens of times, and there is nothing to rename.
    Copy the files to a temp dir, drop lines matching `^\s*\{\{<.*>\}\}\s*$`, and check the copies.
    ([Morrison-Lab/wai#177](https://github.com/Morrison-Lab/wai/issues/177), 2026-09-01: 191 raw hits on the chapters, of which the include paths were the bulk;
    `spell_check_package()` had never scanned them because they are not vignettes.)
  - **That same scope fact is a false-negative trap, not only the false-positive one above.**
    Because book chapters are not vignettes, a word's presence in a `.qmd` chapter of a repo whose CI is green is no evidence that the word passes Spellcheck --- that chapter was never read.
    - **Do:** settle a WORDLIST question by running `spelling::spell_check_package(".")`, whose file set is the authority.
    - **Don't:** conclude a word is safe because `git grep` finds it elsewhere in the repo.
    (Recorded again 2026-09-27 with the consequence inverted, on [Morrison-Lab/qbt#79](https://github.com/Morrison-Lab/qbt/pull/79): a new README section used `submodule`, which `chapter2.qmd` already carried on a green `main`, so no WORDLIST change looked needed;
    `Spellcheck` --- a required context --- then went red on the PR.)
- **Regenerating `man/*.Rd`: run `devtools::document()` (or `roxygen2::roxygenise()`) --- never hand-edit the `.Rd`.**
  A `docs-check` / `R-check-docs` job runs `roxygenize()` then `git diff --exit-code man/`, so a roxygen edit with a stale `man/*.Rd` fails;
  the fix is to regenerate, not to hand-write the `.Rd`.
  **If the toolchain looks missing** (a bare-R cloud/web sandbox with no `devtools`/`roxygen2`), install it --- `install.packages("roxygen2")` plus the package's own `Imports` so `pkgload::load_all()` can load it --- and run `roxygen2::roxygenise()` (`devtools::document()` if `devtools` is also installed).
  Treat "no R toolchain" as a resource to obtain (growth-mindset), not a reason to edit `.Rd` by hand.
  (Corrected 2026-07-20: on [serocalculator#562](https://github.com/UCD-SERG/serocalculator/pull/562) I hand-edited two `.Rd` files instead of installing roxygen2 and running `document()`;
  the user's rule is to run the generator.)
  - **An UNTRACKED file in `R/` silently poisons the generated `NAMESPACE`, and the damage lands in a tracked file.**
    `document()` reads the working tree, not the index, so a `.R` file that git does not track still gets roxygenized: its `@export` becomes an `export()` line in `NAMESPACE`, and its `.Rd` appears in `man/`.
    Only the `NAMESPACE` edit is to a tracked file, so `git status` shows one innocuous-looking modification while the source backing it is invisible to every other checkout.
    Local `R CMD check` passes, since the file is on disk.
    CI fails instead, or --- worse --- the export merges and `main` names a function nobody else has.
    The tell is an `export()` line in a `document()` diff for a function this change never touched.
    Before committing a regenerated `NAMESPACE`, run `git status --short R/` and account for every `??`.
    This is the R case of the general hazard that a generator's input set is the working tree rather than the commit.
    (`ucdavis/bcs`, 2026-08-02: an untracked `R/prep_adherence_by_month.R`, sitting in the tree since Jul 21, put `export(prep_adherence_by_month)` into a `document()` commit on a PR branch.
    It never reached `main` only because that commit was never pushed.)
  - **Match the package's pinned roxygen2 version before trusting generated output.**
    Different roxygen2 versions can rewrite the same `.Rd` differently, so a local version that differs from the one CI uses can produce a misleading diff.
    Install and verify the version recorded by the project's lockfile (or otherwise used by CI), regenerate, and inspect the resulting diff before pushing.
    ([ucdavis/bcs#448](https://github.com/ucdavis/bcs/issues/448), 2026-07-28.)
  - **Avoid `@inheritParams` or `@inheritDotParams` from packages with dynamic/transitive documentation.**
    Inheriting documentation from wrappers like `gtsummary::tbl_summary` pulls in transitive `cards::ard_tabulate` parameter descriptions whose text varies between upstream package versions.
    When local and CI package versions differ, `roxygen2::roxygenise()` generates unexpected diffs that fail CI `docs_check`.
    Write explicit `@param` tags (and document `#' @param ... Additional arguments passed to [pkg::fn]`) for wrapper functions instead of inheriting dynamic dot-params.
- **Hand-editing `.Rd` is a genuine last resort, only when installing the toolchain truly fails** (offline / locked-down sandbox).
  If forced to it, keep the edit safe: roxygen copies `@format`/`@param`/`@return` prose verbatim into the `.Rd` and `roxygenize()` is deterministic, so a **same-length word swap** (e.g. `biannual`->`biennial`) reproduces exactly what `document()` would generate.
  For a larger edit, first verify the transform empirically --- diff an existing `\item{}` block's roxygen source (stripped of its `#'` prefix) against its rendered `.Rd` lines;
  roxygen with `markdown = TRUE` preserves line breaks and converts `` `x` `` to `\code{x}` (and `**bold**` to `\strong{}`, `[text](url)` to `\href{}{}`) --- then validate your hand-edit with a scripted transform-and-diff (`` perl -pe 's/`([^`]+)`/\\code{$1}/g' `` piped to `diff` against the `.Rd`). Watch `@inheritParams`/`@inherit`: editing one function's roxygen also changes every inheriting function's `.Rd`, so grep `man/` for the changed sentence.
  ([bcs#225](https://github.com/ucdavis/bcs/issues/225);
  [serocalculator#562](https://github.com/UCD-SERG/serocalculator/pull/562) --- but prefer installing the toolchain over all of this.)
- **Codoc mismatch with escaped-dot defaults: limit the lesson to the observed case.**
  In [d-morrison/altdoc#30](https://github.com/d-morrison/altdoc/pull/30), changing the default regex from an escaped dot (`\\.`) to a bracket expression (`[.]`) resolved an `R CMD check` codoc mismatch for `setup_github_actions()`.
  Keep this note scoped to that concrete escaped-dot case;
  avoid generalizing to other escape sequences without direct evidence.
  ([d-morrison/altdoc#30](https://github.com/d-morrison/altdoc/pull/30), 2026-07-22.)
- **Internal helper functions as default argument values appear literally in `.Rd` usage blocks.**
  If you write `foo = .helper_default()` as a parameter default, the roxygen `\usage{}` section shows `.helper_default()` verbatim, which is confusing to users copy-pasting the signature.
  Inline the literal value directly in the function signature instead.
  ([d-morrison/altdoc#30](https://github.com/d-morrison/altdoc/pull/30).)
