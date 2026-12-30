---
name: pr-on-claim
description: "Open draft PR on claiming issue."
user-invocable: true
allowed-tools:
  - Bash
---

# /pr-on-claim — Open a draft PR immediately after claiming an issue

Operationalizes the strong form of the claim workflow: branch → empty commit → draft PR, before writing any code. An open PR is the strongest "in-flight" signal that work is happening on an issue.

## Usage

```
/pr-on-claim <issue#> [title-override]
```

**Arguments:**
- `<issue#>` (required): GitHub issue number to claim and open a PR for
- `[title-override]` (optional): Override the PR title (defaults to issue title)

## What it does

Before any PR creation --- including a repair PR that was not opened through
this skill --- apply the complete preflight in
[`check-open-prs-before-duplicating`](../../shared/workflow/check-open-prs-before-duplicating.md).
Run it again after a context compaction: the summary can leave out a PR this same session opened or merged.

When the preflight finds a draft for the same issue with no changed files, skip the steps below and test it against [Resume an unfinished claim draft](#resume-an-unfinished-claim-draft).

1. Fetch `origin/main` and check out a clean branch: `feat/<slug>` or `fix/<slug>` (inferred from issue title)
2. Create an empty commit with message: `"start: <issue title> (refs #<N>)"`
3. Push the branch with `-u origin HEAD`
4. Open a **draft PR** with:
   - Title: issue title (or override)
   - Body: `"Closes #<N>\n\nWIP — opened up front to claim the issue; implementing now."`
5. Post a claim comment on the issue, whose body is the claim line, a `Session worktree:` line naming this checkout, and the agent-disclosure marker every agent-posted comment carries (see [`disclose-agent-authorship`](../../shared/workflow/disclose-agent-authorship.md)).
   `\n` here is notation for a real newline, as in step 4 --- inside a bash double-quoted string those two characters stay two characters, so [`pr-on-claim.sh`](pr-on-claim.sh) writes the body with actual line breaks: `"Claude Code CLI (local session) is working on this --- please hold off until I'm done.\n\nSession worktree: <path>\n\n_Posted by Claude Code (AI agent) --- not written by a human._"`

## Resume an unfinished claim draft

A session can stop after step 5 and leave a draft that holds only its claim commit ([ai-config#2337](https://github.com/Morrison-Lab/ai-config/issues/2337)).
The next session finishes that PR.

The draft is unfinished when all of these hold:

- it is a draft, its body says `Closes #<N>`, and `changed_files` is 0;
- its commit list shows only the claim commit and merges of `main`;
- its body gives no reason that the work is waiting;
- its claim has expired under [`claim-pr`](../../shared/workflow/claim-pr.md): no push or comment for over 2 hours.

`changed_files: 0` alone proves nothing, because every live claim starts that way ([`memories/github.md`](../../memories/github.md)).

If any of them fails, treat the issue as in flight: leave the draft alone and open no second PR.

When all of them hold:

- **Do:** when the PR passes the scope test in [`gi` step 4](../gi/SKILL.md#4-check-the-issue-isnt-already-in-flight), claim it with a comment, check out its branch, and push the implementation there.
- **Do:** when it fails that test, leave it untouched and report it to the user.
- **Don't:** open a second PR for the issue, or close the draft to start again.

## Why draft?

A draft PR doesn't trigger `@claude` review bot, so no review round is spent on an empty or half-finished diff.
When implementation is complete and checks pass, mark ready-for-review (`gh pr ready <N>`), then request the external reviewer in the same stride.

## Request reviewer before reporting status

Opening a PR or marking a draft ready can trigger the repo's own review workflow, but that does not summon Copilot automatically --- unless the repo's own ruleset does (see below).
If Copilot is a configured reviewer, request it immediately after `gh pr create` for a non-draft PR, or immediately after `gh pr ready` for a draft PR --- the `REQUEST_COPILOT_REVIEW` operation token (`tool-mappings.md`):

```bash
gh api -X POST "repos/<owner>/<repo>/pulls/<N>/copilot-code-review" \
  -f review_effort=balanced   # REQUEST_COPILOT_REVIEW
```

Send that request in a Bash call of its own, since the hooks do not credit a request chained to another command.
Then check it in a later call:

```bash
gh pr view <N> --json reviewRequests,reviews   # READ_PR_REVIEWS
gh pr checks <N>   # PR_CHECKS
```

Ask for Balanced effort, since a PR gets one Copilot review and a Lite one can decline to approve a large diff ([ai-config#3967](https://github.com/Morrison-Lab/ai-config/issues/3967)).
When that endpoint answers 404, or 422 naming the effort, use the older form (`requested_reviewers` with `reviewers[]=copilot-pull-request-reviewer[bot]`), which has no effort setting.
A 422 naming the quota means no Copilot review is coming, so go on with the other reviewers.
In a remote/web session without `gh`, use `mcp__github__request_copilot_review` instead, which has no effort setting either.

**Some repos schedule Copilot automatically via a `copilot_code_review` ruleset rule** (`review_on_push: true`, optionally `review_draft_pull_requests: true`), which re-requests Copilot on every push --- see [`pr-on-claim`](../../shared/workflow/pr-on-claim.md) for how to read that off a repo's rulesets, and [`memories/gh-cli.md`](../../memories/gh-cli.md) for the case record.
Request explicitly anyway when you can't tell whether that applies, or when no `copilot-pull-request-reviewer` check run appears about a minute after the PR becomes ready.
Do not repeat the request after a later push or round: Copilot reviews a PR once (Ezra's card, 2026-12-23, "Once per PR", [ai-config#3033](https://github.com/Morrison-Lab/ai-config/issues/3033)).
A duplicate request spends one call on a run that may only have been delayed.
That is the accepted risk, weighed against a round that never starts.

Verify the request landed before writing a status report: `copilot-code-review` answers 201 with `state: PENDING`, and the older form's response lists the reviewer, then a fresh read should show either a pending request or a new review/check from that reviewer.
If the request disappears with no review, report that blocker and start the fallback.
Do not write "review owed" as a status item.

## Workflow order

1. _(Caller)_ Decide to work on an issue
2. _(This skill)_ Claim the issue and open the draft PR (branch + empty commit + PR + claim comment)
3. _(Caller)_ Implement code on the branch
4. _(Caller)_ Mark PR ready-for-review (`gh pr ready <N>`)
5. _(Caller)_ Request and verify the external reviewer before reporting status
6. _(Caller)_ Iterate ARDI until clean
7. _(Caller)_ Merge

## Related

- `@shared/workflow/pr-on-claim.md` — policy documentation
- `@shared/workflow/claim-pr.md` — claim-only (no PR)
- `/ardi` — review iteration loop
- `/gi` — grab issue (includes PR-on-claim)
- `/st` — start task (includes PR-on-claim)
