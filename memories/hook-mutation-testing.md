# Mutation-testing hooks

Satellite of [`claude-code-hooks.md`](claude-code-hooks.md), split when that file reached its 1,250-line limit ([#1306](https://github.com/Morrison-Lab/ai-config/issues/1306)).
[`deny-hook-testing.md`](deny-hook-testing.md) covers testing a deny hook that reads other people's text, and [`mutation-testing.md`](../shared/workflow/mutation-testing.md) covers mutation testing in general.

## Mutation-testing a hook that resolves an import off its own `__file__` (a sibling hook, or a `scripts/lib` module) needs the mutant copy IN `hooks/`, not `/tmp`

Every hook that imports another hook's helpers uses the `_sibling()` pattern (`flag-unmeasured-timestamp.py`, `flag-unread-commit-citation.py`, ...), which resolves the sibling's path off `HERE = os.path.dirname(os.path.realpath(__file__))` --- the mutant's OWN directory, not the original hook's.
Copying a mutated hook file to `/tmp` for mutation-testing (`cp hook.py /tmp/mut.py`, or writing the mutant there directly) silently breaks every `_sibling()` import, because `/tmp/flag-unmeasured-timestamp.py` does not exist.
`_sibling()` fails open (returns `None` on any exception), so the mutant does not crash --- it just runs with every imported regex/function replaced by `None` or a narrow local fallback, which changes its behaviour for reasons that have nothing to do with the mutation under test.

That `HERE` spelling was `os.path.abspath(__file__)` until [#2981](https://github.com/Morrison-Lab/ai-config/issues/2981) changed every non-test hook that used it to `realpath`. (Three non-test hooks elsewhere in `hooks/` already used `Path(__file__).resolve()` and were not touched: `flag-unattributable-reviewer-request.py`, `no-misattributed-quote.py` and `no-unauthorized-merge.py`.
Only the first of those uses `_sibling()`, so the other two are outside this section's population.)
Nothing in this section changes: `abspath` and `realpath` agree for a mutant copied into a real directory, and the `/tmp` trap above is about the directory, not about how it is spelled.

The failure is invisible from the test runner's output alone: the suite still reports a pass/fail count, and a coincidentally-similar count to the unmutated baseline reads as "the mutation had no effect" rather than "the mutant never really ran the code being mutated."
The tell, if you look for it, is that DIFFERENT mutations (say, inverting a patch-flag check vs. widening a SHA regex) produce an IDENTICAL failing-test list --- both are actually failing for the same reason (broken sibling imports), not for their own distinct reasons.

- **Do:** place a mutated copy in the hook's own directory (`hooks/_mutX-<name>.py`, deleted after the run) so `_sibling()` resolves normally, and verify the mutation was actually applied (`grep` the mutant file for the changed line) before trusting a "no additional failures" result.
- **Do:** treat two structurally different mutations producing the exact same failure list as a signal to check for a shared infrastructure failure (a broken import, a missing fixture) rather than a coincidence.
- **Don't:** copy a hook file to `/tmp` (or any directory other than `hooks/`) for mutation testing without first checking whether it imports siblings via `_sibling()`.
- **Don't:** trust a mutation-test run's pass/fail count without spot-checking that the mutation itself is present in the file actually being tested.

(Measured 2026-09-09 authoring `hooks/flag-unread-commit-citation.py` (ai-config#3471): a `/tmp`-copied mutant produced `body=None` from `_post_from_payload` for a completely unrelated reason --- its `_sibling()` call for `flag-unmeasured-timestamp.py` returned `None` because `/tmp/flag-unmeasured-timestamp.py` does not exist --- and a later `hooks/`-placed rerun of the identical mutation correctly failed the suite.)

**The population is wider than `_sibling()`, and the remedy is the same one --- which is the part I got wrong.**

The section above is written around a hook importing another *hook's* helpers via `_sibling()`.
A hook that instead does a path-relative import of a `scripts/lib` module fails identically when its mutant is written somewhere other than `hooks/`, because both resolve off the same thing: the running file's own directory.

```python
_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
    "scripts", "lib")
```

That is `hooks/warn-heredoc-doubled-backslash.py`, and `os.path.realpath(__file__)` is the mutant's path, not the original's.
So "keep the mutant in `hooks/`" fixes a `scripts/lib` import exactly as it fixes a sibling import.
Measured 2026-09-14 by copying that hook to two places and feeding each the same payload: the copy in `hooks/` evaluated normally, and the copy in a temp directory printed `cannot load scripts/lib/shellcmd.py (No module named 'shellcmd')` and declined to evaluate.

**The repo already encodes this, which is the actual lesson.**
Three committed harnesses pass `dir=os.path.dirname(HOOK)` to `mkstemp` for the same file-relative resolution --- two for a `scripts/lib` import and the third for a sibling import, which is the point, since the remedy does not care which --- `hooks/test-warn-heredoc-doubled-backslash.py`, `hooks/test-warn-blanket-worktree-force-remove.py`, and `hooks/test-flag-conflict-with-base.py` --- and the first carries a comment naming the mechanism and the symptom:

> The mutated copy must live NEXT TO the real hook, not in the OS temp directory.
> The hook resolves `scripts/lib/shellcmd.py` relative to its own `__file__` (two directories up), so a mutated copy dropped elsewhere silently fails that import [...]
> That reads as every clause being load-bearing, which is not what the mutation is testing.

I hit this symptom on a branch that added a `scripts/lib` import to two hooks whose harnesses copy one file to a temp directory, and reached for a `PYTHONPATH` shim without grepping for how the repo already solved it.
The first draft of this entry then recorded the shim as a *different* remedy and told future sessions **not** to relocate the mutant --- steering them away from the fix three committed harnesses already use, on a false premise the same draft contradicted two paragraphs earlier by calling the import "resolved off its own `__file__`, the same way `_sibling()` is".
That is [`grep-is-not-coverage`](../shared/workflow/grep-is-not-coverage.md): a UMS pass concluded the corpus lacked coverage without querying for it, and nearly wrote a rule that inverts working practice.

`PYTHONPATH` is a valid fallback, not a replacement --- use it only where the harness genuinely cannot write into `hooks/`, and point it at the directory the hook's OWN spelling needs.
The two spellings need different roots, so one value does not serve both: a bare `import shellcmd` after joining `"scripts", "lib"` needs `<repo>/scripts/lib`, while `from scripts.lib.X import ...` needs the repo ROOT and fails with `No module named 'scripts'` given the other.
There is no safe default, so READ THE HOOK'S OWN IMPORT LINE and set `HOOK_IMPORT_ROOT` from it: `<repo>/scripts/lib` for the bare spelling, the repo ROOT for the package spelling.
Measured on `main`, 2026-09-14: 11 of the 13 importers use the bare spelling ONLY (`comm -23` of the two greps), 1 uses the package spelling only (`flag-unread-commit-citation.py`), and 1 matches BOTH greps (`no-push-without-self-review.py`).
That last one is a grep artifact rather than a hook using two spellings: its only `import` is the package form, and its `"scripts", "lib"` hit is a path join feeding `spec_from_file_location` in an `ImportError` fallback that inserts both roots off its own `__file__`.
So it is the worst exemplar to reason from, and the reason the instruction above is to read the hook's own import LINE rather than to count grep hits.

A first version of this paragraph named the placeholder `REAL_SCRIPTS_LIB`, and a "fix" then renamed it and declared the repo ROOT "the safe value when in doubt".
That is wrong for 11 of the 13, and it blamed the name that carried the right value for the majority --- the same shape as the mistake this section already narrates two paragraphs up, where a first draft told future sessions NOT to relocate the mutant.
Twice in one file, a self-correction inverted a working default.
The lesson is not to correct more carefully;
it is that a prescription is a claim, so it needs the query beside it rather than a confident adverb:

```bash
comm -23 <(grep -lE '"scripts", "lib"' hooks/*.py | grep -v '/test-' | sort) \
         <(grep -lE 'from scripts\.lib\.' hooks/*.py | grep -v '/test-' | sort) | wc -l
```

```python
env = dict(os.environ)
env["PYTHONPATH"] = os.pathsep.join(
    [HOOK_IMPORT_ROOT] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
proc = subprocess.run([sys.executable, hook_path], ..., env=env, ...)
```

**Derive the exposed set rather than remembering it, and make the predicate as wide as the claim.**
The predicate is: a hook resolving ANY import off its own `__file__` --- a sibling hook or a `scripts/lib` module --- whose own harness materializes a mutant `.py` somewhere other than `hooks/`.

Getting that wrong is how a first version of this entry produced a false all-clear.
Its loop greped only for `scripts/lib` imports while the paragraph above it had already widened the population to include `_sibling()`, so the loop could not see the half the conclusion covered, and the entry then reported that no committed harness had the bug.
One does.
A detector narrower than the sentence it supports is worse than no detector, because the sentence reads as measured.

```bash
for f in hooks/*.py; do
  case "$f" in hooks/test-*) continue;; esac
  grep -qE '"scripts", "lib"|from scripts\.lib\.|_sibling\(|_load_sibling' "$f" || continue
  t="hooks/test-$(basename "$f" .py).py"
  [ -f "$t" ] || continue
  grep -qE 'mkstemp\(suffix="\.py"|shutil\.copy\(HOOK|mutant-.*\.py' "$t" || continue
  grep -qE 'dir=os\.path\.dirname\(HOOK\)' "$t" && continue
  echo "EXPOSED: $f -> $t"
done
```

Both `scripts/lib` spellings are in the first grep because neither alone covers that half: `"scripts", "lib"` matches 12 non-test hooks and `from scripts.lib.` matches 2, with `hooks/no-push-without-self-review.py` in both, for a union of 13.

Run on `main` on 2026-09-14 it printed three files.
Two are false positives that say so themselves --- `hooks/test-no-push-without-self-review.py:1116` and `hooks/test-remind-learn-from-review.py:257` each copy the hook without its sibling on purpose, to pin the degraded path.
The third, `hooks/warn-new-line-breaks-on-push.py`, is a real instance: its harness writes the mutant to a bare temp directory, so all three of its clauses "pass" while flipping the identical five cases.
Filed as [ai-config#3648](https://github.com/Morrison-Lab/ai-config/issues/3648).
Re-derive rather than citing these figures.

Three known limits of the loop, so the next reader does not mistake it for complete, and one it USED to have.
Its exclusion test is FILE-level, so a harness with two mutant sites where only one passes `dir=` is silently dropped.
And it only sees harnesses that materialize a `.py` file at all, which is a proxy for "runs a mutant as a subprocess" rather than the thing itself.
The third is this section's own mistake one level down: the grep matches four SPELLINGS (`"scripts", "lib"`, `from scripts.lib.`, `_sibling(`, `_load_sibling`) while the predicate above says "any import resolved off `__file__`", so a hook using a differently-named helper is invisible to it.
`hooks/no-underived-required-check.py` is one today, resolving a sibling through `_HERE` and `spec_from_file_location`.
It is not exposed --- its harness loads mutants in memory rather than writing them --- so the three-file result stands, but the gap bites the moment such a hook grows a file-materializing harness.

The retired one is worth recording, because it was the same defect a third time and in the same loop.
The materialization grep matched two spellings, `mkstemp(suffix=".py"` and `shutil.copy(HOOK`, and five committed harnesses write their mutant as `mutant-{clause}.py` instead --- among them `test-no-clobbering-push.py`, `test-flag-reset-hard-uncommitted-work.py`, `test-flag-add-a-outside-pathspec.py`, `test-flag-stale-branch-mutation.py` and `test-flag-unchained-branch-switch.py`.
Four of those five belong to hooks [ai-config#1973](https://github.com/Morrison-Lab/ai-config/issues/1973)'s Scope section lists as token-comparing, and which its Suggested direction would route through a shared descent helper, so the loop would have returned a false all-clear for them the moment that extraction landed --- which is verbatim the failure this section already narrates about its own first version.

Which directory the helper lands in does not change that, and saying it does was this entry's own fifth citation slip.
A first version of this sentence said #1973 proposes giving those hooks a `scripts/lib` import.
The issue says no such thing --- `grep` it and `scripts/lib` appears nowhere;
its Suggested direction reads "a shared helper under `hooks/`".
`scripts/lib` is where [ai-config#3645](https://github.com/Morrison-Lab/ai-config/pull/3645) actually put it, which is a true fact about that PR attached to the wrong source.
That shape is worth naming because it is not fabrication and does not feel like one: every noun in the sentence was real, and only the attribution was invented.
Either directory resolves off the hook's own `__file__`, which is the predicate that matters here.
The third alternative is in the grep now, and adding it changed nothing today: the loop still prints the same three files.

- **Do:** write a mutant into `hooks/` (`dir=os.path.dirname(HOOK)`), which covers sibling imports and `scripts/lib` imports alike.
- **Do:** grep for how the repo already solves a harness problem before inventing a remedy for it --- three harnesses carried the answer and one carried the explanation.
- **Don't:** reach for `PYTHONPATH` first;
  it is the fallback for a harness that cannot write into `hooks/`.
- **Don't:** record a remedy as novel because your own branch hit the symptom --- that is a claim about the corpus, and it needs the query.

(The SYMPTOM is what makes this findable, and it is worth recognising on sight: every case reads as "flipped" under EVERY mutation clause, including clauses that have nothing to do with it.
That pattern means the mutant is not running the code under test at all --- the import landed as `None` and the hook degraded --- rather than that the reverted clause did anything.
A single clause flipping unexpected cases is a test problem.
ALL of them flipping the same new cases is an import problem.)

**Recurrence, 2026-09-21, `hooks/no-unread-issue-claim.py` on branch `fix/unread-issue-comments-guard` ([#3826](https://github.com/Morrison-Lab/ai-config/pull/3826)).**
The same `_sibling()` loader pattern this section is about, mutation-tested with a copy placed outside `hooks/` --- confirmed by the exact tell this section already names: every positive case failed regardless of which mutant clause was reverted, because the sibling import had landed as `None` rather than because any mutation did anything.
Two review rounds were spent diagnosing what looked like widespread test failures before the copy's location was identified as the cause, which is the cost this section's `hooks/`-only prescription exists to avoid.
Knowing the rule (this file had the section above, on record, before the mutation run) did not by itself prevent tripping it --- the same "read it and hit it anyway" pattern [`heredoc-backslash-collapse.md`](../shared/coding/heredoc-backslash-collapse.md) records for its own subject.
The remedy applied was the one already prescribed: mutate the hook in place, inside `hooks/`, and restore it afterward, rather than copying it elsewhere first.

**Whichever remedy you pick, a one-file mutant harness cannot mutate the imported module --- and the remedy is what guarantees it.**

Everything above is about making the mutant's import *work*.
The corollary is that a working import is an import of the **real** module, so
a clause living in `scripts/lib/shellcmd.py` is unreachable from a `MUTATIONS`
table that rewrites one hook file.
(That module's TOKENIZER behaviour --- what its operator-only split leaves at
`argv[0]` --- is a fact about shells rather than about hooks, so it lives in
[`shell.md`](shell.md) instead;
this file owns how the module is imported and mutated.)
Placing the mutant in `hooks/` resolves the import off the repo above it;
the `PYTHONPATH` fallback points at the real `scripts/lib` by construction.
Both routes hand the subprocess the unmutated module, so a `MUTATIONS` entry
naming a shared-module clause reverts nothing and scores as "the tests caught
it" --- outcome one of
[`algorithmatize-checks`](../shared/workflow/algorithmatize-checks.md)'s
inapplicable-mutation list,
arrived at from a direction that never looks like an inapplicable mutation,
because the edit really was written and really did apply to the file the
harness copied.

`hooks/test-no-clobbering-push.py`'s `verdict()` on the
[ai-config#1973](https://github.com/Morrison-Lab/ai-config/issues/1973) branch
is the worked case, and its own comment states the mechanism:

> The mutation harness copies ONE FILE to a temp directory, so a hook that
> imports a shared module cannot resolve it from `__file__` there -- the copy
> has no repo above it.
> Without this, `shell_c_expansions` lands as `None` in
> every mutant, the interpreter-wrapper cases go silent under EVERY clause, and
> they read as "flipped" for reasons that have nothing to do with the clause
> being reverted.

So a cross-file clause needs a different instrument, not a better mutation:
a direct-assertion suite against the module itself
(`scripts/test_shellcmd.py` here), plus at least one end-to-end case through
the hook that fails when the module's clause is reverted.
Reverting the clause and running the module's own suite is the non-vacuity
check, and it is the one a `MUTATIONS` table cannot perform for you.

- **Do:** keep `MUTATIONS` scoped to clauses in the file the harness copies,
  and pin a shared module's clauses with that module's own assertion suite.
- **Do:** add an end-to-end case through the hook for each shared-module
  clause, so the wiring is covered even though the clause is not mutable here.
- **Do:** revert the shared clause and run the module's suite, to show the
  assertions are non-vacuous.
- **Don't:** list a shared-module clause in a one-file harness's `MUTATIONS` ---
  it scores green for the same reason it cannot fail.
- **Don't:** read an all-clauses-pass run as covering the imported code; the
  imported code was never the mutant.

## A hook's fire-once sentinel makes its own test suite vacuous

A `PreToolUse` or `Stop` hook that fires once per distinct input keeps a sentinel file keyed on a hash of that input.
The suppression is correct at runtime and a trap in the suite, because every case runs against one shared `tempfile.gettempdir()`.
A case that reuses an earlier case's fixture body therefore receives empty output, and any assertion of the form "the output does not contain X" passes against `""`.

Measured 2026-09-17 while building `hooks/warn-unmeasured-capability-claim.py`.
The case asserting that a firing emits no `permissionDecision` reused the suite's first fixture verbatim.
It passed from the moment it was written, and a mutant adding a deny decision to every firing passed with it.
Reading the case found nothing wrong: it names the right property, calls the right hook, and asserts the right string's absence.
Only mutation exposed it, which is the transferable half --- an absence assertion cannot distinguish "the hook did not emit it" from "the hook did not run", so it is vacuous in exactly the case where reading it reassures you.

- **Do:** give every case a fixture carrying a unique token, even when the text under test is meant to be the same claim.
- **Do:** pair each absence assertion with a positive one that fails on empty output.
- **Don't:** accept an absence assertion on a read --- it looks correct precisely when it is vacuous.

### The sentinel's key must carry every dimension the event varies along

The same hook first computed its key from the body alone.
That is the intuitive choice, since the body is what the reminder is about.
It silently suppressed the second publication of one claim to a second surface --- an issue comment and then a PR body, which are two durable publications and two occasions worth interrupting.
The incident the hook was built from had that exact shape, so keyed that way it would have fired on half of the event it exists to catch.

A dedupe key answers "is this the same event?", and that question has as many dimensions as the event does.
Enumerate them before hashing: for a forge write, the destination is one and the text is another.

- **Do:** enumerate what makes two firings distinct, and hash all of it.
- **Don't:** key on the payload's most salient field just because it is the one the hook reasons about.

## Mutation-testing a guard when you may not write into the live `hooks/` directory

The first section of this file prescribes placing the mutant **inside** `hooks/`, or setting `PYTHONPATH` as a fallback.
Both assume you may write there.
This is the case where you may not --- a concurrent session holding a file-scope lock, or any checkout you must not touch.

Copy `hooks/` and `scripts/` **together**, preserving their sibling layout, into one fresh `mktemp -d`:

```bash
T=$(mktemp -d)
cp -r hooks "$T/" && cp -r scripts "$T/"
```

**Together, not `hooks/` alone.**
`hooks/no-push-without-self-review.py` and its siblings resolve `scripts/lib` two directories up from their own `os.path.realpath(__file__)`, which is the same mechanism that section describes.
A copy of `hooks/` by itself denies for a missing-sibling reason, and that denial reads exactly like a behavioural one --- nothing in the guard's output distinguishes "the guard correctly said no" from "the guard's import broke and it said no for an unrelated reason".

**Run a negative control first.**
Run the unmodified copy against the real transcript and confirm it reproduces the same verdict the live guard gives.
Only then apply the candidate change and re-run.
Skipping the control is exactly how a broken-import denial gets recorded as a confirmed behavioural one.

- **Do:** copy `hooks/` and `scripts/` together into one fresh `mktemp -d`, never `hooks/` alone, and never a fixed path a sibling agent may already own.
- **Do:** run the unmodified copy as a negative control before mutating it.
- **Don't:** read a denial from a `hooks/`-only copy as evidence about the guard's real behaviour.

(Applied 2026-09-17 to decide whether the producer half of the two-part fix in [`claude-code-hooks.md`](claude-code-hooks.md)'s "All four paths" section would self-authorize a push.
The negative control matched the live denial, and the mutated copy still denied on the same branch --- which is the measurement that made the split safe to state.)
