# When the review run itself fails

Split out of [`review-verdict-pitfalls.md`](review-verdict-pitfalls.md)
(ai-config#6821).
Read that fragment first: it holds the first seven cases and the later ones,
and this file holds its eighth case, a review run that fails with no verdict,
with the retry, cancellation, and dispatch rules that follow from it.
An "above" or "below" here means within this file, unless it names a case
that [`review-verdict-pitfalls.md`](review-verdict-pitfalls.md) holds.

**An eighth case: the reviewer's workflow can fail outright on an upstream
failure, so there is no verdict of any kind --- and its error message may
blame the wrong thing.**
The seven cases before it in
[`review-verdict-pitfalls.md`](review-verdict-pitfalls.md) concern a reviewer
that produced *something*: a stub, a
misfiled conclusion, a pass that cannot fail, a fabricated premise, a
refusal, a wrapped verdict, a false positive.
This one produces nothing.
The job goes red, no review comment appears, and the check is simply absent
as evidence either way.

It matters for the loop because the right response is neither of the two
obvious ones.
It is not a finding to address, so do not self-review as though the reviewer
had spoken.
And it is not that file's fifth case, the unreachable reviewer, so do not write
the reviewer off yet: an infra failure is frequently transient, where a quota
refusal is not.
Retry the failed job once, per this repo's standing flaky-infra rule, and
only treat the reviewer as unreachable if it fails again.

**Read the log rather than the error message, because the message can name a
cause the log rules out.** A failure of this shape often surfaces as a
credential hint ("check `<SERVICE>_API_KEY` is valid"), which is the most
expensive possible wrong diagnosis --- it sends you to repo secrets for
something that will clear on its own.
The log usually settles it: a request that *authenticated*, did work, and
then failed on a follow-up call was never an auth failure, whatever the
summary says.

Two pieces of evidence beat arguing about it, and both are cheap:

- **Prior successes on the same credential in the same session.** A reviewer
  that posted verdicts minutes earlier is not using an invalid key.
- **A retry with no code change.** If it passes, the failure was transient by
  construction.
  This is the mirror of [`ardi-verify-fixes`](ardi-verify-fixes.md)'s "a symptom that stops reproducing
  is a fix having landed" --- there, silence after a merge needs the merge
  ruled out before you may call it flaky; here the retry is a genuine
  negative control, because nothing changed between the two runs.

Say which of the two you have when reporting it, so a later reader can tell a
diagnosed transient from a hopeful one.
And state plainly that the posted error text was wrong, since the next person
to hit it will read that text first.

- **Do:** retry the failed job once, then read the log for where the request
  actually broke.
- **Do:** cite prior successes or a no-op retry as the evidence for calling it
  transient.
- **Don't:** treat a crashed reviewer as either a finding or a refusal.
- **Don't:** act on a credential hint that the same log contradicts.

**A second shape of that failure is cheaper to diagnose, because the
reviewer names its own session in the failure comment.**
`jules/review` can fail with
`Jules did not return a review within 15 minutes. Session: <id>`,
which is not an API error at all --- the request authenticated, created that
session, and then never delivered a verdict.
The session id is itself the auth-succeeded proof, so this shape needs no log
fetch: a credential that cannot authenticate never gets a session to name.
Prefer that field to the log whenever it is present, per
[`algorithmatize-checks`](algorithmatize-checks.md) --- one value in the
comment decides the question the log was going to answer.

And when a fix is already queued for the same round, **the push is the
retry**, so a separate `rerun_failed_jobs` call is wasted: the push
re-triggers every reviewer on the new head anyway.
Say which of the two you did, because they are not equally good evidence ---
a push changes the code, so it demonstrates only that the reviewer works now,
rather than being the no-op negative control the bullets above prize.

- **Do:** read the failure comment for a session id or similar
  work-happened marker before fetching a log.
- **Do:** let a pending push serve as the retry, and label that evidence as
  weaker than a no-op re-run.
- **Don't:** spend a `rerun_failed_jobs` call on a head you are about to
  replace.
- **Don't:** report a push-triggered pass as proof the failure was transient
  by construction.

**A third shape is the one the retry rule hands off to and then stops
short of: the failure that reproduces identically on every attempt.**
The eighth case tells you to retry once and call the reviewer unreachable if
it fails again, which is right, and it is where that case ends.
But "unreachable" covers two situations with different owners and opposite
next actions.
A service-wide outage clears on its own, so waiting is correct.
A credential scoped to this repository or organization never clears by
itself, so every further retry is wasted and the real deliverable is an
issue naming a human with admin access.
Retrying cannot separate them, because both keep failing.

The discriminator is a repository you are not asking about: run the same
reviewer on a **different** repo in the same session.
A success there proves the service is up, which leaves the failing repo's own
credential as the only remaining explanation.
This is an [`algorithmatize-checks`](algorithmatize-checks.md) case rather
than a judgment call -- two check runs decide it -- and a multi-repo session
usually has the second one for free.

**The inversion is what makes this worth writing down, because it reuses the
eighth case's own evidence and points the opposite way.**
That case offers "prior successes on the same credential in the same session"
as grounds for calling a failure transient.
Read it carefully: it holds only when the successes are on the **same repo**.
A cross-repo success is a different credential, so treating it as evidence of
transience argues for waiting out precisely the failure that will never
clear.
Same evidence type, opposite conclusion, and only the scope tells them apart.

The duration signature is the corroborating half.
A reviewer that authenticates and then works takes minutes; one whose
credential is rejected dies in seconds, with `is_error: true`, zero cost, and
zero permission denials, because no work ever started.
Take those seconds from the completed run's own `started_at`/`completed_at`
rather than from `status`, per criterion 1 in [`fully-clean.md`](fully-clean.md).

- **Do:** run the same reviewer against another repo in the session before
  concluding a service is down.
- **Do:** stop retrying and file an issue naming the credential once a
  cross-repo success has localized the failure.
- **Don't:** read a success on a different repo as evidence that this repo's
  failure is transient.
- **Don't:** keep spending retries on a failure whose every attempt dies at
  the same short duration.

**The zero-cost signature that names the quota case is necessary and not
sufficient, so reading it as "quota" is an inference rather than an
observation.**
The section above offers the duration signature as the *corroborating* half of
a diagnosis the cross-repo test has already made, and it is right to.
This is what happens when that signature is read on its own: `is_error: true`
with `total_cost_usd: 0` at `num_turns: 1` is genuinely what a quota stop looks
like, and it is equally what an expired or invalid credential looks like,
because in both cases the run dies at the model call having done no billable
work.
The result object cannot distinguish them, since the work that would have
distinguished them never happened.

Two things make the wrong reading feel confirmed rather than assumed.

The signature is **documented as the quota case**, in the review guard's own
carve-out and in
[`memories/claude-bot-workflows.md`](../../memories/claude-bot-workflows.md).
Matching a documented signature reads as recognition, so nothing about it
presents as a step you took.

And a **second reviewer can genuinely be quota-limited at the same time**, in
words, on the same PR.
That is a coincidence rather than corroboration, since the two reviewers hold
different credentials, and it is the trap worth naming: it arrives as an
independent source agreeing with you.

The cross-repo test above narrows this, and it is worth being exact about how
far, because the obvious reading claims one step too much.
A success elsewhere at the same time rules out **the service**.
It does not rule out the account's quota, and reading it as though it did is
the same over-reading one level up.

The reason is in this repo's own tooling.
`scripts/rotate-claude-token.py`'s docstring records that
`CLAUDE_CODE_OAUTH_TOKEN` is "provisioned one repo at a time, by whichever
Claude account the local CLI happened to be logged into", that "nothing
records which account minted a given token, and nothing can", and that "an
estate provisioned across several sittings ends up a mix of accounts that
cannot be untangled after the fact".
[`refresh-claude-token`](../../skills/refresh-claude-token/SKILL.md) says the
same.
So two repos' secrets are the same account only when someone has deliberately
made them so, and after the fact that is unanswerable rather than merely
unchecked.
A cross-repo success therefore leaves *two* live explanations --- a different
account with quota remaining, or the same account and a bad credential here ---
and only the second is a credential problem.

Note this is the Don't-bullet below about another reviewer's quota refusal,
arriving in the direction that flatters you.
There a different vendor's exhaustion is obviously not evidence about yours.
Here a possibly-different account's health is not evidence about yours either,
and it is harder to see precisely because both runs are the same reviewer
reading the same variable name.
The distinguishing fact is not "same tool" but "same account", which no API
call can supply.

**The decisive instrument is a before/after on the failing repo alone.**
Rewrite that repo's secret from a known account, change nothing else, and
re-run.
A run that then reaches the model settles it outright, because the credential
is the only variable that moved --- and it needs no assumption about any other
repo's account, which is exactly what makes it stronger than the cross-repo
comparison.
[`refresh-claude-token`](../../skills/refresh-claude-token/SKILL.md) owns the
rotation, and is right that no property of the secrets API proves a token will
authenticate: the proof is the run afterwards, never the write.

The secret's timestamps are a **triage** signal ahead of that, not a verdict,
and are still the cheap first call for this class:

```bash
gh api repos/<owner>/<repo>/actions/secrets \
  --jq '.secrets[] | "\(.name) \(.updated_at)"'
```

A failing repo whose token was written long before a working repo's is a
rotation that plausibly missed it, which tells you where to point the
before/after test.
It is not itself evidence, since it says nothing about either value or either
account.

- **Do:** rewrite the failing repo's secret from a known account and re-run,
  and treat that before/after as the thing that settles a credential
  diagnosis.
- **Do:** run the cross-repo test to establish that the service is up, and
  stop there.
- **Do:** use the `updated_at` comparison to choose which repo to test, rather
  than to conclude anything.
- **Don't:** read `total_cost_usd: 0` at `num_turns: 1` as evidence of quota
  --- an expired credential produces an object indistinguishable from it on
  every field the guard reads.
- **Don't:** read a cross-repo success as ruling out the account's quota; that
  holds only if both secrets were minted from one account, which after the
  fact is unanswerable.
- **Don't:** count another reviewer's quota refusal as corroboration; it is a
  different credential, so its exhaustion says nothing about yours.

**The skip notice posted on the PR states that inference as prose, so the artifact hands you the diagnosis the section above tells you not to make.**
Everything above governs a reading *you* perform on the result object.
This is the same over-reading arriving pre-made, in a comment, under a `[!WARNING]` block:

> **Claude review skipped --- API credential or quota unavailable.**
> No `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY` secret is configured, or account API quota is exhausted.

That sentence is the guard's **fallback wording for a failure class**, not a finding about this run.
It is emitted on an `is_error: true` execution failure that did no billable work, which is exactly the signature the section above establishes as necessary and not sufficient --- so the notice asserts, in words, the disjunction the numbers cannot support.

Measured on [ai-config#1841](https://github.com/Morrison-Lab/ai-config/pull/1841), 2026-08-21: the notice was posted five times while the secret **was** configured and passed into the workflow, at `total_cost_usd: 0`, `duration_ms: 249`, and `permission_denials_count: 0`.
Both of its named causes were unestablished, and the second was the one the reader is likeliest to act on, because a quota exhaustion is something you wait out.

The two wrong next actions are the ones the wording proposes: rotating a secret that is present, or opening the billing page.
Read the run's own `Run Claude Code Review` step instead, which is where an execution failure's actual error surfaces --- the guard prints its notice above that, on a branch that never asks.

- **Do:** read the failing run's `Run Claude Code Review` step before acting on a skip notice.
- **Do:** treat the notice as evidence that the run errored with no billable work, which is all its trigger condition establishes.
- **Don't:** rotate a credential or check billing on the notice's wording alone;
  on #1841 the secret was present and the account was not exhausted.
- **Don't:** read a notice repeated across pushes as corroboration --- it is one condition firing repeatedly, not several observations agreeing.

(Filed upstream as [Morrison-Lab/gha#561](https://github.com/Morrison-Lab/gha/issues/561), which proposes the notice distinguish its cases.
[ai-config#1048](https://github.com/Morrison-Lab/ai-config/issues/1048) tracks the repo-wide failure it was masking.)

**A check-run reading `failure` is a fact about one *attempt*, not about the
whole `run_id` -- a later attempt of that same run can still resolve on its
own, with nobody having triggered it.**
The section above is right that repeated *identical* failures at the same
short duration point to a durable cause, and that retrying blindly is
wasted motion once that pattern is established.
It does not say the reverse: that a run which has failed once, or even
twice, is done.
GitHub records each `rerun_failed_jobs`/`rerun_workflow_run` as a new
**attempt** of the same `run_id`, and `actions_get`'s `get_workflow_run`
exposes that directly via `run_attempt`, `run_started_at`, and
`previous_attempt_url`.
A check-run's `failure` conclusion describes the attempt it belongs to; it
says nothing about whether attempt 3 of the same `run_id` might still post a
genuine verdict, from anyone -- a scheduled retry, a maintainer's manual
re-run, or a mechanism this session never identified.

So don't infer "this run_id is exhausted" from a failed attempt, however
many rounds have already failed.
Read `run_attempt` before writing that off, and treat a later successful
attempt as the real, final verdict -- not as an anomaly to explain away.

- **Do:** check `run_attempt`/`run_started_at`/`previous_attempt_url` on the
  actual `run_id` before declaring a review permanently stuck, even after
  more than one failed attempt.
- **Do:** accept a later attempt's genuine verdict as authoritative, without
  needing to know who or what triggered it.
- **Don't:** assume a `run_id` is done because its most recent check-run you
  read was `failure` -- fetch the run fresh rather than trusting a cached
  conclusion.
- **Don't:** claim a specific cause (a scheduled retry, an org-level rerun)
  for an attempt you did not trigger yourself, without evidence naming it.
- **Don't:** trust a contemporaneous explanation for why a prior attempt
  failed -- your own included -- without checking it against that attempt's
  actual job logs.

**That duration signature does not run backwards, and reading it in reverse
is how several unrelated bugs get filed as one.**
The paragraph above offers a short run as **corroboration**, once a credential
is already the hypothesis on other grounds.
It is not a test that *produces* the hypothesis, and the difference is easy to
lose because the sentence reads the same in both directions.

The reason it cannot run backwards is that every failure occurring before the
model call takes about the same time.
A job that dies at checkout, at the App token exchange, or at authentication
has spent its whole life on setup, so 13 seconds and 28 seconds are the same
observation.
The duration tells you the run stopped early.
It says nothing about **which** early step stopped it, and a credential
problem is only one of several candidates.

The failure this produces is worse than an ordinary wrong guess, because it
**merges** distinct bugs.
Reading a cluster of short failures as one credential fault yields a single
tidy story covering all of them, and every separate root cause underneath it
goes unfiled.
Grouping by symptom feels like pattern recognition, which is why nothing about
it prompts a second look.

So read each job's own terminal error before naming any cause, and expect
short failures sharing a repo and an afternoon to have nothing to do with each
other.

- **Do:** open the log and quote the line the job actually died on.
- **Do:** treat a cluster of short failures as several candidate bugs until
  each one's error says otherwise.
- **Don't:** infer a credential or quota problem from a short duration alone.
- **Don't:** let one explanation absorb every failure that resembles it.

**A group established on real discriminating evidence can still admit a case
that was never held to it, and widening scope is when that happens.**
The section above concerns a weak signal, duration, being read as though it
produced a hypothesis rather than corroborating one.
This one fires later and is narrower.
The signature is strong, it was established correctly, and the defect is in
what gets added to the group afterward.

The shape is a first pass done properly, followed by an admission done on
less.
You read two or three failures' own output, find a genuine shared signature,
and group them.
Then a further case turns up sharing only the **symptom** that made you look
at it, which is usually no more than "this check failed today", plus a
plausible shared cause story.
It goes into the group without anyone rereading a log.

So the check is one question, asked of every case after the first.
Does this match on the **discriminating evidence** that defined the group, or
only on the symptom that made me look?

Note that the remedy above does not catch this on its own.
It says to open the log and quote the line the job died on, and that is
exactly what was done for the cases that formed the group.
Applying a standard to the first N cases is what makes the N+1th feel already
covered by it.

**A cross-repo or cross-project case is the likeliest to be admitted this
way, and the one that most needs the bar raised.**
It arrives feeling like independent corroboration rather than like another
instance, so it reads as strengthening the finding rather than extending it.
A scope claim is also the most quotable thing you will write about a bug.
"This affects two repositories" is what other people act on, and it usually
gets published in a tracking issue, where it outlives the session that
produced it.
Widening scope is therefore the moment to demand the same evidence again,
rather than the moment to accept a weaker kind.

Three disconfirming signals are cheap and general enough to look for by name.

- **How far the pipeline got.**
  A run that produced two attempt artifacts reached a retry path, and a run
  whose guard rejected it before any retry cannot have produced a second
  attempt.
  A structural difference in progress is evidence about which failure this
  is, independent of any log line.
- **The error text itself.**
  Two failures printing different messages came from different code paths,
  and both strings are usually already in front of you.
- **Whether the run produced the artifact the check exists to gate.**
  For a review job that means asking whether a verdict is on the PR, which
  is a different question from whether the job went red.

That third one is the last resort and the sharpest, because it is the only
one that survives the two above agreeing.
Two runs can print the identical error, from the identical code path, at the
identical stage, and still be opposite phenomena -- one where the reviewer
failed, and one where the reviewer succeeded and the guard failed it anyway.
Nothing in the run data distinguishes those, because the distinguishing fact
is not in the run: it is on the PR.

So when a check's own output is the only evidence, remember that a check is a
claim about an artifact, and go read the artifact.

The cost is not only a mislabelled case.
Dropping the second repository also removed the support for a real inference
that had been drawn from it, that two repositories sharing one action implies
the bug lives in the action.
That support was never real, so the false claim cost an inference on top of a
case record.
The retraction only revealed the loss rather than causing it.

- **Do:** re-read the new case's own terminal error before adding it to an
  existing group, however well established that group is.
- **Do:** compare the attempt or artifact count for a structural difference
  in how far each run got, before treating two failures as the same one.
- **Don't:** admit a case on a shared symptom plus a shared cause story when
  every earlier member was admitted on quoted evidence.
- **Don't:** publish a widened scope claim without holding the added case to
  the standard the original ones met.

**A stale branch can make workflow validation fail red before the reviewer starts,
even when the PR edits no workflow file.**
[`memories/claude-review-dispatch.md`](../../memories/claude-review-dispatch.md)
already covers the more familiar workflow-validation case, a green skip on a
PR that edits the review workflow itself.
This one is different.
The action refuses to run because the branch's workflow file no longer matches
`main`, but the message still names only two familiar causes: adding a Claude
Code workflow to a new repository, or changing workflow files in the PR.
A PR that changed neither looks unrelated, so the natural check clears the PR
and leaves the actual cause hidden.

Nothing else necessarily points at staleness.
`mergeable` can read `UNKNOWN` rather than `CONFLICTING`, and the check can die in
the same short-duration band this file already warns not to read as a credential
signal.
The standing retry-once remedy does not clear it either: the action itself says
`Error is not retryable, giving up immediately`, so attempt 2 only proves the
branch is still stale.

So compare workflow files against current `origin/main` before classifying the
failure.
If any `.github/workflows/` file differs and the PR branch is behind, merge
`origin/main` first and let that push carry the retry.
That ordering matters when another real failure is present on the same PR queue:
a stale branch can turn a genuine stub into a workflow-validation failure on the
next rerun, making two different bugs look like one symptom.

- **Do:** when `claude-review` fails with workflow-validation text on a PR that
  does not edit workflows, check the branch's behind count and compare
  `.github/workflows/` against `origin/main`.
- **Do:** merge `origin/main` before rerunning or grouping the failure, and let
  the push trigger the next review.
- **Don't:** treat the message's two named causes as exhaustive, or stop at
  "this PR did not change workflows".
- **Don't:** spend another `rerun_failed_jobs` call before merging `main`, or
  group the red check with stubs or credential failures on duration alone.

**The expensive stub --- a `claude-review` run that bills minutes of model time
and posts no verdict --- has no stopping rule yet, and the fingerprints this
file already trusts cannot supply one.**
Everything above about when to stop retrying is built on runs that die before
the model call: the short-duration band, `total_cost_usd: 0`, `num_turns: 1`,
`Error is not retryable`.
The long stub the entry above mentions in passing --- 5m26s, `is_error: true`,
`subtype: "success"`, `permission_denials_count: null` --- fits none of them.
It reached the model, worked for minutes, spent real money, and returned no
verdict, so every discriminator this file offers either does not apply or
points the wrong way.
A credential before/after is pointless against a run that just billed five
dollars, and the empty denial count means nothing was refused.
What is left is the default, which is to retry --- and each retry costs a full
review.

**`num_turns` is the stopping rule, and it is sharp exactly where cost and
duration are noise.**
Those two vary between runs, because the model's own output length varies.
The turn count does not: it is the shape of the work rather than its size.
So compare it across **independent heads** --- different commits, different
diffs, a fresh run each time.
Identical `num_turns` there means the job walked the same path to the same
wall, and nothing that leaves the diff's shape intact will move it.
Say it that way rather than "no further commit will move it", which is the
looser claim and a false one: a commit that *shrinks* what the reviewer has to
read is exactly the thing that can clear the wall, and the paragraph after
next is about finding it.
What the turn count rules out is another attempt at the same work, which is
the only decision this rule is being asked to make.
That is a deterministic failure wearing an infrastructure failure's clothes,
and it is the one case where a second identical result is enough to stop on.

**Check for a configured turn cap before reading agreement as determinism.**
If the workflow sets `max_turns`, then every run that reaches it stops at the
same number by construction, and matching counts across two heads say nothing
at all --- they are the cap, not the path.
That reverses the diagnosis rather than weakening it: a capped run has been
cut off, so raising the cap is the fix and the entry below does not apply.
One grep of the workflow and whatever reusable workflow it calls settles it,
and this rule is only safe once that grep comes back empty.

Note this inverts the file's usual use of the field.
Above, `num_turns: 1` is read as a *value* naming the quota case, and read on
its own that is an over-reading.
Here the value carries nothing --- 11 says no more than 9 would --- and the
whole signal is that two independent runs **agree**.

Then look at what the diff makes the reviewer read, because a deterministic
failure is a property of the task.
A PR touching a directory whose sibling files run to thousands of lines can
exhaust the reviewer's context during its reading phase, every time, before a
verdict exists to post.
That recurs on every future PR of the same shape, so it belongs in an issue
against the reviewer's own configuration --- a file-size cap, a narrower tool
allowlist --- rather than in a wait for something to recover.

- **Do:** grep the workflow chain for `max_turns` first --- an agreement at
  the cap is an artifact, and inverts the diagnosis.
- **Do:** compare `num_turns` across the failed runs before paying for another
  attempt.
- **Do:** file it against the reviewer's setup once two independent heads fail
  identically, naming the diff shape that reproduces it.
- **Don't:** run the credential before/after against a failure that spent real
  money --- the spend already proved the credential authenticates.
- **Don't:** read varying cost and duration as evidence of transience while
  the turn count is fixed.

**A `cancelled` review is the one case where retrying is the cause rather than
the remedy.**
Every retry rule above is written for a run that **failed** --- errored,
stubbed, refused, crashed --- where a second attempt costs one review and buys
a genuine negative control.
A `cancelled` run is not a failure.
It is a run that something else killed, and under
`concurrency: cancel-in-progress` the thing that kills it is the **next
dispatch for the same key**.
So the standing retry-once remedy, applied here, is the mechanism that produced
the symptom: dispatching again cancels whatever is currently running.

Two places in this corpus currently say the opposite, and both need reading
with this caveat.
[`ardi`](../../skills/ardi/SKILL.md)'s step 6 and
[`preferences.md`](../../memories/preferences.md) each say that a review
cancelled with no comment should be dispatched cleanly.
That is right when nothing else is running and wrong when something is, and
neither says which case you are in.

**The casualty may not be yours.**
Every existing entry frames the victim as your own push-triggered run.
It can equally be a review a **human** asked for: `claude-bot.yml` carries
`review-workflow-file: claude-review.yml`, so a human posting the
review-trigger mention does not summon a separate reviewer --- it re-dispatches
the *same* workflow into the *same* per-PR group.
Neither party can see the other's intent, so the collision reads as a broken
workflow rather than as two people asking at once, and the retry that appears
to fix it destroys minutes of someone else's in-flight review.

So check before dispatching, and key the check on the **PR number** rather than
the branch.
[`push`](../../skills/push/SKILL.md)'s in-flight check filters
`gh run list --branch`, which is sound for a push-triggered run and unsound
here: a dispatched review records `headBranch: main`, so a branch filter finds
none of them --- and the run list therefore cannot say which PR any dispatched
run belongs to.
Counting adjacent rows there attributes other PRs' reviews to yours, and since
the group is keyed on the PR number, a run for another PR cannot have collided
with yours however close in time it sits.
Attribute each in-flight run from its own `gather-context` log instead:

```bash
jid=$(gh api "repos/<owner>/<repo>/actions/runs/<run-id>/jobs" \
  --jq '.jobs[] | select(.name=="gather-context") | .id')
gh api "repos/<owner>/<repo>/actions/jobs/$jid/logs" |
  grep -oE 'PR_NUMBER: [0-9]+' | head -1
```

[`memories/github-actions.md`](../../memories/github-actions.md)'s "A caller
with no `concurrency:` block can still have its runs cancelled" carries the
mechanism.
It generalizes past this one property, too: `permissions`, `timeout-minutes`,
and job-level `if` gates can equally be declared in a callee, so read the chain
rather than the caller whenever a workflow's behaviour is the question.
That file sits at exactly its 1200-line advisory threshold, which is why this
paragraph lives here rather than beside the section it extends; splitting it is
tracked in ai-config#811.

- **Do:** read a review run's `conclusion` before retrying, and treat
  `cancelled` as "something newer is running" rather than as a failure to
  retry.
- **Do:** list the review workflow's in-flight runs and attribute each to a PR
  before dispatching, then wait for the survivor and name in the status report
  which run you are waiting on.
- **Don't:** apply the retry-once remedy to a run whose conclusion is
  `cancelled` in a `cancel-in-progress` group --- the retry is what cancels.
- **Don't:** assume the run you are about to cancel is your own.
- **Don't:** filter in-flight review runs by branch; a dispatched run reports
  the default branch whatever `--ref` it was given.

**The cheap version of that pre-check asks the PR instead of the runs, and it
is sound only when the dispatch attached the run to the PR.**
The check above is actor-indexed: it lists the review workflow's runs and then
has to attribute each one, which is the step `gh run list` cannot do and which
the `gather-context` walk buys back at two API calls per run, each needing the
job to have started.
Asking the artifact looks strictly better, because a check run attached to the
PR's head commit belongs to that PR by construction and needs no attribution at
all:

```bash
head=$(gh pr view <N> --repo <owner>/<repo> --json headRefOid --jq .headRefOid)
gh api --paginate "repos/<owner>/<repo>/commits/$head/check-runs?per_page=100" \
  --jq '.check_runs[] | "\(.status)/\(.conclusion // "-")  \(.name)"'
```

That reasoning is sound, and this file and
[`metacognitive-monitoring`](metacognitive-monitoring.md) both already
recommend the move --- go read the artifact, since the distinguishing fact is
on the PR rather than in the run data.
It carries a precondition none of those statements state, and this case fails
it: **an artifact-indexed query sees only actors that write to that index.**

A `workflow_dispatch` run invoked without `--ref` runs against the default
branch, so its `head_sha` is `main`'s tip and every check run it produces
attaches there --- never to the PR head, at any status, at any time.
The query above then returns the PR's own push-triggered checks and nothing
else, which reads as "no review in flight" and is what it returns whether or
not one is.
That is the dangerous direction: a vacuous all-clear on the one question the
pre-check exists to answer.
Reading check runs at the dispatch ref instead does not rescue it, since that
is where every PR's reviews pool, which is the attribution problem the
artifact-indexed query was reached for to escape.

The test that catches it is already written down, one direction over.
[`metacognitive-monitoring`](metacognitive-monitoring.md)'s "A retraction is
only as good as the instrument's reach" is aimed at withdrawing a true claim on
a null result, and its question is direction-neutral: could this check have
returned anything else, if the thing I am looking for were there?
Run it against a **completed** review you know belonged to the PR, and where
that review does not appear either, the null is silent rather than reassuring.

**`--ref` is what decides it.**
[`memories/claude-review-dispatch.md`](../../memories/claude-review-dispatch.md)
records that gha#286 root-caused exactly this and fixed it upstream by passing
`--ref <PR-branch>` explicitly, so a re-dispatched review's check runs do
attach to the PR's head commit.

Two paths reach that dispatch.
The manual command in [`ardi`](../../skills/ardi/SKILL.md)'s step 6 and
[`preferences.md`](../../memories/preferences.md) omitted `--ref` until this
entry was written, so the instrument was vacuous on the very command the
corpus told people to run --- the worst place for a precondition to go
unstated.
Both are fixed alongside this section, so an agent following either now
dispatches with the ref.
The mention-driven path gained `--ref` in #1000 (`claude.yml@v2`).

The mention-driven path was the residual when this section was written:
`claude-bot.yml` pinned `claude.yml@v1`, which omitted `--ref`.
Issue #1000 moved that pin to `@v2`, which passes `--ref "$BRANCH"` (gha#286),
so a human `@claude review` now lands on the PR head the same way a
manual dispatch does.
The measured table below is the pre-#1000 state.
Fork PRs still omit `--ref` (gha#289), because the head branch does not
exist in this repo.

Dispatch with the ref, and the one-call pre-check becomes available --- for
the runs you dispatch:

```bash
gh workflow run claude-review.yml --ref <PR-branch> -f pr_number=<N>
```

Some mechanical caveats before relying on it.
`--paginate` is load-bearing, for the reason criterion 1 in
[`fully-clean.md`](fully-clean.md) already gives about page-2 runs.
Read `status` before `conclusion`, since an in-flight run has no conclusion to
be misled by.
And the workflow file must exist on that ref, because it is the ref's copy that
runs --- so a PR editing `claude-review.yml` dispatches its own modified
version.

One further caveat decides how far the pre-check can be trusted, and this
passage's earlier paragraph already supplies it without drawing the
conclusion.
`--ref` is yours to pass, so it used to fix only the dispatches you control.
Until #1000, a human `@claude review again` routed through `claude.yml@v1`
and landed on the default branch, invisible at the PR head.
The pre-check was therefore sound against your own dispatches and silent
about a concurrent mention-driven one --- the worse half, because that run
is the one whose cancellation costs somebody else their review.
With the pin at `@v2`, mention-driven runs also pass `--ref` and appear at
the PR head.
Keep the `gather-context` attribution as well: the pre-check is still racy
(see below), and a fork PR still omits `--ref` (gha#289).

That residual is worth naming rather than filing away, since it is this
section's own subject recurring one level up: a check whose scope is narrower
than the claim made for it, with the shortfall on the side that reads as an
all-clear.

The pre-check is also **racy**, which is a separate limit from the scope one
above and is not fixed by widening what the check can see.
Checking and dispatching are two calls, so a run created between them is
invisible to a check that was correct when it ran.

That is not hypothetical.
Writing the paragraph above, the pre-check ran and returned three in-flight
runs, attributed to three other PRs.
Six seconds later a dispatch went out, and it cancelled a fourth run created
in between --- a mention-driven one, for this very PR, belonging to a human.
The listing had been right: that run did not exist yet when it was taken.

So a pre-check narrows the window and cannot close it, and no amount of
instrument quality changes that --- the gap is between the two calls rather
than inside either.
Two things follow.
Treat the pre-check as reducing the odds rather than as establishing safety,
and say which it did when reporting.
The mention path now carries a ref (#1000), so those runs are visible at the
PR head.
The remaining gap is the race between the two calls, plus fork PRs that still
omit `--ref` (gha#289).
A dispatch is still a small bet that nothing was created in the last few
seconds.

- **Do:** confirm the class of run you are looking for can appear at the PR
  head at all, before reading its absence there as an all-clear.
- **Do:** validate that with a completed run you know belonged to the PR, which
  is the positive control the null result needs.
- **Do:** pass `--ref <PR-branch>` when dispatching a PR-scoped review, which
  both supersedes the PR's own stale review check and makes the one-call
  pre-check sound **for the runs you dispatch**.
- **Don't:** substitute a check-runs query at the PR head for the
  `gather-context` attribution above while the dispatch omits `--ref` --- it
  answers a narrower question and answers it reassuringly.
- **Don't:** read your own `--ref` discipline as clearing the field for a
  fork PR, or for a mention-driven run from before #1000 --- those land on
  the default branch, and a colliding dispatch can still cancel them.
- **Don't:** report a pre-check as having established that nothing was in
  flight --- it establishes that nothing was in flight *when it ran*, and a
  dispatch is a later event.
- **Don't:** read "query the artifact, not the actors" as unconditional; it
  presupposes the actor writes to the index you are querying.

(`Morrison-Lab/ai-config#1281`, measured 2026-08-08 against the same five
dispatches tabulated above.
The PR's head is `edc9cb8c`, and all three of its review runs --- `31232187007`,
`31232771312`, and `31232853975`, the last of which succeeded and posted the
verdict --- report `head_sha: 27bbe9be`, which is `main`'s tip at dispatch time
(`hooks: warn when a branch switch and a later mutating git command are
unchained (#1274)`).
Every job on the successful run carries that same SHA.
`commits/edc9cb8c/check-runs` returns 6 check runs, of which 0 match
`review|claude` --- so the run that reviewed #1281 to completion never appeared
at #1281's head, which is the positive control the bullets above ask for.
`commits/27bbe9be/check-runs` holds 9 `review / claude-review` entries, 6
successful and 3 cancelled, pooled across several PRs.
The run object offers no attribution either: `pull_requests` is empty,
`head_branch` is `main`, and `display_title` is the workflow name.
This repo's `claude-bot.yml` pinned `claude.yml@v1` while `claude-review.yml`
pinned `claude-code-review.yml@v2`, so the gha#286 fix was present on one
leg of the chain and not the other. #1000 moved the agent pin to `@v2`.

The `--ref` half is measured rather than inherited, against the neighbouring
PR whose review happened to be dispatched with one:

| PR | head | dispatch | run's `head_sha` | review check runs at the PR head |
| --- | --- | --- | --- | --- |
| #1281 | `edc9cb8c` | no `--ref` | `27bbe9be`, `main`'s tip | 0 of 6 |
| #1285 | `fd02b494` | `--ref ums/reusable-workflow-concurrency` | `fd02b494`, the PR head | 3 of 10 |

Same repo, same workflow, adjacent PRs, one variable.
Run `31234176429` is the second row, and its `head_branch` reads
`ums/reusable-workflow-concurrency` rather than `main`, which is the one case
where `gh run list`'s branch column does attribute a dispatched run --- so
passing the ref repairs the actor-indexed view and the artifact-indexed one
together.)

**Whether to cancel a slow review turns on whether the head has moved, not on
how slow it is.**
Every entry above governs a run that has already **ended** --- errored,
stubbed, refused, or been cancelled by something else.
A run still in flight and simply taking a long time is a different decision,
and the difference is that nothing has gone wrong yet: no error, no missing
verdict, nothing to diagnose.
The only question is whether to keep waiting, and duration is the tempting
criterion for it.

Duration is the wrong criterion, and the right one is already written down.
[`fully-clean`](fully-clean.md)'s criterion 2 requires a verdict to sit at the
**current head**, so the question to ask is **whether the verdict would still
be usable if it arrived** --- which the head settles, and settles cheaply:

- **The head moved after the run started.**
  Its verdict cannot satisfy the current-head criterion whatever it says, so a
  fresh dispatch is owed regardless.
  Cancelling therefore forfeits only that run's findings, and waiting buys a
  verdict you would have to discard anyway.
- **The head has not moved.**
  A verdict that arrives is valid, so cancelling discards it outright and buys
  nothing but a second full review.

Note this is decidable rather than a matter of judgment: one read of the PR's
commit timestamps against the run's `run_started_at` answers it, which is what
a duration threshold can never be.

**Don't substitute a runtime baseline for that question, because the baseline
goes stale --- and a run past the old maximum is evidence of exactly that.**
The argument for a threshold is that a run far past this workflow's usual
runtime is probably stuck.
It is at least as likely that the usual runtime has changed, and nothing
distinguishes the two from the run in front of you.
Measured on one workflow in one repo, the successful runs preceding the first
long one ran a 3.0-to-19.4-minute spread; the same afternoon produced two
successful runs at 35.8 and 27.6 minutes, 1.8x and 1.4x that maximum.
Both would have failed any threshold drawn from the history available when
they started.

A **neighbours** check --- did runs starting just before and just after this
one complete normally --- is genuine evidence of a per-run anomaly, and is
worth running.
Treat it as suggestive rather than deciding, since a slow-but-healthy run has
fast neighbours too.

**Price the round before cancelling it, because a review is the most expensive
thing on the PR.**
[`efficient-pr-babysitting`](efficient-pr-babysitting.md) argues for batching
pushes on CI minutes and on the review-round race, and both are real.
The direct cost is larger than either: on the run measured below, one review
round billed **$42.92**, against **$5.91** for the confirming re-review of the
same PR --- a factor of 7.3.
So a cancellation taken to avoid waiting is not free, and the slowest run is
liable to be the one that costs most to repeat.

Why some runs ran long is **unexplained**, and is deliberately left that way
here.
Four durations with no tested hypothesis do not support a mechanism, and
naming one would license a threshold through the back door.

- **Do:** compare the PR's latest commit timestamp against the run's
  `run_started_at`, and let that decide whether to cancel.
- **Do:** cancel promptly once the head has moved, since that run's verdict is
  already unusable and a dispatch is owed either way.
- **Do:** read a run past the historical maximum as evidence the baseline may
  be stale, and say which of the two readings you acted on.
- **Don't:** cancel a run whose head has not moved --- a verdict that arrives
  is valid, and discarding it costs a full round.
- **Don't:** draw a duration threshold from this workflow's own history; two
  runs here cleared the prior maximum by 1.8x and completed successfully.
- **Don't:** report a neighbours check as having established that a run is
  stuck.

(`Morrison-Lab/ai-config`, measured 2026-08-12, two runs of `claude-review.yml`
about an hour apart, same repo and same workflow.

| PR | run | head during the run | duration | action | outcome |
| --- | --- | --- | --- | --- | --- |
| #1395 | `31603739873` | **moved**, `4c5d71e6` -> `b11fe4a9` at `14:10:50Z` | 43.6 min | cancelled | correct; its verdict was already unusable |
| #1407 | `31604997356` | stable at `205967ad` | 35.8 min | held | correct; completed with two real findings, both confirmed fixed |

The run on #1395 started at `13:52:47Z` against `4c5d71e6`, and commit
`b11fe4a9` landed 18 minutes later, so the run spent its second half reviewing a commit
that was no longer the head.
The in-flight note on #1407 reasoned partly from a baseline --- "a median of
7.0 and a max of 19.4 minutes" --- and reached the right answer for the better
stated reason beside it, that "this head has not moved, so a verdict that does
arrive is valid at the current head and cancelling would discard it".

Durations are `updated_at - run_started_at` over the workflow's last 30 runs,
which is an upper bound on completion rather than `completed_at`; on the
slow run it overshoots the verdict comment's own timestamp by 16 seconds.

```bash
gh api "repos/Morrison-Lab/ai-config/actions/workflows/claude-review.yml/runs?per_page=30" \
  --jq '.workflow_runs[] | select(.conclusion=="success")
        | "\(.run_started_at) \(((.updated_at|fromdateiso8601)
          - (.run_started_at|fromdateiso8601))/60|floor) min \(.head_branch)"'
```

Over the 13 successful runs preceding `31603739873` that returns min 3.0,
median 7.6, max 19.4 minutes.
The two that cleared it are `31604997356` at 35.8 and `31606598676` at 27.6,
both `success`.
That slow run had neighbours at 9.0 and 11.7 minutes, both successful, so a
neighbours check would have called it anomalous.
The two costs are read from the PR's own cost comments, `$42.9192` on
`31604997356` and `$5.9109` on `31608602196`.)
