# Mutation-test an instrument, and read each outcome

A mutation sweep shows whether a test can fail.
These rules cover confirming a mutation reached the file, reading a survivor,
and the outcomes a sweep can produce that look like coverage but are not.

Split out of [`algorithmatize-checks.md`](algorithmatize-checks.md) (ai-config#6821); read that fragment for the rule these apply.

## Confirm a mutation reached the file by its CONTENT, and never by `git diff`

A mutation applied by string replacement can silently fail to match, so the
sweep has to check that the file changed before reading the suite's verdict.
`git diff --quiet` is the reflex for that and is wrong for the commonest
case: it reports no change for an **untracked** file, whatever you wrote into
it.

The false "did not apply" is not the expensive half.
A harness that skips the suite on that reading usually skips the **restore**
with it, so the mutation stays in the file and the next one is applied on top.
Three mutations then accumulate, every later result is meaningless, and the
run ends with a broken file and a green-looking log.
Compare a hash, or the anchor string's presence, instead.

- **Do:** hash the file before and after, and treat an unchanged hash as a
  harness failure rather than as a finding about the test.
- **Do:** restore from a pristine copy on every path, including the
  did-not-apply path.
- **Don't:** use `git diff` to confirm a mutation on a file the branch has not
  committed yet --- which is exactly when a new instrument is being mutated.

(Measured 2026-09-08 while adding `scripts/resolve-equation-anchors.py`:
three mutations of a new, still-untracked script all read as "did not apply",
all three had in fact applied, and none was restored.
The suite's final run was against a file carrying all three.)

## A surviving mutation is a question before it is a coverage gap

The natural reading of a mutation nothing catches is that the suite is thin
there, and the natural fix is another test.
Both can be wrong at once, and writing the test first hides which.

A mutation also survives when a **second mechanism masks its effect**, and
then the test you add to kill it either passes vacuously or asserts on the
wrong observable.
Diagnose the survivor before treating it: run the mutated code on the
discriminating input and look at the intermediate state, not just the output.

The distinction matters beyond the test, because a survivor of this kind
usually means a comment somewhere overstates what the mutated line does.
That comment is itself a claim-bearing artifact, so it wants correcting in the
same commit as the test.

- **Do:** print the intermediate state under the mutation before writing a
  test for it.
- **Do:** assert on whatever the mutation actually changes, which may be a
  structure rather than the reported result.
- **Do:** correct the mutated line's own comment when the diagnosis shows it
  claimed more than the line does.
- **Don't:** add a test that pins the output when the output is provably
  identical either way --- it passes under the mutation and reads as coverage.

(Measured 2026-09-08, same script.
Removing a void-element guard from an HTML tree builder changed no reported
anchor, so the guard looked dead.
It is not: it keeps the tree faithful.
The effect was masked because a generated `eq-anchor-N` id itself begins with
`eq-`, so the next equation's ancestor-walk found it and reused it whether or
not the void tag had reparented anything.
The first replacement test asserted on anchors and passed under the mutation;
the one that discriminates asserts on parents.)

**Before either reading, confirm the suite actually survived --- a mutation
harness needs a negative control of its own.**
The section above asks what a survivor *means*.
This asks whether there was one.
A harness scores each mutant by reading the suite's output, and that reader is
an instrument like any other: key it on a signal the suite does not always
emit, and a suite that went red is scored SURVIVED.
The harness then reports a coverage gap that does not exist.

The failure direction is the unusual one, which is why the rest of this file's
checks do not reach it.
Almost all of them are written against an instrument failing toward **clean**.
This one fails toward **alarm**: it invents an untested behaviour, and the work
that follows --- a test for something already tested, or worse, an edit to code
the suite was guarding correctly --- all looks like diligence.
Nothing about a SURVIVED verdict invites the question either, because a
survivor is exactly what the harness was dispatched to find.

[`batch-merge-and-resolve`](batch-merge-and-resolve.md) already states the
general form: any sweep needs a negative control, run first, because a zero
matrix is indistinguishable from a detector that never ran.
A mutation harness is such a sweep.
Its negative control is the **unmutated** tree, run through the same scoring
path, which must report SURVIVED.
An unmutated run scored CAUGHT means the scorer is keyed on something other
than the suite's verdict;
a deliberately-caught mutation also scored SURVIVED means it is keyed on
nothing at all.

Prefer the suite's **exit status** to a grep of its stdout, for the reason this
file's "Reading an instrument's PROSE instead of its exit status, generalized
past the PR checker" section gives about every other instrument here: the prose
is written for a human and the status is the stable interface.
A grep for a phrase additionally narrows the population without saying so, to
whichever test paths happen to print it.

- **Do:** score each mutant on the suite's exit status, not on a string in its
  output.
- **Do:** run an unmutated control through the harness's own scoring path
  before reading any SURVIVED verdict, and report that the control came back
  SURVIVED alongside the results.
- **Don't:** treat a SURVIVED verdict as a finding about the suite until the
  harness has been shown able to report CAUGHT.
- **Don't:** key a scorer on output only some of the suite's cases emit --- a
  table-driven case's progress line is not the suite's verdict.

(Measured 2026-09-17 on
[ai-config#3692](https://github.com/Morrison-Lab/ai-config/pull/3692).
An ad-hoc harness written to mutation-test
`hooks/no-clean-stop-with-live-agent.py` detected a caught mutation by grepping
the suite's stdout for a string only its table-driven cases print.
Removing a sentinel scored SURVIVED while the suite had in fact gone red,
producing a false "this behaviour is untested" verdict.
Re-keying the scorer on the suite's exit status, and running an unmutated
control through the same harness to confirm it reported SURVIVED, corrected it;
the finding and both halves of the fix came from an `adversarial-reviewer`
dispatch and were accepted in `f947dc94`.
Reported by that session rather than re-measured here --- the harness was
ad-hoc and is not in the tree.
The generalization past this one harness to any sweep's scorer is
[`batch-merge-and-resolve`](batch-merge-and-resolve.md)'s, restated for the
mutation case.)

**The positive control is the half that actually catches a harness whose
suite never ran, and it is the half easiest to skip.**
The section above prescribes both controls and gives the reason for each.
In practice the unmutated control is the one that gets run, because it is
the one already in front of you -- and it cannot see this failure at all:
a harness that never runs the suite scores the unmutated tree SURVIVED,
which is exactly what a healthy harness reports.
The control passes, and every mutant then reads as a coverage gap.

A whole sweep of zeroes is the tell.
Read it the way a CLUSTERED baseline failure is read -- as a question about
the harness before it is a question about the suite -- because a real suite
is never uniformly blind, and the odds that ten unrelated mutations all
survive are worse than the odds that the scorer is broken.

Measured 2026-09-24 on `Morrison-Lab/ai-config`'s own hook suites, which
take the hook path as `sys.argv[1]`.
A harness copied from a working one invoked `[sys.executable, SUITE]` and
dropped the path, so every run died with `IndexError` before a single case
executed.
The scorer collected lines beginning `FAIL`, found none in a traceback, and
reported `kills 0` for all four mutations -- including one that removes the
guard under test outright.
Passing the path turned that same mutation into `kills 5`.

- **Do:** run a mutation you KNOW the suite catches through the harness
  before reading any survivor, and report that it came back CAUGHT.
- **Do:** read a sweep in which nothing is caught as a harness fault until
  shown otherwise.
- **Don't:** treat the unmutated control as sufficient -- it agrees with a
  harness that never ran the suite.
- **Don't:** copy a harness between suites without re-checking how the new
  suite is invoked, since a missing argument fails before any case runs and
  looks identical to a suite that guards nothing.

## An attribution claim in a guide-for-future-edits comment is settled by mutation, not by re-reading it

"Test the instrument against the incident that prompted it, verbatim"'s closing **Don't** governs a comment claiming *what* a matcher matches.

**That remedy has a precondition worth naming, because a comment gives no sign
of which side of it a claim sits on.**

- **Do:** verify a "which guard handles which case" comment by removing the
  guard and confirming the case flips, before committing the comment.
- **Do:** measure instead of mutating when the comment credits the environment
  rather than a clause you wrote.
- **Do:** re-run that mutation when a reviewer disputes the attribution, rather
  than re-arguing it.
- **Don't:** treat a guide-for-future-edits comment as exempt from
  fact-checking because it is documentation --- it is a claim-bearing artifact.
- **Don't:** settle a mechanism attribution by plausible reasoning; a
  reasoned-but-wrong one reads exactly like a correct one.

**Second occurrence, 2026-09-02 on `Morrison-Lab/gha#811`, where the disputed
part of the attribution was an EXIT CODE.**
The Do lines above already prescribe the remedy.
What is new is the tell, because an exit code reads as a detail of the
assertion rather than as an attribution claim, so the fact-checking exemption
this section denies to comments gets granted to it silently.

See [`algorithmatize-checks.cases.md`](algorithmatize-checks.cases.md),
"A mutation rationale that named the wrong exit code".

**Running the mutation is not the check, because the rule above asks WHETHER
the case flips and a comment can be wrong about WHICH WAY.**

- **Do:** read a mutation's before/after pair back against the prose it
  supports, in the commit that ships both.
- **Do:** state a direction in the vocabulary the pair uses --- over-block or
  fail-open --- so the sentence and the fixture are comparable at a glance.
- **Do:** grep for the direction claim once one instance is wrong; it is
  usually written down more than once.
- **Don't:** count a green mutation as having verified the attribution --- it
  establishes that something flipped, which is the weaker half.
- **Don't:** reach for a fresh experiment when a reviewer disputes a direction
  before checking whether your own fixtures already record it.

See [`algorithmatize-checks.cases.md`](algorithmatize-checks.cases.md),
"A mutation whose recorded direction contradicted the comment beside it".

## A review flagging an overclaimed check is a prompt to build it, not to soften the claim

The sections above are about an instrument you already decided to build.

**Then prove the new guard is non-vacuous by isolating the injected fault to a
shape only it reaches.**

- **Do:** ship the committed guard the prose describes when the property is
  real, so the finding resolves by addition.
- **Do:** state plainly when a property is a genuine one-off, and delete the
  claim then.
- **Do:** isolate a non-vacuity fault to a shape only the new guard reaches,
  or run it alone, so the failure is attributed to the right test.
- **Don't:** default to deleting an overclaiming sentence because it is the
  smaller edit --- that discards the instrument the finding asked for.
- **Don't:** read a suite that aborts on an injected fault as proof the *new*
  guard caught it; an earlier case may have.

**A guard whose condition ANDs several clauses masks its own mutation test the
same way, one level in.**

**The harness that performs those mutations needs the same scrutiny, because a
mutation it could not apply looks exactly like one the tests caught.**

- **Do:** verify each mutation changed the artifact before scoring its result,
  and surface an inapplicable mutation as its own outcome.
- **Do:** rebuild an alternation from its parsed members when mutating one, so
  position and substring overlap cannot silently no-op the edit.
- **Don't:** score "the tests still passed" as a pass without knowing the
  mutation applied --- an unmutated clause passes for the wrong reason.
- **Don't:** trust a single-sided delimiter token to reach every alternative;
  it reaches every one but the end the delimiter is missing from.

**There is a fourth outcome, and the differs-from-original assert above cannot
see it: a mutation that applies cleanly and is UNFAITHFUL.**

- **Do:** assert the mutant is faithful --- that what it compares against is a
  real member of the set it names --- on top of asserting it differs from the
  original.
- **Do:** build a mutation from a raw literal or a written file, not through a
  nested-escaping heredoc.
- **Don't:** read `SyntaxWarning: invalid escape sequence` as naming the broken
  escape; it names a surviving sibling, and the corrupted one is silent.
- **Don't:** treat "the artifact changed" as "the intended mutation applied" ---
  a corrupted mutant differs from the original too.

**A fifth outcome, which both asserts above pass: a mutation that substitutes a
DERIVED value for its source measures nothing, and scores a clean zero.**

- **Do:** trace a mutant's replacement to its assignment and confirm it is not
  derived from the value it replaces, before recording the mutation's score.
- **Do:** mutate the call site, or wherever the undeepened input still exists,
  when the two candidate values inside the function are not independent.
- **Do:** treat a zero from a mutant you have not provenance-checked as
  unmeasured rather than as evidence of redundancy.
- **Don't:** read "the mutation applied, and the mutant is faithful" as "the
  mutation tested something" --- both asserts above pass on a vacuous mutant.
- **Don't:** pick a replacement by name similarity; the names that read as
  sibling stages of a pipeline are the ones most likely to be ancestor and
  descendant.

**A sixth outcome, and the only one that runs the other way: a mutant that
FAILS for a reason other than the mutation.**

**Location is the usual culprit, and mutation is what puts you in a strange
one.**

**The discriminator is an unmutated copy run from the same location**, and it
costs one command.

- **Do:** run an unmutated copy from the mutant's own location, and treat a
  shared failure as evidence about the location rather than the mutation.
- **Do:** read the mutant's failure message against the change you made, and
  distrust any failure that does not name it.
- **Don't:** score a mutant as caught because the harness recorded a non-zero
  exit --- the asserts above all inspect the mutant, and none inspects where it
  ran.
- **Don't:** treat moving the mutant to a scratch directory as inert; it
  changes the working directory, the module search path, and possibly the
  interpreter, all silently.

**A seventh outcome belongs to the MATRIX rather than to any mutant: a real
failure reported under the wrong mutation's name.**

- **Do:** run each mutation in its own fresh scratch directory, rather than a
  shared one restored between rows.
- **Do:** re-run a surprising row alone before believing it --- an isolated run
  is the cheapest second opinion a matrix has.
- **Don't:** read a matrix's per-row test names as attributable because its
  control passed and its counts look right; misattribution moves the name and
  leaves both intact.
- **Don't:** spend the round diagnosing shared harness state when isolation
  deletes the failure mode outright.

See [`algorithmatize-checks.cases.md`](algorithmatize-checks.cases.md),
"A shared scratch directory reporting one mutation's failure under another's
name".

**Both outcomes above assume the control PASSED, and the case that bites is the
one where it did not.**
The seventh's last Don't warns against reading per-row names as attributable
*because* the control passed; nothing yet says what to do when it plainly did
not.
Measured 2026-09-17: a matrix reported 15 of 17 mutants KILLED over a control
line reading `88/97 cases passed` rather than `All 97`.
With nine standing failures, a row's KILLED means only "not all cases passed",
which every applicable mutant satisfies trivially --- so the column carried no
information about any mutation, while reading exactly like a strong result.

That is a placement problem as much as a reading one.
The control is one line, the verdicts are seventeen, and the table looks more
authoritative than the line above it --- which inverts what each is worth,
since the control establishes the run's VALIDITY and the table carries only its
content.

Two cheap instruments, neither of which the outcomes above imply:

- Print the control again at the END of the matrix, not only at the start.
  A restore that corrupts the copy mid-run is invisible to an opening control
  by construction, and that is exactly how one matrix left a mutant written
  back permanently.
- `sha256sum` the copy's subject file against the checkout's before starting,
  and treat a mismatch as a corrupted copy rather than as a diff to explain.

- **Do:** read the control line before any verdict, and discard a run whose
  control is not a full pass rather than interpreting it.
- **Do:** print the control at both ends of the matrix.
- **Don't:** report a kill count from a run whose control failed --- it is not
  a weaker result, it is not a result.

A row reporting that a replacement string was not found is a second reason to
look at the copy, though not on its own evidence of corruption: a mistyped
anchor is the commoner cause, and
[`algorithmatize-checks.cases.md`](algorithmatize-checks.cases.md)'s fourth
outcome records one arising from a `repr()` mismatch.
Check which before concluding either.

**One more belongs to the matrix, and it is not an outcome but the matrix's own
PASS CONDITION: a case that flipped for a reason other than the clause.**

Every outcome above asks whether a mutation applied, was faithful, or was
credited to the right row.
This asks what a row has to observe before scoring itself caught, and "did any
case fail" is the wrong answer.
Where the clauses run in sequence rather than as one condition, an earlier
stage can reject the case written for a later clause before that clause is
ever reached, so mutating it changes nothing for its own case while an
unrelated case flips and the row reports caught.

- **Do:** designate, per mutation, the one case that must catch it, and score
  the row on that case failing rather than on any case failing.
- **Do:** read a case that survives a mutation aimed at a clause it never
  reaches as an unmeasured clause rather than a robust one.
- **Do:** delete the clause a negative case is written for and confirm the
  input is then ACCEPTED, at the moment the case is authored --- if it is still
  rejected, an earlier stage is doing the work and the case measures nothing.
- **Don't:** accept "some case flipped" as "the case written for this clause
  flipped" --- those come apart wherever the clauses are stages.
  (Measured on `Morrison-Lab/gha#571` and `#574`, whose `CLAUDE.md` records it:
  "a guard that rejects for a second reason -- a missing file, an empty value, a
  type check -- fails the input whether or not the alternative under test
  exists."
  This is the INPUT-side twin of this file's "The same collision reaches the
  ASSERTION, not only the mutation, and there it makes the whole test vacuous":
  there the needle already occurs elsewhere in the unfixed artifact, so the
  assertion passes on that pre-existing occurrence; here an earlier rejection
  point keeps the input rejected instead.
  Both are a case passing for the wrong reason, by different mechanisms.)
- **Don't:** infer coverage from a matrix whose rows all read caught; the count
  is a fact about the rows, and only the identity check makes it one about the
  clauses.

**A third mechanism lands on the same shape from neither side named above: a test's own assertions can differ in sensitivity to one mutation, and the insensitive one is satisfied by a DIFFERENT failure the mutant produces, not by a pre-existing needle or an earlier rejection stage.**

Removing an empty-`--reference`-document guard left one of the test's two assertions unchanged: `rc == 1` still holds, because a run with no guard still exits 1 --- now by flagging every nesting triple in the document as novel, which is exactly the false-positive flood the guard exists to prevent, rather than by the guard's own refusal.
The exit-code assertion cannot tell those two causes apart.
Only the message assertion, plus a check that `novel-nesting` does not appear in the unmutated output, turned red.
This is a third route to "a case passing for the wrong reason", alongside the pre-existing-needle and earlier-rejection-stage routes above, and it needs the same remedy the `Do` line already states: designate, per mutation, the one assertion that must fail, and score the mutation on that assertion rather than on whether any assertion in the test changed.

- **Do:** when a test carries more than one assertion on a single mutation, name the discriminating assertion before running the mutation, and score on that assertion alone.
- **Don't:** read a test as having caught a mutation because the test as a whole failed;
  an exit code a different, unrelated failure path can also produce is not evidence about the removed clause.

(Measured 2026-09-09: a guard refusing an empty `--reference` document was pinned by an `rc == 1` assertion and a message assertion.
Removing the guard left `rc == 1` true either way, and only the message assertion --- together with the absence of `novel-nesting` in the mutant's output --- discriminated the mutation.)

**Generalize past mutation: a harness needs a self-check against a quantity it
did not compute.**

- **Do:** have a harness compare at least one figure against a quantity produced
  by something other than itself, and fail loudly on disagreement.
- **Don't:** debug the artifact first when a harness reports a uniform or
  otherwise surprising result across a corpus whose members vary --- suspect the
  harness.

**An eighth outcome belongs to the FIXTURE rather than to the mutant or the
matrix: the mutation applied faithfully, its own designated case ran, and a
SIBLING member of the same alternation produced the same observable anyway.**

Every outcome above asks whether a mutation applied, was faithful, or was
credited to the right row.
The pass-condition entry directly above asks a nearer question still --- whether
the case that flipped is the one written for this clause --- and answers it by
designating that case per mutation.
**This one starts where that remedy ends, and the two are easy to conflate
because both end in a row that scores clean.**
There, the designated case is never reached, so the clause is unmeasured and
the fix is to score the right case.
Here the designated case IS reached and the clause IS exercised; the row scores
clean because a sibling clause produces the same result for the same input.
Scoring a different case cannot help, because the case is already the right
one.
The fix is a different input.

The shape is a chain of alternatives that all guard one property --- a
redaction pipeline, a validator running several patterns, a dispatcher trying
matchers in order.
Any input written the natural way tends to satisfy more than one of them, so
deleting the clause you meant to test changes nothing observable and the row
scores clean.
It reads as redundancy, which is the dangerous misreading: the honest reading
is that the clause is untested.

**The natural fixture is the trap, and writing a better one is not obvious
in advance.**
A credential in an `Authorization:` header is caught by a header pattern
whatever vendor prefix it carries; the same credential in URL userinfo is
caught by a userinfo pattern.
Both are the *realistic* way to write the case, which is why the fixture gets
written that way and why the confound survives review.

**Its own detector is the mutation sweep, run across every clause rather than
the one you changed.**
A single mutation looks fine; the matrix is what shows one row silently
passing while its neighbours fail.
Read a row that stays green when its clause is deleted as a fixture problem
first, before concluding the clause is redundant.

- **Do:** construct each fixture so that exactly one clause can match it, and
  confirm by deleting that clause and watching only its own row go red.
- **Do:** sweep every clause, not only the ones a change touched --- the sweep
  is what exposes a pre-existing clause that no fixture reaches.
- **Don't:** read a clean row as evidence the clause is redundant; the same
  observation is produced by a fixture that never reached it.
- **Don't:** trust a fixture written the realistic way --- realism is what
  makes it reachable by several clauses at once.
- **Don't:** reach for the pass-condition entry's remedy here; designating the
  case per mutation is already satisfied, and the sibling still absorbs it.

(Measured on `Morrison-Lab/gha#548`, 2026-08-21, three times in one session on
one chain, across two rewrites of the fixture set --- the first relocating the
confound, the second finally removing it.
An Anthropic-key fixture written as `Authorization: Bearer sk-ant-...` passed
with the `sk-ant-` pattern deleted, because a generic header pattern caught it.
The GitHub-token fixture beside it, written the same way, passed with the
`gh[pousr]_` pattern deleted, for the same reason.
Rewritten into URL userinfo, that same fixture passed with `gh[pousr]_` deleted
again --- now because the userinfo pattern caught it.
Rewritten once more as a bare file write, both isolated.
The same sweep showed a pre-existing `github_pat_` pattern --- a second regex,
distinct from the `gh[pousr]_` one above --- that no fixture reached at all:
deleting it turned nothing red, and it had been shipped that way.)

**The remedy above is a different INPUT, and there is a sibling case where no
input exists: the clause changes an intermediate value the assertion never
reads.**

There, deleting the clause leaves the observable unchanged because a sibling
clause produces the same observable for that input, so a fixture only one
clause can match repairs it.
Here the clause does not decide the observable at all.
It sets a span, an index, an extent --- something a later step consumes ---
and the final verdict is reachable by a path that does not depend on it.
No fixture separates the two, because the separation the assertion looks for
does not exist in the quantity the assertion reads.

The two are indistinguishable from one clean row, and one reading separates
them: search for a differing input over the **verdict**, at scale, and see
whether the search finds any.
A handful of differences is the case above, and a better fixture fixes it.
A flat zero over a large search means the clause does not control the verdict,
and the fix is to change what the assertion reads rather than what it is fed.

Measured on [ai-config#3635](https://github.com/Morrison-Lab/ai-config/pull/3635)'s
pre-merge gate and closed by
[#3682](https://github.com/Morrison-Lab/ai-config/pull/3682), over the
delimiter-only blanking in `hooks/no-unauthorized-merge.py`'s `_depth_view`:

```
else -> pass                                   343/343   (0 WRONG)
else -> _blank(view, lt_idx, body_start + 1)   343/343   (0 WRONG)
```

Deleting the clause outright and mis-sizing it by one character each passed the
whole suite.
Reinforced beyond the suite, `pass` produced 0 verdict differences over 200,000
targeted strings against 2 span differences over 20,000, and the off-by-one was
wholly indistinguishable over 20,000.
Four cases had been written for exactly this route, and all four were verdict
cases, so all four passed with the clause deleted.

**Those zeros bound the search that produced them, and an earlier version of
this passage read them as bounding the clause.**
It said "no verdict case would have pinned either mutation, however the input
was chosen", which is false.
Re-running the same two mutants against a differently-generated alphabet found
a verdict difference for each:

```
40,000 strings, seed 7    pass: 1 difference   body_start + 1: 0
60,000 strings, seed 99   pass: 0              body_start + 1: 1
```

So a distinguishing verdict input exists for both, at something like one in
fifty thousand against a generator neither search was tuned for.
That does not restore the verdict case as the remedy --- an input nobody can
write on purpose, and that 200,000 targeted strings failed to surface, is not
a fixture --- but it changes what the zero licenses.
It says the assertion reads a quantity the clause barely controls, not one it
provably cannot control, and only the first of those is something a search can
establish.
The remedy is the same either way, which is why the overclaim survived: it
changed the argument's strength and not its conclusion.

The rule was already written down, in the same suite file, heading the
scanner-level assertions a few hundred lines below those four cases
(`hooks/test-no-unauthorized-merge.py`, the comment at the
`scanner-level assertions` banner), which is why it is worth quoting rather
than paraphrasing:

> These assert the SPAN rather than a verdict, because a span is what the
> clause changes and a verdict can be reached by a different route.

The fix took two span checks rather than one, because no single probe separates
both mis-sizings, and both probes came out of a differential search over 120,000
random token strings rather than from construction.
Each row moved from 343/343 to 345/346 with one case wrong.

- **Do:** name the quantity the clause changes, and assert that quantity,
  before writing a case for it.
- **Do:** read a flat zero from a large verdict-level search as evidence that
  the assertion reads the wrong quantity rather than that the fixture is weak
  --- while stating the alphabet and the count, since a differently-generated
  search can still turn one up.
- **Do:** pin a clause that can be mis-sized in two directions with one probe
  per direction --- a probe that catches deletion need not catch an off-by-one.
- **Don't:** answer a clean row by writing more cases of the same kind;
  four verdict cases pass exactly as one does when the clause controls no
  verdict.
- **Don't:** read a comment in the suite naming the right assertion target as
  evidence the cases follow it --- here the comment was correct, sat in the
  same file, and the four cases written for the clause were verdict cases
  anyway.
- **Don't:** promote a zero into "no input could have pinned this";
  the search bounds itself, and the sibling entry above --- which says to
  suspect the fixture first --- is what that promotion quietly inverts.

**A ninth outcome, and the cheapest one to rule out first: the mutation
edited the WRONG occurrence of the matched text.**

A non-global substitution --- `perl -0pi -e 's/OLD/NEW/'` with no `g`,
or a `sed` call missing the `g` flag --- edits the first match in the
file.
When the same literal string also appears in a nearby comment or
docstring, the edit can land there instead of in the code, and the
file changes exactly as expected while the construct under test never
moves.
Outcome four already names the general shape --- "the artifact
changed" is not "the intended mutation applied" --- and this is the
specific, easy-to-miss way that gap opens in practice.

- **Do:** print the mutation's own diff and confirm the changed line
  is the construct you meant, not a comment or a sibling occurrence.
- **Do:** anchor a mutation on the code's own syntax --- a line
  number, a unique surrounding token --- rather than on a bare
  substring the file also carries in nearby prose.
- **Don't:** trust a `diff -q` or byte-count check that the file
  changed; that answers a different question than "did the right
  line change".
- **Don't:** assume a non-global substitution reaches the occurrence
  you meant just because the pattern is unique across the file's
  code --- it may not be unique across the file's text.

(Measured 2026-08-21 on `Morrison-Lab/gha#576`.
A mutation targeting a check's enforced value used a non-global
substitution.
The same literal string also appeared in a prose comment earlier in
the file, and the substitution rewrote the comment instead of the
code.
A `diff -q` guard confirmed the file had changed and did not catch
the miss.)

**An anchor's uniqueness is a property of the whole file's text, and the
sibling occurrence that defeats it most often is the same line indented
deeper.**

The case above is about a code string colliding with prose.
The collision that survives "anchor on the code's own syntax" is between two
pieces of code: leading whitespace makes a shallower-indented anchor a
**substring** of its own deeper-indented twin, so `"        if X:"` is found
inside `"            if X:"` and a `str.count` over the file returns 2.
Nothing about the anchor looks ambiguous, because it was copied verbatim out
of the one function it was meant for --- and reading that function is exactly
what cannot settle the question.

The failure direction depends on whether the harness asserts uniqueness.
Where it does, the run aborts with a count of 2 and costs a minute.
Where it does not, the substitution silently edits whichever occurrence comes
first, which is the same wrong-line outcome as the prose case and just as
invisible.

Extending the anchor by one following line is usually enough, and it is the
cheap fix precisely because the twin lines diverge immediately after the
shared one.
Do not fix it by trimming the anchor's leading whitespace, which widens the
match rather than narrowing it.

- **Do:** count the anchor's occurrences over the whole file before using it,
  and extend it with a following line until the count is 1.
- **Do:** suspect an indented twin first when a code anchor is not unique ---
  a nested version of the same guard, the same early return in a sibling
  branch.
- **Don't:** treat an anchor as unique because the function it was copied from
  contains it once.
- **Don't:** strip an anchor's indentation to make it match; that is the
  mechanism of the collision, not a workaround for it.

(Measured 2026-09-14 in `hooks/test-no-clobbering-push.py`, whose mutation
anchors are matched with `str.count`: an anchor taken from a helper at
8-space indentation also matched the same line at 12 spaces elsewhere in the
file, and the harness stopped with a count of 2.)

**The second cause is your own refactor, and it ends the anchor's EXISTENCE
rather than its uniqueness.**

The indented twin above is a collision the file already contained, so a count
taken at authoring time would have caught it.
Extracting a helper is the opposite failure and wants stating separately,
because the counts run in opposite directions and so do the silent
consequences.

Lifting a loop out of two callers **re-indents it**, so an anchor copied from
either caller now matches **nothing**.
Measured across the extraction
([ai-config#3645](https://github.com/Morrison-Lab/ai-config/pull/3645),
`ebf0b58d` to `712405f1`), where a lead-word-stripping loop at 8-space
indentation became `_lead_index`'s body at 4:

```
M2_old   in PRE=1   in POST=0
M5_old   in PRE=1   in POST=0
M_new    in PRE=0   in POST=1
```

An earlier version of this section said such a clause "still matches, at the
single surviving site", which is a count of 1 and would not have tripped the
FATAL quoted below (ai-config#3677 review, finding 1).

Where the harness asserts uniqueness this is loud, which is the outcome to
want.
`hooks/test-flag-reset-hard-uncommitted-work.py` stopped with `FATAL: clause
M2_lead_words's anchor is not present exactly once ... (found 0)`.

Without that assertion the failure is not a wrong edit but **no edit at all**:
`str.replace` on a string that does not occur returns the text unchanged, so
the mutant is byte-identical to the original and every case passes.
The clause then reports **zero flips**, which is indistinguishable from the
reading this whole section exists to raise --- "this clause is untested".
A refactor can therefore convert a well-pinned clause into an apparently dead
one, and the evidence for deleting it is manufactured by the same edit.

**What the merge revealed is the more useful half.**
The two clauses had each declared their own set of cases to flip.
Merged, the two sets turned out to be the flips of one mechanism, and the
surviving clause declares their union --- so while the duplication existed the
clause table was reporting one mechanism as two, each half understating its
reach.
That is invisible from either clause alone, because each is individually
correct about the copy it names.

- **Do:** after extracting a helper, run `python3 scripts/check-mutation-anchors.py`, which lists at once the stale anchors in tables unpacked into `old`/`find`/`anchor`/`edits` and fails on a `.replace` of those names outside a table unless `ALLOWED_SKIPS` names the file, whose anchors it never checks;
  check those files and every other harness shape by hand until [#5742](https://github.com/Morrison-Lab/ai-config/issues/5742) covers them ([#5738](https://github.com/Morrison-Lab/ai-config/issues/5738)).
- **Do:** re-run the mutation harness after extracting a helper, and read an
  anchor-uniqueness FATAL as the extraction reporting itself.
- **Do:** merge colliding clauses and declare the union of their flips, rather
  than re-anchoring one of them to keep two.
- **Don't:** assume an anchor stays unique across a refactor it does not
  appear in --- uniqueness is a property of the file, so any edit to the file
  can end it.

**The same collision reaches the ASSERTION, not only the mutation, and there it makes the whole test vacuous.**

The outcome above is about a mutation landing on the wrong occurrence of a string.
Its dual is a test whose needle is a string the artifact under test **already** carries somewhere else.
The assertion then passes on that pre-existing occurrence, so it passes against the *unfixed* artifact as readily as against the fixed one.
The control that should have turned it red does not, and the test discriminates nothing.

It bites hardest on a guard written throughout in the vocabulary of its own rule, since the phrase that best describes the new behaviour is the phrase the file already uses to explain the old one --- in a docstring, an inline comment, or a message an adjacent branch prints.
A grep sees all three, so it does not matter that only the last is ever printed.
`no-placeholder-reply.py`'s whole-message anchoring, in [`CLAUDE.md`](../../CLAUDE.md), is the shipped form of the same precaution applied to a matcher rather than to a test.

- **Do:** grep the artifact for the needle **before** writing the assertion, and pick one that returns zero hits on the unfixed file.
- **Do:** run the assertion against the pre-fix artifact and confirm it **fails** there;
  a needle that passes both ways is not a test.
- **Do:** scope the assertion to the region the fix touches when a bare needle cannot be made unique.
- **Don't:** choose a needle by quoting the fix's own explanation --- that wording is the likeliest to already appear in a neighbouring branch or docstring.

(Measured 2026-09-02 while adding a hook test for [ai-config#3017](https://github.com/Morrison-Lab/ai-config/issues/3017).
The needle was the phrase `chained AHEAD`, and `git show origin/main:hooks/no-unreviewed-pr.py | grep -n 'chained AHEAD'` returns 6 hits the fix never touches: three docstrings (lines 356, 418, 672), two inline comments (1522, 1550), and the label-exemption message (1917).
So the assertion passed against the unfixed script, and the pre-fix control that was supposed to fail did not.)

**A live guard's own substring needle has the identical failure mode, and it fires on the message that discharges it rather than only on a test fixture.**

The section above is about a test's needle matching the fixture's own pre-existing text.
The same collision reaches a shipped `Stop`/`PreToolUse` hook whenever its trigger phrase is one the corpus has to be able to *discuss*: a guard keyed on a cleanliness phrase fires on the very message that **retracts** an earlier, unsupported use of that phrase, because the retraction has to name the phrase to withdraw it.
The guard is technically correct that the string appears --- it is wrong that the string's *appearance* still means what the guard was built to catch, because the sentence containing it is doing the opposite job: undoing the claim rather than making it.

`no-placeholder-reply.py`'s whole-message anchoring, already named above, is the general answer: match the **whole** stripped message rather than a substring, specifically because this corpus quotes its own banned strings constantly.
The same fix generalizes past that one hook.

- **Do:** anchor a guard's needle on the whole message (or an unambiguous structural position within it), not a bare substring, whenever the corpus must be able to discuss the phrase it flags.
- **Do:** exempt a sentence carrying a first-person negation of the claim ("I never ran ...", "I said X --- I never verified it") from a substring match, when whole-message anchoring is not available.
- **Don't:** ship a guard whose needle is a bare substring of the phrase its own remedy has to use --- the remedy then trips the guard it exists to satisfy.
- **Don't:** assume a guard is safe because its test fixtures don't happen to include a retraction of the guard's own vocabulary;
  write that fixture deliberately.

(Measured 2026-09-02: `hooks/no-incomplete-check-enumeration.py` blocked a message asserting two PRs were "clean by every instrument" on nothing but `gh pr checks` --- correctly, that is the exact short surface the guard exists to catch.
The **next** message retracted it ("I said #3010 and #3029 were 'clean by every instrument' at merge.
I never ran `check-pr-fully-clean.py` on either.") and the same guard, on the same phrase, blocked that retraction too --- twice, across two consecutive turns.
Tracked as [ai-config#3053](https://github.com/Morrison-Lab/ai-config/issues/3053).)

**A tenth outcome: the property under test is enforced at more than
one independent site, and mutating one leaves the others standing
guard.**

The AND-clause outcome earlier in this list covers one shape of this:
a single guard whose clauses are ANDed together, where flipping one
is masked by the rest.
This is the same failure at a coarser grain.
Two separate constructs --- two regexes, a check and its fallback, a
validator and its caller --- can each independently enforce the same
property.
Reverting one leaves the property enforced by the other, and the
suite correctly stays green, which reads as "my mutation did
nothing" when it means "this property has a second guardian I never
touched."

- **Do:** before mutating, grep the file or module for every site
  that could independently enforce the same property, not only the
  one nearest the line under test.
- **Do:** mutate every enforcing site together at least once, to
  confirm the suite depends on the property rather than on any single
  guardian.
- **Don't:** conclude a mutation was inert, or a test redundant, from
  a single-site mutation when the property could plausibly be
  enforced elsewhere.
- **Don't:** read "the two constructs look like they check different
  things" as proof they are independent; confirm it by mutating both.

(Measured 2026-08-21 on `Morrison-Lab/gha#576`.
A line-length property was enforced by two separately anchored
regexes, `PIPE_ROW` and `DELIMITER_ROW`.
Reverting only one left the other still enforcing the limit, and the
test suite stayed green.)

**Second occurrence, 2026-09-02 on `Morrison-Lab/gha#811`**, where a
non-mapping-job guard was declared in both `job_groups` and
`callee_calls`, because both walk the parsed workflow and both need
it.
The Do lines above already prescribe the sweep.
What they do not say is what happens *after* it resolves: the
second site is now known to exist, and the mutation matrix records
scores rather than structure, so the finding has nowhere to live
unless it is written down.

- **Do:** name every enforcing site in a comment at each of the
  others.
- **Don't:** let "the other site still holds" stand as the whole
  record --- it explains the survivor and loses the structural fact
  that produced it.

**An eleventh outcome, and the one a hand-built mutation reaches
first: the edit landed at the intended spot and the surrounding
GRAMMAR absorbed it.**

Outcome four covers a mutant corrupted in transit, and outcome nine a mutant that edited the wrong occurrence.
This is neither.
The occurrence was right, the inserted text is exactly what was intended, and the file parses.
The construct under test nonetheless still does what it did, because the insertion changed what the *neighbouring* code is attached to.

Insertion is the risky operation, and moving a statement is the risky intent.
A move is spelled as an insertion plus a deletion, and only the insertion has a grammar to get wrong.
In an indentation-scoped language the hazard is a block boundary: text placed at loop-body indent immediately above an `elif` re-parents that whole chain, so a guard "relocated past" an earlier branch is still governed by it.
A brace language has the same hazard at a brace, and a template language at a block close.

The result is the worst-reading outcome in this list, because SURVIVED is a publishable finding.
A malformed mutant that crashes announces itself.
This one produces a clean "no behaviour change", which is indistinguishable from a correct negative control, and confident enough to rebut a reviewer with.

- **Do:** read the mutated source **in context** --- the lines above and below the edit, not the diff hunk alone --- before scoring any mutation, and especially before reporting SURVIVED.
- **Do:** treat a relocation as two edits, and confirm the moved statement's new block parent is the one you meant.
- **Do:** prefer an edit anchored on the enclosing structure, such as an AST rewrite or a whole-block replacement, over a string insertion, wherever the language's scoping is positional.
- **Don't:** read "it parses and the suite is green" as "the mutation expressed the change I described" --- a re-parented neighbour does both.
- **Don't:** defend a SURVIVED result against a reviewer's doubt by citing the exit code.
  The reviewer is asking about the mutant, and only the mutant's source answers.

See [`algorithmatize-checks.cases.md`](algorithmatize-checks.cases.md),
"A relocated skip that re-parented an elif chain".

**When a mutation survives, the first hypothesis is that the mutation
was wrong --- mis-targeted, incomplete, or vacuous --- not that the
test coverage is weak.**

The outcomes above are what "wrong" actually looks like: a mutant
that never applied, one that applied to the wrong spot, one whose
insertion re-parented the code around it, one that applied to only
one of several guardians, a fixture a sibling clause absorbs.
Every one of them reads as a coverage gap from the outside, and every
one of them is a defect in the mutation, not in the suite.
Doubting the suite first spends the same effort on the wrong side of
the check and, worse, can end in deleting a test that was fine.

- **Do:** work through the outcomes above before concluding a passed
  mutation means untested code.
- **Do:** re-check the mutation itself is what changed --- fully,
  faithfully, at every enforcing site --- before touching the test.
- **Don't:** weaken, delete, or "improve" a test on the strength of a
  mutation that survived and was never itself verified.

(Measured 2026-08-21 on `Morrison-Lab/gha#576`: this exact
misdiagnosis recurred three times in one review session, on one PR
--- outcomes nine and ten above, plus a third case recorded in
[`fact-check-tests.md`](../coding/fact-check-tests.md#a-predicate-a-fix-adds-needs-mutation-in-both-directions-not-just-reversion)'s
"A predicate a fix adds needs mutation in both directions" section.
Each time the mutation, not the test, turned out to be at fault.)

**Two `MISSED` rows on 2026-08-24, on [ai-config#2185](https://github.com/Morrison-Lab/ai-config/pull/2185), both read as coverage gaps on sight --- one correctly and one not.**
Recording the pair rather than a new outcome, per [`ums`](../../skills/ums/SKILL.md)'s recurrence step, because what separates them is the more useful half.

The first is this entry's thesis.
It fell under the outcome headed "The harness that performs those mutations needs the same scrutiny", whose `Do` is to verify each mutation changed the artifact.
The anchor matched nothing, so the mutation never applied, and doubting the coverage would have been the wrong move exactly as this entry says.

The second is the exception, and it is worth separating rather than folding in.
`ANY_BODY_FLAG_RE` is consulted only for `gh pr review`, so the `-b` and `-m` fixtures went through `POST_RE` and could not observe the mutation aimed at `ANY_BODY_FLAG_RE`.
The mutation was fine and the **suite** was the defect, so the remedy was a new discriminating fixture.
That is the pass-condition entry above, which is explicit that such a case reads as "an unmeasured clause rather than a robust one".

So read this entry's ordering as a **default** rather than a rule, and settle which of the two you have by asking the two questions in order: did the artifact change, and if it did, did the designated case reach the mutated code.
The first separates an inapplicable mutation from everything else;
the second is the pass-condition entry's own identity check, and it is what separates a faulty mutation from a suite that cannot see a good one.

The one thing worth adding is **when** to check the anchor.
It carried escape sequences and did not match the file's own escaping, which is the failure [`heredoc-backslash-collapse`](../coding/heredoc-backslash-collapse.md) already covers --- read it for the mechanism, the remedy, and the platform caveat.
What that section does not say is that a mutation harness is where the check has to move earlier.
There the tell is a match that inexplicably fails, and you react to it;
here the same failure produces a green suite and a `MISSED` row that reads as a finding, so nothing prompts a reaction at all.

- **Do:** print `repr()` of a mutation anchor carrying escape sequences, and confirm it appears in the file, **before** running the mutation rather than after a match surprises you --- the fourth outcome's `Do` above already says to build the mutation from a raw literal or a written file, and this is the check for an anchor that reached you through a transport you did not choose.
- **Don't:** open a `MISSED` row by asking what the fixture failed to cover --- that is the second of the two questions above, and asking it first is what misread the row that belonged to the first.

**A component that stops failing under mutation is a question, not a cleanup.**

- **Do:** treat a zero mutation score on an existing component as a missing test
  case, until a search for its remaining role comes back empty.
- **Do:** run that search at the moment the score drops, since the guard you
  just added is what made the component look redundant.
- **Don't:** delete a component because mutating it no longer fails the suite
  --- that is the suite describing itself, not the component.

**When the artifact is a GUARD, an empty search is still not licence to delete.**

- **Do:** record a measured-dead guard component in a comment naming the
  measurement, and flag its removal as a separate reviewable simplification.
- **Do:** treat a suite the current round is fixing as unusable evidence about
  what that suite's guard no longer needs.
- **Don't:** delete a redundant path in a guard on suite evidence alone --- for
  ordinary code a wrong deletion costs a failure, and for a guard it costs a
  silent fail-open.
- **Don't:** read this as licence to keep every dead branch; the exemption is
  for guards, where the failure mode is silence, not for code generally.

**What "on suite evidence alone" leaves open is what DOES license the
deletion: a reachability argument read off the code.**

The two sections above already name two ways out --- a role search that comes
back empty, and flagging the removal as a separate reviewable simplification.
What neither supplies is the strongest evidence available, and the difference
is worth stating because it changes what you are allowed to conclude.
The settling evidence is not another run.
It is a statement about the two clauses that holds for every input --- when an
earlier clause returns on every value but one, a later test for that value can
only ever see the value it admits --- and that is checkable by reading, does
not depend on which fixtures exist, and survives the suite changing underneath
it.

Measured 2026-09-14/15 on `hooks/no-clobbering-push.py`
([ai-config#3645](https://github.com/Morrison-Lab/ai-config/pull/3645)).
A round added `_retires_override`, which returns True for every override value
other than `1`, ahead of the recording loop's own `value.strip() == "1"` test.
That made the second test unreachable, and mutating it away left the suite at
89/89 --- that branch's own definition of an untested clause.
Reading the pair gave the reason the score could not move, so the clause was
removed and a comment in its place records the argument beside the score.

The stranding is worth separating from ordinary dead code, because nothing
about it resembles a deletion.
No line changed shape, nothing was removed, and a duplicated value test reads
as defence in depth --- the shape a reviewer is least likely to question.
Only re-running **every** clause after the fix, rather than the clauses the fix
edited, puts the row in front of you at all.

- **Do:** re-run the whole mutation matrix after a round that adds a clause,
  not only the clauses that round touched.
- **Do:** delete a stranded clause on a reachability argument you can state in
  one sentence about the earlier clause, and record that argument where the
  clause was.
- **Don't:** read a duplicated test as defence in depth --- if an earlier
  clause already returns on everything it excludes, the duplicate sees only
  the admitted value.
- **Don't:** leave a clause measured dead and unexplained because the guard
  exemption above forbids deleting on suite evidence; supply the argument
  instead.

**The dual of those two sections: a case labelled NON-DISCRIMINATING is a claim
about the current clause set, not about the case.**

**Such a label is worse than no label, because it instructs the next reader not
to count the case.**

- **Do:** re-run the mutation matrix over previously-excluded cases whenever a
  clause is added, and correct each label the new matrix falsifies.
- **Do:** name in the label the clause set it was measured against, so a later
  reader reads a measurement with an expiry rather than a verdict.
- **Don't:** read a non-discriminating label as a property of the case; it
  records a measurement against the clauses that existed when it was taken.
- **Don't:** drop an excluded case as dead weight on the strength of its own
  label, without re-running the matrix that produced that label.

See [`algorithmatize-checks.cases.md`](algorithmatize-checks.cases.md),
"A case labelled non-discriminating is a claim about the current clause set".
