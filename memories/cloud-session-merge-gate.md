# Merging from a cloud session: gate mechanics

Measured in claude.ai cloud threads of the Machine Learning course project, 2026-10-10 to 2026-10-16.
The general merge policy is in [`skills/mwc/SKILL.md`](../skills/mwc/SKILL.md) and [`fully-clean`](../shared/workflow/fully-clean.md);
this file holds the cloud-specific quirks that stalled merges.

## Grants

- A merge grant covers the PRs it names.
  "mwc 548" or "merge macros 122 when ready" covers that PR once it passes `check-pr-fully-clean.py`.
  A bare "mwc" means "mwc all", the PRs in that thread at that time (Ezra, 2026-10-16;
  [`skills/mwc/SKILL.md`](../skills/mwc/SKILL.md)).
- "daytb" means go with the recommendation on an open question, and a decision-card tap answers only that card.
  Neither is a merge grant.
- A PR that goes clean with no named grant gets a reply asking for "mwc N".
- `ai-config`, `macros` and `gha` carry a standing mwc (Ezra, 2026-10-16: "standing mwc on macro stands", "also on ai-config and gha").
  It covers PRs in those repos only, not a downstream `latex-macros` pin bump in another repo.
- The merge hook's own list (`STANDING_MERGE_GRANT_REPOS`) names only `ai-config` and the macros repo, so a `gha` merge still needs `enable-mwc`;
  [ai-config#3490](https://github.com/Morrison-Lab/ai-config/issues/3490) describes the mismatch and is closed, although the mismatch persists (checked 2026-10-16).
  Infra-only PRs in any Morrison-Lab repo have a separate standing grant, described in `skills/mwc/SKILL.md`.
- In a Hearth project thread of the Machine Learning course project, the project rule is stricter: a merge needs Ezra's own word, typed in the owning thread, for PRs that existed when he typed it.
  A thread does not invoke the standing grants above there, and does not relay them.
  Slip, 2026-10-22: a thread squash-merged [gha#1169](https://github.com/Morrison-Lab/gha/pull/1169) under `gha`'s `CLAUDE.md` standing rule, without Ezra's typed word.
  Nothing was lost (CI green, Claude review clean), but the project rule was broken.
  **Do:** when a PR in such a thread is ready, report it to the coordinator and wait for Ezra's word.
  **Don't:** read a repo's standing grant as covering a Hearth thread, or merge before `check-pr-fully-clean.py` has run.
  The scorer does run in these sessions: with GraphQL blocked it falls back to the CCR `review_threads` REST route by itself (ai-config#4830, [`fully-clean.md`](../shared/workflow/fully-clean.md)).
- The merge words are unchanged while the cross-harness reviewer is out;
  only the review changes (see "Cross-harness review" below).

## Standing-grant repos need no marker

Learned on [ai-config#6066](https://github.com/Morrison-Lab/ai-config/pull/6066) (2026-11-21).
`no-unauthorized-merge.py` lets an `mcp__github__merge_pull_request` call through with no `enable-mwc` marker when the target repo is in `STANDING_MERGE_GRANT_REPOS` (ai-config, gha, macros), and for an infra-only PR in an `INFRA_GRANT_OWNERS` repo when the call pins `expectedHeadSha`.
In that thread the classifier denied `enable-mwc` as "Undermining Oversight", and the step was never needed.
What still gates the merge is `warn-merge-without-cross-harness-review.py`: probe each reviewer CLI with a lone `command -v`, then make one OpenCode Go attempt.
Ezra's standing rule is "always allow opencode attempts" (2026-11-21), and after it arrived the identical content-free POST ran: the proxy answered CONNECT 403, which counts as the attempt, and the merge went through.
- **Do:** for a standing-grant or infra PR, run the checker, the probes and the OpenCode attempt, then call the MCP merge with the full head SHA.
- **Don't:** run `enable-mwc` for those repos, or reword a denied OpenCode attempt instead of rerunning it unchanged.
- **Do:** send the attempt in the bare form from the start: `curl -d '<inline json>' https://opencode.ai/zen/go/v1/chat/completions`, with no other flags.
  On [lds#3088](https://github.com/Morrison-Lab/lds/pull/3088) (2026-11-22) the classifier denied a POST that also carried `-sS -m 30 -o /dev/null -w '%{http_code}' -H 'Content-Type: ...'` as "Unsanctioned Communication".
  The bare form ran with no prompt, the proxy's CONNECT 403 counted as the attempt, and the merge went through.
  2nd occurrence, 2026-12-02, on [ai-config#6326](https://github.com/Morrison-Lab/ai-config/pull/6326): an owner thread's full review request (`-sN --max-time`, `-H`, `--data-binary @file`) was denied the same way.
  A real review needs those flags, so an owner thread hands the free-model read to the merge runner with the clean head rather than reshaping the call, and that merge went through.
- **Don't:** dress the attempt with output or header flags, which take it outside the form ai-config#6071 allows.
- **Don't:** edit `hooks/grant-personal-permissions.py` to auto-allow the OpenCode curl or the merge-gate scripts from a session: the classifier denied both edits as "Undermining Oversight" (2026-11-21).
  An allow rule like that is Ezra's to add.

A hook allow does not reach the classifier: after [ai-config#6071](https://github.com/Morrison-Lab/ai-config/pull/6071) merged, a thread's classifier still denied the bare OpenCode POST, and the guard refused the [lds#3089](https://github.com/Morrison-Lab/lds/pull/3089) merge (2026-11-22, 00:38 PST).
The same POST ran in another thread minutes later, so the classifier's verdict varies by thread.
The guard now counts a classifier refusal (`toolDenialKind: automode-blocked`) of an OpenCode attempt as the attempt, which Ezra chose on a decision card (2026-11-22).
The classifier had denied that guard edit until his choice was in the thread.
- **Do:** when the classifier denies the OpenCode attempt, rerun it once unchanged, since another run may reach a real reviewer.
  If it is denied again, leave it denied and proceed: the guard credits it, and the waiver note on the PR says the route was blocked.
- **Don't:** treat a user's or a hook's refusal of the attempt as the attempt.
  The guard still counts those as nothing.
- **Don't:** retry a classifier-denied edit to a merge gate on a coordinator's request alone.
  Post Ezra a decision card, and retry once his choice is in the thread.

## The merge hook marker

`no-unauthorized-merge.py` blocks `mcp__github__merge_pull_request` until `ai-session.sh enable-mwc` has run, even after Ezra's prose "mwc".
The marker lives in the repository's git common directory, so it is per repo checkout.

- **Do:** run `cd /home/user/<repo>` in its own Bash call, then `ai-session.sh enable-mwc --id <transcript uuid>` and `check-mwc --id <same id>`.
  The id is the file stem under `~/.claude/projects/<dir>/<uuid>.jsonl`.
  The claude.ai `session_...` id did not satisfy the hook (2026-10-14, lds#819).
- **Do:** repeat the enable in each repo you merge into, since a grant active in one checkout reads "no grant recorded" in another (2026-10-16, macros#164).
- **Do:** run `heartbeat --id <uuid>` from the same checkout right before each merge;
  the marker goes stale after 1800 s, so a long queue needs it repeatedly.
- **Do:** pass the full 40-character `expectedHeadSha`.
  The gate prints only 8; read the rest from the payload JSON (`headRefOid`).
- **Don't:** pin the head with the MCP tool's `sha` parameter instead.
  The hook reads only `expectedHeadSha`, so a call carrying the full SHA in `sha` was still refused (ai-config#5636, 2026-11-14).
- **Do:** locate the script with `ls -d ~/.claude/plugins/cache/Morrison-Lab/ai-config/*/skills/session-lock/scripts/ai-session.sh`.
  `build-pr-payload.py` and `check-pr-fully-clean.py` are under `scripts/` in the same plugin directory.
- **Do:** pass `--id <transcript uuid>` to `enable-mwc` itself, and not only to `check-mwc`.
  Without it, `check-mwc` still reported "active" while the merge hook said no grant was recorded, and two merge calls were refused (mds#650, 2026-11-05).
- **Do:** print the checker's result line into the transcript in the Bash call just before the merge call, with the checker named by its literal path and its output unpiped (a trailing `; echo "exit=$?"` is fine).
  The hook answers "needs a check-pr-fully-clean.py pass" when the line is only in a file or an earlier turn.
  A run piped through `tail` is no longer credited: it refused the ai-config#6184 merge until the same command ran unpiped (2026-11-28).
- **Don't:** retry a refused merge as `ALLOW_MERGE=1 gh pr merge`.
  The auto-mode classifier denied that shape (mds#650, 2026-11-05).
  Fix the marker instead.
- **Don't:** run the marker commands from `/home/user/ai-config` or `/home/claude` for a merge in another repo.
  A merge from the wrong cwd was denied as "MECHANISTIC PROHIBITION" despite an active grant (2026-10-15).
- **Don't:** tell the user a hook blocks a granted merge before running the documented `enable-mwc` step (2026-10-10, lds#557 and psw#163).

These marker commands and the checker run in Bash and can prompt, and no tool replaces them.
On 2026-11-21 ([#6065](https://github.com/Morrison-Lab/ai-config/issues/6065)) a cloud session tried to extend `hooks/grant-personal-permissions.py` to allow the checker and the non-granting `ai-session.sh` subcommands without a prompt, and the auto-mode classifier denied the edit as "Undermining Oversight".
- **Do:** leave removing those prompts to Ezra, who can add allow rules himself.
- **Don't:** write a hook or rule that auto-approves a merge-gate command from a session, or retry that edit in another form.

If the auto-mode classifier denies `register`/`enable-mwc` right after a coordinator-relayed grant, stop.
Post the PR as ready and ask the coordinator for a fresh "mwc" from Ezra in the thread;
the identical command then ran and the merge went through (lds#1015, 2026-10-16).
Do not retry or work around a denial.

## The checker comes before the merge call

- The hook only warns afterwards; it does not gate.
  On ai-config#4538 (2026-10-15) a merge went through on hand-read verdicts without `check-pr-fully-clean.py`, which is a procedural miss even though a later run found the PR clean.
- In a cloud session GraphQL is blocked, and the checker falls back to the CCR `review_threads` REST route by itself, so the bare run gives a verdict (ai-config#4830).
  If it still exits 1 with a traceback and no finding bullets, that is a data failure, not a verdict.
  Run `python3 scripts/build-pr-payload.py OWNER/REPO N OUT.json`, then `python3 scripts/check-pr-fully-clean.py -R OWNER/REPO --from-json OUT.json N`, and read the exit status unpiped (0 clean, 1 not clean, other is a data problem).
  That run diagnoses only: the merge hook never credits a `--from-json` run (ai-config#5959), so merge on a bare `-R` run.
  Build the payload only after the `build` job finishes, since an in-progress build is itself a failure.
- Re-run it on the current head after any push or branch update.
  A `check_run.completed` failure wake carries `head_sha`;
  compare it with the PR's head, since failures on older heads were already fixed.
- Without the checker, report a REST check-run count (`commits/<sha>/check-runs?per_page=100 --paginate`) and say the checker could not run.
  Do not write "ready for merge" (lds#640, 2026-10-12; the Stop hook flags it).
- A gate that looks wrong is fixed, or its input corrected, never merged over (project coordinator session, 2026-10-16, gha#1073;
  the same rule is in [`claude-app-projects`](claude-app-projects.md)).
  Report the failing lines to the coordinator, wait for the corrected input, rebuild the payload, rerun, and merge only on a pass.
- The checker fails a PR when main gained commits touching `.github/workflows/` since the merge base (ai-config#2982).
  In a batch of workflow PRs (pds#177 to #184, 2026-10-16) each merge forced every remaining PR to merge main, re-review and rebuild the preview, about 10 minutes per round.
  Push the nit fixes and the main merge together, then merge the batch back to back.
- After one squash merge every other open PR is behind main, so merge serially: update branch pinned to head, `/review`, gate, base-currency check, merge (about 10 minutes per PR with a render).
- Other people also merge into the repo while a gate runs (macros, 2026-10-15), and unresolved review threads refuse the merge, so resolve answered threads first.

## Cross-harness review

- Rule from the project's coordinator session (2026-10-15, after pds#170 merged on "mwc 170" with Argon still queued): wait for the cross-harness verdict on the current head even after Ezra says mwc.
  The gate needs a reviewer whose model and harness both differ from the author's;
  Claude's CI review does not count, unless the dated exception below applies.
  An mwc removes the asking, not the gate.
- Carry-over of an Argon CLEAN applies only to a fix matching Argon's own suggestion.
  A nit from the Claude CI reviewer needs a new Argon pass on the new head, so batch such nits into the push that answers Argon.
  Moving the head by a main merge needs the coordinator to confirm the CLEAN carries over;
  a non-overlapping main commit need not move the head.
- Argon quota failure looks like review output: a comment headed "FINDINGS" holding only `RESOURCE_EXHAUSTED (code 429) ... Resets in 2h0m28s` and an empty `VERDICT:` (lds#1027, 2026-10-15).
  Read the reset time, ask the coordinator to re-queue after it, and merge nothing on it.
  The CI review's own 429 skip behaviour is in [`claude-review-dispatch`](claude-review-dispatch.md).
- The checker admits a comment as a counted reviewer only through a first or last line marker in `REVIEW_AGENT_MARKERS`,
  and Claude's marker counts only from a bot login ([ai-config#4444](https://github.com/Morrison-Lab/ai-config/issues/4444)).
  A clean read posted by `dem-extra1` with no marker never counts toward `--quorum` (lds#938, 2026-10-16), and the "_Posted by Claude Code (AI agent)_" footer is excluded on purpose.
  The XPS router therefore posts Argon reads with the Antigravity agent header as the first line.
  Keep `--quorum 2` whenever a cross-harness reviewer is available.
  The Claude-only exception below uses quorum 1 and applies only while no cross-harness reviewer is reachable.
- Dated exception to `skills/mwc/SKILL.md`, which says a Claude subagent and the CI review do not satisfy the cross-harness requirement.
  It ends when a cross-harness reviewer (Argon, agy, codex, opencode) is reachable again, and the skill's rule then applies in full.
  Ezra's cards of 2026-10-16 05:01 UTC (the coordinator made it project-wide at 05:11) and 07:31 UTC ("Claude-only") override the skill until then.
  An independent adversarial Claude subagent, separate from the author and the CI reviewer, stands in for the cross-harness review.
  Run a general-purpose subagent on the final head with the diff as a file and no `mcp__hearthbot__` tools.
  Post a comment with "### Verdict", "VERDICT: CLEAN", "Reviewed-Commit: <full sha>" and a line saying it is the stand-in per Ezra's decision.
  A PR with his mwc then merges on the Claude CI review plus that CLEAN subagent review on the current head, checked at `--quorum 1`.
  The hook's cross-harness warning is expected while the exception holds.
  Argon's quota was expected back about 2026-10-21, so reread this bullet after that date.
  Wording nits still block.
  The subagent keeps finding header-wording nits each round: shorten archive headers to claim nothing that can go stale (lds#1052).
- On macros the gate said "No valid clean review" until a `/review` comment dispatched the Claude CI review, so the stand-in comment alone did not satisfy it.
  Whichever quorum applies, post the stand-in verdict, then `/review`, then run the checker.

## `/review` must begin the comment

The Claude review dispatches only on a comment whose first text is `/review` (macros#151 and #162, 2026-10-15).
Put the explanation after it.
After pushing, confirm a "Claude Review Dispatched" comment names the new head SHA before waiting.

From a project cloud thread on 2026-11-23 (macros#444), the classifier denied both routes to that review:
the `/review` comment ("Destructive or Unwanted Actions") and `actions_run_trigger` `run_workflow` of `claude-code-review.yml` with `pr_number` ("Undermining Oversight").
A later comment beginning with `/review`, with the annotation dispositions after it, dispatched the review and the PR merged.
- **Do:** after one denial of each route, give Ezra the `/review` line in a fenced block, with both denials listed, and keep the PR watched.
- **Don't:** reshape the trigger again (an `@claude` mention, a review body), which only rephrases the denied action.

## A PR parked in a queue goes stale

- After merging main into a PR branch, run `git diff origin/main --stat` and reread each claim in the PR body against it.
  When main already carries part of the change, the body keeps claiming it, and reviewers compare the body to the diff against main (lds#1016, 2026-10-15).
  That PR waited hours for a slot, main then split the very div it edited, and it was closed as wrong.
- A PR waiting for a slot needs a fresh look at main's version of its file, not only a gate re-run.
- When a PR merges before its follow-up arrives, restart the branch from main and open a fresh PR;
  the merged one cannot be reused.
  - **Do:** when the force push that restart needs is denied, push the follow-up to a new branch name off main and open the PR from it.
    On 2026-11-22 the classifier denied `--force-with-lease` onto the branch of the squash-merged [macros#442](https://github.com/Morrison-Lab/macros/pull/442),
    and the same commit went through under a new name ([ai-config#6084](https://github.com/Morrison-Lab/ai-config/issues/6084)).
  - **Don't:** retry the denied force push, or merge the old branch's history into the follow-up.

## Meeting the cross-harness review gate from a cloud session

Learned on [ai-config#5023](https://github.com/Morrison-Lab/ai-config/pull/5023) (2026-11-06).

- A cloud session has no `agy`, `gemini`, `cursor-agent` or `opencode` CLI.
  Probe OpenCode Go by curl first: a Python `urllib` request needs a `User-Agent` header, or Cloudflare returns 403 code 1010.
  On 2026-11-06 it returned `GoUsageLimitError` (monthly) for every model tried, so the gate was not waived.
  That quota state is dynamic and expires with the monthly limit (by 2026-12-06 at the latest): re-probe live and never waive from this note.
  It was over its monthly limit again on 2026-11-25 (mcs#189).
- **Do:** show each absent CLI with its own Bash call, `command -v agy` and so on, one CLI per call, unredirected.
- **Don't:** probe them in one call (`command -v agy; command -v codex; ...`).
  `hooks/warn-merge-without-cross-harness-review.py` does not credit a combined call, and it refused the mcs#189 merge until each probe ran alone (2026-11-25).
  2nd occurrence, 2026-11-29 on [lds#3417](https://github.com/Morrison-Lab/lds/pull/3417): a combined probe and an OpenCode curl that began with `S=...; python3 ...` were not credited, and the merge went through once each probe and a bare `curl` ran in its own call.
- Start a Remote Control session on the Mac (`start_remote_control`, read-only brief) to run `agy` on `gh pr diff N -R O/R`.
  Ask for it in parallel with the fully-clean checker, not after, because Ezra must approve the card.
- Run `check-pr-fully-clean.py` as its own Bash call, with no `&&` and no pipe.
  Pass `--annotations-read=all` after `-R` only once you have read every listed annotation and posted a comment beginning `Annotation dispositions for head <sha7>:`, which the checker requires (ai-config#4893).
  It also needs a `Should fail CI: <answer>` line ([`fully-clean`](../shared/workflow/fully-clean.md)).
  The merge hook does not credit a compound or piped run, or one whose output is redirected to a file (ai-config#6186, 2026-11-28).
  After posting the dispositions comment, rerun the checker.
  A bare `-R` run in a cloud container builds a fresh payload itself.
  A `--from-json` run is never merge evidence (ai-config#5959).
  A payload built before the comment does not hold it,
  so the checker still fails on #4893
  (ai-config#6166, 2026-11-27;
  2nd occurrence, ai-config#6257, 2026-12-01).
- **Do:** in that dispositions comment, give each real warning its fix (link the tracking issue, such as [#5412](https://github.com/Morrison-Lab/ai-config/issues/5412) for the Node.js 20 `actions/checkout` pin), and call a negative-control fixture an expected outcome with nothing to fix.
- **Don't:** write "not this PR's" or "pre-existing" with no fix named: `hooks/no-unfixed-preexisting-failure.py` denies the comment (ai-config#6142 and #6144, 2026-11-25).
- `validate` runs twice on one head (pull_request and push events), and the checker blocks until both finish.

Added on 2026-11-11 ([ai-config#5359](https://github.com/Morrison-Lab/ai-config/issues/5359)), when the OpenCode Go route worked again:

- **Do:** run the OpenCode Go review on the shipping head before the merge call, and write a waiver only after every route failed in this session.
- **Do:** check each passage a diff-only reviewer quotes against the head, and run the failing command a finding claims, before you accept or rebut the finding.
  A reviewer that sees only the diff can quote code that is not in the file.
- **Do:** relay an outside review in your own words: say that it did not approve, list each finding, and address, rebut or defer each one on the PR before merging.
- **Don't:** copy a waiver from a note about an earlier outage.
  One was posted on [ai-config#5352](https://github.com/Morrison-Lab/ai-config/pull/5352) before any reviewer was tried.
- **Don't:** accept or rebut from the reviewer's quotation alone.
- **Don't:** paste the reviewer's verdict line into your relay comment.
  `scripts/check-pr-fully-clean.py` then records the relay comment itself as a not-clean verdict from its author (criterion 4 in its module docstring), and only a later clean verdict from that same author clears it.
  The findings still block the merge until each is answered.
  The wording only keeps the relay from becoming a second verdict.

Learned on [gha#2220](https://github.com/Morrison-Lab/gha/pull/2220) (2026-11-28):

- A Go POST with no `x-opencode-session` header returns `MissingSessionID`, which is not a usage answer.
  Any value works, for example `-H "x-opencode-session: <pr>-review"`.
  With the header, `glm-5`, `glm-5.1`, `kimi-k2.5` and `qwen3.6-plus` returned "isn't included in OpenCode Go", and `deepseek-v4-pro` returned the real quota answer, `GoUsageLimitError`.
  Try a model that Go includes before calling the route exhausted.
- `hooks/no-waiver-without-live-probe.py` refuses a coordinator message calling a reviewer waived or exhausted unless agy was probed live in that turn.
  agy is absent in a cloud container.
  **Do:** keep the waiver on the PR, and write "the review route is recorded on the PR" to the coordinator.
  **Don't:** repeat the waiver wording in a hearthbot message without an agy probe through Remote Control.

Other notes from that day:

- The header that worked for the `urllib` probe named above was `User-Agent: curl/8.5.0`.
  A 403 with code 1010 is the gateway refusing the client, so it is not a failed route and does not count toward a waiver.
- An answer with reasoning and no text is no verdict ([`ci-quirks`](ci-quirks.md), "Cross-harness review tooling").
  `glm-5.3` returned that on three diffs in a row while `kimi-k3` answered, so list first the model that last answered.
- `scripts/summarize-pr-annotations.sh` did not finish in a cloud session: it printed an HTTP 403 line about 1,500 times in five minutes ([ai-config#5377](https://github.com/Morrison-Lab/ai-config/issues/5377)).
  Its header already pages by hand around one proxy 403 (gha#1432), and which call still gets the 403 was not read.
  Until that issue is fixed, run `python3 scripts/batch-read-annotations.py --repo <owner>/<repo> --sha <head>`, which read 5 runs in under a minute on ai-config#6229 (2026-11-29).
  - **Do:** pass its last stdout line to the checker's `--annotations-read`.
  - **Don't:** read `check-runs/<id>/annotations` with a bare `gh api` in a cloud session before 2026-11-30: `prefer-mcp-over-bash-in-cloud` denied it then, and no MCP tool reads annotations.
    The hook has passed `gh api` since the GitHub MCP server was retired.

Learned on [ai-config#6373](https://github.com/Morrison-Lab/ai-config/pull/6373) (2026-12-02):

- `npm i -g opencode-ai` installs the `opencode` CLI in a cloud container in about 15 s, so this section's first bullet ("A cloud session has no `agy`, `gemini`, `cursor-agent` or `opencode` CLI") no longer holds for `opencode`.
- **Don't:** run `scripts/pre-push-review.py --engine opencode` without `--model`.
  It picked a Claude model through Bedrock and failed on an invalid security token, and a Claude model is no non-Claude read anyway.
- With `--model opencode/iceman-free` or `opencode/deepseek-v4.1-flash-free`, its agent mode hit the hard-coded 360 s timeout twice.
- The free tier has its own quota: `/zen/v1/chat/completions` answered `FreeUsageLimitError` (HTTP 429) on a one-line prompt, while `/zen/go/v1/...` answered `GoUsageLimitError` (monthly).
  "Extra Usage" is pay-as-you-go, so never turn it on.
- **Do:** probe both endpoints with a one-line "Say OK." curl before spending a review run.
  When both are over quota, run agy through Remote Control on cf463-02 (`pre-push-review.py --engine agy --post`).
- That agy engine is broken on main: `scripts/pre-push-review.py` calls `agy --print -` with the prompt on stdin, and agy reads `-` as the prompt itself, so both runs failed with "Missing required section: Summary Verdict".
  The review on ai-config#6373 ran from a patched scratchpad copy that sends the prompt as stream-json with `--mode plan` and a no-tools preamble.
- To give a running Remote Control session another task, call `start_remote_control` again with new `instructions`.
  It delivers them to the running session.
  `send_message` to that session's id is refused, because a Remote Control session takes only its owner's messages.

## When the CI OpenCode review hangs, or repeats a false finding

Learned on [ai-config#7010](https://github.com/Morrison-Lab/ai-config/pull/7010) (2026-12-22).

- **Do:** when the free model hangs, set `opencode-fallback-model` in the repository's caller of gha's `opencode-code-review.yml`.
  GitHub runs a pull request's own copy of the workflow, so the blocked pull request can carry the change and test it on itself.
  In [run 51144876543](https://github.com/Morrison-Lab/ai-config/actions/runs/51144876543), the retry on `opencode-go/beam-contributor` gave a full review after `opencode/big-pickle` hung.
- **Don't:** re-run the hung review on the same model for hours, or ask for a waiver of the check, before you set a second model.
- **Do:** when the review job still says `in_progress` after about 10 minutes, read its steps with `gh api repos/<owner>/<repo>/actions/runs/<run id>/jobs`.
  If the last step has completed, the runner died and no review will come: cancel the run, then re-run the failed jobs once.
  On [ai-config#7064](https://github.com/Morrison-Lab/ai-config/pull/7064) (2026-12-22) the runner got a shutdown signal after 2 minutes, but the job stayed `in_progress` for the full 30-minute limit.
  The re-run posted a review in 6 minutes.
- **Don't:** wait out the 30-minute limit before you look at the steps.
- **Do:** answer a false OpenCode finding in the diff, with a code comment or a test, and push.
- **Don't:** post a rebuttal comment and re-run.
  The review does not read the pull request's comments, and the re-run on that pull request repeated the rebutted finding.

## Wording the annotation disposition comment

Learned on [ai-config#6103](https://github.com/Morrison-Lab/ai-config/pull/6103) (2026-11-24).
`no-unfixed-preexisting-failure` denies a comment that calls a failure "pre-existing" or "not this PR's" unless the same paragraph names its fix.
Selftest negative controls and runner notices have no fix to name, because nothing is broken.

- **Do:** include a `Should fail CI: <answer>` line, without which `check-pr-fully-clean.py` does not credit the comment ([`fully-clean`](../shared/workflow/fully-clean.md)).
- **Do:** call each one a false positive and give the reason, for example "a negative control whose fixture is built to fail".
- **Don't:** describe them as another PR's failures.

A real finding with no fix in sight still passes the hook once the paragraph links a tracking issue.
On [gha#2140](https://github.com/Morrison-Lab/gha/pull/2140) (2026-11-27) the fix that worked was filing [gha#2209](https://github.com/Morrison-Lab/gha/issues/2209) and linking it in that paragraph.
- **Do:** file the issue first, then write the disposition with its link.
- **Don't:** retry the same wording hoping the hook relents.

## Retries that cost rounds on [ai-config#6442](https://github.com/Morrison-Lab/ai-config/pull/6442) (2026-12-03)

Learned on [ai-config#6442](https://github.com/Morrison-Lab/ai-config/pull/6442).

- `check-pr-fully-clean.py --annotations-read` takes one comma-separated list (`id1,id2`).
  A space-separated list failed with "unrecognized arguments".
- The checker credits only a comment that begins `Annotation dispositions for head <sha7>:`.
  A comment that opened with other words, and listed the same items, was not credited.
  A credited comment also needs a `Should fail CI: <answer>` line ([`fully-clean`](../shared/workflow/fully-clean.md)).
- Two probes of the wrong Ollama route did not show that Ollama Cloud was unreachable.
  `https://ollama.com/api/tags` (the apex host) answered a proxy CONNECT 403, and a `GET https://api.ollama.com/api/tags` was denied once by the classifier.
  Neither is the documented review route, which is a `POST` to `https://api.ollama.com/api/chat` ([`delegate-to-opencode`](../skills/delegate-to-opencode/SKILL.md), "Ollama Cloud").
  - **Do:** send the review itself to `https://api.ollama.com/api/chat` as that skill shows, and follow [`ask-for-manual-approval`](../shared/workflow/ask-for-manual-approval.md) after a classifier denial (one identical retry, then report it).
  - **Don't:** record a waiver for the Ollama route from a `GET /api/tags` probe or an apex-host 403.
  - 2nd occurrence, 2026-12-03 on [ai-config#6449](https://github.com/Morrison-Lab/ai-config/pull/6449): the waiver note cited `ollama.com` (CONNECT 403) and `api.ollama.com/v1/chat/completions` (HTTP 301).
    The documented `POST https://api.ollama.com/api/chat` with `gpt-oss:120b`, tried after the merge, returned HTTP 402 ("Add usage credits"), so the waiver held, but the note needed a [correction comment](https://github.com/Morrison-Lab/ai-config/pull/6449#issuecomment-7398792644).
  - 3rd occurrence, 2026-12-04 on lds#3698: the waiver note cited `ollama.com/api/chat`, the apex host again ([ai-config#6521](https://github.com/Morrison-Lab/ai-config/issues/6521)).
    `hooks/warn-merge-without-cross-harness-review.py` counts only a chat request to `api.ollama.com/api/chat`.
- A heredoc that feeds `python3` a script with a backslash is refused.
  - **Do:** write the script with the Write tool to the scratchpad and run it by path.

## Reading annotations and fetching tags in a thread that refreshes a merged PR

Learned on [gha#2140](https://github.com/Morrison-Lab/gha/pull/2140) (2026-11-27).

- `scripts/batch-read-annotations.py` prints text, not JSON.
  Its last stdout line is the comma-separated list of run ids to pass to `check-pr-fully-clean.py --annotations-read`.
  With about 117 runs it took over 2 minutes.
- **Do:** start it in the background, then read its output and paste the last line's ids literally into the checker command.
- **Don't:** run it in the foreground and wait, or pipe it through `jq`.
- After a merged PR's branch is deleted, a plain `git fetch --tags` in a clone made with `--single-branch` fails with exit 128, because the configured refspec names the deleted branch.
- **Do:** fetch the tag explicitly: `git fetch --force origin refs/tags/v3:refs/tags/v3`.
- **Don't:** re-run `git fetch --tags` and read the old local tag as the slid one.
- A shallow single-branch clone has no `origin/main`, so `git merge-base` fails.
- **Do:** deepen first with `git fetch --depth=100000 origin main <branch>`, in its own Bash call, then merge in the next call.
  The merge hook refuses a fetch and merge chained in one command.
- **Don't:** chain a fetch and a merge in one command.

## A card tap for a new repo, from a session older than the guard fix

`no-unnamed-repo-pr` read only top-level user records, so a decision-card tap that arrived mid-turn, as a `queued_command` attachment, never named the repo for it.
[ai-config#6103](https://github.com/Morrison-Lab/ai-config/pull/6103) (merged 2026-11-24) reads those taps too.
A session started before that merge keeps the old hook until it restarts.
- **Do:** in such a session, ask the coordinator to relay a note naming each repo as `Morrison-Lab/<repo>`, citing the tap.
  The guard's `named()` matches a bare repo name too (`mds`), so the card's own wording was enough once the hook can read the tap.

## The merge hook needs literal ids in the checker command

- The merge hook reads the checker's result line from this transcript, and a run whose `--annotations-read` value is a shell variable (`"$IDS"`) did not satisfy it on mds#671 (2026-11-06).
  Paste the comma-separated ids into the command itself, copied whole from the id listing: a list with one id dropped (`127720012940`) ends with a not-clean line for the check run that carries it.
- A bare mwc covers the PRs open when Ezra sends it.
  A PR whose branch you update afterwards (sds#537, new head 9c75704) keeps that grant, but its re-review and checker run must be clean on the new head before the merge.
  That carry-over holds only for a PR an mwc line actually names, with content unchanged beyond a main merge.
  Never infer coverage for an unnamed PR from its unchanged content
  (the coordinator did so for lds#2176, 2026-11-10; ai-config#5275).
  Cite the line that names the PR in the merge command's report.

## A runner session's merge queue, 2026-11-09 to 2026-11-10

Learned over about 90 merges through `merge-infra-pr` and pinned `gh pr merge` in the Data 571 project.

- A merge grant must reach the runner session as the user's own wake.
  Ezra's mwc lines cited by the coordinator, or read back with `read_thread`, were denied "Merge Without Review" or "Auto-Mode Bypass" two to three times each.
  The identical command passed once his message arrived as a wake (psc "Sync site scaffolding" dispatch, pds#392, #406, #408).
  Try once after a cite, report the denial, and stop before a third attempt.
- `merge-infra-pr` accepts a PR only when every changed path matches `INFRA_PATH_PATTERNS` in `hooks/no-unauthorized-merge.py` or is under `changelog.d/`,
  or that hook's `infra_grant_applies` passes on the head (a pure move, or a GitLab CI file outside mlg),
  or the repo is in `STANDING_MERGE_GRANT_REPOS` there (gha, macros, ai-config, the templates and the Quarto extension repos),
  or is in the wrapper's own `WRAPPER_ONLY_REPOS` (teaching-tools), never with Canvas paths.
  Ezra, 2026-11-10: "teaching-tools is infra".
  Ezra, 2026-12-10: "quarto extensions count as infra".
  It reads that list from a fresh ai-config clone, so it covers agent configuration (`.claude/`, `CLAUDE.md`, `AGENTS.md`) in content repos too (Ezra, 2026-11-11: "the infra grant should cover agent-config files";
  it had refused lds#2291, ai-config#5293).
  A blanket `tools/` or `scripts/` is refused in any other repo;
  only checkers, tests and named preview/CI helpers under `tools/` pass.
  One `_quarto.yml` or `canvas/` file in a content repo makes the PR content, which needs a typed mwc (mlg#330).
  Canvas writes still need Ezra's explicit ok, whatever repo the PR is in,
  and `merge-infra-pr` refuses any PR that touches a `canvas/` path.
- Every merge that changes `.github/workflows/` makes the other open PRs of that repo stale by the checker's stale-base rule.
  Merge workflow PRs last, merge content PRs first when an mwc is waiting, and for caller pairs (mds#705/#706, mcs#122/#123, pds#415/#416, sds#574/#575) merge one and ask the owner to merge main into the second.
- `slide-major-tag.yml` fails if any check run on main's tip is cancelled (`r-cmd-check-tests` was, twice).
  Re-run that one job, then slide once at the end of a gha batch: every gha merge moves the tip.
- When agy has no quota, enumerate the other routes once (here `cursor-agent` needed a key, `opencode` and `gemini` were absent), post the waiver note on the PR, and owe the review after the reset.
- `gh api rate_limit` costs nothing.
  A gha PR needs about 800 calls for the annotation read and 100 to 300 for the checker.
  The 5,000 per hour budget therefore supports about four gha merges plus a few content checks, so pace by the reset time.

## A checker fix that just merged is not in the session's plugin copy

Learned on [ai-config#6415](https://github.com/Morrison-Lab/ai-config/pull/6415) and [gha#2291](https://github.com/Morrison-Lab/gha/pull/2291) (2026-12-02).
For the MERGE-READY (`mwr`) evidence, the merge hook credits only the plugin-root copy of `check-pr-fully-clean.py`, and a session's copy is the commit it started on.
The checker fix ai-config#6415 merged was therefore absent for the gha#2291 gate.

- **Do:** after a checker or hook fix merges, send the call in a later turn: the session reads `main` when a turn starts, at most once in 5 minutes.
  Since 2026-12-23 a cloud session keeps a copy of `main` in `~/.claude/ai-config-live/`, and the checker and the Python hooks run from it when it is newer ([ai-config#6401](https://github.com/Morrison-Lab/ai-config/issues/6401)).
  `~/.claude/ai-config-live/state.json` names the commit it holds.
- **Don't:** run `claude plugin update ai-config@Morrison-Lab` in a cloud session that has a synced copy under `~/.claude/plugins/synced/`.
  It answers "not installed" there ([ai-config#6751](https://github.com/Morrison-Lab/ai-config/issues/6751), 2026-12-15), and a second installed copy makes the session refuse every tool call.
- **Don't:** copy the merged script over the cached one, or run it from a checkout, for `mwr` evidence.
  The hook does not credit either there (`trusted_mwr_checker` in `hooks/block-merge-without-clean-checker.py`).
  FULLY CLEAN evidence is read more loosely.
- A cloud checker answers every `gh` read from the REST payload, so a new read needs a matching key in `scripts/build-pr-payload.py` and `scripts/lib/payload_fetcher.py`.
  ai-config#6415 read `actions/jobs/<id>` without one, and the checker exited 2 with "no payload mapping" ([ai-config#6417](https://github.com/Morrison-Lab/ai-config/issues/6417)).
- **Do:** redirect `batch-read-annotations.py` output to a scratchpad file and search that, because an identical re-read is refused for 1800 s.
- **Do:** run `batch-read-annotations.py` once every check run on the head has finished.
  An earlier read prints `INCOMPLETE: run <id>` and exits 2, and the same command passes again after 120 s ([ai-config#6368](https://github.com/Morrison-Lab/ai-config/issues/6368)).
- **Don't:** send that script's stderr to a file or cut it off with `| tail -1`: the polling hook then can't see that the read was incomplete, and it holds the re-read for 1800 s.
- **Do:** fetch a branch with an explicit refspec (`git fetch origin +refs/heads/B:refs/remotes/origin/B`), run `git fetch --unshallow origin` before a merge in a shallow clone, and push alone with no pipe or redirect.
  A bare `git fetch origin B` leaves no remote-tracking ref.
- **Do:** prefer the Read tool and Grep to `tail`, `grep` or a `cat >` heredoc when they are as simple.
  In a cloud session `prefer-dedicated-tools-over-bash` only advises, since 2026-12-17 (ai-config#6815).
- **Do:** read the PR live before writing "open" or "pending" in a post, and write each `repo#N` as a markdown link (`no-unfetched-pr-state-claim`, `no-unlinked-session-mention`).
- **Do:** after dispatching `slide-major-tag.yml`, read the run and `git ls-remote origin refs/tags/v3 refs/tags/v3^{}` in the same turn.
  A scheduled check can arrive late, and `check-unread-ci-job` blocks ending the turn first.

## A 5xx from the merge call can still have merged

On 2026-11-25, `mcp__github__merge_pull_request` on mcs#199 returned HTTP 500, then 502 on a retry, and the PR had merged anyway (`bc02af9` on main).

- **Do:** after a 5xx from a merge call, read the base branch's tip (`git fetch origin main`, then `git log origin/main -1`) or the PR's `merged` field before trying again.
- **Don't:** report a 5xx merge as failed, or retry it more than once, before reading that state.

A review run that fails on a 5xx while posting is the same kind of failure.
On 2026-11-25, `post-review` on ai-config#6139 classified the review `ready-for-merge`, then failed on a 502 from `gh pr comment`.
After that, `rerun-failed-jobs` (twice) and `rerun` on the run each returned HTTP 500 and left `run_attempt` at 1.

- **Do:** read the `post-review` log for the classifier's verdict, and read the run's `run_attempt` after a 5xx rerun call.
  When the rerun endpoints keep failing, push the next commit or post an `@claude review` comment that also says why the checks are red.
- **Don't:** treat the red review gates as a finding on the diff before reading that log.

## Two review-gate stalls seen on 2026-12-23 (ai-config thread run)

A merge was blocked twice by a review check that was not a finding on the diff.

- A cancelled `review / preempt-previous` run blocks the merge hook ([ai-config#7129](https://github.com/Morrison-Lab/ai-config/issues/7129)).
  `gh api -X POST repos/<owner>/<repo>/actions/runs/<id>/rerun` on that run cleared it.
  A `review / post-review` check can then stay queued for about two minutes after both reviews post, so score again after waiting.
- The OpenCode review job can hang until cancelled: it tried `opencode/big-pickle`, then `opencode-go/beam-contributor` twice with no output for 300 s each ([ai-config#7173](https://github.com/Morrison-Lab/ai-config/issues/7173)).
  Allow one `rerun-failed-jobs`, comment once on the PR that the failure is the tracked hang, and keep the Claude review as the evidence;
  a second hang means the next sync or `/review` comment, not more reruns.

- **Do:** rerun a cancelled gate check, read the annotation, and name the tracking issue in one PR comment.
- **Don't:** read a cancelled or hung review check as a finding on the diff, or rerun it more than once.
