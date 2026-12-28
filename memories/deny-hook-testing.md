# Testing a deny hook that reads other people's text

Satellite of [`hooks.md`](hooks.md), split at the 1250-line gate when recording Morrison-Lab/ai-config#6386.

**A mutant hook run from a copied directory needs every sibling hook beside it.**
Hooks load siblings through `scripts/lib/sibling.py`, and a sibling can load its own siblings, so copying only the subject and its direct sibling makes every case fail open.
Measured on ai-config#6386 (2026-12-02): an unmutated copy of `no-claim-over-other-dev.py` beside only `warn-claim-without-comments-read.py` passed 5 of 23 cases, so each mutant's "5/23" read as a kill.

- **Do:** copy all of `hooks/*.py`, `scripts/lib` and `memories` into the mutant tree.
  Run the suite against an unmutated copy there first, and require a full pass.
- **Don't:** count a mutant as killed when the unmutated copy in the same tree also fails.

**A cue tuned for a warning is not a deny trigger, least of all over other people's text.**
The first draft of `no-claim-over-other-dev.py` reused the lenient `CLAIM_CUE` from `warn-claim-without-comments-read.py`, which flags the agent's own wording.
Read against a collaborator's comments, it turned "Is anyone working on this issue?" and "I'm not taking this one" into a 14-day deny (ai-config#6386 review).
The fix was a narrower first-person pattern for other authors, with questions and negated sentences excluded.

- **Do:** when a deny hook borrows a sibling's regex, add negative cases for questions and negations written by the population the deny reads.
- **Don't:** carry a warn hook's recall-first pattern into a deny without re-deciding its precision.

**Narrowing a shared pattern can make a downstream test vacuous without turning it red.**
Anchoring "all yours" to the clause end (ai-config#6406) left the hook's "a claim outranks release words in one comment" case with a body that no longer read as a release, so swapping the claim and release checks in `live_claim` still passed 62 of 62.
The adversarial review caught it.
The case now uses a body on which both judgments fire.

- **Do:** after narrowing a pattern in `scripts/lib`, re-run each consumer's ordering or precedence case under the swap it exists to catch.
- **Don't:** trust a precedence case whose body only one of the two judgments matches.

**Splitting an over-cap branch into two PRs passes Safety Net only through `git apply`.**
It denies `git reset --hard` and `git checkout <ref> -- <paths>`.
`git checkout -b <new> <base>` on a clean tree, then `git diff $(git merge-base origin/main <full>) <full> -- <paths> | git apply --index`, builds each PR's tree (#6386).
Diffing from any other base drags main's newer commits in as reversions.

- **Do:** stack the second PR on its own branch.
  Ezra granted any number of branches (2026-12-01).
- **Don't:** hold the second PR back for a merge of the first.

## Test a hook that asks whether an earlier call ran

These come from the review rounds on the cross-harness merge deny, [ai-config#5356](https://github.com/Morrison-Lab/ai-config/pull/5356), and the per-commit verdict map, [ai-config#5507](https://github.com/Morrison-Lab/ai-config/pull/5507) (2026-11-11 and 2026-11-12).

- **Do:** count a failed tool result as a run only when its text carries the harness's own mark of one: `Exit code N` or `Command timed out` in Claude Code, `Command exited with code N.` in Antigravity.
- **Do:** test the result text of every harness the hook says it supports.
- **Do:** give a negative fixture everything the earlier checks need, so that only the condition under test can refuse it.
  Then change that condition and see the case go red.
- **Do:** match the subcommand anywhere in a fake `git`'s arguments, as in `case " $* " in *" merge-base "*)`.
- **Do:** when a new decision path sits in front of an older one, test the refusal text of every case as well as whether it refuses.
- **Don't:** read "not a success" as "ran and failed".
  A call that a hook or a permission rule refused never ran.
- **Don't:** key a fake `git` on `$1`.
  A hook runs `git -C <dir> merge-base`, so `$1` is `-C` and the fake never answers.

## Write hook suites that also run on Windows

The weekly [`cross-platform.yml`](../.github/workflows/cross-platform.yml) run is the only place a hook suite meets Windows, so a POSIX assumption shows up a week later, and it can hide a hook that guards nothing there.
In [#7029](https://github.com/Morrison-Lab/ai-config/pull/7029) (2026-12-22), a suite that crashed on a bare `bash` had also been reporting that `no-unauthorized-merge.py` let every write to the grant ledger through on Windows.

- **Do:** get the shell from `findbash.native_bash()`, put fake commands on `PATH` with `shell_fixtures.write_fake_exe()`, and write a path into a command with `sh_path()`.
  `scripts/check-text-encoding.py --diff` fails a pull request that adds a `bash` started by name or a `chmod` that makes a fake command;
  mark a call that only POSIX runs with `# posix-only: <reason>`.
- **Do:** compare paths in one form, with `/`, before matching text such as `/projects/`;
  `os.path` returns `\` on Windows.
- **Do:** set `USERPROFILE` beside `HOME` when a test moves the home directory.
- **Do:** check a branch by dispatching `cross-platform.yml` on it with `changed` set.
- **Don't:** run a bare `"bash"` from `subprocess` on Windows;
  it starts the WSL launcher, whatever `PATH` says.
- **Don't:** patch around a Windows-only failure in the test before asking whether the hook itself has the same fault.
