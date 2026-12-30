---
name: defer-issue
description: "File issue for deferred work. Aliases: di."
user-invocable: true
allowed-tools:
  - Bash
---

# defer-issue

When the user decides to push something out of the current scope, file a
new issue in the appropriate forge that captures the deferred work cleanly
enough for them (or a future Claude) to pick it up cold.

## Files the issue and stops

`/defer-issue` (alias `/di`) means **file the issue and stop**.
Do not branch, edit, or start the work after filing, even when the work looks small.
Its counterpart is [`st`](../st/SKILL.md): `/st` files the issue (or finds the existing one) and **starts the work**.
When the user typed `/di`, said "file it" or asked to defer the work, add the label `file-only`, which keeps every agent from starting the issue until the user says so ([`start-or-file`](../../shared/workflow/start-or-file.md#file-it-means-file-only)).
When the user's words name neither the filing nor a shorthand, the default is to start the work, per [`issue-first`](../../shared/workflow/issue-first.md#defer-issue-files-and-stops-st-files-and-starts).

## When this fires

User says something like:

- "let's defer this"
- "defer this for later"
- "create a followup issue for X"
- "we'll handle that in a separate PR"
- "make this its own issue"

Don't fire just because something looks unfinished. The user must
explicitly defer.

**One standing exception, which is a grant rather than a loophole.**
[`issue-first`](../../shared/workflow/issue-first.md)'s deferral section
licenses deferring a request the user made but that is out of scope for the
change in flight, on your own judgment, so long as the deferred item is filed
in the same reply.
Run this skill's procedure for that case too, since the filing mechanics are
identical and only the trigger differs.
Read that section's boundary first: a defect inside your own diff is never
deferrable, however cleanly the issue is written.

**Any "held until" or "on hold until" wording is a deferral too.**
Writing that work is held, parked or postponed until some event fires this skill in the same reply.
`hooks/flag-unfiled-issue.py` warns on those phrasings when no issue is linked.

**Pre-existing guideline violations.**
When you notice pre-existing violations of our guidelines during work in a repository ---
such as post-hoc DRW violations where new external tools replicate or exceed internal tools,
per [`file-pre-existing-violations`](../../shared/workflow/file-pre-existing-violations.md) ---
file them as issues rather than letting them pass unrecorded
or expanding your active task's scope.

## Procedure

### 1. Identify the forge

```sh
git remote get-url origin
```

| Host                     | CLI                     |
|--------------------------|-------------------------|
| `github.com`             | `gh issue create`       |
| `gitlab.com` / self-hosted GitLab | `glab issue create` |
| Bitbucket / Gitea / other | ask the user how to file |

If the matching CLI isn't installed, surface that and stop — don't try to
file via the raw HTTP API without confirming.

### 2. Gather context

From the current conversation, identify:

- **What is being deferred** (one sentence — becomes the title)
- **Concrete work needed** (what change, which files, what "done" looks like)
- **Why deferring** (out of scope, needs design discussion, blocked on X)
- **Where the deferral was raised** (PR number, commit SHA, file:line, review thread)

If any of these are unclear from context, ask the user briefly before
filing. A vague follow-up issue is worse than no issue.

### 2b. Search for an existing issue first --- including CLOSED and brand-new ones

Before filing, check the tracker so you don't create a duplicate. Search
**both open and closed** issues by keyword — deferred review findings are
often pre-filed by an earlier session or the review bot and may already be
**closed** (e.g. as a duplicate, or decided), which an open-only search
misses:

```sh
gh issue list --state all --search "<keywords>" --json number,title,state   # SEARCH_ISSUES
# GitLab: glab issue list --all --search "<keywords>"   # --all (-A) = open + closed
```

Then read the newest titles, even when the search found nothing:
a search can miss an issue filed an hour ago
([`issue-first`](../../shared/workflow/issue-first.md)).
In an ai-config checkout, one command runs the search and lists them:

```sh
python3 scripts/find-filed-issue.py -R <owner>/<repo> <keyword> "<two-word phrase>"
# Elsewhere: gh api 'repos/<owner>/<repo>/issues?state=all&sort=created&per_page=50' --jq '.[] | "#\(.number) \(.title)"'
# GitLab: glab issue list --all
```

- If an **open** issue already covers it, link that one instead of filing —
  report its URL and stop.
- If a **closed** issue covers it, surface it to the user (it may have been
  closed as a duplicate pointing elsewhere, or closed as decided) and confirm
  whether to reopen it, file fresh, or treat the matter as settled — don't
  blindly file a second one.

This is the **never assume; always verify** rule applied to issue filing: a
quick search beats leaving two issues tracking the same work.

### 3. Compose the issue

**Title:** short, imperative, specific. Good: `Refactor session_env merge
logic to handle nested overrides`. Bad: `Followup`, `TODO from PR #42`.

**Body template:**

```markdown
## Context

Deferred from <source: e.g., PR #42, commit abc1234, review on path/to/file.R:120>.

<1–2 sentences on why this work is being split off from the current change>

## What to do

<concrete description: what change, which files, what success looks like>

## Why not now

<reason for deferring — out of scope, needs design, blocked, etc.>
```

### 4. Create the issue

**GitHub:**

```sh
# Add --label file-only when the user asked to file or defer it.
gh issue create \
  --title "..." \
  --label ai-authored --label "model:<model-id>" --label P2 \
  --body "$(cat <<'EOF'
...
EOF
)"   # CREATE_ISSUE
```

- Defaults to the current repo (whatever `gh` resolves from remotes /
  `gh repo set-default`).
- If filing into a different repo than the current one, pass
  `--repo <owner>/<repo>` and confirm with the user first.
- `ai-authored`, `model:<model-id>` and one of `P1`, `P2` or `P3` (`P2` is
  the default) are mandatory on every issue an agent
  files into a repo we administrate, per
  [`issue-first`](../../shared/workflow/issue-first.md);
  [`label-agent-filed-issues`](../../shared/workflow/label-agent-filed-issues.md)
  covers normalizing the model id and creating the labels where they are missing.
- `file-only` goes on an issue that the user asked to file or defer.
  Leave it off when you deferred the item on your own judgment.
  Create the label where it is missing.
- Then check `gh label list` for an existing `followup`, `deferred`, or
  `tech-debt` label and add it with `--label` too.
  **Don't fabricate labels
  that don't exist** — `gh` will fail and you'll have to retry.
- Don't add `🤖 Generated with Claude Code` attribution to the issue **body** unless the user asks.
  Issue attribution isn't covered by the global `attribution` setting.
  This is not an exemption from the agent-disclosure rule, which governs **comments** rather than issue bodies and uses a different, deliberately emoji-free marker --- see [`disclose-agent-authorship`](../../shared/workflow/disclose-agent-authorship.md).
  So a comment this skill posts on the deferring PR carries the marker, while the filed issue's own body stays unattributed.

**GitLab:**

```sh
# Add ,file-only to the labels when the user asked to file or defer it.
glab issue create --title "..." --label "ai-authored,model:<model-id>,P2" \
  --description "$(cat <<'EOF'
...
EOF
)"
```

### 5. Report back and offer the cross-link

Print the new issue's number and URL as a **bare URL** (so it's clickable
in the user's terminal — markdown links render as label-only and lose the
URL). Example:

```
Filed followup: https://github.com/owner/repo/issues/123
```

If the deferral originated in an open PR or issue, **offer** to add a
`Followup: #<new-issue>` reference to that source thread — don't do it
unprompted. The user may want different wording or may not want a
cross-reference at all.

After reporting, end the turn on that issue.
Resume the deferred work only when the user later asks for it.

## Edge cases

- **Not in a git repo / no remote:** stop and tell the user. Don't try to
  invent a target repo.
- **Forked PR (head repo != base repo):** file the issue in the **base**
  repo by default — that's where the work will actually land — and
  confirm if it's ambiguous.
- **Different tracker entirely** (Linear, Jira, repo-specific issue
  tracker): ask the user where to file. Don't assume GitHub/GitLab just
  because the source is hosted there.
