# Validate an instrument against real inputs

An instrument is only as good as the inputs it was tested on.
These rules cover testing a new check against the incident that prompted it, against a corpus of real inputs,
and with negative controls that enter where real input does.

Split out of [`algorithmatize-checks.md`](algorithmatize-checks.md) (ai-config#6821); read that fragment for the rule these apply.

## Test the instrument against the incident that prompted it, verbatim

Building an instrument in response to a specific failure is the usual path
into this rule.

**Treat a comment claiming the matcher's scope as an untested assertion.**

- **Do:** make the reported input test case number one, copied literally.
- **Do:** test that mentions, greps, and quotes of the gated command pass.
- **Don't:** validate a matcher by reading it -- a wrong one reads as correct.
- **Don't:** trust a comment describing what the pattern cannot match.

**The bad-input test above is not the negative control, and a brand-new
instrument needs both before its first real finding is trusted.**
Passing the reported bad input proves the instrument can catch the thing it
was built for; it says nothing about whether the instrument reports a clean
result on input that is already fine, which is the direction a hand-rolled
checker fails silently and dangerously.
A false **negative** here -- reporting a defect that is not there -- is not
the safe-side error it usually is: it reads as a rigorous, structural
finding rather than a guess, so it invites "fixing" content that was never
broken, which can destroy real work the false positive in the other
direction never would have.

- **Do:** run a newly built instrument against a known-good input and require
  a clean (no-op) result before trusting any finding it reports elsewhere.
- **Don't:** treat an instrument's own careful construction as a substitute
  for running it against a case where the right answer is "nothing wrong".

See [`memories/office-open-xml.md`](../../memories/office-open-xml.md)'s "A
hand-built accept/reject simulator is itself an unverified instrument until
it passes a negative control", where a self-built docx tracked-change
renderer reported data loss that did not exist, and rewriting it to walk
the document in order and re-running it against the untouched original
found the bug immediately.

### Scale that from one reported input to a corpus of real ones

The rule above fixes the exact input that prompted the guard, and asks for
negative cases in the same pass so an over-blocking guard does not get switched
off.

**A uniform result across the whole corpus is a fact about the harness, not
about the subject.**

- **Do:** run a text-consuming classifier over a corpus of real inputs whose
  ground truth you know independently, before reporting it correct.
- **Do:** re-run that corpus after every widening, and treat a newly
  over-blocked legitimate input as the more urgent of the two directions.
- **Do:** read a corpus-wide uniform verdict as a harness bug until the
  harness's own plumbing has been checked.
- **Don't:** substitute more authored cases for real ones --- they inherit the
  understanding that produced the bug.
- **Don't:** treat a harness's loud failure as evidence that it works; the safe
  direction is still the wrong answer.

#### A green check on the default branch is a free labelled corpus

The section above asks for "a set whose right answer you independently know", and knowing it is usually the expensive part --- someone has to label the inputs, and a hand-labelled set is small and inherits its author's blind spot.

**Ship the audit as a flag on the instrument, not as a one-off script.**

**The audit has to enter at the instrument's own input, exactly as a negative control does.**

- **Do:** take a CI check's green on the default branch as ground truth that nothing in scope there should fire, and audit against that corpus.
- **Do:** ship the audit as a flag on the instrument, wire it into the pre-push sweep, and see it fail on a reintroduced entry.
- **Do:** run the audit through the instrument's own entry point with its real configuration.
- **Don't:** read a clean audit as evidence about false negatives --- the green is one-sided.
- **Don't:** reimplement the instrument's lookup inside the audit; that measures the table rather than the tool.

See [`algorithmatize-checks.cases.md`](algorithmatize-checks.cases.md),
"A green check on the default branch is a free labelled corpus".

#### Where the space is a product of a few small dimensions, generate it rather than labelling it

Both rungs above collect inputs somebody chose ---
the reported one, then a corpus of real ones.
A third rung opens when the inputs have structure.
Where the space is a product of a few small dimensions,
it can be enumerated exhaustively,
and every member checked against one invariant
rather than against its own expected answer.

The tell is that each round's new case differs from the last
in the value of a single dimension.
An interpreter, a flag subset, an argument form.
That is a product rather than a list,
and a product is generated rather than remembered.

Generating it takes the author's choice of members out of the loop,
which is the only part of the test that was ever wrong.
The section above already says authored cases
"inherit the understanding that produced the bug",
and prescribes a labelled corpus as the escape.
Where the space has structure you need no corpus to escape it.
You need the dimensions and one invariant.

Assert the invariant rather than a per-case expectation:
no combination of interpreter and flags discharges a wrapped read.
A case list grows by one member per round by construction,
so a green suite after each addition says only that the reported case is closed.
An invariant over a generated space cannot be satisfied
by the member nobody thought of.

**The mirror is the other half, and it is the half that gets skipped.**
A sweep asserting that nothing bad passes is one-sided,
and a matcher that rejects everything satisfies it.
So pair it with an assertion that every genuine input still passes.

**The two directions do not generate equally cheaply,
and saying so keeps the rule honest.**
A bypass is any member of the product, so the negative direction generates.
A genuine input has to be a command someone would really run,
so the positive direction stays an enumeration of realistic shapes.
Generate the direction that generates,
and enumerate the other rather than skipping it.

Report how many combinations were examined and not only how many leaked,
per [`batch-merge-and-resolve`](batch-merge-and-resolve.md)'s negative-control rule ---
a sweep reporting zero leaks and a sweep that never ran print the same line.

- **Do:** enumerate the product where the space is a few small dimensions,
  and assert one invariant across every member.
- **Do:** pair a negative sweep with a positive one,
  since a matcher that rejects everything passes the negative sweep alone.
- **Do:** say how many combinations the sweep examined.
- **Don't:** add the newly reported case to a case list
  and read the resulting green suite as evidence the class is closed.
- **Don't:** leave the positive direction unasserted because it cannot be generated ---
  an enumeration of realistic shapes is worth more there than nothing,
  and nothing is what a rewrite silently spends.

**Two loops over two dimensions are not the product,
and the shape that gets written instead is the sum.**
`for a in A: check(a, fixed)` followed by `for b in B: check(fixed, b)`
reads as having enumerated both dimensions,
and it has ---
marginally.
It visits `len(A) + len(B)` cells where the product has `len(A) * len(B)`,
and the cells it skips are every one where both dimensions vary at once.

That distinction is invisible in a diff and decisive when the invariant
is *agreement between the two dimensions*.
The held-fixed value has to be one both sides accept,
or the sweep would fail on its own baseline ---
so a sum-shaped sweep is **structurally incapable** of detecting a disagreement,
however many members each loop carries.
Every row passes, the count looks thorough,
and the defect the sweep exists for cannot reach it.

The check is arithmetic rather than judgment:
count the cells the sweep actually runs,
and compare that against the product of the dimension sizes.
Where those differ, say which cells are missing and why,
rather than reading two loops as coverage of two dimensions.

- **Do:** write the nested loop when the invariant relates two dimensions,
  and report the cell count alongside the dimension sizes.
- **Don't:** read consecutive single-dimension loops as having covered the product ---
  they cover the margins, and the margins are where agreement is assumed rather than tested.

**And where the invariant is agreement between two sites,
prefer making it structural over asserting it in prose.**
A comment instructing two key lists to stay in step
is the least enforceable form the invariant can take:
it is not compiled, not tested, and not read at the moment either list is edited.
One shared constant both sites read
converts the invariant from something maintained into something true by construction,
and leaves the sweep above to catch what the constant cannot ---
a site that reads the wrong constant, or none.

Prefer the constant, then generate the product, then report the count.
Asserting the invariant in a comment is the rung below all three,
and it reads exactly like the rung above it.

- **Do:** hoist a cross-site invariant into a shared constant before writing a comment about it.
- **Don't:** treat a comment stating an invariant as any evidence the invariant holds ---
  stating one is not enforcing one.

(Measured on [ai-config#3737](https://github.com/Morrison-Lab/ai-config/pull/3737), 2026-09-17.
A guard read a background task's id at three sites with three different key lists,
under a comment asserting that two of them must carry every spelling the module knows.
They did not, in both directions, at the moment the comment was written:
one read `TaskId` and the other did not,
the other read `conversationId` and the first did not.
Two loops pinned the spellings,
one per end, each holding the opposite end at `task_id` ---
a spelling both ends had always read.
Both loops ran green under exactly the defect,
and had done so through a full review round.
The 25-cell product fails on nine cells;
the two marginal loops fail on none.
Nine rather than four, which is what the first version of this paragraph said:
five rows where the retrieval names `conversationId`,
which the consumer's list omitted,
plus four more where the result announces `TaskId`,
which the producer's list omitted.
The count was written from the shape of the defect rather than from the run,
inside the one passage arguing that the check is arithmetic rather than judgment ---
so the example asserted a product it had not multiplied.
A later round re-ran it: post-fix suite against the pre-fix hook,
with the post-fix pair as a negative control first,
giving `All 416 cases passed` and then `15/416 cases failed`,
nine of them cross-product rows.)

(Measured on [ai-config#1947](https://github.com/Morrison-Lab/ai-config/pull/1947),
merged 2026-08-22 after six review rounds.
Four of those rounds each closed one more way of wrapping a read of the same path ---
`cat <path>`, then `sh -c "cat <path>"`, then `bash -x -c` and `python3.11 -c`,
then `python3 -c <bare path>`.
`hooks/test-no-empty-promise.py` now sweeps interpreters against ordered flag subsets
and asserts that no combination discharges,
alongside a mirror asserting that every genuine arming shape still does.
Round 3's rewrite had dropped one such shape with nothing to report it.)

### An exclusion clause has a population too, and a character it spends may carry a second meaning

The three rungs above all grow the population of *inputs* a matcher is tested against.
The reported one, then a corpus of real ones, then a generated product.
Each takes the author's choice of members further out of the loop.

None of them reaches a dimension the author never conceived, and the **exclusion clause** is where that dimension hides.
A clause names characters rather than syntaxes.
It is written against the one syntax the guard must not fire on, and a character it spends there may serve a second syntax that needed the opposite verdict.

The worked example is a guard that must distinguish *reading* a skill's file from *invoking* the skill:

```python
_NOT_PATH     = r"(?<![\w/-])"      # rejects skills/ums and ./ums-helper
_NOT_PATH_END = r"(?![\w/-]|\.\w)"
```

That is correct about paths, and it is the whole reason the clause exists.
But the `/` inside the lookbehind is doing two jobs, and only one of them was intended.
In `skills/ums` it is a path separator, so the word must not match.
In `/ums` it is a slash-command invocation, so the word must match.
One character class collapses the two, so the guard silently stops recognizing `/ums`, `/memorize`, and `/record-learnings` as invocations at all.

The discriminator sits one position further out, and splitting the single lookbehind into a pair recovers it:

```python
_NOT_PATH = r"(?<![\w-])(?<![\w.]/)"
```

A path separator carries a word character or a `.` before it.
A slash-command carries nothing, or whitespace.

The same enumeration finds a third meaning for `/`, and it is worth running on the example itself: a leading separator opens an absolute path.
The pair does not split that one, and does not need to, because `/usr/ums` is already rejected on the `r` before its separator and only a bare top-level `/ums` stays ambiguous.
A residual case you have named and sized is a different thing from one you never looked for.

**Nothing in the guard's own tests could see this**, which is the part worth transferring.
The negative cases an author writes come from the syntax the exclusion clause was aimed at.
Paths were the frame, so paths were the cases, and every one of them passed in both directions.
Slash-commands never entered the frame, so no reported input, no corpus of real ones, and no generated product contained one --- a product is generated over the dimensions you named, which is exactly the limit of the rung above.

**Three fragments now name a population a check silently fails to cover, and they are worth telling apart, because each has a different remedy.**

- [`examples-are-scanned`](../writing/examples-are-scanned.md) --- the **checker's** population: the file it scans contains its own explanatory example.
- [`grep-is-not-coverage`](grep-is-not-coverage.md) --- the **query's** population: strings are matched, and concepts get claimed.
- This section --- the **pattern's** population: a character excluded for one syntax is excluded for every syntax that uses it.

The check is cheap and runs at composition time.
Before spending a character in a class or a lookbehind, ask what else that character means in the text the matcher reads.
Ask it of the character rather than of the input, since the input you would have thought to try is the one already covered.

- **Do:** enumerate every syntax an excluded character participates in, before spending it in a class or a lookbehind.
- **Do:** split one exclusion into a pair of narrower ones when a character serves two syntaxes that need opposite verdicts.
- **Do:** assert a positive case per syntax, so the second one is checked rather than assumed.
- **Don't:** read a passing negative suite as evidence the exclusion is right --- those cases came from the syntax you were already thinking about.
- **Don't:** widen the class to admit the missing syntax --- that readmits the one the clause was written to exclude.

(Measured on [ai-config#1968](https://github.com/Morrison-Lab/ai-config/pull/1968), merged 2026-08-22.
`(?<![\w/-])` entered `hooks/no-empty-promise.py` in [#1724](https://github.com/Morrison-Lab/ai-config/pull/1724) and stood unchanged on `main` until #1968 replaced it, so for that whole interval a dispatch prompt saying `/ums` did not discharge a promise.)

### A lookaround excludes what sits on its own side of the anchor, not what the excluded form "contains"

The section above asks what *else* an excluded character means.
This asks something cheaper and prior: whether the character is reachable from
where the clause sits at all.
A lookbehind reads left of the match and a lookahead reads right of it, so a
form whose distinguishing character follows the operator cannot be excluded by
a lookbehind.
The clause does not fail visibly either --- it silently excludes some other
operator that carries the same character on the left.

The worked example is a stdout-redirect matcher:

```python
RX_STDOUT_REDIRECT = r"(?<![2-9&<>])>>?\s*([^\s;&|]+)(?![&>])"
```

`&` went into the lookbehind to exclude `>&2`.
The `&` of `>&2` sits *after* the `>`, where only the lookahead can see it, and
the lookahead already refused it.
What the lookbehind actually excluded was `&>` and `&>>`, the combined
stdout-and-stderr redirect, which is a redirect to a file and needed the
opposite verdict.

Both directions stay invisible at once.
The intended exclusion still holds, because a different clause is doing it, and
the accidental exclusion removes a form nobody wrote a case for.

- **Do:** for each character in a lookaround, name the operator it is meant to
  exclude and check which side of the anchor that character sits on.
- **Do:** test the operator you meant to exclude *and* every operator that
  shares the character.
- **Don't:** add a character to a lookbehind because the form to exclude
  "contains" it --- containment says nothing about position.

(Measured 2026-09-04 on
[ai-config#3251](https://github.com/Morrison-Lab/ai-config/pull/3251):
a `date ... &>>notebook.md` write read as a print rather than a file write and
so discharged the guard it should have tripped.)

### A reviewer's proposed widening of a class can overshoot the bug it fixes

The sections above govern the exclusion clause you wrote.
This governs the widening someone else proposes for it, which arrives with a
reason attached and so escapes the same enumeration.
The reason is almost always a claim about an *earlier stage* --- the splitter
already removed the operators, the stripper already removed the quotes, so the
class need not defend against them.
That claim is about a pattern you did not write and are not looking at, and it
is one command to open.

The reported bug was real: `RX_PRINTED_VAR`'s `[^;&|\n]*` refused a `|` sitting
inside a quoted `echo` argument.
The proposed fix was `[^\n]*`, reasoning that the segment splitter had already
removed every real operator.
Reading the splitter refutes it.
It splits on `;`, `&&`, and `||` only, so a single `|` --- as in
`echo done | grep -c $t` --- is still a live pipe inside the segment, and the
widened class would have swallowed it and discharged the guard.

The fix that held blanked operator characters inside quoted spans and kept the
class, so the quoted form passes without readmitting the operator.

- **Do:** read the earlier stage's own pattern before accepting that it removed
  what a proposed widening assumes it removed.
- **Do:** test the operator the class was protecting against alongside the
  quoted form the widening is for; a widening is right only if both pass.
- **Don't:** accept "the splitter already handled it" as a premise --- it names
  a regex, and reading it settles the question.

(Measured 2026-09-04 on
[ai-config#3251](https://github.com/Morrison-Lab/ai-config/pull/3251),
review round 3.)

### A proposed remedy is a claim about the fix, and it needs the same check as the bug report

The section above is the regex-class instance of a wider failure: a proposed
remedy is adopted because the *finding* that motivated it was verified, and
verifying the finding is mistaken for having verified the fix.
The two are different claims.
An issue report is reproduced against the tree.
Its suggested fix is not, because by the time it is written the bug already
feels understood, and a remedy that closes the reported case reads as
settled without ever running against anything the report did not show.

This is the same claim
[`address-every-comment`](address-every-comment.rationale.md)'s "the same
check applies to a fix a reviewer describes in prose" makes for a review
comment's suggested fix, and
[`challenge-the-assignment`](challenge-the-assignment.md)'s "an issue body
is an assignment you author, and its proposed fix is a second claim" makes
for the issue-authoring side of it.
What is new here is the domain: neither a regex read nor a check for
internal consistency catches a remedy that fails only once the language's
own vectorisation semantics meet it, because the proposed line is
syntactically fine and passes wherever the reporter tried it.

`hl()` aborted the whole render on a length > 1 argument, because `grepl()`
vectorises and `if` does not.
The issue reporting it, demonstrated against a two-element vector, offered
two fixes: wrap the condition in `any(grepl(...))`, or vectorise the whole
helper.
The first was adopted, and it does stop the abort on that same two-element
input --- the remedy was run against the report's own repro, and passed the
one property anyone checked, which was that it no longer errors.

It was still wrong.
The row it builds is assembled by `paste0()` over several arguments
including the text itself, and `paste0` vectorises independently of `hl()`:
a two-element argument makes the row builder emit the whole table twice
inside one document fragment, regardless of what `hl()` returns.
`hl()` itself always returned one scalar string, one highlight span or
none; `any()` only changed which *condition* selects it.
`paste0` recycles that one string across both copies, so a filled element
can be highlighted as though it were the unfilled one.
Nobody had graded the fix on the *content* of its output, only on whether
the abort was gone, so the corruption sat unnoticed for several rounds
until a later adversarial pass rendered the fixed code on the same
two-element input and read what it actually produced.
The remedy that shipped took neither of the issue's two options as its
fix: `any()` survives only as defence in depth, behind a guard that rejects
a non-scalar argument outright, naming it, rather than trying to make one
render correctly.

- **Do:** grade a proposed remedy, the reporter's own included, on the
  *content* of its output against the report's own input, not on whether
  the originally reported symptom (an abort, an error, a crash) is gone.
- **Do:** read every call downstream of a value a remedy collapses to a
  scalar, since a sibling call can still vectorise over the original
  argument while the collapsed value stays fixed across it.
- **Don't:** read an issue's "suggested fix" section as pre-validated because
  it arrived attached to a verified bug report.

(Measured on [ucdavis/hac.sap#26](https://github.com/ucdavis/hac.sap/issues/26),
filed 2026-09-02, and its fix in
[ucdavis/hac.sap#43](https://github.com/ucdavis/hac.sap/pull/43), still open
as of this writing.
The corruption was caught and mutation-tested by a later adversarial-review
round within that same PR, before it ever reached `main`.)

## A negative control must enter at the real input

[Test the instrument against the incident that prompted it, verbatim](#test-the-instrument-against-the-incident-that-prompted-it-verbatim) says to test a guard against the incident that prompted it.

- **Do:** inject the control at the instrument's real input, and let it travel
  the whole path.
- **Do:** name the stages the control covered alongside the clean result.
- **Don't:** hand the control to the stage you already trusted.
- **Don't:** call an instrument trustworthy on a control that skipped its
  weakest step.

**A control's patch point drifts, and the drift is invisible in every configuration you are likely to run it in.**

The rule above is about where a control *enters*.
This is about the entry point silently ceasing to be one.
A control that neuters the instrument --- replacing a veto with a never-match, patching a function to a no-op --- names the function it patches, and a later refactor can move the real work to a sibling.
The patch then applies to code nothing calls.
Nothing errors, because the name still resolves and the patch still succeeds.

What makes this survivable long enough to ship is that the control keeps returning a healthy number.
A control comparing two revisions reports a large divergence whenever those revisions genuinely differ, whether or not the neutering did anything --- so every local run over a real change looks exactly like a working control.
It reads zero only when the two revisions are *identical*, which is the self-comparison case a dirty working tree never produces and a clean CI checkout produces on every run.
So the configuration that exposes the defect is the one a local session structurally cannot reach, and CI is the first thing to see it.

This is wiring rot rather than the blindness [`fail-fast`](../principles/fail-fast.md)'s fifth cause describes.
There the control is correctly attached and the subject's own fallback absorbs the failures;
here nothing absorbs anything, because the control is attached to code no longer on the path.
The distinction matters for the remedy: a fallback wants its bucket measured, while a detached control wants its target re-derived from the call the instrument actually makes.

The generalization is the part worth carrying: **a control validated only in a configuration where it cannot fail is indistinguishable from one that works.**
Run every control at least once in the configuration where its own expected answer is the boring one --- identical inputs, an empty diff, a no-op change --- and confirm it says so.

- **Do:** derive a control's patch target from the call the instrument actually makes, rather than from a function name you remember it making.
- **Do:** run the control once against identical revisions and confirm it reports zero, before trusting any non-zero it reports.
- **Do:** re-run every control after a refactor that renames or splits a function, treating the rename as a change to the control.
- **Don't:** read a healthy-looking divergence count as evidence the control fired --- a genuine difference in the inputs produces the same number either way.
- **Don't:** validate a control only in the configuration your working tree happens to be in.

(Measured 2026-08-28 on [ai-config#2515](https://github.com/Morrison-Lab/ai-config/pull/2515).
The negative control patched `strip_cited_finding_vocab` after the scans it guards had moved to `strip_cited_finding_vocab_with_mask`.
Local runs kept reporting a plausible divergence;
CI, which compares a clean checkout against itself, was what caught it.
Re-pointed at the function the scans actually call, the control fires as it should: measured 2026-08-28, it produces 120 divergences within the first 8,000 generated bodies, the first at index 485.
That is what a control catching something looks like, and it is the reading the dead one had been imitating.)

## A baseline verdict is a detection only when the disputed construct alone produces it

The section above audits whether a control's wiring still reaches real code.
This audits something upstream of wiring: whether the control's own positive result, the one a comparison is trusting as ground truth, was actually produced by the thing under test.

A comparison against `origin/<default-branch>` is a negative control in the ordinary case: the baseline should classify a construct the same way the branch does, and a difference reads as a regression the branch introduced.
That reading assumes the baseline's classification is itself correct, which a bare pass/fail comparison never checks on its own.

Isolate the disputed construct and re-run the baseline alone before trusting a "the branch is worse than main" finding.
If the baseline's flag survives with every unrelated confound removed, it is earned, and the branch is regressing a real detection.
If the flag depends on something else entirely --- a citation, an adjacent construct, a different span of the same input --- the baseline was never detecting the disputed construct in the first place, and the branch is not losing anything the baseline earned.

- **Do:** before reading "worse than baseline" as a regression, isolate the disputed construct and confirm the baseline flags it alone, with whatever might be producing the flag by coincidence removed.
- **Do:** treat a baseline verdict that depends on an unrelated span (a citation, a comment, a different sentence) as unearned, whatever the raw pass/fail comparison reports.
- **Don't:** trust a baseline comparison's verdict as ground truth without checking what actually produced it --- a coincidental over-flag is not a detection, however cleanly it lines up with the disputed input.
- **Don't:** conflate this with the negative-control check above: that one asks whether the control still executes real code, and this one asks whether a control that IS executing and IS flagging is flagging for the right reason.

(Measured 2026-08-30 on [ai-config#2668](https://github.com/Morrison-Lab/ai-config/pull/2668), the same module as the case above;
reproduced directly against `origin/main`'s `scripts/check-pr-fully-clean.py` via `classify_verdict`, not taken on report.
A body ending in a correct `### Verdict` / `**Ready for merge**` heading, with no citation anywhere in it, classifies `clean`.
The same body with one addition --- a narration line citing a past round, `(posted 2026-08-30T05:22:14Z, verdict **Needs more work**)` --- classifies `not-clean` on `origin/main`.
Remove only that citation and keep the same clean heading: `clean` again.
So main's not-clean flag on the cited body was never a detection of anything the body's own current verdict says;
it was produced entirely by the literal bolded phrase inside the citation, matched exactly as if it were a live statement --- the exact false positive the PR exists to remove.
A comparison that read the branch's `clean` on this body as "worse than main" would have had it backwards: the branch was not losing a detection main had earned, it was correctly declining to make the one main was making by accident, and isolating the citation is what showed that rather than another vocabulary patch on the branch's own scan.)

## A checker that returns the same verdict on the broken tree is not evidence the fix worked

The two sections above audit a control built for one comparison.
This audits a **pre-existing** checker cited as verification --- the CI gate, the linter, the repo script you ran after the fix and reported green.

Citing one feels like the strongest move available, because it is mechanical rather than a judgment, and because the rest of [`algorithmatize-checks.md`](algorithmatize-checks.md) argues for exactly that.
But an instrument earns a citation by *discriminating*, and a green verdict alone cannot say whether it did.
A check that is silent on the property under repair reports clean on the fixed tree, on the broken tree, and on the untouched original, and all three readings are indistinguishable.
The verification is then vacuous while reading as the most rigorous sentence in the reply.

This is the default outcome rather than a rare one.
A gate is often configured **lenient** on exactly the property a style fix is about, since a rule the corpus already violates at scale is the rule a repo turns off to get a green baseline --- so read a check's configuration rather than assuming the rule is on.
And a green result invites no follow-up, so nobody asks the one question that settles it.

So run the check against the **unfixed** tree before citing it.
If it is green there too, it is not the instrument for this claim, and the job is to find one that discriminates --- which usually means measuring the property directly rather than looking for a gate that already exists.
A distribution beats a pass/fail here: a property's *signature* is visible in a histogram where a threshold shows nothing.

- **Do:** run the cited check against the pre-fix tree and confirm it goes red before reporting it as verification.
- **Do:** read a check's own configuration for whether the relevant rule is enabled at all, rather than inferring it from a clean run.
- **Do:** measure the property directly, and prefer a distribution or a count over a pass/fail, when no existing gate discriminates.
- **Don't:** cite a green gate as evidence a fix landed --- green is the same answer it gives to no fix at all.
- **Don't:** treat "two independent checks agree" as corroboration when neither has been shown able to disagree.

See [`algorithmatize-checks.cases.md`](algorithmatize-checks.cases.md), "A citation to a check that answers the same on every tree, and two retractions of it".

**A corollary, measured on [ai-config#3395](https://github.com/Morrison-Lab/ai-config/pull/3395), where the rule above was loaded and the citation was made anyway.**

**Re-enabling the disabled rule is the wrong remedy.**
The bullets above say to read the configuration, and to measure the property directly when no gate discriminates;
neither names the move that finding a disabled rule actually invites, and that move makes things worse.
A rule is disabled repo-wide precisely because the corpus already violates it at scale, so turning it back on floods every future diff with that drift and the disable returns within a release.
The substitute is a scan over **added lines only**, which is what the disable exists to permit --- the same scoping argument `validate.yml`'s own `check-new-line-breaks` comment makes for `MD013`.
Measured: `markdownlint-cli2` reported `753 file(s)` and `0 error(s)` over a diff carrying a blanks-around-lists defect, since `.markdownlint-cli2.jsonc` sets `MD032` false;
an added-lines scan for the same shape found it immediately.

- **Do:** write a diff-scoped scan for the property when the rule is disabled, rather than re-enabling it.
- **Don't:** re-enable a repo-wide disable to close the gap --- that reflags the drift the disable exists to tolerate.

## A control that borrows its near-copy from content the test does not own

The three sections above audit whether a control fires, whether it fires for
the right reason, and whether the instrument it cites can ever disagree.
This audits where the control's own *material* came from.

A negative control needs a near-copy: something that resembles the thing under
test closely enough that its survival proves the check was specific rather than
lucky.
The cheapest near-copy is usually already lying around, elsewhere in the very
file the check scans, and reaching for it feels like reuse rather than like
coupling --- the corpus supplied it, so nobody wrote it, so there is nothing
that looks like a fixture to review.

Two costs follow, and only the first announces itself.

**The test becomes hostage to edits it has no relationship with.**
The borrowed passage belongs to whoever wrote it, for their own reasons, and
they may move it, reword it, or split the file it lives in without ever opening
the test.
The suite then goes red with the checker unchanged and the property under test
untouched, which is the most expensive failure shape there is: it reads as a
regression in the thing being guarded.

**The control may also never have discriminated**, and that half is silent.
A borrowed passage sits wherever its own author put it, which is usually
outside whatever scope the checker actually applies --- so the mutation the
control exists to catch was always going to be caught by the scoping, and the
control was measuring nothing.
Nothing distinguishes the two cases from a green run, which is why the
rules in [`mutation-testing.md`](mutation-testing.md) are the instrument here rather than a
re-reading.

The remedy is that a test constructs its own near-copy.
A literal written in the test file is owned by the test, reviewed with it, and
moves only when someone editing the test moves it.

- **Do:** write a control's near-copy as a literal in the test file, so the
  test owns every string its verdict depends on.
- **Do:** when a control must reference live corpus content, assert on the
  property the check is scoped to rather than on a passage the check never
  reads.
- **Do:** treat a control going red after an unrelated edit as a finding about
  the control's provenance, not only as a merge conflict to patch.
- **Don't:** reach for an existing mention elsewhere in the scanned file as a
  near-copy --- its author owes your test nothing.
- **Don't:** read a control's green run as evidence it discriminates; mutate
  the checker and confirm the control goes red.

(Measured 2026-09-17 in `Morrison-Lab/ai-config`.
`scripts/test_check_github_actions_step_if.py` replaces one required sentence
in `memories/github-actions.md` with a variant, then asserts that a bare
`GitHub auto-applies` still appears in the mutated text --- a mention it
borrows from a different bullet several hundred lines further down the same
file, which the test never wrote.
The first cost was reported by the session that hit it: splitting that file at
the 1250-line cap moved the borrowed bullet out and turned the assertion red
with `scripts/check-github-actions-step-if.py` unchanged.
That split is not in this tree, where the borrowed mention is still present, so
it is recorded as that session's account rather than as a measurement.
The second cost was measured directly and is reproducible here: loosening the
checker's own required needle to a bare `GitHub auto-applies` leaves the suite
at 31 passed, 0 failed.
The mutation survives because `required_findings()` is scoped by
`extract_section()` to the step-if bullet, and the borrowed mention sits
outside that bullet --- so the specificity the control is written to
demonstrate is supplied by the scoping, and the control never tested it.)
