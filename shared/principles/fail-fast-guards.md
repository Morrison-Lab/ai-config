# Fail fast in the guards you ship

Split out of [`fail-fast.md`](fail-fast.md) (ai-config#6821).
Read that fragment first: it states the rule and how it applies in code and in checks you run by hand.

## In a guard you ship: partial is worse than absent

Everything in [`fail-fast.md`](fail-fast.md) up to this point concerns a check whose failure
is invisible **at runtime**,
because its failure path prints what its pass path prints.

- **Do:** list every site that performs the guarded operation, then check the
  guard against that list rather than against the site that prompted it.
- **Do:** grep for the operation, not for the guard.
- **Don't:** ship a guard on one of several sibling paths without a comment
  saying why the others need none.
- **Don't:** read a guard's presence in a file as evidence the file is guarded
  --- that inference is precisely what a partial guard supplies for free.

**A review lifecycle can play this failure out one path at a time, which is
the same defect stretched across rounds rather than shipped at once.**

**When the siblings are members of one pattern rather than sites in one file,
the remedy above has nothing to grep.**

- **Do:** treat an alternation, allowlist, or token set as a list of sites, and
  check the fix against every member before committing it.
- **Do:** apply a comment's stated exclusion reason as a predicate to the
  members still present, in the same edit that writes the comment.
- **Don't:** read "grep for the operation" as covering this --- when the
  siblings share one expression, that grep returns the line you are already
  looking at.
- **Don't:** treat a considered comment about a hazard as evidence the hazard
  was handled everywhere it applies; a removal note is the artifact most likely
  to stop the search early.

**The same defect arrives with the members in a LIST and the branch inside the
loop, which this block's "same expression, on the same screen" tell misses.**

- **Do:** grep a guarded loop for `== <literal>`, and turn each hit into a
  whole-collection rule or a named subset.
- **Don't:** read a per-member equality branch as a special case; it is an
  enumeration of one, and the collection it enumerates can grow.

**Widen that last bullet's trigger: any sentence naming a hazard is a
predicate, and the first code it applies to is the code directly beneath it.**

- **Do:** re-read the lines under a hazard comment against the hazard it names,
  in the edit that writes the comment.
- **Don't:** count naming a risk as handling it --- the sentence is a
  specification, and nothing has yet met it.

**When the hazard is a phrase a qualifier can reverse, enumerate the qualifier
classes by which SIDE of the phrase they sit on.**

- **Do:** list the qualifier classes by position --- before, after, within ---
  and cover each with its own case.
- **Do:** treat the after-side conditional as the likely form when the guarded
  phrase is an approval, not as the exotic one.
- **Don't:** read "add a negation guard" as the whole requirement; negation is
  one side, and it is the side that comes to mind first.
- **Don't:** reach for the members-of-one-pattern rule here --- enumerating an
  alternation's members leaves both sides of every member unguarded.

**Getting both sides covered is not the end of it: one side's own BOUNDARY can
encode the negation of the assumption the other side rests on.**

- **Do:** name the corpus property a guard depends on, and check the same diff
  for a boundary assuming its mirror.
- **Do:** distinguish a paragraph break from a wrapped line when defining a
  terminator, since only one of them ends a statement.
- **Don't:** treat a property you argued for two rounds ago as settled for the
  whole guard --- it was settled for the side you were writing then.
- **Don't:** let a boundary definition ride in as an implementation detail; it
  is a claim about the corpus, and it can contradict one you already made.

**A narrowing you argued for on one axis can be undone by an independent clause
on a DIFFERENT axis of the same predicate.**

- **Do:** list every independently-sufficient clause of a predicate you are
  narrowing, and apply the stated reason to each.
- **Do:** mutation-check clause by clause, and read a clause whose removal
  changes no test as a claim about redundancy rather than about correctness.
- **Don't:** treat a narrowing as implemented once the clause on the axis you
  argued about carries it --- a sibling clause on another axis can restore the
  breadth in the same function.
- **Don't:** excuse an over-broad guard as the safe direction when the inputs
  it over-reports are the tool's main use case.

**A rule you write down for one axis does not fire on the sibling axis in the
same function, and having written it is what makes the sibling invisible.**

- **Do:** treat an argument against a first-match reading as a predicate over
  every first-match reading in the same function and module, not only the one
  it was written beside.
- **Do:** re-derive the full set and require the whole set to qualify, which is
  the same ambiguity test the argument already prescribes for its own axis.
- **Do:** check the call site that supplies an argument, since a first-match
  derivation upstream reaches the guard as an ordinary parameter.
- **Don't:** count having written the reasoning as having applied it --- the
  argument is a specification, and only the axis you were thinking about has
  met it.
- **Don't:** reach for the disjunction rule above here; enumerating
  independently-sufficient clauses finds nothing when both conditions are
  necessary and the defect is in how each one's input was computed.
- **Don't:** read the hazard-comment rule as covering it either --- that rule
  sweeps the lines beneath the comment, and those are the lines that already
  comply.

See [`fail-fast.cases.md`](fail-fast.cases.md), "A rule written for one axis
does not fire on the sibling axis".

**One level up from a partial guard: editing state that two consumers share
regresses the consumer you were not looking at.**

- **Do:** enumerate every consumer of a shared object before editing it, and
  check the edit against each.
- **Do:** un-share the state --- a separately-scoped second pass --- when two
  consumers place conflicting demands on it, rather than re-editing it round
  after round.
- **Don't:** read a fix as done when it moves the failure to a different
  consumer of the same object; that is the shared-state loop, not progress.
- **Don't:** assume an edit that fixes one reader of shared state leaves the
  others intact.

See [`fail-fast.cases.md`](fail-fast.cases.md), "One shared abbreviation list
feeding two regex branches".

**The same shape governs an INSTRUCTION, and there the missing half is a step
rather than a site.**

- **Do:** derive a documented procedure's steps from the gate's own conditions,
  and state each as required.
- **Do:** re-read the docs of a fix that removes a silent failure, asking
  whether following them literally reproduces it.
- **Don't:** rely on an adjacent sentence to carry a precondition -- a reader
  who does not want that adjacent path will not read it as applying to theirs.
- **Don't:** treat "the docs mention the trigger somewhere in this file" as the
  precondition being stated.

See [`fail-fast.cases.md`](fail-fast.cases.md), "A documented enabling procedure
naming one of two required steps".

**A protective list and the test that proves it works are one artifact, so
adding a member to the list without adding its probe leaves the new member
outside the very net the list exists to be part of.**

The two lists look nothing alike from the inside, which is why this slips.
Adding the member is the task, and it is complete and correct on its own
terms: the entry is right, the thing is protected, the check passes.
The test file is somewhere else, usually in another directory, and nothing
about the edit points at it.
So the protection appears to be in place, and only the *proof* that it is in
place has a hole -- which is exactly the state a partial guard supplies for
free, one level up.

It is worse than a plain missing test.
A list of this kind is added to precisely when something newly needs
protecting, so the untested member is always the newest and least-understood
one, and a passing suite now reports on every member except the one whose
protection nobody has ever confirmed.

The shape is not specific to any one file.
A `.gitignore` guarding restricted data, a secret-scanner rule set, a
`CODEOWNERS` entry, a lint exclusion, an ignore list in CI: each has, or
should have, a test that asserts the list actually does its job, and each
grows one member at a time.

- **Do:** extend the list's own test in the same commit that extends the list,
  with a probe naming the new member.
- **Do:** confirm the probe fails when the list entry is removed, so it proves
  the protection rather than the file's existence.
- **Don't:** treat adding the member as the whole edit -- the member is
  protected and unproven until its probe exists.
- **Don't:** read a green suite as covering a member added after the suite was
  written; the suite enumerates, and an enumeration cannot grow by itself.

(`ucdavis/bcs#679`, 2026-08-20: `hong/` was added to `inst/extdata/.gitignore`
with no matching probe in `tests/testthat/test-restricted-paths-ignored.R`.
That test is layer 2 of a five-layer protection scheme bcs's `CLAUDE.md`
documents as having been built after a real PHI-and-credential incident on
2026-07-30, and its whole purpose is that a restricted path added without a
matching ignore rule fails CI rather than waiting to be noticed.
The new path sat outside it.
An AI reviewer caught the gap.)

## A guard's discharge fires on positive success, not the absence of failure

The section above is about a guard that runs on too few sites.

- **Over-warn** (guard fires when it needn't) is the **safe** direction.
- **Silent discharge** (guard clears when it shouldn't) is the **dangerous**
  one.

**Once the safe direction is known, it is a property to build the guard around,
not only one to defend it in.**

- **Do:** ask which direction an unforeseen case falls, and prefer the guard
  shape that sends it to the safe one.
- **Do:** pair an inverted pass with the original narrow pass, additively,
  rather than replacing it.
- **Don't:** keep extending an enumeration whose every gap is a silent
  fail-open, when inverting it makes the same gaps loud.
- **Don't:** treat an exclusion set as self-evidently safe --- "this text cannot
  execute" is a claim, and a deferred evaluator falsifies it.

### Measure how each wrong answer decays, and check what the status quo already pays

The two bullets above rank the directions by what each error costs **at the
moment it occurs**: an over-warn is visible, a silent discharge is not.

**Check the counterfactual in the same pass, because the decay you fear may
already be running.**

- **Do:** run each candidate direction forward one extra event, against both the
  changed and the unchanged code, and report all four results.
- **Do:** state what the status quo already pays before offering a cost as an
  argument against a change.
- **Don't:** settle a direction on a persistence argument you have not run ---
  a well-formed mechanism claim about future events is a prediction, not a
  measurement.
- **Don't:** credit a suppression with protection it does not supply; measure
  whether it prevents the recurrence or only postpones one event of it.

**Pricing an over-warn as cheap presumes the warning can be cleared, and the ranking above never says to check that.**
"An over-warn is visible" is right for a guard whose discharge a session can actually take.
A **fail-closed** guard that re-arms every turn and whose discharges the session must not take does not cost one visible event: it blocks, per turn, for as long as the condition holds.
That is not a claim that an over-warn is worse than a silent discharge, which would need a measurement nobody has run;
it is the narrower claim that "visible, therefore cheap" stops holding once the visible thing cannot be cleared.

The case that produces it is specific and worth recognizing in advance: a standing directive forbids the action the guard demands.
Nothing is broken then.
The guard is correct, the session is correct, and if no other discharge exists the two are unsatisfiable together, so no amount of doing the right thing clears the demand.

**An exemption set can be complete on paper and empty in practice, because each path carries a precondition the set does not state.**
That is the failure mode, and it is why "this guard has three exemptions" does not answer the question.
`hooks/no-unreviewed-pr.py` on 2026-09-03/04 demanded a Copilot review while a standing all-repos moratorium forbade one.
Its three paths were derived from the source and each was then unavailable: the `no-ai-review` label the refusal message names did not exist in the repository, so an add would have errored and the path granted nothing;
`ALLOW_UNREVIEWED_REDACTION_PR=1` asserts a redaction that was not true;
and the draft deferral did not apply.
The session was blocked for many turns while doing exactly what a standing directive required.
That is what the pricing above misses: the paths were enumerable, printed, and documented, and the set they formed was still empty.

Two things follow for the author of such a guard.
Write each exemption's **precondition** where the set is written --- a label path is only a path in a repository that has the label --- since a printed exemption reads as an available one.
And prefer a **suppression the guard reads itself**, so that a directive the session must obey does not require the session to improvise an override.
That guard implements one: a dated moratorium constant, chosen over an environment flag because a flag has to be unset by whoever remembers and a date re-arms itself.

Read it as unfinished rather than as a solved case.
The general exemption --- "a standing directive forbids the demanded action", as a first-class condition rather than one named directive --- is **not** implemented anywhere;
[#1709](https://github.com/Morrison-Lab/ai-config/issues/1709) carries it as a suggested fix, and was closed on the strength of the dated constant and reopened on 2026-09-04 (Pacific) when the shape recurred.
The `no-ai-review` label was created shortly after that reopening, in response to it, so the repository now has the path the incident lacked;
read every sentence above about that label as describing 2026-09-03/04 rather than the state a reader checking today will find.
[#3141](https://github.com/Morrison-Lab/ai-config/issues/3141) is the dated constant not suppressing: this repository's copy of the constant read `2026-12-01` and the guard demanded the forbidden request anyway.
The copy captured firing on 2026-09-04 carried an earlier date;
whether that same copy served the 2026-09-03 demands is **not established**, so read the stale snapshot as a mechanism measured for one firing rather than as the incident's cause.
An in-script suppression therefore removes the improvised-override problem and inherits the stale-payload one, where a dated constant fails **open** --- see [`keep-checkouts-fresh`](../workflow/keep-checkouts-fresh.md) for the measurement and for the resolution order that finds the copy actually running.
The "credit a suppression with protection it does not supply" bullet at the end of the list above applies to this remedy as much as to anything it governs.

- **Do:** check each exemption path's precondition, not only that the path exists in the source --- a named label, file, or flag has to be present in the repository the guard is running against.
- **Do:** ask whether the surviving paths are ones a session obeying every standing rule could take, before pricing a fail-closed over-warn as cheap.
- **Do:** give a guard whose demand a standing directive can forbid a suppression it reads itself, rather than relying on an override the session supplies.
- **Don't:** count an enumerated exemption set as a non-empty one;
  three documented paths that each fail their own precondition leave a guard with no correct action.
- **Don't:** count a fail-closed over-warn as one visible event when the guard re-arms every turn;
  it blocks per turn until something clears it.
- **Don't:** read "the safe direction" as meaning a fail-closed guard is free in the case where the safe action is unreachable.

(Tracked as ai-config[#3271](https://github.com/Morrison-Lab/ai-config/issues/3271).)

### A combined result cannot attribute a per-step outcome

The commonest way a discharge fires on false evidence: the guard reads a
**combined result** --- a shell `tool_result` covering several chained
commands, a batched response, any blob spanning more than one action --- and
attributes success to the specific step it cares about.

- **Do:** release a guard only on positive, attributable success; treat every
  releasing path as one class and gate them all on a confirmed result.
- **Do:** mutation-test each term of a release condition, and keep the
  over-warn on any genuinely ambiguous input.
- **Don't:** infer a per-step outcome from a combined result's whole-call
  status.
- **Don't:** trade a safe-direction over-warn for fewer nags --- that is the
  move that grows a silent-discharge hole.

### An identity match with no id must poison rather than guess

The section above governs a **blob** covering more than one action.
This is the neighbouring shape: several actions each produce their own
result, but nothing in the record says which result answers which action, so
the guard has to guess, and guessing by order is a guess that a permission
grant cannot afford.

`hooks/no-push-without-self-review.py` reads oh-my-openagent's transcript
format to find a reviewer's verdict.
OMO's records carry no call id, only a tool name, so the hook paired a
`tool_result` to the `tool_use` that dispatched it by **order alone**,
popping a per-name queue first-in-first-out.
Nothing in the record guarantees results return in dispatch order.
With two `task` dispatches outstanding --- the real `adversarial-reviewer`
and any other subagent also named `task` --- the second one's output was
attributed to the first one's id.
Adversarial review demonstrated a working bypass before the branch had ever
been pushed: dispatch the reviewer, dispatch an unrelated `task`, let only
the second return carrying verdict-shaped text naming the pushed commit, and
the FIFO pop authorized the push with no review having completed.
Nobody has to be attacking for this to fire --- any subagent output that
happens to render an example of the guard's own report format reaches the
same state, and this hook's own source and test file each already contain
such strings.

The fix generalizes past this one hook: **a tool name whose queue is ever
ambiguous is poisoned for the rest of the transcript.**
The moment a second use of that name is outstanding at once, its pending
uses are dropped and no later result of that name is allowed to authorize
anything, even one arriving on its own once the ambiguity has cleared.
The asymmetry is what decides it, not how often the ambiguous case actually
arises: a false refusal costs one more review round, and a false grant costs
an unreviewed push.

- **Do:** treat "which action does this result answer" as a question a
  **granting** mechanism must be able to answer positively, never infer by
  order, arrival sequence, or any other proxy for an identity the record does
  not carry.
- **Do:** poison the whole class of ambiguous identity once observed, rather
  than clearing the ambiguity after the next result and resuming normal
  attribution --- a narrower fix that clears after one result passes the
  two-outstanding case and still fails the case where the first result was
  already misattributed before the ambiguity was noticed.
- **Don't:** price the false-refusal cost as prohibitive before pricing the
  false-grant cost next to it --- a **reporting** mechanism can average the two
  errors, and an **authorizing** one cannot, because only one of them is
  reversible.
- **Don't:** assume an input format lacking call ids is rare enough to ignore;
  a transcript format designed for logging rather than for adjudicating
  permission is exactly where this arises, and any adapter reading a new
  format inherits the same question.

(Morrison-Lab/ai-config#3168, 2026-09-05.)

### The FIRE condition is the mirror, and it wants corroboration rather than an absence

Everything above governs what RELEASES a guard.
A guard keyed on something being MISSING owes the same standard one step
earlier, at what makes it fire, since a fire condition satisfied by a null
result inherits
[`grep-is-not-coverage`](../workflow/grep-is-not-coverage.md)'s overreach
wholesale.

**This does not contradict the Don't directly above, and the two look
identical, which is why the distinction is worth stating.**
That one governs the RELEASE, where weaker evidence opens a silent fail-open.
Narrowing a FIRE condition spends false negatives instead, which for a
reminder guard is the cheap direction.

- **Do:** require a positive corroborating finding before a guard keyed on an
  absence fires, and put that finding in the message it emits.
- **Do:** measure the false-positive count both ways against the corpus the
  guard will actually run on, rather than arguing the direction.
- **Don't:** fire on a null result alone --- that is a claim about the query,
  not about the world.
- **Don't:** read the release rule above as forbidding a narrowed fire
  condition; it governs discharging on weak evidence, not triggering on
  strong.

## An aggregate failure count must never go NEGATIVE

A check that folds its own shortfall into a script's running total by
subtraction --- `failures += len(wanted) - examined` --- assumes `examined`
never exceeds `len(wanted)`.
When it can, the subtraction goes negative, and the addition then
**subtracts** from the total: it cancels genuine findings from unrelated
checks in the same script and lets the whole gate exit 0 over them.
A guard that can silently suppress other guards is worse than no guard,
because the other guards read as having run and passed.

- **Do:** derive a shortfall as a set difference (`len(wanted - seen)`),
  which cannot go negative however many rows the underlying query returns.
- **Do:** treat any `failures += <count>`-shaped line feeding a shared total
  as a candidate for this class whenever the count is not already bounded
  to be non-negative by construction.
- **Don't:** derive a shortfall by subtracting two counts collected from
  different code paths and add the (possibly negative) result to a total
  shared with other checks.
- **Don't:** assume a query answering "how many rows describe this set of
  paths" returns one row per path; a query whose row count depends on
  repository *state* --- an index read mid-conflict, a paginated API, a scan
  that revisits an item --- can return more rows than paths requested.

(Morrison-Lab/ai-config#3647, which closed #3624, merged 2026-09-14: `check_executable_bits` in `scripts/check-hook-catalog.py`
derived its shortfall this way, and a conflicted-merge index pushed the row
count above the requested set, found in the PR's second adversarial review
round.)

## An empty substitution changes what the command operates on

Every case in [`fail-fast.md`](fail-fast.md#in-a-check-you-run-by-hand)'s
"In a check you run by hand" is a check whose failure
path and pass path print the **same** thing.

### `$?` belongs to the last thing evaluated, not the interesting thing

Two attribution traps in the same family, both of which make a status line
describe a command other than the one under judgment:

```bash
grep -q PATTERN file | head                  # rc is head's
echo "hits: $(wc -l < out.txt) (rc=$?)"      # $? is wc's, not the earlier grep's
```

- **Do:** assign a substitution to a variable, check it for emptiness, and
  quote it at the point of use.
- **Do:** treat "no output" from a query command as a **result** to report,
  since it is frequently the informative answer rather than a failure.
- **Don't:** read a command's output as an answer about an argument that came
  from an unchecked substitution.
- **Don't:** write `$?` after a pipeline or a substitution and label it with
  the name of an earlier command.

### A proxy that answers a narrower question passes the same way

The same session hit the pattern one level up, in a **recovery procedure**
rather than a single command.

See [`fail-fast.cases.md`](fail-fast.cases.md), "A proxy check that could not
discriminate the case it was run for".

- **Do:** ask what a proxy check would report in the case you are worried
  about, not only in the case you expect.
- **Don't:** accept a check that is right for a reason it never tested, when
  the deciding question is one command away.

See [`fail-fast.cases.md`](fail-fast.cases.md),
"An empty merge-base substitution reporting HEAD as the merge base".

**A history rewrite is the exotic cause of that zero;
a squash merge is the routine one, and on a branch of several commits it makes the subject test fail by construction.**

See [`fail-fast.cases.md`](fail-fast.cases.md),
"A published bullet count that was stale before anyone read it".

**That content check is itself line-oriented, so in a semantic-line-break
corpus it produces the same alarming-direction false negative it was
introduced to cure.**

**Normalizing repairs the instrument and not the needle, so a probe you
invented returns the same confident zero.**

**The known-positive rule in [`fail-fast.md`](fail-fast.md) does not discharge it as
written, and the reason is what points at the fix.**

- **Do:** decide "did this land?" by grepping the content at the ref, naming a string only that change introduced.
- **Do:** prove a merge landed with `--numstat` where you can, since a check carrying no invented input cannot false-negative on its needle.
- **Do:** take the probe from the diff's own added lines whenever a specific string must be confirmed.
- **Do:** normalize whitespace and markup on both sides before concluding a merged phrase is absent, and name the search that settled it.
- **Do:** run the content check as its own command, so a zero count cannot also truncate the rest of the verification.
- **Do:** treat a zero from a subject match in a squash-merging repo as carrying no information, rather than as evidence of orphaned work.
- **Don't:** read a zero from a line-oriented `grep` for your own merged prose as evidence the merge did not land --- in this corpus that is the search failing, until a normalized one agrees.
- **Don't:** chain that grep with `&&` --- a zero count is also a non-zero exit, so it kills the steps behind it.
- **Don't:** read `--is-ancestor` returning non-ancestor as "not merged" in a repo that squash-merges --- it returns that for every merged branch.
- **Don't:** substitute a message-scoped `--grep` for the content check; it depends on whether the squash body was rewritten, which is nobody's invariant.
- **Don't:** build a probe from the PR title, the commit message, or the issue body --- that prose paraphrases the change by design, so it is the least likely text to appear in it.
- **Don't:** read a normalized search's zero as settled --- normalization repairs the matcher, and an invented needle is a different fault it cannot touch.

See [`fail-fast.cases.md`](fail-fast.cases.md), "Normalizing repairs the
instrument and not the needle".

## Where many consumers key on a shared buffer, filter the matches rather than editing the buffer

[`fail-fast.md`](fail-fast.md)'s "Guarding an unsound pattern with a second pattern" section says to replace an unsound instrument rather than guard it.
This says what "replace" looks like when the unsoundness is not in one pattern but in the **representation** every pattern reads.

The shape: a module normalizes an input into one buffer, then runs a dozen checks over it, and several of those checks are sensitive to the buffer's characters and offsets rather than only to its words --- an anchored negation window that must stay adjacent to what it negates, a sentence-boundary test, a markedness check, a tag whose presence is positional.
Widening what the normalizer blanks then looks like a local change to one function and is not.
Every consumer that measured the old buffer now measures a different one, and each breaks in its own way.

The recognizable signal is that successive designs fail in **unrelated** ways.
One design re-pairs delimiters across a live finding, the next shifts every downstream pair, the next lets an anchored negation window reach a finding it was never next to, the next destroys a findings-item tag.
Read as bugs, that is four fixes.
Read correctly, it is one fact restated four times: the text is load-bearing for consumers that never asked to be edited.
Where a failure class is being enumerated a member at a time, stop patching members.

The fix is to leave the buffer **byte-identical** and carry the new information alongside it --- a parallel mask of offsets, a set of ranges, a second array --- and have each consumer decide for itself whether a match it found falls inside.
That makes the class unreachable rather than patched, and every consumer that did not opt in keeps its exact previous behaviour by construction.
That byte-identity is the strongest form of parity available: not proven equal, but identical.

It also usually expresses the actual intent better than the edit did.
"Blank more text" was never the goal;
"do not count a quoted phrase as a stated one" was, and a mask says that directly.
Behaviour the blanking designs could not express then falls out for free --- a match that *straddles* the boundary is still a match, which is right, and no blanking design can represent it at all.

- **Do:** ask what else reads a buffer before widening what writes it, and derive that list by grep rather than from memory.
- **Do:** carry new information beside a shared buffer instead of inside it, and let each consumer apply it.
- **Do:** treat "each attempt broke something different" as evidence about the representation, not as a list of bugs.
- **Don't:** patch the members of a failure class one at a time when a representation change makes the class unreachable.
- **Don't:** call a widening local because it edits one function;
  its blast radius is every consumer of what that function returns.

(Measured 2026-08-28 on [ai-config#2515](https://github.com/Morrison-Lab/ai-config/pull/2515).
Four designs blanked more text, and between them broke six distinct downstream passes --- anchored negation windows, a markedness check, a sentence-boundary gate, a findings-item tag, a bare-marker guard, and reviewer-identity extraction --- for nine fail-opens on a fail-closed instrument across five adversarial review rounds.
The counts differ because the relation is not one-to-one: the fourth design alone broke several passes, and one broken pass can fail open on more than one shape.
What the numbers share is that no two designs failed the *same* way, which is the signal the section is about.
The design that shipped leaves the scan byte-identical to `origin/main` and returns a citation mask beside it.
[#2525](https://github.com/Morrison-Lab/ai-config/issues/2525) tracks the two consumers that were deliberately left un-migrated, which the byte-identity guarantees behave exactly as before.)

## Intersecting two over-claiming detectors moves every error into one direction

[`fail-fast.md`](fail-fast.md)'s "Guarding an unsound pattern with a second pattern" section forbids adding a precondition over the same stream.
This is the composition it does not forbid, and the distinction is worth stating because the two look alike from a distance.

A guard runs *after* an unsound filter and asks whether this particular case is one the filter gets wrong, so it inherits the ambiguity and fails silent.
An **intersection** runs two detectors over the same input and keeps only what both claim.
Nothing arbitrates, nothing is asked to detect its sibling's failures, and every disagreement resolves the same way by construction.

What makes it sound is set containment rather than any claim about which way each detector errs.
An intersection is a subset of both inputs, so it can only ever claim **less** than either --- it cannot invent a claim neither made.
Every error the composition *introduces* therefore runs in one direction, under-claiming, and the condition the composition *adds* is that under-claiming is the safe direction for the consumer.
State it that narrowly.
It says nothing about the errors both inputs already shared, which survive the intersection untouched and are the subject of the paragraph below --- so an intersection bounds the damage its own construction can do and inherits whatever the pair was already wrong about.

Two things follow, and the second is the one that is easy to get backwards.
The intersection is **exact** when the two detectors' false positives are disjoint, since nothing false survives being claimed twice.
It is merely **safe**, not exact, when they overlap --- a shape both detectors get wrong survives, which is the "two methods agreeing is not corroboration when both are narrow in the same way" trap one step along.
So overlap costs you exactness and never costs you the direction, which is why the direction is the thing to check first.

The worked case is a code-span scanner, and it is worth stating carefully because the two scans are wrong in the **same** direction, not opposite ones: both claim spans CommonMark does not have.
What differs is *where* each invents them.
A whole-body scan pairs stray delimiters across line boundaries, claiming a span the author never opened.
A per-line scan can instead manufacture a span out of runs the whole-body scan already consumed into a span opened on the line above.
Neither is a subset of the other, so neither can be dropped;
their false positives largely do not coincide, which is what makes the intersection close to exact.
And because an intersection only shrinks, the residue is unclaimed span rather than invented span --- in an instrument where an unmasked citation merely over-flags, exactly where the residue belongs.

State the failure direction explicitly when you ship one.
"Strictly safer than either" is a claim about which way the disagreements fall, and it is false for the same construction in an instrument whose safe direction is reversed.

- **Do:** name the consumer's safe direction first, and intersect only when under-claiming is it --- that is the condition the composition adds.
- **Do:** prefer an intersection over a guard when both are available --- it has no silent branch to fail open.
- **Do:** ask whether the two detectors' false positives overlap, to know whether you are getting exactness or only safety.
- **Don't:** require the detectors to err in *opposite* directions;
  two detectors that both over-claim, as a per-line and a whole-body span scan both do, are the ordinary case this serves.
- **Don't:** read an intersection as corroboration --- a shape both detectors get wrong survives being claimed twice.
- **Don't:** carry "the intersection is safer" into an instrument whose safe direction is the opposite one;
  the property belongs to the pair plus the consumer, not to the pair.

(Measured 2026-08-28 on [ai-config#2515](https://github.com/Morrison-Lab/ai-config/pull/2515), whose citation mask is the intersection of a per-line and a whole-body CommonMark scan.
Round 5's adversarial review could not falsify it: over 470,000 fuzzed bodies plus a 1,693,440-body sweep it found 0 scan-text differences from `origin/main`, 0 mask misalignments, and 0 divergences not attributable to a wholly-contained citation.)
