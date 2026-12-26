# Create every new Morrison-Lab repository from its template

Before creating a repository in the Morrison-Lab organization, look for a template repository that matches it, and create the new repository from that template.
A plain `gh repo create` produces an empty repository that lacks the lab's workflows, checks, style files and macros submodule.

## Do

- List the templates first:
  `gh repo list Morrison-Lab -L 500 --json name,isTemplate --jq '.[] | select(.isTemplate) | .name'`
  (in a cloud session, the repository search `org:Morrison-Lab template:true`).
- Pick the template that matches the kind of repository:
  - `qwt` for a Quarto notes website.
  - `qbt` for a Quarto book.
  - `qmt` for a Quarto manuscript.
  - `qet` for a Quarto extension.
  - `rpt` for an R package.
  - `grt` for a grading repository (private, so a reviewer without access to it will not see it in a listing).
- Before creating from it, check the template for improvements:
  read its README, workflows, instructions and placeholder text, compare it with the newest repository made from it,
  and list the open issues and pull requests on the template.
  Fix what you find in the template through its own pull request, and drive it to fully clean.
  Create from the template once that pull request has merged, so every later repository gets the fix and not only this one.
  Merging it follows the usual merge policy: it needs the owner's merge words (or a standing grant that covers that repository), never an assumption.
  If it has not merged, create from the template anyway and keep the template pull request open alongside.
- Create from it:
  `gh repo create Morrison-Lab/<name> --template Morrison-Lab/<template> --private` (or `--public`).
- Name the template in the brief when a Remote Control session does the creating, because a cloud session cannot create organization repositories (it gets a 403).
  Put the whole chained command in that brief, never a bare create, which the hook refuses:
  `gh repo create Morrison-Lab/<name> --template Morrison-Lab/<template> --private && env bash <plugin root>/examples/branch-rulesets/apply-all.sh --org Morrison-Lab --apply <name>=<template>`,
  or the longer chain with the Pages steps, given later in this list, for a template that needs them.
  `<plugin root>` is the ai-config plugin's folder on the machine that runs the command,
  since a clone there can lack `examples/branch-rulesets/`.
  Outside a cloud session the hook's refusal prints that folder's path on its own machine, so in a brief for another machine keep `<plugin root>` and let that session fill it in.
  (2026-12-11 and 2026-12-13: two briefs gave a bare create, and the session had to repair each one, [#6691](https://github.com/Morrison-Lab/ai-config/issues/6691).)
- Creating the repository is only the first step: run the [`configure-repo`](../../skills/configure-repo/SKILL.md) skill on it next.
  Its first PR wires `AGENTS.md` to ai-config and adds the baseline CI, the review workflows and the repository's own notes.
- For a site template (`qwt`, `qbt`, `qmt`) or the extension template (`qet`), turn on Pages in the same Remote Control session that creates the repository, never as a later ask.
  For an R package (`rpt`), whose documentation site needs Pages too, ask the owner first, then use the same chain if they agree.
  The hook refuses a create from one of those four templates when the command has no Pages step.
  Run the whole chain in the background or with a timeout over 16 minutes:

  ```bash
  gh repo create Morrison-Lab/<name> --template Morrison-Lab/<template> --private &&
  <plugin root>/examples/branch-rulesets/apply-all.sh --org Morrison-Lab --apply <name> &&
  for i in $(seq 8); do sleep 120; gh api repos/Morrison-Lab/<name>/branches/gh-pages --silent && break; done &&
  gh api -X POST repos/Morrison-Lab/<name>/pages -f 'source[branch]=gh-pages' -f 'source[path]=/' &&
  gh api -X PUT repos/Morrison-Lab/<name>/pages -F public=true
  ```

  The loop waits up to 16 minutes for the copy's first publish run to make the `gh-pages` branch.
  It looks every 2 minutes, because `no-tight-github-polling.py` denies a shorter sleep.
  If the branch is still missing then, the chain stops there with GitHub's 404.
  Read the publish run, and run the last two lines again once the branch exists.
  Without the wait the Pages call can fail with a 422, "The gh-pages branch must exist before GitHub Pages can be built" (2026-12-19, csci481, [#6947](https://github.com/Morrison-Lab/ai-config/issues/6947)).
  The last step opens a private repository's site to everyone.
  In Morrison-Lab, drop it when readers outside the repository should not see the site, such as an unpublished manuscript.
  Only an organization with GitHub Enterprise Cloud, such as Morrison-Lab, can keep the site private:
  ask any other owner before creating a repository that will hold unpublished work.
  For a public repository, write `--public` and drop the last step.
  Do not add `https_enforced=true` there: right after the POST it returned a 404, "The certificate does not exist yet", and the POST had already turned HTTPS on.
  A publish run does not turn Pages on, a cloud session gets a 403 from the Pages API, and the site of a private Morrison-Lab repository stays private unless `public` is set
  (lds and data571 are private repositories with public sites).
  Confirm with `gh api repos/Morrison-Lab/<name>/pages` that `html_url` is `https://morrison-lab.github.io/<name>/` for a public site.
  A private site gets [its own subdomain of `pages.github.io`](https://docs.github.com/en/enterprise-cloud@latest/pages/getting-started-with-github-pages/about-privately-published-github-pages-sites) instead.
  (2026-12-13: data571 was created and protected in one Mac session without Pages, and Ezra asked "why didn't you do that in the first place".)
  `hooks/require-ruleset-on-repo-create.py` names the skill when it allows a create
  (2026-12-09: Morrison-Lab/dsa and afl were created by this page alone, and Ezra asked "are you using the repo config skill?").
- After creating, rename the site title, package name and URLs inside the copied files.
  Then pin any macros submodule the template carries at the current `Morrison-Lab/macros` main.
  The path differs by template:
  `latex-macros` in `qwt`, `macros` in `qbt`, `vignettes/macros` in `rpt`, and none in `qmt` or `qet`.

## Do not

- Do not run a plain `gh repo create` (or `--add-readme`) for a repository a template covers.
- Do not create an empty repository when no template matches.
  Create the missing template first (next section), then create the repository from it.

## When no template matches

Create a template repository first, then create the new repository from it.

- Model the template on the closest existing repository of that kind, with its files and checks but none of its content.
  A grading repository, for example, copies the folder layout and tooling of `mlg` and leaves out the course files.
- Create the template with `gh repo create Morrison-Lab/<template> --private --add-readme`,
  push the layout, and mark it as a template (`gh repo edit Morrison-Lab/<template> --template`).
  Make it public only if it holds no course, student or assessment material.
- Name templates like the others: a short code ending in `t` (`qwt`, `qbt`, `rpt`).
- Add the new template to the list in the Do section above.

## Repairing a repository created without a template

If the repository is still empty, copy the template's files into it through a pull request.
Do not delete and recreate it unless the owner asks.

(Owner rule, 2026-10-22: "always use templates", after two empty repositories were created in place of `qwt` copies.)
Owner rule, 2026-10-22: "and before using a template, first check for opportunities to improve the template".
Owner rule, 2026-10-22: "create a template first when none exists" (said about a grading repository, which had no template).

## Set a branch ruleset that follows the template's example

When you configure a repository, always give it a branch ruleset, and follow the example ruleset of the template it came from.
(Owner rule, 2026-10-22: "when configuring a repo, always set a ruleset, following the examples from the corresponding template repos (create such examples if missing)".)

- Each template carries its example as `.github/rulesets/main.json` with `.github/scripts/apply-rulesets.sh`.
  Templates with an example: `qwt`, `qbt` and `rpt`;
  `qmt`, `qet` and `grt` get theirs from [qmt#14](https://github.com/Morrison-Lab/qmt/pull/14), [qet#3](https://github.com/Morrison-Lab/qet/pull/3) and [grt#3](https://github.com/Morrison-Lab/grt/pull/3) (2026-10-22), and carry one once those merge.
- A template without an example gets one by its own pull request, modelled on the closest template that has one, before any repo is made from it.
  A repo with no template uses `examples/branch-rulesets/base.json`.
- `hooks/require-ruleset-on-repo-create.py` enforces this at creation: it denies a `gh repo create` unless it names the owner and the same command chain also applies the ruleset to that repository, and denies outright a `gh api` call that creates a repository and every MCP server's `create_repository` tool (Morrison-Lab/answer-space shipped with none on 2026-11-17).
  It refuses every create in Claude Code's PowerShell tool, chained or not, unless it runs through `bash -c`, so on Windows run the chain in the Bash tool.
  The [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#repositories-created-without-a-branch-ruleset) checklist looks for the same defect.
- [`scripts/check-org-rulesets.py`](../../scripts/check-org-rulesets.py) finds a repository that got past the hook, such as one made on the GitHub website.
  It runs daily in [`org-rulesets.yml`](../../.github/workflows/org-rulesets.yml) and fails unless active rulesets block both deletion and force-pushes on every default branch.
  It reads rulesets only, so a repository on classic branch protection is reported too.
  It covers private repositories only when the `RULESET_AUDIT_TOKEN` secret is set, and only the ones that token can see.
  It fails when that leaves fewer than the workflow's `--min-private`, but it cannot tell when just a few are missing.

- **Do:** create a repository and apply its ruleset in one command, `gh repo create Morrison-Lab/<name> ... && <plugin root>/examples/branch-rulesets/apply-all.sh --apply <name>`, from a host with repo admin, then confirm `gh api repos/Morrison-Lab/<name>/rules/branches/main` is not `[]`.
  For another owner, add `--org <owner>` to `apply-all.sh`, which otherwise looks in Morrison-Lab.
  The `rules/branches/main` call lists the rules in force on `main`, so it also catches a ruleset that exists but covers no branch (2026-12-21: one private lab repository had the right rules and an empty list of branches).
- **Don't:** create the repository first and plan to protect it later.
  Answer-space sat unprotected until Ezra asked why.
- Apply it with the template's `apply-rulesets.sh` (idempotent by ruleset name), or audit and apply across the org with
  `<plugin root>/examples/branch-rulesets/apply-all.sh` (a dry run unless `--apply`).
- Naming repos on the command line restricts the run to those repos, so after an override run such as `mcs=qwt mcsg=grt --apply`, rerun `--apply` with no names, then a final dry run must show 0 `MISSING` (2026-10-22: 20 repos applied in two runs).
- Applying needs repo admin, which a cloud session lacks (403).
  Run it in a Remote Control session with the owner's typed go, and prepare the exact command in the brief.
- Never replace a live ruleset that is stricter than the example, and never add `required_status_checks` without reading the check-run names from a merged PR.

## Keep an R package and a notes site in separate repositories

Do not merge an R package (`rpt`) into a notes site (`qwt`), or the reverse, even when they cover one topic.
A notes site documents the topic and links to the package that supplies the code.
(Owner decision, 2026-10-22, on whether `Morrison-Lab/vds` and `Morrison-Lab/qnp` should be one repository, with "document this decision" as the instruction.
The answer was no.
See [ai-config#4674](https://github.com/Morrison-Lab/ai-config/issues/4674).)

- A site that uses the package installs it in CI, with an `owner/repo` line in its `r-packages` list.
  For example, [lds#1280](https://github.com/Morrison-Lab/lds/pull/1280) adds `Morrison-Lab/qnp` there.
  A merged repository would make every such site clone the other site's chapters, data and Quarto configuration to get one function.
- A package has checks and a release cycle that prose does not: a dev version bump, a `NEWS.md` bullet, and `R CMD check` on three operating systems.
  A merged repository would put both sets of checks on every change.

When a repository is replaced by a history-free snapshot, build the new one under a temporary name first: see [`build-replacement-under-temporary-name`](build-replacement-under-temporary-name.md).
