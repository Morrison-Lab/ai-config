Never take shortcuts, and never copy-paste or pattern-match blindly.
Before reusing a structure --- a template, a working script, a
neighbouring file's shape, a pattern from another tool --- state what the
original was **for** and what the new one is **for**, and confirm those
are the same kind of thing.
When they differ, the template does not transfer, however well it fits
mechanically.

This is not an argument against reuse.
[`dont-reinvent-wheel`](../principles/dont-reinvent-wheel.md) and the
3Rs "recycle" lens both push toward adapting what exists, and they are
right.
This is the check that makes adaptation safe: structural fit is
necessary and is not sufficient.

## The tell: your checks confirm the mechanism, never the purpose

The reason this survives ordinary diligence is that every check you
naturally run after adapting a template asks whether the **mechanism**
works, and none asks whether the **purpose** survived the substitution.

Same interface, same event, same test convention, passing tests: all
green, and the thing now does the opposite of what it should.
Nothing fails, so nothing prompts the question.

Two properties make it invisible from the inside.

**A template you wrote yourself, recently, gets the least scrutiny.**
Reusing something you just built and verified feels like *consistency*
rather than like assuming.
A pattern borrowed from a stranger's repo would have prompted more
suspicion than one you authored ten minutes earlier, which inverts the
scrutiny the situation actually warrants.

**Structural validity reads as evidence.**
The verification confirmed that the mechanism functions, not that the
mechanism should exist --- the same shape
[`fixtures-are-not-evidence`](fixtures-are-not-evidence.md) describes for
a fixture that has been green so long it reads as a specification.

No instrument decides this, and that is not an oversight.
Structural sameness is mechanical; purpose sameness is not, so it lands
squarely in the judgment residue
[`algorithmatize-checks`](algorithmatize-checks.md)'s "Limits" section
reserves.

## Not the opposite failure

`memories/preferences.md` uses "pattern-matching" pejoratively for
reading an example **too literally** --- applying a rule only to the
case it illustrates instead of to the principle behind it.
This rule warns about reading a template **too loosely**, carrying its
structure into a case whose purpose differs.

Same phrase, opposite directions, and they do not conflict: generalize
the *principle* a rule teaches, and do not generalize the *structure* an
implementation happens to have.

## The check

Two sentences, written out rather than felt:

1. The original exists to do X.
2. This new one exists to do Y.

Then ask whether X and Y are the same kind of thing.
When they are not, keep the interface if it genuinely helps and rebuild
the behaviour from the new purpose --- do not carry over the parts you
have not justified.

- **Do:** name the original's purpose and the new one's, out loud, before
  adapting a structure.
- **Do:** treat a template you authored recently as needing *more*
  scrutiny than a borrowed one, not less.
- **Don't:** read a passing test suite as evidence that the borrowed
  shape belongs --- it establishes that the mechanism works, never that
  it should exist.
- **Don't:** infer a convention from a sibling tool's shape without
  checking that tool's own reference for it.

## A bulk copy has the same failure at the level of a whole file

The check above assumes you are adapting one template you can look at.
A "port the set of X from repo Y" task usually copies a **directory tree**
instead, and the failure mode shifts from *purpose mismatch* to *state
mismatch*: some files in the incoming tree are genuinely new to the
target, and others already exist there under a different path, with their
own history.
A wholesale `cp -R` (or equivalent) cannot tell the two apart, so a file
that should have been a pure rename gets silently replaced by the source
repo's own, possibly-diverged copy.

Run the same two-sentence check per file rather than once for the whole
tree: does this path already exist in the target, and if so, is the
source repo's version authoritative for it, or is the target's own
history?
When the file already exists, treat the operation as a **relocation**
--- write the target's own current content (`git show <old-ref>:<old-path>`)
at the new path --- not an import.
Reserve the source repo's copy for files genuinely new to the target.

- **Do:** before bulk-copying a directory tree, check each incoming path
  against the target repo for an existing equivalent.
- **Do:** relocate an existing file with its own content intact; import
  only what's actually new.
- **Don't:** let a directory-level copy operation decide, by omission,
  that the source repo's version of a shared file wins.

## When two variants of one helper exist, the error asymmetry picks between them

The check above asks what the original was for and what the new one is for, and
for most structures that comparison is about behaviour.
For a **guard** helper it is about direction: what such a helper is *for* is
which way its mistakes fall, and two helpers can compute the same thing and
differ only there.

A codebase that has already learned this lesson once tends to carry two
variants of one anchor --- a narrow one enumerating what it accepts, and a
permissive one accepting everything it cannot rule out.
Both are live, both are right for their own consumer, and neither is a stale
copy of the other.
So a new consumer poses a real choice, and "which one is the real one" is not a
question with an answer.

**Reusing the narrow one is the default, and it is a decision nobody notices
making.**
It is usually older, usually named as though it were canonical, and composing
it reads as consistency rather than as picking a failure direction.
[`fail-fast`](../principles/fail-fast.md)'s safe-direction rule already says to
ask which way an unforeseen case falls --- but that rule fires while you are
*designing* a guard's shape, and reusing an existing helper does not feel like
shaping anything.

**A masking decision inverts the asymmetry relative to the matching passes it
feeds.**
A matching pass errs safely by over-matching: a false positive is a spurious
block that a documented override clears.
A pass deciding whether to **skip** text errs safely by over-detecting, which
is the opposite arithmetic --- judging some text worth scanning costs a scan,
while judging it inert deletes the evidence before any matcher runs.
So the narrow variant is the safe reuse in one and the dangerous reuse in the
other, and the two sit in the same file.

Derive the direction rather than recalling it.
Name what a false positive costs this consumer and what a false negative costs
it, one sentence each, and take the variant whose likelier error is the cheaper
one.
Where the helper runs upstream of the thing that would have caught the miss,
the false negative is usually unrecoverable, which settles it.
`hooks/no-thread-model-claim-without-get-session.py` first copied its siblings' inline-code masking, so a claim naming `claude-opus-5-5` in code font passed unseen (ai-config#5547, caught by a Flash review, 2026-11-12).

- **Do:** state what a false positive and a false negative each cost the NEW
  consumer, and choose the variant from that comparison.
- **Do:** treat a helper running upstream of a matcher, deciding what the
  matcher gets to see, as having inverted asymmetry relative to that matcher.
- **Don't:** pick between two live variants by which looks canonical, or by
  which the neighbouring code happens to use.
- **Don't:** read composing an existing helper as exempt from this check ---
  reuse is where the direction gets chosen without being decided.

## The mirror failure: a new check beside a sibling inherits none of its guards

Everything above prices reuse that should not have happened.
The mirror is reuse that should have and did not:
authoring a check, query, or command block **beside an existing sibling**
that does the same kind of job,
and writing the minimal version instead of mining the sibling's guards.

A sibling check encodes the domain's already-discovered failure modes.
Its extra clauses are not style --- each one is a fix somebody already paid
for, frequently with its own verified rationale sitting right next to it.
A minimal parallel check re-opens every one of those holes at once,
and nothing flags it,
because a new block that works on the happy path reads as complete.

The check is mechanical:
**diff the new block against its sibling clause by clause,
and for every guard the sibling carries,
either transfer it or state why it does not apply.**
A guard you cannot explain skipping is one you skipped by not looking.

- **Do:** enumerate the sibling's guards --- its filters, reductions,
  state carve-outs, `set -o pipefail`, self-containment --- and account for
  each in the new block before pushing.
- **Do:** state beside the new block why an inherited-looking guard is
  absent, when it genuinely does not transfer.
- **Don't:** write the minimal parallel check and let review restore parity
  one guard per round.
- **Don't:** read "my new block works" as evidence it is finished --- the
  sibling's guards exist for the inputs the happy path never shows.

(Morrison-Lab/ai-config#1490, 2026-08-15/16: a human-review query was added
beside two siblings --- the Copilot query and the `CHANGES_REQUESTED` check
--- in `pr-status`/`pr-status-all`.
Four of the PR's eight review findings were guards those siblings already
carried, restored one round at a time: the per-reviewer
`group_by(.user.login)` reduction (round 1), the `DISMISSED` carve-out
(round 2), the self-contained `head=` fence (round 3), and
`set -o pipefail` (round 4).
Each sibling guard had its own documented rationale one screen away when the
minimal query was written.)

**The sibling is sometimes not a separate artifact but the other branch of the
same decision**,
and this form of the failure is harder to see.
Above, two blocks do the same kind of job in different places,
so the sibling is visibly a model to copy from.
Here there is one decision with two paths to it ---
a new discharge condition, an extra early return,
an alternative source for a value ---
and the guard the old path carries is a precondition on the *decision*,
not a detail of the old branch.
Nothing marks it as inheritable,
because from inside the new branch its absence looks like nothing at all.

**The omission is especially likely in a fix.**
A new branch added to correct a bug exists precisely to handle a case the old
one got wrong,
so deliberate differences from the old path are the point ---
which is exactly what makes a dropped guard look intentional.

The clause-by-clause diff above still applies,
asked of the **older** branch.
What must be true before it fires?
Does the new path require it too?
Reading the new branch alone cannot answer either question.
Then write the test they imply:
exercise the new path with the old path's precondition violated.
That is the cross-branch case a branch-local test is likely to miss,
and it is where this recurred.

- **Do:** treat the other branch of a shared decision as a sibling, not only a
  neighbouring block.
- **Don't:** exempt a bug fix --- it is the case where the omission is most
  likely and reads most like a decision.

(Morrison-Lab/ai-config#1850, 2026-08-21: a guard comparing a claimed clock
time gained a second discharge path, reading a captured value where the
existing path read a position.
The existing path required the reading to be newer than the previous message;
the new one carried no position at all, so a reading from hours earlier
discharged any later claim that happened to land within tolerance --- which is
the bug the PR existed to fix, in a new shape.
The missing gate was invisible from inside either path: the position-reading
path carried it as an ordinary condition, and the value-reading path simply
never mentioned it.
The reviewer located the missing gate by asking what the position-reading path
required.)

**A sibling's DEFAULT is a guard too, and it is the easiest one to miss ---
nothing marks a default argument as load-bearing, so a helper written beside
a sibling that happens to call a *different* function inherits the shape and
not the default.**

A test helper modeled on a neighbouring test's call carried the same
structure --- same helper pattern, same style of setup --- but the
neighbouring test called a sibling simulation function that supplied its own
default for a required argument (`noise_limits`).
The function the new helper actually called had no such default; the
argument was mandatory there.
The helper omitted it anyway, because the sibling's call worked without it
and nothing in the sibling's shape signalled that the omission was the
sibling function's own default doing the work rather than the argument being
optional in general.
Every call through the new helper errored.

The clause-by-clause diff this section already prescribes catches this the
same way it catches a dropped `set -o pipefail` or a dropped carve-out: ask,
for each argument the sibling's call omits, whether it omits it because the
argument does not apply here or because *that function* supplies a default
for it.
The second case is the one that does not transfer.

- **Do:** check each argument a sibling call omits against that sibling's
  own function signature, not against the new function's --- an omission is
  only safe to copy when the same function supplies the same default.
- **Don't:** read "the sibling test's call works without this argument" as
  evidence the argument is optional; it may only be optional for the
  function the sibling calls.

(`UCD-SERG/serocalculator#668`, 2026-09-01.)

**A shared helper often bundles several guards behind one call, and opting out of it for one of them forfeits every other guard it carried too --- not only the one you meant to leave.**

Every case above is about a caller that never went through the sibling's helper.
This one is the caller that used to, and had a real reason to stop: it needs something the shared helper's own abstraction discards, so it drops down to a lower-level input the helper never accepted.
The guard it meant to leave behind is visible --- that is the whole reason for opting out.
The guards it did not mean to leave are not, because nothing marks a helper's OTHER protections as riding along with the one just abandoned.

The loss is silent for the same reason the mirror failure above is: the opted-out detector still runs, and it still finds real cases, so it reads as working.
What it also does is re-open every false positive the shared helper used to suppress for everyone, on the one caller that stopped asking for suppression.

So the check is the same clause-by-clause diff this section already prescribes, run in the other direction: for a detector that opts OUT of a shared helper, enumerate every guard that helper provided and decide, for each, whether this detector still needs it.
The fix is not to reuse the whole helper (the original reason for opting out is usually still true, and reusing it can reintroduce the exact problem the opt-out solved) and not to rebuild nothing (that is the bug) --- it is a narrower replacement carrying only the subset still needed, confirmed against a fixture for each guard it restores.

- **Do:** when a detector opts out of a shared helper for one specific reason, list every OTHER guarantee that helper provided and decide whether the opted-out detector still needs each one.
- **Do:** build a narrow replacement that restores only the guards still needed --- not the full shared helper, which can reintroduce the problem the opt-out exists to solve.
- **Don't:** assume an opted-out caller keeps a sibling's guards merely because both call variants of "the same" helper family;
  an opt-out inherits nothing until checked clause by clause, the same as a from-scratch sibling.
- **Don't:** read "the detector still finds real cases" as evidence it kept the shared guards --- a false positive is invisible from inside the detector that produces it.

(Morrison-Lab/ai-config#3346, 2026-09-09, adversarial review of a fix already under review.
Four of `scripts/check-rendered-page.py`'s five detectors read through `_visible_text` (`_list_failed` by way of `_paragraphs`), whose `SKIP_TAGS` excludes `<code>` and `<pre>` subtrees among other things;
`_bad_citation` additionally runs a structural regex over the raw HTML, for a reason its own docstring gives.
`_katex_error` could not use it --- the signal it needs is a `class=` attribute, which `_visible_text` discards by design --- so it read raw HTML directly, and with that call went the `<code>`/`<pre>` exclusion nobody had asked it to give up.
A page documenting the checker's own patterns, with a sample error quoted inside a code block, scored itself broken.
The fix was a second, narrow parser (`_StripCode`) that strips only `<code>`/`<pre>` and nothing else --- reusing the full `SKIP_CLASS` would have reintroduced a version of the original bug, since it also excludes `katex`/`math`, the very wrappers a real error sits inside.
See [`fact-check-tests`](../coding/fact-check-tests.md#a-predicate-a-fix-adds-needs-mutation-in-both-directions-not-just-reversion)'s "predicate needs mutation in both directions" section for how the replacement itself was verified, from the same review.)

## Reusing a CLAIM: its truth conditions travel with the question, not the sentence

Every section above reuses a **structure** --- a template, a directory tree, a
guard helper --- and each fails by carrying a shape into a purpose it does not
fit.
A sentence is reusable in the same way and fails differently, because a
structure at least *looks* like something that might not belong, whereas a
true sentence copied verbatim looks like the safest possible move.

The failure is that a claim is only ever an answer to a question, and the
question is the part that does not get copied.
Move the sentence into prose that asks something else and the words are
unchanged while the assertion is not, so the usual reuse check --- does the
mechanism still work --- has nothing to bite on.
Nothing here is a paraphrase error either, which is what makes re-reading the
source useless as a detector: the source is still right about its own subject.

**The threat model is the question that changes most often and is stated
least.**
A claim about identity, provenance, or authorship is answering some implicit
"as against what?", and the answer is usually a *cooperative* world when the
sentence is first written.
Restate it where an adversary is in scope and it silently acquires a stronger
reading, since text that merely distinguishes a friendly case from another
friendly case now reads as resisting a hostile one.

**Two questions decide it, and they are cheap:**

1. **What is this claim ruling out?**
   Name the alternative it distinguishes against.
   A claim that separates A from B says nothing about C, however confidently
   it is phrased.
2. **Does the destination rule out more?**
   Read what the *new* surroundings assert, not what the source did.
   A destination that establishes untrusted input, concurrency, or a second
   actor has widened the question, and the sentence has not kept up.

**Expect the answer to be a demotion rather than a deletion.**
The claim usually survives with its scope named, and frequently one direction
of it survives outright --- a signal too weak to confirm a thing can still be
strong enough to rule it out.
Keep the surviving direction and say which one it is, since "this is weaker
than it looked" is not the same finding as "this is wrong".

Note that the checks the rest of this fragment prescribes all pass here.
No test fails, no mechanism misbehaves, and the two-sentence purpose
comparison is about what an artifact is *for*, which a sentence does not
obviously have.
So this needs its own trigger: **the act of quoting yourself.**

- **Do:** name what a claim rules out, and re-read what the destination rules
  out, before restating the claim there.
- **Do:** demote to the direction that survives, and say which direction that
  is, rather than deleting a claim whose scope merely shrank.
- **Do:** treat a destination that introduces an adversary, a second actor, or
  concurrency as having changed the question, even when the sentence is
  copied verbatim.
- **Don't:** read "the source says exactly this" as clearing a claim --- the
  source is answering its own question, which is the one thing the copy leaves
  behind.
- **Don't:** rely on the structural purpose check above to catch it; a
  sentence has no interface, no tests, and no shape to compare.

(`Morrison-Lab/wai#54`, 2026-08-09, review finding 5.
[`memories/github-mcp-tools.md`](../../memories/github-mcp-tools.md) said a
webhook comment ending in the Claude Code attribution footer is
"mechanically, unambiguously your own post" --- sound for its own question,
separating a self-echo from a **human** reply.
Quoted into a chapter that states a threat model, it became false twice over:
the footer is body text anyone who can comment can paste, and it names a
class rather than an instance, so a concurrently-watching PR Steward carries
the identical footer.
The absence of a footer survived both objections and was kept.
The source file was not written with a threat model in view: grepping it at
`7d84365`, this change's own base, for
`untrusted|attacker|adversar|injection` returns zero hits.
That is the point rather than a mitigating detail --- the claim did not
change, and the question around it did.

Anchor that grep to the base ref rather than running it bare, because this
same change edits that file and introduces two of those very words.
A bare present-tense count would therefore have been true when written and
false on merge, which is this section's own subject arriving one artifact
early: the sentence stayed put while the file underneath it moved.)

## Replacing a text scan with a structural walk drops whatever the text scan reached incidentally

Every section above is about reuse: a template, a helper, a claim, carried
somewhere it does not fit.
This is the inverse move --- a **replacement** --- and it inverts the check
along with it.
There the purpose is what fails to transfer while the structure fits.
Here the purpose transfers exactly, the new implementation is better on every
case anyone names, and what fails to transfer is the old one's **reach**.

The shape is a regex, a glob, or a `grep` giving way to something that parses.
Parsing is the right call: it is precise where the scan was approximate, and
it stops matching things that merely look like matches.
But a text scan's population is *whatever the pattern happened to hit*, and
that set is written down nowhere.
It is not in the code, which contains only the pattern.
It is not in the tests, which cover the cases someone thought of.
So the new walk is checked against the old one's **purpose**, which it serves
perfectly, and never against its **extent** --- and the difference is silent by
construction, because the dropped population is definitionally the one nobody
enumerated.

It is worse than an ordinary regression on two counts.
The replacement reads as a strict improvement, so it attracts less scrutiny
than an equal-power rewrite would.
And the loss is invisible to the tests written *for* the replacement, since
those are derived from the new design.

The check is one question, asked before the old code is deleted rather than
after: **what did the old pattern match that I have not thought about?**
Answer it by running the old pattern and reading its output, not by reasoning
about it.
A line-anchored `^\s*token:` is described in one clause and matches several
unrelated constructs, and enumerating them takes one command.

- **Do:** run the pattern being retired and read every line it matched, before
  deleting it.
- **Do:** write a test for each construct the old form reached that the new
  design did not set out to cover --- those are the regressions, and nothing
  else will catch them.
- **Don't:** treat "the new implementation is strictly more precise" as
  evidence it is at least as complete; precision and reach are different axes
  and a parser trades one for the other by default.
- **Don't:** derive the replacement's test set from the replacement's own
  design, which is what makes the loss unobservable.

(`Morrison-Lab/gha#719`, 2026-08-28, twice in one diff.
A `^\s*token:` regex was replaced by a walk over parsed steps, which dropped
job-level `with:`/`secrets:` blocks the regex had covered incidentally --- a
reusable-workflow caller passes values through those, and no walk over `steps`
reaches them.
Separately, a `^\s*uses:` regex was replaced, and there the audit had to be
checked against *both* step spellings rather than the one the regex saw.
Both were found by an external reviewer; neither was visible to the new
suite's own cases.)

## In review

Flag a diff that introduces a structure closely mirroring an existing one
where the two serve different purposes, and ask for the purpose
comparison rather than for the mechanism to be re-tested.

Flag a claim quoted or paraphrased out of another document into prose whose
surroundings assert more than the source's did --- an adversary, a second
actor, concurrency --- and ask what the claim rules out rather than whether it
is faithfully reproduced.
Verifying it against its source is the check most likely to be offered here,
and it is the one that cannot fail.
This is the arrival path for the "correct-looking implementation of the
wrong strategy" case in
[`fact-check-code-logic`](../coding/fact-check-code-logic.md)'s strategic
correctness section: the wrong strategy usually got there by copying a
working neighbour.

Flag a "port/adapt from repo Y" diff that replaces an existing file's
content with Y's version and calls it a move --- check whether the diff
is a pure rename (no hunks) or carries an unexplained content change
riding along with it.

Flag a new consumer composing one of two live variants of the same guard
helper with no statement of why that variant, and ask for the two-sentence
cost comparison rather than for the composition to be re-tested --- the
mechanism works either way, which is exactly why it passes review.

(Corrected 2026-07-30: "cai: never take shortcuts, never copy-paste or
pattern match blindly; always think twice and critically about what you
are doing and how it might be wrong."
A `Stop` hook that blocks a message had just been written and verified.
Minutes later, asked to make a different rule mechanical, the session
reused that shape and swapped the regex --- producing a hook that would
have blocked *error admissions*.
The existing hooks block messages that are wrong to send; an error
admission is right to send, so the copy inverted the purpose while
remaining structurally valid at every step, with passing tests.
An earlier instance of the same failure is already recorded narrowly in
`memories/r-linting.md`: a `.jarlignore` invented by analogy to other
tools' ignore-file conventions, structurally plausible and silently
inert, because nobody checked that tool's own config reference.)

(Caught by review, 2026-08-07: `UCD-SERG/serocalculator#639` ported a set
of Quarto extensions from `Morrison-Lab/rpt`.
One of them, `slidebreak`, already existed in the target repo at a
different path.
A wholesale `cp -R` of rpt's whole extension tree overwrote it with
rpt's own, trivially-diverged copy --- an `author:` field changed and
two blank lines picked up trailing whitespace, neither mentioned in the
PR description or commit message.
The `@claude` review caught both as "unexplained side effects of a
rename"; the fix was `git show <old-ref>:<old-path>` at the new path
instead of the source repo's copy.)

(`Morrison-Lab/ai-config#1287`, 2026-08-08, rounds 5 and 6:
`hooks/no-unauthorized-merge.py` carries two command-position anchors by
design.
`LEAD` enumerates what may precede a command word; `PERMISSIVE_LEAD` treats
every position as a command position and instead blanks text that provably
cannot execute, and the file's own comment states why --- "enumerating what may
precede a command word cannot be finished".
Round 4's fix composed `LEAD` into `HEREDOC_EXECUTOR`, which reads as the
correct move and is the one the previous round's finding asked for.
But `HEREDOC_EXECUTOR` decides whether `mask_heredocs` blanks a heredoc body as
inert prose, and it runs at step 2 of `offending()`, before either matching pass
sees the text.
Round 5's review states the asymmetry directly: "getting it wrong doesn't just
miss a match in one pass, it destroys the evidence before either pass runs",
and demonstrated `f() { bash <<EOF ... EOF; }; f` and a `case`-arm equivalent
allowing at the PR head while `main` blocked both.
Round 6 then found the same variant choice costing the guard again, over a
wider class and a second path: `KEYWORD_PREFIX`'s closed enumeration misses any
unenumerated wrapper (`timeout`, `nice`, `setsid`, `xargs`, `builtin`) and any
flag after an enumerated one (`sudo -u user`, `sudo -E`), for both the heredoc
path and the executor's quoted operand (`bash -c "..."`, `eval "..."`), with a
14-row table showing every one allowing at the head and blocking on `main`.
Both rounds trace to composing the narrow variant into a consumer whose false
negative is unrecoverable, and neither is a defect in `LEAD` itself.
Round 5's suggested direction is this rule's remedy stated as a design change: "invert the default the way pass 2 already did --- treat a heredoc as executing unless its introducing line is provably fed to a non-executing consumer".)

**The general form, and why the two occurrences above are enough to state it.**
Both are the same shape: a branch the code could not resolve, whose DEFAULT decided the guard's safety, chosen on a ground other than the condition being tested.
Round 5's is `HEREDOC_EXECUTOR` deciding whether a heredoc body is inert prose --- a question about the body's CONSUMER, settled before either matching pass sees the text.
Round 6's is `KEYWORD_PREFIX`'s closed enumeration of what may precede a command word --- a question about which wrappers someone thought to list.
Neither ground is "can this code tell what the text does".

The test that catches both, before any third case is needed: for every "cannot tell" branch, say what the default does, and check that the ground for that default is the CONDITION the branch tests rather than something adjacent to it.
A ground that names bash's parser, or the caller's intent, or the code this was copied from, is not about whether THIS code can tell.

## Repointing a configured path at a different artifact is reuse, and the accessor's own docs say what it is for

Everything above concerns reusing a **structure** --- a template, a script, a neighbouring file's shape.
The same failure arrives through **data**, and there it wears the clothes of debugging rather than of authorship.

An artifact the code expects is missing.
A configured path --- an environment variable, a config key, a CLI flag ---
lets you point the code somewhere else, and another artifact on disk has a
compatible shape.
Setting the variable to that other artifact makes the code run.

Nothing about that sequence resembles reuse, which is why the check above does
not fire on it.
You wrote no code, adapted no template, and copied nothing.
You supplied a value that the software's own interface invited you to supply,
and it worked.

But the value is doing exactly what a reused template does: standing in for
something on the strength of fitting mechanically.
And the accessor almost always states its purpose in its own documentation,
which is the one thing a substitution made in a hurry does not read.
The tell is that the code is now running, so nothing prompts the question.

State the general form plainly, because it is the reusable half.
**A substitution that makes the code run is not evidence the substitution is
correct.**
Running is what the false positive and the true positive have in common; only
the docs of the thing you repointed separate them.

- **Do:** read the accessor's own documentation before pointing its path
  variable at a different artifact, and say what that accessor is for.
- **Do:** treat a missing artifact as a question about how to produce it, not
  as a question about what else has a compatible shape.
- **Don't:** read "the pipeline now runs" as evidence the substituted artifact
  is the right one.
- **Don't:** leave such an override in place undocumented; a value chosen to
  unblock one run reads to the next reader as the configuration.

This one is **not mechanizable**, and it is worth saying why rather than
leaving it as an omission.
The two checks in this PR's siblings are lexical --- a literal that left a
changed line and stayed in a comment, a list member with no matching probe ---
so a script can decide each from the diff with no understanding of what the
values mean.
Here the condition is whether artifact B satisfies the contract accessor A
documents, which is a semantic comparison between prose and a dataset.
Nothing in the diff distinguishes a correct override from a wrong one; both are
one line setting one variable to a real path that exists.
Per [`learn-from-review-findings`](learn-from-review-findings.md), saying
plainly that a finding has no mechanism behind it discharges the lesson as
completely as building one does, and inventing a guard here would produce the
misfiring check [`algorithmatize-checks`](algorithmatize-checks.md) warns
against.

(`ucdavis/bcs#679`, 2026-08-20: `AB507BS_PARQUET_PATH` was set to the
all8sites cohort dataset to get past a missing file.
The accessor's own roxygen says the path is "a derived cache of the AB507BS raw RDS, not a second copy of the all8sites cohort" --- a sentence written to forbid exactly the substitution that was made.
It was never read.)

## A reused decision procedure keeps its failure DIRECTION; the new caller decides what that direction now costs

Everything above asks whether the original's purpose and the new one's are the same kind of thing, and finds the mismatch when that question goes unasked.
This is the case where the question gets asked and answered correctly, and the copy is still wrong, because the property that actually transfers is narrower than "does it do the same thing": a procedure with a "cannot tell, give up" branch carries a *fixed polarity* at every such branch, and polarity is not the same thing as purpose.

The worked case below is a **proposal**, not an incident: the reuse it describes has not happened, and the code it reuses is on `main` and readable today.
That is what makes it worth writing down before rather than after --- [`Morrison-Lab/ai-config#1973`](https://github.com/Morrison-Lab/ai-config/issues/1973) proposes the extraction, so the question is live, and its answer is decidable from artifacts you can open right now.

`hooks/no-empty-promise.py`'s `_poller_executed` was written for a check that discharges a promise at `Stop` time: when it cannot see through a shell function, an `eval`, or a variable-assembled command, it returns False --- and for that caller, giving up means treating the promise as *not yet discharged*, the safe direction when the worst case is one extra nag.
Extract that descent into a shared module and wire it into a `PreToolUse` guard over a destructive action, and the identical give-up points, running the identical code, would instead mean the guard never looked inside that shell function, `eval`, or variable at all --- a silent ALLOW of whatever the command actually ran.

The check such an extraction invites is whether the limits are unchanged from the original.
They would be, and that is the wrong thing to verify: the limits are a property of the CODE, while whether they are safe to ship is a property of the CALLER, and a true unchanged-limits claim answers nothing about the second question.

Distinct from the general-form test earlier in this file, which asks whether a default's GROUND matches the condition its branch tests.
This one takes the default as given and asks what its direction COSTS the new caller.
A default can be correctly grounded and still be unaffordable one consumer over, which is the whole of this section.

- **Do:** for every "cannot tell, give up" branch in code you are reusing, name the ORIGINAL caller's worst case on that branch, then ask the same question of the NEW caller --- the branch is identical, and the two answers can differ.
- **Do:** treat "the limits are unchanged from the reference" as a claim about the code, not a clearance --- it says nothing about whether the new consumer can afford those limits.
- **Don't:** assume a fail direction survives extraction because the logic that produces it does;
  the direction a give-up branch takes is fixed, and what that direction *costs* is decided anew by every caller.

(What makes `_poller_executed` the case is that it states its own direction in a comment, so nothing here has to be inferred:

"a missed arming is visible to its author and one plainer command from clearing, whereas a false discharge defeats the guard silently".

That sentence is correct for a discharge check, where the worst outcome of giving up is a promise that does not clear.
Read it in a GUARD and the same branch has the opposite worst outcome, because what gives up there is the thing deciding whether a destructive command is allowed.
Nothing in the function changes; the cost of its limits does.

`#1973`'s Scope section names six token-comparing hooks that would consume such a helper, and its defect section reports the bypass measured against two of them --- `hooks/no-clobbering-push.py` and `hooks/flag-reset-hard-uncommitted-work.py`.
Read the issue for the proposal and its measurements;
the rule here needs only `_poller_executed` itself, since the give-up branches and their stated direction are both in front of you.)

## A template you copied is not a prior-art search, and it feels like one

Every section above governs a structure you decided to reuse.
This one governs the structure you never looked for, because reusing a different one already satisfied the instinct to check.

The shape: you need to write something new, you open the nearest existing file of that kind as a model, you follow its layout faithfully, and you write your own mechanism for the substantive problem.
Reading a sibling *is* consulting the codebase, so the reuse question feels asked and answered --- and it was, for **layout**.
It was never asked about the **mechanism**, and that is where the prior art actually lived.

Measured 2026-09-15 on `Morrison-Lab/ai-config` ([#3692](https://github.com/Morrison-Lab/ai-config/pull/3692)).
A new `Stop` hook needed to recognize a harness task-notification in a transcript.
Its author opened `require-stopping-point.py` as a structural model, matched its file layout closely, and then wrote a substring match on the literal marker text.
`no-push-without-self-review.py` had already solved exactly that recognition problem, keyed on the record's `origin.kind`, **specifically because literal text is spoofable** --- and its own suite already carried the negative case.
The substring version was self-spoofing on arrival: the new hook's source, its test file, and its README row all contain that literal string, so reading any of them registered as a notification.
Review caught it;
no local check could have, because both files were individually well-formed.

The asymmetry worth naming is that the two searches have **different keys**.
A structural search asks "what does a file of this kind look like", and any sibling answers it.
A prior-art search asks "has this specific problem been solved here", and only the sibling that solved it answers --- which is usually not the one with the most similar shape.
Consulting the first cannot satisfy the second, and nothing about doing the first feels incomplete.

So run the second search on the **problem**, not the file type, and say what you searched.
Grep for the concept (`grep -rn "task-notification" hooks/`), not for the kind of file you are writing.
[`grep-is-not-coverage`](grep-is-not-coverage.md) still governs the result: report the query, not the conclusion.

**The obvious mechanical proxy does not work**, which is why this is a rule rather than a hook.
"A new file was added and no sibling of its kind was read" would not have fired on the measured case --- a sibling *was* read, just the wrong one.
The real condition is semantic equivalence between two mechanisms, which no transcript scan decides.

- **Do:** search for the problem by concept, separately from opening a structural model, and name the query in the PR or commit message.
- **Do:** treat "I already read a file in this directory" as evidence about layout only.
- **Don't:** let following a template closely stand in for asking whether something here already solves the substantive problem.
- **Don't:** reach for the most structurally similar sibling as the authority on mechanism --- similarity of shape is uncorrelated with which file solved your problem.

## Loosening a check changes every caller that restarts from it

A sentence such as "restart from the currency check if the tip moved" reuses the check by name, so it keeps the name's old meaning after the check stops testing something.
[ai-config#5676](https://github.com/Morrison-Lab/ai-config/pull/5676) dropped the merge-base test from the currency check, and `chores` still restarted only that check when the base moved, so a moved base could add a gate unseen until an independent review caught it (2026-11-15).

- **Do:** when a check stops testing something, grep every caller that reruns or restarts from it, and point each at the gate that now carries the test.
- **Don't:** edit the check's own text and assume its callers still mean what they meant.
