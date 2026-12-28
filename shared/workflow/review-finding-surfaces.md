# Read every surface a review finding can hide on

Criterion 2 of [`fully-clean.md`](fully-clean.md) asks whether every reviewer's latest verdict is clean.
These rules cover where findings hide, how to consume the checker's verdict rather than its prose,
and which commit a review actually read.

Split out of [`fully-clean.md`](fully-clean.md) (ai-config#6821).
Read that fragment for the two criteria these apply.

**Findings hide on several surfaces,
and no single check sees all of them --- so read the verdict body,
any suppressed-comments block,
the inline comments,
the thread list,
and the verdict's own conclusion every round.**

- **An out-of-diff finding never becomes a thread.**
  A finding about a line the diff did not touch cannot be attached as an
  inline comment, so it appears only in the body --- reviewers say so
  explicitly ("inline comments were unavailable for out-of-diff lines").
  A thread count therefore cannot see it.
  Zero unresolved threads is not evidence of zero findings.
- **A notification that truncates the body hides exactly that finding.**
  The rule above says to read the body, and assumes you are reading the body.
  A CI-monitor or webhook event delivers the review as *quoted text*, capped
  at some length, and the inline findings are enumerated first because they
  are numbered --- so what gets cut is the tail, which is where an out-of-diff
  finding and the verdict both live.
  The event is honest about it, and that is the trap: it prints a marker like
  `[truncated --- full text: gh api repos/<owner>/<repo>/issues/comments/<id>]`,
  which reads as a courtesy rather than as an instruction, and the visible
  portion looks like a complete, well-structured review.
  Acting on the inline comments alone then feels like having addressed the
  round, and the thread sweep confirms it, because the missed finding was
  never a thread.
  So run that command before treating a finding list as complete, whenever the
  review reached you through a notification rather than through a direct read.
- **An empty body hides the mirror case.**
  A review can post a completely empty top-level body and carry its entire
  finding in one inline comment, so a body-only read finds nothing to act on
  and concludes there is nothing.
- **A clean overview can hide a collapsed findings block.**
  Copilot can say it "generated no new comments"
  and create zero inline comments
  while placing substantive findings inside a collapsed
  `<details>` suppression block in the review body.
  Match case-insensitively on `suppressed` **in a `<summary>` element, or
  in an ATX heading inside a collapsed `<details>` region** --- not
  anywhere in the body, which flags ordinary overview prose.
  Measured 2026-09-03 on ai-config#3084 review `5098574802`, the block
  arrives as `### Suppressed comments (1)` under
  `<summary>Review details</summary>`, which a `<summary>`-only match
  returns zero against, while that same body wraps its `Pull request
  overview` and `File summaries` prose in collapsed `<details>` regions of
  their own --- so a collapsed region is no longer a proxy for "not
  ordinary overview prose".
  That is a reason to prefer the heading anchor, not to forbid the wider
  match.
  The comparison was measured on 2026-09-04 by enumerating Copilot review
  bodies from the `reviews` endpoint, rather than by grepping this corpus's
  own prose for `suppressed`: 137 bodies across 39 PRs, drawn from
  ai-config PRs 1000 through 1100 and 3060 through 3130, plus
  ai-config#660, ai-config#2913 and ai-config#2976.
  Region-wide has exactly one measured false positive in that set, and
  body-wide has two.
  The two wider forms are nested rather than parallel: an occurrence inside
  a `<details>` region is by definition an occurrence in the body, so every
  body region-wide flags is also a body-wide hit.
  Body-wide hit 80 bodies, region-wide 79, and the heading anchor 78.
  Body-wide alone flags ai-config#1038 review `4837572117`, whose
  uncollapsed overview sentence reads "Aligns ARDI-family guidance on
  deadlocks, sweep scheduling, and suppressed Copilot findings" while its
  body carries no suppression block.
  Both wider forms flag ai-config#1036 review `4837539268`, whose collapsed
  `Show a summary per file` table reads "Detects suppressed Copilot
  findings." and whose body likewise carries no suppression block --- the
  settling counter-example an earlier version of this passage asserted the
  measured set did not contain.
  The heading anchor excludes both controls, a `<summary>`-only match
  returns zero against 50 of those 78, and the only body the region-wide
  form flagged and the heading anchor did not is `4837539268`.
  So region-scoping buys no measured coverage and costs one false positive
  in 137.
  Keep it as a fallback on the cost asymmetry alone --- a false zero merges
  over real findings, while a false positive costs one re-read --- and not
  on any claim that it has never fired wrongly.
  See [`fully-clean.cases.md`](fully-clean.cases.md),
  "The collapsed-block case (Morrison-Lab/ai-config#1029)".
- **"No verdict" is its own state, distinct from "a verdict with no
  findings".**
  A review job can fail having posted *nothing* --- not a stub, not an empty
  comment.
  Zero findings and zero review are indistinguishable by any count, and they
  call for opposite responses: one is done, the other needs a self-review and
  a re-run.
  Read the job's step outcomes when a review is missing rather than inferring
  from the absence of comments.

- **The notification that wakes you carries a SUBSET of the findings, and
  nothing in it says so.**
  Every case above is a surface *on GitHub* that a query can reach.
  This one is the channel that tells you to look in the first place: a
  `pull_request_review_comment.created` wake delivers **one** comment, and a
  review posting five of them wakes you five times, asynchronously, with no
  count and no "1 of 5".
  So the first wake is indistinguishable from the only wake, and acting on it
  reads as responsive while leaving the rest unaddressed.
  It is worse than an ordinary partial read because the thread then *looks*
  handled: a reply and a resolved thread sit under the one finding you saw.
  Re-fetch `get_review_comments` on every review wake and act on the whole
  set, never on the wake's own payload.

- **The instrument that prints `FULLY CLEAN` reads four surfaces, and its
  verdict is what gets mistaken for this section having been performed.**
  Every bullet above says no single check sees all the surfaces.
  What none of them says is *which* check, and that omission is where the
  section loses its force: a reader who runs
  `scripts/check-pr-fully-clean.py`, gets `FULLY CLEAN`, and reports the PR
  ready has run the tool this fragment's own criteria are named after, and
  has read what that tool reads.
  That is check runs, verdict-bearing review items, unresolved review threads
  ([#3079](https://github.com/Morrison-Lab/ai-config/issues/3079)), and
  Copilot's collapsed suppressed block
  ([#3170](https://github.com/Morrison-Lab/ai-config/issues/3170)).
  The gap is in what a pre-merge check must *additionally run*, not in the
  tool.

  The checker blocks on a suppressed block until an agent reply answers it.
  Post that reply as a PR comment after the Copilot review, under a maintainer login, and open it with this line:

  ```text
  Suppressed findings: fixed the loop bound in a.py; the second one is wrong because the caller checks it.
  ```

  A later clean review does not replace the reply, and a comment that only mentions the block does not answer it.

  The checker treats the suggestions in a Claude review the same way, since such a review can be clean and still list them
  ([#7600](https://github.com/Morrison-Lab/ai-config/issues/7600)).
  Answer them in a later PR comment that opens with this line:

  ```text
  Suggestions answered: added the test in abc1234; the rename is deferred to #123.
  ```

  One comment answers every round before it, so list each round's suggestions.

  gha's `check-slide-overflow` and `check-pdf-margins` always conclude `success` and report in one PR comment that each preview build edits.
  The checker blocks while that comment lists problems
  ([#7716](https://github.com/Morrison-Lab/ai-config/issues/7716)).
  Fix them and let the next preview clear the comment, or answer in a later PR comment that opens with this line:

  ```text
  Preview reports answered: the proof slide stays long because the class follows it as one unit.
  ```

  A new preview build edits the comment again, so an answer covers only the report it follows.

  After a re-run of only the failed jobs, GitHub shows the other jobs without their annotations.
  The scripts read those from the earlier attempt ([gha#3126](https://github.com/Morrison-Lab/gha/issues/3126)), so use them rather than the check-runs page.

  One surface stays outside it.
  A body carrying findings under no parsable verdict *is* fetched, and
  simply not counted, because the verdict scan has nothing to key on.
  No query fixes that one --- only your reading the body does.

  So run these three beside the instrument, every round, and read what they
  print rather than the instrument's exit code, as the answer to this
  section:

  ```bash
  # inline review comments -- the checker reads their threads' state, not what they say
  gh api repos/<owner>/<repo>/pulls/<N>/comments --paginate \
    --jq '.[] | "\(.user.login) \(.path):\(.line // .original_line)\n\(.body)\n"'
  # formal review bodies -- where a collapsed suppressed block hides
  gh api repos/<owner>/<repo>/pulls/<N>/reviews --paginate \
    --jq '.[] | "\(.user.login) \(.commit_id[0:8]) \(.state)\n\(.body)\n"'
  # issue comments -- where this repo's own review verdicts actually land
  gh api repos/<owner>/<repo>/issues/<N>/comments --paginate \
    --jq '.[] | "\(.user.login)\n\(.body)\n"'
  ```

  Three deliberate choices in those, each of which a shorter form gets
  wrong.
  **Each prints `.body`**, because a projection of ids and paths tells you a
  comment exists and never what it says, which is not something you can act
  on.
  **None filters on the head SHA.**
  A standing not-clean from an earlier head still vetoes, per [`fully-clean.md`](fully-clean.md)'s
  own rule, so a head-filtered query drops exactly the finding that has been
  open longest --- and on #3167 it would have returned one of the two
  findings and hidden the other, since they landed at different heads.
  **The third query is not redundant with the second.**
  `pulls/<N>/reviews` returns formal reviews only, while a completed
  `@claude` run posts its verdict as an *issue* comment --- which is why
  `CLAUDE.md`'s own verdict query reads `issues/<N>/comments`, and why the
  instrument reads both.
  Measured on #3167: its `issues` endpoint carries three
  `**Claude finished review` bodies that appear nowhere in its `pulls`
  reviews.

  Measured on [#3167](https://github.com/Morrison-Lab/ai-config/pull/3167),
  which the instrument called `FULLY CLEAN` twice over a standing finding:
  at head `16544c50` an inline comment flagged a malformed code span, and at
  head `7e1294b0` a suppressed "previously missed" item named a missing
  cross-reference link.
  Both heads are pre-squash, so they are reachable from no branch --- fetch
  them from `refs/pull/3167/head`; the squash commit on `main` is
  `d29d33c71`.
  Both were genuine, both were fixed, and neither was reachable from what
  the instrument read then.
  It reads both surfaces now, and the queries above still show what each
  finding says.

- **Do:** read all review surfaces before calling a PR clean,
  every round,
  including collapsed suppressed-comments blocks.
- **Do:** run the region-wide match as a fallback behind the heading
  anchor, and re-read the region on a hit only the fallback finds ---
  its one measured shape is a collapsed per-file summary table carrying
  no block at all.
- **Do:** distinguish "no findings" from "no verdict" explicitly, and treat
  the latter as unreviewed.
- **Do:** run all three queries above alongside
  `scripts/check-pr-fully-clean.py`, unfiltered by head SHA and printing
  each body, and cite what they showed when reporting a PR ready.
- **Do:** answer a suppressed block with a later PR comment that opens
  with `Suppressed findings:` and says what you did with each.
- **Do:** answer a Claude review's suggestions with a later PR comment that opens
  with `Suggestions answered:` and says what you did with each.
- **Do:** answer a slide-overflow or PDF-margin report you do not fix with a later PR
  comment that opens with `Preview reports answered:` and says why each item stays.
- **Don't:** report clean on a zero thread count, however many checks are
  green.
- **Don't:** treat an empty review body as an all-clear without checking the
  inline comments.
- **Don't:** treat a "generated no new comments" overview as an all-clear
  until every `<summary>` element and every ATX heading inside a collapsed
  `<details>` region has been checked case-insensitively for `suppressed`
  --- not until the whole body has, which flags ordinary overview prose
  that merely mentions suppressed findings, and not `<summary>` alone,
  which misses a block nested one heading deeper.
- **Don't:** rule the region-wide match out on the strength of that
  proxy's failure --- one false positive in 137 measured bodies makes it
  the weaker anchor, not a wrong one.
- **Don't:** read a reviewer's silence as a verdict --- a job that posted
  nothing leaves the same zero counts as a job that found nothing.
- **Don't:** act on a review wake's own payload --- it is one comment out of
  however many the round posted, and it never says which.
- **Don't:** read `FULLY CLEAN` from `scripts/check-pr-fully-clean.py` as
  having performed this section --- it covers check runs and verdict-bearing
  review items, thread state, Copilot's suppressed block, and a Claude
  review's labeled suggestions, and a body that
  carries findings under no parsable verdict is outside what it counts.

**A comment can be evidence-dense, correct throughout, and state no verdict at
all --- and its density is what gets read as the conclusion.**

**A later comment stating no verdict does not supersede an earlier one.**

- **Do:** identify the last statement that actually states a verdict, and treat
  that as the standing one.
- **Do:** scan the whole review history for it, not only items matching HEAD.
- **Don't:** read a verification section, however rigorous, as an approval ---
  it is evidence, and a verdict is a conclusion about evidence.
- **Don't:** treat a later comment's silence on the verdict as superseding an
  earlier "Needs more work".

See [`fully-clean.cases.md`](fully-clean.cases.md),
"A later comment stating no verdict does not supersede an earlier one".

**A reviewer skip notice (e.g. for workflow edits or quota exhaustion) does NOT clear or supersede prior review findings.**

When a review run skips
(e.g. self-modification workflow guard or quota limits)
and falls back to a self-review or human review per
[`self-review-fallback`](self-review-fallback.md),
that fallback lets the ARDI iteration loop proceed
in the absence of prior unresolved findings.
It never satisfies an autonomous merge gate ---
autonomous merging under `mwc` remains blocked per the merge gate in [`fully-clean.md`](fully-clean.md),
and human approval is the only path.
It does NOT wipe the slate clean,
does NOT license merging over an unaddressed `Needs more work` verdict
or open finding list from an earlier or concurrent review run,
and does NOT clear the all-clear merge gate in [`fully-clean.md`](fully-clean.md).

- **Do:** scan the complete PR review comment history for any `Needs more work` verdicts or open finding sections before declaring a PR clean or ready to merge.
- **Do:** address, rebut (with convincing acceptance), or defer every previously raised finding even if the most recent review run skipped.
- **Don't:** treat a reviewer skip notice or self-review fallback as an all-clear or as permission to ignore open findings on the PR.

**A reviewer that is UNAVAILABLE is not a reviewer that is PENDING, and only the second is worth waiting for** (user directive, 2026-09-11).

Everything above is about what a skip notice **means**, and it is right: the notice is not an approval and it clears nothing.
It is silent on what to do next, and the two states differ there entirely.
A pending reviewer resolves by waiting.
An unavailable one does not resolve at all --- its last real verdict is stale, it cannot produce a new one, and every re-request returns the same notice while consuming an attempt.
Waiting on that is not caution.
It is a stall with no terminating condition, and it reads as diligence for exactly as long as nobody asks what would end it.

So the stale verdict of an unavailable reviewer stops blocking, while its findings do not.
Those still need Address, Rebut or Defer like any others --- what lapses is the demand for a fresh verdict from a provider that cannot give one, not the findings it already gave.

Two things decide whether a release is sound, and both are checkable.
The unavailability must be **newer** than the verdict it releases: an outage that predates a finding says nothing about the reviewer's ability to have produced it.
And the other axes must be checked on their own, because this one was quietly carrying them --- unresolved review threads especially, which
[`check-pr-fully-clean.py`](../../scripts/check-pr-fully-clean.py) verifies via GraphQL
([ai-config#3586](https://github.com/Morrison-Lab/ai-config/issues/3586)).

The instrument implements this
([ai-config#3587](https://github.com/Morrison-Lab/ai-config/issues/3587)):
it recognises the outage notice, releases that reviewer's block only when the notice is newer, and reports a NOTE naming the findings that still need dispositioning.

- **Do:** ask what would end the wait before waiting.
  If nothing would, the reviewer is unavailable rather than pending.
- **Do:** disposition every finding the unavailable reviewer already raised, and say so when you merge.
- **Do:** confirm every unresolved review thread is resolved before merge.
- **Don't:** re-request a reviewer that has reported itself out of quota --- the request returns the same notice and costs an attempt.
- **Don't:** read an outage as a clean verdict, or let one that predates a finding release it.

**Another surface,
and the one that defeats the gate itself:
the review check can pass on a blocking verdict.**

- **Do:** grep the verdict body for its own conclusion, and treat a
  `require-review` pass as orthogonal to whether the PR is clean.
- **Don't:** let a green review-gate check stand in for reading what the
  review said.

**`check-pr-fully-clean.py` itself has the mirror false positive: it can report
NOT clean over a clean verdict.**

- **Do:** read the verdict's own conclusion when the script reports findings
  against a review whose prose merely discusses finding vocabulary.
- **Don't:** treat a `contains findings (matched pattern ...)` line as a real
  finding without reading the verdict body it matched.

**Your own disposition comment is a third surface,
and it is the one a later `review-data` payload from another identity cannot supersede:
the instrument can read the PR author's ARD comment as a not-clean verdict from a reviewer,
and then hold the per-reviewer gate on it.**
Measured 2026-09-09 on [ai-config#3493](https://github.com/Morrison-Lab/ai-config/pull/3493).
A round-2 disposition comment,
agent-posted under the author's login,
opened a bullet with "Blocking finding (...): Addressed".
`check-pr-fully-clean.py` matched the `VERDICT_NOT_CLEAN_PATTERNS` alternative `(?<!non-)(?<!non\s)Block(?:ed|ing)?`,
classified the comment as a verdict-bearing statement from the author with verdict not-clean,
and the per-reviewer rule from [ai-config#2274](https://github.com/Morrison-Lab/ai-config/issues/2274) then held the PR NOT clean through two later CLEAN payload rounds from the bot,
because a later all-clear from a different reviewer does not supersede a reviewer's own not-clean statement.
A later plain status comment from the same author did not count as a clean statement either,
so the only exit was editing the original wording.
Tracked as [ai-config#3502](https://github.com/Morrison-Lab/ai-config/issues/3502).
The "standing not-clean can be your own" section of [`fully-clean.md`](fully-clean.md) describes the same per-reviewer scan from the other side;
this is the case where the not-clean statement was never a verdict at all.
The "author filter gates formal reviews and not comments" passage further down explains why the comment was admitted to the scan in the first place:
the comment loop admits on a bot author or on a review-header marker in the body,
so a human's comment carrying verdict-shaped text enters on body text alone.

- **Do:** name the finding in a disposition bullet
  ("the `command(*)` finding: Addressed in `<sha>`"),
  never its severity label.
- **Do:** when the instrument names *you* as the not-clean reviewer,
  read the matched pattern and reword your own comment,
  rather than requesting another bot round that cannot supersede it.
- **Don't:** write "Blocking", "Changes requested", "Rejected",
  "Needs more work",
  or the other not-clean vocabulary in a comment you post on your own PR,
  even inside "X: Addressed".

**Quoting a reviewer's verdict is the same hazard, and it is the likelier one,
because quoting reads as reporting rather than as declaring.**
The bullets above govern vocabulary you write as your own disposition.
They do not obviously cover the sentence that opens a review-response
comment --- "the review returned **Needs more work** with five findings" ---
which is a factual report about a round you have just closed, and feels like
the opposite of asserting a verdict.
The scanner cannot tell the two apart, so a comment announcing that every
finding is fixed scores the PR not-clean on its own first line.

Single backticks are the fix, not bold and not double backticks:
`strip_cited_finding_vocab` blanks single-backtick spans only
(ai-config#2449), so a bolded or double-backticked quotation stays live in
the scan.
Note that "Needs more work" is this repo's reviewer's own verdict string,
which is exactly why it is the phrase a response comment quotes.

- **Do:** single-backtick every verdict phrase you quote, including in a
  comment reporting that the round is resolved.
- **Don't:** bold it for emphasis --- that is the formatting the sentence
  invites, and it leaves the phrase live.

(Measured 2026-09-17 on ai-config#3750: a review-response comment opened
"An adversarial subagent review of `f8d7aec6` returned **Needs more work**
with five findings", and `check-pr-fully-clean.py` then reported
`examined 1 dated automated review item(s), 1 bore a verdict, latest =
not-clean`, naming the comment's own author as the not-clean reviewer.
Single-backticking the phrase took the same scan to
`0 bore a verdict, latest = NONE`.
The repo's `claude-review.yml` prompt-addendum already warns the *reviewer*
about this at length, citing #2449 and #2497;
nothing warned the author writing back.)
- **Don't:** expect a later "all addressed" comment of yours to clear it;
  as of 2026-09-09 the phrase scan does not read that shape as clean.

**That shape used to be a deliberate exception, and it no longer is: a
well-formed `review-data` payload now decides directly, superseding the
prose scan entirely.**
A confirming review that writes
`### Findings --- all three from the prior rounds are now resolved` and lists
`1. **Previously: X.** Now fixed --- <explanation of the fix>` used to score
as open findings even with a same-comment `CLEAN` payload attached, because
the explanation after the verb is free prose and no lexical rule can tell
"Now fixed; the pathspec is quoted" from "Now fixed; the query leaks memory
on every call" -- so the rule was "findings win" over the payload.
Two narrowing attempts at trusting the payload for exactly this shape, a
caveat word-list and a payload gate, were withdrawn in
[#2950](https://github.com/Morrison-Lab/ai-config/pull/2950), on the
reasoning above.

[ai-config#3054](https://github.com/Morrison-Lab/ai-config/issues/3054)
reverses that call, deliberately and by name.
Three measured false positives on `d-morrison/rme` (#1128, #1130, #1132) and
one each on `Lacaedemon/sparta` (#1547, #1553) and `ucdavis/bcs` (#884) share
a shape #2950's local fix could not reach: a well-formed payload
(`schema_version` present, `"verdict": "CLEAN", "findings": []`) held
NOT clean by a phrase match on ordinary retrospective or negated prose --- a
"blocking issue ... now fixed", a "don't block merge", a heading whose own
parenthetical says "(all clean)" -- none of it the ambiguous resolution-log
shape #2950 was written against, but the same PHRASE SCAN mechanism produced
every one of them, and #2945's own resolution-log false positive is on that
same list of cases the new rule subsumes.
`classify_verdict` and `_unresolved_finding_pattern` in
`scripts/check-pr-fully-clean.py` now both trust a `schema_version`-carrying
payload directly: `NOT_CLEAN` blocks, and `CLEAN` with a confirmed-empty
`findings` list clears, in both cases skipping the prose scan for that
comment entirely.
A `CLEAN` payload with a non-empty or malformed `findings` list is treated
as blocking by `payload_is_blocking`, without consulting the prose, since
that combination is self-contradicting on its face regardless of what the
prose says.
The trust boundary moved from "does the prose agree with the payload" to "is
the payload well-formed" --- a well-formed payload whose own comment's prose
contradicts it (the #2913/#2945 shape, hypothetically) is now taken at its
word, which is the tradeoff #2950 explicitly declined to make and #3054
explicitly re-argues.
A payload that contradicts itself, `CLEAN` beside a non-empty or malformed
`findings` list, is still not trusted.

- **Do:** trust a `schema_version`-carrying payload's own `CLEAN`/`NOT_CLEAN`
  verdict directly, and treat a `CLEAN` payload with non-empty or malformed
  `findings` as still not trusted.
- **Don't:** read a `contains findings` or `NOT clean` line as authoritative
  when the same comment carries a well-formed payload that says otherwise ---
  the payload wins now, not the prose.

**Confirming occurrence, and a distinct trap it exposes: the prose is not
lying, it is applying the reviewer's own (looser) blocking bar rather than
this corpus's.**
`d-morrison/rme#1138`'s review posted 2026-09-09T15:40:54Z read, in prose:
"**Ready for merge** --- ... no new blocking issues were found; the
remaining items above (subfile extraction, `\ba`/`\ea` consistency, citation
verification) are suggestions/nits, not blockers", while the same comment's
structured payload carried `"verdict": "NOT_CLEAN"` with three entries in
`findings`.
Per the rule above, the payload wins and the PR is not clean --- confirmed by
`scripts/check-pr-fully-clean.py`, which consumed the structured payload
directly and refused, rather than by reading either line by eye.
The reviewer's own "suggestions/nits, not blockers" classification is not
this corpus's bar: [`strict-merge-policy`](strict-merge-policy.md) vetoes a merge
over any standing not-clean, nits included, regardless of how the reviewer
itself prioritized its findings.
A second failure stacked on the first here: the driving session had cached
the *previous* round on the same head as "Ready for merge with zero
findings", and that cached belief was what made the new round's prose/payload
disagreement invisible until the instrument was run fresh --- the exact case
`CLAUDE.md`'s "Re-check for latest review findings before reporting PR
status" rule exists to prevent.

- **Do:** read the structured `verdict`/`findings` payload on every review
  comment, and treat a non-empty `findings` array as not-clean regardless of
  the comment's own prose verdict line.
- **Do:** re-run `check-pr-fully-clean.py` fresh for the current head rather
  than trusting a cached read of an earlier round on the same PR.
- **Don't:** adopt a reviewer's own "suggestions/nits, not blockers"
  classification as this corpus's merge bar.

See [`current-head.cases.md`](current-head.cases.md), "A prose 'Ready for
merge' over a structured `NOT_CLEAN` payload".

**Calling the checker is not consuming it: grepping its PROSE instead of
reading its EXIT STATUS re-opens the whole failure one layer up.**

The rule above and `no-handrolled-verdict-parse.py` both govern *bypassing* the
instrument.
This is the case where you run it, correctly, on the right PR --- and then
decide what it said by matching a string in its output.

`check-pr-fully-clean.py` answers twice.
It prints findings for a human, and it exits 0 for clean and non-zero
otherwise.
Only the second is a stable interface.
The prose is free to gain a line, split across two lines, or word a finding
differently, and every one of those silently changes what a `grep` decides.

Two properties make this worse than an ordinary parsing slip.

**It fails toward clean.**
The natural spelling is a positive test for the bad state ---
`if output matches "NOT fully clean" then not-clean, else clean` --- so *any*
failure of the match, including the check erroring or printing its header
separately, lands in the `else` branch and reports clean.
A missed match and a genuinely clean PR are the same observable, which is
[`fail-fast`](../principles/fail-fast.md)'s pass-path-equals-failure-path shape
arriving through a tool built to prevent exactly this.

**It launders.**
The report reads as the instrument's verdict rather than as your reading of it,
so "the checker says clean" is what reaches the human --- and nothing in that
sentence exposes that a `grep` stood between the two.

**The status is three-valued, and collapsing it to a boolean is the same
mistake one layer further in.**
`check-pr-fully-clean.py` exits **0** clean, **1** not clean, and **2** for a
usage or environment error.
That third code is deliberate --- its own source says `USAGE_EXIT = 2` exists
so "a usage or environment error would have been read as a verdict about the
PR" --- so `if ! checker; then not_clean` throws away the distinction the
script went out of its way to provide.

The cost is a **false regression**: a transient `gh` failure, a rate limit, a
network blip in a polling loop, all report a PR as having gone not-clean.
That is the mirror of the grep bug above, which failed toward clean; this one
fails toward alarm, and both are a two-branch reading of a three-branch answer.

This is the rule
[`errexit-is-not-uniform`](../coding/errexit-is-not-uniform.md) states as 0, 1,
and anything else being three answers and not two --- itself a paraphrase of
[`fail-fast`](../principles/fail-fast.md)'s hand-check guidance to treat 0 as
found, 1 as clean, and anything else as the check having failed to run.
It applies to a purpose-built checker exactly as it does to `grep`.

**But `2` does not cover every non-verdict, so the three-way read is necessary
and still not sufficient.**
`USAGE_EXIT = 2` is raised by `die()`, on the paths the script anticipated.
An **unhandled exception** exits **1** --- the code reserved for "not clean" ---
so a crash is indistinguishable from a verdict by status alone.

That is why the status read has to be paired with a look at the output rather
than replacing it.
A genuine not-clean prints `  - ` finding bullets; a crash prints a traceback.
One `grep -q '^  - '` separates them, and unlike the phrase search above it is
keyed on the report's *structure* rather than on its wording.

**The wrong-repo case is the one to expect**, because the script resolves the
repo from the **current working directory** unless `-R/--repo` is passed.
A background poller inherits the session's cwd, which on a multi-repo session
is routinely not the repo the PR lives in --- so the same command answers
correctly by hand and crashes in the loop.
Pass `-R OWNER/REPO` explicitly in anything that is not a one-off typed inside
that checkout.
See [`fully-clean.cases.md`](fully-clean.cases.md), "Checker unhandled exception on wrong repo".

**A remote or web session has no `gh` at all, so the checker cannot answer there
--- and that is a property of the session rather than of the PR.**
The wrong-repo case above is a mistake you can stop making.
This one is not: `check-pr-fully-clean.py` shells out to `gh`, and a
remote/web Claude Code session has no `gh` on `PATH`, so the script refuses
with ``` `gh` is not installed or not on PATH ``` and exits **2** on every
invocation, whatever the PR's real state.

That lands in the third branch of the read above, which is the right answer and
an easy one to skip past, because the mandated instrument failing feels like a
step to work around rather than a result to report.
Two things follow.

**Say that the checker did not run.**
[`ardi`](../../skills/ardi/SKILL.md)'s fully-clean exit checklist opens by
requiring exit `0` from it, so reporting a PR clean without noting the
substitution asserts a check that never happened.
The substitution itself is ordinary --- root `CLAUDE.md`'s "Skills that call
gh/glab: fall back to tool-mappings.md in remote sessions" already governs it
--- so establish both criteria from the GitHub MCP surfaces instead: the
paginated check-runs endpoint for criterion 1, the review body and thread list
for criterion 2.

**Do not read the `2` as a verdict in either direction.**
It is neither "not clean" nor a licence to assume clean.
It is the check declining to answer, which is exactly what the three-valued
read above exists to preserve.

- **Do:** state which surfaces supplied the verdict when the checker could not
  run, so "clean" stays attributable.
- **Don't:** report the checklist item satisfied on a session where the script
  exits 2 --- it did not run.
- **Don't:** treat the refusal as a PR problem, or spend a round diagnosing it;
  the absence of `gh` is the whole cause.

**The mirror case is worse: a review job running the checker on the PR it is
reviewing gets an answer, and the answer is always not-clean.**
The section above is the checker declining to answer, which is loud and exits
`2`.
This one exits **`1`** --- a verdict --- and it is wrong every time.

A review job querying its own PR's check state observes itself as
`in_progress`, and the checker requires that a completed automated review exist
on the current head.
The reviewer is the thing that would produce that review, so the predicate is
unsatisfiable by construction: it cannot authorize itself in advance, at any
round, on any PR, however clean the diff.

The failure is quiet in the way the `gh` case is not.
Exit `2` announces itself as a non-answer; exit `1` is indistinguishable from a
real finding, and it reaches the PR as a withheld verdict that blocks merge
under [`mwc`](../../skills/mwc/SKILL.md)'s Scope Limit --- on a PR the
same review just declared sound.

**It also poisons the rounds after it.**
Re-triggering does not clear it, which is the natural first remedy and the
wrong one: once a `Needs more work` comment exists for that head, the next
round's verdict scan reads a standing not-clean and the loop cannot converge.
Each attempt costs another paid review.

The discrimination to make is between two different claims:

- *"The diff is sound, and I cannot observe my own completion"* --- a statement
  about the **instrument**, which belongs in the report.
- *"This needs more work"* --- a statement about the **diff**, which is the
  verdict field and the thing that blocks.

Routing the first into the second is the defect.
It is the same conflation
[`verify-the-right-artifact`](verify-the-right-artifact.md) names elsewhere: an
inability to measure is being reported as a measurement.

- **Do:** state the instrument's status in the report, and keep the verdict a
  judgment about the diff.
- **Do:** exclude the calling run when a reviewer evaluates its own PR, or say
  the check was not applicable rather than running it.
- **Don't:** put "cannot determine cleanliness" in the verdict field --- it
  blocks merge and reads as a finding to everyone who does not read the
  reasoning.
- **Don't:** re-trigger to clear it; the standing not-clean comment makes the
  next round worse rather than better.

(Measured 2026-08-27 on
[ai-config#2442](https://github.com/Morrison-Lab/ai-config/pull/2442).
Three rounds found one hyperlink nit, one citation-order nit, then nothing.
The instrument reported not-clean in all three, naming
`review / claude-review` (itself) among the pending checks --- and the verdict
field carried that into a block in **two** of them.
The third round said so explicitly: "not due to any content defect", "no
further content changes are needed on my end".
CI was 10/10 green and `require-review` passed.
The three rounds cost $4.60 between them, and the PR merged only on an explicit
user decision to treat the verdict as non-blocking.

The round that did **not** block is the most useful of the three.
It is the same reviewer, on the same PR, reaching the same instrument result
and keeping it out of the verdict field: it returned `Ready for merge` and put
the caveat in a note beneath it.
So the discrimination this entry asks for is achievable rather than merely
desirable, and the two rounds that blocked were not forced to by anything about
the instrument.
That round is also the reason to state the split precisely: the first draft of
this record said all three blocked, and review caught it --- an unverified count
in prose, inside an entry about an unverified count.
Tracked as [ai-config#2441](https://github.com/Morrison-Lab/ai-config/issues/2441).)

The checker now excludes the calling job itself
([ai-config#4521](https://github.com/Morrison-Lab/ai-config/issues/4521),
after the same loop recurred on
[rme#1322](https://github.com/Morrison-Lab/rme/pull/1322) on 2026-10-15).
Run inside GitHub Actions on the PR's own repository,
it looks for its own job:
the one job in the current attempt of `GITHUB_RUN_ID`
that is `in_progress` on the runner named `RUNNER_NAME`.
When exactly one job matches,
the checker reports that job's unfinished check run as a `NOTE` rather than a blocker.
Only that one job is excluded.
A sibling job in the same workflow run still blocks,
and so does a completed failure of the calling job.
When no single job matches,
nothing is excluded,
and a `NOTE` says why whenever some check run is still unfinished.
The review-verdict criteria are unchanged, because a merging agent needs them.
A standing not-clean from an earlier round,
or no review yet on this head, still exits `1`.
When the calling job's own check run was on the head,
and one of those two kinds of item is blocking,
the checker adds a `NOTE`.
The `NOTE` tells a reviewer whose own earlier round is the standing verdict
to render a fresh verdict on the diff,
not to copy those items into it.
A human's change request and another reviewer's verdict are outside that `NOTE`.
[Morrison-Lab/gha#978](https://github.com/Morrison-Lab/gha/issues/978) goes further for the Claude reviewer
and denies it the script outright.

(Measured 2026-08-19 on a remote session driving
[ai-config#1673](https://github.com/Morrison-Lab/ai-config/pull/1673).
Tracked as
[ai-config#1679](https://github.com/Morrison-Lab/ai-config/issues/1679), which
weighs teaching the script a REST fallback against documenting the branch;
until one lands, every remote-session ARDI run hits this.)

So read the status, and read all three of it:

```bash
python3 scripts/check-pr-fully-clean.py "$n" -R "$OWNER/$REPO" >/tmp/fc.txt 2>&1
rc=$?
case $rc in
  0) echo "#$n CLEAN" ;;
  1) if grep -q '^  - ' /tmp/fc.txt; then
       echo "#$n NOT clean"; cat /tmp/fc.txt
     else
       echo "#$n CHECK CRASHED (rc=1, no finding bullets) -- not a verdict"
       tail -3 /tmp/fc.txt
     fi ;;
  *) echo "#$n CHECK FAILED (rc=$rc) -- not a verdict"; cat /tmp/fc.txt ;;
esac
```

- **Do:** branch on the checker's exit status, treating 0 as clean, 1 as a
  verdict of not-clean, and anything else as the check having failed to answer.
- **Do:** re-verify the agent and the head yourself before reporting ready,
  since the exit status is necessary and the stale-SHA caveats at the end of
  this fragment still apply.
- **Do:** pass `-R OWNER/REPO` from any poller or script, since the repo comes
  from the working directory otherwise and a background loop inherits whatever
  cwd the session happened to be in.
- **Don't:** grep a purpose-built checker's output for a phrase --- its prose
  is a human-facing report, not an API.
- **Don't:** collapse the status to a boolean either; `rc != 0` reports a
  broken check as a regressed PR, which is the same conflation wearing the
  remedy's clothes.
- **Don't:** read `1` as a verdict without checking the output has finding
  bullets --- an unhandled exception exits 1 too, so `2` is not the only
  non-verdict code.
- **Don't:** read "I called the right instrument" as having consumed it; the
  bypass guard fires on the call, and nothing fires on the misreading.

See [`fully-clean.cases.md`](fully-clean.cases.md),
"Three PRs reported clean by grepping the checker's own output".

**Exit 0 is not the whole answer either: read the `verdict scan:` line the checker prints, because it can say `0 bore a verdict, latest = NONE` on a run that exits clean.**
The three-way read above governs every status that is *not* 0, so it cannot reach this one --- the false clean arrives as exit **0**, the one value nothing above tells you to look behind.
`check_latest_verdict()` blocks on `not-clean` alone, and an empty verdict is not `not-clean`, so a head reviewed by nobody takes the clean return.
A reviewer's own **skip notice** is enough to occupy the slot.

- **Do:** read the `verdict scan:` line on every invocation, including the ones that exit 0.
- **Do:** treat `latest = NONE` as no review at all, and fall back per [`self-review-fallback`](self-review-fallback.md).
- **Don't:** read exit 0 as "a reviewer approved this" --- it says only that nothing blocking was found, and an empty review history finds nothing.
- **Don't:** count a skip notice as the review;
  it is admitted as a review item and states no verdict, which is exactly the state that exits 0.

**The author filter gates formal reviews and not comments, so a human-authored comment enters that same scan on body text alone.**
The comment loop admits on `is_bot_author or is_review_header`, and `is_review_header` matches `### verdict`, `verdict:`, and `code review` with no author check --- so your own disposition comment, or any reply quoting a reviewer's verdict line, can be counted as a review item.
Reading the formal-review loop and generalizing its author check to comments is [`verify-the-right-artifact`](verify-the-right-artifact.md)'s "a neighbour for the target" shape applied to source.

- **Do:** read the loop that handles the artifact class you are making a claim about --- comments and formal reviews are separate populations here.
- **Do:** check a comment's admission against its body markers, not its author.
- **Don't:** generalize one loop's filter to a neighbouring loop in the same function.
- **Don't:** read "no human comment appeared in `matching_items`" as evidence that human comments are excluded;
  the SHA test is what excluded it.

See [`fully-clean.rationale.md`](fully-clean.rationale.md) for both mechanisms, and [`fully-clean.cases.md`](fully-clean.cases.md), "A skip notice exits the checker clean over an empty verdict scan".

**A classifier written to EXCLUDE driver-status comments from the verdict scan is itself a matcher, and its negative guards protect only the dialect they were written against.**
The section above is a comment wrongly *admitted*;
this is the mirror, a comment wrongly *dropped*.
A driver-ledger classifier recognizes a session's own status comment (claim wording, an ARD disposition table, a self-imposed hold like "hold off ...") from broad English markers, then protects genuine reviews with negative guards -- a `### Verdict` heading, a `Reviewed-Commit:` fingerprint, a `**Claude finished` marker -- that must all be absent before the exclusion applies.
Every one of those guards is keyed on Claude's and Cursor's own report structure.
A Copilot review comment carrying a real, blocking finding phrased as "hold off on merging until X is added" emits none of that structure: the broad marker matches, every guard abstains, and the finding is dropped from the verdict scan entirely -- reported FULLY CLEAN.
This is [`fail-fast`](../principles/fail-fast.md)'s "Guarding an unsound pattern with a second pattern, rather than replacing it" and "A guard's discharge fires on positive success, not the absence of failure" section (now in [`fail-fast-guards`](../principles/fail-fast-guards.md#a-guards-discharge-fires-on-positive-success-not-the-absence-of-failure)), arrived at independently in this checker: negative guards defending an over-broad matcher inherit exactly the ambiguity the matcher already had.

**Inverting the gate to a POSITIVE signature was tried next, and refuted the same day, which is the more useful half of the lesson.**
The candidate signature was the agent-disclosure marker, on the premise that every driver comment carries it and no reviewer report emits it.
Neither half holds.
[`self-review-fallback`](self-review-fallback.md) requires a dispatched or cross-vendor review to be published verbatim WITH that marker, so a genuine not-clean review carries it too, and gating on it dropped that review instead.
And [`disclose-agent-authorship`](disclose-agent-authorship.md) exempts a comment posted under a genuine bot identity, so even the first half is a convention this corpus asks for rather than a property a gate can rely on.
Both attempts failed the same way.
Every discriminator available in a comment body is one some real reviewer also emits, so no body-shape test can safely decide to DROP an item -- and a positive signature is not safer than a negative one merely for being positive.
A third design stopped dropping anything.
It blanked the single shape that actually caused the misread --- a prior round's verdict quoted in a bare parenthetical after a cited SHA --- inside `strip_cited_finding_vocab` instead.
It was refuted too, on a body where the parenthetical IS the live verdict and the explanation follows it outside the blanked span.
Nothing shipped in the checker: all three were reverted.
The fix went to [`ard`](../../skills/ard/SKILL.md)'s summary step instead (#2448) --- a disposition comment backticks any verdict phrase it quotes, so the code-span rule #1202 already established neutralizes it, and the instrument gains no new fail-open surface.

- **Do:** prefer fixing the input at the author's end over teaching the checker to guess -- three checker-side designs were refuted here, and a pair of backticks was not.
- **Do:** derive, by execution, which line of a body actually produced the verdict, before building a classifier for the parts you assume did.
- **Do:** confirm a proposed signature's population against every producer the checker sees, and treat "no reviewer emits this" as a claim to check against the corpus rather than a premise.
- **Do:** read a driver-comment classifier's guard list as a dialect list, and ask what a differently-formatted reviewer's report looks like against it.
- **Don't:** protect an over-broad exclusion marker with negative guards keyed on one producer's output format -- they abstain on every other producer, which is exactly where the marker is most wrong.
- **Don't:** read a positive gate as inherently safer than a negative one -- both were tried here, and both dropped a real reviewer's finding.
- **Don't:** trust a driver-comment classifier's `0 dropped` (or silence) as evidence nothing was excluded;
  the failure here produces no error, just a lower "examined N items" count.

See [`fully-clean.cases.md`](fully-clean.cases.md), "A driver-comment classifier drops a Copilot finding it has no guard for".

**Dropping an item from the verdict scan is a distinct fail-open route from misreading one that IS scanned, and it leaves no trace in the output at all.**
Every case in this fragment up to here is about an item that entered the scan and was then misread -- a stale SHA, a truncated body, a wrong author filter.
A dropped item never enters the scan, so the "examined N items" line the checker prints simply reads one lower, which is indistinguishable from a PR that genuinely received one fewer review comment.

- **Do:** when a verdict scan reports fewer items than the PR thread has comments, ask what was dropped and why, not just what the scanned items said.
- **Don't:** read a clean scan, however many items it examined, as evidence every review comment on the thread was considered.

**A verdict comment quotes verdict phrases, so a phrase search identifies
nothing --- and it misreads in both directions at once.**

- **Do:** call `check-pr-fully-clean.py` for a sweep's verdict column, exactly
  as [`ardi`](ardi.md) requires for one PR.
- **Do:** anchor on the last `### Verdict` heading when parsing by hand, after
  selecting candidates on the `**Claude finished` marker.
- **Don't:** take the first verdict phrase in a body as that body's verdict ---
  quoting other verdicts is part of what a review comment does.
- **Don't:** assume such a misread has a safe direction; one sweep produced a
  false-clean and a false-blocked.

**That "anchor on the last `### Verdict` heading" line describes the by-hand
method, not what `check-pr-fully-clean.py` itself does --- the script has no
heading anchor at all.**
It matches verdict *phrases* with a regex
(`Verdict:\s*(?:Clean|Approved|Ready)\b` and its not-clean counterpart), never
a `^###\s*Verdict` heading line, so a doubled or malformed `### Verdict`
heading in a review comment cannot break something the script never checks.
Reading this fragment's hand-parsing advice as a description of the script's
own mechanism produces a confident, wrong claim about our own tooling ---
worth naming because the fragment sits right next to the script it is easy to
assume it summarizes.

- **Do:** read `scripts/check-pr-fully-clean.py` itself when the claim under
  test is about what the script does, even when this fragment already
  describes the by-hand procedure.
- **Do:** treat "anchor on the last `### Verdict` heading" as guidance for a
  human parsing a comment, distinct from the script's own phrase-matching
  logic.
- **Don't:** infer the script's parsing mechanism from this fragment's
  by-hand advice --- verify against the script's source before filing an
  issue that names a mechanism.

See [`fully-clean.cases.md`](fully-clean.cases.md),
"A fragment's by-hand parsing advice mistaken for the script's own mechanism".

**A review comment's header SHA can be stale, so take the reviewed commit from
the run's own `head_sha`.**

- **Do:** follow the job link in the comment and read that run's `head_sha`.
- **Don't:** treat the SHA in a comment's heading as the commit reviewed.

**That remedy assumes the run checked out the PR head, and a `workflow_dispatch`-triggered review run does not.**

- **Do:** check a `workflow_dispatch` review's `event` field before reaching for `head_sha` --- on that trigger type the field names the dispatch ref, not the reviewed commit.
- **Do:** cross-check a stale-suspected verdict's specific claims against the file directly, rather than only against run metadata.
- **Don't:** trust `head_sha` as "the commit reviewed" on a workflow-dispatch-triggered run --- that guarantee only holds for push/pull_request-triggered runs, which check out the PR head by construction.

**A third surface names a commit the run never read, and unlike the two above
it points the confident direction: the run object's own
`pull_requests[].head.sha`.**

- **Do:** settle which commit a review read from a discriminating claim in its
  own body, since that is the only surface separating the candidates.
- **Do:** read `pull_requests[].head.sha` as a fact about the PR's current
  head, useful for nothing else.
- **Don't:** read that field naming your latest commit as evidence the review
  covered it --- it names the current head unconditionally.
- **Don't:** read an empty `pull_requests` as evidence about the run; the array
  empties when the PR closes.

See [`fully-clean.cases.md`](fully-clean.cases.md), "`pull_requests[].head.sha`
named a commit pushed after the run started".

**A fourth surface is the one a script parses first, and it can name a commit
that exists on no branch: the `commit_sha` field inside the review's own
structured JSON block.**
That field reports whatever `git rev-parse HEAD` returned in the reviewer's
checkout, and on a `pull_request`-triggered run that is the synthetic merge
commit GitHub builds at `refs/pull/N/merge`, not the branch tip.
The `Reviewed commit:` trailer the workflow appends beneath the JSON named the
branch tip in every case observed.
The same reviewer emits a trustworthy field on one trigger and a
misleading one on the other, with nothing in the comment saying which.
The failure this produces is a needless re-request: a script comparing
JSON `commit_sha` against the PR's `head.sha` reads a verdict on the current
head as a verdict on an unknown commit.

- **Do:** take the reviewed commit from the `Reviewed commit:` trailer, and
  fall back to the run's `head_sha` per the surfaces above.
- **Do:** when the JSON field and the trailer disagree, resolve the JSON's
  SHA with `git fetch origin <sha>` and read its parents before concluding
  anything; a two-parent commit whose second parent is your tip is the
  merge ref, and the verdict covers your tip.
- **Don't:** compare the JSON `commit_sha` against the PR head to decide
  staleness --- on a `pull_request`-triggered review it never matches, even
  when the review is current.
- **Don't:** read the two repositories' agreement or disagreement as a
  property of the repository; it is a property of the trigger.

See [`current-head.cases.md`](current-head.cases.md),
"The review JSON's `commit_sha` named the synthetic merge commit".

**`check-pr-fully-clean.py` uses the same unreliable body-text surface, and
whichever SHA that text happens to contain --- present, absent, or wrong ---
is incidental to which head the run actually reviewed.**

- **Do:** read a flagging run's `event`, `head_branch`, and `head_sha`
  before treating "no review at this HEAD" as a genuine gap.
- **Do:** treat the script's discharge as the likely reading, since the
  withholding direction dominates in practice, but not as a certified one.
- **Don't:** re-dispatch a review, or fall back to self-review, on this
  signal alone when the flagging run's own metadata already shows it
  evaluated the current head.
- **Don't:** read a body's SHA, present or absent, as evidence about which
  head a review covered --- it is evidence about what the prose happened to
  discuss.
- **Don't:** conclude that reviewers citing their head SHA more consistently
  would fix this; a body can already cite a SHA and still be citing the
  wrong one.

**A review citing a SHA that is not the PR's head is usually an intermediate commit, not a fabricated one --- resolving it locally settles which.**
The cases above are about which SHA to trust when several are in play;
this one is about a body citing a SHA that matches none of them, which first reads as a hallucinated citation.
A round with more than one commit --- a fix plus a later `Merge origin/main` on top, say --- has a real, resolvable commit for the fix that is not the round's head, and a reviewer naming that commit is often the more useful citation of the two.

- **Do:** run `git cat-file -t <sha> && git show -s --format='%h %an %s' <sha>` on a cited SHA that does not match the head before concluding it is fabricated.
- **Do:** read a resolvable SHA that sits in the branch's own history as a legitimate citation of an intermediate commit, not a hallucination.
- **Don't:** treat a claim about **PR state** ("this was already merged", "CI already passed") the same as a claim about **which commit** did something --- the former still deserves the API check [`fully-clean.md`](fully-clean.md) opens with;
  a bare SHA mismatch does not.
- **Don't:** re-push a fix already present in the cited commit because the SHA did not match what you expected.

See [`current-head.cases.md`](current-head.cases.md), "A review cited the fix commit, not the round's merge-topped head".
