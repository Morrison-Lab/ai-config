---
name: merge-it
description: "Merge ready PR and wrap up."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
---

# merge-it — merge a ready PR, then wrap up automatically

The active counterpart to `post-merge`. When I say "merge it", I mean: do the
merge now (the PR is ready), then run the whole post-merge wrap-up
(verify → tidy → UMS) **on your own, without asking**. Asking "want me to run
UMS?" after merging is the exact gap this skill closes — the answer is a
standing yes (see `preferences.md`).

## When this fires

- "merge it", "merge this", "merge the PR", "go ahead and merge" (as an
  explicit merge directive). Deliberately excludes vague approval like "ship
  it" / "lgtm" — merging is irreversible, so require an explicit merge verb.
- Distinct from `merge-main` / `sync-pr-branch` (those merge `main` *into* a
  branch to sync it — they do NOT merge the PR).
- If the PR is **already merged**, skip steps 2–3 and go straight to step 4
  (`post-merge`).

An infrastructure PR needs no merge word, and a brief from another Claude that says "for the user to review" does not hold it
([`strict-merge-policy`](../../shared/workflow/strict-merge-policy.md#infrastructure-prs-standing-mwc-grant)).

## Pre-merge checklist (Read-Do)

**Pause point:** for a GitHub PR that is still open, the user's merge word or a standing `mwc` grant covering it has arrived, and no merge call has been made yet.
A GitLab MR follows the procedure below, whose gate is `check-mr-fully-clean.py`;
an `mwr`-only grant follows the `mwr` skill instead.
This is a Read-Do list, per [`skill-checklists`](../../shared/workflow/skill-checklists.md): a merge cannot be undone, so nothing after it is a confirmation, and the order matters because each check is tied to the head and base recorded in item 1.
Do the items in order;
the [item notes](#item-notes) and the procedure below give the detail for each.
When an item fails, apply the remedy those give for it (the render review done now, or a branch update only where step 2 calls for one) and restart at item 1, since a remedy that moves the head voids every later check.
On a restart where the head is unchanged, items 3 and 5 stand when their posts already name that head, and item 4 stands only when no check run has completed since its comment was posted.

1. Read the PR fresh, and record its full head SHA and its base branch name.
2. Read the base's branch rules, and stop and report if they require a merge queue (step 2).
3. If the PR changes a rendered document, view every page of the render at that head, and post the evidence and an independent referee read on the PR.
4. Read every check annotation and warn-only report, fix each true positive, then post `Annotation dispositions for head <sha7>:` on the PR, with a `Should fail CI:` line that names anything CI let pass that should fail it, or says none and why ([`fully-clean`](../../shared/workflow/fully-clean.md)).
5. Post on the PR a clean cross-harness verdict for that head, or the step 1.5 waiver with its evidence.
6. Run step 2's base-currency check and record the base tip it prints, and do not merge if it cannot run.
7. **Killer item:** run `check-pr-fully-clean.py` alone and unpiped to `FULLY CLEAN on HEAD <sha8>` or the gate refuses, then settle every PR the checker's `NOTE` names, which the gate does not check.
8. **Killer item:** just before merging, re-read the live head SHA, base name and base tip, and match them to items 1 and 6, or ungated code ships.
9. Merge with the head pinned, a commit title and any `Closes #N`, re-read the PR as merged, and run `post-merge`.

### Item notes

**Item 4.**
Post a PR comment beginning `Annotation dispositions for head <sha7>:` that covers every check run's annotations.
Each disposition is fixed or false positive.
That comment also needs a `Should fail CI: <answer>` line ([`fully-clean`](../../shared/workflow/fully-clean.md)).
Fix a true-positive warning, warn-only ones included, before posting that comment, and never defer it to the maintainer ([`fully-clean`](../../shared/workflow/fully-clean.md)).
Read the warn-only checks' PR comments too, such as a slide-overflow report.
For an item that stays, post a comment that opens with `Preview reports answered:` and gives the reason.
The checker blocks on an unanswered report ([#7716](https://github.com/Morrison-Lab/ai-config/issues/7716)).
A regression the PR newly causes is fixed in this PR or one it stacks on, not filed as a follow-up.

**Item 5.**
The waiver is the one in step 1.5.
It needs every route's probe result and the waiver note posted on the PR, alongside a clean Claude review and green CI.

**Item 6.**
The checker in item 7 must read the same base tip.
Where neither a fetch nor the compare endpoint is available, do not merge.

**Item 7.**
Run `check-pr-fully-clean.py <N> -R <owner>/<repo>` alone and unpiped, with any `--annotations-read` ids written out.
The last line must read `FULLY CLEAN on HEAD` followed by the first 8 characters of the SHA from item 1 (then `exit=0`, if you echo the status as step 1 shows).
Output that starts `Not verifiable` (exit 2) means a read of GitHub failed: fix the access and run it again, because it says nothing about the PR.
Read each other open PR that a `NOTE` says is on an issue this PR closes, and settle any overlap before merging ([`batch-merge-and-resolve`](../../shared/workflow/batch-merge-and-resolve.md)).
Skipped, the merge gate refuses the merge;
piped, the gate refuses it too ([psw#766](https://github.com/Morrison-Lab/psw/pull/766), 2026-12-03).
The exception is the user's own waiver of this check, typed or tapped, in the forms [`strict-merge-policy`](../../shared/workflow/strict-merge-policy.md#the-users-waiver-of-the-fully-clean-check) lists.

**Item 8.**
A head or base that moved means the merge would ship code the gate never saw.
For a moved head, settle ownership per `claim-pr` first.
For a base that moved once, restart at item 1 without updating the branch.
For a base that moved twice, use strict up-to-date protection (step 2).

**Item 9.**
Pin the head with `sha=`, `--match-head-commit` or `expectedHeadSha`.
Give the merge a commit title, and put `Closes #N` in the body when the PR closes an issue.

## Procedure

### 1. Identify the PR and confirm it's ready — never assume

- Resolve which PR is meant (the one from the current session; if ambiguous,
  ask which number).
- Then record that PR's `headRefOid` and `baseRefName` before the readiness check, so its result is tied to one head and one target,
  and require both live values to equal them immediately before every direct merge, on the initially current path as much as after a recovery.
- Confirm it is **fully clean** before merging (the ARDI terminal state — see
  `shared/workflow/fully-clean.md`): every CI workflow and check run — not
  just required ones — is green **and completed** (never still queued or in
  progress) AND every reviewer's latest verdict is clean.
  Verify with a fresh query, not a cached verdict:
  `mcp__github__pull_request_read` (`get` for `mergeable_state`, `get_check_runs`
  for CI) — or `gh pr view <N>` / `gh pr checks <N>` in a local session.
  `get_check_runs`/`gh pr checks` only cover check runs (plus legacy
  statuses), not every raw Actions workflow run — see `fully-clean.md`'s
  `action_required`-with-zero-jobs gotcha if something looks off despite an
  all-clear checks view.
- If the PR changes a rendered document (Word, PDF, slides, a manuscript), confirm the page-by-page review of the render at the current head has been done and its evidence posted on the PR, along with an independent referee read of that render ([`review-rendered-documents`](../../shared/workflow/review-rendered-documents.md)).
  If it has not, do it now or stop; never merge on green CI alone.
- Check `mergeStateStatus` in addition to `mergeable`. A PR can be
  `"MERGEABLE"` but `"BLOCKED"` when branch protection requires at least one
  approving review and only bot/comment reviews exist. Fix: request
  `the repository owner` as reviewer (`gh pr edit <N> --add-reviewer <reviewer>` —
  `EDIT_PR`) and leave a note that the PR is clean and ready. Don't attempt to
  force-merge.
  **Except in `Lacaedemon/sparta`, which never requests `the repository owner`** --- see
  [`request-pr-review`](../request-pr-review/SKILL.md)'s Scope section.
  There, leave the ready-for-merge note and surface the block to the user instead.
  This step names the raw `gh pr edit` command rather than deferring to that
  skill, so it does **not** inherit the exception on its own.
- If any CI workflow or check run is red or still in progress/queued/pending,
  or the review still has open findings, **do not merge**. Report what's
  blocking instead. (Only merge a not-clean PR if the user explicitly says to
  anyway.)

- Run the GitHub checker in the form the merge gate credits: `python3 scripts/check-pr-fully-clean.py <N> -R <owner>/<repo>`, with any `--annotations-read` ids written out literally, alone in its command, ending at most with `; echo "exit=$?"`.
  `block-merge-without-clean-checker.py` reads the `FULLY CLEAN on HEAD` line from that command's own output.
  It credits only the run's last line, after an `exit=0` from that echo, naming the command's own PR, so never pipe the run through `head` or `tail` ([#5959](https://github.com/Morrison-Lab/ai-config/issues/5959)).
  Outside ai-config, name the plugin's copy, `python3 "$CLAUDE_PLUGIN_ROOT/scripts/check-pr-fully-clean.py"`.
  An optional leading `cd <path> &&` or `timeout <secs>` is also credited.
  On psw#766 (2026-12-03), a run piped through `| tail -3; echo exit=${PIPESTATUS[0]}` printed the line, and the merge was still refused until the same run was repeated without the pipe.
  With no transcript to read, the gate runs the checker itself and refuses anything but a pass on the pinned head ([#7492](https://github.com/Morrison-Lab/ai-config/issues/7492)).
  A refusal that begins "the merge gate did not judge" means its time ran out before there was a verdict, and is no finding against the PR: run the command it prints, and send the same merge again once that passes ([#7759](https://github.com/Morrison-Lab/ai-config/issues/7759)).
  - **Do:** read the checker's answer, and send the merge in a later step.
  - **Don't:** send the checker and the merge in one batch of tool calls, since the merge does not wait for the answer.
  - **Do:** redirect long output to a scratch file in a separate run when you need to read it, then make the credited run unpiped.
  - **Don't:** pipe the credited run through `tail` or `grep`, or build `--annotations-read` from `$(cat ...)`.
  - **Do:** write several ids as one comma-separated list, `--annotations-read 111,222`.
    Space-separated ids fail with "unrecognized arguments" (lds#3689, 2026-12-04).
  - **Do:** post a PR comment beginning `Annotation dispositions for head <sha7>:` before the credited run, since the checker counts annotations as read only with it.
  - **Do:** where most annotations also sit on the base tip (gha's selftest negative controls), add `--annotations-base auto`.
    Runs whose warnings and failures all appear on the base need no `--annotations-read` and no disposition (ai-config#6972).
    While the tip's own checks still run, `auto` compares with the merge base and says so in its NOTE ([ai-config#7887](https://github.com/Morrison-Lab/ai-config/issues/7887)).
    **Don't:** wait for the tip to finish, or read each annotation by hand, unless the NOTE says that it could not compare.
  - **Do:** where the checker's NOTE names an `annotation-gate` check run, read the table in that check run's details and take the ids from its `Check-run ids:` line, rather than running `batch-read-annotations.py` ([ai-config#7693](https://github.com/Morrison-Lab/ai-config/issues/7693)).
    **Don't:** skip the batch reader when the table says rows were omitted, since the checker then gives no NOTE.
    **Don't:** pass only the table's ids when the NOTE names runs that finished after the gate.
    Read those runs too, and pass their ids as well.
  - **Do:** on a stacked PR whose base has merged, check a leftover "PR edits workflow files" notice against the new base:
    when `git diff --name-only origin/main...<head>` lists no `.github/workflows/` file, record the notice in that comment as a false positive from the old base.
    It needs no new review run (lds#3699, 2026-12-04, [ai-config#6494](https://github.com/Morrison-Lab/ai-config/issues/6494)).
- With no other-model reviewer reachable, the cross-harness gate is waived only after a probe of every route in this session, since the last push: `command -v agy`, `command -v codex`, `command -v cursor-agent`, `command -v gemini` and `command -v opencode`, each as its own Bash call, plus one OpenCode Go `curl` written in the Bash command itself.
  `warn-merge-without-cross-harness-review.py` reads only the command text, so a `curl` inside a Python helper script did not count on gha#2323 (2026-12-03).
  On mds#960 (2026-12-04), the first probe set did not satisfy the hook and a second set did, run after the dispositions comment and the PR body edit.
  The hook voids probe credit only for a push or a head-changing MCP call, and the first set's OpenCode attempt was a Python helper, so the helper is the established cause and the metadata writes are not.
  - **Do:** run the probes after the last push, with the OpenCode `curl` written in the Bash command itself, then call the merge.
  - **Don't:** tell Ezra the review was "waived" or "unavailable" without live agy and OpenCode probes since the latest human turn, whether local, over SSH or through Remote Control: `no-waiver-without-live-probe` refuses the post, so state what each route returned.
  Try Ollama Cloud's `/api/chat` first, per [`delegate-to-opencode`](../delegate-to-opencode/SKILL.md), since a reply from it is a review and not a probe.
  Post the waiver on the PR before merging.
- Read the result of every review this session sent to the background before merging any PR.
  `warn-merge-without-cross-harness-review.py` refuses the merge until each one has finished and its output was read, or the task was stopped ([ai-config#5621](https://github.com/Morrison-Lab/ai-config/issues/5621)).
  - **Do:** wait for the completion notice, read the task's output file, and act on each verdict that covers this repository.
  - **Don't:** merge on a second, visible CLEAN review while a background one is still running: on 2026-11-12 the background review of the same head had already answered NOT_CLEAN.
  On ai-config#6498 (2026-12-04) the PR note listed each route's result (five `command -v` exits of 1, the OpenCode `curl` at HTTP 429) without the word "waived", the hook let it post, and the merge then passed.
  Copilot out of quota after an earlier not-clean review shows in `check-pr-fully-clean.py` as "UNAVAILABLE rather than pending" and does not block it: answer its comments in the PR and move on.
  When the repo's own OpenCode Code Review check failed because it produced no review (a timeout or lost backend, the job failing at "Fail the check unless the review completed"), pass `--reviewer-out-of-quota opencode` under the waiver, and the checker counts that failure and its `require-review` gate as NOTEs ([ai-config#6976](https://github.com/Morrison-Lab/ai-config/issues/6976)).
  That flag also needs a clean self-review comment of the head, with its verdict written as the line `### Verdict: Ready for merge` ([ai-config#6878](https://github.com/Morrison-Lab/ai-config/issues/6878)).

For a GitLab MR, use `python3 scripts/check-mr-fully-clean.py <iid>
--project <id-or-path> --quorum <number-of-reachable-providers>` instead of
the GitHub checker.
It must print the current full head SHA and a clean verdict.
Before the merge call, re-read the MR and confirm its `sha` and
`target_branch` are unchanged.
Use `glab api --method PUT
  "projects/<project>/merge_requests/<iid>/merge" -f
  "sha=<pinned-sha>" -f "auto_merge=false"` or the equivalent
API client; GitLab rejects the request when the source head has moved.

### 1.5. Run or verify cross-model, cross-harness review on the shipping HEAD

Before executing the merge, confirm the shipping HEAD commit has received a 100% all-clear verdict from an author-dispatched cross-model, cross-harness reviewer,
per [`adversarial-self-review`](../../shared/workflow/adversarial-self-review.md).
A same-harness review (such as an `Agent` subagent in Claude Code or the CI `claude-review` workflow) does not qualify for the merge gate.

- **Local sessions**: dispatch to `opencode`, `agy` CLI, or `codex` (via `dto`, `dtc`, or `adv`).
- **Cloud sessions**: dispatch via `curl` to OpenCode Go (`https://opencode.ai/zen/go/v1/chat/completions`) streaming into `skills/delegate-to-opencode/scripts/parse-sse.py` per [`delegate-to-opencode`](../delegate-to-opencode/SKILL.md),
  with model fallback (`deepseek-v4-pro`, `kimi-k3`, `qwen3.8-max`, `glm-5.3`) on 502 upstream errors.
  Do not use Python `urllib` (which returns 403 Forbidden through the cloud agent proxy).

Claim that review before it starts, and give another session's claimed review time to finish, by [`fully-clean`](../../shared/workflow/fully-clean.md)'s "A running review of the head blocks".

Never proceed to the merge call without a clean cross-harness review on the shipping head, except under [the waiver](../../shared/workflow/adversarial-self-review.md#waiver-when-no-cross-model-reviewer-can-run): when no qualifying reviewer can run (host blocked, backend down, CLI or credential absent, after enumerating every route and trying each once), treat the gate as waived.
The merge itself is authorized by the user's merge instruction, and it still needs a clean Claude review plus green CI and a PR note that the cross-model review was waived and why.
A reviewer that ran and returned not-clean is not unavailable.

### 2. Merge

- Before the merge command, run the base-currency check that `fully-clean.md` states in its stale-base rule
  (the Do bullets beginning "for a direct merge"), by merge mode.
  In a local session, fetch the PR's configured base and `refs/pull/<N>/head` from the `-R` repository and record the base tip.
  In a remote session without `git`, read `gh api "repos/<owner>/<repo>/compare/<base-encoded>...<head-sha>"` (the base name encoded as one path segment, `jq -rn --arg b "<base>" '$b|@uri'`) recording `base_commit.sha` as `<pinned-tip>` for the pre-merge recheck of the same endpoint, which requires `base_commit.sha` equal to that pin.
  A head that is behind only by other PRs' content is merged as it stands, without an update ([#5675](https://github.com/Morrison-Lab/ai-config/issues/5675);
  the content-only rule in `fully-clean.md`): the checker exits 0 with its base-drift check run (drift only as a `NOTE`), GitHub reports the PR mergeable, and the latest review names that head.
  Where neither is available, do not merge until [#2982](https://github.com/Morrison-Lab/ai-config/issues/2982) supplies the tool.
  On a base that requires a merge queue, stop and report: the queue form of this gate is [#3030](https://github.com/Morrison-Lab/ai-config/issues/3030) and is out of scope until it lands.
  It is a manual step until [#2982](https://github.com/Morrison-Lab/ai-config/issues/2982) wires it into `check-pr-fully-clean.py` for GitHub;
  the GitLab path is instrumented by `check-mr-fully-clean.py`,
  The manual step pins the head, the base name and the base tip, so the merge is tied to the tip the checker's base-drift check read;
  that drift check, not a zero `behind_by`, decides whether the branch needs the base.
  Update the branch only on a conflict or a base-drift failure from the checker.
  On a base that requires an up-to-date branch (`mergeable_state` `behind`), stop and report it, since the merge hook has no case for that.
  Make the update by hand, `git merge origin/<base>` in a checkout that holds the recorded head, then a push, as the update bullet of [`clean-is-a-snapshot`](../../shared/workflow/clean-is-a-snapshot.md) says, since a hook refuses GitHub's `update-branch` call.
  Then wait until `headRefOid` is the SHA you pushed,
  record that SHA,
  rerun the base-currency check on it,
  and then rerun the whole clean gate pinned to it.
  Immediately before the merge command, check that the live head is still that SHA, that `baseRefName` is unchanged, and that the live base tip still equals the `<pinned-tip>` the currency check printed (recorded before the gate reran, since a shell variable does not survive into a later tool call),
  and repeat the cycle if any moved during the gate (a concurrent push can pass a currency-only recheck while the gate covered the earlier head).
  Then pass the pin to the merge itself, `--match-head-commit "<pinned-sha>"` (or `expectedHeadSha` on the MCP merge tool), so a push after the read is refused rather than merged.
  That closes the head side only.
  The base can still advance between the read and the merge, and where that must not happen the repository needs a merge queue or an up-to-date-branch requirement with every clean-gate check required, per `fully-clean.md`.
  A repeat names the moving ref, not the remedy.
  When the base moved twice it outruns the gate: merge under strict up-to-date protection instead (or through a merge queue once [#3030](https://github.com/Morrison-Lab/ai-config/issues/3030) lands), per `fully-clean.md`.
  When the head moved, another writer is on the branch: settle ownership per `claim-pr` before rerunning, since no queue or protection setting stabilizes a head someone else pushes to.

- For GitLab, if the currency check fails, call
  `glab api --method PUT
  "projects/<project>/merge_requests/<iid>/rebase"`, poll the MR with
  `include_rebase_in_progress=true` until `rebase_in_progress` is false, and
  rerun `check-mr-fully-clean.py` from the beginning on the new SHA.
  Do not use `auto_merge=true` as a substitute for the
  pinned clean gate; it is the GitLab analogue of deferred auto-merge and does
  not pin the reviewed head.
- Default to **squash** for a feature branch with many small iteration commits
  (and/or a merge-of-main commit) — it gives `main` one clean commit. Use a
  plain merge commit only if the user asks or the repo clearly prefers it; don't
  stop to ask for a method on a routine feature PR.
- **Exception: a PR with open dependents gets a merge commit, not a squash.**
  Squash gives the base PR's commits a new SHA, while each stacked branch still carries the originals,
  so every dependent then conflicts on each co-touched file and costs a deconflict, a CI run and a review round
  (measured 2026-08-22 in a throwaway repo:
  squash conflicted and a merge commit synced clean; [ai-config#1950](https://github.com/Morrison-Lab/ai-config/issues/1950)).
  Before choosing the method, list the dependents:
  `gh pr list -R "<owner>/<repo>" --state open --base "<head branch name of the PR, headRefName>"`.
  Leave the head branch undeleted in that case, since each dependent targets it.
  When that returns anything, merge with `--merge` (`merge_method=merge`), and say in the report which PRs it spared.
  `cascade` step 3 only remediates the squash case, so this check removes the cost that step cleans up.
- **A PR whose base is another open PR's branch merges after that PR, never before.**
  Read `baseRefName` first: merged early, its commits land on the other branch instead of `main`.
  `hooks/no-out-of-order-stack-merge.py` denies this, and a squash of a PR with open dependents ([ai-config#5793](https://github.com/Morrison-Lab/ai-config/issues/5793)).
- Give the squash an accurate **commit title and body** when the PR body has
  gone stale across the review loop — pass `commit_title` / `commit_message`
  rather than letting GitHub paste the outdated description. Keep `Closes #N` in
  the message so the linked issue auto-closes.
- If `gh pr merge` fails with `Head branch is out of date`, the base advanced after the pre-merge read: go back through the stale-base recovery above (the pinned update, the bounded wait, the currency check, and the whole clean gate on the new head) rather than syncing by hand.
  The pinned update resolves the PR's configured base itself (stacked and release PRs target a branch other than `main`, and the endpoint reads that from the PR), and the pin refuses to update over a concurrent push, which a hand merge would not.
  The update creates a new head SHA, so the clean verdict that authorized the first attempt no longer applies,
  and a repository that does not make every workflow and review a required check would otherwise merge an unreviewed head,
  which is why that cycle reruns the whole gate before its own pinned merge attempt.
  If the merge still fails,
  don't compare against `origin` blindly — for a cross-fork PR, `origin` is
  the *base* repo, not necessarily where the head branch lives, so
  `git ls-remote origin refs/heads/<branch>` can silently read a missing ref
  or an unrelated same-named branch in the base repo. Get the actual head
  repo and ref from the PR API first (`gh pr view <N> --json
  headRepositoryOwner,headRepository,headRefName`), then query *that* repo's
  ref (`gh api repos/<head-owner>/<head-repo>/git/refs/heads/<head-ref> --jq
  .object.sha` — verified this endpoint works) and compare it against the PR
  API's own `.head.sha` (`gh api repos/<owner>/<repo>/pulls/<N> --jq
  .head.sha`) — the PR object can lag the branch ref briefly, so the correct
  response is to **wait** until the two agree, not to keep retrying blindly.
  Only use `--admin` as a last resort when the user has **separately and
  explicitly** authorized the branch-protection bypass itself — ordinary
  merge authorization does **not** cover it (see `preferences.md`).

```bash
# MERGE_PR: remote/web (GitHub MCP); use merge_method=merge, not squash, when the PR has open dependents:
#   mcp__github__merge_pull_request  merge_method=squash  expectedHeadSha=<pinned-sha>  commit_title=…  commit_message=…
# local (the pin is the headRefOid recorded before the readiness check; --merge, not --squash, with open dependents):
gh pr merge "<N>" -R "<owner>/<repo>" --squash --match-head-commit "<pinned-sha>" --subject "<title>" --body "<accurate summary; Closes #N>"
```

**The `-R` is load-bearing, not tidiness --- a bare `gh pr merge <N>` refuses even from inside the repo it would merge into.**
Two `PreToolUse` guards gate the command, and with no session grant in play the bare form trips both.
`hooks/require-gh-repo-flag.py` blocks any mutating repo-scoped `gh` command without `-R` regardless of any grant, and `hooks/no-unauthorized-merge.py` reads the merge's target repository off the **command text only**, never off the working directory --- so a merge naming no repo has no derivable target for a standing per-repository grant (`Morrison-Lab/ai-config`, the macros repo) to attach to.
Naming the repo is what makes that grant applicable, and it is the whole difference between the two commands.

An active `/mwc` is the exception to the second guard and not to the first: the session grant is keyed on a marker file in the current checkout rather than on the command's target, so it clears `no-unauthorized-merge.py` for a bare merge --- and `require-gh-repo-flag.py` refuses it anyway.
Write the `-R` either way.

See [`mwc`](../mwc/SKILL.md), "Three things the standing grant deliberately does not cover", for the guard's own reasoning.

In remote/web sessions, load the merge tool's schema with `ToolSearch`
(`select:mcp__github__merge_pull_request`) before the first call to confirm the
exact name and parameters -- [`tool-mappings.md`](../../tool-mappings.md) is
the canonical `gh`→MCP reference (per `CLAUDE.md`'s "Skills that call
gh/glab" rule); `Morrison-Lab/gha`'s own CLAUDE.md carries an equivalent table
for that repo.

### 2a. When the classifier refuses the merge call

A refused merge has one path, which the hooks leave open.
Steps 1 and 3 to 5, with the hooks behind them, are in
[`ask-for-manual-approval`](../../shared/workflow/ask-for-manual-approval.md#a-refused-merge-under-a-standing-grant).
Step 2, and the rule that a hand-off says why and what was tried, are in the hand-off bullets of
[`lab-operating-rules`](../../shared/workflow/lab-operating-rules.md).
Project threads have relearned it piece by piece from refusals
([mlg#467](https://github.com/Morrison-Lab/mlg/issues/467), [ai-config#6262](https://github.com/Morrison-Lab/ai-config/pull/6262),
[macros#459](https://github.com/Morrison-Lab/macros/issues/459) and [ai-config#6316](https://github.com/Morrison-Lab/ai-config/pull/6316), 2026-11-30 to 2026-12-02),
so run it in this order instead of rediscovering it:

1. Do not retry, and do not hand the merge to another thread or the coordinator.
   `hooks/block-redo-denied-write-via-other-tool.py` refuses even the identical call until the user answers.
   When the user clears the refusal by editing the project instructions, run the merge in a session started after the edit,
   since a running session read those instructions at its start.
2. Launch a separate subagent briefed to refute **adversarially** that the user's input is needed,
   by finding a route without the user
   (`hooks/handoff-ask-needs-why.py` reads the turn for that brief).
   If it finds a route, take it and stop here.
3. Post a message that reports the refused call, its stated reason, and every route you tried with its result.
   The message reports; it does not ask.
4. Post the fixed decision card as the turn's last call, in the exact form
   `ask-for-manual-approval` gives, naming the PR by its full pull URL.
   Never send the card in parallel with the message or before it.
   If a hook still refuses the card, begin a sentence of its context with "Auto mode refused my merge of PR",
   where PR is a Markdown link to the pull request.
   `hooks/no-mwc-ask-for-infra-pr.py` accepts that wording and no other,
   on any card or message to the user about that one PR
   ([ai-config#7077](https://github.com/Morrison-Lab/ai-config/issues/7077),
   [ai-config#7084](https://github.com/Morrison-Lab/ai-config/issues/7084)).
5. On the user's tap, or a typed line naming the PR, retry the identical call once,
   naming the repository.

- **Do:** check the fragment's card wording before each hand-off, since the hooks match it exactly.
- **Don't:** copy a card's wording from memory or an old thread: the accepted form changed on 2026-12-02 ([ai-config#6346](https://github.com/Morrison-Lab/ai-config/pull/6346)).

### 3. Verify the merge landed — never assume

Confirm `merged == true` (the merge tool's result) and re-check the PR state and
that the linked issue auto-closed.
A base that requires a merge queue never reaches this step from an agent path: [#3030](https://github.com/Morrison-Lab/ai-config/issues/3030) carries the queue form (enrollment is asynchronous and needs its own state machine), and until it lands the procedure stops before the merge command there.
If the merge didn't land (conflict, branch
protection, not mergeable), **stop and report** — don't tidy or run UMS.

### 4. Chain into `post-merge` — automatically

Run the `post-merge` skill (invoke it by name) for the rest: tidy the local
branch (checkout `main`, pull, `git branch -d`, remove any worktree), confirm
deferred items are tracked, and **run UMS** to bank what the PR's review
lifecycle taught.
Do this without a separate prompt --- opening the UMS follow-up
branch + PR is a standing yes (`preferences.md`).

**The merge is not done at step 3.**
`post-merge`'s own step 1.1
([`verify-merge-commit-ci`](../../shared/workflow/verify-merge-commit-ci.md))
checks that every workflow triggered on the merge commit itself --- not only
the PR's own CI --- actually passed,
since a repo can run a workflow on `push` (a full/PDF render, a deploy) that never ran on the PR at all.
Don't report the merge finished between steps 3 and 4;
step 4's chain into `post-merge` is what actually runs that check.

## Relationship to other skills

- **`post-merge`** — step 4 delegates to it. `post-merge` assumes the PR is
  already merged (verify → tidy → UMS); `merge-it` adds the actual merge in
  front of it for the "it's clean, merge it" case.
- **`merge-main` / `sync-pr-branch`** — merge `main` INTO a PR branch to sync;
  unrelated to merging the PR itself. Don't confuse the trigger words.
- **`ardi` / `iterate`** — the loop that gets a PR to fully-clean; `merge-it`
  is what you run once it's there and the user says go.
- **`ums`** — the learnings step `post-merge` runs at the end.
- **`wrap-up` / `merged`** — session-level bookend; `merge-it` is per-PR.

## Anti-patterns

- ❌ Asking "want me to run UMS / wrap up?" after merging — it's automatic.
- ❌ Reporting the merge as done and moving on (including to other things the
  user said while the merge was in flight) without actually running step 4 —
  a busy, multi-threaded conversation makes this easy to drop, but the chain
  isn't optional follow-up; it's part of the merge action itself. See `mwc`'s
  own anti-pattern entry for the concrete case this happened in.
- ❌ Reporting the merge done on the strength of the PR's own green CI,
  without `post-merge`'s step 1.1 confirming the merge commit's own
  workflow runs also passed --- a push-only render or deploy never ran on
  the PR ([Morrison-Lab/mds#19](https://github.com/Morrison-Lab/mds/pull/19)).
- ❌ Merging a PR that isn't fully clean (red or still-in-progress CI, or open
  findings) without the user explicitly saying so.
- ❌ Letting the squash commit inherit a stale PR description — pass an accurate
  title/body when the body no longer matches the final diff.
- ❌ Confusing "merge it" (merge the PR) with "merge main" (sync the branch).
- ❌ `git branch -D` (force) in the tidy without checking why `-d` refused.
- ❌ Stopping at a post-merge summary table without emitting an explicit stopping-point statement (stating whether or not a clean stopping point was reached) per `wrap-up`'s closing checklist.
