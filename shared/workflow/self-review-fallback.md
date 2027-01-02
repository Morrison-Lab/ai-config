When a PR you're managing has its `@claude` review workflow fail to produce a usable verdict --- whether because it was **skipped for quota** or because it **ran to completion but never stated a verdict** (a "stub review") --- don't stall the ARDI loop waiting for it --- **do the review yourself and post it** as a PR comment.
Apply the same review standards the bot would (the SERG lab manual and the repository owner's modular/idiomatic priorities), then keep iterating to fully-clean on your own findings.
Neither failure mode is an approval --- an unreviewed PR stays unreviewed regardless of why the bot didn't weigh in.

**Never write the bot's at-mention in that comment.**
The gate is a raw substring test, so backticks and descriptive framing leave it live; say `claude-review` or "the Claude reviewer".
See [`memories/mention-triggers.md`](../../memories/mention-triggers.md).

**Quota-skipped:** surfaces as a bot comment --- either `Claude review skipped --- API quota exhausted` (the review workflow) or `You've hit your org's monthly spend limit` (the agent workflow).
Both mean no bot will respond on this run; re-running the workflow only helps once the quota actually resets.
A second reviewer's quota-skip carries the same shape but a different tell: `copilot-pull-request-reviewer` posts a normal-looking `COMMENTED` review, with a real `commit_id` and timestamp, whose entire body is *"Copilot was unable to review this pull request because the user who requested the review has reached their quota limit."* --- a check keyed on "did a review object land on this head" reads it as a review;
only the body distinguishes it (see [`review-verdict-pitfalls.md`](review-verdict-pitfalls.md)'s quota-refusal case and [`memories/github-mcp-tools.md`](../../memories/github-mcp-tools.md)'s `request_copilot_review` note).

The reset date is not the only way out: the user can usually switch the repository's review OAuth token to another account, so ask them to, in the same reply that reports the skip, and re-run the review once they have.
Waiting days for a reset, with a PR held on its review, is the worse default.

- **Do:** report the quota skip with a request to switch the review token, and re-run the workflow when the user says it is switched.
- **Don't:** plan around the reset date as the only way the review can come back.

(User, 2026-09-28, on Morrison-Lab/gha#962:
"I switched gha's oauth key to a different account;
I can usually do that if you ask.
reviews should work now".)

The reset date a 429 notice states can be wrong, or the quota can come back early, so re-run the review within hours rather than scheduling the re-run for that date.

- **Do:** re-try the review after a short delay, and again before any long wait, alongside asking for a token switch.
- **Don't:** set a check-in for the stated reset day and hold the PR until then.

(2nd occurrence, 2026-11-24, Morrison-Lab/lds#3140:
a thread scheduled the re-review for the stated Nov 27 reset;
the user answered "why waiting so long?" and "claude's quota reset already",
and the re-run passed the same morning.)

Re-run the whole review workflow run, not only its failed jobs.
On a 429, gha's `claude-review` job ends green with no verdict,
and only `require-clean-verdict` goes red,
so `rerun-failed-jobs` repeats just the gate,
which reads the same missing verdict and fails again.

- **Do:** `gh api -X POST repos/<owner>/<repo>/actions/runs/<run_id>/rerun`, or dispatch the review workflow for the PR.
- **Don't:** use `rerun-failed-jobs` to retry a quota-skipped review.

(2026-12-02, Morrison-Lab/lds#3532: `rerun-failed-jobs` re-ran only the gate, which failed again;
the full `rerun` produced a clean review on the same head.)

Read the PR's head again right before any rerun, since another session may have pushed.
A rerun of an older head's run says nothing about the current head,
and where the workflow keeps one run per PR it cancels the current head's run.

- **Do:** read the PR's `head.sha`, and rerun only the run whose `head_sha` matches it.
- **Don't:** rerun a run id you noted before the last push to the branch.

`hooks/no-stale-head-rerun.py` denies such a rerun of a pull request or manually started run that GitHub still links to an open PR.
It cannot judge a run from a fork, a run whose PR is closed, or a run id held in a variable.
(2026-12-22, [ai-config#7030](https://github.com/Morrison-Lab/ai-config/issues/7030):
a rerun of ai-config#6995's old OpenCode run cancelled the review of its new head.)

Before you start a review by hand, list the review workflow's runs at the PR's head (`gh api "repos/<owner>/<repo>/actions/workflows/<file>/runs?head_sha=<sha>"`).
A push usually starts one already, and a second one repeats its work or cancels it.

- **Do:** wait for the unfinished run's verdict, and start a review only when no run of the head is unfinished.
- **Don't:** cancel the newest review run as a duplicate, since starting it may have cancelled the older one.
- **Don't:** report a review as running without reading that run's status.

`hooks/no-lost-review-run.py` denies both the second dispatch and the cancel.
It does not judge a `/review` comment, a workflow named by its title, or a PR number or run id held in a variable.
(2026-11-15, [ai-config#5699](https://github.com/Morrison-Lab/ai-config/issues/5699):
a dispatch on dlg#28 cancelled the review its push had started,
the session then cancelled the dispatched run as the duplicate, and reported a review as running when none was.)

**Provider quotas reset independently, and each has to be checked on its own, not inferred from another provider's state.**
[`memories/copilot-reviews.md`](../../memories/copilot-reviews.md) already records that Copilot and `claude-review` **fail** independently (one quota-dead does not mean the other is);
the same independence applies to **resetting**.
Your own Claude weekly quota resetting is a fact about *your* usage against Anthropic's service;
it says nothing about GitHub Copilot's separately-metered review quota, which resets on its own schedule and can still be exhausted the moment yours clears.
Requesting a Copilot review because "quota reset, so reviews should work now" skips exactly the check that would have caught the refusal --- treat each reviewer's availability as a fact to re-query per reviewer, never as a fact that transfers across reviewers because they happened to be checked at the same moment.

- **Do:** re-check each reviewer's own quota/availability before relying on it, even when a different provider's quota is known to have just reset.
- **Don't:** read your own quota reset as evidence that another provider's reviewer is now reachable.

**Stub review:** the review job reports success (`is_error: false`, real cost/turns logged) but the posted comment never states a `### Verdict` --- the run genuinely executed but got cut short before reaching a conclusion (e.g. by escalating permission denials on tool calls it needed).
This looks superficially fine (green check, a comment exists) so it's easy to mistake for a real review --- read the comment body for an actual verdict section before trusting it.
Re-running the same workflow can reproduce the same stub pattern repeatedly rather than self-resolving;
if a retry doesn't help within a round or two, treat it as this failure mode and self-review rather than continuing to re-trigger.

**No review workflow configured at all is a third failure mode, and the one nothing signals on its own.**
Quota-skipped and a stub review both require a review workflow to exist and attempt to run.
Some repos have none: no `@claude` job wired into CI at all, so there is nothing to time out, quota-skip, or stub.
CI stays green because it never ran anything meant to notice, and the PR/MR simply accrues zero review comments.

Check for this once per repo, right after the first push, rather than waiting to notice its absence: grep the repo's own CI config for the review job or template it would come from (a GitHub Actions workflow file, or a GitLab `.gitlab-ci.yml`'s `include:` list) rather than assuming a sibling or template repo's setup carried over.
Treat "not configured" the same as the other two failure modes: self-review immediately, held to the same fact-check rigor "A fallback self-review is prone to being shallow, so hold it to the same bar as the bot it stands in for" requires (fact-check-prose, the cause check, the cited-source rule).
Because a genuine config gap is a standing property of the repo rather than a one-off outage, also file a tracking issue on it per [`report-mistakes-proactively`](report-mistakes-proactively.md) --- wiring up review coverage is worth fixing, not just working around on every push.

**A workflow that exists and never fires is a different failure mode, and the remedy above is the wrong one for it.**
The check just prescribed asks whether the review job exists.
A repo that ships the workflow with its `pull_request:` trigger commented out, and its agent job carrying `if: false`, answers yes while still never reviewing.
So it produces the third mode's exact symptom and passes the third mode's exact test.
Measured 2026-09-08 on `UCD-SERG/serocalculator` and `UCD-SERG/serodynamics`.
Telling this case apart from a genuine config gap decides both of the third mode's instructions, and reverses each.
Do not self-review: a real reviewer is one comment away, and posting a fallback instead leaves the PR reviewed by nobody who could have been asked.
Do not file a tracking issue either.
The third mode files one because a config gap went unnoticed;
here both repos' disabling commits say in so many words that the agent is off "for now" by choice, so the issue would re-report a decision already on the record rather than surface a gap.
Read the `on:` block rather than the filename.
See [`claude-review-dispatch`](../../memories/claude-review-dispatch.md) for the deriving loop and the per-repo comment gates, which differ between repos that look identically configured.

**Repository configuration defect (unusable API credential) is a fourth failure mode.**
The pre-flight credential shape check in `Morrison-Lab/gha` (`check-credential-shape`, gha#686) detects when every configured API credential (`CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY`) carries INTERIOR whitespace --- a pasted PEM block, a JSON credential, or a wrapped terminal copy.
Interior is the operative word: a trailing newline is trimmed and tolerated, because `gh secret set < file` writes one routinely, so stripping one is not the repair.
Because an HTTP `Authorization` header cannot carry interior whitespace, the workflow aborts before making an API call, `review / require-review` and `review / require-clean-verdict` fail red, and no money is spent.
The PR then carries a comment reading:

```text
> [!CAUTION]
> **Claude review did not run: the configured API credential is unusable.**
```

Unlike a transient network failure or timeout, this is a deterministic repository defect: re-running the job without repairing the secret fails identically.
Treat this the same as other verdict-blocking failures: perform a fallback adversarial self-review to keep the PR moving, but recognize that the PR is **not** externally clean and the required check remains red until a repository admin updates the secret under **Settings -> Secrets and variables -> Actions** to a single-line value carrying no interior whitespace (for example one from `claude setup-token`).

**Reviewer capability is a distinct axis from reviewer judgment, and every failure mode above is about the first while this is about the second.**
Quota-skip, a stub review, no workflow at all, and a bad credential all describe cases where the reviewer produced no usable verdict.
A capability-limited reviewer produces a confident, well-formed verdict --- the judgment in it can be sound --- while being unable to observe some of what the verdict claims to cover, and nothing in the comment's shape distinguishes that from a fully-capable review.
Three concrete gaps, each filed as its own issue on `ucdavis/rampp` after a review workflow's actual setup was checked rather than assumed: the review workflow installs a different plugin marketplace (`code-review@claude-code-plugins`, not this corpus) and had no `CLAUDE.md` in the repo, so it had none of the lab's standards loaded (rampp#167);
the review workflow cannot execute `Rscript`, so R code --- including a checker script under review --- is read rather than run, which is exactly the gap [`fail-fast.cases.md`](../principles/fail-fast.cases.md)'s "A checker written to catch silent fallback acquired three instances of it" needed adversarial execution to close (rampp#169);
and the review emits no machine-readable verdict block at all, which is the *capability* half of a rule already stated: [`review-finding-surfaces`](review-finding-surfaces.md)'s "A later comment stating no verdict does not supersede an earlier one" tells a reader what to do about it, and assumes some review eventually states one.
Where a workflow structurally never does, that rule's remedy has nothing to land on, and the first review's inferred impression stands permanently (rampp#172;
[`review-verdict-pitfalls.md`](review-verdict-pitfalls.md) carries the general shape).
None of the three is a quota-skip, a stub, a missing workflow, or a bad credential --- the workflow ran, completed, and posted prose that reads as a real review each time.

- **Do:** before trusting a review workflow's verdicts on a repo you have not reviewed before, check what it actually installs (which plugin/marketplace, whether the repo's own `CLAUDE.md`/standards doc is present) and what it can execute (can the job run the language under test, or only read it).
- **Do:** file each capability gap as its own issue once found, rather than folding it into a one-off note about that PR --- a missing `CLAUDE.md` install or a can't-execute-R limitation is a standing property of the repo's review setup, not of the PR that happened to expose it.
- **Don't:** read a review's confident, on-topic prose as evidence it observed everything the verdict claims --- a reviewer with no execution access can still write "I traced this by hand" and be right about the trace and wrong about what the trace could catch.
- **Don't:** treat a capability gap as the same finding as a quota-skip or stub --- a capability-limited review still needs the ARD treatment (address/rebut/defer) and possibly a fallback self-review for the parts it structurally cannot cover, not just a re-run.

**Post the self-review before doing anything else --- don't stall the PR waiting for the bot.
Then, before writing the check off as permanently broken, try one manual re-run of the failed job --- even after the workflow's own built-in same-run retry (e.g. gha#185's stub-retry) also stubbed.**
That is scoped to a reviewer that was meant to run and failed.
It does not reach the deliberately-on-request case above, where the remedy is to post the request rather than to substitute for it.
Two stubs back to back is a stronger signal than one, but it's still not conclusive: a separately-triggered re-run (`rerun_failed_jobs` via the GitHub Actions API/MCP tool, not just re-reading the same run) is an independent LLM invocation, and the failure modes behind stubs (permission-denial spirals, timing) don't always repeat.
If the check is a **required** one, spend the one manual re-run before reporting the workflow as broken for that PR.

**High-denial stub (gha#198): the denial count gates the automatic retry, not the job's outcome, so it is a label rather than a prognosis.**
A run whose parsed `permission_denials_count` exceeds `max_denials` (default 5) is classified as gha#198's pattern rather than gha#185's, and the workflow declines to mark it retryable.
That decides only whether the run retries *itself*, in the same invocation.
It says nothing about whether the manual re-run above will recover.

Measured on 2026-08-20, both far above the threshold and in opposite directions: [job 96505024829](https://github.com/Morrison-Lab/ai-config/actions/runs/32391984929/job/96505024829) on [ai-config#1689](https://github.com/Morrison-Lab/ai-config/pull/1689) completed and posted a real verdict at `permission_denials_count=72`, while [ai-config#1767](https://github.com/Morrison-Lab/ai-config/pull/1767) produced no verdict twice, at 12 and then 24.
Take such a figure from the job's own log rather than from the PR's comment history, which records 55 for a different attempt on that same PR --- the count is per attempt, so a PR-level number names no particular run.
So a high count is not evidence that the reviewer has given up on this PR, and the one manual re-run stays worth spending.

What the count cannot tell you is *which* tools were denied, and the log does not name them.
The execution-transcript artifact does, so download it rather than guessing --- [`memories/claude-bot-workflows.md`](../../memories/claude-bot-workflows.md) carries the route, and it works today, independent of [gha#540](https://github.com/Morrison-Lab/gha/issues/540).
What gha#540 would add is the names in the log itself, which saves the download rather than making the diagnosis possible.
So decide by the re-run's outcome rather than by the number: stop after a second no-verdict attempt, get the external verdict from a cross-vendor reviewer, and report the PR blocked on that verdict rather than ready.
One exception: while an outside blocker holds the PR anyway, use the wait for one more try ([`red-main`](red-main.md#get-a-missing-review-while-you-wait)).

- **Do:** read the denial count to classify which failure family you are in, then let the re-run's outcome decide what to do next.
- **Do:** stop re-triggering after the second no-verdict attempt, and get the external verdict from a cross-vendor reviewer.
- **Do:** download the execution artifact when you need to know which tools were denied, rather than inferring it from the count.
- **Don't:** call a high-denial run non-recovering --- one at 72 posted a real verdict the same day.
- **Don't:** read the workflow's refusal to mark a run retryable as advice against the manual re-run, which is a different retry.
- **Don't:** keep re-triggering the same reviewer past the second no-verdict attempt, or past the one extra try that an outside blocker allows, and don't report the PR ready on a self-review while a cross-vendor reviewer is reachable.

**The built-in retry can be `skipped` rather than stubbing,
and then only one attempt ever ran.**
The "two stubs back to back" paragraph above anticipates the workflow's own same-run retry
*running and also stubbing*,
which is the case where two independent attempts agree.
A second signature reaches the same red check
having spent one attempt rather than two:
the retry step concludes `skipped`,
so "two stubs back to back" never applies,
and a manual re-run is the **first** retry rather than the second.

A parse failure is ONE of the causes, not the cause:
a genuinely parsed count above the threshold refuses the retry too, correctly.
Read the count before concluding which you have.
When the count cannot be parsed out of the execution result
the workflow substitutes a fail-safe sentinel of `999999`,
far above the stub-retry threshold of `5`,
so the run takes the gha#198 branch described above
without any real count ever having been measured.
Note which way the sentinel errs.
It defaults toward *not* retrying,
so a review whose real denial count would have qualified
is refused its second attempt.

So read the retry step's own conclusion
before deciding what a failed review means.
It is `skipped` when the gate refused.
`continue-on-error` is applied to the retry step upstream, so a retry that runs
and fails may not surface as `failure` there either --- which is why the denial
count, rather than the step conclusion, is what classifies this.
Reading that step conclusion is one API call --- `actions/jobs/<id>`, not
the job log the denial count comes from ---
and it changes what a manual re-run is worth ---
an independent second sample,
rather than a third after two that already agreed.

- **Do:** read the retry step's conclusion, and say whether the review was
  attempted once or twice.
- **Do:** spend the manual re-run on a `skipped` retry, since no second
  attempt has happened yet.
- **Don't:** read a red review check as "the retry also stubbed" --- that is
  one of two signatures, and the other spent half as many attempts.
- **Don't:** treat `999999` as a denial count; it is the parser's failure
  value, not a measurement.

See [`self-review-fallback.cases.md`](self-review-fallback.cases.md),
"The stub-retry skipped on a sentinel denial count".

Either way: don't wait on the bot indefinitely --- do the review yourself and keep driving to fully-clean.

**A self-review is dispatched to a separate subagent, never performed inline.**
Everything in this fragment governs *when* a self-review is owed and to what standard, and left *who performs it* to the author by default.
The author is the one party who cannot: the session that wrote the diff knows what it was meant to say, so it reads the artifact and recovers the intent, which is confirmation rather than review.
Dispatch [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md) (foreground, read-only) against the diff, brief it with the standards rather than with your rationale for the change, and disposition its findings per [`ard`](../../skills/ard/SKILL.md).
See [`adversarial-self-review`](adversarial-self-review.md) for the full rule, including why a same-vendor subagent buys independence of intent and not of blind spot --- which is why the cross-vendor reviewer below is still worth chasing on top of it.
On Cursor Cloud, when `Task` lists `adversarial-reviewer`,
dispatch through `Task`.
If `Task` is absent or does not list that persona, that is the
CLI-fallback case in
[`adversarial-self-review`](adversarial-self-review.md).
The recipe is in [`memories/cursor.md`](../../memories/cursor.md).

**The posted comment is that reviewer's report, not a recap the author writes around it.**
Dispatching and then composing a different comment is the same failure as
reviewing inline, one step later.
See [`adversarial-self-review`](adversarial-self-review.md)
("The posted fallback comment is the reviewer's report")
and [`memories/cursor.md`](../../memories/cursor.md).

- **Do:** post the dispatched reviewer's structured report
  (Summary / Findings / Verdict / Reviewed-Commit) as the fallback comment,
  then append the required disclosure marker.
  How Cursor Cloud obtains that report is in
  [`memories/cursor.md`](../../memories/cursor.md).
- **Don't:** wrap the verdict in the authoring session's ARD round-history
  recap in the same comment.
- **Don't:** omit the disclosure marker, or treat that marker as license to
  add an ARD ledger.
- **Don't:** paraphrase a missing reviewer body as Ready for merge.

**A fallback review has to be *admitted* before its verdict is even read, and
the admission turns on where the agent marker sits.**
`scripts/check-pr-fully-clean.py` does **not** apply these as a pipeline, and
describing them as one is what makes the mechanics hard to predict.
Admission comes first and gates everything.
What follows it is two *independent* readings of the admitted pool, neither
feeding the other.

**Admission** decides whether a comment enters the pool at all.
There are two admission paths, and a fallback review takes the **comment**
one: `gh pr comment` posts an issue comment, not a formal review object, so
the branch that governs is the issue-comment block in
`check-pr-fully-clean.py` (around `:1256-1291`), not the `("review", ...)`
append that follows it.
Both paths apply the same identity rule, which is why the distinction rarely
matters for behaviour and always matters for reading the code.

Cite `_reviewer_identity()` by name rather than by line when checking this:
three consecutive review rounds on this passage produced a wrong line number,
and a citation that drifts is worse than none, since it sends a reader to a
branch that looks close enough to confirm the claim.

That function reads only the **first and last non-blank line** of the body.
A marker anywhere between them resolves to the poster's own login, the comment
is not admitted as an agent's review, and nothing else about it is ever
consulted.

Then, over everything admitted:

- **The verdict check reads the whole history, not the current commit**
  (`check_latest_verdict(all_items, ...)`, `:1325`).
  `classify_verdict()` reads the phrase `Verdict: Clean` on one line; a
  `### Verdict` heading whose word sits on the next line returns `unreadable`.
  This runs over *every* admitted item regardless of which commit it
  evaluated, and the code says why: a not-clean verdict at an earlier commit
  stands until a later clean from the **same** reviewer supersedes it.
- **The head match narrows to comments evaluating the commit under test**
  (`:1334`), answering the separate question of whether anything has reviewed
  this head at all.
  The body must quote the commit.
  Git's default abbreviation is enough: the matcher tests `sha[:7]` as a
  substring, so a 7-character `--short` SHA matches, as does the full 40.

The independence is the part with consequences, and it is the opposite of what
a pipeline model predicts.
A stale not-clean verdict from an *earlier* commit still blocks, because the
verdict check never sees the head filter.
So pushing a fix does not clear a previous round's verdict; only a later clean
from that same reviewer does.

Neither admission nor verdict form announces itself.
An unadmitted comment produces `No review comment has been posted evaluating
HEAD SHA <sha> yet`, which reads as *nothing was posted* rather than as *what
you posted did not count*.
An unparsed verdict surfaces only as a `NOTE: ... has a format the verdict
classifier cannot read` line, which is deliberately **non-blocking** --- so it
prints among the notes rather than among the findings.

**Ask the classifier before posting, rather than after.**
Every rule in this section is one the classifier already enforces, and it can
be run against a draft:

```bash
python3 scripts/check-review-body.py draft.md
```

It reports what `check-pr-fully-clean.py` would make of that body -- whether
it is skipped as a notice, whether it reads as a structured report, what
verdict it carries, and which finding pattern matches -- and exits 0 only for
a body that would classify CLEAN.
It answers about the BODY alone: quorum, reviewer identity and head-SHA
matching are the caller's business, so a CLEAN answer is not a guarantee of
admission.

The reason to reach for it is that a rejected review is silent.
A body the classifier skips leaves whatever verdict was standing before it
still standing, with nothing on the PR saying why -- so the failure looks
like a stale not-clean rather than like a review that did not land.
Three self-reviews were posted to `ucdavis/hac.sap#37` on 2026-09-03 before
one counted, and each rejection was diagnosed by guessing at a rule the
classifier would have answered for free.

- **Do:** let a relayed command-line report from another harness (Antigravity, Codex, OpenCode) keep its own marker line first or last,
  so the comment resolves to that reviewer.
- **Do:** treat your own fallback review as a way to keep iterating, never as a vote for the merge:
  it does not count toward the quorum,
  so when it is the only review, the merge waits for an external review or the maintainer's word for that PR.
- **Do:** write `### Verdict: Clean` on one line.
- **Do:** run the draft through `check-review-body.py` before posting it,
  rather than diagnosing a rejection afterwards.
  `hooks/flag-self-authored-verdict-echo.py` warns when a comment about to post has its own Verdict heading
  and the checker reads no verdict in it.
- **Do:** read a `NOTE:` about an unreadable review as being about *your own*
  fallback, since a bot's report is already in the parsed form.
- **Don't:** open or close your own review with `**Claude finished`.
  Only the Claude review workflow writes that line, always from its bot account,
  and the checker reads it under a person's login as that person's own comment
  ([ai-config#4444](https://github.com/Morrison-Lab/ai-config/issues/4444)).
  Editing a comment so that the checker counts it is getting around the gate, whichever marker you use.
- **Don't:** bury the marker mid-body under a heading of your own --- that is
  the failure that reports as "nothing was posted".

(Measured on `ucdavis/bcs`#745, 2026-08-27.
The first fallback opened with a `## Self-review fallback` heading of its own
and was never admitted, though it quoted the commit correctly at seven
characters.
The second opened with the marker, was admitted, and then failed on the split
verdict heading instead.
Since [ai-config#4444](https://github.com/Morrison-Lab/ai-config/issues/4444), Claude's marker no longer makes a person's comment count.
Six fallback reviews across that sweep used the split form; reposting them
inline moved every PR from `0 bore a verdict, latest = NONE` to
`1 bore a verdict, latest = clean`, with no change to any review's content.)

**Execute the sequential multi-provider review loop on all PRs.**
You must execute the sequential multi-provider review loop defined in `shared/workflow/adversarial-self-review.md`.

Pin all available providers (e.g., Cursor, OpenCode, Codex, Copilot, Claude, and the local `adversarial-reviewer` subagent).
Query them sequentially, one at a time.
Do not request them in parallel.
Re-check reachability at the start of every cycle:
A reviewer that was ineligible/quota-exhausted a few pushes ago can become reachable mid-session and must be included in the next pinned quorum.
Before reporting a PR **fully clean** / **ready** (ARDI's own terminal-state terms -- see `fully-clean.md`),
confirm a genuine all-clear review is posted at the current head from all reachable providers.
Your inferred clean state from CI and threads does not satisfy this requirement.
Merging autonomously under `mwc` (merge-when-confident) unconditionally requires automated clean external review verdicts evaluating the HEAD commit.
A fallback self-review allows iteration and unblocks PR progress.
However, it NEVER authorizes autonomous merge under MWC.
During a quota outage the merge waits for the reviewer's quota to reset, the review account to be switched, an approving review from someone other than the PR author, or the maintainer's own merge, so do not spend rounds retrying a merge the gate will refuse.
That wait is for this external Claude reviewer only.
A cross-model route at its limit never holds work, per [Never wait for an OpenCode reset](adversarial-self-review.md#waiver-when-no-cross-model-reviewer-can-run).
A clean fallback verdict you posted on an earlier head stops blocking the merge once you post a clean one whose `Reviewed commit:` line names the current head, so post a fresh one after each push rather than deleting the old comment.
A not-clean or unreadable (ambiguous) verdict on an earlier head keeps blocking until the reviewer bot posts a verdict after it ([ai-config#5698](https://github.com/Morrison-Lab/ai-config/issues/5698)).

**Weight two reviewers' agreement by whether they share a vendor, and prefer a cross-vendor second reviewer over a second run of the same one.**
When pinning a quorum of available providers, do not treat every second reviewer as interchangeable.
They are not.
Two reviewers built on the same vendor's models share their training and so share their blind spots, which means a defect both of them pass over is one neither was ever likely to catch.
Their agreement therefore measures the shared blind spot rather than the diff.

This corpus already makes the identical argument about **instruments**, so extending it to reviewers is a small step rather than a new claim.
[`algorithmatize-checks.rationale.md`](algorithmatize-checks.rationale.md) states it directly: "Two methods keyed on the same surface feature share a blind spot, so their agreement measures the blind spot rather than the truth."
[`fail-fast`](../principles/fail-fast.md) puts the same point in one line: "A second reading of the same stream is not a second opinion."

Two consequences follow.

**When chasing a second reviewer, prefer a different vendor.**
Copilot beside `claude-review` is the common pairing, and
[`delegate-to-codex`](../../skills/delegate-to-codex/SKILL.md) runs a
separately-billed ChatGPT-plan CLI.
Re-dispatching the reviewer that already ran is the weakest of the available options, since it re-reads the same diff through the same model.

**The automated Antigravity PR-review workflow is not one of these any more, and the difference matters here more than anywhere else.**
The automated `antigravity-review.yml` / `antigravity-code-review.yml` dispatch stays out of service: its 2026-08-20 run ended `request failed (code 429): Your prepayment credits are depleted` and `Execution failed: model unreachable`, and a 2026-09-01 retest (`workflow_dispatch` run 33557587761) failed again with a different error, `Spend cap breached` (code 403).
Two different failures a week apart both stop this dispatch path, so keep it disabled rather than re-running it on spec.
**This is a separate claim from the `agy` CLI**, which is confirmed working on Windows as of 2026-09-02 (`memories/delegation.md`'s "agy on Windows" section) and is usable for a manually-dispatched second opinion, the same way `delegate-to-codex` is.
So the pairing above is Copilot and `delegate-to-codex`, with a manual `agy --print` CLI dispatch as a further option once confirmed on your own platform.
Copilot, `delegate-to-codex`, and a manual `agy` CLI dispatch are not interchangeable, which is why the preference still needs reading rather than collapsing to one name.
Copilot is **requested** on the PR, and answers only where the org's licensing
reaches it.
`delegate-to-codex` is the billed ChatGPT-plan CLI this corpus
**dispatches** for that pairing.
The Cursor `Task` route above is the same-session self-review
dispatch, not this second-reviewer pairing.
[`agy-review-workflow`](../../skills/agy-review-workflow/SKILL.md) is kept as
history rather than as an option; do not dispatch it, since a dispatch burns a
run and leaves a red check for a reviewer that cannot answer.
Tracked as ai-config#1776.

**Read a cross-vendor disagreement as a prompt to check the item yourself.**
A split means one reviewer surfaced something the other's approach did not, so the item is worth verifying rather than settling by majority or by whichever reviewer you trust more.
The split is not evidence that either side is right --- it is evidence that the question is live, which is exactly the state
[`address-every-comment`](address-every-comment.md) already says to resolve by checking the code rather than by weighing reviewers.
Keep this distinct from [`fully-clean`](fully-clean.md)'s instability rule, which governs **one** reviewer contradicting itself across runs on unchanged code: that is noise from re-derivation, whereas two vendors differing is two different readings of the same diff.

- **Do:** name the vendor when reporting that two reviewers agree, so a reader can weight the agreement.
- **Do:** spend a reachability check on a cross-vendor reviewer before re-dispatching one that already ran.
- **Don't:** read same-vendor agreement as independent corroboration.
- **Don't:** settle a cross-vendor split by majority or by reviewer preference.
  Check the item.

See [`self-review-fallback.cases.md`](self-review-fallback.cases.md), "Where the cross-vendor directive came from".

**A CLEAN same-vendor verdict is the state this rule most applies to, and the one where nothing prompts it.**
Every trigger named above is a *failure* of the primary.
None of them fires on the case that leaves nothing outstanding: the primary answers, finds nothing, and reports the PR ready.
A clean verdict closes the loop and reads as permission to stop, which is [`learn-from-review-findings`](learn-from-review-findings.md)'s "a clean verdict discharges the round, and it does not discharge your own probing" arriving one reviewer further out.
There the unsearched space belongs to one reviewer's attention;
here it belongs to a whole vendor's blind spot, so no amount of attention inside that vendor reaches it.

The asymmetry is what decides it.
A same-vendor clean verdict is evidence that the diff survives the checks that vendor's models are good at, and it is not evidence of absence, because the defects a shared blind spot hides are exactly the ones no same-vendor round can report.
So same-vendor rounds do not accumulate into coverage.
Eleven rounds and one round make the same claim about whatever the vendor's models are poor at, which is why a round count reads as thoroughness while measuring only how much of the vendor's reachable region was covered.

- **Do:** run the cross-vendor pass on a clean same-vendor verdict, not only on a failed one.
- **Do:** report a same-vendor round count as coverage inside one vendor's reachable region, and say which reviewers supplied it, rather than as a bare measure of how thoroughly the diff was reviewed.
- **Don't:** read "the reviewer found nothing" as a reason the cross-vendor pass is unnecessary --- that is the reading the linked case record falsifies.
- **Don't:** treat many same-vendor rounds as substituting for one cross-vendor round;
  they are not the same measurement.

See [`self-review-fallback.cases.md`](self-review-fallback.cases.md), "A clean same-vendor verdict over eight blocking cross-vendor findings".

**"Reachable" is a property of the session as well as of the reviewer, and the second kind is not a fallback case at all.**
Everything above treats reachability as a fact about the *reviewer* --- quota-exhausted, unlicensed, rate-limited, not configured --- so the remedy is always to re-check it later, on the reasonable assumption that whatever ails it may lift.
There is a fourth state that wording does not reach, and it never lifts on its own: the reviewer is working perfectly, and **this session** cannot summon it.

The distinction decides the disposition, which is why it is worth separating rather than folding into "unavailable".
A reviewer that is down hands the verdict to a self-review, per this whole fragment.
A reviewer that is up and unreachable-by-you hands it to **a human**, in one step, and a self-review substitutes for nothing --- so reporting the PR ready on one would assert an all-clear that a working reviewer was never asked for.

The tell is a **permission or identity** answer rather than a capacity one:
a `403 Resource not accessible by integration` on a dispatch (the token lacks `actions: write`),
or a comment-triggered run reporting **skipped** rather than failed, which means its job `if:` rejected you ---
usually an `author_association` allowlist, against a session whose comments post under a bot identity as `CONTRIBUTOR` or `NONE`.
The reviewer completing on somebody else's branch the same day settles that it is up.

Read the gate rather than inferring it, and note a caller that delegates via `uses:` gates in the **callee** at its pinned ref, so the caller's own `on:` block settles nothing (see [`pr-on-claim`](pr-on-claim.md)).
One read settles the identity half:
`gh api "repos/<owner>/<repo>/issues/comments/<id>" --jq '{user: .user.login, assoc: .author_association}'`.

Then post the self-review anyway, and report the PR **blocked on an external verdict** rather than ready, naming the one action that unblocks it.
Don't re-post a request that was skipped --- the gate that rejected it rejects the retry.
A recurring instance is a repo-level defect rather than a per-PR one, so file it, per [`report-mistakes-proactively`](report-mistakes-proactively.md).

- **Do:** classify a missing verdict as reviewer-down or session-blocked before choosing a disposition, and say which.
- **Don't:** read a `skipped` run as a failed one, or report a PR ready on a self-review when a working reviewer is one human action away.

See [`self-review-fallback.cases.md`](self-review-fallback.cases.md), "A session that could reach none of four working reviewers".

**The commonest way the re-check above fails is a recurring brief that already calls the reviewer unreachable.**
A scheduled check-in restating a previous round's blocker as settled makes every later round read it as a premise,
so this rule stays loaded and never fires.
The "don't re-post a request that was skipped" instruction just above is the one most likely to harden that way,
since it is correct about the gate and silent about the capability claim underneath it.
Re-derive which of the two you are in each round rather than carrying the classification forward.
See [`challenge-the-assignment`](challenge-the-assignment.md)'s "A brief you re-send each round carries a measurement".

**Publish a dispatched review verbatim --- the posting session transports it, it does not edit it.**
When the reviewing subagent returns,
its structured report --- summary, findings, and verdict --- *is* the review.
The report's entire value is its independence from the authoring session.
To summarize it, regroup it, translate it into the session's own status prose, or soften its verdict is to discard that value.
The rewritten version then comes from the party the separate reviewer exists to check.
A reader cannot tell filtered-out findings from absent ones,
so a softened publication reads as a cleaner review than occurred.

Post the reviewer's report as received:
the findings in its order and wording,
the summary and verdict lines intact,
attributed to the reviewer,
with the reviewed commit SHA
and a one-line header naming what produced it.
This is the same requirement as the Cursor Cloud route above;
this section adds that it holds wherever a dispatched review is published,
not only in that harness.

Publication is **one comment per review**.
When review rounds follow, each round gets its own comment ---
several rounds are never bundled into one combined post.
"As received" governs the content, not the container:
convert the reviewer's raw output into clean markdown
--- findings as a numbered list, the verdict stated as its own line ---
while preserving the wording of every finding and the verdict.
Publishing a JSON dump or other structured output inside code fences
is not conversion; it substitutes the reviewer's formatting for readability
without adding anything the reviewer said.
The publishing session adds nothing else:
no status framing, no assessment of the findings,
no commentary inside the review comment.
The session's own dispositions of the findings (addressed / rebutted / deferred)
go in separate follow-up comments or commit messages ---
never interleaved into the published review body.

- **Do:** publish each review round as its own comment,
  converted to clean markdown with every finding's wording and the verdict preserved.
- **Do:** post your dispositions as separate follow-ups, after the reviews are on the record.
- **Don't:** paraphrase, filter, reorder, summarize, or re-frame a review before publishing it.
- **Don't:** bundle several rounds into one comment,
  publish raw structured output (a JSON dump) as the review's form,
  or add your own commentary to a review comment.

**A fallback self-review is prone to being shallow, so hold it to the same bar as the bot it stands in for.**
A self-review you post *because* the automated reviewer was unavailable --- quota-skipped, a stub, or erroring on an infra failure --- feels like a stopgap rather than the real review, so it tends to get a shallower pass than the round deserves.
The gap is specific and predictable: a shallow self-review checks *structure* --- a dogfood back-reference, ASCII punctuation, semantic line breaks --- and skips the prose *fact-check*, so a false mechanism claim or a misattributed citation sails straight through, since a structural pass has nothing to say about either.
Run the applicable prose-review skills against the diff's own factual claims, not just its shape: [`fact-check-prose`](../writing/fact-check-prose.md), the **cause** claim-type check in [`metacognitive-monitoring`](metacognitive-monitoring.md), and the read-the-cited-source rule in [`address-every-comment-verify-findings`](address-every-comment-verify-findings.md) --- a claim about *why* some mechanism behaves as it does gets asked what else would explain it, and a citation gets read against what the cited source actually says.
Hand that whole standard to the reviewer rather than applying it yourself: a fallback self-review is dispatched to the [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md) subagent like any other, per [`adversarial-self-review`](adversarial-self-review.md).
This is the fallback-specific sharpening of "Apply the same review standards the bot would" above: the standard does not relax because the reviewer it replaces happened to be absent.

- **Do:** dispatch the review to `adversarial-reviewer`, briefed to run `fact-check-prose`, the **cause** check, and the cited-source check, exactly as on any pre-push self-review.
- **Do:** treat the fallback's stopgap feel as the cue to slow down, not as license to skip the semantic checks.
- **Don't:** let a fallback self-review stop at structural checks (dogfood, ASCII, line breaks) and report "no findings".
- **Don't:** read "the bot was down" as permission for a lighter review than the bot itself would have given.

**Where a diff makes a claim about a TOOL's behaviour, check the tool's own documentation --- the prose fact-check above cannot reach it.**
The section above closes the structural-versus-semantic gap, and it has a blind spot of its own that only shows up on a diff encoding how some external tool behaves: a hook wrapping `git push`, a script parsing `gh` output, a workflow reading an Actions field.

`fact-check-prose` asks whether a sentence is true, and a sentence *describing* a tool can be perfectly true while the code beside it implements a different tool than the one that exists.
Verifying that means re-deriving the tool's contract --- reading `--help`, the man page, the release notes --- rather than re-reading the sentence, and re-reading is what a prose pass does.

Measured 2026-08-21/22 on [ai-config#1884](https://github.com/Morrison-Lab/ai-config/pull/1884), where the split was clean: a self-review ran the prose fact-check faithfully and found two real prose defects in its own diff, and found **none** of four force-push bypasses in the same diff --- each of which one line of `git push --help` or `git push -h` would have settled.
A cross-vendor reviewer found all four.

The tell is a diff that *quotes no source* for a behavioural claim.
"`--force-with-lease` compares against the remote-tracking ref" reads as settled fact.
`git push --help` saying so is what makes it one.

- **Do:** read the tool's own `--help`, man page, or release notes when a diff asserts how that tool behaves, and quote what you read.
- **Do:** enumerate the tool's real option set from its own output rather than from memory, when a diff parses one.
- **Don't:** count a clean `fact-check-prose` pass as having verified a behavioural claim --- it checks the sentence, not the tool.
- **Don't:** treat a plausible mechanism as checked because nothing in the diff contradicts it.

**Reading the documentation is where this starts and not where it ends: when
the claim is about how the tool PARSES its input, run the tool.**
The bullets above name `--help` and the man page as the source, and for a
claim about what a flag *means* they are.
They are not sufficient for a claim about how flags **combine** --- which
short flags consume the next token, what a cluster does, which spellings are
equivalent --- because that behaviour is a property of the tool's argument
parser and documentation describes options one at a time.
A man page can be complete and correct about `-C` and about `-m` and say
nothing about `-Cm`.

Running it is cheap and unambiguous, and the shape is the same every time:
a throwaway directory, one invocation per case, and the error text read rather
than only the exit code.
The error is what identifies *which* option consumed the token ---
`could not lookup commit 'm'` names `-C`, `Invalid untracked files mode 'm'`
names `-u` --- where a bare non-zero says only that something went wrong.
Then cross-check the derived set against the tool's own complete option
listing, so a flag you did not think to test is visible as a gap rather than
absent from the result.

**Stamp such a set with the tool VERSION, not with a date.**
A date says when you looked; it does not say what you looked at, and a reader
on a different version has no way to tell whether the set still holds.
[`timestamp-volatile-claims`](../writing/timestamp-volatile-claims.md) asks for
an absolute date on a volatile claim, and this is the case where the version is
the stronger stamp --- a parser's option set changes on release boundaries
rather than on calendar ones.
Ship the re-derivation command beside the stamp, so refreshing the set costs a
paste rather than a reconstruction of how it was obtained.

- **Do:** run the tool against real cases when a diff encodes how it parses
  flags, and read the error text to identify which option consumed what.
- **Do:** cross-check a derived option set against the tool's own complete
  listing, so an untested flag shows up as a gap.
- **Do:** stamp the set with the tool version and name the command that
  re-derives it.
- **Don't:** treat a man page as settling how flags combine --- it documents
  options singly, and the defect lives in the cluster.
- **Don't:** date a derived option set instead of versioning it; the reader
  cannot map a date onto the tool they have.

(Morrison-Lab/ai-config#3180, 2026-09-04.
A hook parsing `git commit` treated any cluster containing `m` as carrying a
message, so `-Cm`, `-cm`, `-tm`, `-Sm` and `-um` were false positives.
The corrected set was derived by running git 2.50.1 in a throwaway repo ---
`-Cm x` gives `fatal: could not lookup commit 'm'`, `-um x` gives
`fatal: Invalid untracked files mode 'm'`, while `-am` and `-sm` commit
normally --- then cross-checked against `git commit -h`'s seventeen documented
short flags.
The shipped constant carries the version and the re-derivation command in a
comment beside it.)

See [`self-review-fallback.cases.md`](self-review-fallback.cases.md), "A cross-vendor reviewer found seven defects the primary never reached".


**While the workflow reviewer is down, the fallback is a full iterate loop of FRESH clean-slate subagent rounds -- run automatically, one per round, until a clean verdict at the current head.**
The sections above establish that a single dispatched self-review unblocks the round.
They leave two gaps this section closes, both from a user directive
(2026-08-26: "do that automatically when the GHA reviews aren't working",
issued after twice having to ask by hand for another round on ucdavis/bcs#736).

**One review is not the loop.**
A working workflow reviewer re-reviews every push until it is satisfied;
a fallback that reviews once and then only verifies its own fixes has quietly
downgraded ARDI to a single round.
So after addressing a fallback round's findings and pushing, dispatch the
next round at the new head without being asked, and keep going until a round
returns a clean verdict at the head being shipped.

**Each round is a fresh clean-slate reviewer, not a verification pass.**
Brief the new subagent with the diff and the standards only --- never with the
prior rounds' findings or dispositions.
A verifier handed the old finding list confirms the fixes and stops;
fresh eyes re-derive the whole diff and find what every earlier round missed.
See [`self-review-fallback.cases.md`](self-review-fallback.cases.md),
"Verification passes returned Clean while fresh rounds kept finding defects".
A verification pass still has its narrow place --- confirming a specific
fix landed before reporting a round addressed --- but it never substitutes
for the next fresh round.

- **Do:** dispatch the next fresh round automatically after each
  address-and-push, while the workflow reviewer cannot produce a verdict.
- **Do:** brief each round with diff and standards only, so it re-derives
  rather than confirms.
- **Don't:** stop after one fallback review plus verification passes ---
  that is one round wearing the loop's name.
- **Don't:** hand a new round the previous rounds' findings.
- **Do:** give each round the full branch diff against its base (`git diff "$(git merge-base HEAD origin/main)"`).
- **Don't:** scope a round to the files the latest fix or conflict touched.
  On d-morrison/rme#1138, four consecutive rounds each found real defects, three of them in files the conflict-scoped briefs never showed (ai-config#3350).

**A defect the self-review SURFACES and then dismisses
is worse than one it misses.**
The section above governs the defect a shallow pass never notices.
This one gets noticed, written down in the review body,
and closed out on your own judgment ---
"the exposure is narrow", "not worth another boundary change" ---
which reads as proportionate scoping
rather than as a decision to ship a defect you have already found.

It is worse than the miss on two counts.
The observation was already made,
so acting on it was the cheapest it was ever going to be,
and the dismissal spends that for nothing.
And the written finding *documents that you knew*,
so when an external reviewer then demonstrates it,
the record shows a defect identified and waved through rather than overlooked.

The missing piece is structural rather than a lapse of nerve.
A self-review has no second party to overrule the dismissal,
which is exactly what the disposition vocabulary supplies everywhere else.
[`ard`](../../skills/ard/SKILL.md) has four dispositions and narrows to three
for anything requesting a change, since Acknowledge is reserved for a comment
that asks for nothing ---
Address it,
Rebut it with an argument you would be willing to post to a reviewer,
or Defer it to a tracked issue.
A defect you found yourself requests a change by construction, so the fourth
is not available for it.
"Not worth fixing" is a Defer with no issue behind it,
and [`issue-first`](issue-first.md) already rules that out:
an untracked deferral is a dropped request
wearing the vocabulary of scope discipline.

- **Do:** give every defect your own self-review names one of the three
  dispositions, in writing.
- **Do:** file the issue in the same round when you defer, so a narrowness
  judgment is one someone else can disagree with.
- **Don't:** close a finding you raised yourself on your own estimate of its
  blast radius.
- **Don't:** read "I mentioned it in the review" as having handled it ---
  naming a defect is the input to a disposition, not one of them.
