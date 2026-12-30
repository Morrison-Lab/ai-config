When adding a new function to a codebase, give it its own file rather than
bundling it into a file that already holds other functions.
There are two exceptions:

- A two-liner (a trivial wrapper or short helper) may be grouped with closely
  related functions in a shared file.
- A helper of a single-purpose script, hook or test module, or a test in its
  test module, may stay in that file, as the "Scripts, hooks and test modules"
  bullet says.

This applies per-language, following that language's file-naming convention
for the mapping between a function and its file:

- **R**: one file per exported/top-level function under `R/`, file name
  matching the function name (e.g. `simulate_data()` lives in
  `R/simulate_data.R`). A private helper that's genuinely inseparable from a
  single caller (and itself more than a two-liner) still gets its own file,
  named after the helper.
- Other languages: follow the same principle using that ecosystem's own
  convention (e.g. one class/component per file in Java/TypeScript; in
  Python, give a substantial function its own module file rather than
  bundling it into one that already holds unrelated functions).
- **Scripts, hooks and test modules**: a command-line script, a hook, or a
  test module that does one job may keep the helpers only it calls.
  Move a helper to `scripts/lib/` as soon as a second file needs it.
  R code gets no such exemption
  (Ezra, 2026-12-30,
  [ai-config#2990](https://github.com/Morrison-Lab/ai-config/issues/2990)).
  The rule never split a test module's `test_*` functions, and still does not.
  The file's own test module does not count as a second file.
  gha's `check-one-function-per-file` cannot recognize such a file,
  so where a repository runs it, put its marker in a comment above the first line of code,
  such as `# check-one-function-per-file: allow-multiple` in Python.

**Why:** a file with one function per unit of functionality is easier to
find, easier to diff (a change to one function doesn't sit inside an unrelated
grep hit for a different one), and matches how `git blame`/code review tools
attribute changes. Bundling unrelated functions into one file (e.g. because
they were added in the same PR, or because an existing file happened to be
open) accumulates unrelated concerns in one place over time.

**When adding a function to an existing multi-function file** (a common
pattern in older/vendored code that predates this convention): don't feel
obligated to split every pre-existing function out --- that's a separate,
larger refactor with its own cost/benefit call. Do put the **new** function
in its own file, so at least new code follows the convention going forward,
unless one of the two exceptions above applies.

**When splitting an existing multi-function file**, move each function's
complete leading documentation block with the function and remove that block
from the original file.
After the split, search the original files for stray documentation and run
the language's documentation generator;
account for every generated change before committing.

(Corrected on `d-morrison/altdoc#21`, 2026-07-09: two new functions --
`.rewrite_self_links()` and its helper `.rewrite_self_links_one()` -- were
initially added inline to an existing multi-function file,
`R/settings_quarto_website.R`, placed right after the function that calls
them. The user redirected: each should get its own file. Split into
`R/rewrite_self_links.R` and `R/rewrite_self_links_one.R`, leaving the
original file's three pre-existing functions untouched.)
