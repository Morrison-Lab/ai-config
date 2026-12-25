# Verifying review findings before acting on them

Split out of [`address-every-comment.md`](address-every-comment.md) (ai-config#6821).
That file states the rule to address every in-scope finding and how to reply to it.
This one holds how to check a finding, its suggested fix, its citations, and your own rebuttal before acting on it.

**A finding can be right while its `suggestion` block is wrong --- verify
the suggested literal before applying it.**

**The same check applies to a fix a reviewer describes in prose rather than
in a `suggestion` block, and the sharpest test is the reviewer's own
example.**

**A reviewer's corrected citation is another factual claim, so verify the
replacement before adopting it.**

- **Do:** verify a proposed replacement citation with the source's own history
  before editing the PR to use it.
- **Do:** use `git log -S "<exact line>" -- <file>` or an equivalent
  provenance query when the question is which PR introduced text.
- **Don't:** adopt a reviewer's corrected issue or PR number because the
  original was wrong.
- **Don't:** use word overlap and same-day timing as a substitute for source
  history.

**The same check one artifact over: a reviewer's replacement DIFFSTAT is a
factual claim too, and the usual way it goes wrong is summing per-commit
churn rather than diffing the merge base.**

A branch that edits the same lines across review rounds accumulates churn.
Round 1 adds a line and round 2 rewrites it, so a per-commit sum counts that
line twice and reports a deletion the merge-base diff never sees.
The inflation is therefore worst on exactly the branches most likely to carry
a verification table worth checking, which are the multi-round ones.

What makes this cost more than one wrong number is that
[`ardi`](ardi.md)'s pre-push checklist already requires every figure in a PR
body to be re-derived by command at each push.
A reviewer supplying replacement figures looks like that derivation having
been done for you, so the natural move is to paste them straight in.
That substitutes an unverified figure for a stale one and leaves the body
just as wrong, while feeling like the finding was addressed.

- **Do:** re-derive a reviewer's replacement figures with
  `git diff --numstat <merge-base> <head>` before pasting them into a PR body.
- **Do:** cross-check against GitHub's own `additions`/`deletions` fields,
  which are computed against the merge base and so agree with that command.
- **Don't:** treat a reviewer's supplied figures as discharging the re-derive
  requirement --- a correct finding about staleness says nothing about the
  replacement's accuracy.
- **Don't:** sum per-commit `--numstat` to get a branch's diffstat.
  On a multi-round branch that double-counts rewritten lines and reports
  deletions the merge base never sees.

See [`address-every-comment.cases.md`](address-every-comment.cases.md),
"A reviewer's replacement diffstat summed per-commit churn".

**The same discipline runs the other direction, over findings you produce
rather than receive: [`quotable-findings`](quotable-findings.md) drops any
finding that cannot quote the passage it is about**, with a carve-out for
findings about an absence.

**The highest-yield version of that check: when a comment names an edge case
in its own prose and also supplies a fix, run the fix against that edge
case.**

- **Do:** check a suggested fix against every failure mode the same comment
  names, before checking anything else about it.
- **Do:** name the reviewer's own caveat in the reply, so the rebuttal rests
  on their evidence rather than on your say-so.
- **Don't:** let a comment's demonstrated thoroughness transfer to its
  snippet --- they are separate claims.
- **Don't:** discard a finding because its fix is wrong; the half that named
  the hazard usually still stands.

**A quieter variant: the suggestion introduces no defect at all, it restates
the line above it --- so applying it deletes coverage while reading as
hardening.**

- **Do:** evaluate the suggested predicate and its neighbours on real input,
  and keep the finding while rejecting the snippet when they coincide.
- **Do:** fix the underlying coupling instead, and say in the reply why the
  suggested form was set aside.
- **Don't:** accept a `suggestion` block that restates an adjacent check ---
  passing tests afterward prove nothing, since the survivor passes for both.
- **Don't:** read a reviewer's own "the line above already covers this" as
  support for their replacement.

**A finding can be right, and its fix adequate, while the *reason* it supplies
is too weak to ship --- and in a corpus of rules, the reason is the
deliverable.**

- **Do:** read the primary source for the strongest reason before adopting a
  suggested rationale, even when the suggestion's conclusion is right.
- **Do:** say in the reply which reason you took and why the offered one was set
  aside, since deviating from a `suggestion` block silently reads as having
  missed it.
- **Don't:** accept a defensible-sounding mechanism because the conclusion it
  supports is correct.
- **Don't:** treat this as grounds to reject the finding --- the conclusion
  usually stands, and only its reason needs strengthening.

**And the mirror case: a finding can be wrong on its stated grounds while
still pointing at something real.**

**A third direction, which evades the verification reflex rather than lacking
a rule: agreeing with a finding and then escalating it.**

- **Do:** verify an escalation against the full scope it claims, which is
  wider than the scope the finding reported, and which the finding's own
  instrument may already cover.
- **Do:** post the correction to the thread that carried the escalation.
- **Don't:** treat agreeing-and-extending as exempt from the checks a rebuttal
  gets, since agreement suppresses the reflex that disagreement triggers.
- **Don't:** report a finding as understated on a measurement you have not
  shown covers the whole field set.

**A fourth direction, and the one the verification reflex skips entirely:
the reviewer raises a finding and then rebuts its own finding.
That rebuttal is a factual assertion, and it can be false.**

Every rule above governs a finding you are deciding whether to *accept* ---
its evidence, its fix, its reason, its scope, an escalation of it.
None of them fires on a finding the reviewer has already dismissed, because
by the time you read the dismissal the question feels settled.
It reads as the reviewer having done your checking for you, which is exactly
what makes it persuasive and exactly why nothing checks it.

The dismissal that needs checking hardest is the one of the form **"this
matches existing convention"** or **"this is not a regression"**, because
that is a claim about the *repository*, not about the diff --- so the diff
in front of you contains no evidence either way, and the reviewer's own
thoroughness on the finding transfers to it unearned.

Derive the population the claim is about.
A convention is a set of existing sites; if the set is empty, the change is
*establishing* the convention rather than following it, which inverts the
dismissal.

- **Do:** treat "non-blocking because <claim about the repo>" as a finding
  about the repo, and run the query that settles it.
- **Do:** state in the reply which half of the reviewer's comment you took
  and which you rejected, so a disposition that flipped from Rebut to
  Address is visible as deliberate.
- **Don't:** let a reviewer's demonstrated rigour on the finding carry over
  to its dismissal --- they are separate claims, the same way a comment's
  thoroughness does not transfer to its snippet.
- **Don't:** read "not a regression relative to existing conventions" as
  established merely because it is specific; specificity is not evidence.

(Measured 2026-09-08 on `Morrison-Lab/gha#847`.
The reviewer flagged a caller-supplied string written to `$GITHUB_ENV` as
`KEY=value`, then dismissed it: "no other `inputs.*` string in this file is
heredoc-guarded when written to `$GITHUB_ENV` either, so this isn't a
regression relative to the file's existing conventions."
Grepping every `>> "$GITHUB_ENV"` in that workflow found only literals ---
`dev`, `latest-tag`, `stable-source`, `true`, `false` --- and across all of
`.github/workflows/` the sole other shell-variable write was a
`git rev-parse HEAD` SHA.
There was no such convention; the line was the first of its kind.
Reproduced by extracting the step's `run` body from the parsed YAML and
running it against `$'evil\nSOMETHING=injected'`, which appended a second,
real assignment.
The disposition flipped from Rebut to Address on the strength of the query
alone.)

**When a finding cites a source, read the cited source before reproducing
anything -- it is the cheaper instrument, and it is the one that can show the
finding backwards rather than merely unsupported.**

**When a reviewer hedges a finding because it depends on code it cannot
see, check whether *you* can see it --- the hedge is an invitation, not a
verdict.**

**Timestamp the evidence before rebutting a finding with it --- during a live
incident, a log from twenty minutes ago describes a different system.**

**A rebuttal's own evidence is the least-checked claim in a review round, and
the commonest way it goes wrong is being measured through a tool that adds a
shell layer.**

- **Do:** write each command spelling to its own file and run the file when
  comparing them, so exactly one shell layer applies.
- **Do:** hold your own rebuttal to the standard you would apply to the
  finding, and say which instrument produced the counter-measurement.
- **Do:** re-run the measurement outside the harness when a reviewer holds
  their ground, before rebutting a second time.
- **Don't:** read a rebuttal as self-verifying because disagreeing felt like
  the rigorous move.
- **Don't:** cite a named check as settling a question without saying what it
  ran through; a named check reads as a performed one.
- **Don't:** compare two command spellings by typing both into the same tool,
  which is the one measurement guaranteed to make them look alike.

**A finding carries a timestamp too, and its precondition can dissolve
between the round that raised it and the round that addresses it.**

**The claim is not thereby fixed either, which is the half that is easy to
miss.**

- **Do:** re-check what a finding presupposes at the moment you address it,
  not at the moment it was raised.
- **Do:** replace a claim whose gate has cleared with a derived one --- the
  timestamp and the figures the event produced --- rather than hedging it or
  leaving it.
- **Don't:** apply a reviewer's suggested wording without re-checking what
  that wording presupposes; a hedge is false once the thing it hedges has
  happened.
- **Don't:** read a claim that has become true as a claim that has been
  checked --- nothing verified it, and the two read identically.

**Four neighbours sit close enough to be mistaken for this, and the boundary
is worth drawing because three of them fire on the same PR.**

See [`address-every-comment.cases.md`](address-every-comment.cases.md),
"A finding's precondition can dissolve before you address it".

**A finding built on a *negative* result -- "I searched and it isn't there"
-- is only as strong as the paths that were searched, and the search scope
is the part reviewers state loosest.**

- **Do:** ask which paths a negative finding actually searched, and check the
  obvious location yourself before editing anything.
- **Do:** name the gap when the thing does exist -- paths searched versus
  where it lives -- so the same search is not re-run the same way.
- **Don't:** accept "it isn't there anywhere" as settled because it is stated
  more confidently than a positive finding would be.
- **Don't:** discard the finding once its negative result is disproved -- the
  thing it tripped over is often a real ambiguity.

**A note the reviewer declined to raise is still a claim, and so is your
refutation of it.**

- **Do:** verify a declined, out-of-scope, or passing note against the code
  before either acting on it or writing it off.
- **Do:** hold the change regardless when the note turns out correct but
  genuinely optional --- verifying decides what is true, not what ships.
- **Don't:** treat a PR title, commit subject, or changelog line as evidence
  about what the code does; each states an intent, and a refactor can keep the
  very thing it says it replaced.
- **Don't:** let your own refutation past the check you would have applied to
  the reviewer's finding --- it is a fresh claim, and overturning something
  feels like having verified it.

**Second occurrence, 2026-09-09: the reviewer's own note carried an explanation, and the explanation was the part that went unchecked.**
The first occurrence above is a note with no explanation attached --- the reviewer names a discrepancy and moves on, and the discipline is to verify the discrepancy itself before acting or writing off.
Here the reviewer went further and offered a specific account of why the discrepancy was benign, then declined to raise it as a finding on the strength of that account: an arithmetic mismatch (18 minus 14 equals 4) against three authored equations, explained away and flagged only "for the author's awareness."
A supplied explanation reads as the check already having happened, which is exactly what makes it easier to wave through than a bare unexplained note --- so the same verification the rule already prescribes has to reach the explanation, not stop at agreeing the discrepancy exists.
Re-running the instrument against the actual files showed the explanation was wrong: the figure was a single document's count, presented as though it summed three documents'.
Four prior review rounds had passed over the same discrepancy with no explanation attached at all, so the fifth round's incorrect explanation was, perversely, the first thing to make it look resolved.

- **Do:** re-derive a reviewer-explained discrepancy against the actual artifacts, not just confirm the discrepancy is real --- an explanation is a claim, not a measurement.
- **Don't:** read "the reviewer accounted for it" as a stronger clearance than "the reviewer noted it and moved on" --- both are unverified until you run the check.

**Refuting the mechanism a finding proposes is not refuting its claim, and the
quality of the refutation is what hides the difference.**
The rule above governs a refutation nobody checked.
This one governs a refutation that survives every check and is then made to
carry a conclusion wider than itself.
A finding usually arrives as a claim plus a route --- there is a bypass, and
here is the function that opens it --- and disproving the route leaves the
claim exactly where it stood.

The pull toward the wider conclusion is strongest when the refutation is good.
Having measured the named mechanism against the real tool and watched it fail,
the reply writes itself, and "there is nothing to exempt" reads as the finding
of an investigation rather than as an inference drawn from one.
Nothing further fires, because the thread is now closed.

The check is one question asked before replying, and it is
[`metacognitive-monitoring`](metacognitive-monitoring.md)'s cause test run
backwards.
That rule asks what else would explain an effect you are attributing.
This asks what else would produce the effect you are denying.

- **Do:** restate a finding as its claim and its proposed route, and say which
  of the two your evidence reached.
- **Do:** look for a second route to the same effect before replying, starting
  with whatever the named function hands off to.
- **Don't:** let a measured disproof of a mechanism carry a conclusion about
  the claim --- those are different propositions, and only one was tested.
- **Don't:** read a wrong mechanism as evidence the reviewer's instinct was
  wrong --- a finding can be right about what happens and wrong about where.

(Measured 2026-08-22 on
[ai-config#1911](https://github.com/Morrison-Lab/ai-config/pull/1911).
A review reported a security bypass in `push_refspecs`, describing how
`--repo=origin` would smuggle an unreviewed ref past the guard.
Three `git push --dry-run` runs refuted that mechanism --- an explicit
positional repository overrides `--repo`, so the dropped positional was never a
refspec --- and the rebuttal concluded there was nothing unreviewed to exempt.
The bypass was real and sat one function away in `_push_remote`, which took the
remote from the positionals and then a config fallback chain and never
consulted `--repo`.
So `git push --repo=other` was graded against `origin` and allowed, while
`git push other` was refused.
An adversarial review of the rebuttal's own commit found it fifteen minutes
later.)

**A finding whose own REPRODUCTION does not run is not a finding refuted, and
the first thing to check is which commit the reviewer read.**

The section above governs your refutation of a reviewer's proposed route.
This one governs the reviewer's own demonstration, and it is the harder
failure to see, because here the evidence arrives as an error message rather
than as an argument.
A reviewer's example is pinned to the commit it was written against, and a
branch under active work moves --- so an arity, a signature, a path, or a
fixture can be right where the reviewer stood and wrong at your HEAD.
Running it at your HEAD and watching it raise reports your own checkout
rather than their mistake.

Distinct from
[`verify-the-right-artifact`](verify-the-right-artifact.md)'s "a reviewer's
failed reproduction is not a refutation", which governs the opposite roles
--- a reviewer running YOUR reported case and seeing nothing.
Here the reviewer supplies the case, and it is the case that errors.

- **Do:** check out the commit the reviewer read before concluding its
  example is broken --- the review usually names it, and an active branch has
  probably moved since.
- **Do:** repair a genuinely broken repro to the smallest form that tests the
  claim, run that, and say in the reply what you changed.
- **Don't:** "repair" a repro that ran correctly at the reviewer's commit ---
  that reports your own stale tree as the reviewer's error.
- **Don't:** read an exception from a reviewer's example as the finding
  failing, without first asking which tree it raised on.

See [`address-every-comment.cases.md`](address-every-comment.cases.md),
"A repro that raised only against a newer signature".

**The same reviewer's case, never run at all: a fix verified against your own
RESTATEMENT of a finding is not a fix verified against the finding.**

The section above governs a reviewer's demonstration that *errors* at your
HEAD.
This one governs the demonstration that would have run fine, and simply never
entered your check --- because understanding a report means restating it, and
the restatement is what your test ends up encoding.

The restatement is generated by the same reading that will produce the fix, so
the two agree by construction.
A test built from it cannot fail on the reported case, since the reported case
is not in it, and nothing about a green run announces which input it omitted.

What makes this read as a completed Address rather than a shortcut is that
every artifact a real fix produces is present.
A genuine defect was found on the flagged line.
It was fixed, with tests, and the tests pass.
The diff shows the very line the reviewer pointed at, visibly changed.
The one absent thing is the reviewer's own input, and no check anybody runs
takes it as an argument.

**Fixing a different defect on the flagged line is the specific trap**, and the
shared line is what supplies the false confirmation.
A reviewer points at a predicate;
reading it closely turns up a real bug in it;
fixing that bug changes the predicate and closes nothing the reviewer raised.
Proximity is not identity, and the diff cannot tell them apart --- see
[`verify-the-right-artifact`](verify-the-right-artifact.md), of which this is
the review-round instance: your restatement is the adjacent artifact standing
in for the report.

The remedy is mechanical and costs one command.
Before writing "Addressed", paste the reviewer's **literal** input into a test
or a shell invocation and run it.
A finding that quotes a concrete value is handing you its own acceptance
criterion, so use that value rather than one shaped like it.
Where the report quotes no input, derive the discriminator instead: name what
the reviewer's case would show if your fix were incomplete, per
[`ardi-verify-fixes`](ardi-verify-fixes.md)'s "name the observation that would differ if your change were
the cause".

- **Do:** run the reviewer's quoted input, unmodified, against the fixed code
  before reporting the finding Addressed.
- **Do:** paste that input and its post-fix output into the reply, so the
  disposition carries its own evidence rather than your reading of the report.
- **Do:** ask whether the bug you fixed is the bug that was reported, whenever
  the two share a line.
- **Don't:** let tests you wrote from your own restatement stand in for the
  reviewer's case --- they were derived from the same reading as the fix and
  agree with it by construction.
- **Don't:** treat a *complete* fix on the flagged line as a fix of the flagged
  *finding*.
  "The mirror case: the enumeration was complete and the fix was not" above
  covers a fix that stopped halfway and left its other half in the diff as
  context;
  here the fix finished, passed its tests, and closed a different defect.

See [`address-every-comment.cases.md`](address-every-comment.cases.md),
"A hex-prefix finding closed by fixing a length bug on the same line".

**A reviewer's supporting row can run cleanly and still not be an instance of
the defect, and the rule above is what routes it into your suite.**

The section above says to paste the reviewer's literal input into a test and
run it, because a restatement agrees with your fix by construction.
That is right, and it has a residual.
It covers the input that reproduces, and the section before it covers the
input that errors.
Neither covers the third outcome: the input runs, raises nothing, and is
simply not an instance of the finding, because an earlier gate stops it
before the flagged code is reached.

Both available readings of that outcome are wrong.
Reading it as refuting the finding is wrong whenever another row does
reproduce, and a real finding usually carries more than one.
Keeping it as the regression fixture is worse, and the rule above is exactly
what licenses keeping it: a case built from the reviewer's own words reads as
the finding's own acceptance criterion, which makes it the least-questioned
fixture in the suite while pinning nothing.
Provenance is not discrimination.

The check is the one
[`fixtures-are-not-evidence`](fixtures-are-not-evidence.md) already
prescribes, applied to a row you did not write: revert the fix and confirm
the case fails.
A reviewer-supplied case that passes against the unfixed code is not evidence
for the finding, whatever the finding's own merits.

- **Do:** run each row a finding supplies on its own, and say in the reply
  which ones reproduced.
- **Do:** derive a replacement for a row that does not reproduce, and record
  in the reply that the reviewer's row does not reproduce and at which gate
  it stops.
- **Don't:** read one non-reproducing row as refuting a finding whose other
  rows reproduce.
- **Don't:** adopt a reviewer's row as a fixture without a mutation control,
  which the section above's own remedy does not ask for.

**The mirror is the likelier error, and it wears the same clothes.**
Rejecting a row also rests on a measurement, and that measurement is taken
under whatever inputs are nearest to hand -- the suite's own constants, the
one verdict form already in the file, the single config the harness defaults
to.
A row that passes under that one input is then reported as one that "does not
reproduce", which is a claim about *every* input the row could carry.
It reads as the diligent outcome, because running the row at all is more than
the finding asked for, and the reply says so.
So state which inputs a non-reproducing verdict was measured across, and
widen the sweep before dropping the row rather than after.

- **Do:** enumerate the inputs a row could carry, and measure the row across
  them, before reporting that it does not reproduce.
- **Do:** say in the reply which inputs were measured, so a one-input check
  reads as a one-input check.
- **Don't:** generalize a single measurement into a claim about every form
  the row could take.

(Measured 2026-09-24 on `hooks/flag-self-authored-verdict-echo.py`.
A review found the guard's negation window over-broad, and offered
"None are deferred; all five are addressed in `f120e5a`" among its rows.
That row was reported as not an instance, on the stated ground that
`classify_verdict()` returns `''` for it "whatever verdict form it carries"
-- which was measured under one form and was false.
The row classifies `not-clean` under `Changes requested`, `Blocked`,
`Not ready to merge` and `Not clean`, and reaches the window under each of
them.
The row suppresses a verdict under one family, `Needs ... work`, which
happened to be the constant the test file already defined -- and that is a
separate defect in `classify_verdict()`'s own suffix guard, filed as
[ai-config#3937](https://github.com/Morrison-Lab/ai-config/issues/3937),
rather than a property of the row.
Eight verdict forms were measured with the row and again without it, and the
row changes the answer for `Needs more work` and `Needs work` and for no
other.
That second measurement is the one the first correction still lacked: the
first pass replaced "every verdict form" with "exactly one form", which is
another claim about a population, made from four forms tried by hand.
Naming the population and the count is what makes either statement
checkable.
A later review round caught the original generalization, and the row is now a
fixture with its verdict spelled out.

**A third round then caught the same shape on an axis the second had held
fixed without saying so.**
The eight-form sweep varied the verdict and kept one body: a blank line
between the verdict and the row.
That guard's window is a character count, so the separation decides it, and
at a blank line the row already starts past the 60 characters -- all eight
forms classify the same with the row and without it.
Re-measured across three separations, the suppression appears only at one
newline and at the same line.
So the corrected claim was itself a population sampled at a single point, and
it read as settled precisely because the round before it had been the careful
one.
The fixture still spells its verdict out, but on the ground the third
measurement supplied rather than the second's: `Changes requested` is a
verdict family no other fixture in that file carries, so it is what pins the
behaviour outside `Needs ... work` at any separation.
Fixing a generalization does not immunize its replacement.
Ask what the new measurement held fixed, and name it, or the next round finds
the next axis.
The finding itself was real throughout and reproduced on three further
constructions.)

**Count a round's findings before pushing its fix, because disposing of one
correctly generates no evidence about the others.**

The rule above governs the finding you decline to act on.
This governs the finding you never see, having already acted on its sibling.

A round can carry several findings, and acting on one produces every artifact
that handling the whole round produces: a verified claim, a commit, a reply, a
resolved thread.
Completeness is a property of the **set**, so nothing in that sequence reports
that a second finding existed.
There is no moment that feels like stopping early, because each step was
performed properly --- which is why this needs a count rather than more care.

**The body-only finding is where it hides**, and
[`fully-clean`](fully-clean.md) already names why: a finding about something
the diff did not touch cannot be attached as an inline comment, so it appears
in the verdict body alone.
Inline threads produce a visible checklist and a body-only finding produces
nothing to tick off, so "all threads resolved" reads as "round handled".
A **PR title** is the pure case, being out-of-diff by construction --- and on a
multi-commit PR a squash merge takes its commit subject from that title under
GitHub's default, so an overclaiming title can outlive the PR page it was
raised on.

The remedy is mechanical, and it is a count rather than a judgment: before
pushing, re-read the verdict body **and** re-fetch the thread list, then state
how many findings the round raised and dispose of all of them in one push.
Say explicitly which are deferred, per [`issue-first`](issue-first.md).

- **Do:** state the round's finding count before pushing, derived from both the
  body and the thread list.
- **Do:** read a title, a changelog line, and a PR body as reviewable surfaces
  --- a finding about any of them can only arrive in the body.
- **Don't:** read "every thread is resolved" as "every finding is handled";
  the thread list cannot see an out-of-diff finding.
- **Don't:** treat a correct, complete disposition of one finding as evidence
  about the round --- that is a per-finding claim wearing a per-round shape.

(Measured twice within half an hour on 2026-08-21, in both available shapes.
On [ai-config#1833](https://github.com/Morrison-Lab/ai-config/pull/1833) round
1 posted two inline findings; the first was fixed and pushed, and round 2
opened by re-raising the second --- "the text at this location is essentially
unchanged from what was flagged before" --- at a cost of $2.20.
On [gha#550](https://github.com/Morrison-Lab/gha/pull/550) round 1 posted three
inline findings and a fourth in the verdict body only, about the PR title
claiming work that had been deferred to another issue.
All three threads were addressed, resolved, and pushed; the body-only one was
missed.
The second occurrence came after the first had already been written up, which
is the argument for a count rather than for intending to look harder.
The two are anchored by the re-raise at 17:12:39Z and by noticing the second
miss at 17:41:36Z --- derived from the PR timestamps rather than carried over
from a figure quoted in a live comment, which is how "ninety minutes" reached
the first draft of this entry.)

**Accepting a finding does not verify the fix it appears to license.**
Everything above governs how a finding is *disposed of*.
This governs the Address itself, which is the disposition nothing checks,
because implementing a correct finding feels like the end of the question
rather than the start of a new one.

A finding has two parts, and only the first carries the reviewer's evidence.
"Your summary hides variation" is an observation, and the reviewer measured
it.
"Therefore report the variation" is an inference, and nobody measured that.
It presupposes the variation is signal, which is a separate claim about a
separate thing --- so an Address can be a faithful, careful implementation of
a correct finding and still publish noise as structure.

The test is one question, asked before implementing any finding about
variation, spread, or a range presented as a point value:
**what would this quantity do if I changed something the claim is not about?**
Vary a nuisance parameter --- a second seed, a second run, a second sampling
window --- and see whether the structure survives.
The cost is usually one line, because the harness that produced the original
measurement is still open.

Note which direction this cuts.
It is not an argument for resisting review, and the reviewer is usually right
about what they measured.
It is an argument that their verification does not transfer to your remedy,
so the remedy needs its own.

- **Do:** separate a finding's observation from its implied remedy, and check
  the remedy independently before pushing it.
- **Do:** vary a parameter the claim is not about, when the finding is that a
  summary conceals variation.
- **Don't:** read "a summary hides variation" as establishing that the
  variation is real --- ask which axis it lies on first.
- **Don't:** treat the reviewer's care in measuring as covering the inference
  drawn from the measurement.

(Measured across rounds 4 and 5 of an adversarial loop on
[ucdavis/matt.contracts#2](https://github.com/ucdavis/matt.contracts/pull/2),
2026-08-23.
Round 4 correctly observed that "half-widths are optimistic by a factor of
about 3.4" was a range presented as a point value: the measured ratios were
3.61, 3.41 and 3.30 at N = 20, 40 and 100.
The summary was replaced with those per-N figures and with implied
sample-size factors of 13, 12 and 11.
Round 5 re-ran the same chunk at two further base seeds and got
3.441 / 3.398 / 3.363 and 3.441 / 3.405 / 3.332 --- the N = 20 value moving by
more than the whole apparent trend, and the headline 13 becoming 12.
The ratio is `sqrt(p(1-p)*DE / (p_r(1-p_r)*DE_r))`, which contains no N at
all, so the trend could not have been real.
Reverted to the wording round 4 had displaced, which was stable at all three
seeds.
Tracked as
[ai-config#2028](https://github.com/Morrison-Lab/ai-config/issues/2028).)

**A finding raised against someone else's implementation is measured, not adopted or dismissed.**
Every verification rule above assumes the finding was raised against **your** artifact.
A different shape arrives when a peer session runs an adversarial pass on **its own** draft of a similar mechanism, finds edge cases there, and asks whether they apply to yours.
Nothing in that exchange is a review of your work, so none of the machinery above fires, and the two obvious responses --- dismissing it as being about different code, or adopting it and fixing --- are both wrong.
Run the peer's cases against your implementation as concrete inputs, and report back which passed.
Then check whether your suite already covers the shape before adding anything --- by breaking the guard and seeing what goes red, not by reading the suite for a case that looks similar.
Check too that the property the peer says makes the shape matter is one your implementation can actually respond to;
in the recorded instance it was not.

- **Do:** run a peer's edge cases as concrete inputs against your implementation, and report which passed.
- **Do:** establish coverage by mutation before adding a regression case, since the case you are about to write may already be there.
- **Do:** pin the shape when the mutation shows it genuinely uncovered and the peer's reason names why it matters.
- **Don't:** dismiss a finding because it was raised against different code --- whether it transfers is measurable, and measuring is cheaper than arguing.
- **Don't:** adopt it either, or fix against it before establishing that your implementation has the defect.
- **Don't:** settle it by reading your own pattern;
  that is the same self-confirmation dispatching a reviewer exists to avoid.
- **Don't:** add a regression case on the strength of a claim that the shape is untested.
  Mutate first --- in the one recorded instance both "missing" cases were verbatim duplicates.
  The same caution extends to a claim of your own, though the record does not demonstrate that arm.

See [`address-every-comment.cases.md`](address-every-comment.cases.md),
"A peer's edge cases raised against a different implementation".

**Softening the quantifier a finding named as unsupported is not addressing
it, because the evidence base a reviewer measured did not change.**
A finding of the shape "this generalizes from one instance" has an
observation and an inference exactly like the one in **Accepting a finding
does not verify the fix it appears to license** above, and the inference
here is the adverb itself: "frequently", "often", "typically" all assert a
rate, and a rate needs more than the one case the passage reports.
The tempting fix trades the flagged word for a milder synonym --- "commonly"
for "frequently" --- and adds a hedging clause around it, with no second
instance behind either.
That reads as a genuine response, because the sentence changed and the
finding named a word.
It answers "is this word too strong" and leaves "is this claim supported"
exactly where the reviewer found it, so a re-raise on the next round is not
the reviewer being difficult --- it is the same finding, correctly repeated
against the same absent evidence.

The two available real fixes are to drop the generalization and state only
what the one instance shows, or to go find and cite a second instance.
A softened adverb is neither: it keeps asserting a rate from an evidence base
that still has n = 1.

- **Do:** when Addressing a finding that a claim over-generalizes, either
  delete the generalizing word and state the single case plainly, or supply
  a second instance that actually supports a rate.
- **Don't:** answer such a finding by substituting a milder adverb or adding
  a narrowing clause --- the evidence count is unchanged, so the claim is
  unchanged.

(Morrison-Lab/ai-config#3107, round 2 of an adversarial loop over one
case-record parenthetical, 2026-09-03: a finding that "reporting such a
state is frequently what ends it" generalized from a single observed
instance was Addressed by changing "frequently" to "as they commonly do,"
paired with a clause naming the one instance that motivated the sentence.
The next round correctly re-raised it as "round 2's rejected 'frequently'
wearing a smaller adverb --- same single data point, same absent evidence,"
and the fix that finally closed it dropped the rate claim rather than
rewording it again.)
