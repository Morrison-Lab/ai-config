# Active Hooks Catalog & Proactive Compliance Guide

`Morrison-Lab/ai-config`'s active hooks are those registered in [`hooks/hooks.json`](../hooks/hooks.json) and [`hooks/run-all.json`](../hooks/run-all.json), plus the `monitor-open-prs.py` daemon, which is not registered in either.
For the current number run `python3 scripts/check-hook-catalog.py` and add one for the daemon.
No count is written here on purpose: it moves whenever any hook-adding PR merges, so a figure in this file is stale the moment it is written and a reader cannot tell.
This document describes those hooks --- their lifecycle events, triggering conditions, verification mechanisms, and rules for **proactive compliance** so agents can satisfy requirements naturally without tripping guards.
The registry is the authority;
the tables below are still catching up, and two registered hooks have no row yet: `flag-config-deletion-without-ref-check.py` and `warn-stale-review-diff-base.py`.
Add the row in the same PR that registers a hook, rather than leaving it to a later sweep that nothing schedules.
The gap survives because `scripts/check-hook-catalog.py` compares the registry against README.md rather than against this file.

For agents operating in this repository or consuming its skills, proactive compliance means following these rules by default rather than waiting for a hook to fire or block.

## Overview & Architecture

Hooks in `ai-config` enforce standing repository policies, prevent silent regressions, inject timely context (such as local clock time), and mechanize quality gates.
They are configured natively in [`hooks/hooks.json`](../hooks/hooks.json) (for Claude Code and Cursor Cloud) and mapped across supported AI harnesses (such as [Google Antigravity](../memories/antigravity.md) and [Cursor](cursor.md)).

Hooks fall into four primary lifecycle phases:
1. **`UserPromptSubmit`**: Context injection, background monitor status synchronization, and proactive learning reminders.
2. **`PreToolUse`**: Pre-execution validation for `Bash`, `Agent`, `Task`, `SendMessage`, `Write`, `Edit`, and `mcp__github__.*` tool calls.
3. **`Stop`**: Turn-completion guards that validate output completeness, stopping-point declarations, timestamps, and delivery commitments.
4. **Detached Timers & Services**: Background daemon scripts providing continuous monitoring across sessions.

---

## 1. `UserPromptSubmit` Hooks (Context Injection & Learning Reminders)

These hooks run before a turn begins.
They inject real-time local timestamps, surface detached background monitor state, or provide non-blocking reminders when past turns contained admissions or scrutiny without recorded learnings.

| Hook Script | Matcher | Type | Trigger / Purpose | Proactive Compliance Rule |
|---|---|---|---|---|
| [`inject-local-time.sh`](../hooks/inject-local-time.sh) | None | Inject | Injects local Pacific time (`America/Los_Angeles`) and UTC time into turn context. | Read the injected timestamp or run `TZ=America/Los_Angeles date "+%Y-%m-%d %H:%M %Z"` fresh before stating recaps. Never guess or recall local time from memory. |
| [`ensure-open-pr-monitor.py`](../hooks/ensure-open-pr-monitor.py) | None | Background Service | Ensures the detached timer monitoring all open GitHub PRs and GitLab merge requests authored by the user is running, and says once per session why it did not start. | None while it runs; after a "did not start" notice, read PR state directly. |
| [`inject-pr-monitor-status.py`](../hooks/inject-pr-monitor-status.py) | None | Inject | Injects changed PR status or consecutive monitor error alerts from the detached PR poller. | When status updates are injected, acknowledge them and address any CI failures or review findings immediately. |
| [`remind-ums-after-error.py`](../hooks/remind-ums-after-error.py) | None | Warn / Reminder | Reminds when an admitted mistake has no subsequent memory or skill write. | When admitting an error, immediately follow up with an explicit UMS pass (`skills/ums`) to persist the correction to `memories/` or `skills/`. |
| [`no-mistake-without-a-hook.py`](../hooks/no-mistake-without-a-hook.py) | None | Warn / Reminder (also Stop) | Reminds when an admitted, mechanizable mistake lacks an accompanying hook implementation. | Whenever a mistake is mechanizable, author an enforcement hook in `hooks/` with test suite and manifest entry in the same session. |
| [`remind-deserialize-before-binary-claim.py`](../hooks/remind-deserialize-before-binary-claim.py) | None | Warn / Reminder | Reminds when an escalation or claim names a binary artifact (`.rds`, `.rda`, `.parquet`, etc.) that was never deserialized in the session. | Always deserialize and inspect the contents of binary artifacts (e.g. `readRDS()`, Python reader) in the same turn before making claims about their values or diffs. |
| [`no-placeholder-reply.py`](../hooks/no-placeholder-reply.py) | None | Warn / Reminder (also Stop) | Notes that the last reply was only a placeholder, which an interrupted turn leaves behind because `Stop` hooks do not run on it ([#3074](https://github.com/Morrison-Lab/ai-config/issues/3074)). | Open the next reply with what had finished before the interrupt and what had not, then answer the new message. |
| [`remind-conflicts-after-merge.py`](../hooks/remind-conflicts-after-merge.py) | None | Warn / Reminder | Asks for the merge state of the session's other open pull requests when a notice says a watched one merged ([#7441](https://github.com/Morrison-Lab/ai-config/issues/7441)) | Read each one's `mergeable_state` in that turn, and resolve every `dirty` one without being asked. |
| [`remind-learn-from-review.py`](../hooks/remind-learn-from-review.py) | None | Warn / Reminder | Reminds when an accepted external reviewer finding has no recorded learning or mechanism following it. | When agreeing with an external review finding, record the underlying principle in `memories/` or update skills before closing out the PR. |
| [`remind-ums-on-scrutiny.py`](../hooks/remind-ums-on-scrutiny.py) | None | Warn / Reminder | Reminds when work was scrutinized (review read, questioned claim) without an explicit UMS pass. | Proactively invoke the `ums` skill whenever reading critical review feedback or when answering a questioned claim that proved incorrect. |
| [`remind-retry-before-declaring-blocked.py`](../hooks/remind-retry-before-declaring-blocked.py) | None | Warn / Reminder | Reminds when an auto-mode permission-classifier denial has no later re-attempt of the same command; scoped to the classifier's own denial, never a user's rejection or a deterministic rule/hook refusal. | Re-run a classifier-denied command once before treating the path as closed, and report "denied N times so far" rather than "cannot" -- a denial is a sample, and stopping destroys the evidence that would refute it. |
| [`remind-both-sides-from-git.py`](../hooks/remind-both-sides-from-git.py) | None | Warn / Reminder | Reminds when a revision-qualified git blob (e.g. `git show <ref>:<path>`) is compared against the uncommitted working-tree copy. | When comparing across revisions or checking regression diffs, extract both operands from explicit git revisions into `/tmp/` so neither operand relies on dirty or unswitched working tree state. |
| [`remind-ci-crosscheck-sim-verdict.py`](../hooks/remind-ci-crosscheck-sim-verdict.py) | None | Warn / Reminder | Reminds when a verdict-shaped figure or claim follows a local simulation run without checking CI logs. | Cross-check local simulation and test results against CI run artifacts or logs before publishing final conclusions. |

---

## 2. `PreToolUse` Hooks (Pre-Execution Validation)

PreToolUse hooks intercept tool invocations before execution.
Blocking hooks deny execution (exit code 2), while warning hooks emit actionable guidance without aborting.

### 2.1 Bash Tool Interceptors

| Hook Script | Type | Trigger / Purpose | Proactive Compliance Rule | Override / Escape Valve |
|---|---|---|---|---|
| [`read-agents-md-first.py`](../hooks/read-agents-md-first.py) | **Block** | Blocks a session's first call of any tool, one time, unless it reads `AGENTS.md` in full. | Read `AGENTS.md` with the Read tool, and no offset or limit, before anything else. | None needed: the second call passes. |
| [`require-gh-repo-flag.py`](../hooks/require-gh-repo-flag.py) | **Block** | Blocks mutating repo-scoped `gh` commands lacking `-R <owner>/<repo>`. | Always pass `-R <owner>/<repo>` explicitly on mutating `gh` calls (`gh pr create -R ...`, `gh issue comment -R ...`, `gh pr edit -R ...`, `gh release create -R ...`). | None (always provide `-R`). |
| [`no-unauthorized-merge.py`](../hooks/no-unauthorized-merge.py) | **Block** | Blocks unauthorized PR/MR merge commands (`gh pr merge`, `glab mr merge`, `gh api .../merge`). | Do not run merge commands without explicit user instruction or an active `/mwc` session. | Set `ALLOW_MERGE=1 <cmd>` when explicitly authorized. |
| [`enforce-mwc-review-gate.py`](../hooks/enforce-mwc-review-gate.py) | **Block** | Blocks PR/MR merge commands (`gh pr merge`, `glab mr merge`, `gh api .../merge`, or GitHub MCP merge tools) even with `ALLOW_MERGE=1` or `/mwc` unless the PR's head commit has a verified clean automated review (or clean adversarial review), closing the review gate gap in Claude Code (#4323). | Ensure PR head has a clean automated review verdict (`Claude=clean`, `Copilot=clean`, etc.) before issuing merge commands. | None (review gate is invariant under MWC). |
| [`no-whole-file-punct-replace.py`](../hooks/no-whole-file-punct-replace.py) | **Block** | Blocks whole-file punctuation/glyph replacement scripts that obscure real changes in diffs. | Scope punctuation fixes to touched lines or targeted files using AST linters or targeted regexes instead of whole-file sweeps. | Set `ALLOW_WHOLE_FILE_PUNCT=1 <cmd>` if whole-file replacement is intentional. |
| [`flag-unchained-branch-switch.py`](../hooks/flag-unchained-branch-switch.py) | Warn | Warns when a branch switch and a subsequent mutating git command are not chained with `&&`. | Always chain `git checkout` / `git switch` with `&&` before subsequent operations (e.g. `git checkout -b fix && git commit ...`), or execute branch switching in its own separate call. | None. |
| [`no-heavy-work-on-head-node.py`](../hooks/no-heavy-work-on-head-node.py) | **Block** | Blocks CPU-heavy R/Quarto/test commands on SLURM login nodes, and everything but submission, file viewing and editing, and light git on HTCondor heads or over ssh to one. | Submit a queued job (`sbatch`, `condor_submit`); failing that, get an interactive session on a compute node (`srun --pty`, `condor_submit -interactive`). | Inert off cluster head nodes. |
| [`flag-add-a-outside-pathspec.py`](../hooks/flag-add-a-outside-pathspec.py) | Warn | Warns when `git add -A` / `git add .` sweeps in untracked files not covered by explicit exclusion pathspecs. | Run `git status` first and stage explicit paths (`git add <path>`) rather than blanket staging. | None. |
| [`flag-reset-hard-uncommitted-work.py`](../hooks/flag-reset-hard-uncommitted-work.py) | Warn | Warns when `git reset --hard`, `git checkout <pathspec>`, or `git restore <pathspec>` is about to discard tracked, uncommitted modifications. The two path forms revert the named paths to the index, or to an explicit source when one is given (`<tree-ish> --` or `-s <ref>`, which this hook also matches), so an edit made since the last `git add` is destroyed silently at exit 0 (ai-config#2524). Also warns, at whole-tree scope, on a FORCED `git checkout` that resolves to no pathspec (`-f`/`--force`, with or without a ref): forcing removes the refusal, and the ref-less `git checkout -f` reverts every tracked file to HEAD with no output at all. Silent on an UNFORCED branch switch (`git checkout <ref>`), which git refuses when it would clobber local changes and otherwise carries them across, and on `git restore --staged` without `--worktree`, which rewrites only the index. Not matched, and destructive: `git switch -f`/`--discard-changes <ref>`, which discards tracked working-tree changes silently at exit 0 -- `git switch` is a fourth command this guard does not read. | Inspect `git status` before resetting or restoring, scoping it to the paths the command names (`git status --porcelain -- <path>`). Commit or `git stash -u` the work you mean to keep before invoking `git reset --hard`, `git checkout <pathspec>`, `git restore <pathspec>`, a forced `git checkout -f`/`--force` (with or without a ref), or `git switch -f`/`--discard-changes` -- the hook warns on every form but the last, so the forced `git switch` needs that check by hand. | None. |
| [`no-handrolled-verdict-parse.py`](../hooks/no-handrolled-verdict-parse.py) | **Block** | Blocks ad-hoc grep/regex evaluation of review comments for cleanliness. | Always use `python3 scripts/check-pr-fully-clean.py <pr>` as the definitive authority for PR review cleanliness. | Set `ALLOW_HANDROLLED_VERDICT_PARSE=1 <cmd>` when querying raw comments for other purposes. |
| [`warn-pr-create-without-dupe-check.py`](../hooks/warn-pr-create-without-dupe-check.py) | Warn | Warns when creating a PR or issue without an earlier search query in the session to check for duplicates. | Run `gh pr list --state all --search "<keywords>"` or `gh issue list --state all --search "<keywords>"` in a separate command before creating a PR or issue. | None. |
| [`flag-stale-adjacent-comment.py`](../hooks/flag-stale-adjacent-comment.py) | Warn | Warns when a `git commit` modifies a numeric/string literal while an adjacent comment within 10 lines retains the old value. | Check nearby comments when modifying constants, thresholds, or counts, and update comments to match the new code values. | None. |
| [`warn-unparseable-staged-config.py`](../hooks/warn-unparseable-staged-config.py) | Warn | Warns when a `git commit` would commit staged `.toml`, `.json`, or `.yaml`/`.yml` config files that fail parser validation (`tomllib`, `json`, `yaml.safe_load`). | Fix syntax errors (such as unescaped backslashes in TOML strings) or unstage invalid config files before committing. | Set `ALLOW_UNPARSEABLE_CONFIG=1 <cmd>` if committing unparseable config syntax is intentional. |
| [`no-out-of-order-stack-merge.py`](../hooks/no-out-of-order-stack-merge.py) | **Block** | Blocks merging a PR whose base is another open PR's branch, and squashing or rebasing a PR that another open PR is based on. | Merge the bottom PR of a stack first, with a merge commit. | Set `ALLOW_STACK_MERGE=1 <cmd>` when the user asked for that order or method. |
| [`no-remove-working-folder.py`](../hooks/no-remove-working-folder.py) | **Block** | Blocks removing or moving the session's working folder or start folder, or a folder that holds either. | For the working folder, run `cd` to another existing folder in a call of its own, then remove it. Leave the start folder in place. | Set `ALLOW_REMOVE_WORKING_FOLDER=1 <cmd>` when it is the session's last call. |
| [`no-dead-record-link.py`](../hooks/no-dead-record-link.py) | **Block** | Blocks a project-chat message or a message to another session that links a comment, review, run or job that GitHub does not have, or that belongs to another issue, PR or run. | Post the record first, read the address the call returns, and send the message in the next step. | Put a dead link that you mention on purpose in backticks. |
| [`no-stale-head-rerun.py`](../hooks/no-stale-head-rerun.py) | **Block** | Blocks rerunning a pull request or manually started run whose head is no longer its PR's head. | Read the PR's head again, then rerun the run at that head. | Set `ALLOW_STALE_RERUN=1 <cmd>` when the outdated run is the one you want. |
| [`no-lost-review-run.py`](../hooks/no-lost-review-run.py) | **Block** | Blocks starting a second review of a head that is already being reviewed, and cancelling an unfinished review of a PR's current head or one started by hand. | List the review workflow's runs for the PR's head first, and wait for the one in progress. | Set `ALLOW_REVIEW_RUN_CHANGE=1 <cmd>` after checking that another review of the head is running, or that the one in progress is stuck. |
| [`no-delete-branch-under-stacked-pr.py`](../hooks/no-delete-branch-under-stacked-pr.py) | Deny | Denies merging or closing a PR with `--delete-branch` while an open PR is based on its branch. | Merge without the delete flag, retarget each child PR, then delete the branch. | `ALLOW_STACKED_BASE_DELETE=1` prefix on the command. |
| [`no-unscoped-bib-edit.py`](../hooks/no-unscoped-bib-edit.py) | **Block** | Refuses a scripted `.bib` field edit (`sed -i`, `perl -i`, or Python) that names no entry key and does not check that the text occurs once (ai-config#5229). | Use the Edit tool with the entry's `@type{key,` line in the text to replace. | `ALLOW_BIB_BULK_EDIT=1` prefix for a change meant for every entry. |
| [`no-history-compare-in-shallow-clone.py`](../hooks/no-history-compare-in-shallow-clone.py) | **Block** | In a shallow clone, refuses ancestry reads whose walk reaches the cut-off or lists commits as old as it, logs that list the cut-off before their limit, `--merged` filters and ref-deleting pushes. | Run `git fetch --unshallow origin` as its own Bash call, then re-run: the hook checks the whole command before any of it runs, so a fetch chained in front of the read is refused too (2026-12-01). | `ALLOW_SHALLOW_HISTORY=1` prefix for a deliberate read of the shallow history. |
| [`no-unread-repo-visibility-claim.py`](../hooks/no-unread-repo-visibility-claim.py) | **Block** | Refuses a commit message or forge post that calls a named repository public when its `private` field has not been read in the last 24 hours (ai-config#7348). | Run `python3 scripts/repo-visibility.py OWNER/REPO`, and write what it prints. | `ALLOW_REPO_PUBLIC_CLAIM=1` prefix, when the field cannot be read and another source is named. |
| [`no-satisfied-waiter.py`](../hooks/no-satisfied-waiter.py) | **Block** | Denies `until grep ... FILE` or `while ! grep ... FILE` with a `sleep` in its body when the `grep` matches before the wait starts. | Read the result if the matching line is it. Otherwise wait for a marker file or a pattern that only the result can hold. | `ALLOW_SATISFIED_WAITER=1;` before the loop |
| [`warn-kill-by-name.py`](../hooks/warn-kill-by-name.py) | Warn | Warns when a command stops programs by name: `killall`, `pkill` with none of `-f`, `-P` and `-F`, `taskkill /IM`, `Stop-Process -Name`. | Stop your own by `TaskStop` or by the PID saved at launch, and keep the output visible. | None: it only warns. |
| [`no-unsplit-zsh-variable.py`](../hooks/no-unsplit-zsh-variable.py) | **Block** | In a zsh session, denies `set -- $name`, and `for x in $name` when the command gives `name` several words or a command's output. | Write `${=name}` or `${(f)name}`, or use `read -r a b <<< "$name"`. | `ALLOW_ZSH_UNSPLIT=1` |
| [`no-commit-after-refused-edit.py`](../hooks/no-commit-after-refused-edit.py) | **Block** | Blocks a commit, a push or a new PR after a refused Bash call that held an edit and a git write. | Run `git diff` in its own call, make the missing edit, then commit. | None: `git diff` clears it. |
| [`no-procedure-only-in-memory.py`](../hooks/no-procedure-only-in-memory.py) | **Block** | Denies a project-memory write that adds a command to run and names no skill that holds it. A rewrite of an existing file counts only lines dated within two days. | Write the step into the skill for that task, then name `skills/<name>/SKILL.md` in the same block of the memory text. | `no skill: <reason>` in the same block, for a fact that is no step to repeat. |
| [`no-clobbering-push.py`](../hooks/no-clobbering-push.py) | **Block** on bare `-f`; Warn on divergence | Denies bare `git push --force`/`-f`. Warns when remote tracking tip has diverged from local branch. | Run `git ls-remote --heads origin <branch>` immediately before every push. Use `git push --force-with-lease --force-if-includes`. Reconcile diverged remotes via fetch and rebase. | Set `ALLOW_FORCE_PUSH=1 git push ...` if lease is unsatisfiable and reason is documented. |
| [`flag-chained-push.py`](../hooks/flag-chained-push.py) | Warn | Warns when a `git push` is chained after another command with `&&`, `;`, or `\|\|`, piped onward, or suffixed by a redirection (`>`, `>>`, or an fd form like `2>&1`) -- either shape can make `no-clobbering-push.py` misparse the command, and a refused chain runs nothing, which reads as if only the push failed. | Run a `git push` alone, in its own Bash call, with nothing chained before it and no pipe/redirect after it. After any refused chain, re-check state (`git status`, `git log`) rather than assume the prefix ran. | None. |
| [`flag-conflict-with-base.py`](../hooks/flag-conflict-with-base.py) | Warn | Warns on `git push` when the branch conflicts with the default branch, which can mean it would put back what a merged PR removed (ai-config#3174). | Merge the base in, then read `git diff <pre-merge-tip> HEAD` on each conflicting file for a line that is only deleted. | None. |
| [`warn-new-line-breaks-on-push.py`](../hooks/warn-new-line-breaks-on-push.py) | Warn | Warns on `git push` when committed markdown lines lack semantic line breaks (SemBr). | Run `NLB_BASE_REF=origin/main python3 scripts/vendor/gha-check-new-line-breaks.py` and ensure semantic line breaks before pushing. | None. |
| [`warn-nonglobal-substitution.py`](../hooks/warn-nonglobal-substitution.py) | Warn | Warns on in-place `perl -i` / `sed -i` substitutions lacking the global `g` flag or occurrence specifier. | Ensure substitution expressions include `g` (e.g. `s/pattern/replacement/g`) when replacing across files. | None. |
| [`warn-dupe-check-chained-to-create.py`](../hooks/warn-dupe-check-chained-to-create.py) | Deny | Denies a duplicate search and a `gh pr create` / `gh issue create` in the same Bash command string; only a note when the list ends in `> FILE`. | Execute the search command first, inspect the results, and then execute the create command in a separate, subsequent tool call. | None. |
| [`warn-status-read-after-pipe.py`](../hooks/warn-status-read-after-pipe.py) | Warn | Warns when checking `$?` immediately after a pipeline without `pipefail` enabled. | Add `set -o pipefail` before executing pipelines whose non-tail exit status must be checked, or use `$PIPESTATUS`. | None. |
| [`no-push-with-prepush-hook-off.py`](../hooks/no-push-with-prepush-hook-off.py) | Deny | Denies a push that would skip the repository's own `.githooks/pre-push`, because `core.hooksPath` is not set in this clone. | Read the hook, then run the `git config core.hooksPath .githooks` command that the refusal prints. | `ALLOW_PREPUSH_HOOK_OFF=1` |
| [`no-push-with-uncommitted-branch-files.py`](../hooks/no-push-with-uncommitted-branch-files.py) | Deny | Denies a push that leaves out uncommitted edits belonging to the branch, such as a page rewritten to match files the branch deletes. | Read `git diff HEAD`, commit what belongs to the branch, then push again. | `ALLOW_PARTIAL_PUSH=1` |
| [`no-second-branch-for-open-pr.py`](../hooks/no-second-branch-for-open-pr.py) | Deny | Denies a push that would create a new remote branch from commits whose own remote branch already has an open PR. | Push to the branch that the refusal names, copied from the PR's `headRefName`. | `ALLOW_NEW_PR_BRANCH=1` |
| [`no-push-without-self-review.py`](../hooks/no-push-without-self-review.py) | Unregistered | Runs nowhere since [#4177](https://github.com/Morrison-Lab/ai-config/issues/4177) unregistered it on 2026-10-01; the rest of this row describes it where it is registered. Blocks `git push` unless a clean verdict for the exact commit being pushed came from an adversarial self-review subagent or from a review by a CLI the guard recognizes (today `agy --print`, and `codex exec` in a project where `scripts/lib/codex_scope.py` allows Codex; ai-config#3877). A push whose every resolved URL is in the hook's `EXEMPT_REPOS` constant (`Morrison-Lab/mln`, `mlg`, `mlr`) is not gated at all. The report scanner blanks block fences, inline code spans, and HTML comments in one render-faithful pass so quoted comment openers (like `<!--`) in code spans never blank subsequent verdicts (ai-config#3961). | Dispatch the `adversarial-reviewer` subagent against `HEAD`, address any findings, and obtain a clean verdict matching `Reviewed-Commit: <HEAD_SHA>` before pushing. | Set `ALLOW_UNREVIEWED_PUSH=1 git push ...` (or `env ALLOW_UNREVIEWED_PUSH=1 git push ...` on Windows shells) as a single unchained command for initial empty PR branches, a review by a CLI the guard does not recognize, or unregistered personas. Never chain the push with `;` or `&&` or append a pipe, which the guard rejects as unparseable. An `agy --print` review, or a `codex exec` review where Codex is allowed, needs no override: the guard admits it directly. Out-of-band publish routes (GitHub Contents API, GraphQL mutations, MCP `push_files`) bypass the guard without an auditable trail and are strictly prohibited when blocked (ai-config#3601; technical guard gap tracked in ai-config#1929). |
| [`flag-uncited-rebuttal.py`](../hooks/flag-uncited-rebuttal.py) | Warn | Warns when posting a comment disputing a finding that cites an external URL when no `WebFetch` or `WebSearch` fetched that URL. | Fetch and inspect the external URL cited by the reviewer before posting a rebuttal comment. | None. |
| [`require-agent-disclosure.py`](../hooks/require-agent-disclosure.py) | **Deny** | Denies a forge comment whose body it can read and that lacks the agent disclosure trailer; adds a note when it cannot read the body. | Append `\n\n_Posted by <Agent Name> (AI agent) --- not written by a human._` to every posted comment. Never use the robot emoji. | None. |
| [`flag-uncounted-comment-claims.py`](../hooks/flag-uncounted-comment-claims.py) | Warn | Warns when a forge comment asserts file counts or lists identifiers without a deriving command. | Run deriving commands (`grep -c`, `wc -l`, `ls`, etc.) in the session and cite the deriving command when stating cardinality. | None. |
| [`flag-unmeasured-timestamp.py`](../hooks/flag-unmeasured-timestamp.py) | Warn | Warns when a `gh` comment or review body states a Pacific clock time (`HH:MM`, optional seconds, optional AM/PM, then `PDT`, `PST`, or `PT`) with no clock read in the current turn, or when the body cannot be read (a `--body-file` not yet on disk). | Run `TZ=America/Los_Angeles date "+%Y-%m-%d %H:%M %Z"` immediately before typing a time into a claim or status comment, and restate the stamp from its output. | None. |
| [`no-edit-main-checkout-from-worktree.py`](../hooks/no-edit-main-checkout-from-worktree.py) | Deny | Denies Edit/Write/MultiEdit/NotebookEdit on a file in the main checkout when the session runs in a linked worktree of the same repository. | Make the same edit under the worktree path the denial names. | `ALLOW_MAIN_CHECKOUT_EDIT=1` in the session environment. |
| [`no-system-path-file-write.py`](../hooks/no-system-path-file-write.py) | Deny | Denies a file tool's write inside a system directory such as `/etc`, `/usr` or `/proc`, also through a link. `/usr/local` and `/usr/src` pass. | Keep the file in the project or the home directory, or show the user the exact change and let them make it. | `ALLOW_SYSTEM_FILE_WRITE=1` in the session environment. |
| [`flag-cd-into-main-checkout.py`](../hooks/flag-cd-into-main-checkout.py) | Warn | Warns when a worktree-rooted session `cd`s into the primary/main checkout of the repository. | Keep all file edits and command executions rooted within the dedicated worktree directory. | None. |
| [`warn-unlabelled-agent-issue.py`](../hooks/warn-unlabelled-agent-issue.py) | Warn | Warns when `gh issue create` / `glab issue create` runs with no `ai-authored` label, or no `P1`/`P2`/`P3` label, in the command. | Pass `--label ai-authored --label "model:<model-id>" --label P2` (both CLIs also accept the comma-separated `--label "ai-authored,model:<model-id>"`) in the creating command, per `shared/workflow/issue-first.md`. | None. |
| [`no-mutation-in-read-only-reviewer.py`](../hooks/no-mutation-in-read-only-reviewer.py) | **Block** | Blocks mutating git commands (`commit`, `checkout`, `switch`, `restore`, `stash`, `merge`, `reset`, `rebase`, `branch`, `tag`, `add`, `stage`, `pull`, `push`) and write tools when executing in read-only personas (`adversarial-reviewer`, `Explore`, `Plan`). | Reviewer personas must stay strictly read-only and report findings to the authoring session rather than mutating working tree or branch state. | Set `ALLOW_READ_ONLY_MUTATION=1 <cmd>` if mutation is explicitly intended. |
| [`no-find-root-on-windows.py`](../hooks/no-find-root-on-windows.py) | **Block** | Blocks `find` or `find.exe` starting at `/` or bare drive roots on Windows/MSYS. Disambiguates Windows `find.exe` text search (e.g. `find /c "needle" file.txt`), which does not traverse directories. | Search a bounded path (`find . -name ...`, `find src/ ...`, `~/.claude`, `find /c/Users/dougm/repo`), or use `command -v`, `where.exe`, or `gh api` to locate files or binaries. | Set `ALLOW_FIND_ROOT=1 <cmd>` if a whole-system search is intentional. |
| `no-dropped-image-mark-in-cloud.py` | Deny | A `gh` post from a cloud session whose body holds an exclamation mark directly before an opening square bracket, which GitHub access there removes (#3975) | Link the image, or say in words what the pattern matches | None; an image under `github.com/user-attachments/` passes |
| `no-unexplained-removal-in-pr.py` | Deny | Opening a PR whose branch lost a file, a cross-reference id or a public top-level function the body does not account for; a `git push` gets a note only (#4717) | Name each item in the PR body and say where it went | `removed-content-ok: <reason>` in the PR body |
| `warn-overlapping-open-pr.py` | Warn | Opening a PR that changes mostly the same files as an open PR of that repository (#7439, #7248) | List the open PRs before you start, and join the one that makes the same change | Name the other PR in the body, and say which merges first |
| `no-unchecked-proposed-wording.py` | Deny | A project post or decision card that proposes wording which fails one of gha's prose checks (#5585) | Reword the proposal | `<!-- prose-checked: <three words or more on why the finding does not fit> -->` in the post |
| `no-second-pr-for-issue.py` | Deny | Opening a PR that closes an issue another open PR already closes (#5714), or claiming that issue (#7945) | Read the open PR first, and leave the issue to it when it does the work | Name the other PR in the body or the claim, as a stacked PR or a replacement does |
| `no-start-on-file-only-issue.py` | Deny | Opening a PR that names an issue labeled `file-only` in any form but "Related to <issue>", or handing one to a thread on an `Intake:` line (#7767) | Take another issue, and leave this one until Ezra says to start it | Remove the label once he has said so, and link his words in a comment |

### 2.2 Agent, Task & SendMessage Interceptors

| Hook Script | Matcher | Type | Trigger / Purpose | Proactive Compliance Rule |
|---|---|---|---|---|
| [`flag-unassigned-worktree.py`](../hooks/flag-unassigned-worktree.py) | `Agent\|Task` | Warn / Deny | Warns when a write-capable subagent is launched without worktree isolation. Refuses the launch when the current branch is not the default one and has uncommitted or unpushed work, except for `adversarial-reviewer` in Claude Code (ai-config#7137). | Specify `isolation: "worktree"` (or workspace branch) when launching subagents that perform file modifications. |
| [`no-fable-subagent.py`](../hooks/no-fable-subagent.py) | `Agent`, `Task`, `Workflow` | Block | Denies an Agent launch on Fable that gives no reason, and a model-less launch in a Fable session; warns on a Workflow launch in a Fable session. | Pass `model: sonnet` (or `haiku`) for bounded work, or name Fable and add a `Fable: <why this task needs it>` line to the prompt. |
| [`require-model-choice.py`](../hooks/require-model-choice.py) | `Agent`, `Task`, thread/session start, `message_thread` | Block | Denies a launch with no deliberate model choice, and a message to an existing thread with no stated reason it is not a new thread. | Pass `model` (or a `Model-fit: <model> -- <why>; Fable: <why this task needs it, or not the best fit because ...>` line on thread starts) chosen with `select-model`/`recm`; add `Why-not-new-thread: <reason>` to a `message_thread`. Use Fable without asking, with a stated reason. |
| [`no-merge-queue-claim-in-post-message.py`](../hooks/no-merge-queue-claim-in-post-message.py) | `post_message`, `reply`, `update_message`, `edit_message`, `request_decision` | Block | Denies a thread session's reply that says "merge queue" when nothing was enqueued. | Say the final head was sent on and it waits on a merge in the runner. Set `ALLOW_MERGE_QUEUE_CLAIM=1` only when a queue or auto-merge really exists. |
| [`no-post-under-open-card.py`](../hooks/no-post-under-open-card.py) | `post_message`, `reply`, `update_message`, `edit_message`, `update_progress_checklist`, `post_widget`, `request_decision` | Block | Denies a thread-visible post while a decision card is still unanswered, because a later post moves the card under the user's tap (ai-config#5969). | Keep the card last: post everything else first; if you must post after it, withdraw it with `close_decision` (no `chose`), post, then re-post the card as the last call. Make those three calls one at a time: a `close_decision` sent in the same parallel batch as the post does not clear the hook (measured 2026-11-24). Do that at most once per question: a question already posted twice since the person last answered is refused a third time, since each card notifies them (ai-config#6487). `ALLOW_POST_UNDER_CARD=1` overrides. |
| [`no-plain-text-choice.py`](../hooks/no-plain-text-choice.py) | `post_message`, `reply`, `update_message`, `edit_message` | Block | Denies a plain-text multiple-choice question (lettered or numbered options, Option A/B) and an approval asked for in prose ("I need your OK", "I need you to approve X") (Ezra, 2026-11-18, ai-config#5826, ai-config#5960). | Post it with `request_decision`: one question, 2 to 4 options, one recommended. Set `ALLOW_PLAIN_CHOICE=1` only for a question with no fixed answers. |
| [`no-question-without-recommendation.py`](../hooks/no-question-without-recommendation.py) | `post_message`, `reply`, `update_message`, `edit_message`, `request_decision` | Block (cards) / Warn (text) | Denies a `request_decision` card with a question and options but no valid `recommended` index, and warns on a text post that asks a decision question with no recommendation wording, per AGENTS.md "Always give recommendations with questions" (Ezra, 2026-12-29, ai-config#7762). | Set `recommended` on the card and state the option you would pick, and why, beside any decision question in text. Set `ALLOW_UNRECOMMENDED_ASK=1` only for a question that asks for a fact. |
| [`no-unlinked-page-content-claim.py`](../hooks/no-unlinked-page-content-claim.py) | `post_message`, `reply`, `update_message`, `edit_message`, `message_coordinator`, `message_thread` | Block | Denies a post or relay that says what a page or document holds ("the note sheet has a table") in a paragraph or list item with no link to it ([ai-config#5626](https://github.com/Morrison-Lab/ai-config/issues/5626)). | Open the page, then link it, attach the file, or say that the claim is unverified. Reword a sentence that is not about what a page holds. |
| [`remind-brief-premises.py`](../hooks/remind-brief-premises.py) | `Agent`, `Task`, `SendMessage` | Warn / Reminder | Reminds when subagent briefs assert corpus facts or file counts not derived in the session. | Include verified derivation commands or concrete file paths in subagent briefs rather than unverified assertions. |

### 2.3 MCP Tool Interceptors (`mcp__github__.*`, `mcp__hearthbot__.*`)

| Hook Script | Type | Trigger / Purpose | Proactive Compliance Rule |
|---|---|---|---|
| [`no-guessed-pr-subscription.py`](../hooks/no-guessed-pr-subscription.py) | **Block** | Blocks `subscribe_pr_activity` for a pull request number that no tool result and no user message holds. | Wait for the creation call to return, then subscribe in a later step with the number it gave. In a project thread, read the pull request again when a new turn has begun since. |
| [`no-unauthorized-merge.py`](../hooks/no-unauthorized-merge.py) | **Block** | Blocks `merge_pull_request` and the `enable`/`disable_auto_merge` tools, under any `mcp__<server>__` prefix, without authorization. `check_mcp_merge` reads `owner`/`repo` out of `tool_input` and clears the call on an `allow_merge` override, an active `mwc` grant, or a target in `STANDING_MERGE_GRANT_REPOS` --- the same three grounds the shell path uses. | Do not invoke MCP merge tools without explicit permission or an active `/mwc`; a target carrying the standing per-repository grant needs neither. |
| [`no-claude-in-chrome.py`](../hooks/no-claude-in-chrome.py) | **Deny** | Denies every tool of the Claude in Chrome server, and the tool that turns the server on. `ALLOW_CLAUDE_IN_CHROME=1`, set where the session starts, overrides. | Use a CLI, an MCP server or the service's API; see [`browser-last-resort`](../shared/workflow/browser-last-resort.md). |
| [`warn-pr-create-without-dupe-check.py`](../hooks/warn-pr-create-without-dupe-check.py) | Warn | Warns when creating PRs/issues via MCP without a prior search query. | Run `search_issues` or `search_pull_requests` before creating items via MCP tools. |
| [`warn-unlabelled-agent-issue.py`](../hooks/warn-unlabelled-agent-issue.py) | Warn | Warns when `mcp__github__issue_write` (`method: create`) files an issue with no `ai-authored` label, or no `P1`/`P2`/`P3` label. | Pass `labels: ["ai-authored", "model:<model-id>", "P2"]` on the create call. |
| [`require-agent-disclosure.py`](../hooks/require-agent-disclosure.py) | **Deny** | Denies comments posted via MCP without the disclosure trailer. | Include `\n\n_Posted by <Agent Name> (AI agent) --- not written by a human._` in the `body` argument of MCP comment tools. |
| [`flag-unmeasured-timestamp.py`](../hooks/flag-unmeasured-timestamp.py) | Warn | Warns when the `body` of any `mcp__github__` comment tool that `require-agent-disclosure.py` covers states a Pacific clock time with no clock read in the current turn. | Run `TZ=America/Los_Angeles date "+%Y-%m-%d %H:%M %Z"` before typing a time into the `body` argument of MCP comment tools. |
| [`warn-excuse-instead-of-fix.py`](../hooks/warn-excuse-instead-of-fix.py) | Warn | Warns when a `mcp__hearthbot__` message or decision card gives one of seven excuses with no fix, issue, cause or blocker in that sentence or the ones beside it. A pull request put off until another one merges needs a reason to wait or a stack instead. | Do the fix, then report it, or name the blocker and who will clear it. |
| [`no-wait-for-hosted-minutes.py`](../hooks/no-wait-for-hosted-minutes.py) | **Deny** | Denies a `mcp__hearthbot__` post, or an own `send_later` or `create_trigger` reminder, that puts work off until GitHub-hosted minutes or billing return. | Move the refused job in the same turn, and say where it runs now. |
| [`no-wait-for-review-quota.py`](../hooks/no-wait-for-review-quota.py) | **Deny** | Denies a `mcp__hearthbot__` post, or an own `send_later`, `create_trigger` or `update_trigger` reminder, that puts work off until OpenCode or another reviewer route comes back from its usage limit. | Take the next route in the same turn, ending at the waiver, and say which route the work took. |
| [`require-self-question-check.py`](../hooks/require-self-question-check.py) | **Deny** (also a `UserPromptSubmit` reminder) | In a project thread, denies a post or reply after a user's question until one says whether the agent should have asked it itself, or when it says Yes with no link, with its only link at the end of a line such as "I ask ..., in [link]", or with links only to pull requests that change no rule, skill, hook, check or agent definition; progress posts and a question back to the user pass, unless they hold a Yes whose only links are such pull requests. A `cai:` or a strong correction such as "I told you already", with no question, owes the same check in the "Should I have thought of this myself?" form; a weaker correction match only reminds (#7775). Also denies a post, reply or edit that says the agent's own attempt was refused or failed with no cause. | Give the cause of a failure in the message that reports it. After a `cai:` or a correction, write "Should I have thought of this myself?" the same way. After the answer to a question, write "Should I have asked myself this?" with No and the reason, or Yes and full sentences on what you changed (linked), how it will act and whether it works yet. |

### 2.4 Write, Edit & NotebookEdit Interceptors

| Hook Script | Type | Trigger / Purpose | Proactive Compliance Rule |
|---|---|---|---|
| [`warn-stale-issue-edit.py`](../hooks/warn-stale-issue-edit.py) | Warn | Warns when editing code for an issue without a fresh `VIEW_ISSUE` and remote default-branch check. | Run `gh issue view <N>` (or `VIEW_ISSUE`) and check `git fetch origin main` / `origin/main` before modifying files for an issue. |
| [`flag-unmeasured-timestamp.py`](../hooks/flag-unmeasured-timestamp.py) | Warn | Warns when editing or writing to session notebooks (`session-*.md`) or memory files (`memory/*.md`) stating a Pacific clock time without a date reading in the turn. | Run `TZ=America/Los_Angeles date "+%Y-%m-%d %H:%M %Z"` before writing or appending timestamps to session notebooks or memory files. |
| [`no-unchecked-status-claim-in-post.py`](../hooks/no-unchecked-status-claim-in-post.py) | **Block** | Denies a project thread's post or edit that calls a PR clean, reports its checks or announces a merge without the evidence the Stop hooks ask for, before the user reads it. | Run `scripts/check-pr-fully-clean.py` after the last push and before the post, and report a merge only once it is made; a false alarm passes when the same text is posted again. |
| [`no-ai-config-edit-before-cai-skill.py`](../hooks/no-ai-config-edit-before-cai-skill.py) | **Block** | Denies a file write or a commit in an ai-config checkout while the user's latest `cai:` message has no config-ai skill call after it. | Invoke `config-ai` as the first step after a `cai:` message, before the issue, the branch and the edit. |
| [`flag-old-value-elsewhere.py`](../hooks/flag-old-value-elsewhere.py) | Warn | After an `Edit` (`PostToolUse`) that replaced a number with its unit, a percentage, a tag, a version, the owner of a repository or the directory of a file, names the lines of the same file that still hold the old value. | Read each named line and fix the ones now wrong, then search the other files for the value. |
| [`warn-capped-search-hides-path.py`](../hooks/warn-capped-search-hides-path.py) | Warn | After a search over several named paths piped to `head` (`PostToolUse`), when the output fills the cap and a named path shows no line. | Run the search again with `-l` or `-c` before saying that the path has no match. |
| [`warn-agents-md-over-cap.py`](../hooks/warn-agents-md-over-cap.py) | Warn | After an `Edit`, `Write` or `MultiEdit` (`PostToolUse`) that leaves an `AGENTS.md` over the 32,768 bytes Codex reads by default, names the size and the overrun. | Move detail into a linked `shared/` file and leave one line, before committing. |

---

## 3. `Stop` Hooks (Completion & Output Validation)

`Stop` hooks evaluate the agent's response before it is delivered to the user.
Blocking hooks prevent the turn from ending until the missing artifact or requirement is satisfied.

| Hook Script | Type | Trigger / Purpose | Proactive Compliance Rule | Override / Escape Valve |
|---|---|---|---|---|
| [`no-offer-to-file.py`](../hooks/no-offer-to-file.py) | **Block** | Blocks responses that offer to file an issue, update memory, or write a skill instead of doing it, whether phrased as a question or as a statement ("I can also file an issue ... Say if you want it"). A "haven't filed an issue" clause passes only when the same sentence links the existing issue (URL, owner/repo#N, or #N). | Perform authorized actions directly: file the issue (`gh issue create -R ...`) or commit the memory/skill update in the same turn, and report what was completed. | None. |
| [`no-park-on-tracked-blocker.py`](../hooks/no-park-on-tracked-blocker.py) | **Block** | Blocks the stop once per turn when the final reply parks work as waiting on, blocked by, or depending on an issue or PR (URL, owner/repo#N, or #N). A sentence naming a person-only step (your approval, needs you, manual) passes. | Claim the blocking item and do it (implement, drive its PR to clean), then return to the dependent work. Stop only for a step a person must take, and name it. | Ezra, 2026-11-07: "never do that again" after a thread stopped on "mds#649 waits on gha#1544". |
| [`no-empty-promise.py`](../hooks/no-empty-promise.py) | **Block** | Blocks replies committing to future behavior without an implemented mechanism in the same turn. | When committing to a rule or action, ship the written rule/memory/hook in the current turn, arm a scheduled timer/monitor for owed actions, or state plain facts without future-tense promises. | None. |
| [`no-unfiled-finding.py`](../hooks/no-unfiled-finding.py) | **Block** | Blocks declarative statements that an issue or finding is "worth filing" without having filed it. | File the tracking issue immediately before concluding the turn. | None. |
| [`no-stale-pr-status.py`](../hooks/no-stale-pr-status.py) | **Block** | Blocks replies declaring PR check status based on readings taken prior to the latest push. | Always query fresh PR status (`gh pr checks <N> -R ...`) after any `git push` before stating check results. | None. |
| [`no-incomplete-check-enumeration.py`](../hooks/no-incomplete-check-enumeration.py) | **Block** | Blocks declaring a PR fully clean based solely on surface rollup checks (`gh pr checks`). | Run `python3 scripts/check-pr-fully-clean.py <pr>` to evaluate full CI run logs and reviewer verdicts. | None. |
| [`no-unreviewed-pr.py`](../hooks/no-unreviewed-pr.py) | **Block** | Blocks ending a turn after creating/updating a PR without requesting an AI reviewer. Discharges automatically if the PR reached a terminal state (`MERGED` or `CLOSED`) or if Copilot already reviewed the PR, on any commit (once per PR, ai-config#3033). | Request a review on opened/updated PRs (`gh pr create` with reviewer request, or request review via forge tools). | Set `ALLOW_UNREVIEWED_REDACTION_PR=1` on redaction PRs or use `no-ai-review` label. |
| [`no-unshipped-commit.py`](../hooks/no-unshipped-commit.py) | **Block** | Blocks ending a turn when unpushed commits remain on the local branch. In a session whose directory is not a repository, the clones it committed in decide. | Push all commits (`git push`) or cleanly drop temporary exploratory commits before ending the turn. | None. |
| [`no-report-unfixed-hook-test.py`](../hooks/no-report-unfixed-hook-test.py) | **Block** | Blocks status replies reporting a missing hook test identified by CI without writing the test. | Implement the companion `hooks/test-<name>.py` test suite in the same turn before reporting status. | None. |
| [`no-unmonitored-pr.py`](../hooks/no-unmonitored-pr.py) | **Block** | Ensures a PR poller or model scheduler is armed when a PR remains open, and blocks a reply that waits on PR state until something can re-invoke the session (ai-config#4790). | Arm a wake that re-invokes the session (`send_later`, `ScheduleWakeup`, a trigger, or `subscribe_pr_activity`); the detached PR monitor only records state, so it does not clear a reply that waits on PR state. | None. |
| [`no-unmeasured-clock-claim.py`](../hooks/no-unmeasured-clock-claim.py) | Warn | Warns when stating a local Pacific clock time without a clock query in the same turn, or one more than 5 minutes ahead of the last reading, or a relative age ("46 minutes ago") when the turn read neither that age nor the event's timestamp. | Execute `TZ=America/Los_Angeles date "+%Y-%m-%d %H:%M %Z"` fresh before including timestamps in replies or recaps. | None. |
| [`no-placeholder-reply.py`](../hooks/no-placeholder-reply.py) | **Block** | Blocks placeholder replies (`N/A`, `No response requested.`, bare acknowledgments). | Always provide substantive, informative recaps explaining completed work and current state. | None. |
| [`flag-cop-out-offer.py`](../hooks/flag-cop-out-offer.py) | Warn | Warns when a response closes with a passive offer on already-authorized work ("let me know if you'd like me to..."). | Execute in-scope authorized tasks directly. If a genuine decision is required, present concrete options accompanied by an explicit recommendation. | None. |
| [`no-misattributed-quote.py`](../hooks/no-misattributed-quote.py) | **Block** | Blocks attributing a quote to a main rule file when the text resides in a `.rationale.md` or `.cases.md` companion file. | Confirm the exact file path where quoted passages reside before citing them. | None. |
| [`no-unchecked-empty-pr-claim.py`](../hooks/no-unchecked-empty-pr-claim.py) | Warn | Warns when a reply characterizes a pull request as abandoned, or as empty and disposable, near a pull-request number, and no commit-list QUERY naming that number was issued this session. Evidence comes from an allowlist of query-bearing tool calls, never from a message body, a file read, or a tool result, and never from the mergeability query that returns the field. | Read the commit list (`pull_request_read` with `get_commits`, `pulls/<n>/commits`, `build-pr-payload.py`, or `git log origin/main..origin/<branch>`) and the pull request's body before calling it empty --- `pr-on-claim` opens pull requests against an empty commit on purpose, so `changed_files: 0` is also what a live claim reads. A reply naming the convention is exempt, and a close whose own sentence states another basis is exempt for that close. | None. |
| [`require-stopping-point.py`](../hooks/require-stopping-point.py) | Warn | Warns when concluding replies lack an explicit stopping-point declaration that states whether the session is done or ongoing. | Conclude summaries with an explicit stopping-point statement: `**Stopping Point**: Clean stopping point reached --- session done; UMS executed; no follow-up items pending` or `**Stopping Point**: Not a clean stopping point / work remains queued: session not done; [reason]`. | Silent on a GitHub Actions runner (`GITHUB_ACTIONS` true), such as a review or `@claude` bot run, and in a one-shot `claude -p` run (`CLAUDE_CODE_ENTRYPOINT` is `sdk-cli`), except for a false "session done". |

### 3.1 A documented workaround for one guard can arm another

`no-push-without-self-review.py`'s refusal on `git -C "$VAR" push` (row above)
is worked around by pushing a literal path with an explicit
`<sha>:refs/heads/<branch>` refspec.
That refspec form lands the commit but sets no upstream tracking branch, which
is exactly what `no-unshipped-commit.py` (row above) reads to decide a branch
is unshipped.
The second guard then blocks the turn over a commit that already reached the
remote.
Neither guard's message names the other.
Run `git -C <literal-path> push -u origin <branch>` immediately after the
refspec-form push to set the upstream the workaround skipped.
See [`mistake-patterns.md`](mistake-patterns.md) Pattern 49 for the full
mechanism and the guard's own no-upstream-is-undefined behaviour.

### 3.2 "Fail loudly" in a brief can land inside a blanket exception handler and go silent

A brief for a **blocking** guard asked a subagent to make unknown values
"fail loudly rather than silently comparing as equal."
The subagent added `raise KeyError(...)`, which reads as compliance and is
the wrong fix: that hook's `main()` wraps its whole evaluation in
`except Exception: return 0`, and `return 0` with empty stdout is the
PreToolUse ALLOW outcome.
A raise into that handler is quieter than no raise at all --- it looks like a
safeguard in the diff, and it still fails open at runtime, because the
handler converts every exception, deliberate or not, into the same silent
allow.
(Morrison-Lab/ai-config#3304, `hooks/guard-slide-major-tag.py`; reproduced
end-to-end by a reviewer.
Currently unreachable in that hook because a regex filters values first,
so latent rather than live at the time of writing.)

Before specifying "raise" or "fail loudly" in a brief for hook code, read
what the entry point does with an exception --- `main()`'s own `try`/`except`,
not the function the brief is asking to change.
The same check applies when reviewing a subagent's diff that adds a `raise`:
confirm the call stack between that raise and the process boundary contains
no blanket handler, rather than trusting that "raise" alone satisfies
fail-fast.

- **Do:** check the entry point's exception handling before writing "raise"
  or "fail loudly" into a brief for guard code.
- **Do:** trace a newly-added `raise` up to the process boundary before
  accepting it as a fix, confirming no intervening handler swallows it.
- **Don't:** treat "the subagent added a raise" as having satisfied a
  fail-loudly instruction --- a raise into a blanket `except Exception` is a
  silent fail-open wearing a safeguard's shape.

**The same handler erases a whole SCAN when the exception is incidental
rather than deliberate.**
The case above is a `raise` written on purpose and swallowed.
The commoner one carries no intent at all: a loop under that same blanket
`except Exception: return 0` meets one record of an unexpected shape --- a
string-valued `message`, a bare JSON list, a `tool_use` whose `input` is a
string, a null `text` --- and the exception unwinds past every record still
unread.
The guard then returns 0 with empty stdout, which is the ALLOW outcome, for
the rest of the session.

Note the difference in blast radius, which is what makes this the worse half.
A swallowed `raise` loses the one check it guarded.
A swallowed parse error loses **everything the loop had not reached yet**, so
a single malformed record early in a transcript disables the guard entirely
--- silently, since the fail-open path prints nothing by design.

The remedy is a per-item guard inside the loop, not a narrower handler at the
top.
Skipping one record loses at most one event;
aborting loses the guard.
Where the top-level fail-open is deliberate --- and in a `Stop` or
`PreToolUse` hook it usually is, because a crashing guard must not break the
session --- every loop beneath it owes its own `try` / `except ...: continue`.

- **Do:** wrap each iteration of a guard's scan loop in its own handler, so a
  malformed item is skipped rather than terminal.
- **Do:** ask, of every blanket fail-open you keep, what the largest thing an
  inner exception could cancel is --- the answer is rarely the one statement
  that raised.
- **Don't:** read a top-level `except Exception: return 0` as covering a loop
  beneath it; it converts one parse error into a whole-session no-op.
- **Don't:** narrow the top-level handler instead --- a guard that crashes on
  an unexpected payload obstructs correct work, which is the shape section 4.5
  below records getting switched off, taking its true positives with it.

(Measured 2026-09-17 on
[ai-config#3692](https://github.com/Morrison-Lab/ai-config/pull/3692),
`hooks/no-clean-stop-with-live-agent.py`.
An `adversarial-reviewer` dispatch against `79363d7a` found the whole reader
loop of `scan()` sitting under `main()`'s `except Exception: return 0` with no
per-record guard;
`f947dc94` accepted the finding and wrapped each record's body in
`try` / `except Exception: continue`.
Its comment names the reachable input rather than a hypothetical one: the
Antigravity adapter already handles a subagent argument arriving as a JSON
string.
Both `Do`s and the first `Don't` are derived from reading those two revisions
of the file directly.
The second `Don't` is inferred --- nothing measured here shows a narrowed
handler causing a guard to be switched off.)

### 3.3 Editing a fail-open guard: the suite is the only thing that can see the breakage

Section 3.2 above is about a `raise` written *deliberately* into a blanket handler, and its closing note about an incidental exception is the same handler seen from a third angle.
The commoner case is an *accidental* breakage reaching the same handler, and it presents as success rather than as an error.

Measured 2026-09-17 while fixing ai-config#3485.
A patch removed a block of code by slicing between two textual anchors, and the slice swallowed two unrelated module-level constants that happened to sit between them.
Every call then raised `NameError` inside `scan()`, `main()`'s `except Exception: return 0` converted it to the allow outcome, and the hook exited 0 on every input.
It parsed, it imported, it ran, and it authorized everything.

What caught it was the test suite reporting 36 failures, and specifically the 36 cases asserting **block** or **warn**.
A suite composed only of allow-cases would have gone green on a guard that had stopped guarding --- which is the shape a fail-open hook's suite drifts toward, since allow-cases are the cheap ones to write.

- **Do:** re-run the hook's own suite after every edit to it, and read the pass count rather than the exit status of the edit.
- **Do:** keep block/warn cases in the majority, since only a case that expects the guard to FIRE can detect a guard that has stopped firing.
- **Do:** prefer an anchored replace of an exact known string over a slice between two anchors, whose span you are asserting rather than reading.
- **Don't:** read "it parses" or "it exits 0" as evidence an edited fail-open guard still works --- both are exactly what total breakage looks like.

### 3.4 Widening an inner branch without widening the dispatch guard ahead of it

Adding an alternative command caller (such as `curl` or `wget` alongside `gh`)
in an inner branch of a parser or guard function,
while leaving an upstream guard (e.g. `argv[0] != "gh"`) that short-circuits execution
before the inner branch can ever be reached,
creates permanently unreachable dead code for the new caller shapes.

Measured 2026-09-23 on [ai-config#3893](https://github.com/Morrison-Lab/ai-config/pull/3893) (`hooks/no-unreviewed-pr.py`).
`_argv_close` added REST merge detection for `gh api`, `curl`, and `wget`.
Its leading guard retained `if not argv or argv[0] != "gh" or len(argv) < 2: return False, None, None`.
Consequently, `curl` and `wget` calls returned `(False, None, None)` immediately at the top.
The sibling function `_argv_update_branch` added in the same commit had the correct guard (`if not argv or len(argv) < 2:`).
The code parsed and imported cleanly,
and the regression was surfaced by Claude code review.

- **Do:** audit all early-return guards between the function signature and the modified branch whenever adding new supported tools or command shapes.
- **Do:** add unit tests for every distinct tool or prefix added to an alternative branch.
- **Don't:** assume that because an adjacent sibling function implemented the widened guard correctly, a duplicate or sibling function in the same file did as well without direct inspection.

---

## 4. Detached Timers & Monitoring Services

- **[`monitor-open-prs.py`](../hooks/monitor-open-prs.py)**: Background daemon reconciling every open GitHub PR the authenticated user opened or is assigned to, plus every one the `github-actions` app opened under an owner that user works under, and every GitLab merge request they authored, every two minutes (`gh` and/or `glab`).
- **Detached Execution**: Automatically started and verified via `ensure-open-pr-monitor.py` on session start.

---

## 4.5 A warn-only hook that fires and is ignored is not automatically a hook that should block

The checklist below covers building a hook.
This section covers the question that arrives afterwards, when a warn-only
guard fires on the same mistake several times in one session and the mistake
happens anyway: does the recurrence license escalating it to a block?

**Usually not, and recurrence alone never settles it.**
[`deterministic-tools`](../shared/principles/deterministic-tools.md)'s
third-occurrence bar decides whether an instrument should *exist*.
It says nothing about strength, and reading it as an escalation trigger is a
category error --- the bar counts occurrences of the mistake, while the
strength question turns on how often the guard's condition is satisfied by
*correct* behaviour.

Three questions decide it, in order, and only the third is about the
recurrence.

1. **Is the condition decisive, or only suggestive?**
   A blocking guard on a suggestive condition refuses correct work, and the
   corpus's own repeated finding is that such a guard gets switched off ---
   which costs every true positive it would ever have caught, not just the
   false ones.
   Where the information needed to decide is *not in the artifact the hook can
   see*, no amount of recurrence makes it decisive.
2. **Does the warning already name the concrete remedy?**
   A note that says "this is wrong" and a note that supplies the exact
   rewrite are different instruments.
   Escalating before the note is actionable escalates the wrong thing.
3. **Only then: did it fire, get read, and get ignored?**
   If 1 and 2 both hold and the mistake still recurs, the failure is in
   reading rather than in detection, and a `PreToolUse` `additionalContext`
   note is structurally weak against it --- the note arrives alongside a tool
   call the model has already composed, so it argues against a decision
   already made.
   That is a real limit, and a limit of the *class* rather than a defect in
   the individual hook.

- **Do:** ask whether the condition is decisive before treating a recurrence as
  an escalation signal.
- **Do:** record a recurrence-under-warning even when the answer is that no
  stronger guard is warranted --- the stated reason is what stops the question
  being reopened from scratch next time.
- **Don't:** read `deterministic-tools`'s third-occurrence bar as a bar for
  strength; it decides existence.
- **Don't:** escalate a suggestive condition to a block --- a guard that
  refuses correct work gets disabled, and its true positives go with it.

(Morrison-Lab/ai-config#3180's session, 2026-09-04: reading `$?` immediately
after a pipeline --- so the status read is `tail`'s rather than the command's
--- recurred three times, with
[`warn-status-read-after-pipe.py`](../hooks/warn-status-read-after-pipe.py)
warning each time.
Assessed against the three questions and left warn-only.
Its condition is suggestive by construction, which its own docstring states:
the read is correct under `pipefail` and correct whenever the last stage is
the one meant, and *which* the author wants is not in the command string, so
no lexical instrument can decide it.
Its note already names both remedies with concrete rewrites --- `rc=$?` before
the pipe, and `${PIPESTATUS[0]}` --- along with the `SIGPIPE` reason not to
reach for `pipefail` first.
So both earlier questions hold and the residue is question 3, which is the
class limit above rather than something this hook can fix.
The mechanism is owned by
[`errexit-is-not-uniform`](../shared/coding/errexit-is-not-uniform.md)'s "A
pipe discards the status of everything left of it"; the separate `&&`-chain
shape the guard does not reach is recorded there and tracked separately.)

---

## 4.6 Asymmetric error costs in warn-only hooks: prefer over-warning to brittle narrowing

A warn-only hook (`exit 0`, `additionalContext` or `systemMessage`) cannot block execution.
Therefore, its two error directions have sharply asymmetric costs:
- **False positive**: Costs a single advisory message that the author reads and dismisses in seconds.
- **False negative**: Silently fails to warn about a genuinely risky command, defeating the entire purpose of the guard.

When a review finding points out an edge-case false positive in a warn-only hook (such as an unrelated wrapped command like `nice mycommand git push` or flags to commands like `sudo`/`env`), attempting to narrow the regex by enumerating option grammars (`-[unskagChD]`, etc.) is an anti-pattern.
Command wrapper flag grammars are unbounded across tools and operating systems (`sudo -p "prompt"`, `sudo -U user`, `env -S "args"`, `nice -n 5`, etc.), and enumerating them cannot converge.
Each narrowing step trades a cheap false positive for an expensive, silent false negative on real commands.
For a warn-only hook, accept benign false positives on rare command-argument shapes as the intended, cheaper error, and keep the matcher permissive to prevent false negatives.

(Measured on `hooks/flag-chained-push.py` across five review rounds, Morrison-Lab/ai-config#3302: narrowing `LEAD_RE` to silence `nice mycommand git push` introduced silent false negatives on `sudo -p`, `sudo -U`, and `env -S` chained pushes.
Resolved by restoring the permissive skip-loop and documenting the trade-off.)

---

## 4.7 A guard's discharge condition is where it dies silently

Warn-only buys tolerance for false **positives** --- noise a reader dismisses.
It buys nothing for a false **discharge**, which makes the hook indistinguishable from one that never ran.
So the trigger gets the attention and the discharge gets the defect, because a guard that fires too often is visible and a guard that has quietly disarmed itself is not.

Five failures, all measured on drafts of [`no-unchecked-empty-pr-claim.py`](../hooks/no-unchecked-empty-pr-claim.py) (ai-config#3755, review rounds 1 to 3), and all invisible to a passing test suite.

**The query that produces the defect is not evidence against it.**
The guard warns when a pull request is called empty without its commit list being read, and its first draft accepted the mergeability query --- the very query that returns `changed_files` --- as that read.
So performing the misreading discharged the guard against the misreading, and it was silent on the incident its own registry entry cited as its measurement.
Ask of every accepted read: could this read be the one that caused the error?

**An unscoped discharge is satisfied by the wrong subject.**
That same draft asked whether a commit-list read appeared anywhere in the session rather than whether one appeared for *the pull request the claim was about*, and a triage sweep reads many.
Scoping it per number is not enough either: returning on the first number that has evidence silences a batch close because one of its pull requests was checked.
Require evidence for **each** subject the claim names.

**Evidence must be a query, and a tool call is not automatically one.**
The second draft drew the line at calls versus results, reasoning that results carry file content while calls carry a query.
That distinction does not hold.
A `Bash` call carries a path, and a `reply`, `update_status` or `add_issue_comment` call carries the agent's own prose --- so writing "I have not run `get_commits` for #3737" into a comment discharged the guard, which is the first draft's failure with the direction reversed.
Allowlist the tools whose input is a query, and reject a command carrying a message body.

**A serialized blob is not the text the pattern was written for.**
The third draft read evidence from `json.dumps(tool_input)`, which encodes a newline as the two characters backslash and `n`.
So `[^\n]` never terminated at a line, and a window meant to span one command spanned the whole script --- discharging the guard from a `git log` two lines away from an unrelated PR number.
The mirror case is a `\b` before a command name, defeated by the `n` that escaping glues to it, so a genuine `gh api .../commits` read at the start of a later line was rejected and its author warned to do what they had just done.
Both were found on the real transcript rather than on a fixture.
The same call's free-prose `description` field rode into the blob beside its command, so a PR number mentioned there discharged the guard as though a query had named it.
Extract the field you mean, and match it as text rather than as its serialization.

**An exemption needs a scope as much as a trigger does.**
The claim was windowed to 240 characters and the "this close is justified" exemption was searched over the whole message, so one correctly-justified close in a batch recap exempted every unjustified one beside it.
Scope a per-item exemption to the item --- here, to the sentence.

None of this is caught by the test suite, because a fixture transcript contains only what the case needs.
The session that produces the defect contains everything else, which is what [`fixtures-are-not-evidence`](../shared/workflow/fixtures-are-not-evidence.md) is about.
Two things follow.
Run a new transcript-reading hook against a real transcript truncated at the message it is meant to catch, before believing a green suite.
And take the tool mix from that transcript rather than from intuition: the measured session ran 323 `Bash` calls, 44 `update_status`, 39 `pull_request_read` and 23 `reply`, and **zero** `Read`, `Grep` or `Glob` --- so a denylist naming the file tools excluded nothing at all while the two families that defeat it were most of the traffic.

A measurement quoted in the lesson has to be the measurement.
The first version of this section said an unscoped test "was discharged by the 39 unrelated reads the real session had already issued".
Both halves were wrong: the 39 were all the pull-request reads, of which 13 (method `get`) plus one REST call actually matched, and **zero** were commit-list reads of any kind.
The causal claim was wrong too --- the silence came from accepting the mergeability query, and either narrowing alone would have fixed it.
`shared/workflow/metacognitive-monitoring.md`'s rule for a cause claim, ask what else explains the same observation, is the check that was skipped.

- **Do:** exclude the query whose misreading is the defect.
- **Do:** require evidence for every subject the claim names.
- **Do:** allowlist query-bearing tools, and derive the mix from a real transcript.
- **Do:** scope a per-item exemption to the item.
- **Do:** replay a real transcript at the offending message as the last check.
- **Don't:** accept a session-global "did this token appear anywhere" test.
- **Don't:** assume a tool call carries a query --- most of them carry prose or a path.
- **Don't:** read a passing fixture suite as evidence the guard fires in a real session.

## 4.8 A guard that cannot resolve a legitimate action, with an unreliable override, manufactures a dead end at the prohibited bypass

This is a design duty for the person (or session) **authoring** a guard, not a rule about how to respond once blocked by one --- that half is already covered above, in the `no-push-without-self-review.py` table row and in [`check-before-pushing.md`](../shared/workflow/check-before-pushing.md)'s "Out-of-band publish channels must not bypass push guards": the sanctioned response to a refused push with no working override is to stop and report, never to route around the guard through the Contents API, GraphQL, or an MCP write tool.
That prohibition is correct and this section does not weaken it.

The design gap it exposes is upstream of the prohibition.
`no-push-without-self-review.py` (unregistered since [#4177](https://github.com/Morrison-Lab/ai-config/issues/4177)) resolves the commits a push would ship against the **session's own working directory** rather than the repository and worktree the push actually targets, so a legitimate cross-repo or cross-worktree push --- one carrying a genuine clean verdict for the right commit --- could be refused with "could not be resolved to a commit," a failure that has nothing to do with whether the commit was reviewed.
`ALLOW_UNREVIEWED_PUSH=1` is the documented escape valve for exactly this situation, but the auto-mode permission classifier can deny that override too --- see [`mistake-patterns.md`](mistake-patterns.md)'s Pattern 43 ("Auto-Mode Push-Guard Deadlock") and its recurrences in [`mistake-patterns.cases.md`](mistake-patterns.cases.md), which record the same override succeeding on an unrephrased retry more often than not.
So the refusal measured here is **intermittent, not stable**: the guard's own message, when it fires, recommends exactly the sanctioned response --- stop, explain, and let the user add a Bash permission rule or push manually --- which is a real path forward, not a dead end.

What composing a mis-resolving guard with a classifier-vulnerable override actually costs is narrower than "no way forward": it makes the **unguarded** path (the Contents API, `gh api`, an MCP write tool) the most *available* one at the exact moment the sanctioned ones look exhausted, which is a design cost worth naming even though a sanctioned path --- retry, then escalate --- remains open throughout.
That is the failure mode worth designing against, not a structural deadlock: a session under `Stop`-hook pressure, several denials into a session, is more likely to reach for the channel that asks no questions than to retry the identical command once more or stop and report, even though retrying or stopping is what the guard's own refusal message asks for.

The transferable design principle, for any guard we author that gates a real action behind a resolution step and an override: **the resolution should correctly handle every legitimate invocation shape (not just the common one), and the override should be reliably reachable when resolution fails** --- not because getting either wrong strands the session, but because it raises the pull toward the one channel the corpus has to prohibit outright.

- **Do:** when authoring a guard that resolves a target (a repo, a worktree, a ref) before deciding, test it against an invocation from **outside** the common case --- a different repo, a different worktree, a fresh branch with no remote-tracking ref --- not just the case the guard was written for.
- **Do:** when a guard's own documented override can itself be denied by a separate mechanism (the auto-mode classifier, a permission policy), treat that composition as a first-class failure mode of the guard, not a separate, unrelated problem.
- **Do:** retry an identical denial once, and stop and report if it still fails, per Pattern 43's canonical Do --- both are sanctioned paths that a mis-resolving guard makes easy to skip past.
- **Don't:** treat "there's a sanctioned override" as having closed the gap if that override's own reliability was never verified under the conditions that make the primary guard fail.
- **Don't:** read a single denial, or a single mis-resolution, as evidence of a structural deadlock --- Pattern 43's own retry evidence shows the same override succeeding minutes later with nothing changed.

(Measured 2026-09-21, [ai-config#3412](https://github.com/Morrison-Lab/ai-config/issues/3412), a cross-repo/cross-worktree push refusal on branch `fix/unread-issue-comments-guard`: "With `git push` refused and the env prefix denied, what remains reachable is the Contents API or `gh api` --- both of which reach the remote and consult no guard at all.
A guard that cannot evaluate a legitimate push, whose documented override is blocked, makes the unguarded path the only path."
That framing was itself corrected in a later comment on the same issue thread: the refusal turned out to be intermittent rather than stable, and the override succeeded on a later, unrephrased retry --- see Pattern 43's occurrence ledger in [`mistake-patterns.cases.md`](mistake-patterns.cases.md).
The session did not take the unguarded path;
it retried the override and reported the corrected scope rather than the first, more alarming reading.)

---

## 4.9 A guard that calls the network has to finish well inside its registered timeout

A command hook killed at its `hooks.json` `timeout` does not emit a deny, and the harness treats a hook failure other than an explicit deny as non-blocking.
So a PreToolUse guard that makes a network call inherits a fail-open path the moment the call can outlast the timeout: a slow network turns a refusal into an allowed action.

`no-unauthorized-merge.py`'s infra-PR grant (ai-config#4085, #4088) reads a PR's head SHA and file list with two `gh api` calls under a hook registered at `timeout: 10`.
The first draft gave each call its own 20-second timeout, a combined 40 seconds against a 10-second kill, found only on an adversarial re-read before push.
The shipped version shares one 6-second budget across both calls, returns "no determination" (which denies) when it runs out, and a test reads the registered timeout from `hooks.json` and fails if the budget comes within 2 seconds of it.

- **Do:** give every network call in a guard one shared deadline, and make running out of it deny.
- **Do:** pin the budget against the registered timeout in a test that reads `hooks.json`, so raising one without the other fails CI.
- **Don't:** give each call its own timeout.
  The sum is what the kill measures.

The pure-move grant (ai-config#6189) adds up to four more reads (the PR's diff and body, and a cross-repo companion's), on its own 8-second budget after the path fetch's 6, so the hook's registered timeout went from 10 to 20 seconds and the budget test now sums both.

## 5. Adding & Modifying Hooks: Checklist

When authoring a new hook:
1. Place the implementation script in `hooks/<name>.py` (or `.sh`).
2. Add comprehensive unit tests in `hooks/test-<name>.py`.
   A hook that parses Bash commands imports `scripts/lib/shellcmd.py` (`shell_c_expansions`, `simple_commands`) and matches whole argv tokens, never a command-position regex of its own.
   [ai-config#5678](https://github.com/Morrison-Lab/ai-config/pull/5678) spent four review rounds on a hand-written one before switching to the splitter.
   [`shell.md`](shell.md#a-hook-that-parses-bash-commands-reuses-scriptslibshellcmdpy) has the case.
   A test that runs `git` calls `isolate_test_process()` from `scripts/lib/git_config_env.py` right after its imports, before any fixture.
   Its `git init` and `git clone` fixtures pin the branch (`-b main`), since the default branch name varies by machine;
   `scripts/check-unpinned-git-fixtures.py` fails one that does not.
   Without that call, an inherited `GIT_DIR` or `OLDPWD` sends the test's commits to the caller's checkout when the file is run on its own ([ai-config#6744](https://github.com/Morrison-Lab/ai-config/issues/6744)).
   `scripts/test_git_config_env.py` fails when a suite that passes a `"git"` argument list lacks the call.
3. Register the hook under the correct event and matcher: a `PreToolUse`, `UserPromptSubmit` or `Stop` hook in [`hooks/run-all.json`](../hooks/run-all.json), and any other in [`hooks/hooks.json`](../hooks/hooks.json).
4. Add a row to the README hooks table in [`README.md`](../README.md#enforcement-hooks-hooks).
   The row's matcher list must equal the groups for that script in those files joined by `, `, in file order:
   `check-hook-catalog.py` concatenates the groups as it meets them and compares the string, so `(Agent, Task, Workflow)` fails against a manifest that lists `Task` before `Agent`.
   Write the manifest first, then copy its order into the row (measured 2026-09-01, ai-config#2930).
   An alternation matcher such as `Write|Edit|NotebookEdit` is ONE group, so it occupies one item of that list;
   its pipes must be backslash-escaped in the README cell (`Write\|Edit\|NotebookEdit`), because a bare `|` ends a markdown table cell.
   A bare pipe makes the row fail to parse at all, which surfaces as the unrelated-sounding "registered but undocumented" failure rather than as a row-syntax complaint (ai-config#2535).
5. Update this catalog in [`memories/hooks.md`](hooks.md).
6. Validate with:
   ```bash
   python3 scripts/check-hook-catalog.py
   python3 scripts/check-hook-output-shape.py
   python3 scripts/check-hook-file-resolution.py
   python3 scripts/check-hook-test-argv.py
   python3 scripts/test_hooks.py
   ```
   The third is the gate a new hook trips most easily: resolve the hook's own path with `os.path.realpath(__file__)`, never `abspath`.
   See [Resolve a hook's own directory with `realpath`, never lexical `abspath`](hook-lessons.md#resolve-a-hooks-own-directory-with-realpath-never-lexical-abspath).
   Add `python3 scripts/check-leadin-counts.py` whenever the change touches prose, since a bold-header paragraph added to an enumerated section moves a count stated several lines above it.
7. Run every gate again after the LAST edit to any file in the change, and read a reading taken before that edit as expired.
   A formatter is an edit: `scripts/semantic-line-breaks.py --write` reflowed a paragraph in this file after the gates had been run and turned its first line into a bold header, which broke `check-leadin-counts.py` on a branch already reported green (measured 2026-09-17, ai-config#3755, review round 3).
   The failure is not carelessness about running checks --- the checks were run --- but the same stale-reading class `hooks/no-stale-pr-status.py` guards for a PR's check state, applied to a local gate.
   It reads as finished precisely because the work of checking was genuinely done.

## 5.5 A hook test that invokes the real hook is not hermetic against live git state

A test that runs the real script as a subprocess is the right design for testing what the hook actually emits --- but when the hook branches on live repository state (current branch, dirty/unpushed status), a fixture covering only one branch of that decision fails, in its ordinary and correct way, the moment the checkout is on the other branch.
The defect sits in the *shared* dry-run suite rather than in the per-hook file: `test_flag_unassigned_worktree` lives at `scripts/test_pretooluse_dry_run.py:179`, which invokes each hook once against whatever checkout it happens to run in.
The dedicated `hooks/test-flag-unassigned-worktree.py` is not the offender --- it already builds scratch repos with a real `origin`, branch, and dirty/clean state, which is exactly the hermetic construction this section argues for.
This is not a flake: it is the hook doing exactly what it was written to do, against a checkout the test never controlled.

`flag-unassigned-worktree.py` warns on a default-branch, clean checkout and denies on a non-default-branch checkout carrying uncommitted or unpushed work.
Its test asserted only the warn shape (`additionalContext` present).
Run from an ordinary feature-branch worktree with committed-but-unpushed work --- the normal state of any active PR-development worktree in this repo --- the hook correctly returns `deny`, and the test correctly fails, reading exactly like a regression.

**When a test like this fails, the first question is not "is the test wrong" but "which of two different things happened": did a concurrent edit change the git state mid-run, or does the test's fixture simply not cover the branch the checkout happens to be on right now?**
Both produce the identical failure text pattern, so the failure alone cannot distinguish them.

The discriminator is a run on a quiet, committed tree: `git status --short` empty, no other process touching the worktree, verified immediately before the run.
A failure that disappears there was contamination from concurrent editing.
A failure that survives it is not --- it is a real gap in what the test covers, however plausible "just contamination, re-run it" sounds when several worktrees are active at once and re-running is the path of least resistance.

- **Do:** mock or explicitly construct the git-state precondition (branch name, dirty/unpushed status) for each branch of a hook's own decision, rather than asserting against whatever the ambient checkout happens to be.
- **Do:** before dismissing a live-git-state test failure as contamination, commit and stop editing, then re-run once on that quiet tree --- a failure that survives is real.
- **Don't:** read "several worktrees were active" as sufficient explanation for a test failure without the quiet-tree re-run;
  that reasoning explains away a real defect exactly as easily as a contaminated one.
- **Don't:** write a test for a git-state-branching hook that exercises only the branch whichever checkout you happened to test from was on.

(Measured 2026-09-09 on `Morrison-Lab/ai-config` PR #3426's worktree: three consecutive `run-local-validation.py` runs hit `test_flag_unassigned_worktree`'s failure.
The natural reading was contamination from the several worktrees active at once, and [ai-config#3431](https://github.com/Morrison-Lab/ai-config/issues/3431) rules that out for all three: the failure text varied only between "uncommitted tracked changes" and "unpushed commits", tracking whichever pending-work condition held at that moment, and "both are real, live facts about the checkout, not stale or racing state."
Every run was `flag-unassigned-worktree.py` correctly returning `deny` against a fixture that only ever constructed the `warn` case.
The quiet-tree run is what makes that distinguishable: without a control run on a committed, unedited tree, "several worktrees were active" explains a real defect exactly as comfortably as a contaminated one.)

**CI structurally cannot see this failure, which is why it survives being
diagnosed.**
The section above establishes what the failure is and how to tell it from
contamination.
What it leaves implicit is where it can occur, and that turns out to be one
place only.
`flag-unassigned-worktree.py` reaches its deny path solely on a non-default
branch carrying uncommitted tracked changes or unpushed commits, and its own
docstring records that every read on that path fails toward *not* denying ---
a non-repository working directory, a detached `HEAD`, an unresolved default
branch, or any error.
A pull-request checkout satisfies the branch half and never the pending-work
half, because `actions/checkout` leaves no uncommitted tracked changes, so the
deny path is unreachable there and the warn assertion holds.

That makes the red a local-only event, appearing in a pre-push sweep and
nowhere else --- which is exactly the setting in which a red is cheapest to
attribute to the several worktrees running at once and re-run away.
The section above gives the quiet-tree control that settles it; this says why
nothing else will.
Read a test that can only fail locally as under-covered rather than as flaky,
and note that a green CI run is not evidence about it in either direction.

- **Do:** ask where a hook test's deny path can be reached before reading a
  green CI run as covering it.
- **Don't:** treat CI green on a hook that branches on live repository state as
  evidence the branch the test misses is fine --- a PR checkout can reach only
  one of the branches.

Tracked as [ai-config#3431](https://github.com/Morrison-Lab/ai-config/issues/3431)
(2026-09-09) and again as
[ai-config#3744](https://github.com/Morrison-Lab/ai-config/issues/3744)
(2026-09-17, filed by a session that hit the identical failure on
`test_flag_unassigned_worktree` and reached the same root cause and the same
proposed fixes; read as a probable duplicate of #3431, and confirm before
working either).
Issue #3744 carries the two-tree measurement this paragraph rests on: the same
commit and the same suite give `Ran 17 tests ... OK` from a clean checkout of
`aa32a3c1` and `FAILED (failures=1)` from #3690's dirty `work/3690` worktree,
while `validate` on that PR's own head passed the suite in CI.

## 5.6 A hot-path guard's own correctness suite does not exercise its performance envelope --- test adversarial-length input separately

A guard's test suite proves each case classifies correctly.
It says nothing about how the classifier's own helpers scale, because every hand-written fixture is short and every hand-written example naturally parses.
A scan-forward-per-match helper --- one that, for each match found, walks forward through the remaining text looking for its counterpart --- is linear per call and quadratic in aggregate whenever the input can carry many unresolved matches at once.
`hooks/no-unauthorized-merge.py` has hit this same trap three times, by three different routes, and every one of the adversarial inputs is **unbalanced**: a repeated opener with no matching closer, which a correctness-case list never constructs because a human naturally writes examples that parse.

- `VAR_PREFIX`'s bounded-repetition note: an unbounded empty-expansion prefix rescanned the rest of a long substitution chain from every command position --- 610ms on 800 chained backtick pairs, fixed by capping the repetition.
- `live_operand_test`'s precompute-and-bisect note: scanning for an executor per quote was quadratic in the number of quoted spans --- 1787ms at 2000 quoted spans, fixed by precomputing separator and executor offsets once and answering each quote with a binary search (305ms).
- The #1308 fix (PR #3635, not yet merged at the time this entry was written --- the branch carried only an empty placeholder commit, so these figures are as reported by the implementing session rather than independently re-measured here): a `_matching_paren(text, open_idx)` helper that scanned forward from each `<(` measured 130ms at 500 repeated `bash <(` opens with no closing paren, 438ms at 1000, 1712ms at 2000.
  It was rewritten as one quote-aware stack pass building an `open -> close` map in a single linear scan, 29ms at 2000.
  A 260-case correctness suite passed at every stage, including with the quadratic version.
  The defect was found only by deliberately constructing the adversarial-length input.

- **Do:** for any scan-forward-per-match helper added to a `PreToolUse` guard, time it separately against repeated, unbalanced instances of its own trigger token (a repeated opener with no closer, a repeated separator with no terminator) at increasing counts, and confirm the growth is linear.
- **Do:** prefer one linear pass that builds a lookup structure (a stack, or precomputed offsets answered by binary search) over any helper that re-scans remaining text per match.
- **Don't:** trust a green, all-cases-pass correctness suite as evidence about a hot-path guard's scaling --- a suite built from hand-written cases is built from balanced input by construction and cannot exercise this.
- **Don't:** treat this as closed after one helper's fix --- three separate helpers in the same file have hit it by three different routes.
  A new scan-forward-per-match helper anywhere in `hooks/` is a candidate until measured against unbalanced input.

## 5.7 A test invoking a `.sh` hook as `sh <path>` can never see a missing exec bit

Every hook suite in this repo runs a shell-script subject by handing its path
to `sh` (or an equivalent explicit interpreter), which is hermetic and
correct for testing what the hook *emits*.
But a `.sh` hook is registered in `hooks.json` as a bare quoted path, so the
real harness execs it directly rather than passing it to a shell --- and on
that path, mode `100644` fails with `EACCES` instead of running.
A suite that always supplies the interpreter the real invocation does not
can never observe this: the catalog row is present, the binding is correct,
and the suite is green while the hook is permanently dead in production.

The general form: when a test harness supplies something the real
invocation does not (here, the interpreter; elsewhere, an argument, an
environment variable, a working directory), the suite is blind to the
*absence* of that thing by construction, no matter how thorough its
case list is.

- **Do:** for any `.sh` hook, check its exec bit as recorded in the git
  index (`git ls-files -s hooks/<name>.sh`, expect `100755`) as a check
  independent of the test suite, since the suite's own invocation style
  cannot exercise this.
- **Do:** ask, for any test harness, exactly what it supplies on the subject's
  behalf that the real invocation path does not.
- **Don't:** read a green hook-test suite as evidence a `.sh` hook is
  correctly installed --- it proves the script's logic, not its mode bit.

(Morrison-Lab/ai-config#3647, which closed #3624, merged 2026-09-14: a `.sh` hook shipped at mode `100644` in its first commit,
undetected by the suite for exactly this reason, and caught only by
adversarial review rather than by anything in the repo.
The mechanism now exists as `check_executable_bits` in
`scripts/check-hook-catalog.py`; see
`memories/git.md`'s `git ls-files -s` stage-semantics entry and
`shared/principles/fail-fast.md`'s aggregate-count entry for how that check
itself needed two more rounds to land soundly.)

## 5.8 A splice that locates only the first occurrence silently under-inspects a `replace_all` edit

`hooks/warn-new-line-breaks-on-edit.py` classifies an `Edit` by splicing its `new_string` over `old_string` into the file on disk, then running the checker on the spliced result.
(That hook is not on `main` yet: it lives on the still-open ai-config#3690, so a reader looking for `splice_edit` in the tree will not find it until that PR merges, and this entry goes stale if the PR changes further or does not land.)
Its `splice_edit` located the match with `existing.find(old)` and stopped there, never reading `tool_input.get("replace_all")`.
A single-occurrence edit is inspected correctly.
A bulk find-and-replace is inspected at exactly one of its occurrences and silently misses every violation the edit introduces at the others --- and a bulk substitution is the edit most likely to introduce a style violation at scale, since the same inserted text lands repeatedly with no per-site review.

The docstring said the function returns "the file as the edit would leave it," which was true for the input every hand-written test fixture used (a single occurrence) and false for the input `replace_all` names.
This is the code-correctness form of [`ardi`](../shared/workflow/ardi.md)'s "Attempting the base form of a command is not attempting its variants": the base case was verified, the flagged variant was not, and the claim in the docstring does not scope itself to the case it actually covers.
The discriminating test case is non-obvious for the same reason a mutation can survive by masking (see `shared/workflow/algorithmatize-checks.md`'s "A surviving mutation is a question before it is a coverage gap"): the same substituted text is inserted at every occurrence, so it looks like it must violate at all of them or none, and a fixture built that way can never separate "checks every occurrence" from "checks the first one."
It discriminates only when the *context* differs across occurrences --- one inside a fenced code block, one in prose --- which generalizes to any check whose verdict depends on surrounding context rather than on the inserted text alone.

A second, distinct finding from the same review round belongs beside it rather than folded in: no fixture placed a violation exactly on the edit window's boundary, so off-by-one mutants at either edge of the `(lo, hi)` range survived the whole suite (19 assertions, 5 declared mutations) with nothing to show for it.
A one-line `new_string` that lands on both boundaries at once kills both mutants with one case, which is what closed it (24 assertions, 8 mutations).
This is not the masking mechanism the "surviving mutation" section above covers --- nothing hides the boundary mutant's effect --- it is a plainer gap: the boundary is a distinguished value of the input space, and a fixture assembled from typical inputs never happens to land on it.

- **Do:** when a splice, scan, or match locates one occurrence via `find`/`search`, check whether the tool schema carries a "do this everywhere" flag (`replace_all`, `global`, `all`) before trusting the single-match result covers the call (measured: the pre-fix `splice_edit` at `ad5601b0` used a bare `existing.find(old)` and never read `replace_all`).
- **Do:** for a check whose match spans a numeric window, add at least one fixture whose interesting condition sits exactly on the window's boundary, not only strictly inside it (measured: 19 assertions and 5 mutations before, 24 and 8 after, with the two boundary mutants surviving the former suite).
- **Don't:** read a docstring's "the file/result as the edit would leave it" as verified for every flag the tool accepts, when every fixture backing it used the same flag value (measured: that docstring shipped at `ad5601b0` over a first-occurrence-only splice).
- **Don't:** treat a same-inserted-text-everywhere fixture as covering a `replace_all` path --- it cannot distinguish "checked once" from "checked at every site" unless the surrounding context differs per occurrence (inferred from the mechanism: the checker's verdict depends on each occurrence's surrounding context, so identical inserted text cannot separate the two behaviours).

(Morrison-Lab/ai-config#3690, review round 3, 2026-09-17, fixed in `01b8b07b5b`.
Three findings on `splice_edit`; the two above are recorded here.
The third, a fixture repo missing a vendored `scripts/semantic-line-breaks.py` that let every warning take an unguarded branch, is a fixture-completeness instance already covered by [`fixtures-are-not-evidence`](../shared/workflow/fixtures-are-not-evidence.md) rather than restated here.)

## 5.8a Testing a deny hook that reads other people's text

Moved to [`deny-hook-testing.md`](deny-hook-testing.md) to keep this file under the 1250-line gate (#6386).

## 5.9 A denial message's remedy should name the condition, not prescribe an action the harness may not support

Section 4.5 above asks whether a warning "already names the concrete remedy" before treating a recurrence as an escalation signal.
Concreteness is not the whole test: a remedy can be perfectly concrete and still be wrong for the session reading it, when it prescribes one specific action ("dispatch it in the foreground") that assumes a capability the current harness does not actually offer.

A harness whose subagent dispatch never returns synchronously -- no `run_in_background` field to set, or the field set and ignored -- cannot follow "dispatch in the foreground" at all.
The message then reads as a mistake the author must have made (they must have backgrounded it) rather than as a gap in what the harness reports, and it leaves no next step: the one action named is unavailable, and nothing else is offered.

`shared/workflow/separate-reviewer-dispatch.md`'s "A harness that always backgrounds the `Agent` tool" section (ai-config#3045) is the concrete instance and its concrete escape hatch (`ALLOW_UNREVIEWED_PUSH=1`, stated plainly, with the reason recorded).
This entry is the general authoring lesson it implies for any future guard: prefer describing the **condition** the guard needs satisfied ("a synchronous reviewer verdict for this commit exists") over prescribing the **action** most sessions would take to satisfy it, and pair a prescribed action with a stated fallback whenever the harness might not support it.

- **Do:** phrase a guard's remedy around the condition it is checking for, naming the usual action as one way to satisfy it rather than the only way.
- **Do:** when a specific action is genuinely required (an env var, a specific flag), still name the fallback that applies when the harness cannot perform the usual action.
- **Don't:** write a remedy that assumes every harness can perform the same action synchronously -- a dispatch, a foreground run, a specific tool call -- without naming what to do when it cannot.

## 5.10 Widening a Bash hook's scan: test the benign carriers and the forms that run, in the same change

A widening that fixes false negatives by scanning more of the command can start firing on text that only *mentions* the pattern.
Measured 2026-10-08 on [ai-config#4398](https://github.com/Morrison-Lab/ai-config/pull/4398), which adds a warn-only `PreToolUse` hook.
A round-1 review fix made it scan the raw command text for `$(...)` substitutions, and it then fired on ordinary `git commit -m "$(cat <<'EOF' ... EOF)"` messages that described the pattern.

Stripping heredoc bodies is not a safe general fix.
Whether a body runs depends on the whole pipeline, not only on the delimiter's quoting:
`bash <<'EOF'` and `cat <<'EOF' | bash` both execute a `$(...)` in a quoted-delimiter body (measured with `echo a $(echo RAN) b` as the body), and an unquoted `cat <<EOF` body expands one.
[`memories/debugging.md`](debugging.md#security-hook-dont-heuristic-strip-heredoc-bodies-to-silence-a-false-positive) records three stripping attempts on a blocking hook that each opened a full bypass, and concludes that a blocking hook should scan the full token stream and accept the false positive.
For a warn-only hook, 4.6 above makes the same call for rare argument shapes.
The #4398 hook at first blanked every heredoc body with `shellcmd`'s `_heredoc_free`, which missed both forms.
It now scans the two kinds of body that run and leaves the rest blanked ([ai-config#4408](https://github.com/Morrison-Lab/ai-config/issues/4408)):
`shellcmd.stdin_shell_scripts` returns the text a local shell reads,
and the hook's own `_heredoc_substitutions` returns the substitutions in a body whose delimiter is unquoted.

- **Do:** when widening what a hook scans, add both halves of the test matrix in the same change:
  NO-FIRE cases for a `cat <<'EOF'` commit message, a single-quoted or `--body-file` PR body, and a `#` comment that quote the pattern,
  and FIRE cases for an unquoted `<<EOF` body, `bash <<'EOF'`, `cat <<'EOF' | bash`, and a double-quoted `--body` that each carry a real `$(...)`.
- **Do:** decide which side of the false-positive/false-negative trade the hook takes, and write the losing cases into its docstring.
- **Don't:** silence a commit-message false positive by stripping heredoc bodies without the FIRE cases above in the suite.

## 6. A guard that keeps firing after you satisfied it: stop, and read the copy that runs

[`keep-checkouts-fresh`](../shared/workflow/keep-checkouts-fresh.md) already carries this defect in full --- the fail-open direction of a dated constant, why the newest cache directory is not a valid proxy for the loaded copy, and the `ps -eo args` capture that resolved it.
Read that section for the mechanism;
this one adds only what a second occurrence measured.

Confirmed again 2026-09-07, and it is the same artifact that fragment names:

```
.../local-agent-mode-sessions/<s>/<s>/rpm/plugin_<id>/hooks/no-unreviewed-pr.py
    MORATORIUM_END = 2026-09-01   mtime Sep  1 22:42
```

one such file across the tree, while the repo, the marketplace clone and `~/.claude/hooks` all carry `2026-12-01`.
Derive the cache split rather than citing a remembered number, since the classes are three and not two:

```bash
cd ~/.claude/plugins/cache/<marketplace>/<plugin>
for f in */hooks/no-unreviewed-pr.py; do
  grep -q "2026, 12, 1" "$f" && echo new \
    || { grep -q "2026, 9, 1" "$f" && echo old || echo no-constant; }
done | sort | uniq -c
```

Here that gave 3 new, 5 old and 1 carrying no `MORATORIUM_END` at all --- and a first pass that branched on the new date alone scored the constant-less copy as old, reporting 6.
Several directories sharing a value is exactly why that fragment rules the newest-directory proxy out.

**The increment: the demanded action was not free, and not idempotent.**
`no-unreviewed-pr.py` fired four times, each firing naming one to three PRs, and each was satisfied with the prescribed command and verified landing at the current head.
Four firings is therefore ten REQUESTS, not four: the guard names every PR still outstanding on each firing, so the cost per firing grows with the number of PRs open.
The ten resolve as 4 requests on one PR and 3 on each of two others, matching the review counts observed (4, 3 and 3).
Ten requests later the account-level Copilot quota was exhausted and every resulting review read `Copilot was unable to review this pull request because the user ... has reached their quota limit` --- a skip notice, which [`mwc`](../skills/mwc/SKILL.md)'s Scope Limit says clears nothing.
So all ten spent a shared quota and moved no PR toward merge.

That is what makes repeating a demand costly rather than merely tedious, and it is the reason to break the loop at the first satisfied-and-verified attempt rather than the fourth.

- **Do:** after satisfying a guard's demand ONCE and verifying the result, read a repeated demand as evidence about the guard, not about your compliance.
- **Do:** resolve the loaded copy by the method [`keep-checkouts-fresh`](../shared/workflow/keep-checkouts-fresh.md) prescribes before concluding anything about which file is stale.
- **Don't:** repeat a demanded action that spends a quota, a rate limit, or any outward-facing side effect, merely because the guard asked again.
- **Don't:** infer the running hook's logic from the repo checkout, `~/.claude/hooks`, or the newest cache directory --- on a plugin install none of the three is necessarily what executes.

(Tracked as [#3141](https://github.com/Morrison-Lab/ai-config/issues/3141), the original defect report;
[#3156](https://github.com/Morrison-Lab/ai-config/issues/3156) is its corpus record and [#3185](https://github.com/Morrison-Lab/ai-config/issues/3185) a later recurrence.)

## Read-Only Reviewer Guard Design Principles

`hooks/no-mutation-in-read-only-reviewer.py` enforces read-only discipline across reviewer personas (`adversarial-reviewer`, `Explore`, `Plan`, etc.) to protect shared working trees and indices from accidental contamination (ai-config#3612, #3602, #3584).
Adversarial review (ai-config#3623) established three key boundary requirements for deny-by-default persona guards:

1. **Never conflate review-instruction mentions with read-only roles, but prioritize explicit read-only instructions over prohibited action verbs:**
   A subagent brief saying "Review the diff and then fix every issue you find, committing as you go" is a write-capable fix-and-commit dispatch, not a read-only reviewer.
   However, a guard must not short-circuit on bare action verbs (`fix`, `edit`, `write`, `commit`) without negation awareness.
   Prohibitive briefs (e.g. "Do not edit, fix, or commit anything") or agent definitions stating "Its declared allowlist omits Edit and Write" mention those verbs specifically to prohibit them.
   Explicit read-only instructions (`read-only`, `do not edit/commit`, `make no changes`) must take priority: affirmative write directives qualify review-instruction briefs (`REVIEW_PROMPT_RE`), rather than overriding explicit read-only prohibitions (`RX_READ_ONLY`).
   Asking a read-only reviewer to suggest how to fix or address defects must not unlock write tools or git mutations.
2. **Isolate subagent transcripts from orchestrator transcripts:**
   Parent orchestrator transcripts often record historical subagent dispatches (with `attributionAgent` or `isSidechain: True`).
   A guard scanning transcript records must restrict attribution reads to dedicated subagent transcripts (`subagents/agent-*.jsonl`), preventing an earlier review dispatch from poisoning subsequent orchestrator commands (`git push`, `git commit`).
3. **Distinguish scoping prohibitions from total read-only lockdown:**
   Subagent instructions often scope write boundaries (e.g. "Never edit files outside your worktree.
   Fix the failing tests and commit.")
   or scope staging (e.g. "Make no changes to unrelated files, but fix the reported bug and commit your change").
   Prohibition regexes (`never`, `do not`, `without`, `make no changes`) must require trailing totality indicators (`any`, `anything`, `any files`) or negative lookahead for scoping prepositions (`to any files outside/except`, `to unrelated/other files`, `outside`, `except`),
   preventing scoped tasks from matching `RX_READ_ONLY` so that affirmative write directives (`RX_AFFIRMATIVE_WRITE`, e.g. `and then fix`, `write reproduction tests`, `fix defects and commit as you go`) keep the task write-capable under `REVIEW_PROMPT_RE`.
   Conversely, blanket prohibitions without scoping
   (such as "Make no changes to files")
   must not be excluded by overly broad lookaheads (such as bare `files\b` in lookaheads)
   and must strictly match `RX_READ_ONLY`.

4. **Distinguish Oxford-comma prohibited lists from coordinated write directives:**
   In prohibitive prompts, comma-separated lists of prohibited verbs (e.g. "Do not write code, edit, and commit any files") share the initial negation clause.
   An Oxford serial list carries an internal serial comma (`prior_clause.strip().rstrip(",").count(",") >= 1`) or negative totality phrasing (`any files`).
   In contrast, compound sentences joining two independent clauses with `, and` (e.g. "Don't change config, and commit this") carry affirmative directives in the coordinated clause unless explicitly negated.
   Ensure verb lists in `RX_PROHIBITION` and `RX_NEGATED_WRITE_ACTION` remain symmetrical across prefix and terminal groups (`commit`, `fix`, `apply`, `push`, `rebuild`).

5. **Support interjections between negators and prohibited verbs:**
   Prohibitive instructions frequently insert parenthetical or adverbial interjections directly after negators
   (e.g. "Do not, under any circumstances, edit or fix any files",
   "Do not, for any reason, commit any files",
   "Never, under any circumstances, edit any files").
   Prohibition regexes must allow comma-separated parenthetical clauses
   (`,\s*[^,;:.!?\n]+,\s*`)
   and common adverbial phrases
   (`under any circumstances|for any reason|under any condition|at any time|at all|ever`)
   between the negator and the verb list.

6. **Include future and modal contractions across negator regexes:**
   Review prompts and instructions routinely express prohibitions using future modal contractions
   (such as "You won't commit your changes;
   only report findings"
   or "You will not edit or commit any files").
   Negator alternations (`RX_PROHIBITION`, `RX_NEGATED_OR_ADVISORY`, `RX_NEGATED_WRITE_ACTION`) must explicitly include
   `won't`, `will\s+not`, `would(?:n't|\s+not)`, and `shall\s+not|shan't` alongside `do not`, `don't`, `never`, `must not`, and `cannot`.

7. **Recognize negative persistence idioms rather than broad subordinate boundary splitting:**
   Broadly adding subordinate or temporal conjunctions
   (such as `before`, `after`, `since`, `until`, `because`)
   to `RX_BOUNDARY_SPLIT` causes a fail-open regression on prohibition clauses containing multiple write actions
   (e.g. "Do not fix bugs before committing changes"
   or "Never edit any files before you have finished committing your changes"),
   because the temporal conjunction severs the governing prohibition from the subsequent write verbs.
   Instead, keep `RX_BOUNDARY_SPLIT` restricted to sentence boundaries, contrasting conjunctions (`but`, `however`),
   and affirmative markers (`and then`, `make sure`, `ensure`, `please`).
   To isolate intended affirmative write actions under persistence phrasing
   (e.g. "This is an adversarial review, and you won't stop until you fix the bugs and commit the changes"),
   recognize the specific negative persistence idiom
   (`RX_PERSISTENCE_UNTIL`, matching negators like `won't`, `will not`, `must not`, `don't`
   governing persistence verbs `stop`, `rest`, `pause`, `quit`, `cease`, `hesitate`, `wait` followed by `until|till`),
   and strip that persistence idiom from `clause_prefix` when checking `RX_NEGATED_OR_ADVISORY`.
   This allows affirmative directives in persistence contexts while keeping prohibitions strictly intact across temporal connectives.

## One-incident lessons for writing and changing hooks

[`hook-lessons.md`](hook-lessons.md) holds these: locating a hook's own directory, scoping evidence to a PR, a worktree or a branch, testing phrase families, parsing git and shell commands, and reading a slow test log.
