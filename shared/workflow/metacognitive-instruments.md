# Metacognitive monitoring: reading instruments and measurements

Split out of [`metacognitive-monitoring.md`](metacognitive-monitoring.md) (ai-config#6821).
Read that fragment first: it states why claims are monitored by type at composition time.

This file holds its sections on instruments: which artifact a cause is read from, what a second reading can show, and what a measurement licenses.
Worked-example case records stay in [`metacognitive-monitoring.cases.md`](metacognitive-monitoring.cases.md).

## Read the artifact that failed, not the one beside it

[`metacognitive-monitoring`](metacognitive-monitoring.md#a-symptom-that-both-a-mechanism-and-its-opposite-predict-is-evidence-for-neither)'s "A symptom that both a mechanism and its opposite predict" governs a symptom that two opposite mechanisms both predict.
This governs a cause read off the **wrong artifact** entirely --- the failing
step's neighbour, the sibling job, the log line above the error.

The pull is structural rather than careless.
A failure is usually surrounded by context cheaper to reach than the failure
itself: a neighbouring step's env block prints in full where the failing step's
own output needs another fetch, so the adjacent artifact is what you meet
first.
And it frequently contains something anomalous, because a neighbour of a broken
thing is often a little odd for its own reasons --- which reads as
corroboration rather than as coincidence.

What makes this worse than an ordinary guess is that the resulting claim
carries a specific, checkable-looking particular lifted from a real artifact.
"The PR-number variable was empty" is not vague.
It names a variable, a value, and a place it was observed, so it survives
scrutiny a vaguer guess would not --- and every one of those particulars is
true of a step that did not fail.

One question settles it, asked before the claim is written: **is this
observation from the thing that failed?**
Where it is not, the claim is a hypothesis rather than a finding, and it stays
labelled one until the failing artifact's own output is read.

- **Do:** read the failing step's own output before naming a cause, however
  suggestive a neighbour's looks.
- **Do:** label a cause drawn from adjacent evidence as a hypothesis, and name
  the artifact it came from.
- **Don't:** treat an anomaly in a sibling artifact as the cause of a failure
  in this one --- proximity is not evidence.
- **Don't:** read a specific-sounding particular as verification; the
  specificity is inherited from the artifact you did read, not from the one you
  are explaining.

See [`metacognitive-monitoring.cases.md`](metacognitive-monitoring.cases.md),
"A cause read off the step next to the one that failed".

A hook's miss has its own version of this: the failing artifact is the hook's detector, and the tempting neighbour is the session's history (lost context after compaction).
[ai-config#5723](https://github.com/Morrison-Lab/ai-config/issues/5723) blamed compaction for a merge-grant refusal.
Running the hook's own detector, `merge_word()` in `hooks/remind-plain-english-merge-word.py`, on the verbatim wording ("merge csci201 PRs 28, 24, 25, 26 and 27") returned `None`.
The wording was never recognized, so compaction was not the cause, and the miss was the same bug as [#5703](https://github.com/Morrison-Lab/ai-config/issues/5703), fixed in PR #5761.

- **Do:** before attributing a hook's miss to lost context, run the hook's detector on the verbatim input.
- **Don't:** design a persistence fix (a marker, a cache) for a miss that the detector itself produces.

The same substitution happens to claims that are not about a failure's cause
at all --- about what a plugin contains, where a file is read from, whether a
mechanism runs --- where nothing frames a neighbour as a neighbour and this
section does not fire.
[`verify-the-right-artifact`](verify-the-right-artifact.md) is the general
case, and names the shapes the substitution takes.

A local validation failure outside your diff is the same case.
On 2026-11-18, two implementer validation runs in the same GIA session failed 10 or more hook suites under `run-local-validation.py`, and an implementer's report guessed "contention from sibling agents".
The tracebacks showed `git commit` exiting 128 in fixture repos, the signing outage tracked in [#5789](https://github.com/Morrison-Lab/ai-config/issues/5789).

- **Do:** read the traceback of each failing suite before attributing a cause to it, even when the suite is outside your diff.
- **Don't:** name a cause such as "contention from sibling agents" from the shape of the failure list.

## A correction inherits its instrument, so a second reading is not a check

[`metacognitive-monitoring`](metacognitive-monitoring.md#illusions-of-knowing-have-an-exact-software-form)'s "Illusions of knowing" concerns a **single** reading whose scope went
unexamined.

### The tell

Unusually mechanical, and observable in the sentence being composed:

### Which contradiction fires it

Not every changed number.

### Why no instrument decides this

Worth stating plainly, per
[`algorithmatize-checks`](algorithmatize-checks.md)'s "Limits", so nobody builds
the guard and then switches it off.

- **Do:** cross-check with a different source of truth before publishing a
  figure that contradicts one you already published.
- **Do:** name the mechanism that explains the change, and treat being unable to
  name one as evidence the instrument is the problem.
- **Don't:** count a sibling command that reads the same field as a second
  opinion.
- **Don't:** let the act of retracting stand in for having verified the
  replacement --- a correction is a claim, and it carries its instrument with it.

## The same query three times is one reading when a cache answers it

On 2026-09-07 a session ran a GitHub code search three times, got the same result, and concluded that the search leaves out one kind of file.
The missing file had been pushed 30 minutes earlier, and all three runs read an index that had not caught up.
A later run found it.
By then the wrong claim was in four files and was the reason for a recommendation ([#3337](https://github.com/Morrison-Lab/ai-config/issues/3337)).

Repeating a query shows that the answer is stable, not that it is right.
An index, a cache, a mirror or a status page gives the same old answer every time until it refreshes.

- **Do:** find out how old the data behind the answer can be, and compare that with the age of the thing you are looking for.
- **Do:** ask a different source, such as the file itself instead of the search index.
- **Do:** before you call an absence permanent, list staleness beside the other explanations.
- **Don't:** count repeated runs as separate evidence, or feel done after ruling out one other explanation.

## A retraction is only as good as the instrument's reach

"A correction inherits its instrument" concerns a second reading from the **same command**, where
the gauge is shared and so proves nothing.

- **Do:** ask what a positive result would have looked like, and where it would
  have appeared, before treating a null result as grounds to withdraw a claim.
- **Do:** state the scope a check covered when reporting it, so a reader can
  see what it could not have reached.
- **Don't:** retract on silence from an instrument whose input excluded the
  evidence --- soundness is not reach.
- **Don't:** read the effort of correcting yourself as evidence that the
  correction is right.

A partial read misleads the same way.
A session told its user that `git -C <path>` is a safe way to look at another worktree, which was correct.
It then withdrew the advice, in chat and on an issue, after a search showed it one line of a hook's docstring ([ai-config#3314](https://github.com/Morrison-Lab/ai-config/issues/3314)).
The function around that line said the opposite, and the withdrawal had to be withdrawn.
A wrong correction does more harm than a wrong claim, because readers take the matter as settled.

- **Do:** open the whole function, section or table that your correction rests on before you post the correction.
- **Don't:** withdraw a claim because of a line that a search printed.

## "Unresolved between two sources" is a place to stop checking, not a finding

The section above is one instrument read twice.

- **Do:** before writing "unresolved" or "disputed" between two sources,
  name one more check that would decide it, and try it if it is cheap.
- **Do:** treat a lopsided sample (two calls returning X, one returning Y) as
  a reason to suspect the outlier, not as license to average the disagreement
  away by calling it unresolved.
- **Don't:** report a two-source disagreement as a fact about the world
  before it is a fact about how much you looked.
- **Don't:** let the *number* of sources you already checked stand in for
  whether a decisive one remains unchecked.

## Two careful measurements that disagree may rest on different conditions

Two sessions measured whether `pkgload::load_all()` locks a package's bindings, and reported opposite results.
Both were right ([ai-config#3012](https://github.com/Morrison-Lab/ai-config/issues/3012)).
`library()` locks the namespace and the attached copy, while `load_all()` locks only the namespace, and neither report said how the package had been loaded.

- **Do:** when a second measurement contradicts the first, list what each one took for granted (the environment, the code path, the way something was loaded, the platform) before you run either again.
- **Do:** state such a condition beside the result it belongs to.
- **Do:** when a reviewer's measurement contradicts yours, run yours again, and if both hold, record both with their conditions instead of deleting one.
  A review called a claim fabricated because its own request returned 401 where the claim said 200, and both were right: only one of the two sessions went through a proxy that signs in for it ([ai-config#1498](https://github.com/Morrison-Lab/ai-config/issues/1498)).
- **Don't:** assume that the first measurement was careless, or repeat it under the same condition, which gives the same answer and hides the difference.

## A re-measurement with a different instrument is a second measurement, not a correction

"A correction inherits its instrument" above governs two readings of the
**same** instrument, and its remedy is to reach for a different source of
truth.

### Sharpening that section's own test

It already asks the right question and stops one word short.

### Why it evades the checks

Retracting your own figure is the most rigorous-feeling thing available, so
the replacement inherits credibility the original has just lost.

### When both revisions are live, neither figure retires

The commonest case has no stale reading in it at all.

**This is the boundary with
[`algorithmatize-checks`](algorithmatize-checks.md)'s "Widening an instrument
invalidates every figure it produced".**

- **Do:** ask whether two disagreeing figures came from the same revision of
  the instrument, before framing the later one as a correction.
- **Do:** label a published figure with the revision that produced it, and
  publish both when both revisions are live.
- **Do:** require the mechanism explaining a change to be a mechanism in the
  world --- a change in the detector explains the disagreement, not the
  quantity.
- **Don't:** publish a re-measurement from a different instrument as a
  correction; that reports a correct figure as an error, to everyone the first
  figure reached.
- **Don't:** let a caption naming the instrument stand in for naming it in the
  claim --- the caption is not the part that gets quoted.

See [`metacognitive-monitoring.cases.md`](metacognitive-monitoring.cases.md),
"A re-measurement with a different instrument".

## A mechanism declining to act is a policy, not a prediction

The claim types in *Key on claim type, because confidence cannot be the
trigger* cover assertions you make about the world.
This one is about a sentence a **safeguard** hands you, and the reason it slips
past every check here is that it arrives already looking checked: a gate
declined to do something, the gate is well-designed, and its refusal reads as a
finding about whether the thing is possible.

It is not.
A guard that withholds a retry is answering a question about **its own**
cost and benefit --- is another attempt worth the money, would it likely repeat
--- and that question has a different subject from "can this succeed at all".
Converting one into the other is an Inference-type overreach, but it is worth
naming separately because the two sentences do not look adjacent.
The gate says *I will not retry this*.
You report *this cannot be reviewed*.

**The guard's own prose is usually what supplies the false generality.**
A well-written safeguard explains itself, and the explanation is phrased as a
claim about the world because that is what motivates the policy.
`check-review-execution.sh`'s comment says gha#198's pattern "has repeatedly
NOT recovered", which is true of the **automatic same-run retry** it governs
and reads as a statement about recovery generally.
So the sentence you quote back is the guard's, which makes the report feel
sourced rather than inferred.

**Measured 2026-08-21 on Morrison-Lab/gha#555.**
One commit, one workflow, one allowlist, three attempts: attempt 1
quota-skipped, attempt 2 produced no verdict at 8 denials and was classified
`high-denial` so the automatic retry was withheld, attempt 3 produced a
complete review with two well-founded findings.
On the strength of attempt 2 I reported the PR as structurally un-reviewable
and told the user that re-running "only spends money".
[`self-review-fallback`](self-review-fallback.md) already says the opposite in
as many words --- the denial count "is a label rather than a prognosis", and
"the one manual re-run stays worth spending" --- and records a run that posted
a real verdict at 72 denials.
The rule was loaded and did not fire, because nothing about reading a
classification feels like making a claim.

**The test is to name the decision the mechanism actually made.**
Write its subject, then write yours, the way *A sound measurement does not
license the claim standing next to it* does for measurements.
"The workflow declined a same-run retry" and "no review can be obtained" have
different subjects, and setting them side by side is enough.

- **Do:** read a gate's refusal as a fact about the gate, and say which
  decision it made.
- **Do:** spend the cheap manual retry before reporting something unobtainable,
  when the only evidence is a safeguard having declined.
- **Don't:** quote a guard's rationale as evidence for a wider claim --- its
  prose is written to justify a policy, not to bound what is possible.
- **Don't:** treat a well-designed refusal as more informative than a poorly
  designed one; the quality of the policy says nothing about the reach of the
  claim.

## A sound measurement does not license the claim standing next to it

The reachable-half and retraction-reach sections both concern a reading that
was narrower than it looked --- a scope left unexamined, or an instrument whose
input could not have held the evidence.
Naming them rather than counting back is deliberate: neither is adjacent to
this section, and a positional reference would point at the wrong pair.
This concerns a measurement that is entirely sound, correctly scoped, and
correctly read, followed by a sentence asserting something it does not
establish.
The evidence is real.
The step from the evidence to the claim is what fails, and nothing in the
surrounding paragraph marks that step as having been taken.

**The near-miss: having measured something makes the whole surrounding
paragraph feel measured.**
The measurement is usually the expensive part, so the diligence behind it is
genuine and recent, and the sentences written just afterwards inherit its tone
whether or not they inherit its support.
That is the reachable-half inversion in [`metacognitive-monitoring`](metacognitive-monitoring.md#verification-of-the-reachable-half-does-not-transfer-to-the-unreachable-half) at sentence scale rather than at
document scale --- and here the neighbouring claim need not be a *wider*
version of the measured one.
It is routinely a different proposition altogether: a mechanism verified and an
instance asserted, a provenance verified along one axis and reported along
another, a difference measured and a direction concluded.

**The overreach has no preferred direction, so watching for over-confidence
misses half of it.**
It reaches toward confidence when the neighbouring claim flatters the work, and
toward alarm when the claim condemns it.
A measurement showing two inputs differ can license a retraction exactly as
easily as an approval, and the half that arrives as a retraction is dressed as
rigour.

**The test is two sentences written side by side.**
State what the measurement establishes.
State the claim.
Then check that the claim is neither wider than the first sentence nor beside
it:

> The measurement establishes that `findGlobals()` drops namespace-qualified
> call heads.
> The claim is that a particular directory contains bare `map()` calls relying
> on the standalone import.

Set out that way the gap is visible with no further checking, because the two
sentences have different subjects.
Composing them is cheap, and it is the whole of the remedy --- what defeats
every other check here is that such a claim never presents itself as
unsupported.

For a sentence about something you ran, name the last command you executed, and check that the sentence describes no step after it.
A reviewer wrote "reproduced it killing this session's own shell" when the last command had only listed that shell as a candidate, in the same review that faulted the author for that kind of overclaim ([#3444](https://github.com/Morrison-Lab/ai-config/issues/3444)).
Looking for an error in someone else's text does not keep it out of your own.

A flag added to fix a measured problem is such a neighbouring claim.
On [ai-config#3154](https://github.com/Morrison-Lab/ai-config/pull/3154) `--exclude-dir=__pycache__` was added to a `grep` recipe after `.pyc` hits were measured.
Measured against the `-I` already in place, it changed nothing: 99 files either way (2026-09-03).
Measure each addition against the fix already present, not only against the problem.

**Where the two subjects are the same kind of thing, the test reduces to naming
the population, and the widening is usually one word.**
`git branch -r --contains <sha>` enumerates the **branches** containing a
commit, correctly and completely.
Reporting that as no **ref** containing it silently enlarges the population to
a superset --- one whose excluded members, `refs/pull/<N>/head` among them, are
exactly the ones the question turned on.
So write the population your command actually enumerated into the same sentence
as the claim.
"No branch contains it" and "no ref contains it" differ by one word, and the
first is the one you measured.

**A recurrence on
[Morrison-Lab/gha#555](https://github.com/Morrison-Lab/gha/pull/555),
2026-08-21, over that repository's root `README.md` --- in the shape where no
near-synonym exists to slip on, because the noun was supplied rather than
mistaken.**
`branch` and `ref` are two named populations one word apart, so that case at
least offers a wrong word to catch.
Here the command named no population at all.
`grep -c '^|' README.md`, run in a checkout of that repository, returned 46,
and 46 was published as its capability table's row count --- but `grep` had
enumerated *lines beginning with a pipe*,
and "rows" was a noun I contributed from what I expected the file to contain.
There was nothing to misread, which is why re-reading the sentence would not
have helped.

**The specific trap is that a whole-file pattern match silently unions every
region that matches, and the claim is almost always about one region.**
At the commit where the count was taken, that `README.md` held **three**
disjoint runs of pipe-prefixed lines: the capability table, a blank line
splitting it in two, and an unrelated table 158 lines further down.
Enumerating **contiguous blocks** rather than counting lines gives
`5 + 35 + 6`, which is where the 46 comes from -- 42 data rows and four
header or separator lines, across a population the sentence described as one
table.

**The counts a reviewer later checked it against came from a different commit,
which is the same error one layer up.**
Two rounds of review were spent on this entry: the first because it never
named the repository, the second because the figures it did give were drawn
from more than one file state and presented as a single re-derivation.
Deriving the whole sequence settles it, and is what should have been written
the first time:

| Commit | Pipe lines | Blocks |
| --- | --- | --- |
| pre-PR `main` | 45 | `5 + 34 + 6` |
| where 46 was measured | 46 | `5 + 35 + 6` |
| after the blank line was removed | 46 | `40 + 6` |

The total is unchanged across the last two, which is precisely why an
unstructured count could not see the defect it was being used to describe.

The remedy is the same one this section already states, applied one step
earlier: before writing the noun, ask what the command's unit actually was.
A count is only about a table if something in the pipeline knew where the table
ended.

- **Do:** derive a count over the structure the claim names, not over a pattern
  that happens to occur inside it.
- **Do:** treat a whole-file scan as producing a union until you have shown the
  file holds one matching region.
- **Don't:** trust a number more because a command produced it --- the command
  chose the unit, and you chose the noun.

That makes this the **scope** claim type's composition-time counterpart rather
than a rival to it.
Scope says to check the population instead of recalling it, and assumes the
population in the claim is the one you meant.
This fires when the command's population and the sentence's population are two
different sets, and the sentence never names either.

**A test suite is the commonest place to meet the population gap, because the
tool reports two of its three numbers.**
"43 pass, 0 fail" can be exactly accurate and still not say the suite passes,
when 15 tests skipped and the skipped set holds the one your change broke.
So report `SKIP` alongside `PASS` and `FAIL`, always, and treat a non-zero skip
count as an unmeasured population rather than as a footnote.

The reason the skips happen deserves its own look, because it is usually a flag
you added for an unrelated reason.
`R_PROFILE_USER=/dev/null` bypasses renv, which changes which packages are
available, which changes which tests execute --- and none of that is visible at
the call site or in the number that comes back.
Any "skip the environment setup" flag can do this: a `--no-config`, a bare
interpreter, a container built without the optional extras.
Each shrinks what is being measured without shrinking the figure reported, and
each makes the run faster, so the habit reinforces itself.

**A sample can be complete, non-zero, and drawn entirely from the complement of what it was aimed at, when the event of interest could not occur during the window.**
The skip case above at least announces its own gap: a skip count is a number the tool prints, and reading it is the whole of the remedy.
This one prints nothing.
Every observation is real, none is skipped, the count is healthy, and the event the sample was taken to settle was impossible for the duration --- so what came back is a census of everything else.
The reading is what makes it dangerous rather than merely useless: a clean sample is exactly what "the event cannot happen here" produces, and it is also what "the event does not happen here" produces, and those are different claims.
No feature of the output separates them.

So state the event a sample is meant to catch, and confirm the window could have contained one, before reading the result.
Where the event is something you can cause --- a guard you can trigger, a request you can send, a job you can re-run --- cause it inside the window rather than waiting for it, which converts the sample from an observation into a test.
Where you cannot, report the sample as evidence about the population it did enumerate, and say in the same sentence that the target event did not occur in it.

(Measured 2026-09-03, ai-config[#3141](https://github.com/Morrison-Lab/ai-config/issues/3141).
A 240-second `ps` sample captured 20 distinct hook command lines, all from `$HOME/.claude/hooks/` and none from a plugin root, and was read as showing the plugin registration path inert.
`hooks/no-unreviewed-pr.py` never fired during that window --- it fires only with an unreviewed PR open --- so what the sample enumerated is the `settings.json`-registered hooks, and it says nothing about the firings in question.
Both registration paths are live at once, which is why enumerating one of them refutes nothing about the other.
The same session settled which copy fires when the guard is deliberately triggered, by the opposite procedure: `ps -eo args` sampled at 0.05s **while causing the event** named a copy under `~/Library/Application Support/Claude/local-agent-mode-sessions/` that no pass had looked at.
Whether that same copy served the earlier firings is not established, and [`keep-checkouts-fresh`](keep-checkouts-fresh.md) says so where it records the capture --- so the remedy below is "cause the event inside the window", not "one capture settles the question".
That instance is recorded case-specifically in [`keep-checkouts-fresh`](keep-checkouts-fresh.md) and in [`mistake-patterns`](../../memories/mistake-patterns.md)'s Pattern 43 occurrence bullet, both added by [#3267](https://github.com/Morrison-Lab/ai-config/pull/3267).
`keep-checkouts-fresh` already states the observation in one line, in the middle of that incident's account --- "a sample drawn when the event of interest is impossible measures the complement of what it was aimed at, and reports a clean number for doing so" --- and this section deliberately reuses its phrasing rather than inventing a second vocabulary for the same thing.
Both files also carry the remedy in its concrete form --- capture the path with `ps` while deliberately triggering the guard --- so what is added here is the generalized check (name the event, confirm the window could have contained one) and that remedy stated as a rule rather than as one incident's step, in the fragment a reader consults about their own claims rather than about a plugin install.)

- **Do:** name the event a sample is meant to catch, and confirm the window could have contained one, before reading the result.
- **Do:** trigger the event inside the window when you can cause it, rather than sampling and hoping one arrives.
- **Don't:** read a clean sample as evidence the event does not occur, when the event was impossible for the window's duration --- that is the reading the sample gives either way.
- **Don't:** treat a non-zero observation count as answering the skip case's question;
  a sample with nothing skipped can still have enumerated only the complement.

**A different instrument answering a similarly-shaped question is not the population gap above, because there is no shared measurement for either claim to widen.**
Every case in this section so far shares one instrument: a single command was run, and the claim reached past the population that command actually covered.
The branches-versus-refs gap and the pipe-lines-versus-rows gap both come from one `git` or `grep` invocation whose output got mis-described.
This is the case where **two separate instruments** each answer a question shaped like "is this covered?", and a sound statement about one is read as though it settled the other.
Nothing here is even a widening in the sense the rest of this section uses: the two instruments' outputs are not nested, so no single population contains both, and the failure is not noticing that the sentence changed subject entirely between one claim and the next.
This is also the boundary with ["A re-measurement with a different instrument is a second measurement, not a correction"](#a-re-measurement-with-a-different-instrument-is-a-second-measurement-not-a-correction) above.
That section's two instruments read the **same** quantity, so its failure is publishing a changed reading as an error, while this section's two instruments answer **different** questions.

A review can hand you exactly this shape, correctly, and the review's own soundness is what supplies the false credibility.
The finding is impeccable about the instrument it names, and the read-across to a different instrument is a separate claim the review never made and the reader has to supply --- which happens without feeling like an inference, because the second instrument was never named as absent, only as untouched by the first.

(Measured 2026-08-30, while closing out [Morrison-Lab/ai-config#2722](https://github.com/Morrison-Lab/ai-config/issues/2722) in [#2726](https://github.com/Morrison-Lab/ai-config/pull/2726), the follow-up to [#2668](https://github.com/Morrison-Lab/ai-config/pull/2668).
Three review rounds on [#2668](https://github.com/Morrison-Lab/ai-config/pull/2668) correctly reported that `scripts/check-verdict-scan-parity.py`'s fuzz corpus never crosses its vocabulary axes with fenced-code content, so its zero-divergences result said nothing about six fenced-code shapes those rounds had found by hand.
Verifying that those six reproducers behaved correctly on merged `main` settled a third, different question --- the scanner's live *behaviour* --- and answered neither the parity corpus's coverage nor the test suite's.
Reasoning from "the parity corpus doesn't cover this" to "nothing pins this" and adding six regression tests on that premise duplicated tests `main` already carried under different variable names but identical body strings: `fenced_code_comment_forward_reraise` and five siblings, all present on `main` before this incident and confirmed there afterward.
An adversarial-reviewer subagent caught the duplication and the commit was dropped before it was pushed.
The cheap check that would have found the duplicates directly --- grep the suite for the reproducer's distinctive **body** text, not for the name a new test would be given --- was never run, because nothing about a true finding on instrument A prompted a check of instrument B at all.)

- **Do:** name the instrument a coverage claim is about, in the sentence that states it, whenever more than one check in the diff answers a question shaped like "is this covered?"
- **Do:** derive a second instrument's coverage independently --- its own query over its own scope --- rather than inferring it from the first instrument's result.
- **Don't:** read "instrument A doesn't cover this shape" as "this shape is uncovered", when a different instrument (a test suite, a linter, a second corpus) was never itself checked.

Those three rules belong to this case alone, not to the section's standing Do/Don't list.

**A refutation is the same overreach delivered by someone else, and being its target is what suspends the check.**
The paragraphs above treat the claim and the adjacent measurement as authored by one person, so "no preferred direction" reads as a note about mood --- confident or alarmed, approving or retracting.
The mood framing undersells what happens when the neighbouring claim arrives from another party, aimed at something you asserted.
A correction reads as work already done, and the posture it puts you in is the one where running your own check feels like defensiveness rather than diligence --- so the very rigour you would apply to your own claim goes unapplied to the claim replacing it, in the same exchange, within minutes.
Accepting a finding is not exempt from this section's test merely because agreeing feels less like asserting than disagreeing does.

(Measured 2026-09-01--02 on [Morrison-Lab/ai-config#2984](https://github.com/Morrison-Lab/ai-config/issues/2984).
A build log for a Quarto site's CI check carried `Output created: _site/sap-template-revealjs.html` and `_site/sap-template.docx`, cited by a peer session against the claim that the check "never rendered revealjs, so it was silent on the config".
Both lines were real, and neither was about the setting under discussion: they came from a `post-render: Rscript scripts/post-render.R` step, which renders one document, `sap-template.qmd`, that declares its own `format:` block --- exactly the document the project-level setting does not reach.
The measurement established that revealjs output exists in the log.
The claim it was taken to license was that the project-level setting produced it, a different proposition on the other side of a boundary the same log marks (`Running script 'Rscript'` precedes both lines).
The original claim was re-measured and retracted on the strength of that citation, which was the regression: a later review round restored it once the `post-render` step was read.
The Quarto-specific mechanics are proposed in [ai-config#3004](https://github.com/Morrison-Lab/ai-config/pull/3004) --- once merged, they live in `memories/quarto-sites.md`;
this entry is the general one.)

- **Do:** ask which mechanism produced a cited artifact before asking whether the artifact is real, for evidence offered against your own claim exactly as hard as for evidence supporting it.
- **Do:** re-run the check you would run on your own claim before retracting it on someone else's evidence, not after.
- **Don't:** let "this refutes what I said" stand in for "this shows that what I said is not what happened" --- the first is a role the evidence is asked to play, the second is what the evidence would actually have to show.
- **Don't:** read acceptance of a peer's finding as exempt from this section's test on the grounds that agreeing is not asserting.

Those four rules belong to this case alone, in the same way the three above it do;
the section's standing Do/Don't list is the one that follows this paragraph.
[`A correction inherits its instrument`](#a-correction-inherits-its-instrument-so-a-second-reading-is-not-a-check) above reaches the same place from the other direction, governing the retraction itself rather than the evidence offered for it.

**An attribution is a claim like any other, and a verified fact about an artifact does not verify who is on record asserting its opposite.**
The cases above all concern a measurement licensing too wide, or too different, a claim about the same artifact.
This one licenses a claim about a second artifact entirely: which document carries a stale claim, when several sibling documents describe the same fact and only one of them gets it wrong.

Confirming that a file is untouched by a PR settles a fact about the file.
It settles nothing about whether that PR's own body states otherwise, or whether the wrong sentence lives somewhere else entirely --- a sibling PR's overlap section, a brief handed to you, a session's own recollection.
Naming the wrong source is a second, unverified claim riding on the first, and it inherits none of the first claim's soundness because it was never checked at all: the writer never opened the accused document's own text before naming it as the source.

(Measured 2026-09-09 on [Morrison-Lab/ai-config#3434](https://github.com/Morrison-Lab/ai-config/pull/3434).
`get_files` on a sibling PR correctly established that `memories/git-worktrees.md` was untouched by it --- a sound, directly-verified fact.
The sentence built on it named that PR's "own summary line" as the source of an earlier overclaim about the file.
That PR's actual body says the opposite, correctly: "`memories/git-worktrees.md` itself is untouched".
The stale claim was in a different sibling PR's own overlap section, and originated further back in the brief that had listed the file among the first PR's files --- neither of which was checked before the attribution was written.
A coordinator caught it by reading the accused PR's own text.)

- **Do:** open the document you are naming as a claim's source, before naming it --- an attribution is a claim about that document's text, checkable only by reading it.
- **Do:** treat a claim about *who said what* as a separate claim from the fact it stands beside, needing its own check even when the fact is solid.
- **Don't:** infer a document's own wording from a brief, a memory, or a sibling document that describes it --- each of those is a copy, and a copy is not the source.

Those three rules belong to this case alone, in the same way the sets above it do;
the section's standing Do/Don't list resumes below.

**The premise need not be a measurement at all, and a deductively true one
defeats the two-sentence test whenever both sentences are about "where".**

Every instance above starts from something that was measured.
The same gap opens under a premise that was *derived*, and there it is harder
to see, because a derivation carries the word "provably" rather than a figure
a reader can re-run.
The two sentences then have different **properties** for their subject rather
than different subjects, and shared vocabulary hides the switch: a premise
about where a command's shell *stands* and a conclusion about which repository
it *acts on* both read as claims about where the command runs.

Naming the property in each sentence is the whole of the check, and it is
cheaper than the measurement version because no command has to be run:

> The premise establishes that the piece does not change the shell's **working
> directory**.
> The conclusion needs that the piece acts on **this repository**.

Set out that way, the counterexamples are immediate, and both were confirmed
2026-09-15 against `hooks/flag-reset-hard-uncommitted-work.py` on the
[ai-config#1973](https://github.com/Morrison-Lab/ai-config/issues/1973)
branch, whose `_moves_directory` (since renamed `_may_change_repository`)
decided the premise by scanning for `cd`, `pushd`, and `popd`:

```
sh -c "GIT_DIR=<repoB>/.git GIT_WORK_TREE=<repoB> git reset --hard"
sh -c "eval 'cd <repoB>'; git reset --hard"
```

The first changes no directory and changes the repository;
the second changes the directory with no `cd` token in any argv.
Both took the local reading and named the *other* repository's dirty file as
the one about to be discarded.
Filed as
[ai-config#3665](https://github.com/Morrison-Lab/ai-config/issues/3665).

The general form is that a sound derivation establishes exactly one property,
and the conclusion may need a different one that the shared word covers up.
So write the property, not the location, into both sentences.

- **Do:** write the property each sentence is about, not only its subject, when
  the premise is a derivation rather than a measurement.
- **Do:** read a "provably" in a justifying comment as the place to run this
  check, since the word marks a step nobody re-derived.
- **Don't:** accept a shared word --- "where", "which", "the same" --- as
  evidence the two sentences are about one property.

- **Do:** write what the measurement establishes and what you are claiming as
  two separate sentences, and confirm the second does not reach past the first.
- **Do:** measure the illustrating instance separately whenever a verified
  mechanism is illustrated by one, since the mechanism's evidence says nothing
  about which files exhibit it.
- **Do:** name the axis a provenance or freshness check covered, because such a
  check usually settles one axis and is silent about the others.
- **Do:** write the population your command enumerated into the sentence that
  reports it --- branches rather than refs, tracked files rather than files,
  open PRs rather than PRs.
- **Do:** report a test run's skip count in the same sentence as its pass and
  fail counts, and say what a non-zero one excluded.
- **Do:** ask what an environment-bypassing flag removes from the run before
  citing that run as verification.
- **Don't:** let a real measurement lend its credibility to the sentence
  standing next to it --- adjacency in a paragraph is not support.
- **Don't:** treat a retraction as exempt.
  Concluding that something is *wrong* from a measurement that established only
  a *difference* is this same overreach pointed the other way.
- **Don't:** read a correct, complete enumeration as covering the superset it
  sits inside --- completeness is a property of the population the command
  took, not of the one your sentence names.
- **Don't:** cite a green test run whose skip count you did not read --- a
  suite where roughly a quarter of the tests never executed (15 of 58) has
  not reported that they pass.
- **Don't:** treat [`grep-is-not-coverage`](grep-is-not-coverage.md) as a
  rival rule here.
  That fragment is the **null-result** instance of this shape --- a zero-hit search read as evidence about a pattern --- so it is the sharper tool when the measurement returned nothing, and this section is the general form.
  Instance 4 of the first case record below is itself a null result, so both reach it.
  Finding a positive result read as a neighbouring fact is the case only this
  section covers.

See [`metacognitive-monitoring.cases.md`](metacognitive-monitoring.cases.md),
"Five sound measurements, five claims beside them", and, for the case where
the two propositions are a verified **mechanism** and an unverified
**instance** asserted to fall under it, "A mechanism verified, an unverified
population asserted to fall under it".

A second five-instance set, 2026-09-02/04, is recorded there as "One session, five wrong conclusions drawn from artifacts that were all real".
Those five do not all fall under this section --- two are [`verify-the-right-artifact`](verify-the-right-artifact.md) substitutions and one is a plain misread --- and the record is worth reading for what they share instead: in each, the erroneous step felt like *reading* the evidence rather than adding to it, which is what carried every one of them through self-review.

## "Blocked until X" says two things you can check now

A status report said that a check was red "until PR [#1267](https://github.com/Morrison-Lab/ai-config/pull/1267) merges and [#1265](https://github.com/Morrison-Lab/ai-config/pull/1265) syncs `main`" ([ai-config#1492](https://github.com/Morrison-Lab/ai-config/issues/1492)).
The check was already green.
PR [#1267](https://github.com/Morrison-Lab/ai-config/pull/1267) held exactly what `main` already had, so merging it would have changed nothing.
The sync was not needed either, because the check reads the merged result and not the branch.
The future tense made all of this look like a schedule instead of a claim.

- **Do:** before you write what will clear a blocker, read whether it still blocks, and what the named remedy would change (`git diff --stat origin/main <branch>`, or the condition the check tests).
- **Don't:** repeat a blocker from an earlier report without reading its state again.
