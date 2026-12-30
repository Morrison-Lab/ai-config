# What a separate reviewer requires

Split out of [`adversarial-self-review.md`](adversarial-self-review.md) (ai-config#6821).
That file says every self-review goes to a separate, adversarial reviewer.
This one holds what makes a reviewer separate, and what to do when the harness cannot dispatch one or the push guard cannot see its verdict.
[#4177](https://github.com/Morrison-Lab/ai-config/issues/4177) unregistered that guard (`hooks/no-push-without-self-review.py`) on 2026-10-01, so no push is denied for a missing verdict now.
The denial messages and the `ALLOW_UNREVIEWED_PUSH=1` remedy below describe the hook as it ran until then, and apply again only where it is registered.

**Its own context window.**
The near-miss is the pass performed in the same turn under a reviewer framing --- "now let me look at this adversarially" --- and it reads as compliance, because the prose that comes out is adversarial in tone and nothing in the output distinguishes it from a dispatched review.
The test is mechanical rather than tonal: an `Agent` call was made, or it was not.

**Foreground, not background.**
A background dispatch returns an agent id rather than a report, so the verdict is not the call's result and the work you are gating cannot wait on it.
This is the Agent tool's own criterion for `run_in_background: false` --- the very next action depends on the answer.
When the harness forces background execution (e.g. Remote Control active or background agent isolation), the tool result is an async launch stub (`agentId: ...` or `status: running`), and task `output_file` remains at 0 bytes while running.
Polling `output_file` for `Reviewed-Commit:` never matches while the subagent is in flight.
The verdict arrives only via a subagent hand-back message after the turn ends.
`hooks/no-unshipped-commit.py` stays quiet while a pre-push review of HEAD is in flight (ai-config#4109), allowing the turn to conclude cleanly so the background subagent can finish and deliver its report.

**One repository per dispatch.**
One report carries one verdict and one reviewed commit,
so a report covering several repositories cannot clear each push ([`self-review-verdict-mechanics`](self-review-verdict-mechanics.md)).

**Read-only.**
The reviewer reports; the author disposes.
A reviewer that can edit turns a finding into a silent fix, which loses the finding and the disposition together.

A read-only reviewer cannot check out the head under review either, so validators it runs in the default checkout judge `origin/main` instead of the pull request ([#4230](https://github.com/Morrison-Lab/ai-config/issues/4230)).

- **Do:** give the reviewer a worktree or clone already at the head (`git worktree add --detach <path> <sha>`), and name its path in the brief.
- **Don't:** brief a read-only reviewer with only `git diff origin/main...<sha>` and expect it to run validators on the pull request's tree.

**The full findings must outlive the reviewer.**
A subagent's report comes back as the call's own result, so prefer one.
A review sent to a separate remote session leaves its findings in that session unless it posts them.
One such review ended "7 blocking, NOT CLEAN" with no way to post, the pull request stayed green, and two of its findings were never recovered ([#3451](https://github.com/Morrison-Lab/ai-config/issues/3451)).

- **Do:** when a separate session is the only route, make posting every finding, or writing them to a file you can read, the last step of its brief.
- **Do:** check first that the session has a tool that can post.
  A `create_trigger` warning that the session stores no connectors means it has none.
- **Do:** treat a verdict whose findings you cannot read as not clean, and dispatch a fresh review.
- **Don't:** archive a review session before its findings are somewhere else.

**Freshly dispatched, not resumed --- and this applies per round, not just to the first one.**
"Its own context window" above rules out reviewing in the author's own turn.
It does not by itself rule out a second failure with the same shape: resuming the *same* reviewer session across rounds (`SendMessage` back to an existing subagent) instead of dispatching a new one each time.
A resumed reviewer keeps its own context window separate from the author's, so it still satisfies the first bullet.
What it no longer has is independence from **itself** --- a later round of a resumed reviewer is reading the diff with every earlier round's own conclusions already in its context, which is [`learn-from-review-findings`](learn-from-review-findings.md)'s convergence pattern happening *inside one reviewer* rather than across a series of different ones.
Findings-per-round on a resumed reviewer characteristically decline toward zero, and the decline is not evidence the diff has actually gotten cleaner --- it is at least partly the reviewer running out of things it has not already told itself are fine, the same steerable-narrowing mechanism ["Narrowing severity is evidence about COVERAGE, not about the defect population"](adversarial-self-review.md#narrowing-severity-is-evidence-about-coverage-not-about-the-defect-population) describes for a series of rounds generally, here concentrated inside a single reviewer's own memory rather than spread across dispatches.

This is the same failure ["The PR's own review history is rationale you cannot withhold"](adversarial-self-review.md#the-prs-own-review-history-is-rationale-you-cannot-withhold) describes, one layer more direct: there a *fresh* reviewer inherits the narrowing by reading about prior rounds in the artifact, while here the reviewer does not need to read about its own prior rounds because it remembers making them.

A resumed reviewer is not useless.
It is the right tool for a narrower job: confirming that the specific findings *it already raised* were actually fixed, where continuity of context is exactly what makes it efficient.
What it cannot do is supply the go/no-go verdict that gates a push or a merge, because that verdict needs to be checking the diff against the standards, not against its own earlier self.

- **Do:** gate a push or merge's go/no-go verdict on a freshly dispatched reviewer with no prior context on this diff, every round, not only the first.
- **Do:** use a resumed reviewer for the narrower job of confirming that findings it already raised were fixed --- continuity is an asset there.
- **Don't:** treat a resumed reviewer's declining finding count, or a "ready for merge" it restates after several resumes, as the gating verdict.
- **Don't:** read "an `Agent` call was made" alone as satisfying independence --- a resumed call was made and still fails this bullet.

(Measured 2026-09-18 on `fix/1601-baseline-tolerance-band` / [Lacaedemon/sparta#1603](https://github.com/Lacaedemon/sparta/pull/1603), reconstructed from the PR's own commit messages rather than from session-internal reviewer state, which is not recoverable after the fact --- so the quoted headline in each item below is a direct quote from that commit's own message, not a reconstructed round-by-round narrative layered on top of it.
Round 1 (commit `d8fbc397`): "Six findings from the pre-push adversarial review, all addressed."
Round 2 (commit `67b58d26`): "Three findings from the second adversarial review."
A later round (commit `631c9216`) names the contrast this section is about directly: "A fresh adversarial review, run without the previous rounds' context, found two real defects the context-carrying reviewer had passed over."
Another (commit `574c1fa2`) repeats the same shape: "A third reviewer, dispatched with no knowledge of the earlier rounds, found a real bug two previous reviewers had passed over."
Three further rounds each self-label as a numbered, independently-dispatched reviewer and each found more: a corrupt-but-present baseline unpacked without raising, so the old gate read it as "no baseline" and routed the run into the bootstrap branch instead of reporting it as corrupt (commit `e21f2a4e`, "Three findings from a fourth independently-dispatched reviewer").
Only the *average* of two benchmark runs was validated, so a `-1.0` raw run paired with a normal one would have averaged to a plausible positive value and been committed (commit `42b78526`, "Five findings from a fifth independently-dispatched reviewer").
And `math.isfinite` raised `OverflowError` on an integer too large to convert to `float`, crashing the very predicate written to absorb corrupt input (commit `3453e113`, "Three findings from a sixth independently-dispatched reviewer").)

**When a subagent wrote the change, the session that dispatched it dispatches the reviewer.**
A dispatched subagent often has no Agent tool, so it cannot launch a reviewer of its own.
Five writing subagents in one cloud session reported this on 2026-09-28 ([ai-config#4043](https://github.com/Morrison-Lab/ai-config/issues/4043)), and two more did on 2026-11-17 ([ai-config#5741](https://github.com/Morrison-Lab/ai-config/issues/5741)).
Each fell back to rereading its own diff or left the review owed, and the reviews the dispatching session then ran found real defects.
A harness can give subagents the tool, so this rule does not depend on whether yours does: the dispatching session owns the review either way.

- **Do:** end the subagent's brief at "push the branch and report the head commit and what you checked", then dispatch the reviewer on that commit yourself.
- **Do:** treat the pull request as not clean until that review is back.
- **Don't:** brief a subagent to "dispatch an adversarial review and fix findings until clean".
- **Don't:** accept the subagent's own reread as the adversarial review.

**No Agent tool, or no reviewer registered here?**
A separate CLI is the same move and a stronger one ---
[`delegate-to-codex`](../../skills/delegate-to-codex/SKILL.md),
[`delegate-to-opencode`](../../skills/delegate-to-opencode/SKILL.md),
or [`adv`](../../skills/adv/SKILL.md) (`pre-push-review.py`).
`adv` auto-detects and excludes the active agent harness
from rotation via session environment variables;
specify a target directly (`--engine <name>`)
or pass `--exclude-engine cursor` in alternate mode
until headless cursor dispatch is enabled.
The `adversarial-reviewer` persona also lives at `.claude/agents/` and `.opencode/agents/`, which are project agents: a session rooted in another repo may not be able to resolve it at all ([ai-config#1921](https://github.com/Morrison-Lab/ai-config/issues/1921) tracks shipping it alongside the guard).
The plugin does not close that gap either: its root is the ai-config repository root, which ships `skills/`, `commands/` and `hooks/hooks.json` and no `agents/` directory (checked at `c7201140`, 2026-09-15), so a consumer repo installs the guard and none of the personas it names.

**In that repo, use the fallback the guard already admits, and get its two conditions right.**
`no-push-without-self-review.py`'s `FALLBACK_AGENT_NAME` accepts `general-purpose`, `general`, `reviewer`, `code-reviewer`, `research` and `self` (with an optional `-`, `_` or space inside the two-word spellings), but only when the dispatch's own prompt matches `REVIEW_PROMPT_RE` --- `adversarial review`, `adversarial self-review`, `pre-push review`, or `self-review`, again with an optional separator.
"Review this adversarially" satisfies a reader and not the regex.
The report then has to meet the verdict-line contract, which "A verdict phrase separated from its heading by a line break is no verdict" and "Structured review data (JSON payload)" in [`self-review-verdict-mechanics.md`](self-review-verdict-mechanics.md) state between them.

**Read which denial you got: the two messages fail at different stages, and the second has three causes.**
"No `adversarial-reviewer` subagent or recognized external reviewer ... was dispatched" means the dispatch was not recognized --- wrong persona name, or a prompt the regex missed.
"An `adversarial-reviewer` subagent was dispatched, but no verdict came back as that call's own result" means it *was* recognized and no verdict was extracted: a background dispatch, an errored result, or a verdict line that does not match that contract.
A missing `Reviewed-Commit:` is not one of them --- that has its own message, about a clean verdict that does not say which commit it read.
Where you chose to background the dispatch, the guard's own message gives the fix and it is a foreground re-dispatch.
Where the harness backgrounds it regardless --- #3045's two variants, below --- re-dispatching changes nothing and the `ALLOW_UNREVIEWED_PUSH=1` route below is the remedy.

- **Don't:** reach for `ALLOW_UNREVIEWED_PUSH=1` on the second message from a foreground dispatch that returned a report.
  It says the report was read and no verdict was found in it, which is a formatting fix, not a case where the guard cannot see a verdict at all.

(Measured on ucdavis/lbt, 2026-09-15, with the plugin enabled.
Dispatching `adversarial-reviewer` returns an errored result reading "Agent type 'adversarial-reviewer' not found.
Available agents: claude, claude-code-guide, Explore, general-purpose, Plan, statusline-setup".
The session's `general-purpose` fallbacks were refused anyway, on both messages, and pushed under the override.
Diagnosed in the same session by the step this file prescribes below.
One prompt opened "You are an adversarial reviewer" and nothing else in it named the review, which `REVIEW_PROMPT_RE` misses because the word does not end at `review`, so that dispatch was never recognized at all.
The prompts that were recognized produced reports with no `Verdict:` line in them: `read_latest_review` over that session's JSONL returns `(None, None, True)`, and `grep -c Reviewed-Commit` on the same file returns 0.
Both are the brief rather than the guard, which refused correctly each time.
A fallback dispatch has to name the review in words the regex matches, and has to *ask* for the verdict and fingerprint lines, because a persona file supplies them and a `general-purpose` prompt does not.)

**A subagent cannot discharge this guard at all, and the reason is where the transcript lives.**
Measured 2026-09-15 in the Claude Code desktop harness: an `Agent` dispatched *by a subagent* writes both the call and its report to `<session>/subagents/agent-<id>.jsonl`, while the guard reads the session JSONL at the top level.
Every conforming review of one branch, the clean one included, was reachable only through those per-subagent files, with `grep -c Reviewed-Commit` on the session transcript returning 0.
So the clean verdict exists, is about the right commit, and is unreadable to the guard by construction.
This is not #3045, whose dispatch never returns synchronously.
Here it returns synchronously to the subagent, which is not who the guard is reading, so it joins the cases below where the guard cannot see a verdict rather than the formatting case.
Note which denial that produces: with no top-level dispatch, `saw_reviewer_call` is false, so it is the **first** message, and the Don't above does not bite.
A subagent that reviews before pushing takes the override, and says in its report which reviews produced which verdicts and where they live.

Note what that CLI fallback does to the pre-push guard, since the two rules meet here and pull opposite ways.
A CLI's verdict never becomes an `Agent` call's `tool_result`, so the guard cannot see it however real the review was.
Prefix the push itself with `ALLOW_UNREVIEWED_PUSH=1` there, and say in the same reply which reviewer produced the verdict and why the subagent route was unavailable --- the override covers a push whose verdict the guard cannot check, not only a push with nothing to check.
The same applies to a session whose reviewer is registered from a stale definition, which is the case on any rollout of a change to the persona itself.
Where no second context is reachable at all, say so in the review itself rather than letting an inline pass be reported as a dispatched one.
Post it on the pull request too, before the CI review runs: that no separate review happened and why, what you checked yourself, and the two or three claims that you are least able to judge in your own work.
On one pull request where six subagent launches in a row failed as overloaded, the CI reviewer read such a comment and then checked every factual claim against its source ([ai-config#2094](https://github.com/Morrison-Lab/ai-config/issues/2094)).

**A harness that always backgrounds the `Agent` tool is a fourth case where the guard cannot see a verdict it should, alongside no reviewer being registered, a stale reviewer definition, and a subagent's own transcript above --- and the guard's partial fix for this one has a specific extraction bug.**
[`ai-config#3045`](https://github.com/Morrison-Lab/ai-config/issues/3045) tracks the general case: a harness whose `Agent` dispatch never returns synchronously, so the guard's own "dispatch in the foreground" remedy is unfollowable.
That issue's own report is one manifestation --- `run_in_background: false` explicitly set, and the dispatch still backgrounded.
A second, distinct manifestation is a harness whose `Agent` tool carries no `run_in_background` field in its schema at all, so there is nothing to set.
Confirmed directly for one Claude Code CLI session, not asserted as true of "Claude Agent SDK sessions" generally, since #3045's own report came from a session where the field did exist.
Both produce the identical symptom --- "Async agent launched successfully" with an agent id, and the verdict arriving later as a task-notification --- from different causes, and both are the same shape as [`memories/antigravity.md`](../../memories/antigravity.md)'s "Asynchronous subagent dispatch and pre-push self-review (`invoke_subagent`)" entry for Gemini CLI's `invoke_subagent`, which predates and independently confirms this is a cross-harness pattern rather than one build's quirk.

`read_latest_review()` in `hooks/no-push-without-self-review.py` already has a partial fix for exactly this: the "Genuine task notifications from tracked background reviewer dispatches" block, added by #2820 (closing #2544) on 2026-09-01, two days before #3045 was filed.
It tries to recover a task id from the dispatch's own tool result, then matches a later task-notification against that id and parses its text for a verdict.
The recovery step tries `json.loads()` first, and on failure falls back to a regex requiring the literal key `task[-_ ]?id` or `conversationId`.
One session's tool result read `agentId: a29a955ac15b38f72`, which matches neither alternative, so the id was never captured, the later notification never matched, and the guard refused the push on all four dispatches in that session despite each one returning a genuine, independently verified verdict.
Reproduced directly:

```python
re.search(r"\b(?:task[-_ ]?id|conversationId)[:=]\s*[`\"']?([\w-]+)",
           "agentId: a29a955ac15b38f72", re.I)
# -> None
```

Posted to #3045 with a proposed one-line fix: widen the key alternation to include `agentId`.

Until that lands, the remedy is the CLI-fallback one given above: run the review (the async dispatch still produces a real report, just not as the call's own synchronous result, and the guard's automatic matching cannot yet recover it either), confirm the reported `Reviewed-Commit` matches what the push will actually ship, and use `ALLOW_UNREVIEWED_PUSH=1` on the push itself, stating in the same reply which review produced the verdict and that the harness's dispatch could not satisfy the guard's own foreground check.
Re-dispatching the same reviewer again on the theory that a different `run_in_background` phrasing will change the outcome does not.
On the field-absent variant there is no field to change, and on #3045's own variant the harness ignored the field once already.

(Diagnosed 2026-09-14, driving `Morrison-Lab/ai-config#3684`: four `Agent` dispatches to `adversarial-reviewer` in that session, each with `isolation: "worktree"`, all returned "Async agent launched successfully" with no `run_in_background` field available on the call to begin with.
Each review's full report arrived only via a later task-notification, and each push attempt was refused until `ALLOW_UNREVIEWED_PUSH=1` was used on a push whose `Reviewed-Commit` matched the final CLEAN verdict's head.)

**The other, original #3045 manifestation --- `run_in_background: false` explicitly passed, and the dispatch still backgrounded --- recurred again on the same variant it was first reported under.**

(Diagnosed 2026-09-26, driving `Morrison-Lab/ai-config#4013`: three separate `Agent` dispatches to `adversarial-reviewer` in one session, each with `run_in_background: false` set on the call, each came back an async `agentId` rather than a synchronous result.
This is the field-present variant, not the field-absent one #3684 recorded above: the field existed, was set to the value that should have forced a synchronous call, and the harness ignored it three times in a row.
Confirming that both variants keep recurring independently, rather than one having been a one-off, is the point of recording this instance: `ALLOW_UNREVIEWED_PUSH=1` was used twice in that session with the review's own verdict and `Reviewed-Commit` stated in the same reply, per the remedy given above.)

**Remote Control and background agent isolation deliver the report as a hand-back message.**

(Diagnosed 2026-09-28/29, driving `Morrison-Lab/ai-config#4109`: on Windows under Claude Code with Remote Control active, every `adversarial-reviewer` launch through `Agent` returned an async-launch stub rather than the synchronous report, even with `run_in_background: false` explicitly passed and `isolation: "worktree"`.
The task's `output_file` stayed at 0 bytes while running, so polling it for `Reviewed-Commit:` never matches.
The report arrives only as a subagent hand-back message after the turn ends.
`hooks/no-unshipped-commit.py` was updated to recognize in-flight pre-push reviews of HEAD, staying quiet to allow the turn to conclude and let the subagent complete reactively rather than deadlocking against `no-push-without-self-review.py`.)

**Cursor Cloud has a subagent dispatch.**
On Cursor Cloud, when the session's `Task` tool lists
`adversarial-reviewer`, that is the dispatch
(measured 2026-08-25 PDT on a Grok conductor).
If `Task` is absent or does not list that persona,
that is the CLI-fallback case above.
Morrison-Lab/ai-config's Cursor adapter does not run
`no-push-without-self-review.py`,
so `ALLOW_UNREVIEWED_PUSH=1` does nothing for the adapter
under any reviewer
(see [`memories/cursor.md`](../../memories/cursor.md)).
Call `parse_report()` from the worktree's `hooks/no-push-without-self-review.py`
on the report recovered from the child's transcript
when the worktree hook script exists
(see [`memories/cursor.md`](../../memories/cursor.md)).
Do not import `~/.claude/hooks/`:
it is a different revision from the branch under review.
When the three-dot diff includes
`hooks/no-push-without-self-review.py`,
also parse with `origin/<default-branch>`'s copy, or obtain a CLI review.
If the worktree script is missing, obtain a CLI review.
Do not push unless the verdict is `clean` and the
fingerprint prefix-matches HEAD.
If there is no fingerprint
(including a stale-registered persona),
obtain a CLI review.
The empty `pr-on-claim` `--allow-empty` branch has no report to parse:
do not invent one,
do not refuse that push for lack of a verdict,
and say in the reply that the carve-out was used.
The carve-out is `git rev-list --count origin/<default-branch>..HEAD`
equal to 1 and `git diff --quiet HEAD^ HEAD` exit 0
in the checkout whose push follows.
Exit 1 means a diff; exit 128 means the command failed.
Both conditions passing is the `--allow-empty` pr-on-claim commit.
`git diff origin/<default-branch>...HEAD` empty
in the checkout whose push follows is tree equality,
not "this branch carries nothing".
A net-zero tree of other commits is not the carve-out.
If the dispatch errored, produced no report,
or produced a report whose fingerprint cannot be recovered
(including a stale-registered persona),
obtain a CLI review,
write that reviewer's report to a file under `/tmp`,
and call `parse_report()` on that file.
Where an older install still registers the native guard,
the prefix is that guard's escape,
though it does nothing for the adapter.
