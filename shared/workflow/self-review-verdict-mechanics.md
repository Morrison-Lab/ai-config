# How the pre-push guard reads a self-review verdict

These sections cover the guard that admits a dispatched reviewer's verdict, the verdict line forms it parses, and the structured payload every review carries.

Split out of [`adversarial-self-review.md`](adversarial-self-review.md) (ai-config#6821).
Read that fragment first: it says who performs a self-review and how to brief the reviewer.

## The mechanism

[`hooks/no-push-without-self-review.py`](../../hooks/no-push-without-self-review.py) reads the verdict.
It gated every push on Claude Code until [#4177](https://github.com/Morrison-Lab/ai-config/issues/4177) unregistered it on 2026-10-01, and it now serves as the parser that other scripts import, so what follows describes how it reads a verdict rather than a gate that runs.
It answers three questions rather than one, because provenance alone is not enough.

*Who said it*: a verdict is admitted from the `tool_result` of an `Agent` call whose `subagent_type` is the reviewer, and only when that result is not an error.
So an inline pass, a verdict quoted out of a file, the guard's own denial message, and a clean report from some other subagent all fail.

There is a **second** admitted provenance, which this paragraph read as the only one until the round-repetition section of [`adversarial-self-review.md`](adversarial-self-review.md#round-repetition-is-a-third-axis-orthogonal-to-cost-and-independence) was written: a `Bash` call matching the guard's own external-reviewer pattern, which today recognizes `agy --print` and not the other delegation CLIs.
Both statements have to live in one file, so read the paragraph above as the rule for a Claude-side review and this as the rule for the external lane, rather than as two populations of what the guard accepts.

**"A verdict quoted out of a file" has one narrow exception, added rather than relaxed.**
Claude Code sometimes delivers a dispatched subagent's report as a message from the subagent's own `SubagentHandback` call instead of inside the `Agent` tool's own result (ai-config#3945): the tool_result then carries only a pointer sentence and an `agentId`, and the report lives in a sibling `subagents/agent-<agentId>.jsonl` file the guard cannot see by reading the parent transcript alone.
The guard reads that ONE file, located by the `toolUseId` the original dispatch's own call id names (falling back to the `agentId` printed in the pointer sentence), and only after a `.meta.json` beside it independently confirms the subagent's `agentType` is an admitted reviewer -- the same persona check the dispatch itself already had to pass.
See `_handback_report_text` in [`hooks/no-push-without-self-review.py`](../../hooks/no-push-without-self-review.py).
Nothing else about "who said it" changes: a phrase search over any OTHER file, or over this same file located any other way, still fails.

*What it said*: restricting provenance does not make a phrase search sound **inside** the admitted body, which is the same failure one layer in --- a review whose closing note quotes the clean verdict it is withholding would read as clean.
So the verdict is the last line that **is** a verdict line, anchored at line start, and a quotation mid-sentence is not one.

*What it was about*: the reviewer states the commit it read as a `Reviewed-Commit: <sha>` line after its verdict, and the guard resolves what the push would actually ship --- reading the refspec, not just `HEAD` --- and compares.
A push ships commits, so anything that changes what would be shipped --- a later commit, a `main` merge, a rebase, a commit a subagent made in a transcript the guard cannot see, or a branch other than the reviewed one --- fails the comparison.
That is also why the review comes **after** committing, which is where [`ardi`](ardi.md) already puts the pause point.

The other cases have no guard and are prose rules here.

- **Do:** dispatch [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md)
  (foreground, read-only) for the pre-push self-review gate,
  and report which agent produced the verdict.
- **Do:** at merge time, satisfy the separate cross-model, cross-harness
  gate defined under "Cross-model and cross-harness reviews are required
  for merging, and the harness list is concrete" in
  [`adversarial-self-review.md`](adversarial-self-review.md#cross-model-and-cross-harness-reviews-are-required-for-merging-and-the-harness-list-is-concrete).
- **Do:** re-dispatch after fixing findings, so the clean verdict describes the tree you are shipping.
  Do not report a HEAD as reviewed until a dispatched review of **that** SHA has returned.
  If a fix already moved HEAD, re-dispatch on the current SHA before the next status report.
  (ai-config#2277, 2026-08-26: addressed two wording nits on `92c65d5c` and reported without a review of that SHA until asked.)
- **Don't:** perform a self-review inline under a reviewer framing --- that is the move this rule replaces, and it is indistinguishable from compliance in the output.
- **Don't:** brief the reviewer with the rationale for the change.
- **Don't:** count a subagent's clean verdict as the external verdict [`fully-clean`](fully-clean.md) requires.
  It is a self-review, performed properly.

## A verdict phrase separated from its heading by a line break is no verdict

`VERDICT_LINE` matches `Verdict[ \t]*:` and the phrase on the **same line**, optionally heading-prefixed (`### Verdict: Ready for merge`).
It does not match a heading naming the section with the phrase on the line that follows it:

```
## Verdict

Ready for merge

Reviewed-Commit: <sha>
```

`parse_report` returns no verdict for a report shaped that way, and `read_latest_review` then keeps whichever verdict it last successfully parsed from an **earlier** dispatch in the same transcript --- so a later, clean, correctly-formatted review can be invisible while an older `needs_work` review from before it stands as "the latest."
The refusal then reads "The latest adversarial self-review returned a blocking verdict," which is true about the parsed history and false about what the session actually did.
It is easy to misdiagnose as the transcript lagging a same-turn dispatch --- a plausible-sounding mechanical explanation that was never actually verified, and that ai-config#2444 was originally filed on before this parsing gap was found instead.

[`.claude/agents/adversarial-reviewer.md`](../../.claude/agents/adversarial-reviewer.md) already specifies the one-line form for its own persona.
The gap is any other brief that asks something to act as an adversarial reviewer --- a same-vendor fallback subagent, a CLI dispatch, a hand-written prompt --- without repeating that requirement.

- **Do:** put `Verdict: <phrase>` literally on one line in every review brief you compose, whatever is dispatching it --- `### Verdict: Ready for merge`, never a heading with the phrase on its own following line.
- **Do:** when a guard refuses a push on a verdict you believe is clean, run the guard's own reader (`read_latest_review`/`parse_report`) over the live transcript and print what it parsed per admitted result, before attributing the refusal to a cause like transcript lag.
- **Don't:** treat a heading form (`## Verdict` with the phrase on the next line) as equivalent to the required one-line form --- it parses as no verdict at all.
- **Don't:** file or accept a "the transcript lags the current turn" diagnosis for a refused push without first executing the parser against the actual transcript;
  the two failures produce an identical refusal message.

(ai-config#2444, 2026-08-27: filed on the lag diagnosis, which running `read_latest_review`/`parse_report` directly against the session transcript then refuted --- it returned the older `needs_work` verdict from a mid-session dispatch rather than a stale read of a same-turn one.
The issue's body was rewritten afterwards to lead with the corrected diagnosis and keep the lag theory behind a marked `<details>` block, so read it as the corrected account rather than the filed one.)

**A verdict line that is absent altogether falls into the same trap, not a different one.**
Measured 2026-09-04: a dispatched reviewer returned a full report ending "No findings." plus a `review-data` JSON block reading `"verdict": "CLEAN"`, with no `### Verdict:` line anywhere in the report.
`read_latest_review` found nothing to parse from this dispatch and kept the **previous** round's `needs_work`, so the guard refused the push reporting a blocking verdict over a review that had found nothing.
The fix is the same one this section already gives: state the required line explicitly in the brief, as a literal `### Verdict: Ready for merge` outside any code fence or HTML comment, and require the `review-data` payload to agree with it --- the two representations disagreeing (a `### Verdict: Ready for merge` line paired with a `review-data` payload naming findings) is itself a defect in the report, per this file's "Structured review data" section below.

- **Do:** treat a report with no verdict line at all as the identical failure to a heading-separated one --- both leave the guard holding a stale prior verdict.
- **Do:** leave the verdict's wording to the persona, or quote its phrases (`Ready for merge`, `Needs more work`) exactly when a brief has to mention them.
- **Do:** dispatch one reviewer per repository, and push each repository before dispatching the next review.
- **Don't:** assume a report that "sounds clean" (ends in "No findings.", carries a clean JSON payload) discharges the guard without the literal verdict line the parser requires.
- **Don't:** ask the reviewer for a verdict in your own vocabulary ("end with clean / not clean") --- the brief overrides the persona's format, the reviewer answers `### Verdict: clean`, and that parses as no verdict.
- **Don't:** review two repositories in one dispatch --- `parse_report` returns one `(verdict, Reviewed-Commit)` pair per report, so one report cannot clear both pushes.

(Measured 2026-09-24 on Morrison-Lab/mlg#41 and Morrison-Lab/mln#92: two clean rounds reporting `### Verdict: clean` were invisible to the guard, which kept an earlier `Needs more work`.
Both briefs asked for "clean / not clean" and covered both repositories.
One dispatch per repository, left to the persona's own format, cleared each once it was the latest verdict.)

**A separate, real constraint: the guard tracks one global latest verdict, not one per branch.**
`read_latest_review` scans the whole transcript and keeps overwriting a single `(verdict, reviewed_commit)` pair with whatever it parses next, with no branch scoping at all.
Reviewing branch A (clean, commit `X`) and then branch B (clean, commit `Y`) leaves `Y` as the global "latest" pair;
pushing branch A afterward compares its shipped commit `X` against the held `Y`, fails the SHA match, and refuses citing an unreviewed commit --- even though branch A's own review was genuinely clean.

- **Do:** review and push one branch before dispatching a review for a second branch in the same session, when driving more than one branch's push through this guard.
- **Don't:** read that refusal as a defect in branch A's review;
  the guard has no notion of "branch" to be defective about, and the SHA comparison is doing exactly what it is built to do.

**The remedy above is about pairing, not about ordering, and reading it as a sequencing preference is what lets the refusal happen anyway.**
What has to hold is that each dispatch is followed by its own push before anything else is dispatched.
Interleaving two branches at that granularity --- dispatch A, push A, dispatch B, push B --- satisfies it and converges fine.
What breaks it is a push *deferred* past the next branch's dispatch, which is easy to do without deciding to: a push waiting on a checker re-run, on a finding still being addressed, or on a report being written is a push that has not happened yet, and the next branch's round proceeds in the meantime.
So the operative question at each dispatch is not which branch to review next but whether the previous branch's verdict has already been spent.

**When one has been overwritten, the sanctioned override is the correct discharge, and re-dispatching is the expensive mistake.**
This file's own "What \"separate\" requires" section already draws that scope: `ALLOW_UNREVIEWED_PUSH=1` "covers a push whose verdict the guard cannot check, not only a push with nothing to check".
An overwritten slot is exactly the first case.
A genuine clean verdict for the exact commit was produced and is simply no longer the pair the guard holds, so the override reports the situation accurately rather than papering over an unreviewed push.
What licenses it is the mechanical evidence, not the recollection: run the guard's own `read_latest_review`/`parse_report` over the transcript, as this file's "A verdict phrase separated from its heading by a line break is no verdict" section already requires of any refusal you believe is wrong, and paste what it parsed alongside the retained report's own `Reviewed-Commit:` line.
An amend or a fixup between the review and the push is enough to make a confident narrative false.
Re-dispatching instead spends a full adversarial pass --- **about 125k subagent tokens for one round over a four-file, 105-line prose diff, measured 2026-09-03** --- to re-derive a verdict that already existed for that exact SHA, and lands in the slot the other branch will need next.

Locating the defect in the guard is the reading the pair above rules out, and it rules that reading out for the wrong reason.
It is right that the guard has no notion of branch to be defective about;
what it also has no notion of is *commit*, beyond the single most recent one.
Keying verdicts by SHA --- `{sha: verdict}` rather than one latest-verdict slot --- removes this failure, and subsumes [#3131](https://github.com/Morrison-Lab/ai-config/issues/3131)'s original report (a sibling subagent's verdict leaking into the pushing thread) without anyone having to reason about which session produced a given verdict.

- **Do:** push each branch on its own verdict before dispatching the next branch's review, treating a deferred push rather than an interleaved branch as the thing to avoid.
- **Do:** use the sanctioned override when a verdict for the exact commit was produced and overwritten, pasting the parser's output over the retained report rather than asserting the SHA from memory.
- **Don't:** re-dispatch to refill the slot;
  it costs a full pass and the verdict it buys is the one the next branch's round overwrites.
- **Don't:** read the refusal as saying the branch is unreviewed --- it says the guard is not holding that branch's verdict, which is a different claim.

(Measured 2026-09-03 across two worktrees in one session, recorded in [#3156](https://github.com/Morrison-Lab/ai-config/issues/3156).
Branch A reviewed clean;
branch B then reviewed not-clean, was fixed, and re-reviewed clean;
pushing A was then refused with "The clean verdict is for commit <B's sha>, but this push would ship <A's sha>", over a clean verdict for A's exact SHA that had been overwritten.
The reverse happened earlier in the same session.)

**A verdict from a resumed reviewer session may never reach the slot at
all, which is a narrower and less certain claim than the section above.**
The provenance chain `read_latest_review` walks is built from fresh
`AGENT_TOOLS` dispatch tool_use/tool_result pairs (or a retrieval call whose
`task_id` matches one such dispatch's own registered id) --- see the guard's
own `_is_reviewer_dispatch` and `TASK_OUTPUT_TOOLS` handling in
[`hooks/no-push-without-self-review.py`](../../hooks/no-push-without-self-review.py).
A session that instead resumes an existing reviewer agent (sending it a
follow-up message through a mechanism other than a fresh `Agent`/`Task`
dispatch or a task-id-linked retrieval) is not obviously covered by that
chain, and one observed session saw exactly the symptom this predicts: a
resumed agent corrected its own previously-fabricated sha in its reply, and
the guard's next push attempt still cited the old, wrong value.
This half is **not** independently reproduced against the guard the way the
overwrite mechanism above is --- it is recorded as consistent with reading
the provenance code, and as matching one observed incident, rather than as
a traced execution.
This is a distinct failure from the overwrite above, so the sanctioned
override does not answer it the same way: an overwritten slot still holds
*a* genuine parsed verdict for a different commit, while a resumed-agent
correction may never have been parsed into the slot at all, and there is
nothing on record to paste over the guard's retained report in that case.

- **Do:** treat a correction from a resumed reviewer as unconfirmed until a
  fresh dispatch (or a push attempt) shows the guard picked it up.
- **Do:** re-dispatch fresh rather than resuming, when a prior review needs
  correcting and the correction must reach this guard.
- **Don't:** treat this as a confirmed guard defect on the strength of one
  observed incident and a code reading; file it for someone to trace with an
  actual resumed-session transcript before hardening the guard against it.

**The harness appends an `agentId:` trailer to a subagent's report, sometimes as its own block and sometimes concatenated onto the last line.**
Which of those is common is the question this section could not settle, and an earlier draft asserted an answer to it by generalizing from the two dispatches it happened to watch.

Measured 2026-09-02 over 565 stored session-transcript JSONL files, matched by a flat per-session glob.
A recursive walk of the transcript tree also reaches each session's nested subagent transcripts and roughly doubles the population.
The scope is stated because a fragment arguing "measured rather than assumed" should say what it measured:

```
trailer as its own content block : 334
trailer concatenated onto text   :   0
```

An independent re-run over the recursive set returned that same zero.

The concatenated form is known to exist.
It was seen directly, twice, within one session --- and the captured line is this:

```
--- end of report ---agentId: <id> (use SendMessage with to: '...')
```

**Note what that exhibit is: the trailer landing on a sentinel line, which is the safe case**, and the one the block below records as the mitigation [#3050](https://github.com/Morrison-Lab/ai-config/issues/3050) rejected.
The shape the hazard is actually about is a fingerprint line with the trailer glued to it:

```
Reviewed-Commit: <sha>agentId: <id> (use SendMessage with to: '...')
```

That second block is constructed to show the shape, not captured.

**The zero and the sightings are about different artifacts, and that is what has to be settled before either number means anything.**
The sweep read **stored** transcript JSONL.
The two sightings were **in-context renders**.
Three explanations fit, and the sweep as run distinguishes none of them:

1. The sweep's matcher cannot see the concatenated shape.
2. Those transcripts sit outside the tree it walked.
3. The concatenation is a render artifact that never reaches storage at all.

If the third holds, the zero is a **true** negative and the hazard does not reach the guard, because the guard reads storage: `read_latest_review` opens the transcript file and `_result_text` flattens its stored content blocks.
Under the first two the zero is uninformative, and reading it as confirmation would be the failure [`verify-comparisons`](verify-comparisons.md) names --- "running the thing and seeing no complaint feels like a test", and is not one, because a surface that silently ignores what it cannot see is quiet for the same reason a working one is.

So the two counts carry different weight.
The **334** establishes that the own-block form is common **in stored transcripts**, which is a lower bound rather than a ratio.
The **0** settles nothing on its own, since which of the three explanations holds decides whether it is evidence or an artifact.
Whoever next touches this section should settle that first, and the query has to be chosen carefully, because the obvious one cannot decide it.
Grepping a stored transcript for a `Reviewed-Commit:` line with a non-hex suffix cannot fire on a **conforming** report, which never puts the fingerprint last, so nothing can be glued to it.
That reason quantifies over conforming reports only, and this section is about **reordered** ones --- so the reason does not establish the null it appears to, and a zero from the grep stays uninformative either way.
The right *criterion* is whether `agentId:` ever appears in stored content **preceded by other text on the same line**.
The right *instrument* is not the sweep, and this is the part that is easy to get wrong: re-running the sweep's own matcher has no power against explanation 1, which says precisely that this matcher cannot see the shape --- under that explanation it returns zero whatever it is pointed at.
It is also already spent against the other two, since the counts above are that query, run twice, over both the flat set and the recursive superset.

So settling this needs something the section has not yet had: a **raw text scan** of the stored JSONL, written independently of the sweep, or a tree the sweep never reached.
Only a hit settles anything.
Another zero from the same matcher is the same uninformative zero, so do not read one as evidence for the rendering-quirk explanation.

In the own-block shape the trailer is a separate content block, and `_result_text` joins blocks with a newline, so the fingerprint line is untouched and the hazard does not arise at all.

**Two conditions have to hold together before any of this can bite, and a conforming report fails the second.**
The trailer must concatenate rather than arrive as its own block, AND the fingerprint must be the report's last line.
This file's own contract puts the JSON payload last, and [`.claude/agents/adversarial-reviewer.md`](../../.claude/agents/adversarial-reviewer.md) says to emit nothing after its closing marker --- so a conforming report ends with the payload, the trailer lands on that, and the fingerprint is never exposed.
The sighting that prompted this section was a report that put the verdict and fingerprint AFTER the payload, which is the ordering this file's "Structured review data" section rules out.
Whether the two sightings were two such reports or one report read twice is not recorded, so treat the shape as attested and its rate as unmeasured.

So read the rest of this section as what happens when a brief reorders the tail, not as a hazard of ordinary dispatch.

**Even then, for the mandated 40-character form nothing happens, and saying otherwise would be the easy overclaim here.**
`no-push-without-self-review.py`'s `REVIEWED_COMMIT` captures `([0-9a-fA-F]{7,40})`, so a full sha stops the capture exactly at the boundary and the suffix is never reached.
Run through the guard's own regex:

| fingerprint | captured |
|---|---|
| 40 chars, then `agentId: a3f5...` | the correct sha |
| 39 chars, then `agentId: a3f5...` | 40 chars ending in the `a` of `agentId` --- a **wrong sha, silently** |
| 7 chars, then `agentId: a3f5...` | 8 chars, wrong |

So the hazard is real and it is a **truncation** hazard rather than a suffix hazard.
`agentId` begins with a hex character, which is what turns a short fingerprint into a plausible-looking wrong one instead of a parse failure.
A wrong sha refuses the push with "the clean verdict is for commit X, but this push would ship Y" --- a message that reads as a stale verdict and is nothing of the kind.

The remedy below costs one line and reads as cheap insurance rather than a fix for a demonstrated break at 40 characters, which is how it was first written up here.
The block below is a report's TAIL, not a whole report.
It shows the REORDERED ordering described above --- verdict and fingerprint after the payload --- which is the shape the sentinel exists for and the shape this file's "Structured review data" section rules out.
So read the block as the shape the sentinel was proposed for, not as a template to copy.
[#3050](https://github.com/Morrison-Lab/ai-config/issues/3050) has since settled which of the two orderings a brief should mandate, and it settled it against the block below: the payload goes last, a conforming report carries no sentinel, and the fingerprint is the full sha.
The block stays as the record of the mitigation that decision rejected, so a reader meeting a sentinel in the wild can tell what it was for.
It is not a shape to copy, and it is not the remedy for a reordered tail either --- the full sha is, under every ordering.

```
-->
Verdict: <phrase>
Reviewed-Commit: <full sha>
--- end of report ---
```

The leading `-->` is the JSON payload's own closing marker, included so the ordering the prose describes is visible in the block rather than asserted over it: everything shown sits *after* the payload, which is what makes this a reordered tail and not a conforming one.

The sentinel puts a non-hex line between the fingerprint and anything the harness appends, so the fingerprint's length stops mattering.

It is not free, though, and both its cost and its protection belong to the **consumer** reading the report rather than to the report's shape.
Its cost falls unevenly across the two report contracts [`scripts/pre-push-review.py`](../../scripts/pre-push-review.py) validates,
and falls nowhere at all on [`hooks/no-push-without-self-review.py`](../../hooks/no-push-without-self-review.py)'s own guard or on [`scripts/cursor-self-review-check.py`](../../scripts/cursor-self-review-check.py), the Cursor Cloud recovery gate that calls that same `parse_report`, neither of which runs a trailing-content check on either shape.
Those three are the whole consumer set as of 2026-09-04, derived rather than recalled: `grep -rln parse_report hooks scripts --include='*.py' | grep -v test`.
On that script's own four-section contract --- Summary Verdict, Critical Findings, Observations, Verification Steps --- it strips HTML comments and then scans whatever follows the last fingerprint.
What `_TRAILING_AFTER_FINGERPRINT` admits there is a status banner, an `=` rule, a disclosure footer, a stopping-point line, or a restated verdict.
`--- end of report ---` is none of those, so a sentinel is refused outright with "Reviewed-Commit fingerprint must be at the very end of the report".
A persona-contract report never reaches that scan.
`parse_review_verdict` routes it to `_parse_persona_verdict`, which runs no trailing-content check at all, so a sentinel there is tolerated rather than refused.
Measured 2026-09-03 through `parse_review_verdict` itself rather than against the regex in isolation, which is the substitution [`verify-the-right-artifact`](verify-the-right-artifact.md) rules out:
a persona report returned `(True, True, 'Clean (persona contract)')` payload-last, with a sentinel appended, and with the tail reordered alike, while the same sentinel on the local contract returned `(False, False, 'Reviewed-Commit fingerprint must be at the very end of the report.')`.
Every one of those reports carried the full sha, so they establish that the sentinel is accepted on the persona contract, not that it is unnecessary there.

That is refusal on one contract and tolerance on the other, and tolerance is not inertness.
Measured 2026-09-04 on the persona contract, over a report whose fingerprint was abbreviated to seven characters, whose tail was reordered so that fingerprint was the report's last line, and which carried an `agentId:` trailer glued to it:
without the sentinel `parse_review_verdict` returned a `Fingerprint SHA mismatch` refusal naming `b9dc14ba` against an expected sha beginning `b9dc14b0`, and with the sentinel sitting between the fingerprint and the trailer it returned `(True, True, 'Clean (persona contract)')`.
The same abbreviated, reordered, glued report, measured the same day against the pre-push guard's own `parse_report`, returned `('clean', 'b9dc14ba')` without the sentinel and `('clean', 'b9dc14b')` with the sentinel in that same position --- for the four-section report shape as well as the persona one, since that guard checks no trailing content under either.
`verify_review` then tests `c.startswith(reviewed_commit)`, so against a real `b9dc14b0...` commit the sentinel-free form refuses the push with the misparsed-sha message and the sentinel form passes it.
So the sentence above about the fingerprint's length ceasing to matter is right wherever no trailing-content check runs --- `pre-push-review.py`'s persona contract and the pre-push guard's own `parse_report` --- over a fingerprint that is both abbreviated and last.
What settled [#3050](https://github.com/Morrison-Lab/ai-config/issues/3050) against the sentinel is therefore not that it protects nothing.
It is that a conforming report never reaches the situation it protects: payload-last means the fingerprint is not the last line, and the mandated full sha stops `REVIEWED_COMMIT`'s capture at the boundary under either trailer shape.
What is left is the cost --- outright refusal on the four-section contract --- which a report gains nothing by taking on.

Two caveats.
The concatenation has been observed on Claude Code's `Agent` tool and nowhere else, so it is a claim about that harness on that date rather than about subagent dispatch generally.
And the **reordering** is what sits in tension with [`.claude/agents/adversarial-reviewer.md`](../../.claude/agents/adversarial-reviewer.md)'s own instruction to emit nothing after the JSON payload's closing `-->`.
The sentinel is not the source of that tension and does not add to it: a brief that puts the verdict and the fingerprint after the payload has already overridden the emit-nothing instruction, and the sentinel then joins a tail that exists either way.
The ordering the guard parsed successfully was that reordered one --- which is a statement about the guard, not an endorsement, since the same ordering fails this file's payload-last contract.
That decision is made, per #3050: a brief mandates the payload-last ordering, so a conforming report never puts the fingerprint last and the tension never arises in one.
The parser is what makes payload-last free rather than merely tidier --- `parse_report` blanks HTML comments before both of its regex searches, so a payload sitting last can neither supply nor displace the verdict LINE or the fingerprint.
Measured 2026-09-03 by running `parse_report` over a report whose Markdown fingerprint and payload `commit_sha` named different commits;
it returned the Markdown one.
That is a claim about those two searches and nothing wider.
The payload is read separately, from the raw text rather than the blanked copy, and it is authoritative: a payload listing any finding downgrades a clean verdict to `needs_work`.
Measured the same day --- a payload-last report whose Markdown line read `### Verdict: Ready for merge` and whose payload carried one finding parsed as `('needs_work', <sha>)`, and parsed as `('clean', <sha>)` once that findings array was emptied.
So a reviewer gains nothing by letting the two representations disagree, which is the failure the payload exists to catch.
The decision does not rest on how often the harness concatenates its trailer, so the re-measurement #3050 wanted first would not move it:
the full sha closes the truncation hazard under either trailer shape, and payload-last keeps the fingerprint off the report's last line however the trailer arrives.
It is adjacent to [#2483](https://github.com/Morrison-Lab/ai-config/issues/2483) and not the same item: that issue is about verdicts arriving via background task notifications going unregistered.

- **Do:** mandate the payload-last tail in every review brief you write --- verdict, then fingerprint, then payload, and nothing after it.
- **Do:** state the fingerprint as the **full 40-character** sha, which is what actually protects it.
- **Do:** instruct the reviewer to **derive its own fingerprint** with `git
  rev-parse HEAD` in its own worktree, and to confirm it resolves with `git
  rev-parse --verify --quiet <sha>^{commit}` before writing the
  `Reviewed-Commit:` line, rather than trusting the sha handed to it in the
  brief.
  This is a second, independent layer under the full-sha rule above, not a
  restatement of it: it catches an abbreviated sha the brief-writer sent by
  mistake (the reviewer's own `rev-parse` returns the correct full value
  regardless of what it was told), and it catches a reviewer that would
  otherwise transcribe an abbreviation's visible prefix and invent the rest
  to reach 40 characters --- a fabrication a length check alone cannot see,
  since the result is a well-formed 40-character hex string that simply does
  not exist.
  Every dispatch in one sweep briefed this way returned a correct
  fingerprint (Morrison-Lab/ai-config#3295, 2026-09-05); one dispatch briefed
  with an abbreviated sha and no derive instruction returned a fabricated
  tail whose first 8 characters matched the abbreviation it had been given
  and whose remaining 32 did not correspond to any real commit.
- **Do:** read a "verdict is for commit X, but this push would ship Y" refusal as possibly a *misparsed* fingerprint rather than only a stale one --- print what the guard captured before concluding.
- **Do:** fix the brief rather than keeping a sentinel you meet in the wild.
  It does protect an abbreviated fingerprint that is the report's last line, on every consumer that runs no trailing-content check on the shape it is handed --- `pre-push-review.py`'s persona contract and the pre-push guard's own `parse_report`.
  It no longer helps on [`scripts/cursor-self-review-check.py`](../../scripts/cursor-self-review-check.py), the Cursor Cloud recovery gate, which has refused a clean report without a full-sha payload since [ai-config#2343](https://github.com/Morrison-Lab/ai-config/issues/2343).
  Measured on that gate 2026-09-04, before that change, over the same abbreviated, reordered, glued report: without the sentinel it printed `REFUSE: fingerprint b9dc14ba does not match expected head b9dc14b0...` and exited 1, and with the sentinel sitting between the fingerprint and the trailer it printed `PASS: clean verdict at the expected head` and exited 0.
  The payload-last full-sha tail removes those situations instead of insuring against them.
- **Don't:** write a brief that puts the verdict and the fingerprint after the payload, or that asks for a trailing sentinel.
- **Don't:** reach for the sentinel as insurance --- a conforming report puts the payload last, so the fingerprint is never the last line, and the full sha closes the truncation hazard under either trailer shape.
  It is refused outright on [`pre-push-review.py`](../../scripts/pre-push-review.py)'s four-section contract, whose trailing-content check admits no such line and which runs only when an expected sha is supplied --- as that script's own `main()` always supplies one.
- **Don't:** read the full-sha rule as mechanically enforced.
  `REVIEWED_COMMIT` still accepts `[0-9a-fA-F]{7,40}`, and [`pre-push-review.py`](../../scripts/pre-push-review.py) still clears a seven-character prefix match, so an abbreviated fingerprint is caught by nothing but the reviewer following the brief.
- **Don't:** claim the suffix breaks a 40-character fingerprint;
  run `REVIEWED_COMMIT` over the line before asserting either way.
- **Don't:** abbreviate the sha in a review brief's template, which is the input that turns the suffix into a silently wrong parse.
- **Don't:** let a reviewer transcribe its `Reviewed-Commit:` from the sha
  the brief handed it.
  That is the anti-pattern paired with the derive-your-own-fingerprint
  bullet above, and it is the half a reader skimming only the `Don't`
  list would otherwise miss.
  Transcription looks identical to derivation in the finished report ---
  both produce a 40-character hex string in the right place --- so the
  brief is the only place the difference can be established.
- **Don't:** read the sentinel as part of the payload-last contract.
  It is a mitigation for the ordering that contract rules out, so a conforming report needs none.

**Confirmed again, 2026-09-10, with the persona's existing "read that sha
yourself" instruction already in place and still not enough on its own.**
A dispatch against an unpushed commit reported `Reviewed-Commit:
b7f1d0c62d3a83c98d0cc4d17ac8ea7dbfe1ff67`, matching the real commit
(`b7f1d0c3f459eb7ac75b4453470d3e5b8046c298`) in its first 7 characters and
disagreeing in the remaining 33.
The persona file already carried "Read that sha yourself rather than taking
it from the brief," which names the *source* to avoid but not the *method*
that avoids it --- it does not say to run `git rev-parse HEAD` specifically,
and it does not forbid extending a short sha it already has (from `git log
--oneline`, or from the hook's own error text) out to 40 characters.
The review's surrounding content was independently verified and sound,
which is what made the fabricated fingerprint easy to miss: nothing else in
the report read as unreliable.
The pre-push guard's prefix-tolerant compare still caught it, because the two
strings share only 7 characters and neither is a prefix of the other beyond
that point, so `verify_review`'s mismatch check fired as designed.
The in-session fix was to re-dispatch with the real full sha supplied and an
explicit "do NOT invent or pad any SHA; report only a SHA a command you ran
printed in full, and paste that command's output," which held for every
later round.
[`.claude/agents/adversarial-reviewer.md`](../../.claude/agents/adversarial-reviewer.md)
now carries that instruction directly, so a future dispatch does not depend
on the brief-writer remembering to add it.

- **Do:** read this as confirmation that "read the sha yourself" needs the
  method spelled out (`git rev-parse HEAD`, verified with `git rev-parse
  --verify --quiet <sha>^{commit}`) and an explicit padding ban, not as a
  reason to distrust the prefix-tolerant guard --- the guard worked.
- **Don't:** treat a reviewer's otherwise sound, well-evidenced findings as
  proof its fingerprint is real; the two are independent, and a fabricated
  identifier can sit inside an accurate report undetected until something
  else (here, the guard) compares it.

**A third occurrence, `Lacaedemon/sparta`, 2026-09-20 --- relayed from the
session's own report rather than independently reconstructed (see the
closing note below), and worth recording anyway because it repeats the
FIRST occurrence's exact input mechanism after the fix aimed at the SECOND
occurrence was already shipped.**
A reviewer briefed with `d4691095` reported `Reviewed-Commit:
d469109590de1c1f8b4a5b8e5b4a6b3f8a9e0d4f`.
The real commit is `d46910953d5ea64ee58a295dd56a6f2b1ac55d80` --- the two
strings agree on the first 8 characters and diverge for the remaining 32,
matching the #3295 split above exactly (that occurrence's own abbreviated
sha, with no derive instruction, produced a fabricated tail whose first 8
characters matched the abbreviation and whose remaining 32 did not
correspond to any real commit) and differing from the 2026-09-10 pair,
which shares 7 characters and diverges for 33.
So the input mechanism here is not new: a brief supplying only a short
prefix is exactly what produced the very first occurrence, in violation of
the "Don't abbreviate the sha in a review brief's template" bullet above.
What is new is that it recurred after the OTHER remedy --- instructing the
reviewer to derive its own fingerprint rather than trust the brief --- was
already added to the persona file in response to the second occurrence.
That fix addressed the reviewer's half of the contract and left the
brief-writer's half exactly where the first occurrence found it: a persona
told to derive its own fingerprint was evidently still willing to pad the
one it was handed rather than discard it and run `git rev-parse`.

- **Do:** treat a brief that abbreviates the sha as the first thing to fix,
  before asking why the reviewer fabricated --- the derive-your-own
  instruction is a second layer under the full-sha rule, not a replacement
  for it, and this occurrence shows the first layer failing on its own.
- **Don't:** read the persona-file fix from 2026-09-10 as closing this
  failure mode; a brief-writer that abbreviates the sha is a distinct
  recurring point of failure the persona file cannot reach.

**A fourth failure shape, same session and relayed the same way (see the
closing note below) rather than independently reconstructed, with no
fabrication in it: the reviewer resolved a ref that had already moved.**
A review resolved `origin/<branch>` for its fingerprint while the local
branch already carried two commits not yet reflected in that remote ref, and
reported a blocking finding that those two commits had already addressed.
This is not the sha-fabrication failure above --- the fingerprint the
reviewer reported was a real, correctly-transcribed commit, just not the one
the push was about to ship.
It is the `git rev-parse HEAD`-in-its-own-worktree instruction succeeding at
exactly the wrong scope: `HEAD` in a worktree that has not fetched is a
faithful answer to "what does this worktree currently point at," and a
faithful answer to the wrong question.
- **Do:** brief a reviewer to `git fetch` (or otherwise confirm its working
  copy is current) before resolving its own fingerprint, not only to derive
  the fingerprint from whatever ref is already checked out.
- **Don't:** treat "the reviewer read its own `rev-parse` output" as
  sufficient; a correctly-derived fingerprint for a stale ref reports a real
  sha and a wrong verdict.
- **Don't:** read a stale-ref finding as evidence the guard's sha-comparison
  failed --- it did its job (the reported commit does not match what the
  push ships); the miss is upstream, in what the reviewer resolved before it
  ever wrote the fingerprint line.

(Both measured on `Lacaedemon/sparta`, 2026-09-20, during a session driving
several open PRs; the exact review transcripts were not preserved, so the
narrative above is relayed from the session's own report rather than
re-derived from a saved artifact.
The real commit's identity is independently confirmed here: `git rev-parse
d4691095` on that repository returns
`d46910953d5ea64ee58a295dd56a6f2b1ac55d80`.)

## Structured review data (JSON payload)

Every reviewer emits two representations of one verdict: the human-readable Markdown report, then a machine-readable JSON payload in a trailing HTML comment.

**"Every reviewer" means every review you post, not only one a dispatched persona wrote.**
The paragraphs around this section are mostly about a review dispatched to the [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md) persona before a push,
so the requirement reads as that persona's rather than as a rule about reviews.
It binds every review you post or produce: a forge comment, a local report, a review composed in-transcript.
The one you are likeliest to write without a payload is the review nobody dispatched and no push follows --- a review-only request on somebody else's PR --- since neither the persona nor the pre-push guard is in play there.

Nothing goes red when a review is posted without the payload.
The refusal comes at the merge check:
`check-pr-fully-clean.py` does not count an agent's clean review that has no payload,
either toward the review a merge needs or as the self-review that a quota waiver needs
([ai-config#4402](https://github.com/Morrison-Lab/ai-config/issues/4402)).
A blocking review still blocks without one.
A person's own review, a formal GitHub approval and a Copilot review need no payload.
A missing payload also loses the per-finding records, which no prose pattern recovers.
The near-miss is a thorough report --- findings reproduced, locations cited, the disclosure marker appended --- where every standard a human reader can see is met and the machine-readable half is the one absent.

The Markdown half owes a verdict line the consumers' own patterns match, and the forms are not interchangeable.
Measured 2026-09-02 against the three consumers, on `Ready for merge`:

| form | `check-pr-fully-clean.py` | `parse_report` | `enforce-mwc-review-gate.py` |
| --- | --- | --- | --- |
| `Verdict: <phrase>` | reads | reads | **no verdict** |
| `### Verdict` then `**<phrase>**` | reads | reads | reads |
| `### Verdict: <phrase>` | reads | reads | reads |

So write `### Verdict: Ready for merge` or `### Verdict: Needs more work` --- or place the phrase under the heading on its own line (ai-config#4371) --- both of which all three consumers read.
The phrase matters as much as the form: the pre-push guard accepts `Ready for merge`, `Clean`, `Needs more work`, `Needs work`, and `NOT_CLEAN` (ai-config#3991, ai-config#4371), while `check-pr-fully-clean.py` also accepts `Approved` and `Ready`.

- **Do:** append the payload to any review you post or produce, including one nobody dispatched and one no push follows.
- **Don't:** read this section as binding the persona alone --- the persona is where it is already implemented, not where it applies.
- **Don't:** treat a thorough, well-cited, correctly-disclosed report as complete without it;
  that combination is exactly what the omission looks like from the inside.

```html
Reviewed-Commit: <sha>

<!-- review-data:
{
  "schema_version": "1.0",
  "reviewer": "<agent/bot name>",
  "commit_sha": "<full sha>",
  "verdict": "CLEAN",
  "findings": []
}
-->
```

For a not-clean verdict, set `"verdict": "NOT_CLEAN"` and give `"findings"` one object per finding, each with the four keys `file`, `line`, `category`, and `message`.
State those keys in any brief you write, rather than only asking for "finding objects" --- a reviewer that guesses the key names produces `structured finding in unknown: ` as the reported blocking reason.

Name the target repository's schema version in that same brief when it differs from the template above, and its required fields with it --- a version string alone still leaves the reviewer emitting a payload that does not conform to the target's contract, which nothing there validates and so nothing there catches.
A review you compose yourself has no brief to carry that, so read the target's own reviewer prompt before copying the template: `Morrison-Lab/gha`'s asks for `1.1` and two fields this template does not have.
Nothing here reads `schema_version`, and this corpus emits `1.0` --- in that template, in both `adversarial-reviewer` persona files, and in `pre-push-review.py` --- while `Morrison-Lab/gha`'s reviewer prompt requires `1.1` with `detailed_assessment` and `holistic_assessment` fields (measured 2026-09-02, [ai-config#3006](https://github.com/Morrison-Lab/ai-config/issues/3006)).
A reviewer left to copy the template emits `1.0` into a repository asking for `1.1`.

Three rules govern how the payload is read, and each exists because its absence inverted a verdict:

- **The payload must be last, and the last one wins.**
  Last among `review-data` blocks, that is --- [`disclose-agent-authorship`](disclose-agent-authorship.md) still ends a posted comment with its marker, and the two do not conflict: `extract_structured_review` reads a payload the marker follows (verified 2026-09-02), and [`pre-push-review.py`](../../scripts/pre-push-review.py) already emits the report in that order.
  The authoritative payload follows the verdict and the `Reviewed-Commit` fingerprint.
  A reviewer who quotes the template above (it hardcodes `"verdict": "CLEAN"`) before writing its own would otherwise publish a `NOT_CLEAN` review that scored clean.
- **A payload inside a code region does not count.**
  Fences, inline code spans, and indented blocks are all excluded, so a comment that merely mentions the format is not a review of anything.
  This is the same rule `check-pr-fully-clean.py` already applies to quoted *finding* vocabulary (ai-config#2449), applied to a *verdict*.
- **Findings block regardless of the stated verdict.**
  A payload that enumerates findings and then labels itself `CLEAN` is contradicting itself, and the safe reading of a contradiction is the blocking one.

All three consumers read the payload through one extractor, [`scripts/lib/review_payload.py`](../../scripts/lib/review_payload.py): [`scripts/check-pr-fully-clean.py`](../../scripts/check-pr-fully-clean.py) for a comment posted to a PR, [`scripts/pre-push-review.py`](../../scripts/pre-push-review.py) for a report produced locally, and [`hooks/no-push-without-self-review.py`](../../hooks/no-push-without-self-review.py) for the pre-push guard.
They score the same artifact, so they must agree, and one extractor keeps them in agreement: a report whose payload says `NOT_CLEAN` or lists findings scores blocking across all three.
Markdown parsing remains the fallback when no payload is present.
