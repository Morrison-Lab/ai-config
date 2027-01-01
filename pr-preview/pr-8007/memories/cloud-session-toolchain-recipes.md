# Cloud-session toolchain recipes (render, LaTeX, R)

Measured in claude.ai cloud sessions, 2026-10-12 to 2026-10-16.
Earlier TinyTeX and R findings are in [`r-cloud-sessions`](r-cloud-sessions.md); this file adds what was missing.
The project's coordinator session set one rule: do not skip a check because a tool is missing, and do not leave the PDF check to CI.

## When the SessionStart toolchain install dies

The render-toolchain hook's background install can stall with no done marker and a frozen log (2026-10-12, 2026-10-15).
Check `Rscript -e 'requireNamespace("knitr")'` and install by hand rather than waiting.

- `typos`: `cargo install typos-cli` finished in a few minutes (cargo is on the box).
- A page with no heavy chunks (a syllabus) renders with only `knitr rmarkdown yaml jsonlite readr dplyr rlang reticulate` from `https://packagemanager.posit.co/cran/__linux__/noble/latest` (binary installs, under a minute), plus `git submodule update --init latex-macros`.
  Then `R_LD_LIBRARY_PATH="$(R RHOME)/lib" quarto render chapters/syllabus.qmd --to html`.
- The agent proxy blocks uv's download (`releases.astral.sh`), so reticulate cannot provision Python.
  Make a venv with numpy, pandas and matplotlib (plus `plotly` for big-ideas) and set `RETICULATE_PYTHON`.
- `rsvg-convert` comes from `apt-get install librsvg2-bin`.
  `quarto render <page>.qmd --to latex` needs it and reproduces PDF-only crossref and LaTeX failures cheaply, without TinyTeX.
- A full PDF needs TinyTeX: `CLAUDE_CODE_REMOTE=true bash <repo>/.claude/hooks/render-toolchain.sh` takes about 10 minutes, then `PATH="$HOME/.TinyTeX/bin/x86_64-linux:$PATH"`.

## TinyTeX by hand

`quarto install tinytex` fails (GitHub API 403) and `mirror.ctan.org` is denied by the proxy.
The base recipe is in [`r-cloud-sessions`](r-cloud-sessions.md);
the second route below adds the TeX Live version-mismatch case.
Two routes worked:

- `Rscript -e 'install.packages("tinytex"); tinytex::install_tinytex(force=TRUE)'`, then `tlmgr option repository https://ctan.math.illinois.edu/systems/texlive/tlnet`, `tlmgr update --self` (2026-10-12).
- Download the release asset by tag (`github.com/rstudio/tinytex-releases/releases/download/v2026.03/TinyTeX-1-v2026.03.tar.gz`), unpack into `~`, point `tlmgr` at `https://mirrors.mit.edu/CTAN/systems/texlive/tlnet`, and run that mirror's `update-tlmgr-latest.sh -- --update` once, since the tarball is TeX Live 2025 and `tlmgr` refuses to install across releases (macros#164, 2026-10-16).

## TeX Live setup without a permission prompt

Ezra approved this on 2026-12-03 ([Morrison-Lab/ai-config#6441](https://github.com/Morrison-Lab/ai-config/issues/6441)).
Auto mode prompted for pointing tlmgr at a CTAN mirror, running `update-tlmgr-latest.sh` and installing `koma-script luacolor lua-ul` (what `tools/check_latex.py` needs).
Cloud sessions read no user settings, so a settings allow rule cannot carry the grant there.
Three layers carry it instead:

- `references/cloud-setup/cloud-setup.sh` preinstalls TinyTeX, pins the mirror and installs those three packages, so a session started from that image needs no prompt.
- A project's instructions carry the standing approval text, for cloud sessions.
- `scripts/wire-user-config.py` writes the `TEXLIVE_AUTO_MODE_RULE` prose rule into `~/.claude/settings.json` `autoMode.allow` on a local machine, and `hooks/sync-auto-mode-approvals.py` syncs it at session start.

The rule covers CTAN mirrors and `tlmgr` only: no other downloaded script, no pipe into a shell, no `sudo`.

- **Do:** run `tlmgr option repository https://ctan.math.illinois.edu/systems/texlive/tlnet`, then `tlmgr install koma-script luacolor lua-ul`; fetch the mirror's `update-tlmgr-latest.sh` first when `tlmgr` refuses across releases.
- **Don't:** widen the grant to a general `curl | sh` to save a prompt.

The 2026-12-17 prompt came from one `cd ~ && curl ... tinytex-releases ... && tar ... && tlmgr ...` chain, which matches no allow rule.
- **Do:** with TinyTeX missing, fetch `install-tl-unx.tar.gz` from `ctan.math.illinois.edu` into a scratch directory and run its `install-tl` with a `scheme-basic` profile (16 seconds), as separate commands;
  `quarto render` then adds packages on demand.
- **Don't:** chain `cd`, `curl`, `tar` and `tlmgr` in one command, or fetch TinyTeX from the GitHub release API, which is rate-limited and outside a session's repository scope (measured 2026-12-17, expires 2027-03-17).

## Requesting an edit to the cloud setup script

Measured 2026-12-17 ([#6867](https://github.com/Morrison-Lab/ai-config/issues/6867)), when Ezra asked how to stop TinyTeX install prompts.
A session edits the environment it runs in with `update_environment`;
the setup script runs only in a freshly built container, so the edit helps the next session, not this one.

1. `get_environment` on the current environment (`is_current: true`) returns its live `setup_script`.
   It can differ from `references/cloud-setup/cloud-setup.sh`: the live copy lacked `typos` and the koma-script packages on 2026-12-17.
   Start from the live text, not from this repo's copy.
2. Run every line you add in the session and watch it work, as the tool requires.
   Test an install section from a clean state: move the old install aside (a `rm -rf` outside the working directory is denied), then run the section alone.
3. The tool takes the whole script, at most 100 lines of at most 200 bytes, so trim comments and join short lines to fit.
   Check with `wc -l` and `awk 'length>200'`, then `bash -n`.
4. Say in one sentence what changes and why, then call `update_environment` with `reason`, `setup_script` and `script_change` ("replaces the existing setup script").
   The call itself raises the approval prompt, which shows the exact change but not the `reason`;
   do not ask in chat first.
5. If the service rejects the call or the user declines, do not re-ask.
   Put the change in a PR to `references/cloud-setup/cloud-setup.sh` and say what remains blocked.

## Checks that need a particular environment

- The macros repo `macros-table.qmd` reports every macro as "Missing interpretation" under the C locale.
  Export `LANG=C.UTF-8 LC_ALL=C.UTF-8` and install the R package `DT` (binary from packagemanager.posit.co noble).
  The "fails on main too" table-build error was environmental, so file no issue for it.
- `tools/check_latex.py` needs `pdflatex`, so install TinyTeX first.
  It does not exercise a new macro, so also render a test `.qmd` that includes `macros.qmd` via `include-in-header` and uses the macro with a subscript and an exponent (`\condE{...}{...}^2`).
  An unbraced `\paren{}^2` leaves the script on an empty atom (macros#151), so brace a macro body that ends in a delimiter macro (macros#152, 2026-10-15;
  Ezra had pushed back on "no LaTeX").
- Pushing to a second repo needs `add_repo` with `access: "push"` first.
- The gha `check-new-line-breaks` check flags a bold lead-in followed by text on one line (`**Fitting.** We find ...`), long lines with a mid-line semicolon, and packed sentences.
  Three lds pushes each failed on one such line (2026-10-14).
  The CI log names only the first offender.
  The local run is also documented in [`gha-reusable-workflows`](gha-reusable-workflows.md).
  Run it locally first: `git clone --depth 1 --branch v3 https://github.com/Morrison-Lab/gha.git`, then from the repo checkout run `NLB_BASE_REF=origin/main NLB_GLOBS='*.md *.qmd' NLB_PATHS_IGNORE='_extensions/**,lectures/**,chapters/outtakes/**' NLB_FAIL=true NLB_CLAUSE_BREAKS=true NLB_CLAUSE_MIN_LENGTH=80 python3 gha/check-new-line-breaks/check-new-line-breaks.py`.
  Put it in the brief of any worker editing prose.

## R in a cloud session: never declare it unrestorable

On rme#1326 (2026-10-14) a session declared "R can't be restored in this container", which was a mistake rather than a limit, and Ezra rejected it.
The `00LOCK` finding below extends [`r-cloud-sessions`](r-cloud-sessions.md).
Three causes stacked:

- `pkill -f install.packages` killed the session's own shell and left a stale `/usr/local/lib/R/site-library/00LOCK-*` directory, so later installs died with "failed to lock directory".
- The repo's `.Rprofile` loads renv, whose sandbox library hides the system site-library, so knitr and rmarkdown looked missing.
- GitHub tarball URLs (codeload, API tarball, archive) return 403, so `renv::restore` and `remotes::install_github` die on GitHub-only packages.
  That holds for repositories outside the session's GitHub scope.
  For one inside it, `gh api repos/<owner>/<repo>/tarball/<sha>` works:
  on 2027-01-01 it fetched psw, gha and ai-config in 2 seconds or less, while `r-lib/rlang` still gave 403.
  One archive replaces hundreds of file reads ([#8004](https://github.com/Morrison-Lab/ai-config/pull/8004)).

- **Do:** `rm -rf /usr/local/lib/R/site-library/00LOCK*`, run installs from `/tmp` with `Rscript --no-init-file`, and install CRAN dependencies with `install.packages(..., lib="/usr/local/lib/R/site-library")`.
- **Do:** for a GitHub-only package, `git clone` it (git works through the proxy), check out the SHA pinned in DESCRIPTION `Remotes`, then `remotes::install_local()`.
- **Do:** render with `RENV_CONFIG_AUTOLOADER_ENABLED=FALSE` and `R_LD_LIBRARY_PATH="$(R RHOME)/lib"`.
- **Don't:** `pkill -f` a pattern that can match your own shell.
- **Don't:** tell Ezra a tool is unavailable before a second attempt by a different route (for example a clone in place of a tarball download).

## Reading a private PR preview

The private Pages URL returns 404 to curl.
Read the built files from the branch instead (Ezra, 2026-10-12: "remember you can always inspect the gh-pages branch directly"): `git fetch origin gh-pages`, then `git show origin/gh-pages:pr-preview/pr-N/chapters/<page>.html`.
Check that new ids exist and no `?@` unresolved cross-reference appears.
The preview is built from the head at build time.
Re-check after a push.
For behaviour a file cannot show (an embed), open the deployed preview in Playwright Chromium;
a local `file://` render can fail where the https preview works.

## R packages that need system libraries, and the lab's `lms` linters (Ezra's lds thread, 2026-11-04)

- `install.packages("rugarch")` fails on `gmp` with "Header file gmp.h not found".
  `apt-get install -y libgmp-dev libmpfr-dev` works in a cloud session, and the install then finishes.
- `lms` is the `lms/` directory of `Morrison-Lab/psc`.
  `git clone --depth 1 https://github.com/Morrison-Lab/psc`, fetch and check out the `lms-ref` commit named in the repo's `lint-changed-lines.yaml`, then `remotes::install_local("lms")`.
  `lintr::lint("file.R", linters = lms::default_linters(nested_calls = TRUE))` then reproduces CI's lint-changed-lines result before a push.
- A render that stops with `UnicodeDecodeError: 'ascii' codec` needs `LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONUTF8=1`.
- `AGENTS.md` was 32,761 bytes on 2026-11-04 (7 under Codex's 32,768-byte cap, after being 36 under earlier that day), so a new section fails `scripts/check-context-closure.py` in CI.
  Put a rule in a `shared/` fragment and free space before linking it.
