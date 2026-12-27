# Verify changes before pushing

The checks to run before pushing to `ai-config`: the three fast checks and the full test suite when shared tools or scripts change.

At minimum for `ai-config`: `python3 scripts/validate-skills.py`, `python3 scripts/check-links.py`, `python3 scripts/check-ascii-punctuation.py`.
Run the full test suite (`python3 scripts/test_*.py`) when touching shared tools or scripts.
When the change touches `memories/`, also run `python3 scripts/check-memory-file-size.py --strict` (the form CI runs) and `python3 scripts/check-memory-index.py`.
CI runs the size check on a PR's merge ref, so two branches that each pass can still merge into a file over the 1250-line cap;
merge a fresh `origin/main` into your branch first, then run it, since it measures the working tree ([#3385](https://github.com/Morrison-Lab/ai-config/issues/3385) records the missing pre-push entry).
The index check fails a memory file that `memories/MEMORY.md` does not list, and no CI step runs it, so a skipped local run goes unnoticed.

These lines moved verbatim from the "Verify changes before pushing" bullet of `AGENTS.md`'s "Ship work through a verified push and a PR" section ([ai-config#5310](https://github.com/Morrison-Lab/ai-config/issues/5310)), which keeps the rule and the data-file line and points here for the checks.

## Before pushing Markdown

A small documentation pull request once took nine review rounds, nearly all for slips a script can find ([#3534](https://github.com/Morrison-Lab/ai-config/issues/3534)).
Run these on the branch before the first push, and fix what they list:

- `python3 scripts/check-added-prose.py origin/main`: blank lines around lists and headings, elapsed times without their clock times, and pointers to later text.
- `python3 scripts/check-bare-forge-refs.py`: a PR or issue named without a link.
- `python3 scripts/semantic-line-breaks.py <file>`: a preview of the sentence breaks.
  Its silence does not mean the line-break gate passes ([`semantic-line-breaks`](../writing/semantic-line-breaks.md)).

## When CI is offline or backlogged

The same local checks are what keeps work moving when CI stalls:
run them, fix what they find, and keep working instead of waiting ([`run-checks-when-ci-stalls`](run-checks-when-ci-stalls.md), Ezra, 2026-12-02).
Local results unblock iteration only and never stand in for CI in the merge gate.

## Before pushing a refactor of a hook or `scripts/lib`

Moving or renaming code in a hook or in `scripts/lib` breaks files the touched hook's own suite never runs.
[#5735](https://github.com/Morrison-Lab/ai-config/pull/5735) went red twice that way (2026-11-17, [#5738](https://github.com/Morrison-Lab/ai-config/issues/5738)).
Mutation clauses in the hook's test were anchored on the moved code, and a sibling hook that loads the changed one through `load_sibling` called a helper the refactor removed.

- **Do:** run `python3 scripts/check-mutation-anchors.py`, as [`algorithmatize-checks`](algorithmatize-checks.md) says for an extracted helper ([#5739](https://github.com/Morrison-Lab/ai-config/pull/5739)).
- **Do:** run the full `python3 scripts/test_hooks.py`, not only the touched suites.
- **Do:** grep `hooks/` and `scripts/` for the changed file's name, and check each `load_sibling(` importer for a name the refactor removed.
  In #5735, `grep -rln flag-commit-a-sweeps-submodule hooks/ scripts/` lists `hooks/no-commit-with-conflict-markers.py`, which called the removed `_strip_env`.
- **Don't:** push on a clean review while a slow local suite is still running.
  A review reads the diff, and both breaks were outside it.
