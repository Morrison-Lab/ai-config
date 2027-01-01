# Fact-checking claims in commit messages, rules, and prompts

Split out of [`fact-check-prose.md`](fact-check-prose.md) (ai-config#6821).
Read that fragment first: it states what to check in prose and how to report it.

## A number in a commit message is an assertion nobody re-derives

[`fact-check-prose.md`](fact-check-prose.md#applies-to-your-own-pr-descriptions-and-comments-too)'s section on your own PR descriptions names the commit message as a
surface this checklist covers.
What it does not say is that the commit message is the surface where an
unmeasured figure most reliably survives.
Every other place a figure appears has a reader with a reason to check it:
a PR body gets read against the diff,
prose gets read against the file it describes,
a changelog line gets read against the behaviour it announces.
A commit message is read for its subject line and skimmed for its body,
so a number inside one is asserted into permanent history and re-derived by nobody.

**A figure about state the commit did not touch is an assertion the commit has no standing to make.**
This is the mirror of
[`An insertion asserts something about the whole file, not just the added lines`](fact-check-prose.md#an-insertion-asserts-something-about-the-whole-file-not-just-the-added-lines)
in `fact-check-prose.md`.
That section says an insertion claims for the whole file;
this one says a commit message may claim only for what the commit changed.
A `git show --stat` settles the boundary in one command,
and it is the command nobody runs before writing the sentence,
because describing what you just did feels like reporting rather than measuring.

**The remedy is usually to delete the number, not to correct it.**
Ask what the figure is load-bearing for.
Where a formatting change is being explained, the answer is nothing:
the reader needs to know the change was a split at a clause boundary,
and the character counts on either side of it decide nothing the reader will do.
A wrong figure then costs an amend --- or several --- to repair a sentence that was carrying no information to begin with.
Where a figure genuinely is load-bearing, measure it,
and re-derive it rather than inheriting it, per
[`address-every-comment`](../workflow/address-every-comment.md)'s
"a figure inherited from the tracking issue is both the copy git keeps and the copy nobody verified".

- **Do:** state what the change did, and leave the change's measurements out of the message unless a reader has to act on them.
- **Do:** run `git show --stat` before writing any count into a commit message, and confine the claim to the lines it reports as changed.
- **Do:** re-derive a load-bearing figure from the artifact at the moment of writing the message.
- **Don't:** quantify a formatting change --- a range, a character count, a line count --- to make the message sound measured.
- **Don't:** state a measurement of a neighbouring line the commit left alone,
  however natural it is to characterize the result rather than the edit ---
  rationale about untouched code is ordinary and welcome, and a count of it is the claim this rules out.
- **Don't:** treat an amend as the cheap remedy for a figure you could have omitted;
  [`address-every-comment`](../workflow/address-every-comment.md) recommends the amend for a **wrong** figure in an unmerged message,
  and this bullet is about not writing the figure at all.

(Morrison-Lab/ai-config#3060, 2026-09-03.
One message said a re-wrap brought a line "into the corpus's 60-to-80 range"
when the three resulting lines measured 54, 84 and 81, none of them in range.
Its replacement said the split "replaced a 143-character line with three of 54, 84 and 81"
when it produced two, the third having pre-existed --- `git show --stat` on `f9068299` reporting 2 insertions and 1 deletion.
That commit is the pull request's own head, which the squash merge left on no branch,
so run `git fetch origin refs/pull/3060/head` before reading it.
The two errors have different causes, and only the second is about neighbouring state:
the first misread a range against the two lines the commit created,
while the second counted a line the commit never touched as one it had produced ---
a claim about surrounding text the commit had no standing to make.
Each cost a message-only amend to repair.
The amends are why this record cites the quoted messages rather than counting the rounds:
rewriting a message destroys the copy a later reader would check,
so a count of them is a figure this section's own rule would refuse.
The reviewer's closing judgement is the transferable half:
the figures were load-bearing for nothing,
the paragraph's content was "split at the clause boundary",
and the honest form carries no numbers at all.
Tracked as [#3158](https://github.com/Morrison-Lab/ai-config/issues/3158).)

**The amend that repairs one such figure is where the next one enters, so the
fix round is the exposure rather than the recovery.**
The passage above treats the amend as a cost.
What it does not say is that the amend is itself an act of composition,
performed under exactly the conditions that produced the original ---
describing what you just did, quickly, about a passage you are looking at
rather than measuring.
So the corrected message gets a fresh unmeasured figure, and the correction
reads as diligence while carrying the same defect one layer down.

Two things make this harder to catch than a first-draft error.
The amend is *targeted*, so attention sits on the number that was wrong and a
different number in the same sentence inherits the credibility of the fix.
And the rewrite destroys its own evidence, per the case record above: there is
no diff between a message and its predecessor, so nothing a later reader sees
shows that the figure ever changed.

(Recurrence, ucdavis/lbt#7, 2026-09-15: the original commit and its first amend each carried the same two figures that disagreed with their own diff, and the second amend fixed both.
"145 packed lines" where the diff showed 117, and "three negation-reversal antitheses" where two were antitheses and the third was a metaphor removal.
The second widens the class this section states.
It counts the *kinds* of edit in the diff, not its size, so `git show --stat` cannot settle it and only reading the hunks can --- which is why a message describing a mixed cleanup is likelier to carry one of these than a message describing a single mechanical change.
A parenthetical in the same message named four of the five items its own lead-in counted, which is [`check-leadin-counts.py`](../../scripts/check-leadin-counts.py)'s defect class on a surface that checker does not read --- and not its shape: that checker requires the count to open the last sentence of a lead-in line with the enumeration below it, while this count sat mid-sentence inside a bullet with the items inline in parentheses.
[`hooks/flag-positional-figure-in-commit-message.py`](../../hooks/flag-positional-figure-in-commit-message.py) shows the surface is reachable --- a `PreToolUse` guard sees the message before the commit exists --- so a commit-message count check is buildable, though it needs a predicate for the inline-parenthetical form rather than a port of the existing bounds.)

**A *positional* figure is in scope here, not only a measurement of the
change.**
"Thirteen lines above", "the section three lines below", "the sibling 39 lines
down" locate a passage rather than size an edit, so they slip past a reader
applying the rule above, which is worded around counts of what the commit
touched.
They are worse than a size claim on two counts.
They are load-bearing for nothing --- a reader who wants the passage searches
for it --- and they go stale on the next insertion anywhere between the two
points, so a figure that was true when written becomes false with nobody
having edited it.
The remedy is the one stated in
[`An insertion asserts something about the whole file`](fact-check-prose.md#an-insertion-asserts-something-about-the-whole-file-not-just-the-added-lines)'s
own case record: naming a target beats counting to it.
Name the section, or quote its heading, and the sentence survives every later
edit.

- **Do:** re-derive every figure in an amended message, including the ones the
  amend was not about.
- **Do:** name a passage by its heading or a quoted phrase, rather than by its
  distance from where you are standing.
- **Don't:** treat a message you are correcting as already checked --- the
  correction is the first draft of a new sentence.
- **Don't:** write a positional figure into a commit message on the grounds
  that it is true right now; the next insertion falsifies it and nobody
  re-reads it.

(Morrison-Lab/ai-config#3060 and #3167, 2026-09-03, recorded here rather than
as a sibling section because it is this same rule failing rather than a second
one.
Both PRs put positional figures into commit messages --- "into the corpus's
60-to-80 range", "three lines below", "twelve lines above" --- and none was
load-bearing.

Only two of the three are checkable now, and the difference between them is
the record worth keeping.
`2156b439d` asserts "three lines below" in its own voice, so a reader can
fetch the claim and test it.
`d29d33c71` carries "twelve lines above" only to disavow it, so what survives
there is the correction rather than the assertion --- and reading that grep
hit as the assertion is
[`verify-the-right-artifact`](../workflow/verify-the-right-artifact.md)'s
substitution.
The "60-to-80" message survives nowhere: it was amended away, and no reachable
commit carries it.

Successive drafts of this paragraph tried to say more --- that the three
formed a chain, that one gap was ten, that another was thirteen --- and each
attempt was refuted by the history rather than by argument.
The reconstructions were plausible every time, which is the finding: a
rewritten message destroys the copy a later reader would check, and nothing
about the gap announces itself, so each attempt filled it confidently and
wrongly.
Cite the squash commit on the default branch, or name the PR alongside a
pre-squash SHA.
Such a SHA is reachable from no branch, so it does not resolve in a fresh
clone until the reader fetches `refs/pull/<N>/head` --- which reaches the
PR's final head and its ancestors, and so not a message that was amended
away.

That a rule gets broken while being authored is not itself the finding, and is
already stated in this corpus three times over:
[`learn-from-review-findings`](../workflow/learn-from-review-findings.md),
[`no-empty-promises`](../workflow/no-empty-promises.md) and
[`fully-clean.cases.md`](../workflow/fully-clean.cases.md) each put it as a
rule consulted at read time and broken at composition time.
The recordable remainder is the positional shape above, and the way a rewritten message hides its own history.

Whether the condition deserved a guard was measured rather than argued.
`hooks/flag-positional-figure-in-commit-message.py` is the result, and
[`deterministic-tools`](../principles/deterministic-tools.md)'s
third-occurrence bar is what licensed building it: the pattern
`~?\b\d+\s+(?:lines?|characters?|chars?|words?)\s+(?:above|below|earlier|later)\b`
matched 14 occurrences across 13 commit messages, measured 2026-09-03 over
roughly 2,400 commits, and every one was the decorative-positional shape,
with no legitimate code-move description among them.
It warns and never blocks, because whether a figure is load-bearing is not
lexically decidable even where its shape is.

**What the measurement was for is worth stating, because it changed the
guard.**
A first version also matched `\b\d+-to-\d+\s+range\b`, on the strength of the
"60-to-80 range" case recorded above being one of the three.
That arm turned out to have exactly one match in the whole history, and the
match was a **misfire**: a commit saying "the 60-to-80 range is human
guidance" states what the style guide asks, locates no passage, decays on no
insertion, and loses its meaning if the number is deleted.
The message the arm was built for had been amended away, so it was never in
the population at all.
An arm with no true positive and one false positive is exactly the noise that
costs a warn-only guard its credibility, so it was dropped --- which is the
measurement doing the work an argument could not, since the shape was
proposed on a real case and still failed to earn its place.

The denominator is deliberately approximate and dated, and two drafts of this
paragraph are why.
The first said "15 of 2412 commit messages", conflating occurrences with the
messages carrying them and pinning a total that writing the sentence had
already moved.
The second carried the range arm's match into the claim that every match was
the target shape, which an adversarial review refuted by reading the commit.
Both are this section's own rule failing inside the paragraph recording it,
on figures load-bearing for nothing: what the measurement establishes is that
the shape is rare and its matches are true positives, and no reader acts on
the total.)

## A tool's behaviour quoted in a commit message is written after the measurement, not before

The section above covers a figure in a commit message.
This covers a quotation: the error text a tool printed, the exit status it returned,
or the behaviour a reviewer ascribed to it,
written into the body as the reason for the change.
The inherited-claims bullet near the top of [`fact-check-prose.md`](fact-check-prose.md) governs restating such a claim in a doc or a comment,
and its ["A block presented as program output is a claim, so capture it rather than composing it"](fact-check-prose.md#a-block-presented-as-program-output-is-a-claim-so-capture-it-rather-than-composing-it) governs a block composed from memory in a doc;
this governs the commit body, where the sentence is inherited from a reviewer's paraphrase and the draft usually precedes the measurement.

A commit message is usually drafted before the commit,
and often before the measurement the message describes has been read,
because the change was made to answer a reviewer's finding
and the finding already says what the tool does.
So the body inherits the reviewer's phrasing of the tool's behaviour,
and the phrasing is checked against nothing:
the reviewer paraphrased, the author copied, and the tool's own output never entered the text.
For the reason the section above gives (rewriting destroys the copy a later reader would check),
the correction goes on the PR and into the squash body rather than into an amend,
and the wrong quotation stays in the history.
The same `address-every-comment` bullet the section above cites recommends the amend for a wrong figure;
under squash merge the intermediate body never reaches `main`,
so the squash body is the copy that rule is about, and the two agree.

- **Do:** run the command, read its output and status on screen, and only then write the sentence that quotes them.
- **Do:** when the change answers a reviewer's description of a tool's behaviour,
  treat that description as a claim to measure before it becomes the commit's own.
- **Don't:** write a tool's error text or exit status into a commit body from a reviewer's wording
  or from the result you expect.
- **Don't:** draft the body before the gate chain runs and leave it untouched after the chain prints something else.

(Morrison-Lab/ai-config#3154, 2026-09-03, three times in one evening on grep alone.
`75829fad`'s body said a `-zz` subject "exits 2 with \"invalid option\"";
on GNU grep 3.11 `-zz` is the valid `-z` flag twice, so grep took the first path as its pattern and searched the current directory instead,
exiting on whether that accidental pattern matched; `-Q` is the case that exits 2.
`a51a170f`'s body quoted the error for a `[` subject as "Unmatched [", the reviewer's wording, where the tool prints "Invalid regular expression".
The prose line that same commit added, and the prepared squash body, said a bare `(` motivates `-F`;
`(` is a literal in grep's default BRE mode, and of the four characters the two versions of that prose line name (`[`, `(`, `.`, `*`) only `[` errors, which `27bb9588` corrected.
The `(` case was caught by an adversarial verdict that ran the command;
the other two surfaced while re-measuring for the next round's PR comment,
and each correction went onto the PR and into the squash body rather than into an amend.
The same day's fourth case was not grep:
`e698c456`'s body called three commits "not fetchable" from a short-SHA fetch on a shallow clone,
retracted in `709bc612`'s body on the same PR.)

## An elapsed-time claim is a computation, not a memory

[`fact-check-prose.md`](fact-check-prose.md#a-superlative-you-inherited-is-one-you-are-now-asserting)'s
section on claims inherited from upstream discussion covers a figure you
took from somewhere.
This covers the figure you took from nowhere: "an hour ago", "earlier today",
"four hours later".

It is the one quantity that feels **observed** rather than derived, because you
were present for the interval.
Nothing about writing it prompts a check, in the way a version number or a file
count does --- those are obviously lookups, and a duration feels like something
you already know.

**You do not know it.**
An agent's sense of elapsed time is anchored to turns and tokens rather than to
a clock, and those run at no fixed rate against wall time.
A stretch of many tool calls reads as long whether it took four minutes or
forty.

**The error has a direction**, which makes it worth more than a general warning.
Both figures measured below were **over**-estimates, by factors of about three
and about sixteen.
The bias runs one way because the felt duration tracks work done, and dense work
compresses into little clock time.
So treat your own elapsed-time estimate as an upper bound at best, and derive
the number.

Both endpoints are almost always recorded --- a commit timestamp, a merge event,
a comment's `created_at`, a run's `started_at`.
Subtract them.

`hooks/no-unmeasured-clock-claim.py` warns at `Stop` when a reply gives an age
such as "46 minutes ago" and the same turn read neither that age nor a timestamp
([ai-config#3455](https://github.com/Morrison-Lab/ai-config/issues/3455)).
It cannot see a wrong subtraction, or an age taken from another event's time,
and it does not know every wording ("46m ago", "two weeks ago").
Reviewers check those by hand, and check ages in files and in comments too.

- **Do:** derive a duration from two recorded timestamps, and cite them.
- **Do:** read the event's time again in the turn that states its age, since a
  newer comment or run may have replaced the one you read before.
- **Do:** read a duration you are about to write as a claim of the same kind as
  a version number, since both are lookups wearing different clothes.
- **Don't:** report elapsed time from the sense of how much happened --- that
  measures the work, not the interval.
- **Don't:** treat "I was there for it" as evidence; presence is what makes this
  feel exempt.

(Measured twice on 2026-08-21, in one session, after the first had already been
corrected.
On [ai-config#1838](https://github.com/Morrison-Lab/ai-config/pull/1838) a
corpus entry claimed two events were "ninety minutes" apart; review derived the
real gap as about twenty-nine minutes from `17:12:39Z` and `17:41:36Z`.
Two PRs later, on [#1840](https://github.com/Morrison-Lab/ai-config/pull/1840),
the PR body said a dependency had merged "four hours ago"; review derived
**about fifteen minutes** --- 14m49s --- from a merge at `18:14:25Z` and a
commit at `18:29:14Z`.
The second figure was not inherited from anywhere --- unlike the first, which at
least came from an earlier comment, it was generated whole.
Both were wrong in the same direction.

This entry then needed three review rounds to get its own arithmetic right,
which is the strongest evidence it has.
The first draft said "fourteen", having floored the subtraction and reported the
floor as the value.
The second gave the over-estimate factor as eighteen where 240/14.82 is about
sixteen --- a ratio nobody had computed, sitting in the sentence that says to
compute ratios.
Neither was caught by writing carefully about the very discipline they violate;
both were caught by review.
So: deriving a number is not the whole of it.
An integer division is an estimate wearing a computation's clothes, and a figure
derived FROM derived figures needs its own arithmetic run rather than an
eyeball.)

**A third case, and the arithmetic was right.**
The operand was stale.

2026-09-09, during a scheduled sweep.
A peer session's claim comment on [#3340](https://github.com/Morrison-Lab/ai-config/issues/3340) was reported as "~3 hours ago".
It was **45 minutes** old --- 45m15s, from a claim at `10:51:46Z` read at `11:37:01Z` --- an over-estimate by a factor of 3.98, the same direction and magnitude class as the 2026-08-21 pair above.

What makes it worth a separate entry is that none of the remedies above would have caught it.
A clock reading was taken in that very turn, and the subtraction from it was sound.
The timestamp it subtracted came from a query run an hour earlier, when the newest comment on that issue was a **different** one --- a new comment had arrived between the two checks.
So the age was computed correctly, from an operand that had silently expired.

The general shape is worse than misremembering an interval, because every instinct that guards against that fires and passes: a clock was read, a timestamp was on hand, arithmetic was performed.
What was never checked is whether the two operands describe the same moment in the same artifact.
A repeated query against a moving collection --- an issue's comments, a PR's reviews, a run list --- returns a different last element each time it is run, so `[-1]` is not a stable referent across turns.

The remedy is the one this whole section already prescribes, applied to the operand rather than the clock: read both numbers in the turn that uses them.
Pairing a body fetched now with a timestamp fetched earlier is the same class of error as [`verify-the-right-artifact`](../workflow/verify-the-right-artifact.md) names for a cached copy standing in for an origin, at field granularity.

- **Do:** re-read the timestamp in the same turn as the content whose age you are reporting, not only the clock.
- **Do:** treat `[-1]` on a growing collection as a query result rather than an identifier --- it names a different element after anything is appended.
- **Don't:** carry a timestamp across turns and subtract a fresh clock reading from it;
  the arithmetic will be right and the answer wrong.
- **Don't:** read "I measured this" as covering the operands --- it usually covers only the clock.

`hooks/no-unmeasured-clock-claim.py` warns about an age with no timestamp from the same turn ([#3455](https://github.com/Morrison-Lab/ai-config/issues/3455)).
It cannot tell whether that timestamp belongs to the event the age is about, so the rule above still needs a person or a reviewer.

## An instrument named in a rule must be one that exists

Naming a check as "an awk pass" or "a scan" reads as grounding a rule in something mechanical.
That grounding is the whole appeal of an instrument,
per [`algorithmatize-checks`](../workflow/algorithmatize-checks.md).
That appeal survives even when no such instrument exists in the repo.
That survival is what makes this a fact-check gap rather than a wording one.
The sentence names a tool the way a version number names a release,
and the claim is false in the same way an uninspected version number can be.

The tell is that the author really did run something.
An ad-hoc `awk` one-liner or a manual `grep` during the session produced a real result,
and writing that command up as "an awk pass" or "a scan" describes that session's shell history
rather than a repo artifact a later reader could run.
Nothing about the sentence signals the difference,
so the sentence reads as citing an instrument while citing a memory of typing a command once.

Before naming an instrument in a rule,
`ls` or `grep` the repo for that instrument and cite the path that runs it.
When no such path exists,
either say so plainly ("no repo check does this; this is judgment")
or build the instrument first and then cite it.

- **Do:** run `ls` or `grep` for the named script before writing that script into a rule, and cite the script's path.
- **Do:** write "unautomated judgment" when that is true,
  rather than dressing the check as an instrument that does not exist.
- **Don't:** promote a one-off shell command run during the session into a rule's instrument list.
- **Don't:** write a check into an instrument list on the strength of its sounding mechanical.

([ai-config#3061](https://github.com/Morrison-Lab/ai-config/pull/3061), 2026-09-02:
a new section listed "line length (an awk pass)" and "ambiguous pronouns (a scan)" as deterministic pre-dispatch instruments.
Review found that no such scan exists anywhere in the repo,
that [`ambiguous-reference`](ambiguous-reference.md) itself says an ambiguous antecedent
"has no decidable condition" and "stays in the judgment residue",
and that the repo's actual gate is the sentence-and-clause checker,
`scripts/vendor/gha-check-new-line-breaks.py`,
documented in [`semantic-line-breaks`](semantic-line-breaks.md),
not a raw character-length pass.
The author had run an ad-hoc `awk` and `grep` during the session and wrote them up as if they were repo instruments.)

## A prompt is a standing instruction, so it gets more checking than documentation

Prose that steers a model --- a review workflow's `prompt-addendum`, an agent's `CLAUDE.md`, a skill body, a subagent brief --- is not read once and judged.
It is executed on every future run,
by a reader that cannot ask which of two readings was meant.
So a false sentence in it does not mislead one reader;
it propagates into every verdict or edit made under it,
and nothing downstream reports where it came from.

In practice it gets less checking than a PR body,
because it sits inside a YAML or config file and reads as configuration rather than as a claim.
The checks above apply unchanged.
The ones that bite hardest are state claims (what a repository contains, what happened in it)
and unhedged absolutes,
since an instruction that says where *not* to look is a scope claim the reviewer will obey.

- **Do:** fact-check prompt text sentence by sentence before committing it,
  running the same state queries you would for a PR body.
- **Do:** describe the tree the prompt runs against,
  which is the default branch at run time rather than the unmerged branch you wrote it on.
- **Do:** state a hazard as what to check and what makes it easy to miss,
  not as a story of how it was found --- a list of hazards over a narrative about them.
- **Don't:** write an incident, a repository's contents, or a "this is safe" absolute into a prompt from recall.
- **Don't:** treat prompt text as configuration because it lives in a YAML string.
- **Don't:** encode a relation between events --- which check caught which,
  what happened before what, who is responsible --- when a claim about the
  hazard itself would do the reader's job just as well.

([`Morrison-Lab/mln#25`](https://github.com/Morrison-Lab/mln/pull/25), 2026-09-21:
nine false or misleading claims in the review workflows merged in `mln#23`,
found by an adversarial review of the sibling `mlg#5`.
It carried the unhedged "material arriving is safe"
in the sentence telling the reviewer where not to look.

That round also "corrected" the addendum's claim that three disclosure leaks
"reached this repository" to say nothing had been pushed,
on the evidence that `main`'s history held none of the files.
**That correction was itself false**, and is the worked example
in [`git-branches`](../../memories/git-branches.md)'s
"Scrubbing a later commit does not remove what an earlier commit already pushed" section:
the material was pushed on a pull-request branch and stays reachable through that PR's refs,
so a clean `main` was the wrong artifact to check.
The original claim was right, and a round of review replaced it with a wrong one.)

**Narrative structure is a defect factory in its own right, independent of any single false claim inside it.**
A prompt that *narrates* an incident --- what happened, in what order, which
check caught it, who is responsible --- asserts a relation between events on
top of every claim about the events themselves.
A relation costs more to keep true than a claim about a thing, because it
decays whenever any one element is edited: fix the date of one leak and the
"after" clause pointing at it goes stale, fix which check caught a leak and
the ordinal position in the list is now wrong, without either edit touching
the sentence that broke.
No single query settles an ordering or attribution claim the way a query can
settle "does this secret exist", so nobody re-derives the relation when
editing one sentence near it --- and the narrative reads as informative
precisely because it sounds like it is telling the reader something, when
what it is telling them adds no instruction value a hazard list would not
carry on its own.

(`Morrison-Lab/mlg#5`, 2026-09-22: two GitHub Actions caller workflows carried
a `prompt-addendum` that told the review bot about three past disclosure leaks,
in narrative form, so it would check for the same classes.
Because gha#904 means a repository's first-workflow PR cannot get an automated
review, ten rounds of adversarial fallback review ran against the addendum.
Rounds 4 through 10 produced 23 findings, and almost none were YAML or logic
defects.
A few were claims about what the pinned callee does: an exhausted quota is not
caught pre-flight, only a missing secret is; a draft, fork, or bot-sender skip
concludes `skipped` rather than `success`; a `GITHUB_TOKEN` push fires no
`synchronize` event at all, so no run exists for the sender gate to skip.
One was a permission claim that got acted on and then had to be reverted: a
round singled out `id-token: write` as the worst scope to expose, the next
commit dropped it, and two rounds later a further commit put it back, because
all five scopes the callee's job requests are required and a caller missing
any one fails the run before it starts.
The rest, and the majority, were the incident narration: the wrong three leaks
(two list items described the same mistake, and the first leak actually caught
was missing), in an order the commits refute, credited to checks that did not
catch them, with a claim that a sweep could not have caught something the
sweep's own README says it did catch.
Three consecutive rounds found a new error in the chronology alone, and each
fix was locally correct and introduced the next, because the narration
asserted relations between events that no single query settles.
**Patching each narration error individually reads as diligence, and is what
kept the defect alive for three rounds** --- what ended it was deleting the
chronology: state what each hazard is and what makes it hard to see, and drop
every claim about sequence and attribution.
A prompt's job is to tell the reader what to check, not to recount how the
team found out.
A related, narrower finding from the same rounds: a secrets listing returns
names, not scopes, so it cannot support "no secret here can do X" --- name the
specific secret the consumer reads instead.)

## Read a config list's own comment before stating why an entry belongs on it

Before proposing to add an item to an allowlist, blocklist, or exclusion list,
or asserting in prose or comments what its entries have in common,
read the comment or documentation defining that list.
Inferring a list's purpose from its identifier name
or from the immediate error or outage you want to bypass
produces claims about code intent that contradict the code itself.
An exclusion list usually exists for one narrow, permanent property
(such as an entry lacking a DOI or requiring a custom fixture),
not for transient failure modes (such as an upstream 503 HTTP outage).
A claim about why an entry belongs on a config list
needs the defining comment or documentation as its source.

- **Do:** read the comment or documentation defining an allowlist or exclusion list
  before proposing an entry or describing what entries have in common.
- **Do:** verify that an entry satisfies the list's defining criteria
  rather than matching the error symptom currently blocking CI.
- **Don't:** infer a list's purpose from its identifier name
  or from the immediate fix you want to land.
- **Don't:** use an exclusion list meant for missing identifiers
  to silence transient upstream outages for valid entries.

(Case record: [`fact-check-prose.cases.md`](fact-check-prose.cases.md).)

## A reason given for why a definition is narrow is a claim about its author

When asked why a definition covers only some cases,
for example why a notes repository defines a term only for densities,
the honest first answer is the one you can source:
the author's reason if it is recorded, and otherwise "I don't know their reason".
A mathematical justification you supply
(such as "a mode belongs to a density, not to the distribution")
is a separate claim that must hold on its own
and must not be presented as the reason the definition is narrow.
A definition is often narrow because it was written for one context,
and the wider usage may be standard.

- **Do:** say whether the narrowness is a convention of one text or a necessity,
  after checking how the term is used more widely (unimodal functions, the mode of a likelihood).
- **Do:** keep "here is a true fact about the term" apart from "here is why it was defined this way".
- **Don't:** turn a true property into a rationale for a limit you have not checked.

(Case: Morrison-Lab/psw#472, 2026-11-03.
The first answer said the pds `def-mode` was limited to densities for a mathematical reason,
and it was corrected when asked whether other functions can have modes.)

## When documenting a protection, check every way around it before the first push

Before pushing prose that instructs readers how to configure a protection
(a sandbox, an allowlist, a permission, a firewall, or a security guard),
check and state every way around it before the first push.
Reading only the setup or "how to turn it on" documentation
produces instructions that promise safety while leaving common bypasses unmentioned.
Fetch and read the full source documentation covering limits, precedence, and execution modes.

Specifically verify and state each of these four dimensions:

- **Modes:** what happens to the blocked case in every mode,
  not only the default one (e.g. bypass vs prompt vs strict).
- **Platforms:** where the control does not run,
  and what happens there (whether it fails open or fails closed).
- **Precedence:** what can override the setting
  (project vs user configuration, local overrides, environment variables, CLI flags),
  and whether list-valued options merge or replace.
- **Escape hatches:** retries, exclusions, exceptions,
  or commands and tools the control does not govern.

- **Do:** read the sections on limits, platform support, and precedence
  before writing prose that explains how to configure a protection.
- **Do:** explicitly state what happens when running under non-default modes or unsupported platforms.
- **Don't:** document a security control or sandbox from its "how to enable" section alone.
- **Don't:** assume a control fails closed everywhere without confirming its behavior across platforms.

(Case record: [`fact-check-prose.cases.md`](fact-check-prose.cases.md).)

## Correct wrong data instead of putting a warning beside it

psw's [Correct a wrong value instead of warning about it](https://morrison-lab.github.io/psw/chapters/supporting-claims.html#correct-the-value) section states the rule.
It also says which values and files to leave as they are, and what to do when you do not know the right value.
Agents also do the following.

- **Do:** correct a wrong value, row, or command in the commit that finds the error.
- **Do:** ask whether a reader who followed the data and skipped the text around it would be wrong.
  If so, change the data, unless psw's section says to keep it.
- **Don't:** leave a value you know is wrong because a sentence nearby says so.

(Case: [ai-config#2399](https://github.com/Morrison-Lab/ai-config/issues/2399).
A document's table gave `apiMode: openai` for all 37 models, and the same commit found that six of them need `openai-responses`.
The commit added a warning to a checklist further down and left the table wrong.)
