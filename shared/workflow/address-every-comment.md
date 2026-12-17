When iterating on a PR with a reviewer, **address every in-scope flagged item**,
regardless of severity label.
The reviewer's "Informational", "Not a blocker", "minor", "nit",
"optional", "consider", or "if you want" labels are for prioritization, not a
free pass for the implementer.

Extended rationale --- the mechanism, evidence, and argument behind
each rule below --- lives in
[`address-every-comment.rationale.md`](address-every-comment.rationale.md),
moved out of the auto-loaded context.
Each rule here keeps its statement and its Do/Don't pair;
read the companion when the reasoning or the evidence is the question.

Worked-example case records for the rules below live in
[`address-every-comment.cases.md`](address-every-comment.cases.md), moved out of the auto-loaded context.

For each flagged item, do exactly one of:

1. **Fix it in this PR.** The default path --- most nits are 1--3 line changes.
2. **Defer.** Only when the fix expands the PR's scope (new feature, broader
   refactor, separate concern), the requester has explicitly said this PR
   shouldn't grow, or the flagged content isn't actually yours to fix here
   (see the `main`-sync case below). File a follow-up issue and reference it
   in a PR comment so the item isn't lost --- except in the `main`-sync case,
   where the "follow-up" is fixing it on `main` directly, not a new issue.

Then trigger another review and repeat until the PR is **fully clean** --- zero
flagged items under any heading, no "informational", "non-blocking", "harmless", "minor
observation", or "could improve" sections. "Looks good" / "no findings" /
"approved" with no follow-on bullets is the bar. Resolve every inline review
thread along the way, leaving only the final all-clear exchange.

**Always resolve an inline thread the moment its comment is successfully
addressed** --- the fix pushed and a reply posted naming it --- in the same
pass, whatever workflow you're in: a formal `ard`/`ardi` round, a CI-monitor
nudge, or a one-off fix outside any loop. Addressing without resolving leaves
a thread that reads as outstanding work to every later reviewer, blocks
[`fully-clean`](fully-clean.md)'s every-inline-thread-resolved criterion, and
drags stale noise into the next review round. The per-disposition settlement
rules in `ard` step 4b still govern the exceptions: a **Rebut** stays open
until the reviewer drops it, and an **Address** you're not confident fully
settles the concern gets a reply asking for confirmation instead of a
resolve. The `resolve-pr-threads` skill sweeps any stragglers, but it's a
backstop --- resolve-on-address is the default, not a cleanup step.

Do **not** report "ready to merge with one minor nit noted" / "harmless as-is" /
"can address if you want" --- that hedging just pushes triage back to the
requester.

**A round count is never a reason to stop, and "the reviewer keeps finding
things" is not a finding about the reviewer.** There is no threshold after
which unaddressed items become acceptable: keep requesting reviews and keep
dispositioning findings until a review comes back with none. The only exits
are a totally clean review, a genuine per-item deadlock, or the user calling
it. Reasoning of the form "we have done N rounds, shall we accept the current
state?" is the same hedging this paragraph bans, moved up from one finding to
the whole loop --- see
[`ardi`](../../skills/ardi/SKILL.md)'s "Stopping conditions" for why it fails
and for the case record.
The count does license a changed *procedure*, though never a stop --- see the
[`ardi` fragment](ardi.md)'s "Three or more review rounds that each returned
findings".

**Noise is per-item, not per-round --- don't stop the whole loop over one
recurring flag.** A long-running PR can have both real findings (worth fixing
every round) and one specific item the reviewer re-raises verbatim round after
round even though it's already deferred/tracked (e.g. a file-length guideline
already split into a follow-up issue). Keep fixing every *new* finding as it
appears --- don't let the recurring item make you stop processing genuinely
new ones. But stop re-litigating *that one item* every round: reply once
pointing at the tracked issue, and hold on it specifically rather than
re-deferring it on each pass. Surface the pattern to the user (which item, how
many rounds, where it's tracked) and let them decide whether to resolve it now
(e.g. do the split) or leave it as accepted recurring noise --- don't decide
unilaterally to either keep re-processing it or silently drop it.

**When a finding is a pattern (a formatting/style rule broken in one spot),
apply it everywhere it recurs in the same file, not just the flagged line.**

**That rule's scope is "the same file", and a reviewer who enumerates the sites
is the reason the scope goes unquestioned.**

- **Do:** derive the site list by grepping the whole diff for the flagged
  phrase, and fix what the grep returns.
- **Do:** report the sweep --- the pattern searched and the hit count ---
  rather than the number of sites you fixed.
- **Don't:** treat a reviewer's enumeration as the extent of the pattern; it is
  the extent of that reviewer's read.
- **Don't:** write "all N spots you named" into a reply, since quoting the
  reviewer's count is the tell that no sweep ran.
- **Don't:** read a null result as "no further sites"; it means no further hit
  for that pattern, and a differently-worded instance would not have matched.

**The remedy above names a search space --- "the whole diff" --- and a stack has one of those per branch.**

- **Do:** run the derived sweep over every branch in the stack, and report the per-branch counts.
- **Do:** treat a finding that names a convention as scoped to the work rather than to the PR it was filed on.
- **Don't:** read "the whole diff" as satisfied by the diff of the PR the reviewer commented on --- that is one of N.

See [`address-every-comment.cases.md`](address-every-comment.cases.md),
"A finding's site list spans every branch in the stack".

**A review names instances, never the class: call sites across a codebase or control-flow branches within a function.**
A reviewer samples a class and cites what it found,
so its list is evidence that the defect exists rather than a census of where.
Treating it as a census is the error,
and it is easy to make because the list arrives looking authoritative:
specific files, specific line numbers, quoted code.
Here, the *next review round* reports the missed instance,
so the same defect comes back with a new instance attached and the round reads as progress.
Three rounds of that is three pushes,
three review cycles,
and a defect still present.
This is [`derive-dont-enumerate`](derive-dont-enumerate.md) on the fixing side:
derive the set rather than accept it.

- **Do:** treat a reviewer's cited instances as a sample,
  and derive the full set before fixing --
  `git grep -n '<symbol>'` for a call site,
  an enumeration of every branch for a control-flow fix.
- **Do:** paste the deriving command and its output in the reply,
  so the reviewer can check the set rather than re-finding members of it.
- **Do:** make that enumeration the deliverable when a defect has already recurred once;
  the one-line fix is the cheap half.
- **Don't:** count a round that fixed exactly what was cited as having addressed the finding,
  when the finding was about a class.

Measured 2026-09-10/11 on `Lacaedemon/sparta`, three times in one session:

- A fix threaded a new argument through the two call sites a reviewer named.
  A third call site existed, and the next round found it.
- A function got a guard for a partial tick,
  then a second round for zero speed,
  then a third for zero distance --
  each the branch the previous fix had not visited.
- An all-or-nothing validation pass was added,
  and its one early `continue` kept the very non-atomicity it was written to prevent.

**Enumerate the branches of the function you are about to ship, not the one the
reviewer read.**

Deriving the set before fixing is right, and it enumerates the *pre-fix*
control flow.
A round that also **adds** a branch --- a second spelling of the thing being
allowed, a second path to the same decision --- puts that branch outside every
set derived before the edit, so the derivation was complete and the fix is
still partial.
Nothing flags it: the added branch is your own new code, so it reads as the
fix rather than as another member of the class the fix is about.

The cheap re-check is to re-run the enumeration over the post-fix function and
ask of each arm the same question the finding asked.
`hooks/no-clobbering-push.py`'s `_override_before_wrapper` is the worked case:
one function, two arms answering "does the author's escape hatch reach this
wrapped command", a prefix-assignment arm and an `export` arm, each scoped
against the same bypass in a different review round
([ai-config#1973](https://github.com/Morrison-Lab/ai-config/issues/1973),
commits `038f7337` and `318f408a`).
Two rounds for one question in one function is the signal.

- **Do:** re-derive the branch list after writing the fix, and ask the
  finding's question of each arm including the ones you just added.
- **Don't:** treat a branch enumeration taken before the edit as covering the
  function you are about to push.

**Deriving the class is necessary and not sufficient, because you can derive the
wrong one --- and the growth rate across rounds is what says so.**

- **Do:** read growth in the list across rounds as evidence about the lever, not
  as a count of members still to add.
- **Do:** state a reviewer's diagnosis back in your own words before acting on
  its examples, so a redirect cannot be worked past in silence.
- **Do:** relax the enumeration and read which cases move --- a property shared
  among them names the axis.
- **Don't:** treat "I derived the class rather than fixing the reported
  instances" as discharging the rule above; it is that claim one level up, and
  it fails the same way.
- **Don't:** prefer the actionable half of a review to the diagnostic half
  merely because it is the half you can start on.

**A narrower version of the same failure: the class is right, and it is
enumerated in more than one place.**

- **Do:** paraphrase the last two or three findings into a single sentence, and
  read a match as evidence that a concept is duplicated rather than incomplete.
- **Do:** derive how many sites encode the concept, then consolidate them into
  one definition every site consumes.
- **Don't:** answer a third instance by extending a third list --- that is the
  same round again with a new door.
- **Don't:** skip the review's own prose naming a sibling site; it is frequently
  there, in the paragraph explaining why some other mechanism did not save you.

**The mirror case: the enumeration was complete and the fix was not.**

- **Do:** count the artifacts a single comment names, and give each one its own
  disposition before replying.
- **Do:** read the rendered page rather than the diff when confirming that a
  prose or formula fix landed completely.
- **Do:** grep the whole file for the underlying concept once a second half
  surfaces --- a document stale in two places is usually stale in three.
- **Don't:** let a visibly-changed flagged line stand in for the finding being
  closed; the unfixed half appears in the diff as context.
- **Don't:** reach for the derive-the-site-list remedy above here --- that list
  was complete, and the shortfall was in the delivery.

**When a prose fix changes wording that's also paraphrased elsewhere in the
same PR (a CHANGELOG entry, a PR description, a cross-reference), sync that
copy too.** A CHANGELOG entry written before the review lands often quotes or
paraphrases the exact phrase a reviewer later flags; fixing the source
prose but leaving the paraphrase stale reintroduces the same wording issue
one file over. Grep the diff for the flagged phrase before considering the
finding closed.

**A scope-widening fix makes its stale copies invisible to every diff-scoped
sweep, so there the search space is the whole file, not the diff.**
The whole-diff rules below are right for a fix that changes a claim's
wording: the synced copies entered the diff when you edited them.
A fix that *broadens* a concept's scope inverts that.
The restatements that are now too narrow are precisely the lines the fix did
**not** touch, so they appear in the diff as context or not at all, and an
added-lines sweep structurally cannot see them --- it reports a confident
zero over exactly the population the finding is about.
Grep the whole file (and any file restating the concept) for the concept
that widened, and read each hit against the new scope.

- **Do:** after a broadening fix, sweep every restatement of the concept in
  the whole file, not the diff's added lines.
- **Don't:** read a clean added-lines sweep as closing a broadened-scope
  finding --- the stale copies are unchanged lines by construction.

(Morrison-Lab/ai-config#1490, 2026-08-15/16: rounds 1, 2, and 4 each found a
sentence still Copilot-only after the surrounding passage was broadened to
cover human reviews.
The round-2 fix swept the diff's added lines for `Copilot` --- 17 hits, all
legitimately Copilot-specific --- and round 4 still found an un-broadened
copy in the `## Output` section, because that copy was an unchanged line the
added-lines sweep could never have matched.)

**When syncing copies, search the diff for the claim, not the files or symptom
already in front of you.**

- **Do:** run whole-diff searches for synchronized figures and phrases, after
  committing the fix, and report the before/after counts.
- **Do:** when a rationale is retired, search for every wording that states that
  rationale or criterion, not only for the symptom word that made it fail.
- **Don't:** substitute `grep -rn <term> <files-you-had-open>` for grepping the
  diff.
- **Don't:** accept a search for the visible contradiction as proof that the
  retired claim itself is gone.

**A fix's own placement can be scoped narrower than the claim it corrects,
independently of how wide the search was --- and each way this goes wrong
looks like a fresh oversight rather than the same recurring one.**
This is the correction-side member of a family the corpus states elsewhere
about evidence.
[`verify-the-right-artifact`](verify-the-right-artifact.md)'s "A measurement
of the right artifact can still be scoped narrower than the claim made from
it" is the same shape with a measurement in place of a fix, and
[`metacognitive-monitoring`](metacognitive-monitoring.md)'s "A sound
measurement does not license the claim standing next to it" is its general
form.
Read those for the evidence case and this for the repair case;
the axis-naming remedy is common to all three.

Within this file it extends the section above on deriving the class, which
covers the *search* being too narrow, and sits alongside the enumerated-in-
more-than-one-place section, whose remedy of consolidating into one
definition every site consumes is the structural answer where one exists.
What follows is about the *correction* being too narrow, which survives a
perfectly wide search and a correctly derived class alike.
A search that finds every restatement is necessary and not sufficient: the
correction you write to fix them can itself be attached to one place --- a
single section of a multi-section document, say --- that a sibling section's
own restatement of the same fact never reads or cross-references.
Widening the search closes the site-list gap; it does nothing about a
correction mechanism whose own reach is narrower than the claim.
And a claim of having derived the full set this time is not proof the
*pattern* defining that set matched the claim rather than one wording of it
--- a set derived by one spelling of the claim (a merge date) can still
exclude another spelling of the very same claim (an issue-reopen date).

- **Do:** scope a correcting note (a stated convention, a caveat, a
  superseding fact) to the whole document the claim spans, not to the
  section where you happened to fix it first.
- **Do:** after believing every restatement is fixed, grep for the
  underlying word or fact once more and treat a non-empty result as
  informative --- even inside the commit whose own message claims
  completeness.
- **Don't:** assume a single per-section note discharges a claim restated in
  other sections of the same file, even after a whole-file grep already
  confirmed every wording variant of the search term.
- **Don't:** read "I derived the full set this time" as ruling out that the
  pattern defining the set was itself narrower than the claim.

See [`address-every-comment.cases.md`](address-every-comment.cases.md),
"A fix scoped narrower than the claim it corrects keeps leaking".

**That same search settles a narrower question about placement: a correction
written NEAR the flagged sentence reads as having replaced it, while the
flagged sentence survives and the file then states both.**
Edit the sentence the reviewer named, and use the search above --- for the
claim, not for the symptom --- to confirm that wording is gone.

- **Do:** delete or rewrite the flagged sentence itself, rather than adding a
  truer one beside it.
- **Do:** mark superseded text as superseded, explicitly, where it is worth
  keeping as a record of why something was done.
- **Don't:** read "the file now contains a true sentence" as having addressed
  a finding about a false one.
- **Don't:** let a commit message assert a deletion that the diff shows as an
  addition beside unchanged text.

See [`address-every-comment.cases.md`](address-every-comment.cases.md),
"A correction added beside the flagged sentence, which survived".

**When the wrong thing is a figure, the unit of repair is the figure --- across
every artifact carrying the twin, not just the diff.**

**And a reflow puts its neighbouring sentences into your change, for
fact-checking and not only for lint.**

- **Do:** grep for the figure's value across every artifact carrying the twin,
  before replying that the finding is closed.
- **Do:** fact-check the sentences a reflow pulled into your diff, exactly as
  you would the ones you wrote.
- **Don't:** treat the named occurrence as the unit of repair when the same
  value appears elsewhere.
- **Don't:** read a clean whole-diff grep as covering a twin the diff never
  touched.

See [`address-every-comment.cases.md`](address-every-comment.cases.md),
"The unit of repair is the figure, across every artifact carrying the twin".

**The PR description is on that list and is the one copy grepping the diff
cannot find, so check it separately.**

- **Do:** re-read the PR description after any Address that changes what the
  PR does or why, alongside the changelog check above.
- **Don't:** treat a clean `grep` over the diff as evidence every paraphrase
  is synced --- the description was never in it.

**Answering a body-staleness finding with a correction comment does not clear
it, and this corpus's own visible-correction convention is what makes that
move attractive.**

- **Do:** edit the body **and** record the correction inside it, so nothing is
  silently overwritten and earlier rounds still resolve.
- **Don't:** answer a body-staleness finding with a comment --- the next
  reviewer re-reads the body, so the finding survives it.
- **Don't:** treat the drift risk in rewriting a long body as a reason to leave
  it; re-deriving every figure is what the round already requires.

See [`address-every-comment.cases.md`](address-every-comment.cases.md),
"A body-staleness finding is answered by editing the body".

**A body that reports volatile external state goes stale with no edit of
yours, so the trigger above never fires on it.**

- **Do:** describe the change, and let CI report CI.
- **Do:** timestamp and scope any status you must state ("red as of `<sha>`,
  cause was X"), so it cannot be read as a present claim.
- **Don't:** put current CI status, mergeability, or a blocker in a PR body
  undated --- the body is the one place nothing re-measures.
- **Don't:** expect the "after any Address" trigger to catch it; that fires
  on your edits, and this goes stale without one.

**Following that "state it as history" advice is what produces the next
block, because an automated reviewer reads the body as a flat statement of
intent.**

- **Do:** state the current content first, marked as current, before any
  history.
- **Do:** put the reversal in its own section that opens by saying it is
  history.
- **Do:** make sure the "what is excluded" section does not name the reversed
  item at all, in any tense.
- **Don't:** rely on past tense alone to carry the distinction.
- **Don't:** revert a maintainer-requested change because a reviewer read the
  history as current --- rebut, and escalate rather than comply.

**A defect NAMED in the PR body is not thereby disposed of --- the body is
not one of ARD's three dispositions and leaves nothing behind that outlives
the PR.**
The rules above about a body going stale govern a body whose problem is
drift.
This one governs a body that is accurate: it states a real, open defect, in
the author's own voice, under a heading like "Open items".
Nothing about it is wrong, which is exactly the problem.

The claim here is definitional rather than causal, which is what makes it
usable: **disclosure is not a disposition.**
[`ardi`](ardi.md)'s three are Address, Rebut and Defer, and all three leave
something outside the PR body: a commit, a posted rebuttal, an issue.
A line in the body is none of them: it produces no commit to point at, no
thread another reviewer can re-raise, and no tracker entry that outlives the
PR.
Whether any particular item then reaches `main` unfixed depends on whether
something else catches it, which is exactly the part a disposition would have
taken out of the hands of luck.

That last point is worth keeping separate from the tempting causal story, that
a named defect reads as noticed and so converts itself from a finding into
background.
That story is plausible and this fragment does not establish it: a reviewer's
silence has many available causes, and an author who wrote the item down has
usually also decided it is low-priority, which is a cause on the author's side
of the same observation.
The rule does not need the causal claim, and it does not need an outcome claim
either.
The body is not a disposition; that is true of every disclosed item, including
the ones something else happens to catch.

The remedy is to give it one of the three in the same turn.
Filing the issue is the cheap form, and a failing test is the strong one,
because a test is re-run by an instrument on every round where a body line is
re-read by nobody.

This is adjacent to [`no-empty-promises`](no-empty-promises.md) and distinct
from it: there the mechanism is absent, here the artifact exists and names the
defect precisely, and the naming is what makes it feel resolved.
[`metacognitive-monitoring`](metacognitive-monitoring.md) states the reader's
side of it --- "disclosure is where the review starts" --- when the disclosure
comes from a *subagent* whose work you are checking.
This is the author's side, and it needs saying separately because there the
suspicion a disclosure should create is one you would have to direct at
yourself.
[`report-mistakes-proactively`](report-mistakes-proactively.md)'s "A site the
sweep finds and you deliberately exclude belongs in the issue too" carries a
worked instance (ai-config#3081).

- **Do:** convert a disclosed-but-unfixed defect into a filed issue or a
  failing test in the same turn that discloses it, and cite that in the body.
- **Do:** re-read your own "open items" section at the top of each round and
  treat each entry as an unaddressed finding.
- **Don't:** let a PR body carry a known defect forward --- a body line is not
  a disposition, and it leaves no commit, thread or tracker entry behind.
- **Don't:** count "the reviewer did not raise it" as agreement when you told
  the reviewer about it first.

(Morrison-Lab/ai-config#3180, 2026-09-04.
A false positive in a new hook --- a value-taking short flag before `m`
consuming the `m`, so `-Cm`/`-cm`/`-tm`/`-Sm`/`-um` were misread as carrying a
message --- was written into the PR body under the heading
"Open items (not fixed, quota stop)" and carried forward unfixed.
No local adversarial round that followed raised it.
The forge review did, in each of the three rounds before the fix, and it was
fixed in `1b20884a1` --- pre-squash, so fetch `refs/pull/3180/head` before
running `git show` on it --- before the PR merged.
So this record is not an instance of a disclosed item reaching `main`: it is an
instance of one surviving every round that was not the forge reviewer's, and
being caught by something outside the disclosure's reach.
Nor does it isolate a cause.
The body supplies two author-side reasons alongside the disclosure --- the
round had stopped on quota, and the item is graded there as costing "one
spurious warning".)

**The same sync is needed when the review fix is to CODE BEHAVIOR rather than
to wording --- and that case is easier to miss, because nothing about fixing a
bug points at the changelog.**

**Tighter still: a changelog entry can contradict its own commit message, in
the same commit, with no review in the loop at all.**

**One step further back: a figure inherited from the tracking issue is both
the copy git keeps and the copy nobody verified.**

- **Do:** re-run the check when a figure moves from an issue into a commit
  message, even having verified it once for the PR body.
- **Do:** read `git log -1 --format=%B` before pushing, against the same
  source the body's claims came from --- a commit message is not greppable
  from the working tree once written.
- **Don't:** copy a count, version, or path out of the tracking issue on the
  strength of having written that issue.
- **Don't:** treat "permanent in history" as settled while the PR is
  unmerged --- `git commit --amend` still works, and is usually worth a fresh
  CI round against a wrong figure reaching `main`.

**A corollary for checking any of this in a semantic-line-break corpus: a
single-line `grep` returns false negatives on your own prose.**

**Inline markup breaks the same search, and that variant aims the false
negative at someone else's work rather than your own.**

- **Do:** account for inline markup as well as whitespace before concluding a
  quoted phrase is absent --- see the next block for which side to normalize.
- **Do:** read the single hit when a search for a citation's target returns
  only the citation itself.
- **Don't:** file a dangling-citation issue while the only evidence is a
  literal grep that found nothing but the citation --- that is the search
  failing, until a normalized one agrees.

**Apply whatever normalization you choose to the search term as well as to
the text, or the fix produces a third false negative of its own.**

- **Do:** normalize the needle with the identical function applied to the
  text, so the comparison is between two transformed strings.
- **Do:** re-test any earlier absent verdict after extending a normalizer,
  since the extension can break a term the previous version matched.
- **Don't:** enumerate which markup to strip and treat that list as the fix.
- **Don't:** test a raw search term against normalized text, however plain
  the term looks.

**Symmetry is necessary and not sufficient once the haystack is source code,
because a line-comment leader is inserted by the medium rather than by the
author.**
The rule above governs inline markup --- backticks, asterisks, underscores ---
which an author types *inside* a phrase, so stripping it with a character class
is the right shape.
A `##`, `#`, `//`, or `--` leader differs in two ways that each defeat that
class.
It appears at a **line start** rather than mid-token, so it interrupts a phrase
only where the phrase happens to wrap.
And `#` is not in the class at all, so applying the same normalizer to both
sides leaves it in the haystack and absent from the needle --- which is exactly
the asymmetry the rule was written to remove, arriving through a character
nobody enumerated.

The failure direction is the expensive one.
A verbatim phrase that *is* present reports absent, so the natural response is
to re-add content that was never missing.

Widening the class is the wrong repair, and the Do/Don't block one paragraph up
already says so: **don't** enumerate which markup to strip and treat that list
as the fix.
The rationale companion puts it more sharply --- "Enumerating is the wrong
shape, not merely an incomplete list."
Adding `#` to ``[\`*_\s]`` also strips a `#` a phrase legitimately contains ---
an issue reference, a colour literal, a quoted shell comment --- so the
normalizer starts erasing content in order to find it.

Strip the leader **per line, anchored**, before collapsing whitespace:

```python
strip_leader = lambda s: re.sub(r"(?m)^[ \t]*(##|#|//|--)(?=[ \t]|$)[ \t]?", "", s)
norm = lambda s: re.sub(r"[\`*_\s]+", " ", strip_leader(s))
norm(needle) in norm(haystack)
```

The anchor is what keeps this from being the wider-class move.
`^` under the `(?m)` flag confines the strip to a position the medium owns, so a
`#` inside a line is untouched.

The lookahead is load-bearing rather than decorative, and dropping it
reintroduces the exact defect this section removes.
A bare optional separator (`\s?`) lets the pattern strip any line-initial `#` or
`--` whatever follows it: the `#` of a wrapped `#1257` reference, and --- worse
in a corpus that writes them constantly --- a line-initial `---`, which is left
as a stray `- `.
Requiring the separator to be present, or the line to end there, leaves both
intact while still stripping `## text`, `-- text`, and a bare `##`.
Prefer `[ \t]` over `\s` for that separator, since `\s` matches the newline and
would join the stripped line to the next one.

- **Do:** strip a line-comment leader with an anchored per-line pattern before
  whitespace collapse, whenever the haystack is source code.
- **Do:** apply that strip to both sides --- this adds a stage, it does not
  replace the symmetry rule above.
- **Do:** require the leader to be followed by whitespace or a line end, so a
  line-initial `#1257` or `---` survives the strip.
- **Don't:** add `#`, `/`, or `-` to the inline-markup character class; that
  strips them wherever they appear, including inside the content you are
  searching for.
- **Don't:** read an absent verdict against a source file as evidence the phrase
  is missing until the leader has been accounted for.

(2026-08-16, verifying `Lacaedemon/sparta` PR #1257 after merge: a probe
checking that two merged doc-comment phrases had landed on `main` reported both
missing.
Both were present.
Each phrase wraps across lines in `scripts/SoldierEnemyContact.gd`, and every
continuation line opens with GDScript's `##` doc-comment leader, so the haystack
carried `## ` mid-phrase where the needle carried a space.
The normalizer was applied to both sides, exactly as the rule above requires,
and `#` is not in its character class --- so the symmetry held and the check
still failed.)

**A flagged item that came in via a `main`-sync merge, not your own diff, is still a Defer --- just one where the follow-up is fixing it on `main` directly, not filing a per-PR issue.** This is not the ARD skill's "Acknowledge" disposition: `skills/ard/SKILL.md` reserves Acknowledge for praise or a no-ask observation, and explicitly warns against stretching it to dodge a real finding --- a redundant config line a reviewer flags is a real finding with an implied fix request, so it needs a real disposition, not a label that means "no change requested." When a reviewer flags something (a redundant config line, a stale pattern) inside a file your branch only touches because you merged `main` in to resolve a conflict, check provenance before fixing it: `git log`/`git blame` the flagged line, or just compare against `origin/main`'s current content. If it's identical to `main`, "fixing" it on your branch alone doesn't fix anything --- it just makes your branch disagree with `main` on unrelated content the next person to touch that file will have to reconcile again. Reply agreeing the finding is correct but out of scope for this PR, and leave it for whoever owns that file's actual content to fix on `main` directly --- no follow-up issue needed, since the fix target is `main` itself, not this PR's own change.

**A reviewer's own "out of scope" note is a scope claim, and one `git diff` query settles it.**
The rule is already in this file --- "A note the reviewer declined to raise is still a claim, and so is your refutation of it" says to verify a declined, out-of-scope, or passing note against the code before either acting on it or writing it off.
What that rule does not carry is the query, and for a scope claim specifically the query is exact rather than a judgement.
The paragraph above governs checking provenance before *fixing* a flagged line;
this is the same check pointed at the decision *not* to fix one, which is the direction that fails silently.
Skipping the check before a fix costs a redundant edit, which the next reader can see and undo.
Skipping it before a skip ships a defect inside your own diff, and nothing reports that: the note reads as scope discipline, the reviewer sounds careful, and the PR merges with the finding parked.

The instrument is one command:

```bash
git diff origin/<default-branch>...HEAD -- <file> | grep -nF -- '<the flagged text>'
```

`-F` and `--`, not a bare `grep`.
The flagged text is pasted from a review comment, so it carries the passage's own punctuation, and in regex mode a dot or a star is an operator: measured, `a.c` matches both `a.c` and `abc`, so the check reports a `+` for a line the branch never added, which is the wrong answer it was run to rule out.
The regex case is the dangerous one, because it is the quiet one: a wrong answer arrives with no diagnostic attached to it.
Text opening with `-` fails loudly by comparison --- `grep -n '-fast'` reads `-f ast`, writes a diagnostic to stderr and exits 2, so nothing is searched and you can see that nothing was.
`--` is still worth having: a check that dies on a whole class of flagged text is one you stop reaching for.

Three dots, not two.
Two dots compares the two tips rather than diffing from the merge base, and it fails in both directions.
A line the base DELETED after you branched shows as a `+`, so you claim a finding that is not yours and pay a redundant edit --- the cheaper failure, since the next reader can see and undo it.
The costly one is the reverse: when the base independently ADDS the same line, both tips carry it, two dots emits no `+` at all, and the check reports a line your branch really did add as not-yours.
That is the silent skip this section is about, arrived at through the instrument meant to prevent it.
Both are measured against a local branch named `main`,
so the two readings below name it rather than the remote-tracking placeholder above:
they report the commands that ran, and are not themselves the instrument to copy.
On a line the base deleted, `main..HEAD` reported `+removed-later-on-main` beside the real addition, where `main...HEAD` reported only the real one.
On a line both sides added, `main..HEAD` reported 0 added lines against `main...HEAD`'s 1.

A `+` line means the branch added it, so [`dont-incur-technical-debt`](../principles/dont-incur-technical-debt.md)'s question answers itself and the fix is yours now.

The mistake that produces the wrong note is worth naming, because it is not carelessness.
The reviewer locates the flagged line by reading the file at `HEAD` --- `sed -n`, an editor, a `grep` over the checkout --- sees it sitting in surrounding text the diff never touched, and reads that context as provenance.
That is [`verify-the-right-artifact`](verify-the-right-artifact.md)'s substitution of a checkout for the change, and the checkout answers a different question.
A file shows what is there;
only the diff shows who put it there.

- **Do:** run the diff query on every finding a reviewer marks out of scope, before parking it.
- **Do:** treat a `+` line as settling the question --- an in-diff defect is fixed now, whatever the note said.
- **Don't:** accept a scope claim because the reviewer read the file and the line looked pre-existing.
- **Don't:** read "out of scope" as the cheaper disposition;
  it is the one whose error is invisible.

(Measured 2026-09-03 on [ai-config#3060](https://github.com/Morrison-Lab/ai-config/pull/3060).
An adversarial round returned PASS and appended an out-of-scope note about an overclaiming line in `shared/workflow/adversarial-self-review.md`.
The diff query returned that line as a `+` line added by the same branch.
Asked to check its own scope claim rather than to accept the correction, the reviewer confirmed the error and named its cause: it had located the line with `sed -n '760,800p'` over the checkout, rather than asking the diff whether the branch had added it.)

**This generalizes to a skill's own inline restatement of a fragment it
links to.** A `SKILL.md` that links a backing `shared/` fragment for the
full detail often *also* restates the fragment's approach or word list
inline (in its `description` field, or a short procedure-step summary) so
a reader doesn't have to open the linked file. Fixing a bug in the
fragment doesn't automatically fix these inline restatements --- they're a
second, independent copy of the same claim, and a review round after the
fragment fix can catch them going stale exactly like a CHANGELOG paraphrase
does. Grep the whole PR diff for the fixed phrase/word-list, not just the
fragment file, before considering a fragment fix complete.

**A bot that re-raises an item as "not addressed" may simply not have seen
your reply --- check the timestamps before treating it as an impasse.** An
automated reviewer gathers the PR's comments once, when its run starts. A
rebuttal posted after that snapshot is invisible to it, so the next round
reports the item as still open and unaddressed even though a substantive
reply is sitting in the thread. The tell is a re-raise that repeats the
original finding verbatim and speaks only to whether the *code* changed,
without engaging any argument you made. Before escalating, compare your
reply's timestamp against the review run's `started_at` (`gh run view <id>
--json startedAt`, or the `started_at` field each run carries in
`get_check_runs` when `gh` is absent): if the reply landed after the run
began, it is a stale re-raise, not a genuine disagreement.

**The Claude review reads the diff and the files, not the PR body or the comments, so a finding it got wrong has to be answered where it can be read.**
In [mlg#319](https://github.com/Morrison-Lab/mlg/pull/319) the review cited line 150 of a 53-line file.
A line number past the end of the file is checkable (`wc -l` at the reviewed commit) and proves the finding is about text that is not there.
Rebut it in a comment, quote the file's real length, and re-request the review with `/review`, which then reads the thread;
a rebuttal alone never reaches the next round.
A fact the review needs to judge the change belongs in the diff, such as a file comment or a commit, not only in the PR body.

- **Do:** check a cited `path:line` against the file's length at the reviewed commit before acting on the finding, and re-request the review after the rebuttal.
- **Don't:** leave a rebuttal as the only record and wait for the review to change its mind.

**Reply-first collides with citing the fix's SHA, and the way out is to commit
between them rather than to pick one.**

1. **Commit** the round's fixes.
   The SHA now exists and is stable.
2. **Reply** on each thread, citing that SHA.
3. **Push.** The next review's snapshot already contains the replies.

- **Do:** commit, reply citing the committed SHA, then push --- in that order.
- **Don't:** treat "I need the SHA for the reply" as a reason to push before
  replying; that is the ordering the bullet above exists to prevent.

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
