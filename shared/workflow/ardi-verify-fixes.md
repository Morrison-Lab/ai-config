# Verify a fix, its tests, and the prose around it

Split out of [`ardi.md`](ardi.md).
Read that fragment first: it states the ARDI loop and the pre-push checklist.

The rules here cover what a fix round still owes after the code changes:
tests that exercise the real path, mutation checks that ran,
symptoms that stop reproducing, and commands written into docs.

**An instruction's own suggested code is not exempt from the
project-conventions self-review in [`ardi.md`](ardi.md).**

See [`ardi.cases.md`](ardi.cases.md), "An instruction's own suggested code
breaking a project convention".

**When the code path under test has a staging or transform step between
input and output, a passing unit suite is not evidence it works ---
exercise the real path once.**

See [`ardi.cases.md`](ardi.cases.md),
"A staging step the unit fixtures could not reach".

**When new code branches on a third-party tool's behavior, read that tool's
own config or docs for the specific behavior --- don't infer it from what
the tool broadly does.**

**A regression test written alongside a fix can lock the bug in rather than
catch it --- assert the two paths that diverge, not the one you just
touched.**

**And when you mutation-test the fix (revert it, expect the test to fail),
confirm the test actually EXECUTED under the reverted state, not just that
its failure count stayed at zero.**
Identical before/after counts are not reassurance --- an identically-zero
`FAILED` line is what a test that never ran and a test that ran and passed
both print.
Check for `ERROR`/`SKIP` on the specific test in the reverted run before
reading a matching count as "the guard doesn't need this fix".
See [`ardi.cases.md`](ardi.cases.md), "A mutation test whose reverted run
never reached its assertion".

**A mutation that SURVIVES on a mechanism this branch authored is a missing
case, and the corpus gives you two ways to excuse it that do not apply
there.**
One says to read a survivor as a question about the mutation first --- it may
have been mis-aimed, changing a branch no case exercises.
The other says a survivor can mean a second gate still holds, so the
behaviour is defended twice and only mutating both together kills it.
Both are true, and both describe code that was already there.
Neither reaches the mechanism you wrote on this branch, because a mechanism
introduced to close a finding has no second gate behind it yet and no
pre-existing case aimed at it --- its mutation is aimed by construction, at
the one branch the finding is about.

The pull toward the two excuses is strongest exactly there.
A green suite over a fix you just reasoned through reads as confirmation, and
both excuses are phrased as diligence, so reaching for one feels like the
more careful reading rather than the more comfortable one.
The discriminator is ownership, and it is mechanical: ask whether the mutated
line is in the diff.
If it is, the survivor is a missing case until you have named which existing
case was supposed to kill it and shown why it could not.

Derive the missing case rather than recalling it.
A fix is made against inputs you measured at the time, and those are the ones
memory offers back --- which is how a case gets written that pins the
construction you happened to try instead of the one the mechanism turns on.
Run candidate inputs under both the mutated and the unmutated mechanism, keep
the ones whose verdicts differ, and let that set decide how many cases the fix
needs: two mechanisms fixing one finding need two cases, because either alone
leaves the other's mutation alive.

- **Do:** check whether the mutated line is in your own diff before reading a
  survivor as mis-aimed or as doubly defended.
- **Do:** derive the pinning case by running candidates under both states and
  keeping the ones that differ.
- **Don't:** accept a green suite over a mechanism whose mutation survived,
  on the strength of having reasoned the fix through.
- **Don't:** assume one case covers a finding fixed by two mechanisms --- run
  a mutation per mechanism and count the kills.

Making and running the mutations is mechanical, so in ai-config run the script
instead of editing the file by hand
([ai-config#3941](https://github.com/Morrison-Lab/ai-config/issues/3941)):

```bash
python3 scripts/mutate-changed-lines.py --base origin/main [FILE ...]
```

It mutates the lines your branch changed in `hooks/` and `scripts/`, runs each file's own suite
on a temporary copy, and names each survivor with its line.
It discards a mutant that changes nothing, and it counts nothing for a suite
that already fails or that never loads the file.
A survivor is a missing case, a redundant guard, or a mutant that behaves the same as the original.
The script cannot tell those apart, so name which one each is.

- **Do:** report the counts it prints, attempted beside killed.
- **Do:** raise `--max` and rerun when it prints "not run (raise --max)".
- **Don't:** write "all killed" over zero attempts, or read exit code 2 as a pass.

Elsewhere, or for a change the script does not make, mutate by hand:
confirm that each mutation changed the file before reading its verdict.

**A systematic audit done by skimming is worse than the one-at-a-time
version it replaces.**

**Adding an explanation supersedes whatever the file already said about the
same thing, so re-read the older passage --- your own diff is the likeliest
source of a contradiction nobody flags.**

**The same rule applies within a single diff, and there nothing prompts the
check at all.**

**And when the explanation you add is a *mechanism* claim, test the class it
distinguishes, not just the sample in front of you.**

See [`ardi.cases.md`](ardi.cases.md),
"A mechanism claim whose population held no true positive".

**A symptom that stops reproducing is a fix having landed, until you have
checked otherwise --- reaching for nondeterminism is the attractive wrong
answer.**

- **Do:** look for a merged fix, and date it, before attributing a vanished
  symptom to anything.
- **Do:** report the before/after with its timestamps, so the negative
  control is visible rather than asserted.
- **Don't:** explain a symptom's disappearance as nondeterminism on the
  strength of one clean run.
- **Don't:** carry such a claim into an issue or a decision doc, where it
  argues against the very fix that produced the silence.

**The mirror runs the other way, and it is the one that discards a good fix: a
symptom that KEEPS reproducing after a fix landed is not evidence the fix
failed.**

The bullet above governs a symptom that vanished, where the attractive wrong
answer is nondeterminism.
Here the symptom is still there, and the attractive wrong answer is that the
diagnosis was wrong --- which sends you back to re-litigate a fix that is
working, and leaves the real remaining cause unread.

The mechanism is ordinary and worth naming, because it makes the persistence
expected rather than surprising.
A failure can have causes in series, and only the first one is observable while
it stands.
Removing it does not change the outcome; it changes which cause produces the
outcome.
So the job's colour is the same before and after, and the outcome is the one
thing everybody checks.

**The discriminator is the error, not the outcome.**
Both runs failed, so comparing conclusions establishes nothing.
Comparing the error text is decidable in one read, and a changed error means
the first cause is gone and a second was behind it.
Where the fix is upstream, pin the comparison to the dependency version each
run actually resolved, since a run predating the fix is not evidence about it
--- [`dont-reinvent-wheel`](../principles/dont-reinvent-wheel.md)'s "mirror
direction" section owns that lookup.

Note the asymmetry that makes this worth a rule.
Reading the new error costs one glance and usually names its own remedy.
Re-litigating the first fix costs a round, and it argues for reverting
something correct --- the same shape the bullet above warns about, where a
claim ends up arguing against the fix that produced the change.

- **Do:** diff the error text across the fix, not the pass/fail outcome, before
  concluding anything about whether the fix worked.
- **Do:** resolve which dependency version each run used, when the fix landed
  upstream, so a pre-fix run is not read as evidence against it.
- **Do:** report a changed error as a second cause found, and file it, rather
  than as the first fix having failed.
- **Don't:** re-open a landed fix because the symptom persists --- that is a
  claim about the outcome, and the outcome is what a serial second cause
  preserves.
- **Don't:** read the earlier bullet as covering this; it fires on a symptom
  that stopped, and this one fires on a symptom that did not.

See [`ardi.cases.md`](ardi.cases.md),
"A trust-gate fix that revealed a tool-name mismatch behind it".

**A third cell: a symptom that stops reproducing AFTER you applied a remedy is not evidence the remedy worked.**

The two bullets above cover the case where you changed nothing and the symptom vanished, and the case where you changed something and the symptom stayed.
This is the remaining one, and it is the only one of the three that ends in a green check --- which is why it is the one that gets reported.

A pass following your change is consistent with the change having fixed it.
It is equally consistent with an intermittent failure that did not fire this time, with something else having moved in the base, and with the failing condition never being reached on this run.
Applying a plausible remedy and observing success is not a controlled test, because no run of the unchanged head exists to compare against.
[`review-run-failures`](review-run-failures.md) states the complementary half, and its wording is the discriminator: a retry is a genuine negative control "because nothing changed between the two runs".
Change something and you have spent that control.

Three things make this harder to catch than either neighbour.

**The remedy is usually correct to apply.**
Porting a fix that already exists on `main` is what [`sync-with-main`](sync-with-main.md) asks for, so nothing about the action is a mistake.
The causal claim then inherits the action's correctness and is never examined on its own, which is the near-miss: right action, unchecked story, and no moment at which the two come apart.

**Green terminates inquiry.**
A red check invites investigation and a green one closes the question, so the wrong story survives in exactly the place least likely to be revisited.

**The refuting datum is usually free.**
A timeout failure carries its own duration, which is in the job metadata whether or not anyone reads it.

The test is one question, asked before the claim is written: **name the observation that would differ if your change were the cause, and go and look for it.**
For a raised timeout that is a duration falling between the old limit and the new one, so a passing run that finishes inside the OLD limit never reached the raise.
For a widened pattern it is an input matching the new alternative and not the old.
For an added dependency it is the code path that requires it.
Where the passing run does not show that observation, you have a green check and no evidence, and the honest report says the check passed rather than that your change fixed it.

- **Do:** name what the passing run would have to show if your change were the cause, and read that field before reporting causation.
- **Do:** report the pass as "the check passed" until that observation is in hand, and say separately that the remedy is worth keeping on its own merits.
- **Do:** compare a timeout's passing duration against the OLD limit --- a run finishing inside it proves the raise was never exercised.
- **Don't:** read a correctly-applied remedy as licensing the claim that it worked;
  the action being right is what carries the claim past review unexamined.
- **Don't:** treat a single pass as a controlled test --- changing something is precisely what removes the negative control a bare retry would have given.

See [`ardi.cases.md`](ardi.cases.md), "A green check credited to a timeout raise that never ran".

**Verify a command, path, or flag *you* write into a doc, with the same rigor
[`address-every-comment-verify-findings`](address-every-comment-verify-findings.md) demands for one a reviewer
suggests.**

- **Do:** confirm every literal you invent against the tool's own source or
  help output before it lands in a doc.
- **Do:** cite the file or command you checked, so the claim stays falsifiable.
- **Don't:** infer a subcommand from a family that has its siblings
  (`gh label list`/`create`/`edit` does not imply `gh label view`).
- **Don't:** treat a literal as exempt because the prose around it is
  well-sourced --- the literal is the part a reader executes.

**Run that check over your own fix, too --- the remedy for an unverified
literal is where the next unverified literal goes.**

- **Do:** re-run the rule you are applying against the text of your own fix,
  before committing it.
- **Do:** say in the thread when a fix's own draft tripped the same rule,
  since that is the only place the near-miss is visible.
- **Don't:** treat the effort of writing a correction as evidence the
  correction is verified.

**The same rule reaches past a literal, to the defect CLASS a code fix just
closed.**

**A consolidation commit is the highest-risk host for it, and the likeliest to
be trusted.**

- **Do:** ask whether the fix's own new code instantiates the class it closed,
  before committing it.
- **Do:** treat a commit that consolidates one duplicated concept as owing a
  check that it forked none, since its framing argues the other way.
- **Do:** compose an existing shared anchor or helper into a new site rather
  than hand-rolling an equivalent, so the site inherits later fixes too.
- **Don't:** read a diff that removes a duplicate as evidence that it added
  none.
- **Don't:** treat the next round's finding at a new address as a fresh gap
  without first checking whether your own previous fix created that address.

**When regenerating a generated tree makes it most of the diff, say so in the
PR body --- otherwise a reviewer reads it as pollution and blocks.**

- **Do:** grep a file for a generated-by header before editing it, and change
  the source instead.
- **Do:** state in the PR body how many of the changed files are generated,
  and name the hand-written ones.
- **Don't:** revert generated output because a reviewer calls it noise ---
  check first whether the sync check requires it.
- **Don't:** assume a reviewer sees the source files; on a large diff they
  frequently do not.

See [`ardi.cases.md`](ardi.cases.md), "Editing generated output, then being read
as pollution once regenerated".

**Run the whole test suite before pushing, not the files you predict the
change touches --- and check that the ones you ran were not silently
skipped.**

**Matching the tool's VERSION is not matching its ENVIRONMENT, and when the
tool GENERATES a file you are about to commit, the gap ships.**

**Read the generator's own diagnostics first**, because a good one says so
outright and names the cause.

**The file list is the backstop**, for a generator that degrades with no
diagnostic, or one whose diagnostics scroll past in a long run.

- **Do:** read the generator's own warnings before its output --- roxygen2
  names the missing package and the tag that needed it.
- **Do:** compare your generator's changed-file list against the CI log's, and
  treat any extra file as an environment mismatch until explained.
- **Do:** install the optional/dev dependency set as well as the tool, when a
  generator loads the package to do its work.
- **Don't:** read "I installed the same version CI installs" as having matched
  CI --- version is one input to the output, and rarely the one that differs.
- **Don't:** commit generated output whose diff is wider than the job you are
  trying to satisfy reported.

See [`ardi.cases.md`](ardi.cases.md), "A generator's environment, not its
version, changed the committed artifact".

- **Do:** run the full suite before pushing, and state the tests/failed/
  skipped triple rather than "tests pass".
- **Do:** set the flags that un-gate conditional skips, and re-run if the
  skip count is non-trivial.
- **Don't:** scope a local run to the files you edited --- the test asserting
  the old behaviour is usually somewhere else.
- **Don't:** read a green subset as a green suite, or a skip as a pass.

**Running a script is not running its tests, and an "advisory" check can have a
hard-gating twin.**

- **Do:** run every check the CI job runs, its test files included, before
  pushing.
- **Do:** grep the job definition for other steps touching the same property
  before saying anything about whether it gates.
- **Don't:** substitute a production script's exit code for its test file.
- **Don't:** infer a job's behaviour from one step's label --- "(advisory)"
  describes that step, not the job.

**A third failure mode of the whole-suite rule above: the suite holds no case
that could have failed.**

- **Do:** construct the input class the change is supposed to handle and diff
  its behaviour against the pre-change code, before calling a guard verified.
- **Do:** name which cases could have exercised the defect class, rather than
  quoting a suite total --- the total is a fact about the suite, not the diff.
- **Don't:** offer a pre-existing suite's green as verification of a change it
  holds no case for; those cases predate the defect and cannot speak to it.
- **Don't:** read the tests/failed/skipped triple above as covering this --- it
  makes the report more precise without making it any more relevant.

**A fourth failure mode: the case exists, and which branch it reaches is
decided by the host.**

- **Do:** name in the test which host-derived value selects which branch, and
  add a case that pins each branch regardless of that value.
- **Do:** run a host-dependent suite in both environments before believing its
  coverage, and say which branch each run took.
- **Don't:** read green in CI as covering a branch whose selection depends on
  an input CI happens to supply one way.
- **Don't:** reach for the skip count here --- nothing is skipped, so that
  component is identical on both machines even when the failed counts diverge.

See [`ardi.cases.md`](ardi.cases.md), "A suite whose branch coverage varies by
host".
