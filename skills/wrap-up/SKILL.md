---
name: wrap-up
description: "End-of-session verification and UMS. Aliases: done, merged, resolve."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
---

# wrap-up — verify state, report, then UMS

Close out a work session cleanly: confirm where everything *actually* landed,
report it with clickable links (surfacing anything still open), and capture
what was learned before the context is gone.

Synonyms: `done` — a plain "are we done?" entry point that routes here; and
`merged` — routes here too, and can name the just-merged PR to anchor the
summary (e.g. `/merged #74`); and `resolve`, the entry point before a Claude
Project thread calls `set_thread_resolved`.
In that call, pass the `thread_id` that `read_thread` with no arguments returns, beside `resolved: true` ([ai-config#7934](https://github.com/Morrison-Lab/ai-config/issues/7934)).
(Distinct from `post-merge`, which wraps up a single just-merged PR rather than the whole session.)

## When this fires

- "wrap up", "wrap up the session", "finish up", "let's close out", "done",
  "all done", "are we done?"
- The end of a multi-PR / multi-issue session.
- A bare "wrap up?" fires it too:
  run the procedure, UMS pass included, rather than answering with a status summary
  (2026-11-19: a status-only reply drew "`wrap up` should include a final ums").

## Procedure

### 1. Verify state — never assume

Don't report from memory or assume a merge did/didn't happen — query each thing
fresh (this is the **never assume; always verify** rule applied to closing out).
Commands below are annotated with their abstract operation token — resolve to
your model's tool via [`tool-mappings.md`](../../tool-mappings.md) instead of
the `gh` command shown if this session doesn't have `gh`:

```bash
gh pr list --state open --json number,title,headRefName,author,assignees,mergeable,mergeStateStatus,comments \
  --jq '.[] | "#\(.number) \(.headRefName) [\(.author.login); assignees: \([.assignees[].login] | join(","))] \(.title) [\(.mergeable)]"'   # LIST_PRS
gh issue list --state open --json number,title --jq '.[] | "#\(.number) \(.title)"'   # LIST_ISSUES
git status --short                         # uncommitted work?
git worktree list                          # leftover worktrees (agent isolation / session-lock)?
git log --oneline -5 origin/main           # what actually landed on main
```

- For every PR/issue you touched, confirm its real state with
  `gh pr view <N> --json state,mergedAt` (or `gh issue view`; abstract tokens:
  `VIEW_PR` / `VIEW_ISSUE`). A PR you think you left open may have been merged
  by the user, and vice-versa.
- Call a PR ready only when its verdict is posted on the PR for the current head.
  An agent's own report of "Ready" is not that verdict ([`fully-clean`](../../shared/workflow/fully-clean.md)).
- If the session touched **other repos** (e.g. an upstream dependency),
  check those too — `gh pr list --repo <owner>/<repo> --state open
  --json number,title,headRefName,author,assignees,mergeable,mergeStateStatus,comments`
  (`LIST_PRS`).
- **Merge conflict sweep.** Before closing out, check every open PR's
  `mergeable` field.
  Filter the list by `memories/reviewing-prs.md`'s scope test first:
  save the same `gh pr list` call's `--json` output unfiltered to a file, with `--limit 100` and no `--jq`,
  and pipe it into `python3 scripts/pr-scope.py` with the `--user`, `--alias`, `--requested` and `--excluded` flags `ardia` step 1 defines.
  Keep the saved list, since the script's output has no `mergeable` field.
  Report an out-of-scope conflicting PR to the user and leave it untouched (no comment, no push).
  For each in-scope PR with `mergeable == "CONFLICTING"` **or
  `"UNKNOWN"`** (see `resolve-conflicts`, "Verify before you act" —
  `UNKNOWN` can mean GitHub hasn't finished computing yet), verify with
  `git merge-tree --write-tree origin/main origin/<branch>` (git ≥ 2.38) before acting,
  then check claim status (most recent comment) and fix confirmed conflicts
  using the cascade procedure in `post-merge` step 1.5 (claim → isolated
  worktree → merge main → `resolve-conflicts` skill → push → unclaim). Don't
  leave conflicting PRs behind when wrapping up — they block whoever works
  the queue next.

### 2. Surface anything still open or dangling

List, don't bury:

- **Open PRs** — every one, linked. Flag any you didn't expect (e.g. a
  `@claude`-bot-opened PR) instead of silently passing over it.
  List a draft with a claim commit and no changed files as a claim that may be unfinished, not as an issue nobody has claimed.
  Call it ready to resume only when it meets [`pr-on-claim`'s conditions](../pr-on-claim/SKILL.md#resume-an-unfinished-claim-draft).
- **Open issues**, **uncommitted working-tree changes**, **unmerged local
  branches**, and any **deferred follow-up issues** filed this session.
- **Leftover git worktrees** — agent isolation and `session-lock` leave
  worktrees behind (esp. ones whose PR already merged). Flag them and offer to
  run `clean-worktrees` (`cw`) to sweep the dead ones.
- Never report "all done" or that the session is done
  when there are uncommitted, unpushed, or un-PRed changes, or open PRs authored by that session ---
  name what remains and say whose call
  it is (e.g. "PR #25 is the bot's; yours to merge or close").

### 3. Report a linked final summary

- **Run the `pr-status-all` skill** to produce the report's PR table.
  This is a standing user mandate (2026-08-25): every session end or clean stopping point gets a whole-queue dashboard, not just a list of the PRs this conversation happened to touch.
  Respect that skill's own Safety Cap --- a queue over 10 open PRs gets its condensed table, not a skipped one.
- Every PR/MR/issue number in the table is a markdown link (repo policy --- never a bare `#N`).
- A Pacific-time timestamp (`TZ=America/Los_Angeles date "+%Y-%m-%d %H:%M %Z"`;
  the explicit `TZ` enforces PT on a machine set to any other zone) so "as of
  when" is unambiguous when the user re-reads it later.

### 4. Run a UMS review, then close with the right signal

Run the full `ums` procedure (invoke the `ums` skill by name): scan the session
for mistakes-corrected, new user preferences, tool quirks, and skill gaps —
including whether `spot-skill-opportunities` flagged a recurring pattern
during the session that's still unbuilt; update the relevant memory files and
skill definitions; commit via a **branch + PR** (not direct to `main`). If
nothing durable emerged, say so explicitly rather than manufacturing edits.
When no branch can be pushed,
file each unrecorded learning as an issue, as `ums` step 4's fallback says,
and merge no PR from that wrap-up
([ai-config#2335](https://github.com/Morrison-Lab/ai-config/issues/2335)).

#### Closing checklist

**Pause point: after the UMS pass above, before the closing signal or any
`/clear` flag.**
Do-Confirm; per
[`shared/workflow/skill-checklists.md`](../../shared/workflow/skill-checklists.md).
It sits here rather than in step 3 because every item confirms work from an
*earlier* step --- a checklist placed before the step it checks is a forward
reference, not a confirmation.

- [ ] **Killer item: step 1's state sweep actually ran** --- the open-PR and
      open-issue queries per repo, `git status`, local branches, worktrees ---
      and the step 3 report was built from *its output*, not from
      recollection.
      Marked because recollection covers only the PRs and branches this
      conversation created, which is precisely the blind spot: a bot-opened
      PR, a leftover harness branch, or another session's PR in the same repo
      never entered the conversation, so nothing about them feels outstanding.
      The recorded failure is a clean stopping point flagged twice on the
      strength of "my three PRs are merged", with the sweep then finding a
      stale draft PR and an unused branch.
- [ ] Everything the sweep surfaced is named in the report, including anything
      unexpected, with whose call it is.
- [ ] The UMS pass above ran, or nothing durable emerged and that is stated
      explicitly --- a `/clear` flag that has to mention an owed UMS pass is a
      flag raised too early.

**Then close the reply with an explicit stopping-point statement (the last message you post before stopping should always state whether or not this is a clean stopping point for the session, and explicitly declare whether the session is done or ongoing):**

- **Clean stopping point reached** (nothing open or pending;
  no uncommitted, unpushed, or un-PRed changes, and no open PRs authored by this session) ---
  end with an explicit stopping-point statement,
  e.g. `**Stopping Point**: Clean stopping point reached --- session done; UMS executed; no follow-up items pending`.
  A silent trailing summary leaves the user unsure whether you're actually done or just paused.
- **Not a clean stopping point** (something open or in flight) — an ambiguous review item, a deadlock needing a human reviewer, pending CI/review jobs, unmerged PRs, or a choice only the user can make — state explicitly `**Stopping Point**: Not a clean stopping point / work remains queued: session not done; [reason/open items]`, and end the reply **with the open question(s) / pending tasks**, last and clearly visible.

## Proactive hook compliance

Active Stop hooks validate the close-out response (see [`memories/hooks.md`](../../memories/hooks.md)):
- **`require-stopping-point.py`**: Conclude with an explicit stopping-point statement (`**Stopping Point**: Clean stopping point reached --- session done; UMS executed; no follow-up items pending` or `**Stopping Point**: Not a clean stopping point / work remains queued: session not done; [reason]`).
- **`no-unmeasured-clock-claim.py`**: Execute `TZ=America/Los_Angeles date "+%Y-%m-%d %H:%M %Z"` fresh before including timestamps in recaps.
- **`no-empty-promise.py`**: Any commitments made in the wrap-up must ship their mechanism in the same turn or arm an explicit timer.
- **`no-offer-to-file.py` & `no-unfiled-finding.py`**: File deferred issues or update memories directly in the same turn instead of offering to do so.
- **`flag-cop-out-offer.py`**: Avoid ending the recap on an open offer for already-authorized tasks.
- **`no-placeholder-reply.py`**: Deliver a complete, substantive closing report.

## Relationship to other skills

- **`record-learnings`** (continuous) and **`ums`** (the learnings checkpoint,
  which this embeds as step 4) — `wrap-up` is their session-level bookend.
- **`spot-skill-opportunities`** — step 4's UMS pass checks whether it flagged
  a recurring pattern during the session that's still unbuilt.
- **`pr-status-all`** --- step 3's PR table comes from this skill, not from a
  hand-built list of the session's own PRs.
  See its Safety Cap for what happens on a large open-PR queue.
- **`checkpoint`** / **`compress-session`** — narrower-scoped snapshots taken
  *during* a session (a task-phase snapshot, a pre-compaction distillation);
  `wrap-up` is the full session-level close-out these feed into, not a
  replacement for them.

## Notes

- Wrap-up reports PR/issue state and, where needed, resolves merge conflicts
  in unclaimed conflicting PRs (step 1). It does **not** merge PRs — merging
  stays the user's call unless they ask.
