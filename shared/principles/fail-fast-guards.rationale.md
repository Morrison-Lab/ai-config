# Rationale: fail fast in the guards you ship

Split out of [`fail-fast.rationale.md`](fail-fast.rationale.md) (ai-config#6821).
Read that fragment first: it states the mechanism and evidence for the general rules, and each heading here mirrors a section of [`fail-fast-guards.md`](fail-fast-guards.md), whose copy of each rule is authoritative.

## In a guard you ship: partial is worse than absent

Everything in [`fail-fast.rationale.md`](fail-fast.rationale.md) up to this point concerns a check whose failure is invisible **at runtime**,
because its failure path prints what its pass path prints.
A guard applied to only some of the paths that need it fails one level earlier,
and in the opposite medium: it is perfectly loud wherever it runs, and it
simply does not run on the paths that were left out.
What goes wrong is what a **reader** infers from the source.

An absent guard is discoverable.
Someone reading the file sees an unguarded write and asks about it.
A guard present once answers that question before it is asked --- the reader
finds the guard, recognizes the hazard as handled, and stops looking for the
two places it is not.
So the partial version does not merely leave the bug in place; it spends the
one signal that would have surfaced it, which is the same trade
[`fact-check-code-logic`](../coding/fact-check-code-logic.md) prices for a
vacuous assertion: "worse than no test, because it reads as coverage".

The shape is a hazard handled at one site out of several, where the sites are
siblings rather than a sequence: three emitters, four entry points, both
directions of a conversion.
It is the author-side, no-reviewer sibling of
[`address-every-comment`](../workflow/address-every-comment.md)'s rule that a
reviewer-flagged pattern must be fixed everywhere it recurs.
That rule needs a finding to convert into N fixes; here nobody flagged
anything, so nothing fires, and the cost is a shipped bug rather than an extra
review round.

Enumerate the sites before writing the guard, and make the enumeration
mechanical where it can be --- grep for the operation being guarded, not for
the guard, since grepping for the guard finds the site you already fixed.
Where the sites genuinely differ, say in a comment why an unguarded one is
safe, so the next reader inherits a decision instead of an apparent oversight.

**A review lifecycle can play this failure out one path at a time, which is
the same defect stretched across rounds rather than shipped at once.**
When the sibling paths are parallel *discharge* conditions rather than
emitters, a guard added to one and not the others does not read as a bug ---
it reads as a fix --- so each review round finds the one path still unguarded,
the next round adds it, and the loop repeats until every sibling is covered.
The remedy is unchanged: enumerate the sibling paths and guard them together in
the change that guards the first, rather than letting review drive the
enumeration one round at a time.

**When the siblings are members of one pattern rather than sites in one file,
the remedy above has nothing to grep.**
Both cases so far spread the guard across *locations* --- three emitters, four
discharge paths --- which is what makes "grep for the operation being guarded"
work: the operation occurs somewhere the guard does not.
An alternation, an allowlist, or a set of accepted tokens has no such spread.
The member you fixed and the member you missed are in the same expression, on
the same screen, so there is no second site to find and the enumeration step
silently does not fire.
The unit to enumerate is the pattern's own members, and nothing about editing a
pattern prompts you to list them.

What makes it worse than an ordinary miss is that the fix usually arrives with
a **comment explaining itself**, and the comment records a *removal*: which
members were taken out, and why they were unsafe.
That is the inverse of the guidance above, which asks you to say why an
unguarded site is safe.
A note saying why something is safe invites the reader to check the claim.
A note saying why something was *removed* reads as the hazard having been
surveyed and settled, so it discharges the reader's suspicion about the members
still in the pattern --- the same "spends the one signal that would have
surfaced it" trade this section already prices, arriving through the artifact
written to demonstrate diligence.

The remedy is cheap because that comment has already done the hard part.
A stated reason for removing some members is a **predicate**, so run it over
the members that remain.
The reason is the strongest evidence available that the survivors are defective,
since it was derived from the same hazard they sit in.
It just has to be applied rather than read.
That turns a prose rationale into a check, per
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md), and it is the
step to take at the moment you write the comment, not at review.

**The same defect arrives with the members in a LIST and the branch inside the
loop, which this block's "same expression, on the same screen" tell misses.**
An alternation hides its members in one string.
A list consumed by a loop spreads them across lines, so there *is* a second site
to find --- and the enumeration still does not fire, because the guard is not
written as an enumeration.
`if pat == r"changes\s+requested\b":` inside
`for pat in VERDICT_NOT_CLEAN_PATTERNS` reads as handling a special case rather
than as a list of one, so a sibling pattern added to that list later gets no
guard at all, and nothing about adding it prompts a look.

The tell is syntactic, which makes it greppable: **an equality test against a
single literal member, inside a loop over the collection that member belongs
to.**
The remedy is this block's own, applied to the branch rather than to the
pattern.
Guard every member --- or, where the guard genuinely applies to some and not
others, name the subset (`if pat in BARE_CLEAN_PATTERNS:`) so the excluded
members are a list a reader can check rather than a literal nobody revisits.

**Widen that last bullet's trigger: any sentence naming a hazard is a
predicate, and the first code it applies to is the code directly beneath it.**
The block above needs a *removal* note --- members taken out of an alternation,
with a stated reason that can be re-run over the survivors.
The commoner artifact states the hazard and removes nothing, so there is no
survivor set to sweep and that remedy has nothing to operate on.
It still supplies a predicate.
A comment reading "an over-broad pattern here would let X through" names the
exact test the lines under it have to pass, and applying it to them costs one
reading.

The reason it goes unapplied is that describing the hazard has already
discharged the feeling of having handled it.
Naming a risk in prose is the part that *feels* like diligence, and it is
finished the moment the sentence is, so nothing prompts the second step.
That is why same-author and same-commit are the diagnostic rather than a
mitigating detail: this is not a stale note somebody else left behind, and the
comment and the violation are minutes apart in one edit.

It is worse than silence, on the terms this section already prices.
An unguarded pattern with no comment invites the next reader to ask.
The same pattern under a sentence explaining why over-broad matching would be
dangerous reads as surveyed, so the comment spends the one signal that would
have surfaced it, and keeps spending it for every later reader.

Distinguish this from a comment that asserts a property of the code beneath it
("only matches at the start of a command"), which
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md) already covers
under treating a comment claiming the matcher's scope as an untested assertion.
There the comment and the code agree and are both wrong, so only a test
separates them.
Here they disagree, and a reading separates them.

**When the hazard is a phrase a qualifier can reverse, enumerate the qualifier
classes by which SIDE of the phrase they sit on.**
The "members of one pattern" block above enumerates along the alternation's own
members, and a reader who applies it correctly still ships this bug, because
these classes are not members of the pattern at all --- they are positions
relative to it.

A negation sits **before** ("this is not ready for merge").
A condition sits **after** ("ready for merge once the findings are fixed").
"Add a negation guard" is the natural reading of the problem, it produces a
lookbehind, and a lookbehind closes only the first of those.
The after-side form is the likelier one in practice, since it is how a reviewer
signs off on work that is nearly done, so the guard that feels complete misses
the commoner case.

Enumerate the positions before writing the guard: a prefix that negates, a
suffix that conditions, and a mid-phrase qualifier that narrows scope.
Then write a case per side and confirm each fails without its own half of the
guard, per the mutation discipline in
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md).

**Getting both sides covered is not the end of it: one side's own BOUNDARY can
encode the negation of the assumption the other side rests on.**
The block above ends with a guard that scans before the phrase and after it.
This is what can still go wrong once both exist.
The two sides are separate scans, each with its own notion of where the
statement it is reading stops, and a boundary is a claim about the text with
the same standing as the scan it bounds.

The assumption is usually a property of the corpus.
A corpus written in semantic line breaks puts one clause per line, so a
qualifier routinely sits at the end of the PREVIOUS line --- which is precisely
why a before-side scan has to look backward across a line break, and is worth
arguing for explicitly and pinning with cases.
The mirror of that same property is that a qualifier just as routinely STARTS
the next line.
An after-side scan that treats a bare newline as a terminator therefore cannot
see it, and the guard's two halves now disagree about whether a line break ends
a statement.

What lets this survive is that each half is separately defensible and they are
written apart.
The backward scan's reasoning is explicit, argued, and tested; the forward
scan's boundary is a one-token definition that reads as ordinary sentence
splitting.
Nobody compares them, because the property was settled rounds earlier, and a
settled question is not re-opened --- so the author most likely to write the
contradiction is the one who just argued the point.

So when a change relies on a property of the corpus, search your own diff for
the mirrored direction before pushing.
The search is mechanical rather than a matter of insight: the property names a
direction, so a backward assumption means checking every forward boundary the
same change introduces, and the reverse.
Keep the distinction the property actually supports --- a paragraph break really
does end a statement where a wrapped clause does not --- rather than dropping
the terminator altogether.

**A narrowing you argued for on one axis can be undone by an independent clause
on a DIFFERENT axis of the same predicate.**
The two blocks above both keep the guard on one axis: the members block
enumerates an alternation's own members, and the boundary block covers two
halves that disagree about a *direction* along one phrase.
This is neither.
The clauses are not members of anything and not two ends of anything --- they
read different **inputs** and are joined by `or`, so each is independently
sufficient and the loosest one sets the behaviour.

That is what makes the reasoning feel discharged.
You argue the narrowing, you implement it in the clause that carries the axis
you were thinking about, and reading the function top-down you meet that clause
first and stop --- it says exactly what you decided.
The clause beneath it is on a different axis, so it does not read as a second
opinion about the same question, which is precisely what it is.
A disjunction has no obligation to be consistent with itself, and nothing in
the syntax announces that two clauses answer one question.

Do not let the fail-closed direction excuse it.
The discharge section below is right that an over-warn is the safe direction,
and safety there is a property of the **guard**, not of the tool: a predicate
that misreports the most ordinary input in its domain defeats the thing it was
built for, whichever way it errs.

So when you narrow a predicate, enumerate every clause that can independently
return the guarded verdict, and re-run the narrowing's stated reason over each
one --- the same move the members block makes, with clauses rather than members
as the unit.
Then mutation-check per clause, per
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md), since a
disjunction's clauses mask each other: removing one changes nothing on any case
another clause already catches, so a suite that passes without it is evidence
the clause is redundant rather than evidence it is fine.

The tell is syntactic and greppable, like the loop case above: **a predicate
with more than one `return True` path, whose paths read different variables.**

**A rule you write down for one axis does not fire on the sibling axis in the
same function, and having written it is what makes the sibling invisible.**
The block above is a **disjunction**, where each clause is independently
sufficient and the loosest sets the behaviour, so its tell is a predicate with
more than one `return True` path reading different variables.
This is a **conjunction**: both conditions must hold to grant, neither is
sufficient alone, and that tell does not fire.
What the two conditions share is not a clause shape but a *derivation* --- each
reads the **first** hit of an ordered scan --- and the argument against that
derivation was written out in full for one of them and never applied to the
other.

The prose is the aggravating factor rather than a mitigating one.
A docstring arguing at length that reading the first of several matches is
unsound, and prescribing denial on ambiguity, is a **specification**, and the
code beneath it can satisfy that specification completely while a sibling
reading in the same function violates it.
So the check the "hazard comment is a predicate" block prescribes --- re-read
the lines under the comment against the hazard it names --- **passes here**.
Its scope is "the code directly beneath it", and the code directly beneath is
correct.
The violated reading sits elsewhere in the same function, or at the call site
that supplies the function's argument, which is outside the neighbourhood any
of these rules currently sweeps.

Writing the argument is also what discharges the search.
Having reasoned carefully about why first-match is unsound, the reasoning
*feels* spent, so the one person positioned to notice the second instance is
the one who has just convinced themselves the question is settled.
That is the same-author, same-commit diagnostic the hazard-comment block
already names, arriving through an argument rather than through a warning.

The remedy is a grep rather than more care, because the derivation has a
lexical signature.
When you write down why a first-match, first-hit, or first-element reading is
unsound, search the same function and the same module for every other reading
of that shape --- an index `[0]`, a `next(...)`, a loop that `break`s on the
first hit, a pattern list tried in order --- and apply the argument to each.
Then apply the same denial the argument prescribes: derive the **whole** set of
interpretations and require all of them to qualify, rather than trusting
whichever one matched first.

**One level up from a partial guard: editing state that two consumers share
regresses the consumer you were not looking at.**
Every case above spreads a guard across *sites* --- emitters, discharge paths,
members of one pattern.
This is the inverse: a single object read by two consumers, where the edit that
satisfies one silently breaks the other, because the two place *conflicting*
demands on it and you only had one in view.
An allowlist, a shared regex fragment, a config map, a lookup table are all this
shape.

It is nastier than the "members of one pattern" case above, because there the
fix is still to edit the members correctly.
Here no single edit to the shared object can satisfy both consumers at once, so
each round of editing it trades one regression for another --- and that is the
tell: a fix that *moves* the failure to the other consumer rather than removing
it.
When that happens, stop editing the shared object and **un-share it**: give the
second consumer its own separately-scoped copy or pass, applied after the first
consumer has run.

The discipline that avoids the whole loop is the enumerate-the-sites rule one
level up: before editing shared state, enumerate every consumer that reads it
and check the edit against each, not only against the one whose bug you are
fixing.

**The same shape governs an INSTRUCTION, and there the missing half is a step
rather than a site.**
Everything above concerns a guard in code.
A documented enabling procedure fails identically: when a feature needs two
steps to take effect and the docs name one, the instruction reads as complete,
so a reader follows it exactly and gets nothing.

It is worse than an undocumented feature, on this section's own terms.
No instructions at all leaves a reader looking for the mechanism.
A procedure naming one of two required steps answers the question before it is
asked, so the reader stops -- the partial version spends the one signal that
would have sent them looking, exactly as a partial guard does.

The direction that bites is a feature whose *point* is to remove a silent
failure, because following its own docs then reproduces the silence it was
built to fix.
That inversion is the tell worth remembering: a fix's docs can carry the very
bug the fix removes, and nothing about writing them feels like reintroducing it.

Enumerate the preconditions the same way this section already asks you to
enumerate sites --- from the code, not from memory.
A job that runs only on one event needs that trigger enabled, whatever else is
configured, so grep the feature's own gate for every condition it tests and
check the docs name each one.
Then state them as required steps rather than as an aside, since a precondition
mentioned in a neighbouring sentence scoped to a *different* path is one a
reader with only this path in view will skip.

## A guard's discharge fires on positive success, not the absence of failure

The section above is about a guard that runs on too few sites.
This is about a guard that runs everywhere and **stops guarding too early** ---
it clears its own obligation on evidence that only *looks* like the hazard was
resolved.
A guard exists to catch a condition, so every state change that *releases* the
guard --- a discharge, a clear, a "this one is handled now" --- is an assertion
that the condition is gone.
An assertion of absence must rest on **positive evidence the thing succeeded**,
never on the mere non-appearance of a failure.

The failure mode is a **silent discharge**: the guard forgets a live obligation
and reports clean, which is strictly worse than an over-warn, because an
over-warn is visible and annoying while a silent discharge is invisible and
defeats the guard's whole purpose.
The two directions are not symmetric, and treating them as symmetric is the
root error:

So when a reviewer or your own instinct pushes to *reduce* an over-warn ---
"stop nagging on this case" --- weigh it as a request to move toward the
dangerous direction, and prefer keeping the over-warn (and rebutting the
request with this reasoning) over trading the fail-safe away.
Reducing a safe-direction over-block is exactly how a fail-safe guard grows a
dangerous hole.

**Once the safe direction is known, it is a property to build the guard around,
not only one to defend it in.**
The paragraph above is defensive: it says which way *not* to be pushed.
The constructive form is to ask which way an **unforeseen** case falls, because
that is decided by the guard's shape rather than by its contents.

A guard that **enumerates what may act** fails open on anything the enumeration
misses, and the miss is silent, so each new construct is a fresh fail-open found
only by whoever goes looking.
A guard that instead **removes what cannot act** and then treats everything
remaining as live fails the other way: an unforeseen construct is caught by the
default rather than missed by the list, so the cost of being wrong is a loud
over-block that a documented override clears.
Same information, inverted, and the residual risk moves from the dangerous
direction to the safe one.

Do not read this as licence to drop the narrow pass.
"What cannot act" is a real claim about the world and it can be false --- a
quoted span is inert until something defers execution of it, so an evaluator
that runs its own quoted operand makes the exclusion wrong.
Keep the narrow, raw-text pass and add the inverted one as strictly additive,
so the two disagree only where the exclusion is unsound.

The worked instance is
[`address-every-comment`](../workflow/address-every-comment.cases.md)'s
"Deriving the class is necessary and not sufficient", where two rounds of
extending an enumeration of shell constructs kept producing fresh silent
fail-opens until the guard was inverted to blank inert quoted spans and treat
every remaining position as live.

(Distinct from
[`guard-discharge-conditions`](../workflow/guard-discharge-conditions.md)'s "A reminder
guard's discharge condition is a second matcher": that governs a discharge
*condition* too broad to begin with, this governs a correct condition *firing*
on evidence it cannot attribute.)

### Measure how each wrong answer decays, and check what the status quo already pays

The two bullets above rank the directions by what each error costs **at the
moment it occurs**: an over-warn is visible, a silent discharge is not.
That ranking holds, and it is not the whole comparison, because an error also
has a **future**.
A wrong answer is either self-limiting --- the next event supplies the evidence
that corrects it --- or self-sustaining, reproducing on every later event until
someone intervenes.
Two errors costing the same today can differ by an unbounded factor over a
session, and which one is which is not readable off that cost.

So the comparison has a second axis, and the trap is that it invites exactly the
kind of argument this corpus rewards.
"Wrongly withholding self-heals on the next event, whereas wrongly warning
recurs on every later one" is specific, causal, and mechanism-level, which is
why nothing prompts a check of it.
[`metacognitive-monitoring`](../workflow/metacognitive-monitoring.md)'s **cause**
type asks what else explains an observation, and a decay claim contains no
observation yet --- only a prediction about events that have not happened.
Being checkable is not being checked.

**Check the counterfactual in the same pass, because the decay you fear may
already be running.**
A cost the status quo already pays is not an argument against a change.
Where the recurrence you are protecting against happens with or without the
change, the suppression being defended buys delay rather than protection ---
frequently exactly one event's worth.

The instrument is cheap enough that reasoning is not worth its cost.
Construct the input, run the real code, then run it again with one more event
appended, and compare.
Run that same pair against the unchanged code, so the status-quo column sits
beside the change's: one column is a claim about the change, and two are a
comparison.

### A combined result cannot attribute a per-step outcome

The commonest way a discharge fires on false evidence: the guard reads a
**combined result** --- a shell `tool_result` covering several chained
commands, a batched response, any blob spanning more than one action --- and
attributes success to the specific step it cares about.
It cannot.
A whole-call exit status (`is_error`, `$?`) belongs to the **last** command in a
`;`-sequence or a `pipefail`-less pipeline, not to an earlier one.
So a failed request followed by a trailing `echo` reads as success, and --- in
any chaining form, `&&` included --- a successful request followed by a failing
command reads as failure.
(An `&&`-chain short-circuits, so it alone surfaces a failed *leading* request;
the trailing-failure ambiguity holds regardless.)
Attributing a per-step outcome from an opaque combined blob is fundamentally
ambiguous; no amount of body-scanning recovers it.

The invariant that survives this: **defer every releasing state change to a
result you can attribute, and fail toward keeping the guard armed when you
cannot.**
Concretely:

- A releasing change (discharge / clear) fires only on positive success of a
  step whose result is unambiguously its own --- the **last** simple command
  in a call, or a single **atomic** structured tool.
  Key it by the action's own `tool_use_id`, not by position.
- A step chained **ahead** of anything else is ambiguous, so it **never**
  releases the guard --- a deliberate over-warn, per the safe/dangerous
  asymmetry above.
- Any state change made at the *tool_use* moment, before its result is known,
  can be wrong if that result fails --- so route it through a pending map and
  apply it only on the non-failed result.
  This holds for **every** releasing path, not just the obvious one: an
  obligation-drop, a draft-clear, and a discharge are all the same class, and
  fixing one while leaving its siblings is the "partial guard" failure of the
  section above.

The discipline that makes each such fix trustworthy is **mutation-testing the
invariant term by term**: revert each clause of the condition independently and
confirm exactly its own regression case fails.
Name the condition for what it computes --- *failure*, not release --- so the
guard reads `if not req_failed: discharge`, with
`req_failed = (not last) or err or failure_pattern(body)`.
Its three terms say the request is unattributable, errored, or matched a failure
pattern; a test suite that does not fail when any one is dropped is not yet
testing the invariant.
Labelling that same right-hand side `released` inverts it --- the guard would
then discharge in exactly the three cases it must not, which is the
silent-discharge bug this section exists to prevent.

### The FIRE condition is the mirror, and it wants corroboration rather than an absence

Everything above governs what RELEASES a guard, and requires positive,
attributable success.
A guard keyed on something being MISSING owes the same standard one step
earlier, at what makes it fire.

The reason is already written down one fragment over, for the inference rather
than for the guard.
[`grep-is-not-coverage`](../workflow/grep-is-not-coverage.md) establishes that
a null result is a fact about the pattern you typed and not about the corpus,
so converting one into a claim about what exists is an overreach.
A guard that fires on an absence performs that conversion automatically, on
every input, and does so at machine speed.
Its false positives are therefore not incidental: they are the whole
population of innocent reasons a phrase can be missing, and that population is
much larger than the one case the guard was built for.
For a quotation guard those are a reviewer's own words, an error string being
quoted, a phrase being *proposed* rather than cited, and any external source
--- none of which is anywhere in the corpus, so an absence test alone flags
all of them.

Requiring a second, positive finding is what makes such a guard survivable.
The corroborating hit is also the remedy, which is why the requirement costs
nothing in usefulness: a message reading "not in X, it is in `X.rationale.md`"
is what stops a reader treating a moved passage as a fabricated one, and the
absence alone could not have said it.

**The measurement is what settles the direction, rather than the argument.**
Building the corroborating search wider does not merely add noise
proportionally, it changes the guard's character.
Widening it from the named file's own siblings to the whole corpus took false
positives on this repo's own prose from **4 to 44**, an order of magnitude,
while finding nothing the sibling search had not already found --- so the wider
form paid ten times the noise for zero additional catches.
That is [`algorithmatize-checks`](../workflow/algorithmatize-checks.md)'s
corpus-audit rule doing the deciding: run the instrument over the real inputs
it will meet, and read the count rather than reasoning about the shape.

**This does not contradict the release rule directly above, and the two look
identical, which is why the distinction is worth stating.**
That rule governs the RELEASE, where accepting weaker evidence opens a silent
fail-open --- and its own Don't warns against trading a safe-direction
over-warn for fewer nags.
Read literally and out of context, that Don't argues against narrowing any
fire condition to reduce noise, which is exactly the design decision above.

The two are not the same move.
A weakened discharge makes the guard **quiet when it should speak**, and the
failure is invisible, because an unfired guard and a satisfied one print the
same nothing.
A narrowed fire condition makes it **speak less often**, and what it spends is
false negatives on a class you can name and measure.
For a reminder guard that is the cheap direction, since an over-firing
reminder is self-defeating rather than merely annoying: a guard everyone
learns to ignore protects nothing, which is the objection
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md)'s "Limits"
already raises against an instrument with a mushy threshold that misfires.

(`Morrison-Lab/ai-config#1528`, 2026-08-16.
The guard fires only when the quoted phrase is absent from the file it is
attributed to **and** present in that file's `.rationale.md` or `.cases.md`
sibling.
A corpus-wide fallback for the second half was built, measured, and dropped on
the 4-to-44 figure above.
False positives after the narrowing were 0 on both corpora it was measured
against: 0 fires across 388 tracked files, and 6 fires across 261 real PR
bodies, comments and issue bodies totalling 932k characters, every one of the
6 a true positive.
Three of those are genuine misattributions and three are citations that were
correct when written and went stale when #1468 moved the passage --- which is
the same defect from the reader's side, and is why the sibling hit rather than
the absence is what the message has to carry.)

## An empty substitution changes what the command operates on

Every case in [`fail-fast.rationale.md`](fail-fast.rationale.md)'s "In a check you run by hand" is a check whose failure
path and pass path print the **same** thing.
This one prints a **different** thing, and that is worse: there is no missing
output to notice, just a plausible answer to a question you did not ask.

A command substitution that yields nothing does not leave a hole in the
command line.
It vanishes, and whatever consumed it falls back to a default:

```bash
git log --oneline -1 $(git merge-base main origin/main)
```

With no merge base --- two histories genuinely unrelated --- `git merge-base`
prints nothing, and `git log --oneline -1` receives **no revision argument**,
so it reports `HEAD`.
The output is a real commit, correctly formatted, and it is the local tip
being presented as the merge base.

Note which guards this defeats.
The command does not error, its exit status is 0, no locale is involved, and
the output has exactly the expected shape.
The tell is only that the answer contradicts something else you measured ---
here, `--is-ancestor` disagreeing --- so it survives any amount of re-reading
the command itself.

Capture the substitution, test it, and quote it:

```bash
base="$(git merge-base main origin/main)"
if [ -z "$base" ]; then
  echo "no merge base: histories are unrelated" >&2   # a finding, not an error
else
  git log --oneline -1 "$base"
fi
```

The quoting matters independently of the emptiness check: `cmd "$base"` with
an empty value passes a visible empty argument, which most commands reject,
while `cmd $base` passes nothing at all.

### `$?` belongs to the last thing evaluated, not the interesting thing

The second is the subtler one, because the `$?` sits inside the sentence
describing the grep.
The substitution runs first, so the status reported belongs to it.

[`errexit-is-not-uniform`](../coding/errexit-is-not-uniform.md)'s "A pipe
discards the status of everything left of it" covers the neighbouring
mechanism and is worth reading alongside this.
The two are not the same failure: there, a pipeline's status is genuinely
*lost* and `set -e` never fires on it, which `pipefail` fixes.
Here the status is fine and the **read** of it is misdirected, so `pipefail`
changes nothing --- the `$?` was simply evaluated after something else.

### A proxy that answers a narrower question passes the same way

`CLAUDE.md`'s freshness step (now in
[`keep-checkouts-fresh`](../workflow/keep-checkouts-fresh.md)) for a diverged
local `main` **used to say** to spot-check a few divergent commit messages
against `origin/main`, and to realign if they do not appear there.
It no longer does: the same change that added this paragraph replaced that
instruction with a content check and now names the subject match as the thing
not to do.
The retired wording is kept here because the rest of this section is an
argument about it, and an argument whose subject has been deleted reads as an
argument about nothing.
That grep answers "were these commits replayed under new hashes", which is
only **one** of two ways the content can already be safe --- the technique
still behaves this way, which is why it is worth understanding rather than
merely deleting.
It returns zero hits in the reassuring case and the alarming case alike, so
its answer does not discriminate between them.

The proxy said "orphaned"; the content had in fact landed under a rewritten
history.
Both readings license the same action, which is exactly why a weak test
survives: it is usually right, and it is right for a reason it did not
check.

Ask the question the decision actually turns on --- whether realigning would
**lose** anything:

```bash
comm -23 <(git ls-tree -r --name-only main | sort) \
         <(git ls-tree -r --name-only origin/main | sort)
```

Empty output means every path on local `main` also exists on `origin/main`.
Spot-check a few of those files' contents too, since identical paths do not
guarantee identical content.
And note that `git merge-base --all main origin/main` printing **nothing**
is the positive signal for the orphaned-snapshot case, since it separates
*unrelated* histories from merely divergent ones --- which is what a stale
pre-rewrite snapshot looks like from the inside.
A realign only moves a local ref, so the discarded tip stays recoverable
via `git reflog` either way.

**A history rewrite is the exotic cause of that zero;
a squash merge is the routine one, and on a branch of several commits it makes the subject test fail by construction.**
The case above reached its zero through a rewritten history, which is rare enough to read as a special case --- so the proxy looks weak rather than broken, and a reader can reasonably expect it to work on an ordinary repo.
It does not.
A squash merge writes **one** commit.
Under GitHub's `COMMIT_OR_PR_TITLE` setting (this repo's, read 2026-12-25), its default subject is the PR title when the branch has two or more commits, so none of that branch's own subjects need appear as a subject on `origin/main`.
A one-commit branch is the exception: its own subject is the default, so the subject test can hit there, and a hit or a miss then depends on how many commits the branch had.
No rewrite is required, and nothing about the repo has to be unusual.

The two scans differ, which is why the failure on a branch of several commits is deterministic rather than merely likely.
A subject-scoped scan (`git log origin/main --oneline | grep`) reads only subjects, so it returns zero for every commit of a squash-merged branch that had two or more, unless a commit happens to share the PR title.
A message-scoped scan (`git log --grep`) also reads the body, so it hits when the squash body kept GitHub's default bullet list of branch messages, and misses when that body was rewritten.
Measured on `Morrison-Lab/ai-config`, 2026-08-09, against PR #1283's branch commit `bd9bd5ae` (subject `fix: close the bare-form residual rather than tracking it`), squash-merged as `0e86ac34`:

| check | result |
|---|---|
| subject-scoped grep over `--oneline` | 0 |
| message-scoped `--grep` (`--fixed-strings`) | 1 |
| `git merge-base --is-ancestor bd9bd5ae origin/main` | non-ancestor |
| `git show origin/main:hooks/no-unreviewed-pr.py \| grep -c "_mark_uncertain"` | 3 |

So three identity proxies disagree with each other while the content check settles it outright.
The message-scoped hit is not a reprieve, because whether the squash body kept
those bullets is a per-merge editorial accident rather than a property of
squashing.
Re-derive it rather than trusting a figure written here, since "the N most
recent" is a window that slides:

```bash
for sha in $(git log origin/main --format=%H -5); do
  printf '%s bullets=%s\n' "$(git log -1 --format=%h "$sha")" \
    "$(git log -1 --format=%b "$sha" | grep -c '^\* ' || true)"
done
```

The unifying statement is worth carrying past this procedure.
**Whether a change landed is decided by looking for the change.**
Ancestry, hashes, and subjects are all facts about commit *identity*, which a squash merge replaces by design --- and each fails toward "not merged" while the work is present, so all three mislead in the alarming direction.
Verify a merge, and diagnose a divergence, with `git show <ref>:<path> | grep` for a string only that change introduced.
[`memories/git-branches.md`](../../memories/git-branches.md) carries the ancestry half of this, and [`memories/git.md`](../../memories/git.md) carries the per-repo merge-strategy facts.

**That content check is itself line-oriented, so in a semantic-line-break
corpus it produces the same alarming-direction false negative it was
introduced to cure.**
A phrase of any length straddles a newline where one clause per line is
mandated, so `git show <ref>:<path> | grep` reports zero against a file that
plainly contains the string.
[`address-every-comment`](../workflow/address-every-comment.md)'s
"a single-line `grep` returns false negatives on your own prose" owns that
rule and the whitespace-and-markup normalization that fixes it, applied to
both sides; read it there rather than re-deriving it.

What is new here is *where* the false negative lands.
That fragment frames the cost as re-doing work already done, which is a
verification you repeat.
At this prescription the same zero reads as **the merge did not land**, which
is a verification you disbelieve --- so the remedy offered against the three
identity proxies above fails in the same direction they do, one command later.

Run the search as its own command, never chained.
`grep -c` exits 1 when the count is zero, so an `&&` chain aborts on the very
result you are inspecting and every later verification step silently never
runs.
The wrong answer and a short verification then arrive together, and the
truncation reads as there having been nothing more to check.
[`errexit-is-not-uniform`](../coding/errexit-is-not-uniform.md) owns the exit
status and where to state the tolerance.

**Normalizing repairs the instrument and not the needle, so a probe you
invented returns the same confident zero.**
The paragraphs above are about a *matcher* too narrow for the text.
This is about a *search string* that is not in the text at all, and no amount
of normalization reaches it, because there is nothing to match at any level of
normalizing.

The probe gets invented from whatever prose is nearest to hand: the PR title,
your own commit message, the issue body.
Every one of those is written to **describe** the change rather than to quote
it, so paraphrase is the job they are doing, and a paraphrase of a sentence is
precisely a string that sentence does not contain.
One substituted word is enough to produce the zero.

That makes this the more dangerous of the two causes, because the remedy for
the first now stands between you and noticing it.
Normalizing *feels* like the fix, so the zero it returns reads as a settled
negative rather than as a search that is still failing.
Note also that this prescription already names the property that fails ---
"a string only that change introduced" --- while giving no way to obtain it or
to check that you did.

**The known-positive rule in [`fail-fast.rationale.md`](fail-fast.rationale.md) does not discharge it as
written, and the reason is what points at the fix.**
"Test the instrument against a known positive before trusting a negative" asks
you to run the pattern against a case you know contains the thing.
Here the only candidate location *is* the file under test, so no independent
known positive exists to reach for --- unless the probe came from the diff, in
which case the diff **is** that known positive and the rule is discharged for
free.
So the cheap thing is already on the table, and it is one command:

```bash
git show --numstat <sha> -- <path>                                 # no probe at all
git show <sha> -- <path> | grep '^+' | tail -n +2 | sed 's/^+//'   # derive one
```

Prefer the first.
A diffstat proves the content landed with no invented input to get wrong, so it
cannot fail this way at all.
Reach for the second only when a *specific* string has to be confirmed, and
take that string out of its output rather than out of anything written about
the change.
The `tail -n +2` drops the `+++ b/<path>` header, which [`fail-fast.rationale.md`](fail-fast.rationale.md)'s own third
pattern direction explains cannot be separated by any prefix pattern.
Then normalize, per the paragraphs above.

[`memories/debugging.md`](../../memories/debugging.md)'s "An empty grep for one
spelling is not evidence the concept is absent" owns the general
wrong-guessed-spelling mechanism and its remedy of re-searching for the stable
part of the concept; read it there rather than re-deriving it.
What is added here is that at *this* prescription the guess is eliminable
rather than merely improvable.
