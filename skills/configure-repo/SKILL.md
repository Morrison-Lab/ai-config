---
name: configure-repo
description: "Set up a repo for agent work with ai-config."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
---

# configure-repo: set a repository up for agent work

Make a repository ready for agents from any harness:
point its `AGENTS.md` at ai-config,
give it the lab's baseline CI,
and add the review workflows,
in one PR, plus a small separate one when the review prompt needs an edit
([ai-config#2238](https://github.com/Morrison-Lab/ai-config/issues/2238)).
Each step below runs a tool or skill that already exists;
this skill only puts them in order.

## When this fires

- "configure this repo for agents", "set up ai-config here", "onboard this repo"
- A new Morrison-Lab repository, in the same PR that adds its first content
  ([`upgrade-to-gha`](../../shared/workflow/upgrade-to-gha.md), "new repo").
  Creating it is only the first step:
  `hooks/require-ruleset-on-repo-create.py` names this skill when it allows the create,
  and the rest of the setup starts here.
- A repository whose `AGENTS.md` has no `ai-config:begin` block,
  which `python3 scripts/wire-repo-config.py --check <repo-dir>` reports.

It does not fire inside ai-config itself, which `wire-repo-config.py` refuses.

## Procedure

Use two checkouts: an up-to-date ai-config checkout, which supplies the scripts,
and a new branch of the target repository, which receives every change.
Step 2 runs from the ai-config checkout and names the target's directory as `<repo-dir>`.
Every other step reads, edits and commits in the target's checkout.

If the repository does not exist yet, pick the matching lab template from the list in
[`repo-templates`](../../shared/workflow/repo-templates.md#do) and create the repository from it before step 1.
Run the create as one chained command.
For `qwt`, `qbt`, `qmt` and `qet`, use the chain in that same section, which applies the ruleset and turns on Pages, so steps 4 and 5 only confirm them.
For any other template, chain only [the ruleset](../../shared/workflow/repo-templates.md#set-a-branch-ruleset-that-follows-the-templates-example).
An R package's repository (`rpt`) also builds a documentation site and PR previews, which stay unpublished until Pages is on.
Ask the owner whether to turn Pages on for it, since that can make a private package's documentation public,
and add the Pages steps to the chain if the owner agrees.
`hooks/require-ruleset-on-repo-create.py` refuses a create without the ruleset, and also one without Pages from those four templates.
Unless the owner has already typed a line such as "create Morrison-Lab/qwx", ask for one before running the create,
and name in the same request every admin step the repository needs: the ruleset, and Pages for a site or a Quarto extension.
A relayed card tap was not enough on 2026-12-17: auto mode refused the create until Ezra typed that line
([ai-config#6858](https://github.com/Morrison-Lab/ai-config/issues/6858)).

1. **Read the target's own instructions first:**
   its `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md` and `.github/` directory,
   so that nothing below overwrites a rule the repository already states
   ([read-canonical-doc-before-starting](../../shared/workflow/read-canonical-doc-before-starting.md)).
2. **Wire the agent instructions:**
   `python3 scripts/wire-repo-config.py <repo-dir>`.
   It writes the marked ai-config block into `AGENTS.md`
   (and into a `CLAUDE.md` that does not import `AGENTS.md`),
   registers the marketplace in `.claude/settings.json`,
   and adds `.Rbuildignore` entries in an R package.
   When the package's CI checks its version, the script prints a `note` line saying what that check wants;
   follow it in the same PR.
   Pass `--enable-plugin` only for a repository whose sessions get the plugin no other way,
   since a second copy fires every hook twice (the script's docstring explains).
   When it reports that `.gitignore` hides a wired file,
   run the `git add -f` command that it prints,
   since a plain `git add -A` leaves that file out of the commit.
   Then run it again with `--check`, which must exit 0.
3. **Add the baseline CI** that
   [`upgrade-to-gha`](../../shared/workflow/upgrade-to-gha.md#the-baseline-set) lists,
   and the callers the repository's type needs,
   taking each pin from gha's [Versioning page](https://morrison-lab.github.io/gha/versioning.html).
   For the review pair, follow
   [`claude-review-workflow`](../claude-review-workflow/SKILL.md) and
   [`claude-agent-workflow`](../claude-agent-workflow/SKILL.md).
   Skip any workflow the repository already has,
   and upgrade a hand-maintained one per `upgrade-to-gha`.
   If the repository commits files that a script writes from a data file,
   also add a gha `check-generated-files` caller that reruns the script,
   so CI fails when a written copy is stale
   ([one home per fact](../../shared/workflow/structured-data-in-structured-formats.md#one-home-per-fact-and-generate-every-other-copy)),
   and the matching local
   [pre-commit hook](../../shared/workflow/generated-artifact-precommit-hook.md).
4. **Set the branch ruleset** from the template's example
   ([repo-templates](../../shared/workflow/repo-templates.md#set-a-branch-ruleset-that-follows-the-templates-example)):
   `<plugin root>/examples/branch-rulesets/apply-all.sh <name>` for a dry run, then `--apply <name>`,
   where `<plugin root>` is the ai-config plugin's folder.
   Use this script, not a hand-written `gh api -X POST .../rulesets` copied from a sibling repository,
   which can carry that sibling's bypass actors or a stricter rule the template does not have.
   Outside a cloud session, the refusal from `hooks/require-ruleset-on-repo-create.py` prints its full path.
   Applying needs repo admin, so a cloud session (403) hands it to a Remote Control session,
   whose brief quotes the owner's request naming the repositories;
   a bare "use a local session" gave the session too little to tie the settings change to (2026-12-08, fp and dsc).
   Confirm `gh api repos/<owner>/<name>/rules/branches/main` lists the rules.
5. **Turn on GitHub Pages** for a site (`qwt`, `qbt`, `qmt`) and for a Quarto extension (`qet`),
   which publishes its example page and its PR previews the same way,
   and for an R package (`rpt`) whose owner agreed to a documentation site:
   publish from the `gh-pages` branch once the first publish run has pushed it.
   While Pages is off, the preview links are dead, and `check-pr-fully-clean.py` can pass anyway,
   since it exempts a PR whose preview was never deployed in a repository with no Pages site.
   The Pages settings API is also admin-only, so ask the owner or a Remote Control session,
   and check that a `github-pages` deployment follows before linking the site from elsewhere.
6. **Group a notes site's pages into modules** (`qwt`, `qbt`),
   in the sidebar and the navbar of `_quarto-website.yml`
   (Ezra, 2026-12-09: "group pages into coherent modules and configure the sidebar and menu bar accordingly";
   [ai-config#6636](https://github.com/Morrison-Lab/ai-config/issues/6636)).
   Copy the layout of [ifp](https://github.com/Morrison-Lab/ifp/blob/main/_quarto-website.yml):
   a numbered sidebar section per module (`- section: "2. Subspaces"`),
   and one navbar "Modules" menu with a `text:` header and a `"---"` separator per module,
   listing the same pages in the same order as the sidebar.
   Keep the pages in reading order, each module after the ones it builds on,
   and link a one-page module directly rather than as a one-entry section
   ([`grouping-levels`](../../shared/writing/grouping-levels.md#grouping)).
   Script the check that the two lists name the same pages in the same order.
   [lads#7](https://github.com/Morrison-Lab/lads/pull/7) is a worked example.
7. **Write what is specific to this repository** in its own `AGENTS.md` or `CLAUDE.md`,
   outside the managed block:
   how to build and test, what the directories hold, and any rule that applies only here.
   Leave cross-project rules to ai-config, which the block already points at.
   In a repository made from a template,
   rewrite the "Project context" section of `CLAUDE.md` in this first pull request:
   the copy still describes the template.
   lads and vcods each said they were `qwt`, a website template, for weeks,
   so agents did not treat them as notes repositories
   ([ai-config#7706](https://github.com/Morrison-Lab/ai-config/issues/7706)).
   Add `CLAUDE.md` to the `files:` list of its `check-template-identity.yml` when it is missing there,
   so the check catches a section left behind
   ([qwt#280](https://github.com/Morrison-Lab/qwt/issues/280)).
   Add a new notes repository to `scripts/lib/notes_repos.py` in ai-config
   and to the registry in [`send-notes`](../send-notes/SKILL.md) too,
   since the hooks and checkers for notes read that list.
8. **Open one PR** with all of it except a review-prompt edit, and drive it to clean
   ([`ardi`](../ardi/SKILL.md)).
   The PR's own CI is the first run of the new workflows,
   so read each new check's log rather than trusting a green badge.
   In a repository made from a template, the prompt in `claude-code-review.yml` can still describe the template
   (`qet`'s names itself and its `myextension` placeholder).
   Correct the prompt in a second PR of its own from `main`,
   because the Claude review skips a PR that edits that workflow file, and this PR needs its review.
   Do not stack one on the other: neither needs the other's changes, so they can merge in either order.
   (2026-12-17: [qwx#3](https://github.com/Morrison-Lab/qwx/pull/3) was stacked on [qwx#2](https://github.com/Morrison-Lab/qwx/pull/2) and merged into its branch,
   which put the workflow edit back into the setup PR.)
   Review the second PR with the [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md) instead.

## Changing the cloud environment's setup script

A cloud session changes the environment it runs in with `update_environment`, which takes the whole script (100 lines, 200 bytes a line at most) and raises the approval prompt itself.
Start from `get_environment`'s live script, which can lag `references/cloud-setup/cloud-setup.sh`, and run each added line first.
The steps and the 2026-12-17 TinyTeX case are in [`cloud-session-toolchain-recipes`](../../memories/cloud-session-toolchain-recipes.md#requesting-an-edit-to-the-cloud-setup-script) ([ai-config#6867](https://github.com/Morrison-Lab/ai-config/issues/6867)).
If the service rejects the call, put the change in a PR to the reference script and say what remains blocked.

## Visibility and access

Changing a repository's visibility, its collaborators or its deploy keys needs the user's own words naming the change.
`hooks/no-unasked-repo-admin-change.py` denies those commands unless they start with `ALLOW_REPO_ADMIN_CHANGE=1`;
quote the user's words in the reply when you use it ([`irreversible`](../../shared/workflow/irreversible.md)).

## Checks before calling it done

- `python3 scripts/wire-repo-config.py --check <repo-dir>` exits 0.
- Every baseline workflow exists, or the PR body says why it was left out.
- The repository's own instructions name its build and test commands.
- A notes site's sidebar and navbar group its pages into modules that list the same pages in the same order.
- `gh api repos/<owner>/<name>/rules/branches/main` is not `[]`, and a repository with Pages on (step 5) has a `github-pages` deployment.

## A repository split out of another one

When the new repository takes pages from an existing one with their history
(`git filter-repo --paths-from-file`, then a merge with `--allow-unrelated-histories`):

- Run the filter in a fresh throwaway clone of the source, as `ALLOW_HISTORY_REWRITE=1 git filter-repo ...`,
  since `hooks/no-git-history-rewrite.py` denies it otherwise ([`destructive-actions-catalog`](../../shared/workflow/destructive-actions-catalog.md#history-rewrites)).
- Push that history merge straight to the new repository's `main`, with the owner's go, before opening the setup PR.
  Left inside the PR, gha's `check-merge-drops` re-reads every old merge and fails with no pragma to allow it,
  and every diff-scoped check treats the whole imported history as new (fp#2 and dsc#2, 2026-12-08).
- The filter list must name every path the moved pages use, figures under `images/` included;
  the dsc build replaced 31 figures with their alt text when they were left out.
- The template's `.gitignore` ignores `*.html` and lists only its own includes as exceptions;
  add an exception for each HTML include copied from the source repository, or the copy never reaches git.
- The source's navigation usually held the moved pages as one section and one dropdown.
  Regroup them into modules (step 6) in the first PR after the move,
  since one catch-all group on a site of its own divides nothing ([lads#2](https://github.com/Morrison-Lab/lads/pull/2), then [lads#7](https://github.com/Morrison-Lab/lads/pull/7), 2026-12-10).
- In the setup PR, set `informal-definitions-diff-scoped: true` and `informal-definitions-base-ref` in the `check-quarto-website.yml` caller.
  Set the base ref to `${{ github.event.pull_request.base.sha || github.event.before || github.sha }}`, since an empty base ref skips the check.
  The check scans the whole tree by default, so the moved text's known findings warn on every later PR and fail the annotation gate
  ([lads#9](https://github.com/Morrison-Lab/lads/pull/9), [vcods#2](https://github.com/Morrison-Lab/vcods/pull/2), 2026-12-10).
- Leave a redirect at each old page that keeps the `#id`,
  and keep any definition that other sites still cite where it was.
