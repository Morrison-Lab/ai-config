---
name: use-math-macros
description: "Use shared semantic math macros in all lab math. Aliases: macroize."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
---

# use-math-macros — condense manuscript math onto the shared macros submodule

Rewrite the math expressions in a lab Quarto/LaTeX document so they use the
shared [`Morrison-Lab/macros`](https://github.com/Morrison-Lab/macros) submodule
(migrated from `d-morrison/macros`, whose URLs redirect to it)
(`\Ep`, `\Prf`, `\paren`/`\sb`/`\cb`, `\expit`, `\logit`, `\Var`, `\hp`, `\S`,
`\h`, …) instead of ad-hoc raw LaTeX. This gives every lab document the same
polished, condensed notation, and centralizes the definitions in one versioned
place.

## When this fires

- "macroize", "macroize the math", "use macros", "use the macros submodule",
  "convert math to macros", "polish the math with macros".
- **Every time you write, edit, or review LaTeX math anywhere**: any project or repo, and any format (Quarto, R Markdown, LaTeX, roxygen and `.Rd`, slides, Markdown docs, notebooks), a manuscript or a single equation alike --- this is mandatory, not a polish pass.
  Use the semantic macro for each concept the library names (`\Ep` for a bare expectation operator, `\E{X}` for the expectation of `X`, brackets included, `\Var`, `\Cov`, `\P`, …) rather than writing its raw LaTeX, and when no macro names the concept, add one (step 6) rather than writing raw LaTeX (standing rule;
  see `memories/preferences.md`).

## Procedure

### 1. Locate and check out the macros submodule

It is typically vendored at `inst/analyses/macros` (URL in `.gitmodules`):

```bash
grep -A2 'submodule.*macros' .gitmodules      # confirm path + macros URL (either owner name)
git submodule update --init inst/analyses/macros   # checkout at recorded commit
```

To bring it up to date with `Morrison-Lab/macros`:

```bash
git submodule update --remote inst/analyses/macros
```

> **`--remote` bumps the tracked gitlink**, which dirties `git diff HEAD`. If
> the checkout is running SLURM/simulation jobs that stamp git provenance at
> completion (e.g. a `consolidate_provenance`-style reproducibility guard),
> that poisons the run. Do the update in a **separate worktree**, never the
> running checkout:
> `git worktree add ../<repo>-macros -b macros-update origin/main`.

### 2. Wire the include once, at the top of the manuscript

Include the macro definitions before any math renders:

```bash
# working example — inst/analyses/paper.qmd:
#   {{< include macros/macros.qmd >}}
# from vignettes/articles/ the relative path is:
#   {{< include ../../inst/analyses/macros/macros.qmd >}}
grep -rn 'include .*macros/macros.qmd' <manuscript-dir>   # check if already wired
```

Place it near the top of the **top-level** `.qmd` (the one that assembles the
`{{< include >}}`d children), before the first section with math.

The definitions do not blindly override existing LaTeX, and the two definition
forms behave differently: `\def` **always** redefines a name, but MathJax
**skips `\providecommand` for a name that is already defined** — including a
LaTeX built-in like `\v` (caron), `\b`, `\u`, or `\c`. So a `\providecommand`
whose name shadows a built-in silently no-ops: the built-in meaning survives and
the render breaks with no error. The library therefore uses `\def` /
`\renewcommand` (not `\providecommand`) for built-in-shadowing names — e.g.
`\renewcommand{\v}{...}`, `\renewcommand{\vec}{...}`. See the "MathJax ignores
`\providecommand`" note in `memories/preferences.md`.

### 3. Read the macro inventory before rewriting

`macros.qmd` may define macros with any of `\def`, `\providecommand`,
`\newcommand`, or `\renewcommand` (the built-in-shadowing names like `\v`, `\vec`
use `\renewcommand`), so match all four forms:

```bash
grep -cE '^\\(def|providecommand|newcommand|renewcommand)' inst/analyses/macros/macros.qmd   # ~600+ macros
grep -nE '\\(def|providecommand|newcommand|renewcommand)\{?\\(Ep|Prf|paren|sb|cb|expit|logit|Var|hp|S|h)\b' \
  inst/analyses/macros/macros.qmd
```

**Measured 2026-09-06 on `d-morrison/rme`, whose copy of this same macros
library is mounted at `latex-macros/` rather than at the
`inst/analyses/macros/` path used above.**
It is the same `d-morrison/macros` repo either way --- `rme`'s
`.gitmodules` gives `url = https://github.com/d-morrison/macros.git` ---
so the mount path is what varies between consumers, not the library.
An earlier draft of this entry said "not `d-morrison/macros`", which
read as a claim that these are two unrelated macro libraries.
A sweep pattern-matching only `\newcommand{...}`/`\providecommand{...}` reported `\vX` and `\vbeta` as undefined; both are `\def`-defined.
Widening the grep to all four forms above found 30 distinct `v`-prefixed names
defined in that library --- counting distinct defined names rather than uses
(the definition *sites* number 32, since `\v` is defined three times), and including
non-vector names such as `\var` and `\violet` that share the prefix ---
and exactly 2 genuinely undefined (`\vL`, `\vl`).
Same class as the built-in-shadowing case this step already names --- a definition-site grep is only as complete as its list of definition mechanisms, and any macros file mixing TeX primitives can use all four.

- **Do:** run the four-form grep above (or an equivalent covering `\def`, `\providecommand`, `\newcommand`, `\renewcommand`) before asserting any macro is undefined, in every `.qmd`-based macros file, whatever path the consumer mounts it at.
- **Don't:** conclude a macro is undefined from a grep that only matches `\newcommand`/`\providecommand` --- confirm against `\def` and `\renewcommand` too.

### 4. Rewrite the math — using only defined macros

Delegate the heavy rewrite to the `codex` CLI to conserve tokens (pass the macro
inventory and the target file in the prompt), then verify:

```bash
codex exec -C "$PWD" -s read-only --skip-git-repo-check -o /tmp/macroized.out - <<'EOF'
Rewrite the math in <target>.qmd to use ONLY macros defined in
inst/analyses/macros/macros.qmd plus standard LaTeX. Preserve every formula's
meaning exactly and keep all {#eq-...}/{#tbl-...} labels and @eq- refs. Output
the rewritten .qmd, then a list of the custom macro names used.
EOF
```

(Flags per `codex exec --help` — the `exec` subcommand, `-s`/`--sandbox
read-only`, `--skip-git-repo-check`, and `-o`/`--output-last-message` all exist;
verify against your installed codex-cli version, since flag names can shift
between releases.)

**Never invent a macro name** — an undefined command silently breaks the
Quarto/MathJax render. Verify every backslash-command resolves:

```bash
# every custom command in the rewrite must be defined in macros.qmd or be standard LaTeX
comm -23 \
  <(grep -oE '\\[A-Za-z]+' <target>.qmd | sort -u) \
  <(grep -oE '\\(def|providecommand|newcommand|renewcommand)\{?\\[A-Za-z]+' inst/analyses/macros/macros.qmd \
      | grep -oE '\\[A-Za-z]+$' | sort -u)
# review the remainder: each must be standard LaTeX (\frac, \text, \sim, \hat, …)
```

**When the math being rewritten is a *definition*, expand both sides before
believing it.**
The library aliases heavily, so a definition can name a concept on the left and
define it in terms of a second macro on the right, while both expand to the same
glyph.
`\score(\lambda) \eqdef \llik'(\lambda)` reads as a definition in source and
renders as a symbol defined as itself, because `\def\score{\ell'}` and
`\def\llik{\ell}` collapse the two sides.
This is the opposite failure from inventing a macro name: every command resolves,
so the `comm -23` check above passes cleanly and the render emits no warning.

Two greps settle it, and both are cheap:

```bash
# what each side of the definition actually expands to
grep -nE '^\\def\\(score|hess|llik)\b' <macros-dir>/macros.qmd

# whether the library already defines this concept canonically
grep -nE '^\\def\\def[A-Z]' <macros-dir>/macros.qmd
```

The library's own canonical definitions spell the operator out rather than
restating an alias, so prefer that form: `\deriv{\lambda}\llik(\lambda)` for a
score, `\dderiv` for a Hessian.
An alias-only definition is a deviation from house style, not a shorthand for it.
Verify the result by reading the **rendered** page, per
[`fact-check-prose`](../../shared/writing/fact-check-prose.md)'s "A definition
can resolve, render, and still say nothing" --- source cannot show this, and
neither can a check that the crossref resolves.

Change the notation and keep the math.
A code comment, caption or plot label whose letter is out of date gets the new letter, and the rest of its formula stays, per [`informal-definitions`](../../shared/writing/informal-definitions.md#rewording-a-passage-keeps-its-formulas).
Before committing, find each formula on the removed lines again on the added lines.

- **Do:** turn `# plot Λ(t) = -log(S(t))` into `# plot H(t) = -log(S(t))`.
- **Don't:** turn it into `# plot the cumulative hazard`.

### 5. Fix the vignette spellcheck leak

Custom macro command-names (`paren`, `Ep`, `expit`, `Prf`, `cb`, …) **leak into
`spelling::spell_check_package()` for `.qmd` files under `vignettes/`** — the
spelling LaTeX filter strips common commands like `\text`/`\frac` but not custom
macros. Add every custom macro name used, plus genuine terms (`expit`,
`exchangeability`), to `inst/WORDLIST`:

```bash
printf 'expit\nexchangeability\nparen\nEp\nPrf\n' >> inst/WORDLIST   # + the names step 4 listed
LC_ALL=C sort -u -o inst/WORDLIST inst/WORDLIST
```

Files under `inst/analyses/` are **not** spell-checked, so this only bites for
math in `vignettes/`.

### 6. Add missing macros to the submodule when helpful

If a needed concept has no macro, add it to `Morrison-Lab/macros` via a PR to that
repo — do **not** define a one-off command inline in the manuscript:

```bash
cd inst/analyses/macros
git checkout -b add-<concept>-macro
# edit macros.qmd, then push + open a PR to Morrison-Lab/macros
```

Name the new macro for the concept it denotes, not for its typography, so it stays semantic.
Build its symbol from the symbols of the quantities it is made of, and keep one meaning per symbol (Ezra, 2026-12-19: "as a general rule, shouldn't symbols be compositional and consistent?").
The total loss, the sum of the losses, is the macro `\totloss`, whose body is `\sumof{\loss}`, not a fresh letter such as $C$ that another macro already prints.
Use the named macro in notes; the composition lives in its body.
Write the body in terms of those macros, so a change to one letter reaches every symbol built from it.
The notation rule's home is the macros repo's `notation-choices.qmd`, `#sec-compose-symbols` (added by [Morrison-Lab/macros#529](https://github.com/Morrison-Lab/macros/pull/529), merged 2026-12-19).
No hook enforces it: whether a new symbol is built from the right parts is a judgment about meaning, so a reviewer checks it.
The macros repo carries a standing `mwc` grant, so merge the macro PR yourself once it is fully clean (see `STANDING_MERGE_GRANT_REPOS` in `hooks/no-unauthorized-merge.py`).
Bump the submodule pointer in the manuscript repo once that macro PR merges.

New macros always go in `Morrison-Lab/macros`, never in an applied repo.
The one exception is a repo that explicitly overrides one specific macro's default meaning, in a dedicated override file.
(Directive from the user, 2026-10-16: "new macros should always go into our macros repo, never into applied repos (unless you're explicitly overriding the default macros repo for a specific semantic macro)".)
If the macros PR has to wait, say so and keep the change in a stacked PR on the macros PR;
do not add a repo-local macro or an inline command.
A repo-local macro file left over from the old stopgap (such as `_subfiles/_macros-sds.qmd` in sds) is debt: move each definition into `Morrison-Lab/macros` in a small PR (this is moving macro definitions, not sweeping content for a new rule).
File an issue in [`Morrison-Lab/macros`](https://github.com/Morrison-Lab/macros) listing each leftover definition, what it means, and any existing macro it overlaps.
In a remote session that has the repo attached under its old name,
the issue tool accepted owner `d-morrison` and GitHub redirected the issue to the migrated repo
(measured once, 2026-10-05: [Morrison-Lab/macros#103](https://github.com/Morrison-Lab/macros/issues/103)).

- **Do:** add the macro to `Morrison-Lab/macros`, and file the sweep issue in the same turn that you find a repo-local macro file.
- **Don't:** add a macro to a repo-local file, or leave one for a later upstreaming pass;
  [Morrison-Lab/sds#54](https://github.com/Morrison-Lab/sds/pull/54) accumulated 13 of them before anyone filed the issue.

**A missing macro is never a reason to keep raw LaTeX.**
When a macro would make an expression shorter or clearer, and none exists, adding one is the task, not a limit on it (Ezra, 2026-10-28).
This is the step that gets skipped when a reviewer asks to "use macros" and part of the expression has no macro yet:
the easy answer replaces what the library already covers and reports the rest as unavoidable.
That half-answer is the failure, so treat the missing macro as the first piece of work:
open the macros PR, then use the macro in the stacked or follow-up change once the pin is bumped.

- **Do:** when a reviewer asks for macros, or a hand-written chunk such as `\eigval_{\max}` repeats, check the library;
  if nothing names the concept, open a `Morrison-Lab/macros` PR for it in the same turn.
- **Don't:** write "the macros list has no single macro for X, so it stays as it is", or any rewording of that, in a reply, a PR description or a commit message.
  ([Morrison-Lab/lds#1534](https://github.com/Morrison-Lab/lds/pull/1534#discussion_r4408149071), 2026-10-28:
  asked to condense $\tfrac14 \eigval_{\max}\paren{\tp{X_s} X_s / \nobs}$ with macros, an agent switched to `\stprod` and `\design`
  but kept `\eigval_{\max}` raw "because the macros list has no single macro for the largest eigenvalue".
  Ezra rejected that reasoning, and [Morrison-Lab/macros#317](https://github.com/Morrison-Lab/macros/pull/317) added `\eigvalmax`, `\eigvalmin` and their call forms,
  for a chunk the lds notes write by hand about 30 times.)
- A deterministic hook cannot enforce this rule.
  Whether a macro would help is a judgment about the expression,
  and a phrase match would catch only one wording of the excuse.

**A stale pin is never a reason to skip a macro either.**
When the macro exists in `Morrison-Lab/macros` but a repo's `latex-macros` pin predates it, bump the pin in the same PR and use the macro (Ezra, 2026-11-20: "inconvenience is never a valid excuse").
If the macro is still in an open macros PR, stack the change on it.

- **Do:** bump the repo's `latex-macros` submodule to a commit that has `\ccprod` (or whichever macro), in the PR that uses it.
- **Don't:** keep `\tp{X} X` or another hand-written form because the repo's pinned copy lacks the macro, or promise to switch once someone else bumps the pin.

Unlike the rule above, this excuse names the pin, so it has a lexical shape a hook can catch in its common wordings.
`hooks/no-stale-pin-macro-excuse.py` is that backstop, not a proof: it denies a reply, a forge post, a PR body or a commit message where one sentence or two adjacent ones name a macro and the pin, say the pin lacks it, and say the macro was kept out;
a sentence that moves the pin with no "not", "later" or "will", or one that quotes the rule, passes.
So does a note that names the submodule but no macro,
when it names a `check-*` script,
or is about a checkout or a CI job and does not say that an expression was kept, left, or written by hand.

**A pin bump changes pages the PR does not edit, so list what prints differently.**
Before merging a PR that bumps a `latex-macros` pin, or posting a merge line for it,
expand every macro the repo uses at the old pin and at the new one, and compare the results.
This applies to a pin-only PR that merges under a standing grant, which gets no merge line.
In the PR description,
list each macro whose printed output changed, with a link to one rendered example of it.
Beside the merge line, or in the report of the merge when there is none,
say plainly whether any notation changes outside the lines the PR edits.

- **Do:** run the comparison yourself, and open each example link in the preview.
- **Don't:** ask the reader to check the preview for notation changes.
- On [Morrison-Lab/lds#4415](https://github.com/Morrison-Lab/lds/pull/4415) (2026-12-30),
  the bump changed what 6 of 510 used macros print, none of them in the edited lines.
- No hook enforces this: finding the changed output needs both pins' macro files and the repo's sources,
  which a hook on the reply does not have.

**Read a macro's definition before saying what it prints or whether it renders the same.**
A macro defined as the raw symbol (`\covmat` is `\Sigma`) prints exactly what the surrounding text prints, so using it in the lines you edit mixes nothing a reader can see.
A macro's name does not say what it prints either.

- **Do:** grep `macros.qmd` for the definition and quote it, before declining a macro for consistency or describing its output;
  if it renders identically, use the macro in the lines you edit.
- **Don't:** cite consistency with surrounding raw LaTeX as a reason to skip a render-identical macro.
- **Don't:** describe a macro's output from its name or from another repository's convention.
- Example 1 ([Morrison-Lab/lds#3144](https://github.com/Morrison-Lab/lds/pull/3144), 2026-11-24):
  an agent declined `\covmat` for `\Sigma` in one subfile, saying it "would need the whole chapter changed" for consistency.
  `\covmat` is defined as `\Sigma`, so a per-file swap renders identically.
- Example 2 (same session):
  an agent told Ezra that `\vx` "prints a bold x".
  `\def\vx{\vecf{x}}` and `\vecf` is an underset `\sim`, so `\vx` prints x with a tilde underneath (`latex-macros/macros.qmd`, lines 522 and 528).
- A macro that changes the rendering is a real consistency concern: `\detf` prints $\det(\cdot)$ where neighbouring text may print $|\cdot|$.

### 7. Verify the render and spellcheck, then ship

Run the raw-notation lint over what you changed, from the repository root:

```bash
python3 <ai-config>/scripts/check-raw-math.py <changed files or dirs>
```

It finds the library itself, as the macros submodule whose `.gitmodules` URL is the macros repository
(`latex-macros/`, `macros/` or `inst/analyses/macros/`, checked out or not),
and extends the built-in rules with every operator macro the library defines.
Pass `--macros <path>/macros.qmd` for a library that is not a submodule.
It exits 1 and prints `file:line: raw -> use macro` for each hit.
It also prints one `advisory:` line per file for each raw Greek letter except `\pi`, which never changes the exit status.
Read each one: replace the letter with its concept macro, or keep it where the passage discusses the notation.
A suggested macro must name your concept, not only print the same glyph:
`\mathbb{F}_q` is a finite field (`\ffield{q}`), not the F distribution (`\dF`).
`hooks/warn-raw-math-notation.py` runs the same rules at write time, from the edited file's repository, and warns, never blocks;
with no library found, both fall back to the built-in rules alone.

```bash
quarto render <manuscript>.qmd            # must render with the macros include
Rscript -e 'print(spelling::spell_check_package())'   # must be 0 rows
```

Commit the rewritten `.qmd`, the `include` line, the submodule pointer, and the
`WORDLIST` on a branch, open a PR, and drive it to clean.

## Math in a GitHub post

GitHub draws the math in an issue, pull request or comment itself, from a list of allowed macros, and it knows none of the shared ones.
Write such math in plain LaTeX, and never use `\operatorname`: one refused macro replaces the whole formula with "The following macros are not allowed"
(measured 2026-09-08, [ai-config#3366](https://github.com/Morrison-Lab/ai-config/issues/3366)).
`hooks/warn-github-math-macro.py` warns on the macros seen to fail; GitHub publishes no list.

- **Do:** write `p(x)`, or `\text{logit}(p)`, and look at the posted page in a browser.
- **Don't:** copy the expansion of a Quarto macro, such as `\operatorname{p}(x)`, into a post.
- **Don't:** search the page's HTML for the error message.
  GitHub draws the message in the browser, so the served HTML never holds it.
  Search instead for the macro's name inside an element that has a `data-run-id` attribute.

## Install LaTeX packages to test macros in a cloud session without a prompt

A new or changed macro needs a PDF check, since MathJax accepts what LaTeX rejects (`tools/check_latex.py` in `Morrison-Lab/macros`).
That check needs TinyTeX plus `koma-script`, `luacolor` and `lua-ul`.
Ezra approved setting `tlmgr` to a CTAN mirror, running that mirror's `update-tlmgr-latest.sh` and `tlmgr install` (2026-12-03, [Morrison-Lab/ai-config#6441](https://github.com/Morrison-Lab/ai-config/issues/6441)).
Where the grant applies depends on the machine:

- **Cloud containers:** the project's instructions must carry the standing approval text, and `cloud-setup.sh` preinstalls the packages, since cloud containers read no user settings.
- **Local machines:** `scripts/wire-user-config.py` writes the rule into `~/.claude/settings.json`, and a newly synced rule applies from the next session.

The recipe, with its three layers of grant, is in [`memories/cloud-session-toolchain-recipes.md`](../../memories/cloud-session-toolchain-recipes.md) ("TeX Live setup without a permission prompt").
Other downloads, such as the GitHub TinyTeX bootstrap in that file, are outside this grant and keep their own approval path.

- **Do:** run `tlmgr option repository https://ctan.math.illinois.edu/systems/texlive/tlnet`, then `tlmgr install koma-script luacolor lua-ul`, and fetch the mirror's `update-tlmgr-latest.sh` first when `tlmgr` refuses across releases.
- **Don't:** pipe a download into a shell or use a non-CTAN host to get LaTeX packages under this grant.

### Checking a macros PR end to end in a cloud session

Worked on [macros#471](https://github.com/Morrison-Lab/macros/pull/471) (2026-12-03), where no TeX Live and no `mathjax-full` were installed.
The `tools/` and `_tests/` paths below are in the macros repository, and the `/root` path assumes a root cloud session (take it from `tlmgr`'s install output otherwise):

- Install TinyTeX with `Rscript -e 'options(repos="https://cloud.r-project.org"); install.packages("tinytex"); tinytex::install_tinytex(force=TRUE)'`, then `export PATH=/root/.TinyTeX/bin/x86_64-linux:$PATH` and point `tlmgr` at the CTAN mirror above.
  `python3 tools/check_latex.py` then renders the PDF tests.
- Install the MathJax check with `npm i mathjax-full@3.2.2` in a scratchpad directory, then run `NODE_PATH=<scratchpad>/node_modules python3 tools/check_symbols_mathjax.py`.
- A new box-height case goes in `_tests/fform-exponent.qmd` and its marker in `EXPECTED` in `tools/check_latex.py`.
  The checker matches markers by substring, so a new marker must neither contain an existing marker nor be contained in one: `POPDEVRISES` contains the existing marker `DEVRISES`, so it fails the first check, which is why the marker is `POPDEVEXPRISES`.
  For the reverse case, a new marker `DEVRISES` would fail the second check if `POPDEVRISES` already existed.
- Run `check-pr-fully-clean.py` from the plugin cache (`~/.claude/plugins/cache/Morrison-Lab/ai-config/<sha>/scripts/`), not the copy under `~/.claude/plugins/synced/`, which is only as fresh as the account's plugin sync and was missing `scripts/` on 2026-12-03.
  Under macros' standing `mwc`, merge with `expectedHeadSha` pinned to the checked head.

- **Do:** measure a changed macro in both MathJax and a compiled PDF before asking for review.
- **Don't:** leave a Copilot "needs human validation" verdict standing when the container can run the check itself.

## Relationship to other skills

- **`convert-repo-format`** — scaffolds the `macros/` submodule when converting a
  repo to a Quarto book/website (`git submodule add`); this skill rewrites math
  *onto* an already-present submodule. Adjacent concerns.
- **`use-preferred-style` / `find-ai-tells`** — the prose counterparts: they
  polish and de-slop written prose; this skill polishes math notation.
- **`memorize` / `remember`** — the paired standing rule ("always use the macros
  submodule for math") lives in `memories/preferences.md`; this skill is the
  executable how.
- **`ardi` / `request-pr-review`** — used to ship and clean the PR this skill
  produces.

## Macros that `\renewcommand` a standard command take a mandatory argument

`macros.qmd` redefines `\exp` (`\renewcommand{\exp}[1]{\operatorname{exp}\cb{#1}}`), `\vec`, and `\v` with one mandatory argument each.
A bare `$\exp$` (the function name, no argument) makes the macro swallow the closing math delimiter as its argument, which leaves `\cb`'s `\left`/`\right` unbalanced.
MathJax renders that without complaint; lualatex fails with `Missing \right. inserted`.
So an HTML render is no evidence that the PDF builds.

Similarly, writing `\exp\paren{...}` or `\exp(...)` triggers delimiter failures in LaTeX:
because `\exp` wraps its mandatory `#1` in `\cb{#1}`,
passing `\paren` makes `\exp` take `\paren` as `#1`,
leaving unbalanced delimiters in LuaLaTeX (`! Missing delimiter (. inserted)`).
Writing `\exp(...)` makes `\exp` consume only the opening parenthesis `(` as `#1`,
leaving the closing `)` unmatched.
The required form is `\exp{...}` or `e^{...}`.

Measured 2026-09-28 on `Morrison-Lab/pds`: Quarto Publish run 36516449603 failed on `$\exp$` in `_subfiles/_sec-distributions.qmd`.
Fixed by Morrison-Lab/pds#34, which spelled out "the exponential function";
the zero-argument `\expt` also works.
Tracked in Morrison-Lab/pds#33.
Recurred 2026-10-06 on `Morrison-Lab/mds#175`
with `\exp\paren{-\frac{x^2}{2}}` and `\exp(x^8)`,
breaking LuaLaTeX compilation with missing delimiter errors;
fixed by changing to `\exp{-\frac{x^2}{2}}` and `\exp{x^8}`.

- **Do:** write `\exp{...}` or `e^{...}` when applying the exponential function to an argument.
- **Do:** name the function in prose, or use a zero-argument form (`\expt`), when no argument is meant.
- **Do:** grep for bare uses, e.g. `grep -rnE '\\(exp|vec|v)([^a-zA-Z{]|$)' --include='*.qmd'`, and render the PDF target when touching math.
  The grep is a candidate finder: it also flags valid space-separated arguments (`\vec \beta`) and the definitions themselves, so read each hit.
- **Don't:** write `\exp\paren{...}` or `\exp(...)` — `\exp` takes a mandatory `#1` wrapped in `\cb{#1}`.
  Use `\exp{...}` or `e^{...}` instead.
- **Don't:** write a bare `$\exp$` (or `\vec`, `\v`).
- **Don't:** treat a clean HTML render as evidence the PDF builds.

## Common undefined shorthand and macro collisions in `macros.qmd`

- **Undefined matrix and vector shorthands (`\mA`, `\vw`)**: while `macros.qmd` defines `\mX` (`\matr{X}`), `\mx`, `\vx` (`\vecf{x}`), `\va`, etc., it does **not** define arbitrary shorthands like `\mA` or `\vw`.
  Bare `\mA` or `\vw` are undefined and break LuaLaTeX during PDF compilation.
  Use the semantic macro that names the quantity, such as `\vdesign` for a design vector or `\aug{\vx}` for an input with a leading 1.
  If none exists, add one to `Morrison-Lab/macros` (step 6) before using it.
  Never write the generic wrapper `\vecf{...}`, `\vec{...}` or `\matr{...}` directly in content:
  it only marks a type, so it hides that the quantity has no name
  ([`Morrison-Lab/lds#2881`](https://github.com/Morrison-Lab/lds/pull/2881) wrote `\vecf{z}` where `\aug{\vx}` existed).
  `check-literal-math-letters`, called with its `wrappers` input, flags a direct use
  ([`Morrison-Lab/gha#2131`](https://github.com/Morrison-Lab/gha/pull/2131)).
- **Undefined square bracket macro (`\bracket`)**: `macros.qmd` does **not** define `\bracket{...}`.
  Using `\bracket{...}` (such as for definite integral evaluation limits)
  fails in LaTeX as an undefined control sequence.
  Use `\sb{...}` (square bracket) instead
  (`\sb{...}` wraps in `\mathopen{}\left[...\right]\mathclose{}`).
  ([`Morrison-Lab/mds#175`](https://github.com/Morrison-Lab/mds/pull/175), 2026-10-06.)
- **Latin vector collision with `\vb`**: `macros.qmd` defines `\def\b{\beta}` and `\def\vb{\vec \b}`, which expands to Greek `\vec{\beta}` rather than Latin vector $b$.
  When denoting a Latin vector (such as an intercept or bias vector $b$), do not use `\vb`;
  use the semantic macro for that vector, such as a bias vector's, and add one to `Morrison-Lab/macros` if none exists,
  rather than the generic `\vecf{b}`.
  ([`Morrison-Lab/mds#48`](https://github.com/Morrison-Lab/mds/pull/48), 2026-09-29.)
- **Square brackets after `\E`**: `\E` takes one braced argument and prints the brackets itself.
  In `\E[X]` the argument is the single character `[`, so the output is E, a bracketed `[`, then a stray `X]`.
  Write `\E{X}`.
  (Measured 2026-12-24.)

## No Greek letters in math source: name macros for meaning

A semantic macro is named for what a symbol means, not for the letter it prints.
`\vdelta`, `\vbeta`, `\hb`, `\bfbeta`, `\vth`, `\eps` and `\lam` only spell a Greek letter, so they are no more semantic than the raw `\delta`.
Outside a passage that discusses the notation itself (a symbol table, a note on which letter a field uses), write no Greek letter in a math expression, either raw or inside a letter-named macro, except a one-off symbol with no semantic category (see the Latin-letter section below).
Use the macro that names the concept (`\vcoef`, `\regcoef`, `\mean`, `\lincomp`, `\odds`, `\rate`, `\haz`, `\sigmoid`), and when none exists, add one named for the concept to `Morrison-Lab/macros` first (step 6).
For example, write the backpropagation error as `\backerr^{(\ell)}`, not `\vdelta^{(\ell)}`, and the step size as `\learnrate`, not `\eta`.
[`Morrison-Lab/macros#113`](https://github.com/Morrison-Lab/macros/pull/113) added a concept macro for each meaning the course sites use
(`\sdpar`, `\varpar`, `\noise`, `\regpar`, `\param`, `\slack`, `\siglevel` and the rest; `interpretations.tsv` lists them all), so search it before adding one.
A new name must not clash with a TeX primitive or a package command: `\penalty` (a primitive) broke every PDF, and `siunitx` defines `\ang`.
One letter often means different things on different pages (`\sigma` for a standard deviation and for the sigmoid;
`\lambda` for a rate, a penalty and an eigenvalue), so choose the macro from each use's meaning, not from the letter.
(Directive from the user, 2026-10-08: "except when we're discussing notation directly, I don't want any hardcoded greek letters in latex expression, even in compounds like \vdelta;
that's still not a semantic macro".
Prose rule: [`Morrison-Lab/psw#136`](https://github.com/Morrison-Lab/psw/pull/136); detection: [`Morrison-Lab/ai-config#4381`](https://github.com/Morrison-Lab/ai-config/issues/4381).)

### Decorators name a role too: `\est{}`, not `\hat`

The same rule covers decorators.
`\hat`, `\tilde` and `\bar` say how a symbol is drawn, not what it means, and a hat can mark an estimate, a fitted value or a transform.
So `\hat{\mean}` is no more semantic than `\mu`: write `\est{\mean}` (from `Morrison-Lab/macros`, which prints a hat) for an estimate, and the `\est`-based forms where a compound exists (`\ecoef{j}`, `\evcoef`, `\esdpar`) rather than the hat-based `\hcoef{j}`, `\hvcoef`, `\hsdpar`.
Pick a compound built on a concept macro: `\esig` and `\hs` also spell the Greek letter, so the section above already rules them out.
When a decorated quantity has no role macro, add one to `Morrison-Lab/macros` first, as for Greek letters.
Keep `\hat` only where the text discusses the notation itself.
This is the target state rather than a blocker on current work: write new math this way now, and convert existing hats when you edit that math anyway (no sweep unless Ezra asks: [`no-sweeps-by-default`](../../shared/workflow/no-sweeps-by-default.md)).

- **Do:** write `\est{\mean}` or `\ecoef{j}` for an estimate in new or edited math.
- **Don't:** introduce `\hat{...}` or a hat-based compound (`\hcoef`, `\hvb`) in new math.

(Directive from the user, 2026-10-08: "eventually, we want to remove even non-semantic decorators like \hat in favor of semantic macros like `\est`".
Prose rule: [psw `chapters/notation/shared-macros.qmd`](https://github.com/Morrison-Lab/psw/blob/main/chapters/notation/shared-macros.qmd); sweep and detection: [`Morrison-Lab/ai-config#4438`](https://github.com/Morrison-Lab/ai-config/issues/4438).)

### Conditioning has macros: `\condE`, `\condVar`, `\given`, never a bare `\mid`

A bare `\mid` spells a bar, not a meaning, so it hides what is conditioned on what and cannot be searched or restyled.
Write the conditional form of the operator, or `\given` for any other conditioning bar (`\given` expands to `\mid`, so nothing changes on the page):

- `\condE{A}{B}` for `\E{A \mid B}`, and `\condVar{A}{B}`, `\condCov{A}{B}{C}` and `\condPr{A}{B}` for the variance, covariance and probability.
- `\condpmf{A}{B}`, `\condpdf{A}{B}` and `\condcdf{A}{B}` for a conditional mass function, density and distribution function.
- `\given` for a bar that no conditional macro covers, such as `\p(\vx \given \param)`.
- `\setbuild{element}{condition}` for set-builder notation, not `\set{x \mid ...}`.
- `\divides` for divisibility, such as `3 \divides 12` ([macros#475](https://github.com/Morrison-Lab/macros/pull/475); Ezra, 2026-12-04: "make one?").

Keep `\mid` only where the text discusses the notation itself (a symbol table).
If you edit a line that already holds a bare `\mid`, convert it in the same edit, because the diff-scoped checks flag every line you touch.
Do not start a sweep of existing content on the strength of this rule: Ezra asked for the rule and no sweep (2026-12-02), as [`no-sweeps-by-default`](../../shared/workflow/no-sweeps-by-default.md) says.
(Directive from Ezra, 2026-12-02, on pds#555: "should we avoid `\mid` in favor of a semantic macro?")
Layers ([`layer-every-correction`](../../shared/workflow/layer-every-correction.md)): this section is the policy;
`scripts/check-raw-math.py` and the write-time hook flag a bare `\mid`, and gha's `check-bare-mid` ([gha#2274](https://github.com/Morrison-Lab/gha/pull/2274), merged 2026-12-02) fails a PR that adds one in a repository that runs it;
the audit is the adversarial reviewer's ["Bare `\mid` in conditioning math"](../../.claude/agents/adversarial-reviewer.md#bare-mid-in-conditioning-math) check.

- **Do:** write `\condE{Y}{\vx}`, `\condPr{A}{B}`, `\p(\vx \given \param)` and `3 \divides 12`.
- **Don't:** write `\E{Y \mid \vx}`, `\set{x \mid x > 0}` or `3 \mid 12`.

### A set of reals given by inequalities on one variable is an interval

A chain such as `a \le X \le b` inside a probability, or `\set{x : x > 0}`, spells out an interval.
Write `\Prf{X \in \sb{a, b}}` for a closed interval and `\paren{a, b}` for an open one.
A one-sided event such as `\Pr(X \le x)`, and a condition on several variables, stay as they are.
The macros repository has no half-open interval macro yet, so a half-open set stays in set-builder notation.
Do not start a sweep of existing content: edit a line and convert it in the same edit ([`no-sweeps-by-default`](../../shared/workflow/no-sweeps-by-default.md)).
(Directive from Ezra, 2026-12-14, on [pds#616](https://github.com/Morrison-Lab/pds/pull/616).)
Layers ([`layer-every-correction`](../../shared/workflow/layer-every-correction.md)): the policy is [`math-derivation-steps`](../../shared/writing/math-derivation-steps.md#write-a-set-of-reals-given-by-inequalities-on-one-variable-as-an-interval);
`scripts/check-raw-math.py` and the write-time hook warn on a chain or an inequality set;
the audit is the adversarial reviewer's ["Inequality set written without interval notation"](../../.claude/agents/adversarial-reviewer.md#inequality-set-written-without-interval-notation) check.

- **Do:** write `\Prf{X \in \sb{a, b}}`.
- **Don't:** write `\Pr(a \le X \le b)`.

### `\ell` is a letter too

A bare `\ell` spells a letter, so it is no more semantic than a Greek letter.
Choose the macro from the meaning:

- `\llik` (or `\score`, `\hess`) for the log-likelihood and its derivatives;
- `\obsloss{i}` for the loss on observation `i`;
- `\lpnorm{p}` for the name of an `\ell_p` norm or penalty;
- `\lbound` for a lower bound of a set;
- a Latin letter for a dummy index or a count (`j`, `r`, `m`), unless it clashes with another symbol on the page.

`scripts/check-raw-math.py` and the write-time hook flag a bare `\ell`.
Keep `\ell` only where the text discusses the notation itself.
(Directive from the user, 2026-10-09: "`\ell` is another non-semantic macro".
Macros: [`Morrison-Lab/macros#118`](https://github.com/Morrison-Lab/macros/pull/118).)

### Presentation commands are not notation: sizing, transposes and fonts

Three more raw forms describe how something is drawn, not what it means.
The lint and the hook flag each of them, and a rewrite uses the macro that names the concept:

- **Manual sizing** (`\big`, `\Big`, `\bigg`, `\Bigg`, with `l`, `r` or `m`): write `\paren{...}`, `\sb{...}`, `\cb{...}`, `\abs{...}` or `\norm{...}`, which size themselves, and `\evalAt{expression}{point}` for an evaluation bar.
  Big operators such as `\bigcup` are not sizing and are not flagged.
- **Manual `\left` and `\right`**: write `\paren{...}` for parentheses, `\sb{...}` for square brackets, `\set{...}` for a set, `\cb{...}` for other braces and `\abs{...}` for bars, instead of `\left( ... \right)` and its relatives.
  Write `\evalAt{expression}{point}` for an evaluation bar.
  Arrows such as `\leftarrow` are not flagged.
  A one-sided delimiter with no matching macro, such as a half-open interval, needs a macro named for the concept.
  Add one when it is needed.
- **A raw transpose** (`^\top`, `^{\top}`): write `\tp{X}`, or `\pt{...}` for a parenthesized expression.
  A row vector inside one takes `\sb`, which sizes the brackets: `\tp{\sb{x_1, x_2}}`, not `\tp{[x_1, x_2]}`.
  Write the product of two vectors as `\dprod{a}{b}` and a matrix with itself as `\stprod{X}`;
  a matrix times a different factor stays `\tp{X}` followed by that factor, because it is not a dot product.
- **A font command used as a symbol** (`\mathbb`, `\mathcal`, `\mathscr`, `\mathfrak`): search `macros.qmd` for the concept (`\reals`, `\Nat`, `\Lik`, `\Ep`) and add one named for the concept when none exists.
  The same letter means different things on different pages, so choose from the meaning.

(Directive from the user, 2026-10-09: all `\mathbb`, `\mathscr`, `\mathcal` and similar, manual sizing such as `\big`, and `\top` should be checked and replaced with semantic macros.
Also 2026-10-09: manual left and right delimiters were still in the lds notes.)

### Latin letters with a fixed role: `\outvar`, `\predvar`, `\resid`

A Latin letter that stands for a role in a model needs a role macro too.
Write `\outvar`/`\Outvar`/`\voutvar` for the outcome variable, not a bare `y` or `\vy`.
Write `\predvar`/`\Predvar`/`\vpredvar` for a predictor, not a bare `x` or `\vx`.
Write `\eoutvar` for a predicted outcome.
Write `\resid`/`\vresid` for a residual (observed minus predicted) and `\prederr` for a prediction error (predicted minus observed), not a bare `e` or `\ve`;
for an observation used in the fit, the residual is the negative of the prediction error ([sds `#thm-prediction-error-residual`](https://morrison-lab.github.io/sds/estimation.html#thm-prediction-error-residual)).
For a parameter estimate, write `\erf{\eparam}` (estimate minus truth, [sds `#def-estimation-error`](https://morrison-lab.github.io/sds/estimation.html#def-estimation-error)).
When the estimate has another symbol, such as a fitted value, state `\fitted_\iobs = \emean_\iobs` once and use `\erf{\emean_\iobs}`, not the deprecated `\esterr` ([`notes-content-rules`](../../shared/writing/notes-content-rules.md#label-an-estimation-error-with-the-hatted-symbol-of-its-estimand)).
No literal Latin or Greek letter appears in a math expression, outside a passage that discusses the notation itself, except a one-off symbol that corresponds to no semantic category.
Almost every symbol has a category: the library already names outcome variables (`\outvar`), covariates and predictors (`\predvar`), generic parameters (`\param`, `\vparam`), prediction functions (`\predfn`), and more, so a one-off should almost never be needed.
A function argument or integration variable is a generic variable of some kind, so look for its category first;
add a macro to `Morrison-Lab/macros` (step 6) whenever a category has none.
`\vx` and `\vy` remain defined;
existing uses are converted in the sweep, [`Morrison-Lab/ai-config#4440`](https://github.com/Morrison-Lab/ai-config/issues/4440), not as a side edit.
The macros land with `Morrison-Lab/macros#117`;
a repo whose `latex-macros` pin predates that PR gets the pin bumped in the PR that first uses the macros.

- **Do:** write `\resid_i = \outvar_i - \eoutvar_i` in new or edited math.
- **Don't:** write `e_i = y_i - \hat{y}_i`.

(Directive from the user, 2026-10-09: "let's use a semantic macro rather than a bare `e`. even `y` should be a macro for outcome variable, and `x` should be a macro for predictor variable(s)".
Macros: [`Morrison-Lab/macros#117`](https://github.com/Morrison-Lab/macros/pull/117); sweep: [`Morrison-Lab/ai-config#4440`](https://github.com/Morrison-Lab/ai-config/issues/4440).)

### Pick the macro by the concept, not by the notation on the page: predictions

Choose each symbol's macro by the concept it names, never by the notation already in the surrounding sentence or by a reviewer's suggested replacement.
A model's prediction at `x` is `\predvalf{x}`, which prints the fitted model applied to `x`.
The fitted model itself is `\fitted`, and `\predval` stands alone only when no covariate value is named.
psw's rule is ["Write a predicted value with the predicted-value macro"](https://morrison-lab.github.io/psw/chapters/statistical-terms.html#write-a-predicted-value-with-the-predicted-value-macro).
`\hf` and `\hfx` are deprecated.
`\epredfnf` is the estimated prediction function's `f` form, not a prediction, and `\modmem` is a candidate model in a model family (learning theory), not a fitted model's prediction.
When a reviewer flags a deprecated macro, look up what the symbol means, then pick the macro for that meaning:
the first suggested replacement may name a different concept.
(Morrison-Lab/lds#3710, 2026-12-04, plain text because the repository is private:
an agent wrote `\hfx{\Predvar}`, then `\epredfnf{\Predvar}` after a deprecation flag, then `\modmemf{\Predvar}`, each copied from nearby notation or a suggestion;
Ezra had to ask "what macro are you using for the prediction".
Enforcement: [Morrison-Lab/gha#2328](https://github.com/Morrison-Lab/gha/issues/2328).)

- **Do:** write `\predvalf{\predvar}` for a prediction, `\fitted` for the fitted model, and ask which macro names the concept before reusing nearby notation.
- **Don't:** write `\hfx`, `\epredfnf` or `\modmemf` for a prediction, or swap in a flagged macro's suggested replacement without checking what the symbol means.

### Every model parameter prints a Greek letter

A quantity that a model fits (a coefficient, a weight, an intercept term, a variance) is a parameter, and its macro prints a Greek letter.
Data, indices and counts keep Latin letters (`\outvar`, `\predvar`, `\nobs`).
So a neural network's weights are `\nnwt`, `\vnnwt` and `\mnnwt` (ω, Ω), and a unit's intercept term is `\nnint` (ω₀), not `w` and `b` ([Morrison-Lab/macros#442](https://github.com/Morrison-Lab/macros/pull/442)).
As of 2026-11-22 that PR is unmerged: use these macros anyway, and stack the content PR on it, bumping the pin when it lands (step 6).
When a field writes a parameter with a Latin letter, add a role macro that prints a Greek letter to `Morrison-Lab/macros` (step 6), and record the field's own letters in `notation-choices.qmd`.
Call the constant term of a neural network unit its intercept term, never its bias: the bias of an estimator is a different idea, and the notes use both.
Mention once, where the term is introduced, that neural network texts call it the bias.

- **Do:** write a unit as `\sigmoid(\nnint + \dprod{\vnnwt}{\vx})` and call `\nnint` its intercept term.
- **Don't:** write `\sigmoid(b + \dprod{\vw}{\vx})` or call `b` the bias.

No check enforces either half, so both are prose.
Whether a letter is a parameter depends on its role in the model, which no pattern over the source can tell.
The word "bias" is right for an estimator, and a neural network page discusses estimator bias too, so no pattern can tell a misnamed intercept term from a correct use.
(Directive from Ezra, 2026-11-21 23:57 PST: "all parameters should be greek", and 23:58 PST: "don't call it bias".)

### Write a named quantity by its macro, not its definition

Once a quantity has a name and a macro, write the macro rather than re-expanding the expression that defines it.
This is the macro-level case of [`math-derivation-steps`](../../shared/writing/math-derivation-steps.md)'s "keep each equation simple": every expression stays concise, and the reader sees which quantity it is about.
When the quantity has no macro yet, add one to `Morrison-Lab/macros` first.

- **Do:** write the gradient of the mean squared error as `\frac{2}{n} \tp{\design} \vprederr`, with the prediction errors named `\vprederr` and defined once in the text as `\vprederr = \design\vcoef - \vy`.
- **Don't:** write `\frac{2}{n} \tp{\design} \paren{\design\vcoef - \vy}` after the prediction errors already have a name.

The pair uses prediction errors (predicted minus observed);
`\vy - \design\vcoef` is the vector of residuals, `\vresid`.
(Directive from the user, 2026-10-09: "remember to always decompose expressions to make each one concise;
... why not use the prediction error macro instead of `\vy - \design \vcoef`?"
Also tracked as [`Morrison-Lab/psw#140`](https://github.com/Morrison-Lab/psw/issues/140).)

### Give a defined term its own glyph, or the definition reads as a tautology

A definition's left side must render differently from its right side.
When the term's macro *is* its definitional expression (`\bform{#1}{#2}{#3}` expands to `\tp{#2} #1 #3`), `\bform{\matr{A}}{\vx}{\vy} \eqdef \tp{\vx} \matr{A} \vy` reads as a definition in source and renders as the same glyphs on both sides of $\eqdef$.
Before writing `\term{...} \eqdef ...`, expand `\term` and compare: if it already prints the right side, give the term a symbol of its own (a function name such as $B_{\matr{A}}(\vx, \vy)$, added to `Morrison-Lab/macros` as the macro's output), and keep the expansion on the right.
The same holds for `=` with a notational macro: `\varpar = \sdpar^2` prints $\sigma^2 = \sigma^2$.
A deliberate reflexivity statement ($a = a$) takes `<!-- check-tautological-equations: allow -->`.

`check-tautological-equations` in `Morrison-Lab/gha` (Morrison-Lab/gha#2135) is the reviewer half of this rule: it expands the macros on each side of every top-level equality a PR touches and fails when the sides match.
(Ezra, 2026-11-19, on Morrison-Lab/mds#835: "should we have a glyph for bilinear form as a function, so the LHS and RHS ... aren't identical?" and "more generally, should we check for tautologies in rendered equations?")

### Name a repeated or coherent chunk with a new macro

Before finishing any definition, theorem or proof, scan for a sub-expression written out two or more times, or a conceptually coherent chunk (the prediction error, the loss of one observation), and give it a macro instead of writing it out.
Add the macro to `Morrison-Lab/macros` first, with an `interpretations.tsv` row, never as a local macro.
The full rule is in [`math-derivation-steps`](../../shared/writing/math-derivation-steps.md) ("Keep each equation simple", Do and don't).
(Directive from Ezra, 2026-10-16.)

### Introduce every notation before its first use

Before using a notation form such as `\Pr(X \in dx)` or `\mu(dx)`, find where the reader first meets it.
Introduce it left of `\eqdef`, in a `.notation` div or notation page, or in a "we write ... for ..." sentence, or link its definition on an earlier site.
A use on the right of `\eqdef` does not introduce it.
The full rule is in [`math-derivation-steps`](../../shared/writing/math-derivation-steps.md) ("Define every notation before you use it"), and gha's `check-undefined-notation` fails a PR that adds a listed form no file introduces.

### Update the notation-choices page with every macro change

Whenever you add, rename, remove or change what a macro prints in `Morrison-Lab/macros`, update `notation-choices.qmd` in the same PR.
Each entry states our convention, the reasons for it, and the other conventions readers will meet in other sources.
If the page is already accurate after your change, say why in the PR description and apply the `no-notation-change` label.
CI in `Morrison-Lab/macros` fails a PR that changes `macros.qmd` without changing `notation-choices.qmd`, unless it has that label
([macros#599](https://github.com/Morrison-Lab/macros/pull/599), merged 2026-12-26).
Applied notes repos link to the entry instead of keeping their own copy.
(Directive from Ezra, 2026-10-19: "make sure every time we change or add macros, we update the notation-choices page accordingly".
Tracked in [Morrison-Lab/macros#248](https://github.com/Morrison-Lab/macros/issues/248).)

## Prefer command operator macros that take arguments over manual delimiter wrappers

There should be very few instances where it is necessary to write `\cb` (curly braces), `\sb` (square brackets), or `\paren` directly with a bare operator.
Instead, use the functional command version of the operator macro that takes its operand as an argument and wraps it in delimiters automatically:

- **Expectation**: write `\Expf{X}` or `\E{X}` (expands to `\distop{E}\sb{X}`), not bare operator `\Ep` followed by manual `\sb{X}` (`\Ep\sb{X}`).
- **Variance / Covariance**: write `\Var{X}` or `\Cov{X, Y}`, not `\Vart\paren{X}`.
- **Probability / Quantile**: write `\Prf{A}` or `\Qf{p}`, not `\Pr\paren{A}` or `\Q\paren{p}`.
- **Exponential**: write `\expf{x}` or `\exp{x}` (or `e^{x}`), not `\expt\paren{x}`.
- **Indicator**: write `\indicp{P}` or `\indic{A}(x)`.
- **Any function-like macro, not only operators**: when a symbol macro such as `\predfn` is applied to arguments, write its `f` form (`\predfnf{\predvar}`), not the symbol followed by `\paren{...}` (`\predfn\paren{\predvar}`).
  The same holds for `\cb{...}` and every other delimiter macro, as in `\expitf{x}` rather than `\expit\cb{x}`.
  Before typing a macro followed by `\paren`, `\sb` or `\cb`, grep `macros.qmd` for `<name>f`.
  If no `f` form exists, propose one in `Morrison-Lab/macros` first; notes never define it locally.
  (Directive from the user, 2026-10-16, review of `Morrison-Lab/sds#261`; tracked in #4597.)
- **Operator plus any delimiter is one macro** (psw's [apply a function to its argument with the macro's f form](https://morrison-lab.github.io/psw/chapters/statistical-terms.html#apply-a-function-to-its-argument-with-the-macros-f-form) rule):
  the delimiters covered are `\paren`, `\sb`, `\cb`, `\set`, `\abs`, `\norm` and `\angb`, and an alias of the operator counts as the operator (`\Ep\sb{X}` is `\E{X}`).
  A missing combined macro is created in `Morrison-Lab/macros` in the same session, never worked around.
  Then bump the pin and use it.
  (Directive from the user, 2026-10-18, review of `Morrison-Lab/lds#1157`.
  Tracked in psw#286; checked by gha `check-fform-paren`, gha#1106.)

Reserve direct `\sb{...}`, `\cb{...}`, and `\paren{...}` for mathematical grouping, sets ($\cb{1, \dots, n}$), evaluation limits, or raw algebra that does not denote an operator with a dedicated macro.
(Directive from the user, 2026-10-07.)

## Prefer dot products over transpose products and inner products

When two vectors multiply to give a number, write a dot product, `\dprod{\vx}{\vbeta}` ($\vx \cdot \vbeta$),
not a transpose product (`\vx^\top \vbeta`, `\vx' \vbeta`, `\tprod{\vx}{\vbeta}`)
or inner-product brackets (`\langle \vx, \vbeta \rangle`, `\iprod{\vx}{\vbeta}`).
For example, write a linear model as `f(\vx) = \dprod{\vx}{\vbeta}`, not `f(\vx) = \vx^\top \vbeta`.
Keep the transpose where the product is not a dot product of two vectors:
a matrix product (`\tp{X} X`), an outer product, or a quadratic form (`\tprod{\vx}{\matr{A}} \vx`).
Keep inner-product brackets where the text means a general inner product,
such as the definition of an inner product space.
The prose rule is psw's [Writing dot products](https://github.com/Morrison-Lab/psw/pull/135).
(Directive from the user, 2026-10-08, on `Morrison-Lab/lds#488`.)

## Anti-patterns

- ❌ Inventing a macro name not defined in `macros.qmd` — it silently breaks the
  render. Verify every command resolves (step 4).
- ❌ Using bare `\mA` or `\vw` expecting them to expand to matrices or vectors --- they are undefined in `macros.qmd` and break LuaLaTeX during PDF compilation.
  Use `\matr{A}` and `\vec{w}` / `\vecf{w}` instead.
- ❌ Using `\bracket{...}` for square brackets — `\bracket` is undefined in `macros.qmd`.
  Use `\sb{...}` instead.
- ❌ Writing `\exp\paren{...}` or `\exp(...)` — `\exp` wraps its mandatory `#1` in `\cb{#1}`;
  passing `\paren` or `(...)` breaks delimiter balance in LuaLaTeX (`! Missing delimiter (. inserted)`).
  Use `\exp{...}` or `e^{...}` instead.
- ❌ Using `\vb` for Latin vector $b$ (e.g. bias or intercept) --- `macros.qmd` defines `\vb` as `\vec{\beta}` (Greek beta), colliding with Latin vector $b$.
  Use `\vec{b}` or `\vecf{b}` instead.
- ❌ Running `git submodule update --remote` in a checkout that is running
  provenance-stamped SLURM jobs — it dirties the tree and poisons the run. Use a
  worktree.
- ❌ Forgetting the `inst/WORDLIST` additions for macros used in `vignettes/`
  math — spellcheck fails on the leaked command-names.
- ❌ Defining a one-off `\newcommand` inline instead of adding it to the shared
  submodule.
- ❌ Defining a built-in-shadowing macro (`\v`, `\b`, `\u`, `\c`, accents, …)
  with `\providecommand` — MathJax skips it because the built-in is already
  defined, so the built-in survives and the render breaks silently. Use `\def` /
  `\renewcommand` for those names (see step 2 and `memories/preferences.md`).
- ❌ Defining a macro'd concept by restating another macro (`\score \eqdef
  \llik'`) --- the aliases collapse, so the rendered page shows a symbol defined as
  itself while the source reads as a proper definition.
  Spell the operator out (`\deriv`, `\dderiv`), and check the rendered output
  rather than the source.
- ❌ Defining a term whose macro expands to its own definition (`\bform{\matr{A}}{\vx}{\vy} \eqdef \tp{\vx} \matr{A} \vy`) --- both sides render identically.
  Give the term its own glyph; gha's `check-tautological-equations` fails the PR otherwise.
- ❌ Writing a prediction as `\hfx{...}`, `\epredfnf{...}` or `\modmemf{...}`, or taking a flagged macro's replacement without checking the symbol's meaning.
  Write `\predvalf{...}`, and `\fitted` for the fitted model.
- ❌ Changing a formula's meaning while "condensing" — preserve the math exactly;
  only re-express it.
