---
name: chores
description: "Handle chore and bump PRs. Aliases: dependabot."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - WebFetch
---

# chores — triage and wrap up dependency-bump PRs

Sweep a repo's open **dependency-bump PRs** — the `chore(...)`-titled,
bot-authored PRs from Dependabot/Renovate (pinned GitHub Actions, git
submodules, package deps) — and clear them: merge the safe ones, flag the risky
ones.
Nothing reviews them automatically and one dispatched review settles them,
so they need a different loop than a human PR.

**Default policy:** merge patch/minor bumps once CI is green; for **major**
bumps, fetch the changelog, summarize the breaking-change risk, and surface it
for the user's call before merging.

A bump in a `Morrison-Lab` repo is infra and carries the standing merge grant (Ezra, 2026-12-10: "bumping submodules and other dependencies ... counts as infra";
[ai-config#6642](https://github.com/Morrison-Lab/ai-config/issues/6642)): a submodule pointer, a lockfile or toolchain pin, a GitHub Actions version, or a vendored extension.
Merge it yourself once fully clean, without asking for a merge word.
`hooks/no-unauthorized-merge.py` passes the merge, and on a classifier refusal `scripts/merge-infra-pr`, run over Remote Control, does.
A bump that also edits a manifest (`DESCRIPTION`, `package.json`, `requirements.txt`) or `.gitmodules` is not covered.

## When this fires

- "handle chores", "chores", "do the chores", "wrap up the chore PRs"
- "process the dependabot PRs", "merge the dependency bumps", "deal with the
  bump PRs", "handle the dependency updates"
- A weekly Dependabot batch has piled up and you want it cleared.

## What counts as a chore PR

A PR is in scope when **either** of these holds:

- Its author is one of the dependency bots this skill exists for, matched in
  the exact login form the source returns: `app/dependabot`,
  `dependabot[bot]`, `app/renovate`, `renovate[bot]`.
  An explicit `chores` call names that population, which is what admits those
  two bots and no other author.
- It looks like a chore --- the title starts with `chore(` (e.g.
  `chore(actions):`, `chore(submodule):`, `chore(deps):`), or the labels
  include `dependencies` --- **and** it passes `memories/reviewing-prs.md`'s
  scope test for the invoking user: authored by the GitHub Actions app
  (`github-actions`, which opens `chore(submodule):` bumps) or by the invoking
  user or one of their aliases, assigned to one of them, or one the user
  explicitly asked this run to work on (a mention such as "do not touch"
  followed by a number is not a request).

Human-authored feature PRs are **out of scope** --- those go through `ardia` /
`gia` (review-to-clean), not this skill --- and so is a chore-titled or
`dependencies`-labelled PR whose author is another lab member or another bot,
unless the invoking user is assigned to it or explicitly asked this run to
work on it.

## Procedure

### 0. Establish the target repo

Default to the current repo; accept an explicit `owner/name` so you can sweep
any repo without checking it out:

```bash
REPO="${REPO:-$(gh repo view --json nameWithOwner --jq .nameWithOwner)}"
# e.g. to target another repo:  REPO=owner/other-repo
```

This skill is GitHub-first (`gh`). For a GitLab repo, the same shape applies via
`glab` and `@renovate`/`@dependabot`-equivalent commands.

### 1. List the open chore PRs

Set the three scope inputs first, the way `REPO` is set above.
`PR_SCOPE_ALIASES` is the comma-separated list of other logins
`memories/reviewing-prs.md` names as the same person as the resolved user
(leave it unset when that file lists none for them), and `PR_SCOPE_REQUESTED`
is the comma-separated list of PR numbers the user explicitly asked this run
to work on, never a number merely mentioned or excluded
(leave it unset when there are none).
`PR_SCOPE_EXCLUDED` is the comma-separated list of PR numbers the user told
this run not to touch ("chores, but do not touch" followed by a number); it
is a veto checked before every positive arm, bot authors included, so an
excluded dependency-bot PR is neither listed nor merged.
With all three unset the filter keeps only the resolved login's own PRs, the
assigned ones, and the bots', which is the fail-closed default.

```bash
set -eo pipefail   # a failed command, or a failed gh pr list, stops here
ME=$(gh api user --jq .login 2>/dev/null) || ME=""   # WHO_AM_I
# e.g. PR_SCOPE_ALIASES=other-login      # from memories/reviewing-prs.md
# e.g. PR_SCOPE_REQUESTED=123,456       # PRs the user asked this run to work on
# e.g. PR_SCOPE_EXCLUDED=789            # PRs the user told this run not to touch
AI_CONFIG=${CLAUDE_PLUGIN_ROOT:-.}     # with no plugin, the path of an ai-config checkout
LIST=$(mktemp); SCOPE=$(mktemp)
gh pr list --repo "$REPO" --state open --limit 200 \
  --json number,title,author,assignees,labels,mergeable > "$LIST"   # LIST_PRS
python3 "$AI_CONFIG/scripts/pr-scope.py" --user "$ME" --alias "${PR_SCOPE_ALIASES:-}" \
  --requested "${PR_SCOPE_REQUESTED:-}" --excluded "${PR_SCOPE_EXCLUDED:-}" \
  < "$LIST" > "$SCOPE"
jq -r '"identity resolved: \(.identity_resolved)", .warnings[]' "$SCOPE" >&2
jq -r --slurpfile scope "$SCOPE" '$scope[0] as $s | .[] | select(
    .number as $n
    | (($s.vetoed | index($n)) == null)
      and (
        (.author.login | test("^(app/(dependabot|renovate)|(dependabot|renovate)[[]bot[]])$"))
        or (
          (($s.included | index($n)) != null)
          and (
            (.title | startswith("chore("))
            or (([.labels[].name] | index("dependencies")) != null)
          )
        )
      )
  ) | "\(.number)\t\(.mergeable)\t\(.title)"' "$LIST"
```

[`scripts/pr-scope.py`](../../scripts/pr-scope.py) decides which PRs are the user's, assigned, requested, or the Actions app's, as in `ardia` step 1.
Two things are this skill's own.
Dependabot's and Renovate's PRs count although the script lists them as `excluded`, unless they are in its `vetoed` list,
and any other in-scope PR counts only with a `chore(` title or the `dependencies` label.
With no resolvable identity the script fails closed and its warning says so: report it.

`--limit 200` because `gh pr list` defaults to 30 — a piled-up weekly backlog
would otherwise be silently truncated.

If there are none, say so and stop.

That listing is a snapshot.
Assignment, the title, and the labels can all change while the sweep runs,
so re-fetch every input the predicate reads (author, assignees, title,
labels) and run the same commands on that copy, the `PR_SCOPE_EXCLUDED` veto
included, immediately before each write action in steps 2-5 (closing a bump
PR, a `@dependabot` comment, a merge), and drop and report a PR that no longer
passes.

### 2. Classify each PR by bump size

Record the head, the base, and the title before classifying:
on GitHub read the PR pins directly via `gh pr view` as shown below,
while on GitLab read the MR `sha`, `target_branch`, and `check-mr-fully-clean.py`.
The merge hook asks for the same `is FULLY CLEAN on HEAD` line from `check-pr-fully-clean.py` that a human PR needs, and that line needs a clean automated review of the head.
The review workflow skips a bot's PR when it opens, so step 4 dispatches one review by hand.
`--quorum 0` does not replace it: the checker fails closed on it, and the merge hook never credits such a run ([ai-config#5959](https://github.com/Morrison-Lab/ai-config/issues/5959)).
The classification, every read in step 3, and the merge in step 4 are claims about one SHA on one target under one title,
and Dependabot can replace the head or retitle the PR between any two of them:

```bash
PINNED=$(gh pr view "$N" --repo "$REPO" --json headRefOid -q .headRefOid)   # VIEW_PR
BASE=$(gh pr view "$N" --repo "$REPO" --json baseRefName -q .baseRefName)   # VIEW_PR; a retarget at the same tip must not pass
TITLE=$(gh pr view "$N" --repo "$REPO" --json title -q .title)   # VIEW_PR; the classification below reads this title
```

Shell variables do not survive between tool calls, so print the three values and substitute the literals into every later command, rather than expecting `$PINNED` to expand later.
If the head, the base name, or the title changes before the merge lands, start again from here, classification included.
A retitle moves neither SHA and can turn a patch-looking bump into a major one.

Parse the version pair out of the title (`... from X to Y`) and compare the
leading number:

- **patch / minor** — same major and the major is ≥ 1 (`3.0.2 → 3.0.3`,
  `2.4 → 2.7`) → **safe**.
- **`0.x` bump** (`0.4 → 0.5`, `0.4.1 → 0.4.2`) → **review**; under semver a
  `0.x` release may break between minor versions, and many `0.x` maintainers
  don't respect patch semantics either — don't wave these through as safe.
- **major** — leading number increases (`4 → 7`, `2 → 3`, `1 → 2`) → **review**.
- **submodule** (`chore(submodule):`) — no semver; it tracks a moving branch by
  design.
  Treat a green submodule bump as **safe** (auto-advancing the pointer
  is the whole point), unless the diff is unexpectedly large.
  If the repository has migrated to a native plugin for the vendored tool (e.g. `ai-config` as a plugin), close the bump PR and remove the redundant submodule instead per [`remove-redundant-plugin-submodules.md`](../../shared/workflow/remove-redundant-plugin-submodules.md).

When the title has no parseable version (some Renovate digests), fall back to
the PR body's update table or treat it as **review**.

### 3. Verify CI is fully green

A bump is only "safe to merge" if every required check passes. `skipping` is
fine (path-filtered jobs); `pending` means wait, `fail` means stop.

```bash
gh pr checks "$N" --repo "$REPO"   # PR_CHECKS
# pass / skipping → ok;  pending → not ready yet;  fail → do not merge
```

Also confirm it isn't conflicting:

```bash
gh pr view "$N" --repo "$REPO" --json mergeable,mergeStateStatus \
  --jq '"\(.mergeable) / \(.mergeStateStatus)"'   # VIEW_PR
```

If `CONFLICTING` / `DIRTY`, ask the bot to rebase rather than resolving by hand:

```bash
gh pr comment "$N" --repo "$REPO" --body "@dependabot rebase"   # COMMENT_PR — Dependabot only
```

In a claude.ai cloud session that comment does nothing.
The session posts a bot command with middle-dot characters inside it, on purpose, so Dependabot never reads it as one
([psc#216](https://github.com/Morrison-Lab/psc/pull/216) and [wai#329](https://github.com/Morrison-Lab/wai/pull/329), 2026-12-22).

- **Do:** in a cloud session, when the PR conflicts or the checker reports base drift, merge the base into a local checkout of the bot's branch and push it.
  A session limited to its own branch needs the user's permission for that push, so ask for it.
- **Don't:** wait for a rebase after such a comment, or reword the command to get it past the change.

For a Renovate PR, tick the rebase checkbox in the PR body (or its Dependency
Dashboard) — `@dependabot` comment commands do nothing on Renovate PRs.

#### Automated workflow review requests do not block safe chores

In repositories using workflows like `Morrison-Lab/gha`'s `request-dependabot-review.yml`,
an automated review request for the repository maintainer (e.g. `d-morrison`)
is automatically attached to bot PRs upon creation.
This automated notification is an informational workflow trigger,
not a human review blocker that requires an affirmative review or manual dismissal before merge.
Safe patch, minor, and submodule bumps merge on green CI and the dispatched automated review.
(Major bumps are held and surfaced for the user's explicit sign-off anyway per step 5).

### 4. Safe bumps (patch / minor / submodule + green) → merge

First read whether the base requires a merge queue (the rules probe in `clean-is-a-snapshot`'s stop bullet).
On a base that requires a merge queue, stop and report the bump as blocked: the queue form of the gate is [#3030](https://github.com/Morrison-Lab/ai-config/issues/3030) and is out of scope until it lands.
Otherwise run the base-currency check from [`clean-is-a-snapshot`](../../shared/workflow/clean-is-a-snapshot.md)'s stale-base rule (the Do bullets beginning "for a direct merge"), since a green head can still break the base when the base gained a check after the head's CI ran.
That check's one-liner prints the tested base tip.
Record the printed literal as `TIP` the same way.
Immediately before the merge command, require the live head to equal `$PINNED`, the live base name to equal `$BASE`, the live title to equal `$TITLE`, and the live base tip to equal `$TIP`, and if the tip moved, rerun `check-pr-fully-clean.py` and re-read GitHub's mergeable state (the moved base can add a gate or a conflict), or restart from step 2 if anything else did.
A regenerated head that already contains the base would otherwise pass a currency check with CI never read for it.
A base that moved only by content is merged as it stands ([#5675](https://github.com/Morrison-Lab/ai-config/issues/5675)).
When the checker's base-drift check fails, or GitHub reports the PR `dirty` or `behind`, the bot-bump recovery is to comment `@dependabot rebase` on a Dependabot PR, or tick the rebase checkbox on a Renovate one,
wait until `headRefOid` differs from `$PINNED`, with a deadline of a few minutes (expiry is a failed update: stop and report it rather than restarting),
and then start again from the top of step 2: re-record `$PINNED` and `$BASE`, re-classify the bump, and rerun the CI and conflict checks and the dispatched review against the new pin.
The first different SHA is not necessarily the update's result, since Dependabot or another writer can replace the head in the same window, so re-classification is what keeps the merge pinned to a head this skill has actually judged.
The rebase rewrites the head onto the base branch and also clears a conflict.
On any other bot's PR, merge the base into a local checkout and push it, in the cases [`sync-with-main`](../../shared/workflow/sync-with-main.md) allows.
A PR that is only `behind`, with no conflict and no drift, is in none of them, so stop and report it.
Don't use GitHub's `update-branch` call: `hooks/no-routine-main-merge.py` refuses it, since it cannot say why the branch needs the base ([#6181](https://github.com/Morrison-Lab/ai-config/issues/6181)), and a pushed merge stops Dependabot from maintaining its own branch.
With the pin current and the checks green, dispatch one review of the bump, because the workflow starts none on a bot's PR:

```bash
# The review workflow is claude-code-review.yml in some repositories and claude-review.yml in others.
WF=$(gh api "repos/$REPO/contents/.github/workflows" --jq '[.[].name | select(test("^claude-(code-)?review\\.ya?ml$"))][0]')
gh workflow run "$WF" --repo "$REPO" -f pr_number="$N"   # RUN_WORKFLOW
# in a cloud session, where a hook denies `gh workflow run`:
gh api -X POST "repos/$REPO/actions/workflows/$WF/dispatches" -f ref=main -f "inputs[pr_number]=$N"
```

When the review is in, read the annotations on the head, post their dispositions, and run the checker, as for any other PR ([`fully-clean`](../../shared/workflow/fully-clean.md)).
A clean review and a `FULLY CLEAN` line let the merge through the hook
([psc#218](https://github.com/Morrison-Lab/psc/pull/218), [psc#225](https://github.com/Morrison-Lab/psc/pull/225) and [acc#78](https://github.com/Morrison-Lab/acc/pull/78) merged this way in December 2026).
A finding about the bump itself moves it to step 5, whatever its size.

- **Do:** dispatch the review once CI is green, and merge on the checker's line for that head.
- **Don't:** post a waiver card, ask for an override, or leave the bump open because "bots get no review".

In a repository with no review workflow, the hook still needs the user's typed override, a tapped waiver card,
or the user's typed `mwr` or `mwrs` grant with the checker's `--mwr` line (which refuses a PR that edits `.github/`).

Dependabot deletes its own branch on merge.

```bash
gh pr merge "$N" --repo "$REPO" --squash --match-head-commit "$PINNED"   # MERGE_PR; $PINNED is the headRefOid recorded above
```


Pick a merge method the repo actually allows — `--squash` errors when squash
merges are disabled; swap in `--merge` or `--rebase` to match the repo's
settings.

Do not arm `gh pr merge --auto` and do not hand the merge to `@dependabot squash and merge`.
Auto-merge stays enabled across later pushes and fires on required checks alone, so the classified head can be replaced and different content merge without this skill's scope and bump-risk checks rerunning.
Wait for the checks and merge synchronously with the pin instead.

`@dependabot ...` comment commands do nothing on **Renovate** PRs.
Merge those with the same pinned `gh pr merge`, not with the merge checkbox in Renovate's Dependency Dashboard, which hands the merge to Renovate without the pin.

Batch the safe ones — merge them all in one pass, then report.

### 5. Major bumps → fetch the changelog, summarize, flag

Don't merge a major bump blind, even when CI is green — a green build can still
hide a behavior change. For each:

1. **Read the release notes Dependabot already embedded in the PR body** — the
   fastest source:
   ```bash
   gh pr view "$N" --repo "$REPO" --json body --jq .body   # VIEW_PR
   # look for the "Release notes", "Changelog", and "Commits" sections
   ```
2. **If the body is thin, go to the source.** For a GitHub Action the title's
   dependency name *is* the repo (`actions/checkout`), so:
   ```bash
   gh api "repos/<dep-owner>/<dep-repo>/releases" --jq '.[] | "\(.tag_name): \(.name)"' | head
   ```
   or `WebFetch` the project's releases/CHANGELOG page.
3. **Summarize the breaking-change risk in one or two lines** per PR — required
   runtime bumps (e.g. a newer Node for `actions/*` v-major jumps), removed
   inputs, changed defaults — and give a recommendation (merge / hold / needs a
   workflow tweak first).
4. **Surface it for the user's call.** Always get an explicit sign-off before
   merging a major bump — that human checkpoint is the whole point of flagging
   it. Don't self-clear a major because the changelog "looks safe."

### 6. Report

A linked wrap-up table — every PR number a markdown link (repo policy) — plus a
Pacific-time timestamp (`TZ=America/Los_Angeles date "+%Y-%m-%d %H:%M %Z"`; the
explicit `TZ` enforces PT on a machine set to any other zone):

```
## Chores swept — <repo> — <PT timestamp>

| PR | Bump | Type | CI | Action |
|----|------|------|-----|--------|
| [#124](url) | r-spellcheck-action 3.0.2→3.0.3 | patch | ✅ | merged |
| [#120](url) | actions/checkout 4→7 | major | ✅ | held — needs Node 20+ runtime check |
```

Group as **Merged**, **Flagged (major — your call)**, and **Skipped**
(failing/pending/conflicting, with why). Never report "all clear" while a major
bump is sitting unflagged.

## Relationship to other skills

- **`check-dependency-updates` / `cdu`** — the audit counterpart. `cdu` *finds*
  stale pins and opens/drives the bumps itself (or recommends a `dependabot.yml`
  that automates them); `chores` *processes* the bump PRs that land. Use `cdu`
  to catch what Dependabot misses, `chores` to clear what it opens.
- **`ardia` / `gia`** — the human-PR counterpart (drive feature PRs to a clean
  *review* verdict).
  `ardia` finishes with a `chores` pass over dependency-bot
  PRs in the swept repos after human PRs reach terminal states,
  handing bumps to this skill.
  `chores` is the bot-PR counterpart.
  Don't run `ardi` on a Dependabot PR: the one review that step 4 dispatches is enough,
  and a finding goes to step 5 rather than into commits on the bot's branch.
- **`pr-status-all`** --- status of every open PR, starting only a missing
  review; `chores` is the acting version scoped to bump PRs.
- **`clean-branches` / `cb`** — Dependabot deletes its own remote branch on
  merge, but if you checked any out locally, sweep the stragglers there.
- **`defer-issue`** — if a major bump needs a real code change before it can
  land (e.g. migrate a removed Action input), file a follow-up issue instead of
  leaving the PR to rot.
- **`wrap-up`** — a session-end bookend; `chores` is the focused bump-PR sweep.

## Anti-patterns

- ❌ Merging a major bump just because CI is green, or self-clearing one because
  the changelog "looks safe" — read the changelog and get an explicit sign-off.
- ❌ Running the full `ardi` review loop on a bot bump PR (dispatch one review,
  and flag the bump if it finds something).
- ❌ Resolving a Dependabot merge conflict by hand — comment `@dependabot
  rebase` and let the bot redo it.
- ❌ Force-merging a PR with `pending` or `fail` checks.
- ❌ Reporting "chores done" while a flagged major bump is still open with no
  decision recorded.
- ❌ Treating human feature PRs as chores (or vice-versa) --- a dependency
  bot's PR is a chore by author; any other PR needs the `chore(` title or
  `dependencies` label **and** an in-scope author or assignee, never the
  title or label alone.
