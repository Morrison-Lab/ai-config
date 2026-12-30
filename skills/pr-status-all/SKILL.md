---
name: pr-status-all
description: "Summarize all open PR statuses."
user-invocable: true
allowed-tools:
  - Bash
  - Agent
---

# pr-status-all

Produce a **one-row-per-PR status table** for all open PRs.
This is the whole-queue version of [`pr-status`](../pr-status/SKILL.md): apply the same "read the **latest** review and parse it for findings" discipline to every open PR, then lay the results out as a table.
It reports status and starts a missing automated review;
it does not push, merge, or run review loops (use [`ardia`](../ardia/SKILL.md) for that, or [`sync-pr-branch`](../sync-pr-branch/SKILL.md) to update a branch).

[`scripts/pr-status.py`](../../scripts/pr-status.py) gathers each PR's signals and computes its Next Step.
Reading the review bodies is the part left to an agent, and it can fan out (*Why fan-out is safe here*).

## When this fires

- "summarize all open PRs", "status table / dashboard of my PRs",
  "what's the state of every open PR", "which PRs are ready to merge".
- Whenever you'd otherwise report on more than one PR at once.

## CI green ≠ review clean

`gh pr checks <N>` going green is about **CI state**, not the review verdict. A
PR can have every check passing and still carry unaddressed review findings.
Report CI state and review verdict as **separate columns** --- never collapse
them into one "OK".
GitHub's `mergeable` / `mergeStateStatus: CLEAN` field is conflict existence, not a merge-readiness verdict --- don't report it as one in the status table.
A PR without a clean review verdict on the latest commit is not merge-ready.
Do not describe it as merge-ready.

## Procedure

### 1. Enumerate the open PRs (orchestrator, one cheap call)

```bash
gh pr list --state open --json number,title,headRefName,isDraft,author \
  --jq '.[] | "\(.number)\t\(.headRefName)\t\(.isDraft)\t\(.author.login)\t\(.title)"'   # LIST_PRS
```

This is fast and sequential --- a single call to get the work units.

### 2. Run the status script on each PR (orchestrator, in series)

```bash
python3 scripts/pr-status.py <N> -R <owner>/<repo>   # one call per PR; --json for the raw facts
```

Each run prints that PR's table row, its Next Step, and every review to read in full.
Add `--me <login>` for each of the user's accounts when there is more than one, as [`pr-status`](../pr-status/SKILL.md) says.
It reads about ten REST routes, so run the PRs one after another, which keeps clear of GitHub's secondary rate limit.

Add `--requested` for a PR that the user named, and `--excluded` for one they said to leave alone.

**Safety cap:** when step 1 returns more than 10 open PRs, still run the script on every one and start the missing reviews (step 4), but skip step 3.
Head the table "Condensed --- review bodies not read (N open PRs)", and say that a full audit is available on a smaller subset or through `ardia`.

### 3. Read the review bodies

The script does not judge a review's findings.
For each PR with a review at its current head, whatever its Next Step says, read every listed review in full, by the rules in [`pr-status`](../pr-status/SKILL.md) (*Parse for findings before declaring clean*), and run `scripts/check-pr-fully-clean.py` as the script's last line says.

With several such PRs, spawn **one subagent per PR in a single batch**.
A subagent sees only its prompt, so give it the script's output for its PR, the path of `skills/pr-status/SKILL.md` to read, and this brief:

> Read every review listed for PR **#<N>** in `<owner>/<repo>`, body and inline comments, and run `python3 scripts/check-pr-fully-clean.py <N> -R <owner>/<repo>`.
> Return the checker's result, and each open finding with a link and one line.
> Do not push, merge, comment, or start a review.

Without an `Agent` tool, read them in series.

### 4. Start the missing reviews (orchestrator only)

For each row whose Next Step is `Start the automated review (none at head)`, start one, as [`pr-status`](../pr-status/SKILL.md) says under *Start a missing automated review*.
Start none for any other row, and list the ones you started below the table.

### 5. Assemble (orchestrator)

Render the table and the findings list (see *Output*), marking draft PRs clearly (e.g. `[#<N>](url) (Draft)`).

## Output

### Primary Review Summary Table

A Markdown table, one row per open PR, with these columns:

| PR | Author | AI Review Verdict | CI State | Reviewers Requested | Next Step |
|:---|:---|:---:|:---:|:---:|:---|
| [#101](url) | `the repository owner` | [✅ Approved (Round 3)](url) | 🟢 All Green | *Self-authored* (GitHub prevents requesting review from author) | Ready for self-merge |
| [#102](url) | `external-dev` | [✅ Clean (Round 2)](url)<br>separate reviewer, via `external-dev`: [✅ Clean](url) | 🟢 All Green | `the repository owner` | Ready for human review |
| [#103](url) | `external-dev` | [✅ Clean (Round 1)](url) | 🟢 All Green | ⚠️ None (Request human review) | Request human review |
| [#104](url) | `external-dev` | [❌ Needs Work (Round 1)](url) | 🟢 All Green | - (AI review in progress) | Drive to clean (ARDI) |
| [#105](url) (Draft) | `external-dev` | - | ⏳ Pending (build) | - | Draft (Work in progress) |

- **PR** --- markdown link `[#<N>](https://github.com/<owner>/<repo>/pull/<N>)`, appended with `(Draft)` if `isDraft` is true.
- **Author** --- author login.
- **AI Review Verdict** --- hyperlinked directly to the latest review comment URL (e.g. `[✅ Clean (Round N)](https://github.com/...#issuecomment-...)`).
  Verified current with the latest commit (`.createdAt >= .lastCommitDate` and matching commit SHA).
  If the review predates the latest push, display `[⏳ In-Flight / Stale](url)`.
  If no SHA is named, display `[⚠️ Unverified](url)`.
  The script prints one line per reviewer, with the reviewer's name.
  Keep each line and its name, since one reviewer's clean round does not clear another's findings:
  - `Claude`, `OpenCode` and the like: a review workflow.
  - `relay:<model>`: a cross-model review that an agent posted.
  - `separate reviewer, via <login>`: a self-review under a person's login, whose text says a separate adversarial reviewer wrote it.
  - `<reviewer>, via <login>`: a review under a person's login that names its reviewer, such as `OpenCode kimi-k3`.
  - `posted by <login>, reviewer not named`: a review under a person's login that does not say who wrote it.
    It may be the authoring session's own.

  The last three never replace the automated review, so the Next Step can still be to start one.
- **CI State** --- `🟢 All Green` / `❌ Failing (<name>)` / `⏳ Pending (<name>)`.
- **Reviewers Requested** --- evaluates human review status per [`copilot-review-before-human.md`](../../shared/workflow/copilot-review-before-human.md).
  If human review has requested changes, flag `❌ Changes requested by <login>`.
  For self-authored PRs, note `*Self-authored*`.
  When AI review is clean and CI is green, list requested reviewers (e.g. `the repository owner`) or flag `⚠️ None (Request human review)`.
  When AI review is clean but CI is failing or pending, display `- (CI in progress / failing)`.
  When AI review is in-flight or unclean, display `- (AI review in progress)`.
- **Next Step** --- from the script, which applies this matrix, first match wins:
  - If `isDraft`: `Draft (Work in progress)`.
  - If human `CHANGES_REQUESTED` is pending: `Blocked on human changes (<login>)` (overrides everything below).
  - If branch is behind main: `Resolve conflicts / Sync main (<N> commits behind)`.
  - If CI is failing: `Fix CI (<failing-check>)`.
  - If unaddressed review threads remain: `Resolve inline threads (<N> open)`.
  - If AI review or External review has open findings: `Drive to clean (ARDI)`.
  - If AI review is running: `In-flight AI review`.
  - If no automated review of the head exists: `Start the automated review (none at head)`, or `No automated review at head (...)` when the PR is out of scope or the scope is unknown.
  - If the latest AI review names no commit that matches the head, and no other automated review of the head exists: `Confirm review (no verified verdict at head)`.
  - If CI is pending: `Wait for CI (<pending-check>)`.
  - If fully clean (no human blocks, at least one verified clean review at head with 0 open findings across all reviews, CI green, 0 open threads, up to date with main):
    - If `Author` is `the repository owner` (self-authored): `Ready for self-merge`.
    - If `Author` is external and human review is requested (`the repository owner`): `Ready for human review`.
    - If `Author` is external and human review is not yet requested: `Request human review`.

### Extended Technical Dashboard (Optional / On Request)

When detailed git/thread metrics are needed, include the extended columns:

| PR | Title | Branch | CI | Review | External | Human | Threads | Behind main | Next Step |
|:---|:---|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---|

Below the table, list each PR's open findings briefly (or "none"), and call out anything needing action: branches behind main, failing CI, drafts, reviews that returned `null`, or a pending human review.
Do **not** label a PR "ready to merge" or "merge-ready" unless it is **fully clean** --- **Human is `none`** (a blocking human review overrides everything below) *and* at least one of Review or External is `clean` at the current head *and* neither one has open findings *and* all CI workflows are green *and* it's not behind main *and* every inline review thread is resolved.
Never hedge with "ready except for one nit."

## Why fan-out is safe here (and the write-loops stay series)

Reading the reviews parallelizes because its units are **independent and side-effect-free** --- each PR's reviews are only read, and don't depend on any other PR.
The whole-queue *write* loops are different, and deliberately stay (mostly) series:

- **`ardia` / `iterate-all`** --- share one working directory, compete for CI
  runner capacity, and have human checkpoints. Parallelize only opt-in, with
  worktree isolation + bounded concurrency --- not by default.
- **`gii` / `gia`** --- intentionally sequential: a later issue's base branch
  depends on whether the prior MR merged, and same-file issues conflict.
  **`gip`** is the opt-in exception --- it fans out only the *provably
  independent* subset (no stacking dependency, no file overlap), each subagent
  in its own worktree, and sends everything else back through `gii`.

Rule of thumb: fan out a whole-queue loop only when its units are provably
independent and don't mutate shared state --- like this one.

## Notes

- Extended operational rationale, empirical measurements, and synthetic fixture histories live in [`pr-status-all.rationale.md`](pr-status-all.rationale.md).
- Skip draft PRs from the "ready" assessment but still show them (mark as draft).

## Relationship to other skills

- **`pr-status`** --- the single-PR version; this applies its latest-review-only /
  `null`-not-clean discipline across the whole open-PR queue. (pr-status :
  pr-status-all :: `ardi` : `ardia`.)
- **`ardia` / `iterate-all`** --- the *write* counterpart: actually drive every
  open PR to clean.
  This skill reports and starts a missing review;
  see *Why fan-out is safe here* for why those loops stay series.
- **`sync-pr-branch`** --- offered for any PR the table flags as behind main.
- **`scripts/pr-sweep.py`** -- the cheap deterministic sweep that says *which*
  PRs this dashboard should be pointed at.
  It answers one narrower question ("which open PRs are stalled right now")
  across several repos in one GraphQL call, with a wall-clock staleness
  threshold this skill has no equivalent of.
  This skill then supplies the per-PR depth it deliberately omits.
  See [`derive-dont-enumerate`](../../shared/workflow/derive-dont-enumerate.md).
- **`scripts/pr-overlap.py`** -- the same sweep over *pairs* rather than over PRs: which open PRs share a file, and which share none.
  Reach for it whenever this dashboard's rows are about to be merged, since "collides" is a property of the pair and no per-PR column can carry it.
  It separates an identical file set (a duplicate to close) from a partial overlap (an order to pick), and reports pairs examined alongside pairs colliding.
  See [`batch-merge-and-resolve`](../../shared/workflow/batch-merge-and-resolve.md).
