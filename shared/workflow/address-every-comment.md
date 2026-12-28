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
   (see [an item a `main` sync brought in](#main-sync-item)).
   File a follow-up issue and reference it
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

**A clean verdict and an open finding can coexist, and a merge on the verdict drops the finding.**
A PR that merges mid-round takes its review thread with it, so a finding you confirmed but had not landed has no home.

- **Do:** land the round's fixes before you report the PR ready, not in parallel with reporting it.
- **Do:** when a PR merges with a confirmed finding still open, file the follow-up and say so in the merged PR's thread before the session moves on.
- **Do:** build a multi-line `old_string` from a fresh `Read` of the file, never from a reviewer's quotation, or use a single line, which cannot mismatch on indent.
- **Don't:** treat a failed edit as done because you said you were making it.
  Re-run it or file it.

See [`address-every-comment.cases.md`](address-every-comment.cases.md), "A raised finding stranded on main when the PR merged mid-round".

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
- **Do:** search every tracked text file (`git grep -I`, with no `*.md` or
  `*.py` filter), then read the whole section around each hit for a sentence
  that says the same thing in other words.
  On [ai-config#7064](https://github.com/Morrison-Lab/ai-config/pull/7064)
  (2026-12-22) a search limited by file type missed the `why` text in
  `hooks/hooks.json`, and "the gap is open again" two paragraphs below an
  edited line stated the old claim without its search words.
  Each miss cost a review round.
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

<a id="main-sync-item"></a>
**A flagged item that came in via a `main`-sync merge, not your own diff, is still a Defer --- just one where the follow-up is fixing it on `main` directly, not filing a per-PR issue.** This is not the ARD skill's "Acknowledge" disposition: `skills/ard/SKILL.md` reserves Acknowledge for praise or a no-ask observation, and explicitly warns against stretching it to dodge a real finding --- a redundant config line a reviewer flags is a real finding with an implied fix request, so it needs a real disposition, not a label that means "no change requested." When a reviewer flags something (a redundant config line, a stale pattern) inside a file your branch only touches because you merged `main` in to resolve a conflict, check provenance before fixing it: `git log`/`git blame` the flagged line, or just compare against `origin/main`'s current content. If it's identical to `main`, "fixing" it on your branch alone doesn't fix anything --- it just makes your branch disagree with `main` on unrelated content the next person to touch that file will have to reconcile again. Reply agreeing the finding is correct but out of scope for this PR, and leave it for whoever owns that file's actual content to fix on `main` directly --- no follow-up issue needed, since the fix target is `main` itself, not this PR's own change.

**A reviewer's own "out of scope" note is a scope claim, and one `git diff` query settles it.**
The rule is already in [`address-every-comment-verify-findings.md`](address-every-comment-verify-findings.md) --- "A note the reviewer declined to raise is still a claim, and so is your refutation of it" says to verify a declined, out-of-scope, or passing note against the code before either acting on it or writing it off.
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
`check-pr-fully-clean.py` prints a note for each such line in a review's structured findings, so read its notes before you act on the finding ([ai-config#5254](https://github.com/Morrison-Lab/ai-config/issues/5254)).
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

**Verify a finding, its fix, and your rebuttal before acting on any of them.**
The rules for that are in [`address-every-comment-verify-findings.md`](address-every-comment-verify-findings.md):
suggested literals and reviewer examples, corrected citations and diffstats, cited sources, timestamped evidence, negative results, unrun reproductions, round counts, and a softened quantifier.
