# Fact-check tests: assertions that cannot fail

A test is code, so it gets the correctness scrutiny that
[`fact-check-code-logic.md`](fact-check-code-logic.md) asks of the code it guards.
This fragment holds that rule and its cases, split out of that file (ai-config#6821).

## Check tests the same way, especially for assertions that cannot fail

A test is code, so it gets the same correctness scrutiny as the code it
guards --- and it has a failure mode of its own: **a vacuous assertion**,
one that passes no matter what the implementation does. That is worse than
no test, because it reads as coverage in a diff and in a coverage report.

The common shape is an assertion over a collection that the test also
expects to be empty. In R, `any(logical(0))` is `FALSE` and
`all(logical(0))` is `TRUE`, so both of these always pass when `out` is
`character(0)`:

```r
expect_false(any(grepl("bad", out)))
expect_true(all(nzchar(out)))
```

The same trap exists everywhere: a loop-based check over an empty list, a
`for` assertion with no iterations, a filter that matches nothing before
the assertion runs. Python's `all([])` is `True` for the same reason.

Two ways out, in order of preference:

1. **Give the assertion real content to run against**, so it actually
   evaluates --- add an element to the input that survives to the output.
   This keeps the check and makes it meaningful.
2. **Delete it**, when a sibling assertion already covers every failure
   mode it was meant to catch. A redundant assertion is not harmful, but a
   vacuous one misleads.

**Then prove the test fails against the unfixed code.** Temporarily revert
the fix (or introduce the specific defect the test targets), confirm the
test fails with the message you expect, and restore. A test written after
the fix has never once been observed failing, so nothing yet establishes
that it can. Quote the observed failure in the PR --- it converts "I added a
test" into evidence.

### The proof step has its own vacuous mode

The remedy above is itself a piece of code that can fail to do anything, and
it fails in the same direction as the assertion it was meant to validate.
The mechanism: you impose the failure condition from outside, and **the code
under test re-establishes it internally**, so the state you were trying to
create never exists.

```sh
PATH=/usr/bin:/bin ./wrapper     # meant to starve a binary lookup
```

If `wrapper` prepends its own directory to `PATH` before looking anything up
--- a reasonable thing to do, since a GUI-launched process may not inherit a
login shell's `PATH` --- then the restriction is overwritten before the guard
runs.
The guard never fires and the script exits 0.

That is worse than an ordinary vacuous assertion, because it launders an
untested guard into a verified one during the very step added to prevent that.
It also carries the [`fail-fast`](../principles/fail-fast.md) signature: the
failure path and the pass path produce the same observable.

- **The tell.** A "should fail" run and a "should pass" run print the same
  thing and exit the same way.
  A negative control that is indistinguishable from the positive case proved
  nothing.
- **The check.** Before trusting the control, grep the code under test for
  assignments to whatever you are controlling --- `PATH`, an env var, a config
  path, the clock.
  One grep usually settles it.
- **The fix.** Assert the guard's *own* message and exit status rather than a
  bare exit code, and impose the condition somewhere the code cannot undo:
  strip the overriding line into a copy under test, or set the override
  variable the code itself consults.

- **Do:** confirm a negative control produces a *different* observable than
  the passing case, before believing what it proves.
- **Don't:** conclude a guard works because a run you expected to trip it
  exited cleanly.

In review, flag an assertion whose expected value makes it unfalsifiable,
and ask for the failing-run evidence when a PR claims a test covers a
specific regression.
Read that evidence rather than accepting its presence: a quoted run that
exits cleanly is the vacuous-control shape above, not a proof, so the
failing output has to look *different* from the passing output.

### An assertion whose two sides trace back to one call

This section's opening covers an assertion that cannot fail because its input is empty, and its first subsection covers a control the code under test undoes.
This is the third shape, and it is the only one that stays vacuous no matter what you feed it: the two sides of the comparison are the **same value**, reached under two names.
It is a property of the assertion's own shape, which is what separates it from [`fail-fast`](../principles/fail-fast.md)'s fifth cause of a vacuous zero --- there the assertion is fine and the subject's designed fallback is what cannot be separated from success.

It arrives through aliasing rather than through carelessness.
A function is refactored so the old name becomes a thin wrapper --- `f(x)` is now defined as `g(x)[0]` --- and a test that computed `scan` from the shipped path then asserts `scan == f(probe)`.
Read aloud, that is "the scan matches what the pre-change function produced", which is a real and valuable invariant.
Executed, it is `g(probe)[0] == g(probe)[0]`.
The wrapper is what hides it: at the call site the two names look like two implementations, and only the wrapper's one-line body says otherwise.

It is worse than the empty-collection shape because nothing about the test looks degenerate.
It has a non-trivial input, it exercises the real code, it takes time to run, and it appears in coverage.
A reintroduced design that had already been rejected on this branch changed behaviour on hundreds of bodies and passed the whole suite with this assertion watching it.

**The tell is syntactic, so look for it rather than reasoning about it:** an assertion in which both operands, expanded through every wrapper and alias, bottom out in one call with one argument.
Expand the wrappers on paper before trusting the assertion.

**The fix is to name the other side independently of the code under test.**
Pin the expected value against something the change cannot move: the base revision's own output (read from git, not from the current module), or a literal captured before the change.
Where a git read is available, assert both ways --- once against the base revision and once against a hard-coded expectation with no git dependency, so the invariant still runs in a shallow checkout where the base revision is absent.

- **Do:** expand every wrapper on both sides of an equality assertion and confirm the two sides can be produced by different code.
- **Do:** pin one side to a value obtained outside the module under test --- a base-revision read or a captured literal.
- **Do:** assert a git-dependent invariant a second way with no git dependency, so it does not silently skip in a shallow checkout.
- **Don't:** treat a wrapper and its delegate as two implementations;
  a one-line delegation makes them one.
- **Don't:** accept a suite's green as evidence an invariant holds until you have seen that invariant fail against a design it should reject.

(Measured 2026-08-28 on [ai-config#2515](https://github.com/Morrison-Lab/ai-config/pull/2515).
`strip_cited_finding_vocab(x)` had become `strip_cited_finding_vocab_with_mask(x)[0]`, and the scan-identity test compared the shipped scan against `strip_cited_finding_vocab(probe)` --- the same call.
A previously-rejected design reintroduced deliberately passed all 299 tests.
Rewritten against the base revision, and again against a literal, the assertion fails on that design and the suite reached 303.)

### A test whose cases are GENERATED from the constant deletes its own coverage

The subsection below covers a test *gated on* a production constant, which degrades to a skip.
This is its sibling and it is quieter, because it degrades to nothing at all: the loop that generates the cases reads the same constant the cases pin.

```python
for kind in prod.NON_HUMAN_ORIGINS:            # generates one case per entry
    check(f"{kind} is excluded", classify({"origin": {"kind": kind}}) == EXCLUDED)
```

Empty the constant and the loop runs zero times.
The suite reports every remaining check passing, the totals barely move, and nothing is skipped --- so unlike the gated form, there is not even a `skipped` line to misread.
Measured: emptying that tuple left the suite fully green while every coordinator-relayed record became certifiable.

It is easy to write because it reads as the DRY form, and easy to miss in review for the same reason: a hand-written list beside a constant looks like duplication, and the duplication is the point.
Name the members in the test, then assert the constant contains them:

```python
for kind in ("channel", "peer", "coordinator"):     # literal, not derived
    check(f"{kind} is excluded", classify(...) == EXCLUDED)
    check(f"{kind} is in NON_HUMAN_ORIGINS", kind in prod.NON_HUMAN_ORIGINS)
```

The first assertion tests the behaviour;
the second tests that production still carries the entry.
Neither can be deleted by editing the constant alone.

**Two mutation-testing hazards travel with this**, both of which make a survivor and a kill look alike.

A **malformed mutant** --- one that leaves the file unparseable --- produces no failures, because the suite never runs.
Counting `FAIL` lines then reports it as a survivor, and the natural response is to go write a test for a hole that does not exist.

**The exit status does not discriminate**, which is worth stating because it is the first remedy that comes to mind and it is the one this passage originally prescribed.
A suite that dies importing an unparseable module exits **1**, and so does a suite with a genuine failure --- so "treat anything outside `{0, 1}` as not applied" is a detector that cannot fire in the case it was written for.
It was wrong here for a full round, inside the section about detectors that cannot fire.

Key on the **pass count** instead, because that is the quantity a malformed mutant cannot produce:

| | exit | `FAIL` lines | passes |
|---|---|---|---|
| baseline | 0 | 0 | N |
| mutant killed | 1 | 1 or more | fewer than N |
| mutant **survives** | 0 | 0 | N |
| mutant **malformed** | 1 | 0 | none reported at all |

A survivor reproduces the baseline's pass count;
a malformed mutant reports no summary line, because the suite never reached one.
Record the baseline count before the run and require every mutant to reproduce it or fail --- anything else is "not applied", and should be re-applied rather than counted.

A **skip counted as a pass** hides a weakened run.
A case inert under some condition --- a permission test as root, a platform-specific path --- recorded via `check(name, True)` makes a suite that skipped it and a suite that ran it print the same total, so the difference between a full run and a partial one is invisible in the one number anybody reads.
Report skips in their own counter and exclude them from the pass count.

A **duplicated block counted as two passes** inflates the total in the opposite direction: a runner whose `check(name, condition)` keeps no registry of names re-runs a copy-pasted block's assertions a second time and reports a higher count, with nothing distinguishing that from genuine additional coverage.
`Morrison-Lab/ai-config#2725` measured this directly on `scripts/test_check_pr_fully_clean.py`: two checks each ran twice on `main`, inflating the reported total by exactly the duplicate's size, and it was caught only because a reviewer diffed two line ranges byte for byte while porting tests in a later PR --- not a check anyone runs by habit.
The pass count is routinely quoted in commit messages and reviews as evidence of coverage, which is exactly what makes a silently double-counted total worth naming as its own hazard alongside the two above.

**A GENUINE survivor then forks again, and only one branch of that fork is about the tests.**
The hazards above separate a real survivor from a mutant that never ran.
Once the survivor is real, it means either that the suite has a coverage hole, or that the mutated code is **redundant** --- something else in the same diff already handles the input the mutant should have broken.
Nothing in the run separates the two readings: the mutant applies, the baseline pass count reproduces, nothing fails.
Only the second is a finding about production code, and it is the one nothing prompts, because every other survivor in this section resolves by adding a test.

Reaching for a test is the worse default when the reading is redundancy.
It locks the redundant branch in behind an assertion, so the next reader treats it as load-bearing --- the shape [`dead-code-is-tech-debt`](../principles/dead-code-is-tech-debt.md) is about, arrived at through a step that felt like improving coverage.
The tell is having to construct contrived input to kill the mutant: where the only input reaching a branch is input nobody produces, the branch covers nothing.

So ask the discriminating question before writing the test --- does another change in this same diff already handle the input this mutant should have broken?
The situation that produces it is ordinary rather than exotic: two fixes landed in one round for one review finding, which is how a review round usually goes.

Measured 2026-09-21 on `scripts/check-hook-delivery.py` ([ai-config#3833](https://github.com/Morrison-Lab/ai-config/pull/3833)), where [`83bafbef`](https://github.com/Morrison-Lab/ai-config/commit/83bafbef) records the survivor and [`472408f8`](https://github.com/Morrison-Lab/ai-config/commit/472408f8) records what it was worth.
Both are pre-merge commits on that PR's branch, linked by SHA because a squash merge will leave neither reachable from `main`.
A review finding about a crash on a malformed records file drew a type filter that dropped every non-string `installPath` at read time, upstream of the `Path().resolve()` that consumed it.
Mutating the filter failed a test.
Widening the `except` around that `resolve()` past `OSError` survived, because the filter had already removed the input that would have reached it, so the narrow catch shipped with a comment stating which exceptions were unreachable and why.

**That comment was half wrong, and the reason is worth more than the rule it illustrates.**
`TypeError` really was unreachable.
`ValueError` was not: an embedded NUL raises it on POSIX and returns quietly on Windows, where the mutation run happened, and CI runs on Linux.
So the survivor was a true reading of an incomplete experiment, and the next round widened the catch back.
What the narrow catch would have let through, unexercised, is a crash in the environment the code actually runs in --- which no CI run ever observed, because that commit never stood as a head of its own.

The mutation experiment itself is uncommitted --- widening the catch and reverting it happened inside `83bafbef`'s own authoring, so its diff shows a catch narrow before and narrow after --- and is carried only by that commit's message: "A widened catch would have been a branch no input can take, which is what mutation testing reported when it survived".
An experiment nobody committed is not evidence anyone else can check, which is why both SHAs are cited directly rather than through the PR.

A survivor is therefore evidence about redundancy only across the conditions the run covered.
Before deleting, ask what the mutation run did not vary --- platform, locale, Python version, filesystem --- and whether the branch could be reachable there.
[`verify-the-right-artifact`](../workflow/verify-the-right-artifact.md)'s falsifying question is the tool for it: ask what would have to be true for "this branch is unreachable" to be FALSE, and whether the run you have could show you that.
A run on one platform cannot, which is decidable before the run rather than after it.

### The boundary with deliberate redundancy

Not every unkillable branch is redundant in this sense, and two places in this corpus say so about cases that look identical from the mutation run.

[`algorithmatize-checks`](../workflow/algorithmatize-checks.md)'s "tenth outcome" covers a property enforced at more than one site: each site's mutant survives because the other still enforces it, and the remedy there is to keep both and document the pair rather than to delete either.
[`simplify`](../../skills/simplify/SKILL.md) treats a duplicate constraint as belt-and-suspenders worth keeping.

So the question is what the sibling actually does to the input, and there are three answers rather than two.
A sibling that **removes** the input --- a filter upstream of the branch --- leaves that branch nothing to do, and it goes.
A sibling that **enforces the same property independently** is defence in depth, and both sites stay.
And a branch with **no sibling at all** is not redundant in any sense: its mutant survived because the suite lacks the input, which is the coverage hole this section's first reading names.

That third answer is the one most easily assumed away, because a branch can look like a duplicate of a neighbour without being one.
[`dead-code-is-tech-debt`](../principles/dead-code-is-tech-debt.md)'s worked example (ai-config#3707) is exactly that: a `transcript_path and` conjunct, structurally identical to inert siblings a few lines away in the same function, was read as inert by analogy with them.
Those siblings were inert because the statement above them guaranteed the operand truthy.
This one sat where nothing did, and dropping it would have turned `os.path.exists(None)`'s `TypeError` into a silent allow through the caller's blanket `except`.

That case states this section's limit more sharply than anything else here, in its own words:

> a clean mutation run over that suite could not have told the two cases apart --- it would have reported both as safe to remove, for opposite reasons.

Keep that counterfactual as a counterfactual.
No such run was ever made: the live conjunct was found by a same-file grep for the operand, and settled by measuring the guard with and without it against a `None` input.
That measurement is the remedy to copy, and it is neither a test for the inert pair nor a deletion of the live one.
So establish what makes a neighbour's branch dead before transferring the verdict, which is [`check-purpose-before-reusing`](../workflow/check-purpose-before-reusing.md)'s question asked about a diagnosis rather than about a template.

- **Do:** write the members as literals in the test, and assert separately that the constant contains them.
- **Do:** ask whether a sibling change in the same diff already covers a genuine survivor's input, before writing a test for it.
- **Do:** delete the redundant branch instead, but only where the sibling REMOVES the input rather than independently enforcing the same property.
- **Do:** name what the mutation run did not vary --- platform above all --- before reading a survivor as proof that a branch is unreachable.
- **Do:** establish that a neighbouring branch is dead for a reason that also applies here, before transferring the verdict to this one.
- **Do:** compare each mutation run's PASS count against the baseline's, and treat a run that reports no count at all as "mutant not applied".
- **Do:** count skips separately, so a weakened run and a full one differ in the totals.
- **Do:** have the check runner refuse a name it has already seen (`ai-config#2725`'s suggested fix), turning a silent duplicate into an immediate failure rather than an inflated count.
- **Don't:** discriminate on exit status --- a malformed mutant and a real failure both exit 1, so it cannot separate them.
- **Don't:** read every genuine survivor as a coverage hole --- that is the reading that adds code rather than removing it.
- **Don't:** construct contrived input to kill a mutant.
  Needing to is the evidence that the branch is redundant.
- **Don't:** write "unreachable" into a comment on the strength of one platform's run --- that is a survivor promoted to an assertion a later reader will trust instead of re-measuring.
- **Don't:** generate a test's cases from the value under test --- the DRY form is the defective one here.
- **Don't:** record a skip with `check(..., True)`; that is a pass asserting nothing.
- **Don't:** treat a rising pass count as evidence of rising coverage without a name registry (or an equivalent dedup check) backing it.

(Measured 2026-08-28 on [ai-config#2539](https://github.com/Morrison-Lab/ai-config/pull/2539), where it occurred **twice in one file** against two different constants, the second after the first had been fixed --- which is why it is written down rather than noted.
A third instance in the same suite iterated the flag list, so dropping the flag that marks harness-injected records stayed green.
The malformed-mutant hazard was hit in the same session while checking these very fixes.)

**Fourth occurrence, 2026-09-17 on [ai-config#3737](https://github.com/Morrison-Lab/ai-config/pull/3737) round 9, `hooks/test-warn-unmeasured-capability-claim.py`.**
Its surfaces case is exactly this shape:

```python
for tool in hook.MCP_POST_TOOLS:            # generates one case per entry
    fired, _ = run(mcp(REAL_2, tool=tool))
    check(f"`{tool}` is in scope", fired is True)
```

Verified by reproducing the suite (97 cases, all passing) and re-running it
against a copy of the sibling module with its shared `MCP_POST_TOOLS`
constant renamed, which forces the hook's `getattr(..., MCP_POST_TOOLS,
<fallback tuple>)` to fall through to its own hand-written fallback: the
suite still reports `All 97 cases passed`, because the fallback tuple
duplicates the same five members the generated loop already iterates.
This file's own remedy is already present for one member --- a by-name
check that `"mcp__github__discussion_comment_write" in hook.MCP_POST_TOOLS`
--- which pins that one entry against deletion but not the other seven, so
the class is only partly closed rather than absent.)

### A verdict script must not grep an interpreter's own echoed source

Some interpreters echo the source they were handed before executing it, so a
one-liner invocation and its own output share the same stdout stream.
`R -q -e '...'` is one: it prints the literal string that follows `-e` before
running it, and a verdict script that greps that combined stream for the
string it expects on success finds it every time, whether the mutation was
caught, survived, or never applied.
The check reports the same verdict regardless of outcome, and nothing about a
single run reveals this, because the expected string genuinely is present in
the output.

The general form: any check that greps an interpreter's own stdout for
literal text also present in the invocation itself is vacuous, and the fix
is structural rather than textual, the same shift this section's "DRY form"
passage above makes.
Put verdict logic in a script file the interpreter loads and runs, so nothing
echoes it, or have the interpreter write its verdict to a stream or file the
invocation itself never touches, and grep that instead.

- **Do:** write verdict logic to a file the interpreter executes, never a
  `-e`/`-c` inline string, when the interpreter echoes its invocation.
- **Do:** confirm a verdict check discriminates by deliberately breaking the
  code path it is meant to detect and watching the verdict change, before
  trusting a green run.
- **Don't:** grep a run's combined stdout for text that also appears in how
  the run was invoked; a match there proves nothing about what ran.

(Measured 2026-09-06 during mutation testing on `ucdavis/hac.sap#43`: a
verdict script invoked as `R -q -e '<verdict logic>'` reported the same
result for every mutation in the matrix, discovered only when a reviewer
inspected the harness's own raw output mid-run and found the discrepancy
came from the echoed invocation rather than from anything executed.)

### A test gated on a production constant loses coverage when that constant moves

Everything above concerns an assertion that cannot fail **today**.
This one asserts perfectly well today and stops running later, because its
**applicability** was derived from a production value rather than from the
property under test.

The shape is a guard around the case rather than inside it:

```python
ALLOWLISTED = set(prod.KNOWN_UNREGISTERED)   # sourced from the real constant

if ALLOWLISTED:
    check_every_entry_is_still_unregistered()
    check_no_entry_is_stale()
```

That is right while the constant has members, and the constant is usually one
declared to shrink --- an allowlist, a deprecation set, a known-failures list,
whose own comment says it should only ever get smaller.
So the coverage disappears **exactly when the feature is next edited**, since
emptying the constant is the edit everyone is working toward.

Two things separate this from the vacuous assertion above.
Its failure is in the **future** rather than at authoring time, so no
mutation, no negative control, and no failing-run evidence taken today can
show it --- every one of those checks passes, correctly, on a populated
constant.
And it degrades to a **skip** rather than to a false pass, which reads as
information rather than as a gap: a suite reporting `2 skipped` looks like it
is telling you something, and what it is telling you is that the code path is
now exercised by nothing.

Inject a synthetic value so the case always runs, and keep one case against
the real constant so the two questions stay separate:

```python
def test_allowlist_hygiene_synthetic():
    check_every_entry_is_still_unregistered({"fake-entry"})   # always runs

def test_allowlist_hygiene_live():
    check_every_entry_is_still_unregistered(prod.KNOWN_UNREGISTERED)
```

The synthetic case tests the **logic**, which does not depend on how many
entries production currently has.
The live case tests the **corpus**, and is allowed to be vacuous once the
constant empties, because that is the state it exists to confirm.

- **Do:** derive a test's applicability from the property under test, and feed
  the production constant in as data rather than as a gate.
- **Do:** ask, of any `if <constant>:` wrapping a test body, what the suite
  covers once that constant reaches its intended value.
- **Don't:** read a skip as coverage --- it reports that the case did not run,
  which is the same outcome as not having written it.
- **Don't:** treat a passing mutation test as clearing this; a populated
  constant makes every check today report correctly.

(Morrison-Lab/ai-config#1507, 2026-08-16: three allowlist-hygiene cases in
`scripts/test_check_hook_catalog.py` ran under `if ALLOWLISTED:`, sourcing
`ALLOWLISTED` from the script's real `KNOWN_UNREGISTERED`, whose own comment
says it "should only ever shrink".
A reviewer caught that emptying it --- the declared goal --- would silently
retire all three.
Tracked as
[#1519](https://github.com/Morrison-Lab/ai-config/issues/1519).)

### A sampling instrument's zero is a coverage statement unless the new arm's reach is reported

When a verification tool or change-time test
(such as a corpus-sampling parity diff or generator-based checker)
reports "0 regressions" or "0 widened, 0 narrowed",
confirm that the new code path or arm was actually **reached** during the run.

Four distinct mechanisms produce a false zero from a sampling instrument.
The first three below concern an arm the run never reached; the fourth,
covered after them, concerns a population the run had nothing left to
examine.

1. **Truncation before reaching the arm.**
   A generator that yields new cases after a truncation limit
   (such as an arm appended last in a generator subject to `--limit`)
   is cut off before any new cases execute.
2. **Strided sampling skipping the arm.**
   A sampling harness that selects every k-th item from a generated stream
   can skip a small, concentrated batch of newly added cases entirely.
3. **Earlier deciding branches.**
   An existing check that evaluates before the new mechanism
   (such as a prose verdict line preceding a structured payload)
   can resolve the case before control reaches the new branch.

In all three cases,
the resulting zero reports that the check did not run,
not that the code is correct.

- **Do:** report and assert the reach count
  (e.g., "reached N times out of M")
  for each arm of a generator or sampling instrument.
- **Do:** evaluate new generator arms unconditionally
  or append them after sampling limits and strides are applied,
  so no generated cases are skipped.
- **Don't:** read "0 differences" or "0 widened" as evidence of correctness
  when the execution count for the new branch was zero.

(Measured on PR [#2736](https://github.com/Morrison-Lab/ai-config/pull/2736):
`scripts/check-verdict-scan-parity.py` reported 0 widened across multiple review rounds
because the structured payload arm was placed at index 241,920 where `--limit` truncated it,
skipped by strided sampling,
and bypassed by prose verdict checks,
hiding 1 accepted widening and 5 fail-closed narrowings.)

**The fourth mechanism produces a zero that reads as the best possible
result rather than as a null one: the narrowing meant to fix the false
positive removes the population the sweep re-runs against.**

A false-positive claim is re-checked by re-running the same sweep over the
same corpus after tightening the guard, and reading a lower hit count as
progress.
When the tightening also narrows *which files are in scope* --- restricting
a guard to a directory, a file extension, or a role a corpus barely
contains --- the corpus supplying the sweep's population can shrink to
nothing in the same edit that was meant to shrink only the false positives.
The sweep then reports zero, and "0 false positives" reads identically
whether the denominator is 40 or 0.

- **Do:** report the population size (files or cases the sweep actually
  examined) beside the hit count, every time a false-positive rate is
  claimed --- "0/0" and "0/40" are different claims that look the same
  without it.
- **Do:** re-derive the trigger population from the corpus **after** a
  scope-narrowing edit, rather than reusing a count taken before it; the
  narrowing is exactly what can make the two differ.
- **Don't:** cite a lower or zero hit count as evidence a narrowing worked
  without confirming the sweep still had a population able to produce a hit.

(Measured 2026-09-04 on [ai-config#3281](https://github.com/Morrison-Lab/ai-config/pull/3281),
a hook proposed to flag a test reading its own package's source from disk.
An earlier claim of "fires on zero" in this repo's own corpus was 0 out of 0:
requiring a test directory left `ai-config` with no in-scope files, so any of
several narrowings could have been reverted and the sweep would still have
read zero.
A 137-repo, 1695-file sweep run afterward, over corpora the hook's scope
actually matched, is what the PR body cites instead, and it reports one true
positive rather than a population-free zero.
The hook itself never merged --- the PR was closed unmerged after four
review rounds, on the grounds that `R CMD check` already catches the class
deterministically, with the one true positive filed as its own issue
upstream --- but the population-zero incident is a property of that
review's own measurement, not of the hook's fate.)

### Mutate the fix, not only the test

The rule above says a regression test must be seen to fail.
The cheapest way to make that routine is mutation testing:
temporarily revert, delete, or corrupt the exact fix,
then run the new test and require it to fail for the intended reason.
Reading the test is not a substitute.
A vacuous test usually looks targeted,
because it was written from the same mental model that produced the fix.

Nine distinct mechanisms can make a test pass against the reverted fix:

- **Wrong entry point.**
  The test calls a helper directly,
  while the bug lives in the caller or parser path that feeds it.
- **Earlier guard.**
  The fixture is caught by a pre-existing check
  before it reaches the branch the new test claims to exercise.
- **Neighbouring mechanism.**
  Another rule strips or rewrites the fixture incidentally,
  so the assertion passes for the wrong reason.
- **Boundary fixture.**
  The fixture sits on a line or span boundary
  where existing syntax rules already make the changed behaviour irrelevant.
- **Coincident fixture.**
  The fixture's own values coincide with the implementation's,
  so the buggy path and the fixed path return the same answer on it.
  This is the mapping-and-ordering case:
  a lookup indexed by position
  and the same lookup indexed by name
  agree on every input whose order matches the table's,
  and the two paths differ on no other axis at all.
  It differs from **Boundary fixture** in that nothing about the input
  looks like an edge case ---
  it is an ordinary, representative value
  that happens to be degenerate for the one distinction under test.
  That is also why it survives a reading:
  a fixture chosen while thinking about the fix
  is the fixture likeliest to be in the implementation's own order,
  so writing the vacuous version is the default rather than the slip.
- **Wrong expectation.**
  The asserted behaviour contradicts the specification,
  so the test protects a bug rather than the fix.
- **Misleading label.**
  The test name or comment says one property is under test
  while the assertion checks another.
- **Rejected payload.**
  The sharpest form of the earlier-guard case:
  a parsing or validation layer in front of the code under test
  refuses the fixture outright, so nothing under test runs at all.
  It is likeliest when the defect is input-shaped,
  since the payload has to be malformed to reach the bug,
  and malformed is what the layer above rejects it for.
- **Mirrored misunderstanding.**
  The expectation was never checked against an authority outside the diff ---
  it was read off the implementation itself,
  or off the same false belief that produced the implementation,
  so the test and the code agree with each other and disagree with the tool.
  It differs from **Wrong expectation** in where the wrongness comes from:
  that entry's expectation contradicts the specification however it was arrived at,
  while this one's expectation was never derived from the specification at all.
  It differs from **Coincident fixture** too:
  there the fixture's *values* happen to make two paths agree;
  here the *belief* behind the assertion is shared with the belief behind the bug,
  on any fixture.
  That is what makes it survive an ordinary review pass:
  reading the test against the code confirms agreement,
  and agreement is what a check for "does the test match the intent" is looking for ---
  the two lines are consistent with each other and both wrong.
  It also defeats the mutation remedy this section is about to give,
  which is why it needs calling out separately:
  mutating the fix assumes a correct fix already exists to mutate away from,
  and here the wrong behaviour IS the only behaviour in place when the test is written,
  so there is nothing yet to revert.
  The test was measured against a manual, not mutated, to be caught.
  Reproduced on Morrison-Lab/ai-config#3175: a parser resolved `git push`'s
  target remote by checking `--repo` before the positional argument, and its
  test asserted `git push --repo upstream feat/estimand` targets `upstream`.
  `man git-push` states the opposite under `--repo=<repository>`: "This
  option is equivalent to the `<repository>` argument.
  If both are specified, the command-line argument takes precedence."
  Fixing the parser to match the manual broke the test, which is how the
  shared inversion surfaced --- not a mutation run, since no correct
  implementation existed yet for one to revert.

Those are test bugs,
not merely weak tests.
A suite with all nine can still be green,
and coverage can still report the lines as exercised.
The mutation remedy below answers whether the assertion depends on the fix
for eight of the nine;
**Mirrored misunderstanding** needs the fixture's expected value checked
against a source outside the diff instead, since there is no correct fix yet
to mutate away from.

A tenth failure mode lives at the SUITE level rather than in any one test.
When a fix is applied identically to two parallel code paths --- two transcript shapes, two harness formats, any pair of branches implementing one logical rule --- a single combined pass/fail total is not evidence about either path on its own.
A suite whose cases concentrate on one shape can report every case passing with the other shape's half of the fix fully reverted, simply because nothing in the suite ever exercises that shape's branch.
The total reads as coverage of "the fix" when it is coverage of one of its two copies.

- **Do:** mutate the exact fix and watch the new test fail before trusting it.
- **Do:** route the fixture through the real entry point
  and confirm it reaches the branch whose behaviour the test names.
- **Do:** make "the fixture arrived" an assertion in its own right ---
  a parse step's return value, a counter, a log line ---
  rather than a thing you satisfied yourself of once by reading the code.
- **Do:** give a mapping or ordering bug a fixture whose order differs
  from the implementation's,
  since the two paths agree on every fixture that shares it.
- **Do:** when a fix touches two parallel code paths, mutate (revert) each path's own copy separately and confirm a case fails for that specific reversion --- run the mutation once per path, not once for the suite.
- **Do:** for an expected value about a third-party tool's own behaviour,
  derive it from that tool's documentation or a fresh measurement,
  never from what the implementation under test already returns.
- **Don't:** read a single aggregate PASS total as having pinned every path a fix touches;
  a suite concentrated on one shape can stay green with the other shape's half of the fix reverted out entirely.
- **Don't:** accept a test because it mentions the helper that changed,
  or because a coverage report marks the line covered.
- **Don't:** trust a test label as evidence of what the assertion checks.
- **Don't:** read a green guard as one whose subject ran.
  A payload rejected upstream and a working fix are the same observable.
- **Don't:** read a representative fixture as a discriminating one ---
  representativeness is a claim about typical inputs,
  and a guard needs an input the two candidate behaviours disagree on.
- **Don't:** trust agreement between a test and its implementation as evidence either is right ---
  when both were written from the same mental model,
  agreement is exactly what a **Mirrored misunderstanding** produces.

See [`fact-check-code-logic.cases.md`](fact-check-code-logic.cases.md),
"Mutate the fix, not only the test --- a fixture ordered like the table".

### A test that legitimately passes both ways still has to say so

**Misleading label**, above, is a test whose name says one property is under test
while the assertion checks another.
This is the case that survives even a careful author: a test whose assertion
is exactly right, that genuinely and correctly passes against both the old
code and the new, and whose comment says nothing about that --- so its
placement, sitting next to a set of ordinary regression cases, implies a
property the test does not have.

A reader who assumes every case in a suite is a regression case (fails on the
old code, passes on the new) will not re-derive which ones are not, and two
different tests earn this label for two different reasons.
One guards against an over-correction: a narrower fix that only handles the
exact case a proof-of-concept exposed would pass this test, and a wrong fix
that reverts too far would fail it, so it discriminates between "fixed
correctly" and "fixed too narrowly" even though it cannot discriminate
"fixed" from "never broken."
The other is a genuine coincidence, the **Coincident fixture** mechanism
above, where a specific fixture happens to make two code paths agree.
Both are worth keeping.
Neither is a regression test, and the fix for both is the same: state in the
test's own comment which case it is, rather than letting silence imply the
default.

- **Do:** write, in the test's own comment, whether it is a regression case,
  an over-correction guard, or a documented coincidence --- three different
  claims, and a reader cannot tell which one a passing assertion is making.
- **Do:** verify a claimed over-correction guard the way the mutation
  section above verifies a regression test: describe the narrower, wrong fix
  it is meant to catch, and confirm that fix actually fails it.
- **Don't:** delete a test because it passes against both the old and the new
  code --- that is evidence it needs a comment, not evidence it needs
  removing; see the DELETION section below for what a green suite can and
  cannot tell you about redundancy.
- **Don't:** let a dual-passing test sit unlabeled next to regression cases in
  the same block; a reader triaging a failing suite will read it as one.

(Morrison-Lab/ai-config#3168, 2026-09-05: a proof-of-concept test for a
guard's attribution bypass was paired with a second case built from the same
inputs but a different result ordering.
The second case passed against the pre-fix hook too --- there, an earlier
result had already emptied the queue the second one reads, so it authorized
nothing by accident rather than by the fix's design --- and its own comment
says exactly that, rather than presenting it as a second regression case.)

### A misleading test label also licenses a DELETION, which is the direction with no mutation available

The **Misleading label** entry above treats a test name that says one property
is under test, while the assertion checks another, as a source of false
confidence in a fix.
It runs the other way too, and that direction is the dangerous one, because the
remedy the list prescribes cannot be applied to it.
Mutating the fix is what exposes a test that does not depend on it.
There is no fix to mutate when the change under consideration is *removing*
code, and a suite that stays green is the only evidence the suite itself
offers.
The substitute measurement is outside it: the first **Do** below, an input
inside one pattern's domain and outside the other's.

The shape is a clause you judge redundant because a neighbouring pattern
appears to subsume it.
That judgment is about two patterns' **domains**, which is a claim, and the
green suite gets read as having checked it.
It has not: a suite proves the clause is untested, never that it is unreachable.

The specific miss worth naming is a near-subsumption --- a neighbour that covers
the anchored form of a case and not the free one.
A pattern rejecting a value that *begins* with a marker does not reach the same
marker mid-string, so the two look interchangeable on every example anyone
wrote down and differ on the case nobody did.

The consequence is easy to under-rate because nothing crashes.
An over-broad rule and a deleted clause both still return a verdict, so the
regression shows up as a **change of reason** rather than a failure: an
assertion about text that was never read, in place of the assertion about text
that was.
A caller reading only the pass/fail bit sees no difference at all.

- **Do:** state the two patterns' domains and produce an input inside one and
  outside the other, before deleting either as redundant.
- **Do:** read the assertion body rather than the test name, when a test is
  what persuades you a clause is dead.
- **Do:** diff the *reason* a check reports, not only its pass/fail bit, after
  removing a branch that produced one.
- **Don't:** read a green suite as evidence that a clause is unreachable ---
  it is evidence the clause is untested, which is the argument for a test
  rather than for a deletion.
  The exception is a clause no admissible input can reach alone, which is dead
  rather than untested; see
  [`fixtures-are-not-evidence`](../workflow/fixtures-are-not-evidence.md#an-alternative-no-fixture-can-isolate-may-be-dead-not-merely-untested)
  for how to tell the two apart
  ([ai-config#2174](https://github.com/Morrison-Lab/ai-config/issues/2174)).
- **Don't:** trust an anchored pattern to cover the unanchored case;
  `^marker` and `marker` agree on every example that starts with the marker.

### A subsumption proof over raw text must account for every transformation

When deleting a structured extraction check or parser term on the grounds that
it is "provably redundant" with a raw substring or regex match over the unparsed
body,
account for every transformation between raw text and parsed values.
This extends the near-subsumption hazard in `### A misleading test label also licenses a DELETION`
above from matching domains within one string to representations across decoding
transformations.

Decoders and parsers
(such as `json.loads` resolving `\u0061` Unicode escapes,
URL decoders resolving `%20`,
HTML/XML entity unescaping,
or case/whitespace normalizations)
convert raw representations into values that do not appear byte-for-byte in the
unparsed text.
A structured equality check `payload.get("commit_sha") == head_sha`
matches an escaped JSON string `"commit_sha": "\u0061bc1234..."`,
while raw substring checks on `head_sha` in the unparsed body fail to find it.
Deleting the structured check causes escaped or encoded payloads to fail closed.

- **Do:** construct adversarial test fixtures with escapes, encodings,
  and entity references before concluding a parsed-value check is subsumed
  by raw text search.
- **Do:** test decoded/escaped representations against the full verification
  pipeline.
- **Don't:** treat raw text and decoded structured values as interchangeable
  in redundancy proofs.

(Measured on PR [#2736](https://github.com/Morrison-Lab/ai-config/pull/2736):
deleting a structured `commit_sha` check as "provably dead" made escaped JSON
review payloads fail closed as "no review posted" because raw substring
disjuncts could not see the escaped SHA.)

### A predicate a fix adds needs mutation in both directions, not just reversion

The mutation above proves the fix is needed, by reverting it and watching the
predicate never fire.
That is one direction.
A predicate that decides between two outcomes --- admit or exclude, keep or
blank --- can also fail by firing on **more** than it should, and reverting
the fix cannot exercise that side at all: removing the predicate makes it
fire on *nothing*, never on *too much*.

The near-miss is running the revert-mutation, watching the new test fail,
and reading that as "mutation-tested."
It is mutation-tested in one direction.
The revert answers "does this catch the case it was written for," not "does
this also spare the cases it wasn't."

Two mutations answer the two questions, and neither substitutes for the
other:

- **Revert (under-inclusive).**
  Delete or disable the fix.
  The predicate should now fail to protect what it protects, and the test
  that catches the original bug should fail.
- **Over-broaden (over-inclusive).**
  Widen the predicate's trigger condition --- loosen a marker list, drop a
  qualifying clause, relax a proximity check --- and confirm a case that
  should survive now gets wrongly caught.
  This needs its own fixture, built to sit in the specific gap the widened
  predicate opens, not a generic input the narrower, correct predicate was
  never going to catch either way.

Each mutation catches exactly one side, and "run both directions" is easy
to over-generalize into a claim about the wrong side --- the version this
section shipped with the first time, until review caught it:

```
                        revert (fires on nothing)   over-broaden (fires on everything)
positive fixture        should now FAIL             should still pass
(bad input -> caught)
negative control        still passes                should now FAIL
(benign -> not caught)
```

A positive fixture is blind to over-broadening: it already expects to be
caught, so widening the predicate cannot break it.
A negative control is blind to revert, the opposite way: with the
predicate gone, nothing is caught, so a benign case stays correctly
un-caught whether the control ever sat on the predicate's real boundary or
not --- a well-targeted control and an inert one look identical under
revert.
Only over-broadening can tell them apart.
A control asserting a property of the fixture rather than of the predicate
is the extreme case of inert: it proves nothing under either mutation,
because it never runs the code under test at all.
That reads as rigor --- the comment above it usually says exactly what
property it is isolating --- which is what makes it the harder of the two
gaps to catch by reading rather than by mutating.

The general shape is worth naming past this one paragraph: a quantifier
over a pair --- both, either, each of --- reads as symmetric and often is
not, and a sentence asserting it can be wrong in one direction while
sounding complete in both.
The table above cannot fail that way, because enumerating the cases forces
each one to be written down rather than assumed from the other.
[`metacognitive-monitoring`](../workflow/metacognitive-monitoring.md)'s
quantifier section covers checking one you already wrote against its
population; this is the authoring-side move --- reach for the enumeration
before the quantifier, for any claim over a pair whose two halves might
not behave the same way.

- **Do:** run both mutations --- revert, and over-broaden --- on every
  predicate a fix adds that decides between two outcomes.
- **Do:** count the failures as well: when you add one case for each of N
  changed places, the mutation of all N must fail exactly N cases.
  A shortfall names a case that tests nothing.
  Six patterns were fixed with six new controls, the reverting mutation failed
  five, and that five stood in the pull request's own table until a reviewer
  asked about the sixth ([ai-config#1901](https://github.com/Morrison-Lab/ai-config/issues/1901)).
- **Do:** build the over-broaden fixture to sit in the specific gap the
  wider predicate opens, since that is also the fixture a negative control
  needs to prove itself against.
- **Do:** confirm a negative control fails under the over-broaden mutation
  specifically, not only that the fixture contains what its comment
  claims.
- **Don't:** read "the revert-mutation failed" as mutation-tested; it is
  half of it.
- **Don't:** expect a negative control to fail under revert --- a benign
  case stays uncaught whether the predicate exists or not, so that
  direction cannot distinguish a real control from an inert one.
- **Don't:** trust a control whose assertion is about the fixture's
  contents rather than about what the predicate does with them.

(Morrison-Lab/ai-config#1862, 2026-08-21, two review rounds.
The PR added `is_non_review_notice()` to exclude bot workflow-status
notices from a review-item set.
Its precedence guard, meant to protect a genuine review from that
exclusion, used a 3-marker check while the admission gate it protected
used 6 --- a fallback self-review wide enough to be admitted was not wide
enough to be protected, and was silently excluded.
That is the over-inclusive direction of an exclusion predicate, and the
suite's own revert-mutation could not have found it: reverting the fix
removes the exclusion outright, it does not narrow the guard that is
supposed to spare genuine reviews from it.
The same round's "negative control" for the marker window substituted an
unrelated fixture rather than isolating the marker text; over-broadening
the marker list to absurd values still passed it, proving it was inert.
Both were reviewer findings.

Morrison-Lab/ai-config#1867: `blank_verdicts_citing_a_comment()` blanked a
not-clean verdict phrase whenever it sat near any comment permalink, with
no requirement that the surrounding text say the finding was resolved.
The suite held a "permalink, resolved" fixture and a "live finding, no
permalink" fixture --- never the combination, which is exactly what a live
finding re-raised with its own citation looks like.
A reviewer built that missing fixture and the phrase was wrongly blanked.)

(Measured 2026-08-21 on `Morrison-Lab/gha#576`, two more instances in
one review session.
A suite carried two cases meant to prove a check's fix.
Both passed with the fix reverted, because a different part of the
same new logic already made those specific inputs quiet --- the
Neighbouring-mechanism gap in "Mutate the fix, not only
the test" above.
The case that actually discriminated the fix was the opposite
polarity from what had been written: the suite held negative
controls, and what the fix needed was a positive fixture --- an input
that must be flagged and, under revert, was not.
See
[`algorithmatize-checks.md`](../workflow/algorithmatize-checks.md)'s
"When a mutation survives, the first hypothesis is that the mutation
was wrong" for the general form this instance is one of three of, all
on the same PR.)

(Measured 2026-09-09 on [ai-config#3346](https://github.com/Morrison-Lab/ai-config/pull/3346), an adversarial review of a fix already under review.
A KaTeX-error detector (`_katex_error` in `scripts/check-rendered-page.py`) had to read raw HTML rather than the shared `_visible_text` parser, because it needs a `class=` attribute the parser discards --- so it also lost that parser's `<code>`/`<pre>` exclusion, and a page merely quoting the checker's own error patterns inside a code block scored itself broken.
The fix (`_StripCode`, a narrow HTML parser stripping only `<code>`/`<pre>`) was mutation-tested in both directions named above: reverting the strip reddened the two code-quoting fixtures (revert, under-inclusive), and widening `_StripCode.DROP` to include `span` reddened the two genuine-error fixtures (over-broaden, over-inclusive) --- the second direction is exactly the one a revert-only mutation run cannot see, since a wider strip would have silenced a real KaTeX error the same way the pre-fix code silenced a real citation.
See [`check-purpose-before-reusing`](../workflow/check-purpose-before-reusing.md)'s "mirror failure" section for the sibling lesson from the same review: which of `_visible_text`'s other guarantees a detector forfeits when it opts out of the shared helper for one specific reason.)

### A default equal to the value you are distinguishing from makes the split a no-op

The mutations above assume the fix does *something* on the input that
motivated it.
A fix that splits one value into two --- a strict end and an extended end, a
recorded state and an assumed one --- can fail before any of that, by giving
the new value a default equal to the old one.
On every input that supplies the key, the two agree and the split is correct.
On every input that does not, the default restores exactly the value the split
was drawn to avoid, so the code is unchanged on precisely the inputs that
produced the finding.

Nothing about it reads as vacuous.
The diff adds a name, threads it through, and does change behaviour --- on the
inputs where the lookup hits.
A regression case reports the same, because a fixture written to exercise the
new name supplies the key by construction: you build it from the mechanism you
have just reasoned about, and that mechanism is the recorded-key path.

The check is one question asked of the lookup rather than of the fix: **what
does this return on the inputs the fix exists for?**
Where the answer is the default, the default is the specification, so carry
the distinction as its own field instead of inferring it from a value.
[`fail-fast`](../principles/fail-fast.md)'s "The third one arrives in the
repair" is the same collision in a hand-run check, where one read supplies a
chosen sentinel and the other a default;
this is the shipped-code form, with one read rather than two.

Measured 2026-09-14/15 on `hooks/no-unauthorized-merge.py`.
`_proc_subst_regions` split `real_end` from the extended `close_idx` so that
blanking would stop at a process substitution's real closer instead of running
to end of text, which had been erasing a trailing executor and turning a block
into an allow.
The line was `real_end = closes.get(open_idx, len(text))`, so for a candidate
whose closer was never recorded `real_end` *was* `len(text)` and the blanking
reached exactly as far as before.
Two routes reach that state on valid bash --- a `case` pattern's `)`, and the
paren scanner popping a closer on quote imbalance --- and a `bash -n` clean
command on each executed its hidden merge against a `gh` stub while the guard
allowed it, with the leading-executor twin of the same command blocking
throughout
([ai-config#3635](https://github.com/Morrison-Lab/ai-config/pull/3635)
pre-merge gate;
both are standing holes rather than regressions, present on `d7169012` and
every revision back to `dfa05a59`, and closed by `6449c317`).
The landed fix records `open_idx in closes` as a seventh tuple field and reads
that.

- **Do:** ask what a new lookup returns on the inputs the fix was written for,
  before writing a case for it.
- **Do:** carry the distinction as an explicit field when the alternative is a
  default that coincides with the other branch.
- **Don't:** read a threaded-through new name as a behaviour change --- a
  default equal to the old value is the old code with more variables in it.
- **Don't:** build the regression fixture only from the path you reasoned
  about; the untested path is the one whose key is missing.

### Three ways an assertion passes without ever seeing the value it names

The vacuous modes above concern an assertion evaluated against an empty or self-satisfying collection.
These three concern an assertion evaluated against a **non-empty** stream that is not the stream the test claims to be reading.
Each looks like ordinary, specific coverage --- a named value,
an anchored pattern, a real comparison ---
and each passes against deliberately broken code.

- **The harness merges the streams.**
  A runner that captures stdout and stderr into one buffer lets any log line,
  progress message,
  or warning satisfy an anchored grep meant for the program's *output*.
  The assertion is specific, the pattern is anchored,
  and the value it matched was written by the logger.
  Check what the harness captures before trusting any assertion over captured text,
  and assert against the stream you mean by capturing them separately.
- **Two values are emitted as one field.**
  When a formatter concatenates two variables with no separator,
  a test asserting on the combined field cannot distinguish them,
  so a defect that swaps, drops,
  or duplicates one of the two leaves the assertion intact.
  Assert on the parsed fields, or on a separator the format guarantees ---
  not on a substring of the joined line.
- **A subsequence match cannot see an appended item.**
  An `in_order`-style assertion checks that the named items appear in that relative order.
  Extra content between them, and extra content after the last of them,
  satisfies it by construction ---
  so a test written to pin an output's shape is blind to anything the code appends.
  Pair every ordering assertion with a length or exact-set assertion,
  or the ordering check is a lower bound and nothing more.

The general form: **name the stream, the field,
and the completeness the assertion actually constrains**,
and check that each is the one the test is about.
All three survive the "does it read as coverage" glance precisely because the assertion names a real,
specific value --- what is wrong is the haystack, not the needle.

- **Do:** state, for each assertion, which stream it reads,
  which field it isolates, and what it forbids the output from also containing.
- **Do:** pair an ordering assertion with an exact-set or length assertion,
  so it constrains more than a lower bound.
- **Don't:** trust an assertion over captured text without checking whether the harness captured one stream or two.
- **Don't:** read a specific, named,
  anchored expected value as evidence the assertion is discriminating ---
  specificity of the needle says nothing about the haystack.

(Measured 2026-09-02 Pacific on [ai-config#3023](https://github.com/Morrison-Lab/ai-config/pull/3023), whose own body records "Nine adversarial rounds,
34 findings", several rounds finding a real defect in the previous round's fix.
The three shapes above account for three of the four occasions on that PR where a suite passed against deliberately broken code.
The fourth --- asserting a value is PRESENT on the failure path without asserting it ABSENT on the success path ---
is the positive-fixture-without-negative-control case that "A predicate a fix adds needs mutation in both directions" above already covers,
and is recorded as a recurrence of that entry rather than written again here.)

### A test below the script runner never runs

CI here runs each test file as a script.
Its `if __name__ == "__main__":` block collects the tests that exist at that moment, so a test written below the block is skipped and the job stays green.
`pytest` imports the whole file first and runs them all, so a local `pytest` run hides the slip.
In [ai-config#7826](https://github.com/Morrison-Lab/ai-config/pull/7826) a file with 15 tests reported "12 passed" (2026-12-30).

`scripts/check-test-suites-covered.py` fails on a test below the block in `scripts/test_*.py` and `hooks/test-*.py` ([ai-config#7835](https://github.com/Morrison-Lab/ai-config/issues/7835)).

- **Do:** keep that block last in the file, and compare the count the script prints with the number of tests you wrote.
- **Don't:** append a new test at the end of the file without looking for the block.
