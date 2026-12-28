Never spend LLM reasoning on a check a deterministic algorithm can decide.
Whenever a verification, measurement, or classification step is decidable by
computation over data that is available (or cheaply instrumentable), build or
run the instrument and let the model consume its verdicts --- reserve model
judgment for the genuinely semantic remainder.

Extended rationale --- the mechanism, evidence, and argument behind
each rule below --- lives in
[`algorithmatize-checks.rationale.md`](algorithmatize-checks.rationale.md),
moved out of the auto-loaded context.
Each rule here keeps its statement and its Do/Don't pair;
read the companion when the reasoning or the evidence is the question.

Worked-example case records for the rules below live in
[`algorithmatize-checks.cases.md`](algorithmatize-checks.cases.md), moved out of the auto-loaded context.

## The procedure

1. **Name the property being checked.** If it has (or can be given) a precise
   definition over available data --- a threshold, an invariant, an expected
   state at a time, a comparison against a reference --- it is algorithmatizable.
2. **Check the data already exists** (a log, a transcript, an API field, a
   debug dump). If not, ask whether the system can be cheaply instrumented to
   emit it --- adding a machine-readable dump of internal state is usually a
   small, safe, render-only change, and it pays off on every future check.
3. **Write the instrument once, as a tool** (a script in the repo, a CI step),
   not as an inline throwaway --- the second use is where the payoff is.
   Thresholds come from the system's own constants, not magic numbers.
4. **Wire it to where the change happens** (CI on every PR, a pre-push check)
   so the check runs without anyone --- human or model --- remembering to run it.
5. **Let the model consume verdicts, not raw data.** The LLM's role shrinks to
   the semantic residue: is this legible, is the intent right, does the prose
   match --- plus deciding what new instruments are worth building.

## Tells that a check you're doing manually should be an instrument

- You (or a reviewer) re-derive the same numbers by hand on more than one
  occasion --- spacing, speeds, timings, counts, deltas.
- A review checklist item has words like "within", "never exceeds", "stays
  constant", "by tick/step/line N", "matches the reference".
- You compare two versions of an artifact and classify the differences by
  reading both --- when a metric computed on each side would classify most of
  them mechanically.
- A defect was caught by eye that a threshold over dumped state would have
  caught earlier and every time thereafter.
- You are about to write "the only X this could affect is Y" --- see the next
  section, which is that tell in its most reportable form.

## A holding-constant measurement is a regression test

When the instrument's purpose is to measure a real corpus property,
re-run it on that real corpus every round
and treat an unexpected movement as a defect until explained.

- **Do:** re-run a measuring instrument on real input after every change,
  and treat movement in a supposed constant as a regression until explained.
- **Do:** when spec-correct behaviour worsens the real measurement,
  surface the ambiguity
  and protect against reintroducing the harmful interpretation.
- **Don't:** rely on fixture tests alone
  for an instrument whose output is a corpus-level count.
- **Don't:** apply a spec verbatim
  after the instrument shows it dropped real content.

## A metric that cannot discriminate over its whole range may be sharp over part of it

The section above assumes the measurement separates a healthy state from a
regressed one, and asks what to do when the number moves.

**The aggregate is the counter-intuitive half.**

- **Do:** ask which window, phase, or aggregate carries the signal before
  concluding a metric is unusable.
- **Do:** gate the aggregate when samples overlap, with a looser per-sample
  bound as a backstop.
- **Do:** state which range the gate deliberately leaves unwatched, and why.
- **Don't:** read "no bound works over the range I measured" as "no bound
  works".
- **Don't:** loosen a bound until it cannot fail, or delete the assertion, as
  the first response to a metric that does not discriminate.
- **Don't:** treat a window inherited from an existing test as the metric's
  natural range.

## A threshold pinned to a current measurement needs its rate of change checked, not just its level

The section above is about a metric that will not discriminate anywhere.

- **Do:** before setting a threshold relative to a current measurement,
  measure that quantity's rate of change and compare it against the
  interval the check must survive between reads.
- **Do:** replace an unworkable ratchet with a round policy line carrying
  stated runway, rather than a tighter one.
- **Don't:** read a ratchet passing at the moment it is written as evidence
  the reference point it is pinned to is stable.
- **Don't:** treat a check that goes red on an untouched file as flaky ---
  read it as the reference point having moved faster than the margin.

## Never predict which case will fail; enumerate the class

The rule so far concerns checks you *perform*.

**A guess in a report is worse than reporting nothing**, which is why this is
worth a section of its own rather than a bullet.

- **Do:** enumerate with a command, and report what it examined.
- **Do:** say a check could not run, and name the class it would have covered.
- **Don't:** substitute "the only one that could fail is X" for running the
  check.
- **Don't:** let a supported claim about a category carry an unsupported one
  about a member.

## Validate an instrument against real inputs

Moved to [`validate-instruments.md`](validate-instruments.md) (ai-config#6821), which holds:

- [Test the instrument against the incident that prompted it, verbatim](validate-instruments.md#test-the-instrument-against-the-incident-that-prompted-it-verbatim)
- [A negative control must enter at the real input](validate-instruments.md#a-negative-control-must-enter-at-the-real-input)
- [A baseline verdict is a detection only when the disputed construct alone produces it](validate-instruments.md#a-baseline-verdict-is-a-detection-only-when-the-disputed-construct-alone-produces-it)
- [A checker that returns the same verdict on the broken tree is not evidence the fix worked](validate-instruments.md#a-checker-that-returns-the-same-verdict-on-the-broken-tree-is-not-evidence-the-fix-worked)
- [A control that borrows its near-copy from content the test does not own](validate-instruments.md#a-control-that-borrows-its-near-copy-from-content-the-test-does-not-own)

## Mutation-test an instrument, and read each outcome

Moved to [`mutation-testing.md`](mutation-testing.md) (ai-config#6821), which holds:

- [Confirm a mutation reached the file by its CONTENT, and never by `git diff`](mutation-testing.md#confirm-a-mutation-reached-the-file-by-its-content-and-never-by-git-diff)
- [A surviving mutation is a question before it is a coverage gap](mutation-testing.md#a-surviving-mutation-is-a-question-before-it-is-a-coverage-gap)
- [An attribution claim in a guide-for-future-edits comment is settled by mutation, not by re-reading it](mutation-testing.md#an-attribution-claim-in-a-guide-for-future-edits-comment-is-settled-by-mutation-not-by-re-reading-it)
- [A review flagging an overclaimed check is a prompt to build it, not to soften the claim](mutation-testing.md#a-review-flagging-an-overclaimed-check-is-a-prompt-to-build-it-not-to-soften-the-claim)

## Widening an instrument invalidates every figure it produced, not only the one that exposed it

The negative-control rules in [`validate-instruments.md`](validate-instruments.md) end where the control finally catches something.

**Two independent methods agreeing is not corroboration when both are narrow
in the same way.**

**A second, independent error hides in the same figure: summing two
quantities and labelling the total as one of them.**

**The remedy is already corpus doctrine and was simply not applied.**

**This is not mechanizable as a general hook, and saying so is the honest
answer.**
The artifact a check would read is the published figure, and the property it
cannot decide is whether that figure's population is the one the surrounding
claim is about --- which is semantic, per "Limits" below and
"Name the slice you examined" after it.

- **Do:** re-derive every figure a detector produced when you widen it, in the
  same pass, before publishing any of them.
- **Do:** paste the deriving command beside each published count.
- **Do:** report a total as its parts when it sums distinct populations.
- **Don't:** re-derive only the figure whose mismatch exposed the gap --- that
  is the near-miss, and it feels like a complete correction because an
  assertion now passes.
- **Don't:** read two methods agreeing as confirmation without asking whether
  either could have failed differently.
- **Don't:** treat a figure already copied into a PR body, a changelog, or a
  shipped file as out of scope; those are the copies a reviewer will read.

**"Stale" here means the earlier reading has been retired, which holds only
while one instrument has a before and an after.**

## Publishing a command is not enough; it has to be the command you ran

The section above closes on "publish the command", and that rule is right.

- **Do:** paste the command you actually ran, verbatim, rather than a tidied
  restatement of it.
- **Do:** diff a prescribed command against your own verification command
  before pushing, and treat any difference as the prose being wrong.
- **Don't:** simplify a published command for readability without re-running
  the simplified form and confirming it still gives the same answer.
- **Don't:** read "I published a command" as discharging the rule above; that
  rule is discharged by publishing *that* command.

**A formatter you run yourself is a second way the shipped command can differ
from the tested one, and a command in provenance position is a stronger claim
than the bullets above cover.**
Those bullets name a manual restatement: you ran one command and typed a
tidier one.
Two measured instances in one session show a mechanism none of them names,
and a failure shape worse than an ordinary broken example.

The mechanism is a reflow or lint pass that runs *after* verification, as a
routine part of the same commit, and rewrites the shipped text without
rewriting its meaning by any measure the pass itself applies.
A shell line continuation --- backslash, then newline --- is one command to a
human and to the shell that ran it.
A prose reformatter has no shell semantics, so a pass built to join short
lines turns `\` + newline into `\` + space: a whitespace-only edit to the
reformatter, and a corrupted argument to the shell.
The command that was genuinely run and the command that shipped are then two
different artifacts, and having run the first certifies nothing about the
second.

The failure shape is a command sitting in provenance position ---
"read from `<command>`", "found via `<command>`" --- which is not only a
recipe but a claim that the command was run and produced the cited result.
A command that cannot run falsifies that claim outright, independent of
whether the underlying finding is otherwise true.
An ordinary broken example is merely useless; a broken provenance command is
a false statement about how a conclusion was reached.

- **Do:** run the command in the exact form that will ship --- after any
  formatter, linter, or `--write` pass the commit also runs has touched the
  file --- rather than the form you tested before it.
- **Do:** treat a command in provenance or citation position as a claim that
  it was run and produced the stated result, and confirm it can run before
  publishing it in that position.
- **Don't:** trust that a formatter preserves a command's meaning because it
  only touches whitespace; a whitespace-only edit to prose can still change
  what a shell parses out of the result.
- **Don't:** treat one passing run of a prescribed command as covering every
  later pass (a reflow, a lint `--write`, a squash) the file goes through
  before it ships.

See [`algorithmatize-checks.cases.md`](algorithmatize-checks.cases.md),
"Publishing a command is not enough; it has to be the command you ran".

## An instrument's own exit code is not the gate; find what CI actually runs

The two sections above govern the command you publish.
This one governs the command you *believe*, and it is the cheaper mistake to
make because running the right script feels like having checked.

A repo can ship a checker that reports a finding and still exits `0`, because
it was designed to advise rather than block.
Separately, a **test** can pin the same property as a hard fact, and CI can run
that test.
Reading the script's exit code then answers "does the script complain?" when
the question you are actually asking is "does CI pass?" --- and the two answers
differ precisely when the property is one somebody cared enough to pin.

The failure direction is the bad one.
The script exits `0`, the local check looks green, and the gate is discovered
by a red PR rather than by the pre-push sweep that was supposed to prevent it.
Nothing in the script's output hints that a second consumer exists.

So resolve the question against the workflow rather than against the tool:
read the job's step list and run **what it runs**, tests included, instead of
picking the script whose name matches the property.

- **Do:** enumerate the CI job's steps and run that set, rather than the one
  script that seems to cover the check.
- **Do:** treat an advisory script and a test pinning the same property as two
  different instruments with two different verdicts.
- **Don't:** read a `0` from a purpose-built checker as "CI will pass" --- it
  reports only that *that* script is satisfied.
- **Don't:** conclude a threshold is advisory from the exit code of the script
  that measures it.

(Measured 2026-08-19 on ai-config.
`scripts/check-memory-file-size.py` exited `0` while printing that
`memories/github-actions.md` was over its 1200-line threshold, so the crossing
was reported here as advisory and pushed.
`validate` went red on both parallel runs: `scripts/test_check_memory_file_size.py`
carries `# The real corpus must stay under the shipped default, or the check
ships red` and asserts it directly, and `validate.yml` runs that test.
The whole local `validate` job was then run before the fixing push, which is
what this section is asking for.)

**Second occurrence, 2026-08-31, and this one consulted no exit code at all.**
The Do lines above already prescribe the remedy, so nothing here is new advice.
What is new is the **tell**, because the section states its cause as an exit
code, and a verification that read no exit code matches none of that wording.

The cause is a **name**.
A CI job and its best-known step routinely share one, so running that step
feels like running the job, and the enumeration the first Do line asks for
never presents itself as owed.
`Morrison-Lab/gha`'s `lint-markdown` is a composite action, and its
`action.yml` runs four checkers: `run_markdownlint.mjs`,
`check_code_block_length.mjs`, `check_list_item_splices.mjs`, and
`check_table_splits.mjs`.
Only the first is the tool the job is named after.

Everything else about the verification was right, which is why it is worth an
entry rather than a note about carelessness.
`markdownlint-cli2` was run at the version `lint-markdown/package.json` pins,
rather than at whatever `npx` resolves, which is that repo's own written
instruction and the step a local run usually skips.
It reported clean, and it was clean.
The job was not.
`check_list_item_splices.mjs` flagged three list items spliced onto a previous
item's continuation line with no blank line between them, which markdownlint
has no rule for and so cannot see however correctly it is invoked.

**Enumerating from the workflow is not enough, because the steps sit one layer
further down.**
A workflow's step list stops at `uses: ./lint-markdown`, so reading it returns
a single step and reads as a complete enumeration.
Open the composite instead:

```bash
grep -nE '^ +(run|uses):' <repo>/<capability>/action.yml
```

That form covers a composite whose steps run commands directly.
A composite step that is itself a `uses:` needs following one layer further,
per [`fact-check-prose`](../writing/fact-check-prose.md)'s rule that a
documented command should say which case it covers.

This is [`derive-dont-enumerate`](derive-dont-enumerate.md)'s "A helper's call
sites are a subset of the effect's sites" met from the caller's side.
There the helper's name under-counts where an effect happens.
Here the helper's name under-counts what a single call performs.
Both times the list that comes to hand is short, genuine, and plausible.

- **Do:** open the composite's `action.yml` and run every checker it names,
  whenever a job wraps a composite rather than invoking one tool.
- **Do:** read a shared name between a job and a tool as a reason to
  enumerate, rather than as evidence the two are the same thing.
- **Don't:** report a job clean from the one step whose name you already knew.
- **Don't:** treat a correctly pinned, correctly run, genuinely clean tool as
  covering the job that wraps it.

(Measured 2026-08-31 on
[gha#781](https://github.com/Morrison-Lab/gha/pull/781), squash-merged as
`a0e0342`.
The four checkers are derived from `lint-markdown/action.yml` at that commit
by the `grep` above.
The fix for the missed step is `298e184` on the PR branch, whose message names
the three spliced items.
`check_list_item_splices.mjs` exists because markdownlint carries no such rule,
per its own header comment citing gha#324.)

## Read a new gate's first real run before calling it finished

[ai-config#3548](https://github.com/Morrison-Lab/ai-config/pull/3548) added a gate to `validate.yml` that passed its tests and three reviews.
The log of its first CI run said `baseline: tip of origin/main (no merge base within 50 commits)`, which is the path that turns the gate off ([ai-config#3569](https://github.com/Morrison-Lab/ai-config/issues/3569)).
`actions/checkout` had cloned one commit, so the gate would have reported on every run and never failed one.
Every reviewer had read the code, and the code was correct.

- **Do:** read the new step's own output in its first real run, and quote the line that shows it took the enforcing path.
- **Do:** make a gate that falls back, skips or examines nothing say so in a `::warning::`, not only in the log.
- **Don't:** count passing tests, a clean review or a green step as proof that the gate can fail in CI.

## Compare two lists in both directions

`check-hook-catalog.py` compares the hook table in `README.md` with `hooks.json`.
An edit once gave a table row a shape that the row pattern could not read, so the row left the list of parsed rows ([ai-config#1808](https://github.com/Morrison-Lab/ai-config/issues/1808)).
A check that went through only the parsed rows would have passed, because the bad row was no longer there to compare.
This one also goes through the registered hooks, so it failed with "registered but has no README row".

- **Do:** go through each side in turn and look up every item on the other, and print how many items each side held.
- **Don't:** trust a check that turned green on an edit made to satisfy it, until the count shows that the edited item is still being read.

## A reference frame chosen from the initial condition expires as the system moves

The section above is about an instrument that **changed**, leaving every figure
it had already produced stale with nothing pointing at them.

- **Do:** state what a chosen frame, axis, or baseline is valid *at*, and
  re-derive it per sample when the system it describes moves.
- **Do:** prefer computing the target quantity directly over projecting onto a
  proxy axis, wherever a direct expression exists.
- **Don't:** justify a fixed axis from the initial condition and then read
  late-run figures off it.
- **Don't:** read a large, stable per-candidate figure as a strong attribution;
  a stale frame produces exactly that.

## A guard's discharge condition is a second matcher

Moved to [`guard-discharge-conditions.md`](guard-discharge-conditions.md) (ai-config#6821), which holds:

- [A reminder guard's discharge condition is a second matcher, and its failure is silence](guard-discharge-conditions.md#a-reminder-guards-discharge-condition-is-a-second-matcher-and-its-failure-is-silence)
- [Anchor the discharge as carefully as the trigger --- the discharge is the more expensive half](guard-discharge-conditions.md#anchor-the-discharge-as-carefully-as-the-trigger-----the-discharge-is-the-more-expensive-half)
- [Your own command's shape is part of a transcript-read discharge condition](guard-discharge-conditions.md#your-own-commands-shape-is-part-of-a-transcript-read-discharge-condition)

## A required-subset assertion is not an inventory-pinning test

A test that loops a hand-written table and asserts each entry is present in a
production list looks like it pins that list.
It pins only the listed entries as a required subset of the production
collection, so deleting a production entry the table never named leaves the
suite green.

- **Do:** assert set equality in both directions where a test's purpose is to
  pin an inventory, rather than a `for x in required: assert x in actual`
  loop.
- **Do:** treat a failure in the reverse direction --- a production entry the
  table never named --- as a real finding, not as churn from a stale test.
- **Don't:** read a docstring's claim to "pin the list" as evidence the
  assertion does --- check what the assertion actually compares.
- **Don't:** trust a subset test's green run as coverage evidence without
  mutating an entry the table does not mention.

See [`algorithmatize-checks.cases.md`](algorithmatize-checks.cases.md),
"A required-subset assertion is not an inventory-pinning test".

## Run new scheduled automation once, attended, before its first scheduled run

Every section above is about building the instrument and testing its logic.
This is about the first time it actually runs, which is a different event and
usually an unwatched one.

Automation that fires on a schedule has a first run you did not choose.
It happens whenever the cron says, into a workflow log nobody is reading, and
its failure mode is silence: the thing it was supposed to produce simply does
not appear, and nothing is visibly wrong anywhere.
A monthly job can therefore be broken for a month before anyone notices, and
the gap between shipping it and learning it never worked is the whole interval.

So trigger it yourself, once, while you are watching.
A `workflow_dispatch` trigger alongside the schedule costs one line and makes
this possible; add it if it is missing.

**What this catches is specifically the part unit tests cannot reach.**
The logic can be perfectly tested and the run still fail on everything the
tests stubbed: a token without the scope, a branch protection that refuses the
push, a missing permission, a path that exists only on the runner.
Those are properties of the environment rather than of the code, so they are
invisible to a local run and to review, and they are exactly what a first
attended run surfaces.

**Do it after the change has merged, not from the branch**, when the automation
mutates shared state.
A dispatch from a feature branch can open a real PR, write a real commit, or
consume real inputs, and doing that before the fix is in the default branch
creates work you then have to undo.

- **Do:** dispatch new scheduled automation manually, once, after it merges,
  and read its step conclusions rather than only its overall status.
- **Do:** add `workflow_dispatch` when the schedule is the only trigger, so a
  first attended run is possible at all.
- **Don't:** let the cron be the first execution --- that is the one nobody
  watches, and its failure is silent.
- **Don't:** dispatch from the branch when the job writes to shared state.

(Measured 2026-08-21 on `ucdavis/bcs`.
A monthly changelog-assembly workflow was dispatched by hand the day it landed.
Its collation step succeeded and its commit step failed: the job pushed to
`main`, which is protected by a ruleset requiring a pull request, so the push
was rejected with `GH013`.
The workflow had been adapted from a template whose commit step pushes
directly, and the assumption that the default branch is pushable transferred
silently.
Its only automatic trigger was `cron: '0 9 1 * *'`, so the alternative to
dispatching was discovering this on the first of the following month, unwatched.
Tracked as ucdavis/bcs#707.)

## Limits

The rule targets *decidable* checks. Judgments of legibility, intent,
aesthetics, and prose accuracy stay with a human or model reviewer --- but even
these often decompose into a decidable core plus a smaller judgment (declare
the intended outcome as data, assert it mechanically, and review only the
framing).
Prefer shrinking the judgment surface over automating a judgment badly:
an instrument with a mushy threshold that misfires trains everyone to
ignore it.

## In review

Flag a hand-run check where the property being checked has a numeric or
otherwise mechanical definition over data the diff already has access to ---
the same weight as any other standing review check.
This includes a new instruction added to a skill's or fragment's prose with
no runnable command behind it: the author's own words look like diligence,
which is exactly why nothing else in the review flags it.

Flag a threshold the diff asserts rather than derives from the system's own
constants, and ask for the derivation --- a number that was never computed
against a real input is a guess wearing a check's clothes, and it decays the
moment the constant it should have tracked changes.

Ask "has anyone actually run this?" of any check specified only as prose.
A command nobody has executed is unverified by construction, whatever else
about the diff is correct.

Per `Limits` above, this finding is never "automate the judgment" --- when
the property genuinely has no decidable core, say so and move on, rather
than pushing for an instrument with a threshold nobody can defend.

## Name the slice you examined before answering "not mechanizable"

The "Limits" section above licenses leaving a judgment to a reviewer, and
[`memories/preferences.md`](../../memories/preferences.md) together with
[`hooks/no-mistake-without-a-hook.py`](../../hooks/no-mistake-without-a-hook.py)
license "not mechanizable, **and why**" as a discharge when a mechanism is
owed.
This tightens the *why* into two named things, because the verdict as usually
written cannot be checked.

Claiming a decidable slice that turns out not to exist is caught by the first
person who looks for it.
Claiming none exists closes the question, so nobody looks again.
The second is therefore the one that needs evidence attached, even though it
is the one that sounds more cautious.

So name the artifact a check would read, and the property a predicate over it
cannot decide.
[`check-purpose-before-reusing`](check-purpose-before-reusing.md) and
[`metacognitive-monitoring.rationale`](metacognitive-monitoring.rationale.md)
both carry compliant examples worth copying.

**Three answers are legitimate, and only the first is "not mechanizable".**

- **No slice exists.**
  Name the artifact and the property, so the claim can be refuted.
- **A slice exists and the guard belongs elsewhere.**
  File it, carrying the slice and its coverage gaps,
  rather than reporting the case closed.
- **A slice exists and building it would misfire.**
  Say that, and say what would make it misfire.
  `metacognitive-monitoring.rationale.md`'s "The one decidable sub-case, and
  why it still is not a hook" is the worked example: decidable, deliberately
  not built, and no issue filed.
  A slice existing does not oblige a guard, which is the same trade "Limits"
  draws between a decidable check and one worth having.

**Ask where the content a check would read is composed, not which flag
carries it.**
This is the tell that decides most transcript-hook questions, and it is easy
to get backwards.
A body written by a heredoc *in the same tool call* is in the transcript
whatever flag posts it, including `--body-file`; a body composed by a separate
file-writing tool and then posted is not visible to a Bash-only check, whatever
flag posts it.
[`hooks/require-agent-disclosure.py`](../../hooks/require-agent-disclosure.py)
is the worked precedent, and it resolves this with a three-way verdict rather
than a binary, distinguishing a body it read from one it could not.

- **Do:** name the artifact and the undecidable property in the same sentence
  as the verdict.
- **Do:** file the guard with its slice and known gaps when one exists but the
  work does not fit the current change.
- **Don't:** infer visibility from the flag --- ask which step composed the
  content, and whether that step is in the transcript.

(Measured 2026-08-27 on a `ucdavis/bcs` sweep.
Six fallback reviews wrote their verdict as a `### Verdict` heading with the
word on the next line, which `classify_verdict()` in
`scripts/check-pr-fully-clean.py` returns `unreadable` for, so none of them
counted as a verdict.
Asked for a mechanism, the first answer was that no transcript predicate could
read the comment bodies, since they were posted with `--body-file` --- wrong
about its own case, because each body was built by a heredoc in the same tool
call.
Filed as
[ai-config#2435](https://github.com/Morrison-Lab/ai-config/issues/2435).
Note also what the measurement showed about the defect itself: the split
heading is not uniformly unreadable, since `Ready for merge` parses from it
while `Clean` does not.
A guard keyed on the shape would therefore be wrong; the artifact to check is
the phrase.)

## Apply this to writing a memory bullet, not just to runtime checks

The rule targets checks a system performs, but a UMS/memory bullet that
documents *how to tell X from Y* is itself a check --- and the same
tell applies: don't write down whatever fuzzy method you happened to use
live in the moment (eyeballing wording, matching timing) without first
asking whether a mechanical signal already exists in the data. Drafting a
memory is a natural moment to *notice* an available instrument even when
none was used at the time --- go back and check before finalizing the
bullet, the same way a reviewer would flag a manual check that should be
automated. (`ai-config#688`: a first-draft bullet on detecting self-echoed
PR replies said to match body text and timing --- both fuzzy --- when
every reply already carried a mechanical marker, the Claude
Code attribution footer, sitting unused in the same data. Caught only when
asked directly why the sharper signal hadn't been the first idea.)

## Measure work with CPU time, and control what you compare

Moved to [`measure-cpu-not-wall-clock.md`](measure-cpu-not-wall-clock.md) (ai-config#6821), which holds:

- [Measure CPU time, not wall clock, when the assertion is about work done](measure-cpu-not-wall-clock.md#measure-cpu-time-not-wall-clock-when-the-assertion-is-about-work-done)
- [A slow wall-clock reading is a claim about the machine before it is a finding about the code](measure-cpu-not-wall-clock.md#a-slow-wall-clock-reading-is-a-claim-about-the-machine-before-it-is-a-finding-about-the-code)

## Reading an instrument's PROSE instead of its exit status, generalized past the PR checker

[`review-finding-surfaces`](review-finding-surfaces.md)'s "Calling the checker is not consuming it"
section states this rule for `check-pr-fully-clean.py` and states it well: the
script answers twice, in prose for a human and in an exit status for a program,
and only the second is a stable interface.

The rule is written entirely in terms of that one script, so it reads as a fact
about that script.
It is a fact about **every** instrument this repo ships.
`check-links.py`, `validate-skills.py`, `check-hook-catalog.py`,
`semantic-line-breaks.py` and the rest all print findings and then exit
non-zero, and every one of them can be misread the same way.

**`tail` is the same defect as `grep`, and it is easier to commit** because it
does not feel like parsing.
Piping a checker to `tail -2` to keep a status recap short is a formatting
decision, not an interpretation --- and that is exactly what makes it
dangerous: a checker that prints its findings *before* its verdict shows you
the findings and hides the verdict, and a checker that prints many findings
shows you the last two.
Neither looks like a misread.

The failure direction is the same one `fully-clean` names: it fails **toward
clean**.
The tail of a passing run and the tail of a failing run look alike when the
failing run's last lines are finding bullets, so "no verdict line visible" gets
read as "nothing wrong".

**One reading settles it, and it is shorter than the pipe:**

```bash
python3 scripts/check-links.py >/tmp/out.txt 2>&1; rc=$?
case $rc in
  0) echo CLEAN ;;
  *) echo "NOT clean (rc=$rc)"; cat /tmp/out.txt ;;
esac
```

**The tell is a sentence about an instrument that names no exit status.**
"Links OK", "validators green", "checks pass" --- if you cannot say which code
the check returned, you did not read its answer.

- **Do:** branch on a checker's exit status, whichever checker it is.
- **Do:** treat `tail`, `head`, and a truncating pipe as interpretations of an
  instrument's answer, subject to the same rule as `grep`.
- **Don't:** report an instrument's verdict in a sentence that names no exit
  status.
- **Don't:** read this rule as scoped to `check-pr-fully-clean.py` because that
  is the script `fully-clean.md` happens to describe.

See [`algorithmatize-checks.cases.md`](algorithmatize-checks.cases.md),
"Tailing check-links.py reported clean over three broken links".

**A sentence naming the WRONG exit status defeats that tell.**
The tell just given is a sentence about an instrument that names no exit
status, so it cannot catch a sentence that names one.
A truncating pipe supplies exactly that: without `pipefail` the status belongs
to the pipeline's rightmost command, so a trailing `head` answers instead of
the instrument, and the number that prints is a real number produced by a real
read.

The mechanism, its two shapes, and its remedies belong to
[`errexit-is-not-uniform`](../coding/errexit-is-not-uniform.md)'s "A pipe
discards the status of everything left of it" and the ad-hoc-chain section
after it, which measure both.
[`fail-fast-guards`](../principles/fail-fast-guards.md)'s "`$?` belongs
to the last thing evaluated" separates this from the neighbouring case where a
command substitution misdirects the read and `pipefail` changes nothing.
Read those two fragments for the mechanism.
The bullets below restate their remedies rather than replacing them, because a
bare pointer is invisible to anyone who does not follow it, and the bullets add
one measurement of their own.
What is local to this fragment is the blind spot in its own tell, and which way
that blind spot points: the rule's success is what produces the shape, since a
reader who has internalized "always print the exit status" can satisfy that
instruction with the pipe still in place.

**The honest reason this became a guard is not that the corpus lacked a rule.**
`errexit-is-not-uniform` already names this exact shape, with `head` named ---
"pipe a verification check into `tail` or `head` for readability while its exit
status is still gating what runs next" --- and carries a 2026-08-03 case record
of the same defect.
That rule was not consulted.
A fourth prose site would not have been either, which is what makes the
composition-time condition worth an instrument instead:
[`hooks/warn-status-read-after-pipe.py`](../../hooks/warn-status-read-after-pipe.py)
warns when a `$?` read directly follows a pipeline carrying no `pipefail`.
It warns rather than blocks, since reading the last stage's status is correct
under `pipefail` and correct whenever that stage is the one you meant.

- **Do:** take the status before the pipe --- redirect to a file, read `$?`,
  then trim --- which is the remedy that holds whatever the producer does.
- **Do:** read `${PIPESTATUS[i]}` when you want stage `i` --- index `0` is the
  leftmost command, which is usually the instrument.
  `errexit-is-not-uniform` keeps splitting the pipeline as the alternative,
  and that one needs no array indexing to read correctly.
- **Don't:** read a printed exit status as evidence that the status was read
  correctly --- the wrong command's prints exactly like the right one's.
- **Don't:** reach for `set -o pipefail` first on a deliberately truncated
  output.
  A producer piped to `head` is SIGPIPEd once `head` has read enough, which
  `pipefail` turns into a false failure --- measured on bash 5.3.15 (Darwin,
  2026-08-24), `set -o pipefail; seq 1 200000 | head -20` gives `rc=141`,
  where the same line without `pipefail` gives `0`.
  It is producer-dependent: `seq 1 5 | head -20` exits `0` either way, since
  the producer finishes before `head` stops reading.
  `errexit-is-not-uniform` states this caveat where it prefers the
  split-command remedy for an ad-hoc chain.

(Measured 2026-08-24, driving `UCD-SERG/ucd-serg.github.io#111`.
The misread is measured.
The claim that this fragment's tell is what failed is inferred, and the
competing explanation --- a correct rule elsewhere that nobody opened --- is
the likelier one, stated above.

```bash
python3 scripts/check-pr-fully-clean.py 111 -R UCD-SERG/ucd-serg.github.io 2>&1 | head -20; echo "exit=$?"
```

reported `exit=0` while the checker itself exited 1, and the PR's cleanliness
was reasoned from the wrong number.
Tracked as ai-config#2149.)

## Put the discriminator at the producer, where it is exact

A consumer classifying an artifact by its content is running an inference;
the producer stating the fact at write time is running none.
When a classification keeps needing another special case,
stop refining the inference and move the fact upstream.

The measured case (Lacaedemon/sparta#1381, 2026-08-23):
a study harness had to tell a battle that *ended* from a dump that was *cut off*,
and both leave the same artifact -- a short snapshot series and a zero exit.
Three consumer-side discriminators failed in sequence,
each refuted by a reviewer with a case the heuristic could not see:
the exit code (the timeout path exits zero),
the snapshot count (identical in both cases),
and team presence in the last snapshot
(a victory between two sample ticks leaves both teams present,
and some victory conditions end a battle with both armies fielded).
The fix was one line at the producer:
the recorder, which can read the sim's own ended flag directly,
writes a terminal snapshot carrying an explicit `battle_over` marker.
Every consumer then classifies by the marker, exactly, with no heuristic left to refute.

The tell is a classifier that keeps being wrong in new ways.
Each refinement handles the last counterexample and invites the next,
because the information genuinely is not in the artifact --
while the producer had it all along, as one boolean, at the moment of writing.

The same session produced the same lesson in a second shape:
a study whose validity turned on a configuration value (which doctrine the sim ran under)
carried that value only in prose -- a README recommendation and a generator default --
and two full study runs silently executed on the invalid configuration
when a wrapper's own default shadowed the generator's.
The fix was again to make the producer state the fact:
the runner now reads the value back off a generated artifact
and prints it on the first and last line of every run log.
**A validity assumption that lives only in prose rots;
one echoed by the run that depends on it is checked on every execution.**

- **Do:** move a discriminator to the producer the moment its consumer-side
  version needs a second special case.
- **Do:** make every run echo the configuration values its validity depends on,
  read back from what was actually generated rather than from the intended inputs.
- **Don't:** refine a content heuristic past its second refuted counterexample --
  the refutations are evidence the information is not in the artifact.
- **Don't:** leave a validity assumption as prose in a README while the run
  that depends on it logs nothing.

## When an allowlist regex keeps leaking, stop enumerating and state the complement

The section above moves a discriminator to the producer when refining a consumer-side heuristic keeps failing.
That fix is unavailable when there is no producer to move it to --- the input is free-form prose an LLM reviewer wrote, and the classifier has to infer a structural fact (is this heading a fresh statement or a qualified one) from the words alone.
When refinement is the only lever left, this is the shape it should take.

**The tell is the same as the producer section's: a classifier that keeps being wrong in new ways, one fix per round, each closing the case just found and opening a different one.**
What differs is the *cause*.
There the information was genuinely absent from the artifact.
Here the information is present, but the regex is shaped as an **allowlist** --- it enumerates the separators, qualifiers, or punctuation that may follow a keyword before matching --- and prose has more of those shapes than any enumeration anticipates.
Every round adds one more admitted separator (a colon, a dash, a parenthesis) and every addition reopens the false-positive side, because each new admitted character is also a character that appears inside an unrelated word.

Four rounds on one such regex, each wrong in a different direction (measured 2026-09-11, `Morrison-Lab/gha#857`, deciding whether a `### Verdict` heading qualifies an existing statement or supersedes it): a bare word-boundary prefix matched `### Verdict rationale`, an ordinary section title, and misfired on every uncorrected review that happened to use the word.
Requiring the word to end the line then let `### Verdict: Needs more work` through unmatched, which is the unsafe direction here --- the qualifier case that must be caught was excluded by the exact fix meant to narrow false positives.
Admitting a bare dash as a separator then matched `### Verdict-bearing span rule`, because "verdict-bearing" was itself vocabulary the surrounding review corpus wrote constantly, so the regex's own test-writing repository was the likeliest producer of a false positive.
Requiring whitespace before that dash excluded `### Verdict (revised)` and `### Verdict, revised`, re-opening the unsafe direction again.
The pattern in all four: each fix named one more member of the allowed set, and the members left out (or the ones re-admitted to fix a false negative) kept landing on real prose.

**The fix was to stop enumerating what MAY follow the keyword and state what may NOT**: a heading whose word continues, into a following word or through a hyphen joined directly to it with no whitespace, is a section title;
everything else --- with or without a qualifier, of any separator shape --- is the construct being matched.
A forbidden-shapes characterization has a fixed, small membership (word continues;
hyphen-joins with no space) where the allowed-shapes characterization has an open one (every separator any reviewer might type), so the enumeration that keeps growing is the wrong one to be enumerating.

- **Do:** when a match/no-match regex needs a third round of "also admit this separator" or "also exclude this word", rewrite it as a small, named set of DISQUALIFYING shapes instead of a growing set of QUALIFYING ones.
- **Do:** ask, for each round's fix, whether it grew an allowed set or named a forbidden one --- a fix that adds one more permitted character is the symptom, not the cure.
- **Don't:** keep refining an allowlist past its second false-positive/false-negative flip;
  that oscillation is the tell that the allowed set is open-ended rather than merely incomplete.
- **Don't:** treat the two directions as equally safe to be wrong in --- state which one is (per the corpus this classifier serves) before choosing which way to err while the rule is still incomplete.

## A log's file order is an assumption, so state it before keying an instrument on position

The sections above test an instrument's matcher.
This one tests its **ordering** assumption,
which is invisible precisely because it is never written down:
a last-wins reader over an append-only log assumes file order is time order,
and nothing in the code says so.

That assumption fails whenever the log is rewritten, replayed, or merged,
and it fails in the worst possible way ---
every record parses correctly and the reader holds a real one, just not the newest,
so there is no malformed input to notice.
A Claude Code transcript after a context compaction is the measured case, per
[`claude-code-transcripts`](../../memories/claude-code-transcripts.md).

**When a guard's refusal contradicts your own read of the session, run its own reader against the artifact rather than theorizing about why it fired.**
That is already
[`mistake-patterns`](../../memories/mistake-patterns.md) Pattern 17,
and it is what separates an ordering fault from a matcher fault:
both produce an identical refusal message,
and only executing the parser prints which record it actually held.

**A guard being wrong does not make its escape valve available.**
The two failures compose rather than cancelling.
On 2026-09-03 the sanctioned `ALLOW_UNREVIEWED_PUSH=1` override was classifier-denied
at the same moment the guard was holding a compaction-replayed stale verdict
([#2899](https://github.com/Morrison-Lab/ai-config/issues/2899)),
so the refusal was wrong and its documented remedy unreachable together.
The unblock was to satisfy the guard honestly ---
dispatch a second review so a fresher record lands last ---
rather than to keep rephrasing the override,
per [`mistake-patterns`](../../memories/mistake-patterns.md) Pattern 43.

- **Do:** key a "most recent" reader on each record's own timestamp, and say in the code why position is not enough.
- **Do:** run the instrument's own parsing function against the live artifact, printing what it held, before writing down a mechanism-level explanation.
- **Do:** produce a fresh record to satisfy a position-keyed guard honestly,
  once its own parser has been run and shown to hold a replayed record,
  and when both the guard and its override are unavailable at once.
- **Don't:** append a fresher record before that check --- a guard holding a current verdict is refusing on the merits, and appending over it is not an unblock.
- **Don't:** treat an append-only log as sorted --- that is an assumption about the writer, not a property of the file.
- **Don't:** diagnose a last-wins reader's wrong answer as a matcher bug without first checking the order of what it read.

## A warn-only guard's two error directions are not equally expensive; a blocking guard's usually are

Tuning a hook's matcher --- narrowing it after a "this over-fires" finding,
widening it after a miss --- is itself a check, and the same "measure, don't
eyeball" discipline applies: state which kind of guard is being tuned before
choosing which direction to bias it.

A **warn-only** guard's false positive costs one dismissed warning; its false
negative silently fails to warn about the exact thing the guard exists to
catch, with nothing in the transcript recording that a warning was owed.
The two are not symmetric, so the correct default bias for a warn-only
matcher is to over-warn, and a review finding that says "this fires too
often" may deserve a rebuttal rather than a narrowing --- narrowing in
response to every such finding, round after round, converges on a matcher
that never fires at all.
Measured on ai-config#3302: five review rounds each fixed a "false positive"
in a warn-only matcher, and each fix narrowed the pattern and opened a new
false negative next round.

The mirror case does not transfer this bias.
A **blocking** guard's false positive costs a stalled turn and a workaround
search; its false negative lets through the exact thing the guard exists to
stop.
Both directions are expensive there, so a blocking guard gets no default
lean and instead wants the narrowest matcher that still catches the real
cases --- the opposite tuning instinct from the warn-only case just above.
Seen the same day on ai-config#3304, a guard that denies (blocks) rather than
warns.

- **Do:** state whether the guard under discussion warns or blocks before
  choosing which direction to bias its matcher.
- **Do:** treat "this warn-only guard over-fires" as a candidate rebuttal,
  not an automatic narrowing request --- a warn-only false negative is
  invisible and a false positive is not.
- **Don't:** apply the same tuning bias to a blocking guard; both of its
  error directions carry a real cost, so it wants precision, not
  over-triggering.

## Before proposing an instrument, read the one that exists --- and read why it is advisory

This fragment's standing push is to build the instrument.
The failure that push produces is proposing to build one that is already built, and the corpus is now large enough (125 scripts, measured 2026-09-10) that "nothing measures this" is a claim about repository state rather than an observation.
It is the shape [`metacognitive-monitoring`](metacognitive-monitoring.md) names: a state claim, owed a query rather than a recollection.

The query is cheap and there is no excuse for skipping it:

```bash
grep -n 'add_argument' scripts/<instrument>.py     # what it can already do
grep -rn '<instrument>' .github/workflows/          # whether CI runs it, and how
```

**The second query is the one that gets skipped**, and it is the more informative of the two.
An instrument can exist, be wired into CI, and be deliberately **advisory**, which from the outside is indistinguishable from not existing: the check runs, prints, and never fails, so the defect it measures keeps growing and nothing in the log looks wrong.
Finding it unenforced feels like finding the gap, and it is not --- the gap was decided.

So read the rationale before proposing to gate it.
A `|| true`, a missing `--strict`, or an unset threshold in this corpus usually carries a comment saying why, and that comment is the actual assignment: it states a constraint any proposal has to satisfy, per [`challenge-the-assignment`](challenge-the-assignment.md).
The commonest one here is this fragment's own cry-wolf limit --- a gate that fires on most PRs trains everyone past it, and takes the real cases with it.
A proposal that ignores it is not a stronger version of the existing check, it is the version that was already rejected.

**What survives is usually a narrower gate, not a higher threshold.**
When the broad check must stay advisory, look for a slice where the failure is unambiguous: one file rather than a whole closure, a hard external limit rather than a budget of ours, a band the artifact is not normally in rather than every change.
Fired rarely enough and on a limit nobody disputes, a gate costs no PRs until it matters --- which is what makes it survivable where the broad one is not.

- **Do:** grep the instrument's flags and its CI invocation before saying a check is missing.
- **Do:** read the comment beside a `|| true` or an unset threshold as a constraint on your proposal, not as an oversight.
- **Do:** propose a narrower gate on a slice with an undisputed limit, when the broad gate is the one that was rejected.
- **Don't:** infer from a growing defect that nothing measures it --- an advisory check and an absent one produce identical logs.
- **Don't:** re-propose gating the whole measure at a different number;
  the cry-wolf objection is about how often it fires, so a threshold tweak does not answer it.

(Measured 2026-09-10, ai-config#3546.
`CLAUDE.md` grew 84,979 -> 143,827 bytes in the 26 days after the trim of ai-config#1258, to 95.8% of the harness's hard cap, while `check-context-closure.py --baseline` ran advisorily on every PR throughout.
A recommendation to "add a per-PR gate on closure growth" was posted to ai-config#3367 before either query above had been run;
both the flag (`--max-growth`) and the CI step already existed, and gating the closure total is precisely what `validate.yml`'s comment rejects.
The root-file ratchet that shipped instead is the narrower-slice form.)

## Three spellings of one class means the deliverable is a stated bound, not a fourth grammar

The section above is about which direction to bias a matcher.
This one is about when to stop tuning it at all.

Some checks parse a language they do not own --- a shell command, a markdown fence, a diff.
A hand-written grammar for such a language is always incomplete, so an adversarial reviewer can always produce one more spelling it misses.
Each round then has the same shape and the same feel: the finding is real, the fix is correct, the suite goes green, and the class is exactly as open as it was before.
That is what makes the loop so hard to leave.
Nothing about round four announces itself as different from round two.

So count rounds rather than judging progress.
When a third round produces a third spelling of the same class, the finding is the count, and the deliverable changes: write into the module's own docstring what the check does not see, which direction each error runs, and why the false passes are tolerable given what the check is for.
Then leave the remaining spellings open, and say so.

Three checkers in this corpus reached that resolution, each after a series of rounds.
As of 2026-09-11 only `hooks/flag-config-deletion-without-ref-check.py` had reached `main`;
the other two are [ai-config#3439](https://github.com/Morrison-Lab/ai-config/pull/3439) and [ai-config#3440](https://github.com/Morrison-Lab/ai-config/pull/3440).

**A bound has to weigh its false passes, not merely list them.**
An approximation section that enumerates gaps and stops reads as candour while deciding nothing.
Say what the check is *for* --- here, a property of recipes a person writes and a reader follows, with nothing executed on the verdict --- so a later reader can tell which gaps matter.
State each gap's direction too: a false failure is seen and rewritten around, while a false pass is silent, so the two do not deserve equal worry.

- **Do:** stop widening the grammar at the third spelling of one class, and write the bound instead.
- **Do:** write the bound into the file the check lives in, where the next person to widen the grammar will read it.
- **Do:** name each gap's error direction, and what the check is for.
- **Don't:** widen the grammar a fourth time because the fourth finding is as real as the first three.
- **Don't:** call an enumeration of gaps a bound when it never says which of them matter.

(Measured 2026-09-11 on `scripts/check-split-push-blocks.py`, ai-config#3440, whose three rounds found in turn a call inside a command substitution, a branch name containing the option being matched, and a chained second call riding behind an anchored first.
`hooks/flag-config-deletion-without-ref-check.py` (ai-config#3469) and `hooks/warn-stderr-suppressed-then-parsed.py` (ai-config#3439) reached the same resolution, each after its own series of rounds.
The class is tracked as ai-config#3565.)

**Decide the error direction before round one, not at round three.**
The count above is a fallback for a loop already underway.
Deciding which direction of error is acceptable, and naming the edges, before the first implementation is cheaper than discovering the answer round by round.
([ai-config#5782](https://github.com/Morrison-Lab/ai-config/pull/5782), 2026-11-18, changed its design of which Bash text counts as an issue write five times (rounds 2 to 6) and reached a clean review at round 8.
Round 2 split commands with `shellcmd` and lost heredoc bodies.
Round 3 split raw text on operators and read body text as new commands.
Round 4 added a shell-level any-issue-write check that missed `timeout`, `xargs` and quoted `$(...)`.
Round 5 used a loose text regex that over-matched PR titles.
Round 6 used a constrained text regex with documented edges pinned by tests, and settled the design at 9fa5a89.
Round 7 (26bd41c) found one more defect, an unescaped table pipe, which the round 8 head (50bef4c) fixed, and round 8 was clean.
Each design round fixed the last findings and opened new ones, because nobody had chosen the precision/recall trade-off.)

- **Do:** before the first implementation of a heuristic parser, decide which error direction is acceptable ([warn-only or blocking](#a-warn-only-guards-two-error-directions-are-not-equally-expensive-a-blocking-guards-usually-are)) and name the edges, as [the stated bound](#three-spellings-of-one-class-means-the-deliverable-is-a-stated-bound-not-a-fourth-grammar) requires, then pin the edges with tests.
- **Don't:** patch the parser finding by finding.
  Each patch trades one bug for another.

## Run a tightened predicate over the whole corpus before committing it

The corollary to the section above, and the error it is easiest to make while fixing that one.

A predicate tightened in response to a finding is checked against the finding.
That is the wrong population.
The right one is every artifact the predicate already passes, because a tightening's real cost is the correct work it starts rejecting --- and that work is invisible from the finding that prompted the change.

The sweep is usually one command, and it is the same command CI will run.
A newly failing artifact that predates the change is evidence about the predicate, not about the artifact: the temptation is to rewrite the artifact into the new shape, which converts a false rejection into a real edit to somebody else's correct work.

- **Do:** run the corpus-wide sweep before committing a tightened predicate, and revise the predicate when an established artifact newly fails it.
- **Don't:** rewrite long-standing correct work to satisfy a predicate you tightened an hour ago.

(Measured 2026-09-11 on ai-config#3440.
A first attempt refused every derived path, which immediately failed five established recipes in `skills/ums`, `skills/agent-builder` and `skills/skill-builder` that build an absolute path from `CLAUDE_PLUGIN_ROOT` with a fallback.
The predicate was rewritten to refuse only what a reader can tell is relative, and the five recipes were left alone.)

## A check resting on the data's shape must say so where it is defined

Some checks are sound because of what the language means.
Others are sound because of what this particular corpus happens to contain, and the two are indistinguishable from the code.

That matters more than it sounds, because the second kind reads as a bug to the next person who sees it.
They apply the check to an input the corpus does not contain, watch it give the wrong answer, and remove it as unsound, which is exactly the reasoning the author would have used had the property not held.
The check then has to be rediscovered by the review round that asked for it in the first place.

The remedy is one paragraph rather than a cleverer test.
Name the property the check rests on, say where that property is established, and say what would invalidate it.
A reader who then finds a counterexample knows whether they have found a bug or a corpus that changed.

- **Do:** state the data property a corpus-dependent check rests on, in the docstring of the check itself.
- **Do:** say what would invalidate it, so a future reader can tell a defect from a changed input.
- **Don't:** ship a check whose soundness depends on the data while its docstring argues from the language.
- **Don't:** delete such a check as unsound before reading its docstring for a stated data property, and checking whether that property still holds.

(Measured 2026-09-11 on [ai-config#3435](https://github.com/Morrison-Lab/ai-config/pull/3435).
An agent added a check flagging any hook command with more than two whitespace-separated tokens as carrying a space inside a path.
The orchestrator removed it as unsound, since a command carrying a flag has three tokens and no space in any path.
The next review round asked for the check again, and the underlying gap was real: a manifest staged by something other than this repo can carry a path with a space, and nothing on the reading side caught it.
What made the restored version defensible was not a different test but a stated reason, namely that the canonical form in `plugins/ai-config/hooks.json` is an interpreter and a script with no arguments and that all eleven of that manifest's commands have exactly two tokens, so a third means whitespace inside a path.
The docstring says that, and says it would not survive a manifest whose commands take arguments.)

## A discrepancy detector whose two operands are in different units cannot detect anything

A count-versus-count check --- "N of M accounted for" --- is only as sound
as the claim that N and M count the same kind of thing.
An accounting line can sum per-**interpreter** bucket sizes and compare that
sum against a per-**row** total, and the two look like the same number until
you ask what each side actually counts.

- **Do:** before trusting a count-vs-count check, write down what each side's
  unit is and confirm they match, the same way a unit check catches a
  physics formula adding metres to seconds.
- **Do:** prefer counting the same population on both sides of a comparison
  --- rows against rows, files against files --- over counting a summary of
  one against a raw total of the other.
- **Don't:** assume a mismatch will surface as an obviously wrong number; a
  unit mismatch that happens to produce a plausible-looking figure on
  today's healthy input passes review and ships.
- **Don't:** trust that a discrepancy check is "wired up" because it prints a
  fraction --- confirm the fraction can actually move when a real row goes
  missing, not just that it renders.

(Morrison-Lab/ai-config#3647, which closed #3624, merged 2026-09-14,
found by round 3 of its adversarial review: an accounting
line in `scripts/install-hooks.py` summed per-interpreter bucket sizes
against a per-row total, so a healthy install reported "accounted for 3 of
10" on a small fixture, and would have read roughly "3 of 81" on this repo's
own hook count, because many hooks share one `python3` spelling and collapse
to one interpreter bucket while the total counted rows.
A genuinely dropped row would have moved that number by one against a
baseline shortfall already in the dozens --- invisible in exactly the way
the line was added to prevent.)

## Widening a matcher that gates evidence is the unsafe direction, and a suite that gains only a positive case proves nothing about it

The negative-control sections above are about an instrument's *first* run.
This one is about its *repair*, which is where the control is likeliest to be skipped: a fix aimed at a reported false negative arrives with a case attached, that case passes, the suite stays green, and nothing in the run looks at the direction the fix opened.

Measured 2026-09-18 on [ai-config#3760](https://github.com/Morrison-Lab/ai-config/pull/3760), twice in one hour, on eight lines of change.

`RX_QUERY_COMMAND` in `hooks/no-unchecked-empty-pr-claim.py` decides whether a Bash line counts as a **query at all** --- it is the recognizer for the evidence that discharges the guard.
The reported defect was real: the alternation was spelled `https?ie`, which matches only the literal `httpie`, so a genuine `urllib.request.urlopen('https://.../pulls/N/commits')` read was invisible and the guard over-warned.
The posted fix widened it to `https?`.
The positive case was added, mutation-proved a real control, every gate ran green, and it was pushed.

The widening was wrong.
A bare scheme is satisfied by any line *mentioning* a URL, so `echo "see https://api.github.com/.../pulls/3737/commits -- not read yet"` followed by "PR #3737 is empty, so I closed it" left the guard **silent**, where the pre-fix code fires.
A silent discharge --- which the commit message accompanying the fix had named as the intolerable direction one paragraph earlier.
The correct fix recognizes the **call** that performs the read (`urlopen|urllib|requests\.(?:get|post)`) rather than the scheme, leaving `http` at its pre-fix spelling, since it is HTTPie's command name and `\b` already stops it matching inside `https`.

**Widening and narrowing are not symmetric for a recognizer that gates evidence.**
Narrowing it produces a false positive: the guard fires when it should not, which is noisy and visible and gets reported.
Widening it produces a false negative: the guard stays silent, which is invisible and *is* the failure the guard exists to prevent.
So for anything of the form "does this count as evidence", ask what a **wider** pattern now admits before asking what a narrower one excludes.

**The second half is the more transferable one.**
A suite that gains only a positive case is evidence about that positive case.
This one passed 50 cases and 11 mutations, and the added case was a genuine mutation-proved control --- for the direction it tested.
Nothing in it could see the direction the change broke, so green meant nothing about the defect.
The repo's own `BASH_CAT_PATH` fixture ("a path resembling the endpoint is not a query") was the missing counterpart, sitting one screen up in the same file and unpaired.

- **Do:** write the negative control in the same commit as the widening, and mutation-check it against the pattern you are replacing **and** the one you are adding --- two controls, two mutations.
- **Do:** look for an existing negative fixture beside the one you are extending;
  its absence for your new alternative is the tell.
- **Do:** enumerate what else a new alternation branch matches before adding it.
  `https?` is not "the urllib line", it is every URL in every string.
- **Do:** state in the code any pre-existing hole you are not closing, rather than narrowing scope silently.
  Here `echo "curl .../commits"` still reads as a query under every pattern, and that is now a comment.
- **Don't:** read a green suite as covering more than it exercises.
  Ask which added case would fail if the change were wrong;
  if none would, the suite proves nothing about the risk.
- **Don't:** treat an eight-line diff as too small to dispatch an adversarial review on.
  This one found a defect that three gates, a 50-case suite and the author's own reading had all passed.
- **Don't:** post a fix recipe for another session to apply and call it validated on a positive case alone.
  A recipe carries the same standard as a push and is harder to retract --- here a peer session committed it before the adversarial pass caught it, and the correction landed on `9fd7e424`.

## One assertion on two handlers' shared message prefix covers neither

The section above is about a matcher widened with only a positive case.
This one is about a case that looks like the negative half and is not:
it exercises real code, it produces a real refusal, and it still cannot
tell the two code paths apart, because the string it asserts on is the
prefix they share.

Measured 2026-09-23 in this repository.
`scripts/measure-cardinality-vocabulary.py`'s `load_hook()` refuses two ways:

```python
except FileNotFoundError:
    sys.exit(f"cannot load {HOOK}: no such file.")
except Exception as exc:  # noqa: BLE001 -- re-raised as a refusal
    sys.exit(f"cannot load {HOOK}: {type(exc).__name__}: {exc}")
```

Its suite asserted `"cannot load" in msg` against a nonexistent path.
Delete either handler and that case still passes, because whichever one
survives catches the other's exception and emits the same stem.
An adversarial reviewer found it; the author had not.

**It is a different failure from the vacuous case.**
A vacuous case walks no guarded path at all, so the code under test is
never reached.
Here the code is reached and the refusal is genuine.
What is missing is *discrimination*, and nothing about the case's own
output says so --- the message is correct, the exit is correct, and the
coverage arithmetic reads two handlers, one test.

**The tell is structural rather than about any particular string.**
Whenever two branches end in messages built from a shared stem --- an
f-string prefix, a common `sys.exit` wrapper, a fallback that re-emits the
caller's framing --- one assertion on that stem covers neither branch.
So ask, of each handler, what string **only** it can produce, and assert on
that: `no such file.` for the first arm above, `SyntaxError` for the second.

**The fix needs a second case, not a sharper one**, and that is the part
that gets skipped.
Tightening the existing assertion still leaves one case, and one case can
only ever reach one handler --- so the other arm stays uncovered while the
suite now *looks* precise.
A `try` block with N `except` arms needs N cases, each built to land in its
own arm: here a nonexistent path for `FileNotFoundError`, and a real file
carrying a syntax error for the general handler, since a `SyntaxError` is
not a `FileNotFoundError` and nothing else in the function raises one.

**Confirm each by mutation, one handler at a time.**
Deleting handler i must redden case i and leave the others green;
if deleting it reddens two cases, or none, the mapping is not what the
suite claims.
Back the file up with `cp` and restore from that copy --- `git checkout --`
restores from the index, which silently discards the very fix the mutation
is testing.

- **Do:** assert on the substring only one branch can emit.
- **Do:** write one case per `except` arm, each constructed to raise that
  arm's own exception type.
- **Do:** delete each handler separately and confirm exactly one named case
  goes red.
- **Don't:** assert on a message prefix a sibling handler, a fallback, or a
  shared wrapper also emits.
- **Don't:** count a `try` block with several `except` arms as covered by
  one case, however precisely that case is worded.

## Anchor a heuristic check's exemptions by position

A check that reads prose or text with patterns needs exemptions (a negation, a conditional, a quotation), and an exemption searched for anywhere near the match is gameable.
`scripts/check-owed-mechanism.py` took five review rounds for this reason (2026-11-07, ai-config#5073).
Each round found one more way a nearby word hid a real debt: a negator elsewhere in the sentence, then in a relative clause, then inside a hyphenated word, then a conditional in an earlier clause, then either word inside a noun phrase.
Narrowing the search window each time only moved the gap.
What closed it was a positional rule: a conditional exempts only when it opens the clause, and a negator only when filler words alone separate it from the phrase.

- **Do:** state where an exempting word must sit, and write the test for the same word sitting one position away.
- **Don't:** shrink a search window and call the exemption fixed.

The reverse move needs the same care.
A nit that only makes a deny hook deny too much costs a reworded input.
Widening an exemption to clear it can let through the very case the hook exists for.
On ai-config#6355, two widenings cleared over-deny nits and let real orders through.
One read the plural "changes" as a noun, which passed "Make the changes across the notes and summarize them".
The other read any slashed word in the matched span as a path, which passed "Convert every TODO/FIXME comment in all the notes repos".
Both were backed out, and the nits stayed as stated limits.

- **Do:** before pushing a widened exemption, write deny cases for inputs that use the new exemption's surface form, and push only if they still deny.
- **Don't:** clear an over-deny nit by widening an exemption with only pass-direction tests behind it.
  State the nit as a limit instead when no narrow fix exists.

## An exit code that means "found" must not be the default failure code

A checker whose exit 1 means "violations found" shares that code with Python's uncaught-exception exit.
A malformed input that crashes the script then reads as a finding.
Give bad input its own code (2), validate every field up front, and catch any other failure around the examination itself, printing its type and message, so the contract holds without listing every malformed shape (ai-config#5077 took three rounds to find them one at a time).

- **Do:** exit 2 on any failure to examine the input, and print what failed.
- **Don't:** let an uncaught exception reach the interpreter's default exit.

## A new validate step adds to every push's wait

`validate.yml` runs on every push to every PR, so a step or test suite added there is paid on each of them.
"Run enforcement-hook tests" doubled between September and November 2026 with nothing to notice it (ai-config#3384).
[`validate-duration.yml`](../../.github/workflows/validate-duration.yml) now opens an issue when the `validate` job's recent median on `main` is more than 1.5 times its median from 28 days earlier, but it runs weekly and decides on the job's total alone, so it finds a slow step weeks late and does not name its PR.

- **Do:** time a step or test suite you add to `validate.yml` on your own machine, and state the seconds in the PR body.
- **Don't:** leave the weekly check to find what your step costs.
