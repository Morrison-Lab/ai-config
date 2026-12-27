Continuation of [`fully-clean.md`](fully-clean.md)'s criterion 2: the several
distinct ways a review job's check color, or the presence and content of a
posted comment, can diverge from whether a genuine, complete, correct verdict
actually exists on the PR, as a numbered series of cases.
Split out per ai-config#1236, once this material pushed the parent
file past the size gate; moved verbatim, so an "above" or "below" inside this
file still means what it said before the split, except where noted.

Worked-example case records for the rules below live in
[`fully-clean.cases.md`](fully-clean.cases.md), moved out of the auto-loaded
context, same as `fully-clean.md`'s own.

**A review job's pass/fail conclusion can diverge from whether a genuine clean verdict was actually posted --- check both directions, not just the check's color.** The familiar direction: a green review job that posted only a stub with no verdict (a stalled/crashed review run) is NOT a clean verdict --- re-trigger and read the actual comment before trusting green.
The inverse, easy to miss: a review job reporting FAILURE can still have posted a complete, genuine "Ready for merge" verdict with real findings-review content --- some guard scripts that gate the job's own pass/fail on detecting a verdict string can misfire and report failure even though a full review ran and passed.
Read the posted comment body, not just the check conclusion, before concluding a PR is or isn't clean.
If the check is a **required** check and you've independently confirmed the posted content is genuinely clean, that is still not authorization to merge past it yourself --- a required check failing is exactly the "stop and ask" case even under a merge-when-confident grant (see `mwc`'s scope note); report the evidence and let the human decide whether to override, fix the guard script, or relax branch protection.
A typed merge line does not get past a required check: the forge refuses the merge while the check is red (lds#4251, lds#4253, lds#4255, 2026-12-23).
Before offering a merge line over a red check, read `gh api repos/{owner}/{repo}/rules/branches/<branch>`, and when the check is required, say the line takes effect only after the check passes.
That endpoint lists rulesets only, so also read `gh api repos/{owner}/{repo}/branches/<branch>/protection/required_status_checks` for classic branch protection.

**That inverse has a second mechanism, and under this one the guard is not
misfiring at all.**
The sparta case above is a guard that reads the transcript for a verdict and
gets the answer wrong, so the red is a defect, and finding the defect explains
everything.
A guard can also fail a run **before** it ever asks about a verdict, and then
nothing is malfunctioning.

`Morrison-Lab/gha`'s review guard is built that way, in both shipped versions.
It reads the run's result object and, on `is_error == "true"`, prints
`Claude review ended in an error state` and exits 1, with a single carve-out
for the quota case (`total_cost` 0 at `num_turns` 1).
That carve-out's condition is necessary for a quota stop and not sufficient for
one, since an expired credential dies at the same point and produces the same
numbers --- so read it as "this run did no billable work", never as "quota".
At `@v1` the step is inline in `claude-code-review.yml` and contains no verdict
test whatsoever.
At `@v2` the logic moved into `check-review-execution.sh`, which does scan for
a verdict, but every line of that scan sits below the `is_error` branch, on the
`is_error: false` path.
So an errored run is failed without either version asking whether a review was
posted, and the version that ran is not the variable.

The claim the guard makes is therefore true, and narrower than it looks: the
run ended in an error state.
The false step is the reader's.
A review reaches the PR through tool calls **as it works**, so its comment can
be complete minutes before the run's own result object reports a failure.
Read `is_error` as a fact about how a run **ended**, never about what it
**accomplished**.

That is what lets this survive a long investigation rather than a careless one.
Every reading of the run data is correct, and the natural check against the
case above, whether the guard misfired, comes back **no**, which reads as
confirmation that the red can be trusted.
Nothing in the run's conclusion, result object, or step list differs between
"the reviewer produced nothing" and "the reviewer produced a full verdict and
then errored", because the verdict is an artifact on the PR rather than a field
of the run.
Be precise about how far that goes: at `@v2` the execution output does carry
the posted text, so the fact is present in the run and merely unreachable ---
the guard exits above the scan that would read it --- while at `@v1` there is
no such scan to reach.
Gated by control flow rather than absent, and on neither version does any path
the guard takes evaluate it.

So read the guard's own failure branch once, and let it tell you what its red
is worth.
A branch that exits before evaluating the artifact yields a red carrying no
information about that artifact, which is the mirror of the benchmark-check
case this file records, whose green carries none about its content.
Two timestamps then localize it exactly, per
[`algorithmatize-checks`](algorithmatize-checks.md): bracket the verdict
comment's `created_at` inside the **review** step's own `started_at` and
`completed_at`.
A comment written while that step was running is a comment that run produced.
Comparing it against the guard step's `started_at` instead does not
discriminate, since the guard always runs after the review step in the same
job, so a stale comment from any earlier round clears that bar just as easily.

**That field reads `created_at` deliberately, and it used to read
`updated_at`, which is wrong in the one direction the bracket exists to
catch.**
Correcting it visibly rather than silently, since a reader who applied the
older wording got a false negative and has no other way to learn that.

The reusable workflow ends each review with a step named
`Collapse previous Claude review comments`, and its own source says the run
that wins the per-PR concurrency race must fold the earlier pushes' review
comments "or they linger".
So every round after the first **minimizes** every earlier round's verdict
comment, and `updated_at` advances to whenever the newest round finished.
Only the newest comment on a PR still satisfies a bracket keyed on it.
Every earlier one reports `updated_at` outside its own producing run and
reads as though no run produced it.

The mechanism is worth stating precisely, because it makes the warning
sharper rather than weaker.
That step's only mutation is the GraphQL `minimizeComment` mutation with
`classifier: OUTDATED`, which marks a comment collapsed and outdated.
It issues no REST `PATCH` and rewrites no text, so **nothing about the
comment's content changes at all** and `updated_at` still moves.
A reader who expected the timestamp to track edits has no surviving reason
to trust it: it advances on a bookkeeping action that leaves the body byte
for byte identical.
`created_at` is the only field the fold cannot touch.

Nothing in the comment's text reveals the fold, which follows from the
mutation rather than being a separate mercy.
It adds no `<details>` wrapper and no supersession note: measured on the
comment below, a `grep -cE '<details|<summary'` over the folded body returns
`0`.
Confirm the same from the API rather than from the rendered page, since
GraphQL exposes both halves of the claim on one object and REST exposes
neither.

The same drift defeats the cheaper check a reader reaches for first, comparing
a verdict comment's timestamp against a commit's.
An `updated_at` later than a push is **not** evidence the review saw that
push, because the fold that advanced it can postdate the push by any amount.

```bash
NODE=$(gh api repos/Morrison-Lab/ai-config/issues/comments/5227428537 \
  --jq '.node_id')
gh api graphql -f id="$NODE" -f query='query($id: ID!) {
  node(id: $id) { ... on IssueComment {
    isMinimized minimizedReason lastEditedAt createdAt updatedAt } } }'
gh api repos/Morrison-Lab/ai-config/actions/runs/31270501058/jobs \
  --jq '.jobs[] | select(.name == "review / claude-review")
        | {started_at, completed_at}'
```

Measured on `Morrison-Lab/ai-config#1299`, 2026-08-08.
Round 2's verdict comment reports `created_at 18:08:08Z` and
`updated_at 18:26:27Z`, against a producing job that ran `17:52:49Z` to
`18:08:14Z`.
`created_at` falls inside that window and matches the run's own
`Post review comment` step (`18:08:08Z` to `18:08:09Z`) exactly.
`updated_at` falls 18 minutes past the job's end, inside the round 3 run
(`31271746935`, `18:21:56Z` to `18:26:38Z`), two seconds after round 3 posted
its own verdict at `18:26:25Z`.
The two commits round 2 never saw, `a60d967f` and `d426bf83`, landed at
`18:10:48Z` and `18:11:44Z`, so they fall after that `created_at` and before
that `updated_at`: the two fields answer the did-it-see-this-push question
oppositely, and only `created_at` answers it correctly.
That same comment reports `isMinimized true`, `minimizedReason outdated`, and
`lastEditedAt null`, so its body was never edited at any point while
`updated_at` moved 18 minutes.
[`memories/claude-bot-workflows.md`](../../memories/claude-bot-workflows.md)'s
permissions-argument bullet cited the same pair as evidence and was narrowed
to `created_at` in the same change.

The step's source is `Morrison-Lab/gha`'s
`.github/workflows/claude-code-review.yml` at `origin/main`, where
`Collapse previous Claude review comments` begins on line 914 and its only
mutation is the `minimizeComment` call on line 941.
The one `PATCH` in that file, on line 975, belongs to a different step,
`Explain and fold tracking comment when canceled` on line 954, which runs only
`if: cancelled()` and prepends a warning to the **current** run's own tracking
comment.
It never touches an earlier round's verdict, so it is not the mechanism behind
the drift measured above.

- **Do:** read the PR's own comments before accepting that a failed review run
  produced no verdict.
- **Do:** read a guard's failure branch to learn whether its red is evidence
  about the artifact at all, rather than keeping "go look" as a habit to
  remember.
- **Do:** bracket a verdict comment's `created_at`, never its `updated_at`,
  inside the producing review step's window.
- **Do:** read an older review comment that renders as collapsed or outdated as
  expected housekeeping, rather than as a tampered or refreshed verdict.
- **Don't:** read a moved `updated_at` as evidence that anything in the comment
  changed; `minimizeComment` moves it while editing nothing.
- **Don't:** infer that a run produced nothing from a true report that it ended
  in an error.
- **Don't:** treat "the guard did not misfire" as establishing that its red is
  informative.
- **Don't:** compare a comment's `updated_at` against a push time to decide
  whether the review saw that push.
- **Don't:** conclude from an out-of-window `updated_at` that no run produced a
  comment; on any PR that reached a second round, that is true of every earlier
  comment.

**A third case, distinct from either misfire above: some checks are designed to NEVER fail regardless of their own posted content, so their green color carries zero signal at all.** A CI-runner-relative benchmark check that gates a soft threshold (e.g. "regressed beyond 20% vs. baseline") may deliberately report success/pass at the GitHub-check level even when it posts a `:warning:` regression comment, precisely because the project has decided that threshold is "a human call, not an auto-block" rather than a hard gate. `gh pr checks` (or the equivalent status API) showing this check as PASS is consequently not evidence there is nothing to look at --- it only means the check ran, not that its content was clean. Read the check's own posted comment body every time, the same discipline the review-job case above already demands, but don't expect the check's pass/fail conclusion to ever flip for this class of check even on a real, large regression.

**The third case has a variant whose green is not even about its own content: a check that reports only that a DISPATCH succeeded.**
The benchmark case above is a check that ran the work and declined to gate on what it found, so reading its posted comment recovers the signal.
A dispatcher runs no review at all.
It selects a reviewer and fires a second workflow, and its green says that call returned 200 --- whether the review then starts, fails, or posts a verdict is recorded in a different run, which by construction cannot colour this check.

That makes it worse than the benchmark case on the one axis that matters for a reader.
There the content is on the PR and merely ungated; here there is no content to read, and the check's own name usually says "review", so a status sweep that reports it green is reporting the truth about a step nobody cares about.
The absence is also the ordinary steady state rather than an anomaly, per [`pr-on-claim`](pr-on-claim.md)'s dispatch-only section --- so nothing about a green dispatcher and an empty comment list looks wrong.

The tell is in the workflow rather than in the check: a job whose last step is `gh workflow run` or an `actions_run_trigger` call has told you its conclusion is about the trigger.
Trace the dispatched run and read its verdict, per [`memories/claude-bot-workflows.md`](../../memories/claude-bot-workflows.md)'s "trace the whole dispatch chain" bullet, and take the verdict from the comment rather than from either check.

- **Do:** read a check's own workflow to see whether its final act is dispatching something else, before treating its green as a review result.
- **Don't:** count a green dispatcher toward criterion 2 --- it establishes that a reviewer was asked, which is the state [`pr-on-claim`](pr-on-claim.md) already says never discharges the review.

(`ucdavis/bcs`, 2026-08-13: `ai-review / select-and-review` read green on two PRs while the gemini run it had dispatched failed and no verdict existed on either.
Filed upstream as `ucdavis/bcs#619` and `#620`.)

**Second occurrence of this class, and a harder one: the dispatcher can itself report `skipped`, so even the trace-the-workflow discriminator above has nothing to follow into.**
The case above assumes the dispatcher ran and fired something, so tracing its workflow finds the run it fired.
A dispatcher gated by its own `if:` --- a trusted-sender check, a self-edit guard, a fork or draft exclusion --- can decide not to fire at all, and then it reports `skipped` rather than `success`, with no downstream run for anything to trace into.
That makes the review's own terminal checks --- `review / claude-review`, `require-review`, `require-clean-verdict`, or whatever names criterion 2's gate on a given repo --- not merely uninformative, they are **absent from the check-runs population entirely**, on a head where every check that did run is green.
`gh pr checks`, or any status sweep asking only "is anything red", reads that exactly like an ordinary benign skip.

That is a stronger version of the near-miss [`fully-clean.md`](fully-clean.md) names for an empty `check_runs` payload: there the whole population is empty, so the instrument refuses to score it.
Here the population is real, complete, and fully green, and the one member that would have said "reviewed" is simply not in it.
A question of the shape "are any checks failing" cannot see the difference, because absence and success answer it identically --- so the population itself, by name, is the only thing that discriminates them.

- **Do:** derive criterion 2 from the terminal review-gate checks' presence in the check-runs population, by name, on the exact head SHA --- not from the absence of red among whatever checks happen to be there.
- **Don't:** read a fully-green rollup as satisfying criterion 2 without confirming the review check is a *member* of it;
  a skipped dispatcher and a passed review both leave nothing red to notice.

(Second occurrence, `ucdavis/bcs`, 2026-09-03, and the measurement carries a time because the state did not survive being found.
Two populations, kept apart here because conflating them is how an earlier draft of this entry miscounted.
On the branch: zero `claude-code-review.yml` workflow runs, and two `ai-code-review.yml` runs, both `event: pull_request` and both `conclusion: skipped`.
On PR #891's head `e49d47a1d828a108a0aa01bdda7274b0ab5a05c5`: 31 check runs, and none of them `review / claude-review`, `require-review` or `require-clean-verdict`.
Three of those 31 concluded something other than `success` --- `ai-review` and `redaction-gate`, the skipped jobs of the dispatcher named above, and a `copilot-pull-request-reviewer` run that concluded `cancelled`.
None concluded `failure`, which is the point: a sweep asking whether anything is red gets "no" from a head that no reviewer had read.
The repair was to dispatch `ai-code-review.yml` by hand at 06:42:42 UTC, run `33724497297`, which reaches the review because `redaction-gate`'s own `if:` admits `workflow_dispatch` alongside a non-draft `pull_request`.
It then selected and fired `claude-code-review.yml`, and that run produced the three missing checks, all of them clean by 06:46:20 UTC.
Note which workflow was dispatched by hand: the dispatcher, not the review workflow beneath it, which was bot-triggered as a consequence.
An earlier draft of this very paragraph named the wrong one, in an entry whose whole subject is telling a dispatcher apart from what it dispatches.
So a reader who queries the PR today finds those three checks green where this entry says none existed, which is the repair rather than a refutation.
Filed upstream as `ucdavis/bcs#897` at 06:43:14 UTC, half a minute after the dispatch rather than before it.)

**A fourth case: a review job can post a syntactically valid, confidently stated verdict that is nonetheless invalid because it rests on a hallucinated premise about the PR's own state --- not a stub (no verdict) and not a misfire (guard-script/check-conclusion mismatch), but a fabricated fact baked into an otherwise well-formed review.** A reviewer that infers PR state from a commit message rather than querying the PR's actual `state`/`merged` API fields can mistake a routine `Merge remote-tracking branch 'origin/main' into <PR-branch>` commit --- pushed to resolve a sync conflict on the still-open PR branch itself --- for evidence the *PR* was merged into `main`, and confidently report "PR is closed, no action taken" while never actually reviewing the diff. This reads exactly like a legitimate all-clear (a `### Verdict` section is present, the job reports success), so the stub-detection guards described in CLAUDE.md's "Do the review yourself when the @claude workflow doesn't produce a verdict" section don't catch it. Sanity-check any surprising verdict --- especially "nothing to review" or "already merged/closed" --- against the PR's real API state before trusting it, and re-trigger for a genuine review rather than accepting a verdict-shaped comment built on a false premise.

**The fourth case has a variant that hides better, because the false premise is not about the PR at all --- it is about which commits the round was reviewing.**
Sanity-checking a *surprising* verdict is the fourth case's remedy, and it cannot fire here: this verdict is the least surprising thing on the page, a clean re-approval of a round that changed almost nothing.

The false premise lives in the incremental section --- "What changed since the last review", or whatever the reviewer calls it.
Whatever produces that section, the range it names is a **claim** rather than a derivation you can check --- why the claim went wrong is not established, and this incident says nothing about the reviewer's internals.
A wrong one licenses a **shortened** round --- shortened in what it accounts for, which is all you can observe: naming one commit where the range holds two, quoting a `git diff --stat` that omits a source file, and concluding "no substantive logic changes" before returning Ready for merge.
The one behaviour change in the round is then unaccounted for, under a verdict that correctly names the current head.

No check in this repository catches it as of 2026-08-28 --- the range comparison below does, which is why it has to be run by hand.
[`fully-clean.md`](fully-clean.md)'s whole family of SHA checks is satisfied --- the verdict is dated, clean, and stamped with the head it reviewed --- and `scripts/check-pr-fully-clean.py` reported the PR fully clean, correctly by its own rules as of 2026-08-28.
The defect is in the verdict's account of *what it read*, which no SHA test can reach.
The section that exists to spare a re-review from re-reading everything is exactly the section whose error costs the most.

The check is mechanical and takes one command, so run it rather than judging:

```bash
git log --oneline <reviewed-in-previous-round>..<head>
git diff --stat <reviewed-in-previous-round> <head>
```

Compare that against the commits and files the review says it looked at.
A disagreement proves the account is wrong;
it does not establish what the reviewer read, since a summary can omit a file it inspected.
What it costs you is the ability to tell --- coverage becomes unproven rather than demonstrably short --- and an unproven range is not one to accept a clean verdict on.

- **Do:** derive the incremental range yourself and compare it against the review's own account, on every round after the first.
- **Do:** re-dispatch when they disagree, and say on the PR which commits the review did not account for.
- **Do:** send the unaccounted-for range to a *different* reviewer rather than re-running the one that shortened the round --- on 2026-08-28 a re-run against the unchanged head restated the same account and deferred to it, while a cross-vendor pass at that head returned the findings.
  [`self-review-fallback`](self-review-fallback.md)'s cross-vendor section is the standing rule;
  this is one more situation that calls for it.
- **Don't:** push a commit so the next round has a range it will accept --- that changes what gets reviewed instead of getting the unaccounted-for range reviewed.
- **Don't:** read a clean re-approval as covering the round --- an incremental round's coverage is bounded by the range it accounted for.
- **Don't:** reach for the fourth case's surprise test here.
  This verdict is unsurprising by construction, which is why it needs a mechanical check instead.

(Measured 2026-08-28 on [d-morrison/altdoc#125](https://github.com/d-morrison/altdoc/pull/125): the round named `118c22d9` as the only commit since `453a3252`, where `git log --oneline 453a325..118c22d` returns two and `git diff --stat` names `R/rd_source_files.R` alongside the test file the review quoted.
The unreviewed commit loosened two regexes in a parser.
Reported to the workflow's own repo as [Morrison-Lab/gha#709](https://github.com/Morrison-Lab/gha/issues/709), which weighs deriving the range in `gather-context` against treating a "nothing substantive changed" claim as requiring the full review anyway.)

**A fifth case, and the one that decides what "reachable" means in criterion 2 of [`fully-clean.md`](fully-clean.md): an external reviewer can decline to review at all, posting a refusal in the shape of a review.**
Unlike the four cases above --- all of which are a review that ran and produced something misleading --- this is a reviewer that never ran, and says so in a `COMMENTED` review whose whole body is the refusal (e.g. Copilot's *"unable to review this pull request because the user who requested the review has reached their quota limit"*).
Three consequences for driving a PR to fully clean:

- **A refusing reviewer is not "reachable,"** so criterion 2's external-verdict requirement falls to whichever external reviewer *is* working.
  Don't stall a PR waiting for a reviewer that is refusing --- but don't quietly downgrade to self-review either while another external reviewer is answering normally.
- **Reviewers fail independently.**
  One can be quota-dead while another reviews the same head normally, so check each one rather than generalizing from the first refusal.
- **Keep re-requesting each round anyway, except Copilot, which reviews a PR once** (Ezra's card, 2026-12-23, "Once per PR", [ai-config#3033](https://github.com/Morrison-Lab/ai-config/issues/3033)).
  A quota resets on its own schedule, so a reviewer that refused a few pushes ago can come back mid-session --- which is exactly what criterion 2's "re-check availability right before declaring clean" is for.
  Say so explicitly when reporting a PR ready: name which reviewer's verdict the clean call rests on, and which one never weighed in at this head.

The mechanics of detecting a refusal (it arrives as a posted review, not an API error, so the request call's success proves nothing) are in [`memories/copilot-reviews.md`](../../memories/copilot-reviews.md).

**The same reviewer has a third state, and it is worse for a reader than the refusal: the check goes green and no review is posted at all.**
A refusal at least leaves a record.
It costs a review and says so, in a comment anyone scanning the thread will see.
The silent state costs the same review and says nothing.
The check surface reports it in neither direction, and it fails two different
ways rather than one.
An earlier revision of this section said something stronger: that on the PRs
below the reviewer contributed **no check run at all**, and that the check
surface is therefore silent about it *by construction*.
That is too strong, and both observations are worth keeping with their dates
rather than replacing one with the other.

- **2026-07-31/08-01, on #1005 and #1008.**
  The check rollup carried no Copilot-attributable context.
  Re-measured 2026-08-03, `gh pr checks` still returns 0 such contexts for
  either PR, while `commits/<sha>/check-runs` returns exactly one for each ---
  a `copilot-pull-request-reviewer` run with `conclusion: success`.
  So the original measurement reproduces on the surface it was taken from, and
  is false on the other one.
- **2026-08-02, on #1056.**
  The reviewer contributed a check run that `gh pr checks` again did not list,
  caught this time while it was still `in_progress`.

Do not read that pair as the behaviour having changed.
Two dates cannot establish a change, and no change is needed to explain the
original record: the two surfaces disagreed with each other on the *same* PRs
on the *same* day, so reading the rollup accounts for it entirely.
Treat the check surface as unreliable about this reviewer in both directions.
The `gh pr checks` rollup can omit a check run that exists, per criterion 1
in [`fully-clean.md`](fully-clean.md), and the run itself can be green with
no review behind it.

That second mode is the sharper one, and it is the newly evidenced one.
On #1008 `copilot-pull-request-reviewer` completed `success` while Copilot
posted no review on that PR at all.
On #1056 it completed `success` at head `cbf39b64`, while both of its actual
reviews sit at earlier commits, `252d8fb5` and `1e17d166`.
A green Copilot check therefore attests that the app ran, never that it
reviewed the current head --- which is exactly the inference a reader scanning
checks will draw from it.

Note which remedy already in [`fully-clean.md`](fully-clean.md) the silent
state defeats.
The "no verdict is its own state" bullet in criterion 2's four-surfaces list covers a job that posts nothing, and the instrument it prescribes is to read the job's own outcome rather than infer from the absence of comments.
That works there because the job **failed**.
Here it succeeded, so the outcome reads `success` and points away from the gap the bullet exists to expose.

What decides it is the review list filtered by the reviewer's own login, never the check run.
**Mind which surface you filter on, because the field name and the value both differ**, and getting either wrong returns zero hits and reads as "this reviewer did not review":

| surface | field | value |
|---|---|---|
| REST `pulls/<N>/reviews`, and `pull_request_read` `get_reviews` | `user.login` | `copilot-pull-request-reviewer[bot]` |
| `gh pr view <N> --json reviews` | `author.login` | `copilot-pull-request-reviewer` (no `[bot]`) |
| REST `pulls/<N>/comments` (inline review comments) | `user.login` | `Copilot` |

Measured on `Morrison-Lab/ai-config#1005`, which carries a real Copilot review.
So a reader who takes the field name from one surface and the value from the other reproduces the exact false negative this section warns about.
A green check answers whether the app ran.
Only the review list answers whether it reviewed.
Read past the first page before concluding an entry is absent, since a busy PR can carry more reviews than one page returns.

The two failure modes above strengthen that instruction rather than
complicating it, because they land on the same remedy from opposite sides.
A check run the **rollup** omits leaves a reader of that rollup nothing to
read, and the run it does surface answers a narrower question than the one
being asked.
Note that the first of those is a gap in the rollup, never in the check run:
the run exists, and criterion 1's endpoint returns it.
Either way no amount of care reading checks recovers whether the reviewer
reviewed.
Read the reviews.

- **Do:** confirm each external reviewer by an entry in `get_reviews`, not by the conclusion of its check run.
- **Do:** read the `commit_id` on the review you find, since a green check at the current head is compatible with every review sitting at an earlier commit.
- **Do:** name a silent reviewer in the ready-for-merge report, exactly as the bullets above ask for a refusing one.
- **Don't:** read a green reviewer check as a verdict --- it survives a refusal, it survives silence, and it survives having last reviewed three commits ago.
- **Don't:** read an absent Copilot context in `gh pr checks` as evidence that no such check run exists.
  That rollup omits it, per criterion 1 in [`fully-clean.md`](fully-clean.md).
- **Don't:** reach for the job-outcome remedy above here.
  It is scoped to a job that failed, and this one succeeded.

**A human reviewer's comments can be live on the PR and invisible to every enumeration keyed on a submitted review, because the review was never submitted.**
The block above is about filtering a surface wrongly.
This is a review that is genuinely there and genuinely not *submitted*: GitHub's
review states are `PENDING`, `COMMENTED`, `APPROVED`, `CHANGES_REQUESTED` and
`DISMISSED`, and a `PENDING` review is the draft a reviewer accumulates while
clicking "Start a review" on each comment.

Measured on `UCD-SERG/serocalculator#685`, 2026-09-08.
`pull_request_read` `get_reviews` returned exactly one entry:
`state: PENDING`, the author's own login, a `commit_id` matching the head ---
and **no `body` field and no `submitted_at` field at all**.
`get_review_comments` on the same PR at the same moment returned two threads
carrying two substantive findings, created an hour and a half earlier.
So the two surfaces disagree, and each is telling the truth about a different
question: no review has been submitted, and two review comments exist.

Two consequences, and the second is the one that changes what you do next.

**Every filter this corpus recommends drops it.**
`CLAUDE.md`'s own queries select on `.state == "CHANGES_REQUESTED"`, or take
the first non-empty line of `.body`, or match a body marker --- and a `PENDING`
review has no body and a state none of those name.
It is the same false negative the block above describes, reached without
getting any field name wrong.

**Visibility depends on whose token is reading.**
A `PENDING` review is a draft, visible only to its author.
An agent session running under the repository owner's own credentials therefore
sees that owner's unsubmitted drafts, which nobody else can see --- so "the
maintainer left me two comments" and "there are two comments on this PR" are
different claims, and only the first is true.
Say so when replying, since the reviewer may simply have forgotten to hit
"Submit review"; the comments stay invisible to every other collaborator until
they do.

Do not read a draft as a reason to wait.
The feedback is specific and it is addressed to you; act on it, and reply
where the whole thread can see the reply rather than into an unpublished
comment thread.

- **Do:** query `get_review_comments` separately from `get_reviews`, and treat
  a disagreement between them as information rather than as one of them being
  wrong.
- **Do:** name the review's `PENDING` state when you reply, so the reviewer
  learns their comments are still a draft.
- **Do:** answer a pending comment in a top-level PR comment, which every
  collaborator can read.
- **Don't:** report a count of review surfaces from any query that filters on
  a submitted state, a body, or a body marker.
- **Don't:** treat a `PENDING` review as not-yet-feedback and wait for it to
  be submitted.

**A clean verdict from the counting reviewer does not mean every reviewer's backlog is addressed --- sweep the other reviewer's earlier findings before declaring clean.**
The cases above are about a reviewer that refuses, goes silent, or last reviewed an earlier commit.
This is the inverse blind spot: a *second* reviewer that reviewed real, current code several rounds ago, raised findings, and has been silent since --- so its findings sit at a stale head, and the counting reviewer (the one whose verdict gates the merge) never inherited them.
When that counting reviewer returns a clean verdict, the natural reading is "the PR is clean", and the other reviewer's earlier, still-open findings evaporate unexamined.

They are easy to under-weight for two compounding reasons.
They are attached to a superseded commit, so they read as history.
And they often arrive as *suppressed* / low-confidence findings in the review body's collapsed `<details>` block (per criterion 2's four-surfaces list), which reads as "the reviewer itself wasn't sure".
Those are body text rather than comment objects, so `pulls/N/comments` and a review-thread query both return nothing over them --- read the body.
Neither makes a finding false.
A finding about a line the later commits never touched is still live at the current head, whatever commit it was filed against.

So before declaring clean on one reviewer's verdict, re-read the *other* reviewer's most substantive prior review and check each of its findings against the current code, exactly as you would a fresh one --- verify, then Address, Rebut, or Defer.
A clean verdict answers "did the reviewer who spoke find anything"; it does not answer "did the reviewer who went quiet leave anything real behind".
That disagreement also vetoes merge, including under `mwc`.
ARD every item from every review, then request fresh reviews.
A later all-clear from a different reviewer does not supersede a standing
not-clean (ai-config#2274).

- **Do:** sweep a silent-since-earlier reviewer's prior findings against the current head before reporting clean, treating a stale-head or suppressed finding as live until checked.
- **Do:** ARD the union of findings, then request a fresh round, when reviews disagree.
- **Don't:** read one reviewer's clean verdict as evidence that a different reviewer's earlier backlog is empty.
- **Don't:** merge on that all-clear while another review still has standing findings, even with `mwc` active.

**A sixth case runs the other way from all five above: the review is genuine and complete, but the workflow posts the reviewer's own tool invocation instead of the review body.**
The comment opens with a literal `gh pr comment <N> --repo <owner>/<repo> --body "$(cat <<'EOF'` and closes with `EOF\n)"`, wrapping a real, correct verdict as unrendered text --- the model emitted a shell command as its final response and the workflow posted that string verbatim.
Nothing is lost, and the same body usually also lands as a properly-rendered sibling comment, so the PR carries the review twice.
Two reasons not to shrug at it: a comment opening with a raw `gh` invocation reads as a broken run, so a human is likely to discount a review that actually passed; and a verdict-detecting guard script (`check-review-execution.sh`) is now matching against a shell command rather than prose, which can misfire into a needless stub-retry and a second full review's cost.
Read the body and extract the verdict from inside the heredoc rather than re-triggering.

**A seventh case: a reviewer can post a `BLOCKING` verdict on a false
positive that will reproduce on every future round.**
The six cases above all turn on what a reviewer said about the *code* ---
or, in the fifth, on its declining to say anything.
This one is a policy detector firing on the repo's own conventions, and it
behaves differently from every case above in the way that matters for the
loop: **re-triggering cannot clear it**, because it keys on text that is
still there and that you are declining to change.
A timeout or a quota refusal resolves itself on a re-run; this does not.

The shape is an injection detector reading imperative prose as instructions
aimed at the reviewer.
That misfires badly on an agent-instruction corpus, where imperative mood is
the medium rather than a signal of compromise --- the distinction that
matters for injection is **provenance**, not grammar.
Repo-authored guidance in a PR against that repo is not untrusted input, and
a detector that cannot tell the difference will flag most of the corpus.

That reading is not an inference from one misfire.
The detector went on to block **this very entry**, citing its
"Do not count the re-raise" line, and in the same verdict flagged the PR
*description* --- text that is not in the repository at all and cannot be a
convention, a file, or anything a later reader would see.
So the trigger is mood alone, on whatever text is in front of it.
Treat a third data point arriving on the write-up of the first two as
confirmation rather than as coincidence: it is the cheapest possible
demonstration that re-running and rewording both miss the point, since the
only rewrite that would satisfy it is one that stops giving instructions ---
which is the entire function of a `shared/` fragment.

Three consequences:

- **Answer with corpus evidence, not argument.**
  One command usually settles whether the flagged form is a convention:
  `grep -l "^## In review" shared/coding/*.md | wc -l` against the directory
  total.
  Eight of eighteen is a convention; one of eighteen would be a real finding.
- **Do not count the re-raise against the rebuttal test in criterion 2.**
  That test assumes a reviewer that can be convinced.
  Reply once naming the evidence, then hold, per
  [`address-every-comment`](address-every-comment.md)'s per-item noise rule
  --- and keep processing that reviewer's *other* findings normally.
- **Escalate rather than comply, and say why in the thread.**
  Complying means either a one-file exception to a convention already merged
  many times, or a corpus-wide change; both are the human's call.
  State plainly that the check is red **by decision, not oversight**, so a
  later reader does not treat it as an unaddressed finding and silently
  "fix" it.

**An eighth case: the reviewer's workflow can fail outright, so there is no
verdict of any kind.**
It moved, with the retry, cancellation, and dispatch rules that follow from it,
to [`review-run-failures.md`](review-run-failures.md) (ai-config#6821).

**A ninth case: a review can block on its own still-running check.**
The eight cases above all turn on what a reviewer said about the *code* --- or,
in the fifth and eighth, on its saying nothing at all.
The seventh is the nearest neighbour, since its detector also fires on text
outside the diff; it differs in that re-triggering cannot clear it.
This one is a verdict that describes the *PR's state*, correctly, from inside a
run that cannot see itself.

The shape is specific.
The review body reports no findings at all --- every claim fact-checked, every
citation resolved, nothing to flag --- and then the verdict line reads
**Blocked on human review** or similar, on the stated grounds that some
automated check has not finished.
That check is the review's own run.
A job cannot report its own completion from inside itself, so the reviewer sees
one perpetually in-progress entry, correctly declines to call the PR clean over
an unfinished check, and blocks.
The check goes green moments later, when the job it belongs to ends.

**Read the reason, not just the verdict word.**
A strict reading of [`fully-clean`](fully-clean.md)'s criterion 2 treats any
non-clean verdict as blocking, which is right wherever the verdict names a
finding and wrong here: the blocking premise expires by the time you can act on
it, so waiting for it to clear is waiting for something that already happened.
The discriminator is whether the verdict names a **finding** or names a
**pending check**.
A finding is about the diff and survives; a pending check that is the
reviewer's own run does not.

**That block still is not an approval, so do not merge on it.**
The remedy is another round, which is cheap when the head has not moved.
**Why a fresh run usually returns an ordinary verdict is not established, so do
not assert a mechanism for it.**
The structural property above applies to every run alike --- a second run's own
check is in progress while it reads, exactly as the first one's was --- so
"the next run sees the previous check completed" is not available as an
explanation, and the observed case does not test it either: the round that
cleared #1744 ran at a *moved* head, with its own check still in flight, and
returned a clean verdict anyway.
That points at the run-to-run instability [`fully-clean`](fully-clean.md)
already documents rather than at anything about check visibility.
Expect a re-run to usually clear it, and be prepared to spend another round
when it does not.
What makes that remedy fragile is head churn: a base-sync merge from a parallel
session moves the head, so a verdict earned at one commit is not a verdict at
the next, and a PR taking a sync every few minutes can invalidate verdicts
faster than a round completes.
Check the reviewed commit against the current head before spending a round, and
if they differ, expect to spend another.

- **Do:** classify a non-clean verdict by what it cites --- a finding about the
  diff, or a check that has not finished.
- **Do:** re-run when the only blocker was the reviewer's own in-flight check,
  and treat a second block as a reason to look further rather than to keep
  re-running.
- **Don't:** report a PR ready on a "blocked" verdict, however self-referential
  its reason.
- **Don't:** treat the block as a standing state to wait out; nothing further
  will happen to it on its own.

**The re-run remedy above did not always converge, so the reviewer's own
prompt now closes the loop at the source.**
Measured 2026-08-27/28 on ai-config#2472, #2313, and #2341: consecutive
re-runs each read the previous round's status-conditioned block (directly, or
through `check-pr-fully-clean.py`'s exit) and reproduced it, some over an
explicit statement that no content defect existed --- so the cheap-another-round
remedy can loop indefinitely rather than clear
([ai-config#2475](https://github.com/Morrison-Lab/ai-config/issues/2475)).
The fix is upstream of the reader: ai-config's `claude-review.yml`
prompt-addendum now carries a **Verdict semantics** section telling the
reviewer that the verdict judges content, that its own run's in-flight
sibling checks and the checker's mid-run exit are the merge gate's business
rather than the verdict's, and that a check that finished red or a real
finding still blocks.
Everything above stays true for the *reader* of a verdict: classify by what
it cites, and never merge on a block.
What changes is the expectation --- a status-conditioned block from a
reviewer running that addendum is now a misfire worth reporting, not a
correct round to wait out.

(Measured 2026-08-20 on
[ai-config#1744](https://github.com/Morrison-Lab/ai-config/pull/1744).
Attempt 6 at head `5ec9cf26` reported "found nothing to flag" and then
"**Blocked on human review** ... depends on that still-unresolved automated
check", which was `review / claude-review` --- its own job, green within the
minute.
The head then moved to `2d263683` on a base-sync before that verdict could be
used.
Attempt 7 at the new head returned **Ready for merge** with zero findings,
having re-verified every citation independently rather than inheriting the
prior round's conclusion.
The PR's content was identical across both, at 2 files and 39 insertions.)

**A verdict that writes out its own discharging condition is the same block, and
it is the form that gets merged on.**
The case above is stated over a **bare** block --- a verdict naming a pending
check and stopping there.
The commoner shape names the check *and* says what would clear it: "Once
`review / claude-review` completes green with no new findings, this PR meets
this repo's `fully-clean.md` bar", or "Whoever reads this next should query that
job's conclusion themselves rather than relying on any characterization here."

Read as an instruction, that is an invitation to finish the reviewer's sentence.
It is not one, and the distinction is worth stating because nothing about the
wording signals it.
A reviewer can hand off a **fact-check** --- go read the job's conclusion, which
is a question with one right answer.
It cannot hand off the **verdict**, because a verdict is a judgment it did not
reach, and the conditional is a prediction about what it *would* have concluded
rather than a conclusion.
Querying the job is the right action either way; treating your answer as the
reviewer's approval is the step that does not follow.

The near-miss is what makes this worth a rule rather than more care.
Discharging the condition **is** a real verification: you read the job's
`conclusion`, it is `success`, the reviewer's own stated bar is met, and you can
show your work.
So the merge arrives carrying evidence, and every check you naturally run
afterwards asks whether the *reasoning* was sound --- which it was.
None asks whether the question was already settled.

The cost of compliance is one re-run at an unmoved head, a few minutes.
The cost of skipping it is not reconstructible afterwards: the PR never received
an unconditional approval, so "merged clean" is false of it, and nothing in the
merged history says so.

- **Do:** re-run when a verdict states a condition you could discharge, exactly
  as for a bare block.
- **Do:** query the job's conclusion --- that part the reviewer really did hand
  off.
- **Don't:** read a stated discharging condition as a conditional approval; a
  reviewer cannot pre-authorize a verdict it never reached.
- **Don't:** treat "I verified the condition and showed my work" as closing the
  gap --- that is what the condition invites, and it is not what it grants.

(Measured 2026-08-21 on ai-config
[#1749](https://github.com/Morrison-Lab/ai-config/pull/1749) and
[#1791](https://github.com/Morrison-Lab/ai-config/pull/1791), merged this way
28 seconds apart at `131f1377` and `d0682800` ---
`07:12:00Z` and `07:12:28Z`, read from each PR's own `merged_at`.
Both verdicts read **Needs more work** and named the reviewer's own
`review / claude-review` job as the sole blocker;
both jobs had concluded `success` before the merge, verified from the check-runs
endpoint.
The session that merged them never consulted this section.
It recognized the shape, reasoned the case out from first principles, and
reproduced this case's own "Read the reason, not just the verdict word"
argument --- that the blocking premise expires before you can act on it.
That is the premise this fragment grants and then rejects.
Reaching the midpoint of a settled argument reads from the inside as having
thought it through.
Tracked as [#1827](https://github.com/Morrison-Lab/ai-config/issues/1827), where
the alternative reading --- that a stated condition amounts to a conditional
approval --- was considered and declined:
a rule that survives only until someone finds its own reasoning persuasive is
not doing any work.)

**Two verdict vocabularies coexist in this corpus, and one tool's parser
recognizes only one of them.**
`hooks/no-push-without-self-review.py`'s `VERDICT_LINE` regex (around line
100) matches only `Ready for merge` or `Needs (more) work`.
`scripts/check-pr-fully-clean.py` and the payload it reads speak a different
vocabulary: it prints `FULLY CLEAN`, and the underlying JSON carries
`"verdict": "CLEAN"` --- the word [`fully-clean.md`](fully-clean.md) is named
for.
Measured 2026-09-06, and recorded on ai-config#3018 as a fresh reproduction:
an `adversarial-reviewer` dispatched in the foreground returned a report whose
prose verdict line read solely `### Verdict: CLEAN`, followed by a
`Reviewed-Commit:` line naming the commit.
The hook refused the push with its no-verdict-at-all message, which then
prescribed a foreground dispatch --- advice already followed, so it named no
remedy that could work.
Re-running the identical review with the output format pinned to
`Ready for merge` was accepted immediately, on the same commit and with the
same findings, which is what isolates the vocabulary as the whole cause.

Be precise about which report demonstrates this, because the obvious candidate
does not.
A report carrying BOTH vocabularies --- prose `Ready for merge` beside a JSON
block reading `"verdict": "CLEAN"` --- satisfies `VERDICT_LINE` on its prose
half, so it is not an instance of this bug at all, whatever its JSON says.
The report on ai-config#3018's opening post is that shape, and the refusal
recorded there has a separate, still-unverified cause.
Only a report whose prose verdict is `CLEAN` with no accepted phrase anywhere
reproduces the failure described here.

- **Do:** when briefing an adversarial reviewer whose report will be parsed
  by `no-push-without-self-review.py`, pin the output format explicitly to
  `Ready for merge` / `Needs work`, followed by a `Reviewed-Commit: <sha>`
  line after the verdict.
- **Don't:** assume a report is verdict-free just because a guard's refusal
  message says so --- check which vocabulary the guard's own regex accepts
  before concluding the review never reached a verdict.

(Re-broken 2026-09-15, thirteen consecutive refused pushes on the same hook with reviewers concluding `Verdict: CLEAN`, by a session whose dupe-check grepped this file and read the hits without opening it.
[`get-under-the-hood`](../principles/get-under-the-hood.md)'s "A third shape: the predicate that refuses you is not in the message at all" generalizes the mechanism and records that recurrence;
the two are the same trap seen from the verdict side and the guard side.)

**A tenth case: the review's own required check run can read green over a `NOT_CLEAN` verdict.**
The check-shaped cases above include gates that never fail, gates that only report a dispatch,
and a green check with no review posted at all.
This one is the check wired specifically to gate on the review outcome --- a `review / require-clean-verdict` job from a shared reusable workflow --- which is the last check a reader would think to distrust, because its name states the very property being checked.

Measured 2026-09-06 on `d-morrison/rme` PRs #1132 and #1133:
`gh pr view --json statusCheckRollup` showed `review / require-clean-verdict` as `SUCCESS` on both,
while each PR's latest `**Claude finished review` comment carried `"verdict": "NOT_CLEAN"` in its embedded `review-data:` JSON, with open findings.

Why the two disagreed was not established.
A stale check run from an earlier head, and a gate that never parses the embedded verdict at all, would both produce this reading, and neither was ruled out.
Which it is does not matter: the comment is authoritative either way.

The date is load-bearing.
Both PRs' latest payloads read `CLEAN` by 2026-09-07, so re-running the query now returns the opposite and reads as though the entry were wrong.
What the entry records is that the two signals *can* disagree, not that they disagree on those PRs today.

- **Do:** name the review-gating check when you report a PR clean, and say which comment's verdict field you read to confirm it.
- **Don't:** let a check whose name asserts the property stand in for the artifact that carries it --- that naming is what makes this case hard to doubt.

**An eleventh case: lazy review-item fetches can raise exceptions and abort fully-clean checks rather than failing closed.**
When an automated review checker lazy-loads supplemental review data (such as inline review comments on `/pulls/{n}/comments` to verify whether an empty Balanced review on HEAD is clean of live inline comments), fetch errors (network outage, rate limits, or missing payload keys under `--from-json`) must be caught and handled to fail closed (preserving standing not-clean state with an informational `NOTE:`) rather than propagating uncaught and crashing the check.
Additionally, pre-gathered offline payloads (`--from-json`) must maintain endpoint parity with live API calls (`PayloadFetcher._api()` and `build-pr-payload.py` must populate `review_comments` and `pr.reviewComments`), or offline validation runs will fail with unmapped API errors.

- **Do:** fail closed gracefully with an informational `NOTE:` if lazy fetches for inline comments raise an exception, preserving standing not-clean state without aborting the check ([ai-config#4318](https://github.com/Morrison-Lab/ai-config/issues/4318), [PR #4319](https://github.com/Morrison-Lab/ai-config/pull/4319)).
- **Do:** maintain API endpoint parity across `pull_request.py`, `payload_fetcher.py`, and `build-pr-payload.py` whenever introducing new REST or GraphQL calls.
- **Don't:** let lazy fetch exceptions crash the checker or crash `--from-json` runs through missing payload mappings.
