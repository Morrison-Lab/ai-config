# ai-config

Portable AI agent config --- skills, memories, and commands
synced across machines via git.
Works with Claude Code, Codex, [Gemini CLI](https://github.com/google-gemini/gemini-cli), [Cursor](https://cursor.com), VS Code Copilot, and any agent that reads markdown instruction files.

Claude Code, Codex, and Cursor install this repo's skills natively as plugins (see each harness's section below);
`bootstrap.sh` handles what a plugin install can't: Gemini CLI / Antigravity config and per-machine dotfiles.

## Setup on a new machine

```sh
git clone --recurse-submodules https://github.com/Morrison-Lab/ai-config.git ~/ai-config
bash ~/ai-config/bootstrap.sh
```

Rerun `bootstrap.sh` any time a new top-level dir is added to the repo.

`--recurse-submodules` populates `shared/sembr-skills`, the vendored
[sembr/skills](https://github.com/sembr/skills) plugin.
In a clone that predates it, run
`git submodule update --init -- shared/sembr-skills` instead.
Skipping it is not fatal: `bootstrap.sh` prints a `skip` line and
`scripts/validate-skills.py` warns, so everything else still installs.

### Verify the install

After bootstrapping, confirm the Gemini/Antigravity registration and the skill catalog are in order:

```sh
cat ~/.gemini/config/skills.json ~/.gemini/config/plugins.json
scripts/inventory.sh                         # live counts of skills/wrappers/commands/docs
```

In a Claude Code or Cursor session with the plugin installed (see each harness's section below), type `/` and confirm the skills appear (e.g. `/scout-peers`, `/ardi`).

### Load the rules everywhere, not only the skills

A plugin has no slot for instruction files, so the Claude Code plugin alone delivers skills, commands and hooks but never `AGENTS.md` or `CLAUDE.md` ([#4206](https://github.com/Morrison-Lab/ai-config/issues/4206)).
Three mechanisms close that gap, one per place an agent can be configured:

| where | mechanism | reaches |
|---|---|---|
| the plugin | [`hooks/inject-core-rules.py`](hooks/inject-core-rules.py), a `SessionStart` hook that names `AGENTS.md` and `CLAUDE.md` by path, orders `AGENTS.md` read in full, and lists its section headings, all inside Claude Code's 10,000-character hook-output cap | every Claude Code session with the plugin enabled: CLI, desktop, claude.ai cloud and project sessions, Remote Control, and gha's `@claude` bots (which install the plugin by default) |
| each machine | [`scripts/wire-user-config.py`](scripts/wire-user-config.py), run by `bootstrap.sh` | Claude Code user settings (marketplace plus `enabledPlugins`), `~/.codex/AGENTS.md`, the Codex plugin, `~/.gemini/GEMINI.md`, and opencode's `instructions` |
| each repository | [`scripts/wire-repo-config.py`](scripts/wire-repo-config.py) `<repo-dir>...` | an `AGENTS.md` block (and the same block in a `CLAUDE.md` that does not import `AGENTS.md`) pointing Codex cloud, Copilot, Jules, Cursor background agents and Claude Code at ai-config, plus the marketplace in `.claude/settings.json`, and, in an R package, anchored `.Rbuildignore` entries for those files so `R CMD check` raises no NOTE about them; `--enable-plugin` also enables the plugin there, only for repos whose sessions get it no other way, since a second copy fires every hook twice |

Both scripts merge rather than replace, leave an explicit `ai-config@*` choice alone, and take `--check` to report without writing.
`wire-user-config.py` also refuses to enable the plugin on a machine that registered the hook catalog through `install-hooks.py --fix`, since the two paths together fire every hook twice.
[`docs/delivery-paths.md`](docs/delivery-paths.md) names the one supported path for each harness and session kind, what each cannot deliver, and the older paths that are leftovers.

### Antigravity & Gemini CLI

`ai-config` natively integrates with **Google Antigravity** (`agy` CLI, Antigravity IDE, and Antigravity 2.0) and **Gemini CLI**:

- **Global Plugin**: `bootstrap.sh` stages the plugin layout under `~/.gemini/config/plugins/ai-config` and writes `~/.gemini/config/plugins.json` and `skills.json` (registering the staged `plugins/ai-config` path and the checkout's `skills/` path directly).
- **Workspace Plugin**: Opening this repository directly in Antigravity automatically discovers `.agents/skills.json` and `.agents/plugins.json` to load all skills, rules (`AGENTS.md`), and plugin features.

### opencode

[opencode](https://opencode.ai) has no skills-bundle "plugin" --- its `plugin` config field loads JavaScript/TypeScript event-hook modules, not skills, rules, or agents.
opencode instead reads ai-config through its ordinary config fields plus convention-based discovery (`.claude/skills/`, `.agents/skills/`, `.opencode/agents/`):

- **This repo.**
  The root [`opencode.json`](opencode.json) wires opencode when you run it inside ai-config: `instructions` loads `AGENTS.md`/`CLAUDE.md`, `skills.paths` adds `skills/` and the vendored `shared/sembr-skills/skills`, `references` exposes `shared/` and `memories/`, and the subagents in [`.opencode/agents/`](.opencode/agents) are auto-discovered.
- **Another repo (consumer).**
  A project that vendors ai-config at `.ai-config/` (as [`Lacaedemon/sparta`](https://github.com/Lacaedemon/sparta) does via `tools/bootstrap-ai-config.sh` + a pinned `.ai-config-ref`) can point its own `opencode.json` at that checkout --- the opencode analogue of the Claude plugin and the `.agents/*.json` Antigravity/Gemini config:

  ```json
  {
    "$schema": "https://opencode.ai/config.json",
    "instructions": ["AGENTS.md", "CLAUDE.md", ".ai-config/AGENTS.md", ".ai-config/CLAUDE.md"],
    "skills": {
      "paths": [".ai-config/skills", ".ai-config/shared/sembr-skills/skills"]
    },
    "references": {
      "shared":   { "path": ".ai-config/shared",   "description": "ai-config shared fragments" },
      "memories": { "path": ".ai-config/memories", "description": "ai-config memories" }
    }
  }
  ```

  To make ai-config available to opencode in **every** project, copy or symlink `skills/` into `~/.config/opencode/skills/` and add `instructions` entries to `~/.config/opencode/opencode.json`.

  Enforcement hooks reach opencode sessions too,
  through oh-my-openagent's Claude-hooks bridge,
  when the non-plugin Claude install carries the catalog:
  see [docs/opencode-hook-mapping.md](docs/opencode-hook-mapping.md).

### Codex wrappers

The canonical workflow bodies stay in `skills/` for Claude Code. The
generated `codex-skills/` tree contains thin Codex-compatible wrappers with
strict `name`/`description` frontmatter. Each wrapper tells Codex to read the
matching canonical skill from `skills/<name>/SKILL.md` and adapt Claude-only
metadata or tools to the current Codex session.

Codex can load this repository as a plugin through [`.codex-plugin/plugin.json`](.codex-plugin/plugin.json).
The plugin manifest explicitly routes hooks to `plugins/ai-config/codex-hooks.json`, avoiding Codex's default discovery of the Claude catalog at `hooks/hooks.json`.
That Codex hook manifest routes the canonical catalog through `plugins/ai-config/codex-hook-adapter.py`.
The first session opening a new or changed hook must review and trust it in Codex's hook browser before it runs.
For a user-global install, run `bootstrap.sh`, or these two commands:

```sh
codex plugin marketplace add Morrison-Lab/ai-config
codex plugin add ai-config@Morrison-Lab
```

After adding or editing a canonical skill, regenerate the wrappers:

```sh
python3 scripts/sync-codex-skill-wrappers.py
```

### Cursor

Cursor reads this repo as a workspace and as a plugin.

**This repo as a workspace.**
Opening the clone in Cursor loads:

- `AGENTS.md` (and `CLAUDE.md`, for compatibility)
- project rules in [`.cursor/rules/`](.cursor/rules/)
- skills from `skills/` once a Cursor plugin install is live
- project hooks in [`.cursor/hooks.json`](.cursor/hooks.json), which run the `hooks/` catalog through [`.cursor/hooks/adapt-claude-hooks.py`](.cursor/hooks/adapt-claude-hooks.py) (see [Cursor hook mapping](docs/cursor-hook-mapping.md))

**User-global rules.**
`bootstrap.sh` no longer places [`cursor-rules/`](cursor-rules/) under `${CURSOR_HOME:-$HOME/.cursor}/rules` (see its header comment), but installing the Cursor plugin below already covers this: `.cursor-plugin/plugin.json`'s `rules` field ships `cursor-rules/` as the plugin's user-global rules, so they apply in every other Cursor workspace once the plugin is installed.
Files that exist in both `cursor-rules/` and `.cursor/rules/` must stay identical (`scripts/test_cursor_rules_sync.py`).

**Skills in other workspaces.**
Install this repo as a Cursor plugin from GitHub (`Morrison-Lab/ai-config`).

To load the plugin from a local checkout without GitHub:

```sh
mkdir -p ~/.cursor/plugins/local
ln -s /path/to/ai-config ~/.cursor/plugins/local/ai-config
```

Then reload the Cursor window.
On Windows, Git Bash `ln -s` may copy instead of linking;
prefer the GitHub marketplace install there.

`.cursor-plugin/plugin.json` is the Cursor Plugin manifest
(skills, user-global rules from `cursor-rules/`, commands).
Project-only rules stay in [`.cursor/rules/`](.cursor/rules/)
and are not shipped through the plugin.
The Cursor plugin `hooks` field is deliberately not pointed at
Claude Code's [`hooks/hooks.json`](hooks/hooks.json); that file is a
foreign schema ([#1934](https://github.com/Morrison-Lab/ai-config/issues/1934)).
Project Cursor hooks live in [`.cursor/hooks.json`](.cursor/hooks.json) instead.
Claude Code keeps using `.claude-plugin/`.

### Tool mappings

The canonical skills name concrete tools — mostly `gh`/`git` commands. So a
non-Claude model knows what to run, [`tool-mappings.yml`](tool-mappings.yml)
maps each canonical operation (e.g. `VIEW_PR`, `CREATE_ISSUE`, `PUSH`) to its
GitHub MCP equivalent, with a per-model resolution rule (Codex, Copilot, and a
generic CLI fallback). The sync script above renders the full reference at
[`tool-mappings.md`](tool-mappings.md); wrappers link to that single reference
instead of duplicating its table.
Edit the `.yml`, then rerun the script — CI fails if either output is stale.

Many skills go a step further and name the operation token inline next to the concrete command
(e.g. `` gh pr comment <N> ... # COMMENT_PR ``),
so a non-Claude wrapper can resolve by token instead of pattern-matching the `gh` command.
This started as a pilot in four skills (`ard`, `ardi`, `claim-pr`, `pr-status`; ai-config#195)
and now covers the `gh` subcommands in the skills' shell code blocks (ai-config#416).
Many commands named inside a sentence, and most `gh api` calls, still carry no token.
A command with no token in the registry stays as it is, so name the token when you add a command that has one.
`scripts/validate-skills.py` lints every such token against the registry,
so a typo'd token fails CI instead of silently not resolving for other models.

## Claude Code on the web

In cloud (web) sessions you can't run `bootstrap.sh` by hand, and the environment "Setup script" runs at build time *before* this repo is checked out --- so it can't reference `bootstrap.sh` either.
Skills and commands need no such step, though: this repo is a native Claude Code plugin (`.claude-plugin/plugin.json`), so a web session working in ai-config itself discovers `skills/` and `commands/` directly.
The committed `SessionStart` hook (`.claude/settings.json` → `.claude/hooks/session-start.sh`) instead runs `bootstrap.sh` once the repo is on disk, for its remaining job: Gemini CLI / Antigravity config and per-machine dotfiles.
The hook is a no-op outside remote sessions (`CLAUDE_CODE_REMOTE`) and idempotent, so local machines are unaffected.

The same hook also installs **Julia** (via `juliaup`) on the first session
start, since the base web image ships none. The install is guarded (a no-op
once Julia is present) and non-fatal — it only succeeds if the environment's
network policy allowlists the Julia download hosts. See
[`docs/julia-setup.md`](docs/julia-setup.md) for the allowlist and a
build-time alternative.

### Hooks in this repo's own web sessions

The paragraph above covers skills and commands.
Hooks are different: `hooks/hooks.json` reaches Claude Code only through the ai-config **plugin**.
Web sessions that open this checkout itself get it from the synced plugin (measured 2026-10-08, and again on 2026-12-22).
A second, hooks-only plugin was written when they did not
([#2004](https://github.com/Morrison-Lab/ai-config/issues/2004)), and has been removed
([#3950](https://github.com/Morrison-Lab/ai-config/issues/3950)).

## Use these skills in another repo's web sessions (plugin marketplace)

The `SessionStart` hook above only fires when **ai-config itself** is the open
project. To get these skills when a **different** repo is open in a cloud
session — where that repo's hooks know nothing about ai-config, `~/.claude`
starts empty, and skills uploaded to claude.ai/customize do **not** cross over
into Claude Code — this repo also publishes itself as a **plugin marketplace**.

The repo is simultaneously:

- the marketplace — `.claude-plugin/marketplace.json`
- a single plugin — `.claude-plugin/plugin.json` with `source: "./"`, which
  bundles the existing top-level `skills/` and `commands/` (no duplication;
  `skills/` and `commands/` are auto-discovered at the plugin root).

To load these skills in another repo's cloud sessions, commit this to **that
repo's** `.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": {
    "Morrison-Lab": {
      "source": { "source": "github", "repo": "Morrison-Lab/ai-config" }
    }
  },
  "enabledPlugins": {
    "ai-config@Morrison-Lab": true
  }
}
```

Declaring the plugin does not install it.
Observed 2026-10-15 in a Claude Code cloud session for `Morrison-Lab/rme`:
the container started with only the default marketplace registered,
and `claude plugin install ai-config@Morrison-Lab` failed with
"not found in marketplace" until the marketplace was added.
The lab's cloud sessions get the plugin from the claude.ai account's plugin sync, and the environment's Setup stub removes the marketplace copy so that only the synced one loads ([`docs/delivery-paths.md`](docs/delivery-paths.md)).
A repository's own `SessionStart` hook that does the same, such as [`Morrison-Lab/rme`'s `.claude/hooks/install-ai-config.sh`](https://github.com/Morrison-Lab/rme/blob/main/.claude/hooks/install-ai-config.sh) ([rme#1336](https://github.com/Morrison-Lab/rme/pull/1336)), does not run in a session that opens several repositories ([#5280](https://github.com/Morrison-Lab/ai-config/issues/5280)), so use one only for an account that does not sync the plugin, and only for a session that opens that one repository.
Such a hook should act only when `CLAUDE_CODE_REMOTE` is `true` and no synced copy is present.
It needs network access to GitHub.
Plugin skills are namespaced, e.g. `/ai-config:reprexes`,
`/ai-config:grade-work`.

Locally (or to try it), run these as slash commands inside a Claude Code
session (or prefix with `claude ` to run them in a terminal):

```
/plugin marketplace add Morrison-Lab/ai-config
/plugin install ai-config@Morrison-Lab
```

No `version` is pinned, so every commit to this repo counts as a new version —
sessions with marketplace auto-update pick up the latest automatically.

## Use these skills with this repo's own `@claude` bot

The two mechanisms above cover the **CLI** (the Claude Code plugin, or Gemini CLI / Antigravity via `bootstrap.sh`) and **other repos' cloud sessions** (the plugin marketplace).
The third surface is the `@claude` **CI bot** running on *this* repo's PRs/issues (`.github/workflows/claude-bot.yml`).

That bot runs `claude-code-action`, which does **not** auto-discover skills from `~/.claude` (the runner's home is fresh) or from a plugin unless it's installed.
It *does* load **project** skills from `.claude/skills/` in the checked-out
repo.

The `.claude/skills → ../skills` symlink is **committed** to this repo. It
works via a subtle two-step mechanism:

1. `claude-code-action` has a security feature called `restoreConfigFromBase`
   that, for every PR, restores `.claude/` from the **base branch** (`main`)
   using `git checkout origin/main -- .claude`. This prevents malicious PR
   branches from injecting hooks or settings.
2. Because `.claude/skills` is committed to `main`, `restoreConfigFromBase`
   always restores the symlink — even if the PR branch doesn't have it.
3. `git checkout origin/main -- .claude` correctly materializes the symlink on
   disk (unlike `gh pr checkout`, which dropped it due to `core.symlinks`
   handling — a separate failure mode that was the original blocker).

Once the symlink is in place every top-level skill becomes available to the bot
by **bare name**. Comment **`@claude ardi`** (or any other skill trigger) on a
PR or issue and the bot can invoke the `ardi` skill, exactly like the local CLI
does. No duplication (`skills/` stays the one source of truth) and new skills
are picked up automatically.

> **Note:** On PRs that predate the merge of this feature to `main`, the
> symlink is absent (`restoreConfigFromBase` restores from the `main` at the
> time Claude runs). Skills become available to the bot for all sessions after
> this PR merges.

## Deconflicting parallel local sessions

When several AI sessions have the **same local checkout** open at once (two
Claude Code tabs, a CLI + the IDE extension, two terminals) they can clobber
each other — branch switches under uncommitted edits, racing pushes, duplicate
builds.
The **`session-lock`** skill is the
local-filesystem counterpart to `claim-pr`: a small registry CLI
(`skills/session-lock/scripts/ai-session.sh`) keeps a machine-local list of
active sessions under `.git/ai-sessions/`, so sessions can see each other,
refuse to share a working tree, isolate into a `git worktree`, and auto-recover
after a crash. There's an optional `SessionStart` hook for hands-off
registration. See [`docs/local-session-deconfliction.md`](docs/local-session-deconfliction.md).

## Configuration

Settings this repo's own tooling reads from the environment.

| Variable | Effect |
| :--- | :--- |
| `AI_CONFIG_PR_REVIEWERS` | Comma-separated GitHub logins to request as reviewers on a PR the orchestrator opens. **Unset means no reviewer is requested**, which is deliberate: this repo is used by people other than its author, so there is no login that could be a correct default. Before this existed the value was hardcoded, and every request named a login that exists for nobody (ai-config#2627). |
| `AI_CONFIG_DOTFILES_FORCE` | Install dotfiles on a machine that fails the environment gate --- see [`dotfiles/shiva/README.md`](dotfiles/shiva/README.md). |
| `ALLOW_FORCE_PUSH` | Escape valve for `hooks/no-clobbering-push.py`, for a case the guard did not foresee. Using it means stating why. |
| `ALLOW_BREAKING_SLIDE` | Escape valve for `hooks/guard-slide-major-tag.py`, recording a deliberate override when a reusable workflow permission addition has already been prepared in consumers. |

`scripts/check-reviewer-placeholders.py` gates the first of these: it fails
CI when a person-shaped name is written into a value position --- an `owner:`
argument, a `--reviewer` flag, a `reviewers[]=` field --- rather than read
from configuration.
It keys on **position**, not on any particular name, so an ordinary role
reference in prose ("request the repository owner as reviewer") is untouched;
that phrasing is the user-agnostic form the corpus should keep using.

## Quality gates

Two lightweight checks keep the skill catalog well-formed:

- **CI** (`.github/workflows/validate.yml`) runs `scripts/validate-skills.py`
  (every `SKILL.md` has valid frontmatter, `codex-skills/` is in sync, and the
  manifests are valid JSON) and `scripts/check-links.py` (no broken relative
  markdown links) on every push and PR.
  `check-links.py` also fails a `#fragment` (alone, or on a link to a Markdown file or a directory's README) that names no heading or HTML anchor in its target.
  On a "(no such heading)" report, point the link at the heading's current slug, or restore the heading ([`reorganize-prose`](shared/writing/reorganize-prose.md#do-and-dont)).
  `scripts/check-heading-structure.py` fails a heading whose backticks do not pair up, or that has an indented line directly under it.
  Both are signs that an edit cut the text there, so compare the place with the last version ([#1972](https://github.com/Morrison-Lab/ai-config/issues/1972)).
- **Pre-commit** (`.pre-commit-config.yaml`) adds local secret-scanning
  ([gitleaks](https://github.com/gitleaks/gitleaks)) plus the same two
  validators. Enable once with `pre-commit install`.

Run them by hand any time:

```sh
pip install pyyaml==6.0.2 markdown-it-py==3.0.0
python3 scripts/validate-skills.py
python3 scripts/check-links.py
```

### Context budget (`scripts/check-context-closure.py`)

`CLAUDE.md` and the transitive closure of its `@path` imports are loaded **in full at launch**, so their size is an unconditional per-session cost.
A per-file line count cannot see it -- no single fragment is unreasonable, and the total is -- and splitting a fragment into more imports does not help, since [imports load at launch too](https://code.claude.com/docs/en/memory).
Only moving content *out* of the closure reduces what is loaded.

```sh
python3 scripts/check-context-closure.py            # this repo's closure
python3 scripts/check-context-closure.py --base ../consumer-repo
```

The closure's **total** gates against the Claude Code CLI's own instruction-file limit, counted the way the CLI counts (UTF-16 characters after frontmatter and block-level HTML comments are stripped).
The CLI warns at every launch once the files it loads pass `max(120,000, per-file limit)` characters, where the per-file limit is `max(40,000, round(context_window * 0.05 * chars_per_token))` and `chars_per_token` is 3 for current models: 120,000 on a 200k-context model, 150,000 on a 1M-context one (ai-config#4061).
The gate is the 120,000 floor (`--total-char-limit`) less 20,000 reserved for the repo `CLAUDE.md` loaded alongside (`--repo-margin`, set to `0` when measuring a consumer's own file).
The `--budget` byte total exits 0 over it unless `--strict` is passed, serving as a trend line, and its `--compare` form is the pin-bump report.
This repo's CI passes `--strict`, so the 100,000-byte budget gates here and fails a PR shortly before the CLI char gate would (ai-config#4685).
These gate too, all without `--strict`.
The root file's character cap (`--root-char-cap`, 150,000 -- the CLI's per-file limit on a 1M-context model), the per-fragment byte cap (`--fragment-cap`), and the `AGENTS.md` byte cap (`--agents-md-cap`, 32,768, Codex's default, checked when `AGENTS.md` exists and off under `--no-agents-md-gate`) fail on the level.
`--max-growth BYTES`, with `--baseline`, fails when the closure grew by more than `BYTES`, and is unset by default.
`--merge-result REF` measures the tree that merging `REF` (such as `origin/main`) into `HEAD` would produce, instead of the working tree, so a PR's headroom is measured against `main` as it stands now rather than as it stood when CI ran (ai-config#4234).
The caps, the CLI total limit and dangling imports are checked on that tree, with a submodule read at its merged pin, though the growth gates, which need `--baseline`, do not run.
The **growth ratchet** fails on the delta: under `--baseline REV`, once the root file sits at or above `--root-growth-gate-fraction` of its cap (0.90 by default), the branch may not grow it at all.
Below that line the ratchet is inactive and reports so;
`--no-root-growth-gate` turns it off for a caller whose baseline is not a merge base.
A dangling **anchored** import (one written on its own line) does exit non-zero, being a defect rather than a size finding.
An unresolved **inline** `@token` is reported but does *not* fail, since most are prose (`@claude` mentions, email addresses) rather than mistyped imports --- so don't rely on this command to gate those.

A claude.ai project thread applies a separate limit to the instruction files of every attached repo together,
and cuts them short past it.
A 12-repo thread hit it on 2026-12-23, when `gha`'s `CLAUDE.md` alone was 508,679 bytes.
With that file cut to 34 KB,
a thread with 13 repos loaded all 309,110 characters of them whole on 2026-12-24 (Claude Code 2.1.358),
this repo's 97,144 included.
So the 100,000-byte gate here and `gha`'s own 40,000-character gate ([gha#2830](https://github.com/Morrison-Lab/gha/pull/2830))
hold both files near sizes known to load (ai-config#7212).

For a repo that vendors ai-config as a `.ai-config` submodule, `--compare` answers what a pin bump would cost.
The import list is fixed; what changes is what those files weigh:

```sh
python3 scripts/check-context-closure.py --base ../consumer-repo --compare origin/main
```

Measured on `ucdavis/bcs` at a three-day-old pin, the same 33 imports had grown **+62%**, arriving silently since a bump's gitlink diff is one line (ai-config#1028).

### Lead-in counts (`scripts/check-leadin-counts.py`)

Prose here introduces a list with a spelled-out count --- "Two lightweight checks keep the skill catalog well-formed:", "Three things the new observation adds" --- and then enumerates the items below it.
A later edit that splits or merges one item leaves the count stale, and a reader who counts along stops at the stated number and never reaches the last item.
Nothing else catches it: there is no broken link, the lines are well formed, and the prose reads fluently either way.

```sh
python3 scripts/check-leadin-counts.py                 # every tracked markdown file
python3 scripts/check-leadin-counts.py memories/foo.md # just these files
```

Exit `0` every lead-in count matches, `1` at least one mismatch, `2` the scan examined no files (a check that examined nothing reports clean otherwise).

Gated in `validate.yml`, over every tracked markdown file.
The corpus reads clean at 0 findings;
the checker prints the population it examined on every run.
The one stale count the checker found on its first run --- `memories/claude-code-permissions.md` said two above three bullets --- is fixed in the same commit that gates it.

False positives, rather than recall, are what bound the design: a checker that flagged every numeral would be switched off, taking the real cases with it.
So it reads only spelled-out counts that open the last sentence above the enumeration, or sit behind at most two function words ("There are two ...").
It reads that sentence only when it is its own one-line paragraph, so a count closing a multi-line paragraph is never examined.
It skips a lead-in ending on a conditional subordinator, since "Two changes are independent if:" enumerates the conditions rather than the changes.
And it discounts a bold-header run that overshoots the stated count by more than one, since body prose between such headers gives that shape no structural end.

Those bounds are positional rather than semantic, so one shape stays a known false positive: a count that opens its sentence and then names a property of itself ("Two variables at once is hard:").
No bound separates that from "Three answers are legitimate, and only the first is ...", which is a genuine lead-in of the same shape.
The simplest alternative, a rule "keyed on the copula alone" that just requires `is`/`are`/`was`/`were` to appear somewhere in the sentence, suppresses the large majority of the lead-ins the shipped implementation accepts, most of them genuinely real, so it is not a workable substitute.
No exact count is quoted: the total moves as prose lands, and three hand measurements while the checker was written gave three different totals, so derive it fresh rather than trusting a number.
`scripts/test_check_leadin_counts.py` pins it as accepted rather than claiming coverage it does not have.

- **Do:** run it over a file whose bulleted or bold-header sections you have just split or merged.
- **Don't:** read a clean result as proof that every count in the file is right --- the bounds above trade recall for a quiet enough report to act on.

### Attributed quotes (`scripts/check-user-quote.py`)

Shows every transcript record containing a phrase you are about to attribute to the user, with its provenance --- record shape, `origin.kind`, flags, `userType` --- so you can read them and judge.

```sh
python3 scripts/check-user-quote.py "the sentence you are about to quote"
```

**It does not decide who wrote the phrase**, and that is the design rather than a gap.

Exit `0` candidates found and printed, `1` none found in any record, `2` the search was degraded or impossible.
`1` and `2` are kept apart so a search that did not happen is never reported as an absence.
Pass `--root` on an agent whose transcripts live elsewhere.

[`shared/writing/citations.md`](shared/writing/citations.md) carries the argument, and the eleven certification fail-opens that produced it.

Ideas borrowed from comparable projects (and their licenses) are recorded in
[`CREDITS.md`](CREDITS.md); see the `scout-peers` skill for the survey behind
them.

## Enforcement hooks (`hooks/`)

A few rules in this corpus cannot be enforced by writing them down, because
the rule is consulted when it is *read* and broken when a message is
*composed*.
`hooks/` ships the harness hooks that close those gaps.
Claude Code loads them from [`hooks/hooks.json`](hooks/hooks.json).
Three entries there, one each for `PreToolUse`, `UserPromptSubmit` and `Stop`, run [`hooks/_run_all.py`](hooks/_run_all.py).
It starts that event's hooks, listed in [`hooks/run-all.json`](hooks/run-all.json), from a single process,
since starting Python once per hook made each Bash call, each prompt and each end of a turn wait ([#2406](https://github.com/Morrison-Lab/ai-config/issues/2406), [#7843](https://github.com/Morrison-Lab/ai-config/issues/7843)).
The runner also counts, on your own computer, what each hook does, in `~/.claude/ai-config-hook-log.jsonl`.
The count holds tool names, hook names, times and the names of `ALLOW_...=` overrides that a command starts with, and no other part of a command or a message.
[`scripts/report-hook-activity.py`](scripts/report-hook-activity.py) lists how often each hook refused or warned, and the hooks that never did ([#5307](https://github.com/Morrison-Lab/ai-config/issues/5307)).
Cursor Cloud loads that catalog through [`.cursor/hooks.json`](.cursor/hooks.json)
and [`.cursor/hooks/adapt-claude-hooks.py`](.cursor/hooks/adapt-claude-hooks.py),
which translates Cursor events, tool names, and transcript JSONL.
Two scripts that fail closed without a `tool_result` are skipped there,
because Cursor JSONL omits tool output (Cursor staff, 2026-04-13;
re-verify on a harness bump):
`no-unreviewed-pr.py` and `no-unmonitored-pr.py`.
Reconstructing `tool_result` from Cursor `postToolUse.tool_output` is
[#2241](https://github.com/Morrison-Lab/ai-config/issues/2241).
The event mapping is [docs/cursor-hook-mapping.md](docs/cursor-hook-mapping.md).
OpenCode runs the same catalog where the
[oh-my-openagent](https://github.com/code-yeongyu/oh-my-openagent) plugin is
installed and the non-plugin Claude install carries it:
OMO's Claude-hooks bridge reads `~/.claude/settings.json`
and runs the catalog inside OpenCode sessions.
The payload gaps that remain and the per-guard status are in
[docs/opencode-hook-mapping.md](docs/opencode-hook-mapping.md).

| hook | event | enforces |
|---|---|---|
| `inject-core-rules.py` | `SessionStart` (startup\|clear\|compact\|resume) | on startup, `/clear` and compaction, names `AGENTS.md` and `CLAUDE.md` by path, orders `AGENTS.md` read in full and lists its section headings, wherever the plugin is enabled, since a plugin has no instruction-file slot of its own; inside an ai-config checkout it names that checkout's own files, since Claude Code's default loads only its `CLAUDE.md` there (ai-config#4206); on a resume it says only to continue the work in flight (ai-config#2379) |
| `warn-stale-plugin-pin.py` | `SessionStart` (startup\|clear\|compact) | warns, never blocks: compares each ai-config pin in `~/.claude/plugins/installed_plugins.json` that applies to the session (user scope, or a project or local scope covering its directory) against the local marketplace clone's HEAD, and when the pin lags, names how many commits and the per-scope `claude plugin update` commands, since the pin does not advance on its own and merged hook fixes otherwise go unrun with nothing saying so; it also reads origin's default branch tip with one `git ls-remote` (no fetch) and reports a pin that matches the clone when the clone itself lags origin, falling back to the clone alone when origin does not answer, and skips that read for the user-scope pin in cloud sessions, which `refresh-stale-plugin-pin-cloud.py` updates unless `AI_CONFIG_NO_AUTO_REFRESH` is set, and everywhere under `AI_CONFIG_NO_REMOTE_CHECK=1` (ai-config#5309); it runs only from pins that already contain it, so a pin older than the hook needs one manual update first (ai-config#2439) |
| `warn-stale-global-claude-md.py` | `SessionStart` (startup\|clear\|compact) | warns, never blocks: resolves `~/.claude/CLAUDE.md` and, when it lies in a git checkout that is off its default branch or behind `origin/<default>` by the refs already on disk (no fetch), names the branch, the count and the fast-forward command, since every session on that machine loads whatever that checkout has checked out (ai-config#6430); a detached, unchanged worktree named `ai-config-global` is fetched and moved to `origin/<default>` instead, and `AI_CONFIG_NO_AUTO_REFRESH=1` turns that off (ai-config#6582) |
| `warn-unpushed-worktrees.py` | `SessionStart` (startup\|clear\|compact) | warns, never blocks: lists the repository's other worktrees, locked ones included, that hold commits on no remote and at least two days old, with the lock reason, so work left in an abandoned agent worktree is not lost; `scripts/check-unpushed-worktrees.py` gives the full list on demand (ai-config#5902) |
| `refresh-stale-plugin-pin-cloud.py` | `SessionStart` (startup\|clear\|compact) | in a `CLAUDE_CODE_REMOTE` session only: runs `claude plugin marketplace update` and, when the user-scope pin is not the clone's HEAD, `claude plugin update`, then reports the move; a container installs the plugin once at setup and a thread session whose directory is not a repo never ran a repo's own refresh hook, so a pin from before #4931 let a memory write through (2026-11-04); opt out with `AI_CONFIG_NO_AUTO_REFRESH=1`; when the claude.ai account-synced copy is present it runs `claude plugin uninstall` on the marketplace copy instead, since both load at a session resume, exceed the hook-list cap and refuse every tool call (ai-config#6752; keep it with `AI_CONFIG_KEEP_MARKETPLACE_COPY=1`); a pin older than this hook needs one manual update first |
| `refresh-live-ai-config.py` | `SessionStart, UserPromptSubmit` (startup\|clear\|compact) | in a `CLAUDE_CODE_REMOTE` session only, never blocks: starts `scripts/lib/live_copy.py` in the background, which reads origin at most once in 5 minutes and keeps ai-config's `main` in `~/.claude/ai-config-live/`, and tells the session once where that copy is; `check-pr-fully-clean.py`, `block-merge-from-stale-plugin.py` and every other Python hook except `inject-core-rules.py` and `forward-renamed-github-mcp.py`, through `hooks/_live.py`, run from it when the session's plugin copy is older, so a merged fix reaches a thread that lives for days (ai-config#6401); off with `AI_CONFIG_NO_LIVE_COPY=1` |
| `record-project-calls.py` | `UserPromptSubmit, PostToolUse, PostToolUseFailure` (^Bash$\|^mcp__.*, ^Bash$\|^mcp__.*) | in a claude.ai project thread only, never blocks: writes each prompt and each finished Bash or MCP call to `~/.claude/ai-config-ledger/<session>.jsonl`, since such a thread keeps no transcript; the hooks that call `evidence_path` of `scripts/lib/call_ledger.py` read it there (ai-config#6772); each message, event or timer that opens a turn starts the file afresh, and it never supports a merge or another permission |
| `register-github-mcp-cloud.py` | `SessionStart` (startup\|clear\|compact\|resume) | in a `CLAUDE_CODE_REMOTE` session only, never blocks: when the user-scope MCP config (`$CLAUDE_CONFIG_DIR/.claude.json`, else `~/.claude.json`) has no `github` entry, runs `scripts/install-github-mcp.sh` and reports that the `mcp__github__*` tools load at the next start or resume; it runs on resume too, since a resumed cloud thread can land in a fresh container; the built-in GitHub tools left cloud sessions on 2026-11-30 and a pasted Setup script cannot take new lines ([ai-config#6276](https://github.com/Morrison-Lab/ai-config/issues/6276)); opt out with `AI_CONFIG_NO_GITHUB_MCP=1` |
| `sync-auto-mode-approvals.py` | `SessionStart` (startup\|clear\|compact) | on a local machine only (not `CLAUDE_CODE_REMOTE`): runs the three autoMode steps of `scripts/wire-user-config.py` in write mode, so Ezra's standing approvals reach `~/.claude/settings.json` `autoMode.allow` without a fresh `bootstrap.sh`; add-only and idempotent, reports a write as context that takes effect next session, prints a skipped step's reason on stderr, and fails open; opt out with `AI_CONFIG_NO_APPROVAL_SYNC=1` (#5853) |
| `inject-local-time.sh` | `UserPromptSubmit` | supplies the real local time, so a recap timestamp is never recalled |
| `warn-python3-cannot-read-hooks.sh` | `UserPromptSubmit` | names the interpreter when the `python3` on `PATH` cannot read the directory the hooks live in -- a condition that denies `Bash`, `Edit`, `Write` and `Agent` at once (every tool a `PreToolUse` matcher names; `Read` and `Grep` are unaffected), while each denial names a hook rather than the interpreter. Shell, not Python: in the failure this hook reports, no Python hook can run. Silent when the interpreter is fine; see the hook's own header for the mechanism (ai-config#3624) |
| `require-gh-repo-flag.py` | `PreToolUse` (Bash) | blocks a mutating repo-scoped `gh` command that omits `-R` |
| `require-ruleset-on-repo-create.py` | `PreToolUse` (Bash\|PowerShell\|mcp__.*__create_repository) | blocks a `gh repo create` that does not name its owner or whose command chain does not also apply the branch ruleset to that repository; blocks a create from `qwt`, `qbt`, `qmt` or `qet` whose chain does not also turn on GitHub Pages; blocks a `gh api` call that creates a repository, and any MCP server's `create_repository`, outright; blocks every create in the PowerShell tool, chained or not, but checks one run through `bash -c` there as Bash |
| `prefer-mcp-over-bash-in-cloud.py` | `PreToolUse` (Bash) | in a cloud session (`CLAUDE_CODE_REMOTE=true`) denies `gh pr\|issue\|run\|workflow\|release`, and its message names the GitHub MCP tool to use and `gh api` as the route for a session with no `mcp__github__` tools; `gh api` and `curl`/`wget` to `api.github.com` pass since the built-in GitHub MCP server was retired on 2026-11-30; `ALLOW_BASH_OVER_MCP=1` covers a case neither route does (ai-config#5613) |
| `prefer-dedicated-tools-over-bash.py` | `PreToolUse` (Bash) | in every local session (in a cloud session, `CLAUDE_CODE_REMOTE=true`, it only advises; ai-config#6815) denies a pipeline that only reads or searches files (`cat FILE`, `head`/`tail FILE`, `grep`/`rg`, `sed -n 'N,Mp'`, a name-only `find`), an in-place `sed -i` or `perl -i`, and `cat`, `echo` or `printf` overwriting a file, naming the Read, Grep, Glob, Edit or Write tool; pipelines with other programs, appends, searches whose exit status is used, `if`/`case`/loop bodies and `$`-expanded words pass; `ALLOW_BASH_OVER_TOOL=1` covers a real need (ai-config#6065) |
| `no-claude-in-chrome.py` | `PreToolUse` (.*claude-in-chrome.*\|.*claude_in_chrome.*\|.*Claude-in-Chrome.*\|.*Claude_in_Chrome.*) | denies every Claude in Chrome tool, local, cloud-session or the one that turns the server on, since that plugin is not used for any task (Ezra, 2026-10-22: "no chrome ever"); the built-in browser keeps its warning; `ALLOW_CLAUDE_IN_CHROME=1`, set where the session starts, overrides (#5608) |
| `no-commit-after-refused-edit.py` | `PreToolUse, PostToolUse, PostToolUseFailure` (Bash\|mcp__github__.*, Bash, Bash) | denies a `git commit`, a `git push` or a new PR while an earlier Bash call that held an edit and a git write was refused, since that edit never ran; a `git diff` or `git show` in its own call clears it. It keeps a note per call in the temporary directory, so it works without a transcript; see [`check-before-pushing`](shared/workflow/check-before-pushing.md) ([ai-config#5831](https://github.com/Morrison-Lab/ai-config/issues/5831)) |
| `no-chained-edit-and-commit-in-cloud.py` | `PreToolUse` (Bash) | in a cloud session (`CLAUDE_CODE_REMOTE=true`) denies a command that chains an in-place edit (`sed -i`, `perl -i`, or a `>`/`>>` redirect into a file outside `/dev/`, `/tmp/` and a `scratchpad/` directory) with `git commit`, pointing to the Edit tool and a separate commit; `ALLOW_CHAINED_EDIT_COMMIT=1` covers a needed chain (ai-config#5688) |
| `no-unscoped-bib-edit.py` | `PreToolUse` (Bash\|Write\|Edit\|MultiEdit) | denies a scripted edit of a `.bib` field that is not tied to one entry: a `sed -i` or `perl -i` substitution whose script names no entry key or line number, and Python that replaces a field literal with neither a key nor a `.count(...) == 1` check; `ALLOW_BIB_BULK_EDIT=1` lifts it for a change meant for every entry (ai-config#5229) |
| `no-truncated-bar-axis.py` | `PreToolUse` (Bash\|Write\|Edit\|MultiEdit) | denies a bar chart (matplotlib, seaborn, pandas, ggplot2, base R, plotly, altair, python-pptx) whose value axis, on the same axes as the bars, is set to a literal lower limit above zero, in a code-file write or edit (judged on the file after the edit) or a Bash command; `axis-zero: allow <reason>` exempts it; dot and line plots and computed limits are left to `shared/writing/visuals-everywhere.md` (ai-config#5614) |
| `no-offer-to-file.py` | `Stop` | blocks a reply that *offers* to file or record instead of doing it |
| `no-park-on-tracked-blocker.py` | `Stop` | blocks a reply that parks work as waiting on another issue or PR, once per turn |
| `no-ums-deferral-in-stopping-point.py` | `Stop` | blocks a Stopping Point line that says UMS was not run, pending or deferred, and one that says "UMS executed" when the transcript holds no UMS pass ([#4670](https://github.com/Morrison-Lab/ai-config/issues/4670)), once per turn |
| `no-announce-unconfirmed-merge.py` | `Stop` | blocks a reply that announces a future merge ("merges as soon as", "will merge") when no merge call since the last user turn confirmed one, unless the merge waits on the user's words |
| `no-redundant-push-pr-authorization.py` | `Stop` | blocks a request for routine push or PR/MR authorization already covered by the standing grant; deliberately leaves merge, force-push, and unverified external-membership questions alone, and an ask naming a repository `no-unnamed-repo-pr.py` refused a PR in (#6136) |
| `no-empty-promise.py` | `PreToolUse, Stop` (mcp__hearthbot__.*) | blocks a reply committing to future behaviour when the same turn shipped no mechanism: a rule ("going forward, I will/won't", or "from here on, every reply links evidence") needs a durable write, an owed action ("I owe #N the ARDI loop") needs that or an armed timer/watcher; before a project-thread post it checks owed actions only, when the transcript holds the turn (ai-config#6900) |
| `no-unfiled-finding.py` | `Stop` | blocks the *declarative* "worth its own issue" that leaves no filing behind |
| `flag-unfiled-issue.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a reply reports a known gap as "is/was still unfiled", "hasn't been filed", or similar RETROSPECTIVE status wording, with no issue-create or issue-comment call after it; "held until", "on hold until" and the like count only when the session has used git, gh, glab or a GitHub server (ai-config#6746); distinct from `no-unfiled-finding.py`'s forward "worth an issue" phrasing, which this misses entirely --- reporting the gap again is not tracking it, however many replies it gets repeated across |
| `flag-idea-without-issue.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a reply carries a `💡 **OFFER**` or a `⚠️ **FLAG**` with idea-proposal vocabulary, every alternative phrase-bound to a proposal form rather than a bare word ("we could", "worth adding", "worth an improvement", "a mechanism to", "add a mechanism", "propose", "a sweep for", "file a follow-up" --- not bare `could`/`mechanism`/`sweep`/`follow-up`/`improvement`, so "review could take a while", "the retry mechanism failed", "I already ran a sweep", and "no improvement over the previous run" don't qualify), and no issue-create, issue-comment, or PR-create call ran at or after that message (turn-scoped by `>=`, not a whole-transcript search, so a same-message filing also discharges), with no citation of an already-filed issue or PR in that same message; distinct from `flag-unfiled-issue.py`/`no-unfiled-finding.py`, which key on a MISTAKE described as worth tracking, and from `flag-cop-out-offer.py`, which keys on an offer's closing permission-asking phrasing --- an idea proposed and simply left in chat matches neither. It also fires, with or without a marker, when a paragraph says that something "would be a sweep" and links no issue there or in the next paragraph (ai-config#6885); a PR link or a bare number does not count |
| `flag-prose-relationship-without-link.py` | `Stop` | interrupts the stop once per turn (`agent_notice.stop_notice`) when the turn created or edited an issue (`issue_write`, `gh issue create\|edit`) whose body (written by a tool call this turn; code spans excluded; a PR body is never flagged, since GitHub rejects a PR on either end of a dependency link, except when the same Bash command also runs, or literally names, `gh issue create\|edit` (at most one block per turn)) states a relationship in prose ("blocked by", "stacked on", "part of", "parent" and similar, plus an issue reference) and no relationship call (`sub_issue_write`, `/sub_issues`, `dependencies/blocked_by`, `--add-blocked-by` and similar) followed; a closing keyword is not a cue; see `shared/workflow/github-relationships.md` (ai-config#4907) |
| `no-unread-issue-claim.py` | `Stop` | warns, never blocks, when the final message reports a specific issue as open work, blocked, awaiting a decision, or waiting on the user, and no command in the session read THAT issue's comments; a body-only read (`--json body`) does not discharge it, and neither does reading a different issue's comments. An issue body is frozen at filing time while its comments carry the measurement that already ran, the PR that already shipped half of it, and the decision already taken. The cue and the issue reference must share a sentence, and fenced blocks (via `scripts/lib/fences.py`, so a nested fence is handled), blockquotes and code spans are all stripped, so quoting the trigger phrasing is not asserting it. Measured twice on `Lacaedemon/sparta` (ai-config#3823): the second time a decision already taken and documented was reported to the user as theirs to make across several turns, with two unrelated issues described as blocked behind it --- the escalating shape, unlike claiming and redoing merged work, collides with nothing and so survives until a human reads it |
| `remind-mergeability-on-status.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when the final message reports a PR/MR's pipeline/CI/checks status (a PR/MR reference plus green/passing/success/running wording) and no command since the last user prompt read mergeability (`has_conflicts`, `detailed_merge_status`, `merge_status`, `mergeable`, `mergeStateStatus`, `glab mr view`). A green pipeline says nothing about whether a possibly stacked PR/MR merges into its actual target. Fenced code, blockquotes and code spans are stripped first. Measured 2026-10-08 on an abridge MR conflicted for hours while reported as "open, pipeline green" (ai-config#4380); silent in gha's review job ([ai-config#7913](https://github.com/Morrison-Lab/ai-config/issues/7913)) |
| `flag-blocker-without-retry.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when the final message pairs a blocker/handoff marker (a boxed BLOCKER, "needs you to", "not routing around", "I cannot") with an explicit attribution to a permission/classifier denial, and the transcript's most recent classifier denial has no later attempt of a command with the same normalized shape (a leading env-var prefix, a trailing pipeline, and redirections are stripped before comparing, so `ALLOW_MERGE=1 gh pr merge 5 ...` and `gh pr merge 5 ...` count as the same attempt). The Stop-side sibling of `remind-retry-before-declaring-blocked.py` (ai-config#2994), one turn earlier: that hook injects a reminder on the NEXT prompt, after the escalating reply has already gone out. Measured 2026-09-22 (ai-config#3389): a BLOCKER reply saying a merge "needs you to merge it" because "the permission classifier denied my merge, and I'm not routing around it" was followed, one turn later, by the byte-identical command succeeding with no settings change. Anchored on the ATTRIBUTION side, since "I cannot" alone is common in this corpus for reasons unrelated to a permission classifier; fenced code, blockquotes, and inline code spans are stripped first, so a reply quoting the classifier's own denial text in backticks does not self-trigger |
| `no-announced-start-without-starting.py` | `Stop` | blocks a reply that ends by announcing work it has not begun -- an unconditional present-progressive or immediate-future claim ("I'll start on it", "I'm starting it now") with no tool call toward the thing named. Distinct from `no-empty-promise.py`, which asks whether a MECHANISM shipped: a turn that filed an issue and wrote two memory entries answers that yes and still starts nothing, so the two guards ask different questions of different sentences. Measured four times in one session (2026-09-22, ai-config#3886), once followed by five hours of silence. A conditional cue in the same sentence -- once, when, after, if, unless, pending, awaiting, until, as soon as -- exempts it, so "I'll push once the review lands" passes; that exemption is load-bearing, since without it the guard would push authors toward saying less about sequencing. Deliberately narrow, and narrowed twice by review: it matches "start on" and bare "start the" but not "start with", which is expository ("I'll start with the easy part: the data looks clean" says where an explanation begins, not that work is about to be done), and it no longer matches "next, I'll ...", an ordinary narrative transition. False negatives are cheap here; a guard that blocks correct sentences gets switched off and takes the real cases with it. Only the reply's TAIL is inspected (its last two sentences, after a trailing Stopping Point block is stripped), because the rule is about how a reply ENDS: a reply that announces work and then does it has content after the announcement, which pushes it out of the window. Fenced code and inline code spans are stripped first, so a reply quoting the banned phrasing does not self-trigger |
| `no-merge-word-gate-on-drafting.py` | `Stop` | blocks a reply that says non-merge work (next PRs, drafting, opening a PR) needs or waits on a merge word; the word gates only the merge (ai-config#4866) |
| `grant-personal-permissions.py` | `PreToolUse` (Skill\|Bash\|mcp__claude-code-remote__add_repo\|mcp__Claude_Code_Remote__add_repo\|mcp__scheduled-tasks__create_scheduled_task) | allows, without a prompt, the cloud session's `add_repo` for a repo owned by d-morrison, Morrison-Lab or UCD-SERG (the owner's standing clone rule, 2026-10-28), `Skill(mwc)`, `mcp__scheduled-tasks__create_scheduled_task` (the owner's standing rule, 2026-11-04) and a Bash command that is exactly one `gh pr merge` / `glab mr merge` with no shell operator, substitution, escape, newline or prefix but `ALLOW_MERGE=`; the only hook here that emits `allow`, bounded by hook precedence (deny > defer > ask > allow) and by settings deny/ask rules, so merge guards still apply (ai-config#4374) |
| `no-stale-pr-status.py` | `Stop` | blocks a reply asserting a PR's check state from a reading older than the last push |
| `no-unfetched-pr-state-claim.py` | `PreToolUse, Stop` (mcp__claude-code-remote__create_session\|mcp__Claude_Code_Remote__create_session\|mcp__claude-code-remote__send_message\|mcp__Claude_Code_Remote__send_message\|mcp__hearthbot__.*) | refuses a reply saying a PR awaits merge or review or is still open when nothing since the last user turn read that PR live, or saying work is still to do when nothing read the forge or the remote (ai-config#4834); a claim that a PR is ready or waits on a merge needs a read of its mergeability, not its state, and is refused on relays and on every resend too (ai-config#6157); the `PreToolUse` binding on hearthbot reply tools stops the claim before it posts |
| `no-merge-list-without-conflict-check.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|Bash) | denies a reply, relay, GitHub comment, review or PR body that lists two or more PRs under a merge order or merge list, or calls them ready for merge (on GitHub, in list items only), when nothing since the last user turn compared them with each other (a `scripts/pr-overlap.py` run naming each listed repo with `-R`, or a `git merge-tree --write-tree` of two heads, exiting 0, or 1 when `pr-overlap.py --strict` or `git merge-tree`, run alone, found conflicts); saying the cross-PR conflicts are unverified passes for the list it is said of, and `ALLOW_MERGE_LIST_WITHOUT_CONFLICT_CHECK=1` overrides (Ezra, 2026-12-02: before listing a PR as ready, check its conflicts with the PRs merging ahead of it) (#6330) |
| `no-unenforced-promise.py` | `PreToolUse` (mcp__hearthbot__.*) | refuses a hearthbot message or relay whose paragraph makes a standing first-person promise ("from now on, I'll", "I'll always", "until the hook lands, I'll"), or an impersonal one ("from now on, X runs ..." naming no mechanism, ai-config#6565), unless it names a hook, script or workflow file that already exists (ai-config#6157) |
| `no-plugin-update-handoff.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a hearthbot message or relay that hands the reader a `claude plugin update`, `install` or `marketplace update` command to run; run it on his machines through Remote Control and report what ran (ai-config#6565) |
| `no-settings-handoff-after-403.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a hearthbot post that reports a refused cloud call (403, forbidden) and asks the reader to change a setting, unless it names Remote Control; run the step on Ezra's computer through Remote Control instead (ai-config#5408) |
| `no-unfixed-preexisting-failure.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write) | refuses text whose paragraph calls a failure pre-existing, not this PR's, or also failing on main unless that paragraph names the fix: a PR or issue reference, or a merge of main (Ezra, 2026-11-24, psw#703) |
| `no-unsettled-question-prose.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write) | refuses posted text that makes a comma-free "Whether ..." clause the subject and calls the question open, or hands a question to nobody ("not settled by this review", "remains for the author to settle"), per psw's "Settle each question you raise" (Ezra, 2026-12-02, on a review comment on lds#3507) |
| `no-ready-before-preview.py` | `PreToolUse, Stop` (mcp__hearthbot__.*) | refuses a reply calling a named PR ready for review or merge when no tool result since the last user turn and the last push shows that PR's deployed preview (a `pr-preview/pr-N` URL, or a `curl` of that one URL that answered 200); passes a negated or preview-conditional claim and a message saying the repo has no preview (Ezra, 2026-11-23); also refuses a reply handing over a merge line (`merge mcs 275`, `mwc lds 25`) unless a `PREVIEW DEPLOYED`/`PREVIEW EXEMPT` stamp from `scripts/check-preview-deployed.py`, or a `FULLY CLEAN` line, for each PR in it came after the last push (Ezra, 2026-12-09, ai-config#6603), or while the last `check-pr-fully-clean.py` run on one of them said `NOT fully clean` for more than base drift and the line carries no waiver words (ai-config#6662) |
| `no-macro-claim-without-definition.py` | `PreToolUse` (mcp__hearthbot__.*) | refuses a reply whose sentence names a backslash macro and says what it prints, renders as, displays, typesets, looks like, is defined as or expands to, when no Read, Grep, Bash or GitHub file-read result in the session shows that macro's definition; backticks do not exempt it, built-in LaTeX commands and code fences do (ai-config#6109, lds#3144) |
| `no-unspecified-wait-on-user.py` | `PreToolUse` (mcp__hearthbot__.*) | refuses a hearthbot message whose paragraph says something is waiting on the user and names no action (a merge word, a decision card to tap, a named question, a preview to check) and does not say nothing is waiting; in a relay only a wait on Ezra by name counts (Ezra, 2026-12-04, ai-config#6491) |
| `no-wait-for-hosted-minutes.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__claude-code-remote__send_later\|mcp__claude-code-remote__create_trigger\|mcp__claude-code-remote__update_trigger\|mcp__Claude_Code_Remote__send_later\|mcp__Claude_Code_Remote__create_trigger\|mcp__Claude_Code_Remote__update_trigger) | denies a hearthbot post, or a reminder the agent sets for itself, that puts work off until GitHub-hosted minutes or billing return, unless that paragraph says where the job moved; move it to the cluster or `private-runner`, or make it manual (Ezra, 2026-12-25, ai-config#7500) |
| `no-wait-for-review-quota.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__claude-code-remote__send_later\|mcp__claude-code-remote__create_trigger\|mcp__claude-code-remote__update_trigger\|mcp__Claude_Code_Remote__send_later\|mcp__Claude_Code_Remote__create_trigger\|mcp__Claude_Code_Remote__update_trigger) | denies a hearthbot post, or a reminder the agent sets for itself, that puts work off until OpenCode or another reviewer or model route comes back from its usage limit, unless that paragraph says which route the work took; take the next route, ending at the waiver in `adversarial-self-review.md` (Ezra, 2026-12-26, ai-config#7582) |
| `no-standing-rule-outside-ai-config.py` | `PreToolUse` (Write\|Edit\|MultiEdit\|mcp__memory__memory_write\|mcp__memory__memory_str_replace\|mcp__memory__memory_append) | refuses a write that adds Ezra-attributed rule text to a non-ai-config repo's `CLAUDE.md`, `AGENTS.md`, `copilot-instructions.md` or `.github/instructions/*.md`, unless the text points to ai-config or carries a `repo-only:` marker quoting Ezra scoping it to one repository (Ezra, 2026-12-04, ai-config#6482; also refuses a memory MCP write that adds a rule line (Ezra-attributed or a dated quotation) naming no `ai-config#N`, `ai-config/<path>` or psw, psc or gha home (Ezra, 2026-12-07, [ai-config#6554](https://github.com/Morrison-Lab/ai-config/issues/6554))) |
| `no-procedure-only-in-memory.py` | `PreToolUse` (mcp__memory__memory_write\|mcp__memory__memory_str_replace\|mcp__memory__memory_append) | denies a project-memory write that adds a backticked command to run, in a block of lines naming no `skills/<name>`, `Skill: <path or URL>` or `no skill: <reason>`; a rewrite of an existing file counts only lines dated within two days (Ezra, 2026-12-03, [ai-config#6435](https://github.com/Morrison-Lab/ai-config/issues/6435)) |
| `no-incomplete-check-enumeration.py` | `Stop` | blocks a reply declaring a PR clean when the only reading is `gh pr checks`, `statusCheckRollup` or `glab ci status` (short surfaces, not the complete instrument); also warns on broader merge-readiness vocabulary, on a claim resting solely on a subagent's own report, and on a claim about a PR no complete read in the transcript actually names (the read's argument, not just its shape) |
| `remind-encode-user-correction.py` | `UserPromptSubmit` | reminds, never blocks, when the user's prompt says they had to repeat themselves, that the agent repeated a miss, or that it read an instruction wrongly (plain corrections with no such marker are out of reach): commit the general rule in that turn to the repo that owns it, ai-config for anything beyond one repo, since project or host memory is invisible to every other project (ai-config#4208) |
| `remind-ums-on-trigger-events.py` | `SessionStart, UserPromptSubmit, PreToolUse` (compact, .*) | reminds, never blocks, that a UMS pass is owed on a coordinator note that steers a thread, on a user reply that is only a grant ("daytb", "yes, do it"), after compaction, on `git revert` or a hard reset (#4480), and on the call after any tool error other than an expected one (#5630); silent in GitHub Actions (#7907) |
| `require-reopen-before-resuming-thread.py` | `PreToolUse` (mcp__hearthbot__message_thread) | denies sending a message to a thread the transcript last shows resolved, until `set_thread_resolved` with `resolved: false` reopens it; see [`keep-agent-on-backlog`](shared/workflow/keep-agent-on-backlog.md) |
| `no-resolve-with-open-pr.py` | `PreToolUse` (mcp__hearthbot__set_thread_resolved) | denies resolving a thread while a live GitHub read finds an open PR whose attribution block links it, or one this session created; in a cloud thread with no transcript, the session link in PR bodies stands in for the thread id (#6651); denies when the read fails or is incomplete, and when only GitHub search fails, names any open PR this session is known to have opened (#7844); see [`keep-agent-on-backlog`](shared/workflow/keep-agent-on-backlog.md) (#6224) |
| `no-open-work-in-resolved-thread.py` | `PreToolUse` (mcp__hearthbot__set_thread_resolved\|mcp__hearthbot__post_message\|mcp__github__create_pull_request\|mcp__github__create_pull_request_with_copilot\|mcp__github__push_files\|mcp__github__create_or_update_file\|mcp__github__delete_file\|Bash) | denies a PR creation, a push (`git push` or an MCP file write), or a "Not a clean stopping point" status from a thread that resolved itself and has not reopened, and a resolve while its newest reply says not clean; see [`ums`](skills/ums/SKILL.md) (ai-config#6253, #6256, #6260 and mlg#465 were opened after their threads resolved) |
| `no-guessed-pr-subscription.py` | `PreToolUse` (mcp__claude-code-remote__subscribe_pr_activity) | denies a subscription to a pull request number that no tool result and no user message on record holds, as in a parallel batch with the call that creates the pull request (a project thread's record starts at the message, event or timer that opened the turn, #6772); `ALLOW_GUESSED_PR_SUBSCRIPTION=1` overrides (#5458) |
| `require-pr-read-before-resolve.py` | `PreToolUse` (mcp__hearthbot__set_thread_resolved) | denies resolving a thread unless `list_threads` with `include_pull_requests` ran since the last user turn, and when the thread's row shows an open or draft PR (the row check is best-effort); see [`idle-thread-sweep`](shared/workflow/idle-thread-sweep.md) (#5806) |
| `require-ums-before-resolve.py` | `UserPromptSubmit, PreToolUse` (mcp__hearthbot__set_thread_resolved) | denies a thread's own resolve when no UMS tool call follows the last user message, and a resolve by thread id unless a fresh read of that thread shows its newest reply carrying a `UMS executed:` line, since a resolved thread loses its message box (#6027); reminds once, never blocks, on a merged-PR event to run the wrap-up (`post-merge`, including UMS) first (#4480) |
| `remind-generalize-maintainer-pr-comment.py` | `UserPromptSubmit` | reminds, never blocks, on a maintainer's GitHub comment or review event: sweep the class across the PR and record the rule or check in its global home the same turn |
| `remind-treat-wording-as-draft.py` | `UserPromptSubmit` | reminds, never blocks, when a prompt contains hedged or example wording ("something like", "or similar", "e.g.", "maybe"): the wording is a draft to improve on, not text to copy or relay (#4813); silent in gha's review job ([ai-config#7913](https://github.com/Morrison-Lab/ai-config/issues/7913)) |
| `remind-find-linked-text.py` | `UserPromptSubmit` | reminds, never blocks, when a prompt holds a `:~:text=` link: prints the link's decoded text part and the `scripts/find-text-fragment.py` command that finds them on the rendered page, before any search of the source (#6104) |
| `remind-start-or-file-on-question.py` | `UserPromptSubmit` | reminds, never blocks, when a prompt asks whether or how to do something ("should we", "how should we", "is it worth"): recommend, choose start now or file yourself, say which, and act; never ask (#5287, reversed 2026-12-09). When the user's own words say "file it", reminds that they authorize the filing only, and names the label `file-only` ([ai-config#7767](https://github.com/Morrison-Lab/ai-config/issues/7767)); silent in gha's review job ([ai-config#7913](https://github.com/Morrison-Lab/ai-config/issues/7913)) |
| `remind-extend-open-list.py` | `UserPromptSubmit` | reminds, never blocks, when a prompt marks a list as non-exhaustive ("including", "such as", "e.g.", "etc."): cover the category, and add items or name suggested additions in the same reply (#6632); silent in gha's review job ([ai-config#7913](https://github.com/Morrison-Lab/ai-config/issues/7913)) |
| `remind-record-standing-guidance.py` | `UserPromptSubmit` | reminds, never blocks, when a standing rule has no global record after it, and says the record is a hook or a failing check, not prose (#4698); silent in gha's review job ([ai-config#7913](https://github.com/Morrison-Lab/ai-config/issues/7913)) |
| `no-user-correction-without-mechanism.py` | `Stop` | blocks once per message when the user's latest correction or complaint (chat, or a GitHub review comment from a non-bot author) has no hook, gha check, `Mechanism: <url>` line or not-mechanizable statement after it (#4698) |
| `remind-plain-english-merge-word.py` | `UserPromptSubmit` | reminds, never blocks, that the user's plain-English merge word ("merge when ready", "merge them all", "merge", "go ahead and merge") is a bare `mwc`: run no `ai-session.sh` step, and do not ask for a retype or PR numbers (#4698). Also appends to a per-session ledger under `~/.claude/ai-config-state/merge-grants/` each grant typed in the principal's own wake (a prompt that opens with `<wake` and a strict human-principal `<message>`) and each revocation, which `no-unauthorized-merge.py` reads where no transcript with prompts is on disk (#5959) |
| `warn-one-sided-conflict-resolution.py` | `PreToolUse` (Bash) | warns when a command resolves conflicts by taking one side: `git checkout` or `restore --ours\|--theirs` or `-2\|-3` (the whole file), `merge-file --ours\|--theirs` or `-X ours\|theirs` on `merge`, `rebase`, `cherry-pick`, `revert` or `pull` (every conflicting hunk), or `-s ours` (the other side entirely), including inside `bash -c`; resolve each hunk and record the decision instead (`skills/resolve-conflicts`, #5407) |
| `suggest-skill-on-trigger.py` | `PreToolUse` (mcp__github__.*\|Bash) | adds context, never blocks, naming the skill whose procedure applies when a call matches a row of `hooks/skill-triggers.json` (a merge names `merge-it`, opening a PR names `ardi`, filing an issue names `defer-issue`) and the transcript shows no Skill call for it; once per skill per session (#6586) |
| `warn-local-render-when-ci-built.py` | `PreToolUse` (Bash) | warns when `quarto render` runs in a repo with a gh-pages ref, since CI has probably built the output; download the PDF or HTML instead, and use the CI-built PDF for Canvas uploads (#4724) |
| `no-stepwise-approval-ask.py` | `PreToolUse` (mcp__claude-code-remote__create_session\|mcp__Claude_Code_Remote__create_session\|mcp__claude-code-remote__send_message\|mcp__Claude_Code_Remote__send_message\|mcp__hearthbot__.*) | denies a user-visible reply that asks the user to type an approval word to continue a step, or asks whether to re-upload, replace, repost or resend; do the step, and make any real approval ask one line covering the whole job (#4726); also denies a post, card or relay that asks for a grant again (#6881) |
| `no-dead-record-link.py` | `PreToolUse` (mcp__claude-code-remote__create_session\|mcp__Claude_Code_Remote__create_session\|mcp__claude-code-remote__send_message\|mcp__Claude_Code_Remote__send_message\|mcp__hearthbot__.*) | asks GitHub about each comment, review, run and job link in a project-chat message or a message to another session, and denies the message when the record does not exist or belongs to another issue, pull request or run; a link in a code span is skipped, and a failed read only adds a note (#5641, #3781) |
| `no-bundled-approval-ask.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a reply or decision card carrying two or more approval asks, or a credential/key ask alongside another ask, and a start_remote_control brief citing one yes for several actions; a bare yes covers only the primary ask (#4875) |
| `no-question-without-recommendation.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a decision card with no `recommended` option, and warns (never blocks) on a user-visible reply that asks a decision question (should I/we, do you want, would you like, which option) with no recommendation wording; quoted text, fact questions and messages to other sessions pass (#7762) |
| `no-plaintext-secret-storage.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write\|Bash) | denies a message, decision card or GitHub comment that tells the user to keep a secret in a plain-text dotfile (`~/.zshrc`, `~/.bashrc`, `.env`) without naming a keychain or password manager, and a Bash command that writes a secret-named assignment into such a file unless the value is read from a keychain; override `ALLOW_PLAINTEXT_SECRET=1` -- Ezra 2026-12-17, rule in `shared/workflow/store-secrets-in-keychain.md` |
| `no-unfenced-typed-line-ask.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a user-visible reply that asks the user to type a line (`mwc <repo> <pr> <sha>`, `approve push of ...`, `retry <repo>#<n>`, a plain merge word such as `merge 95 and 96`, or any inline-quoted line) not also given in a fenced code block, since only a fenced block gets a copy button (#5667, #5685) |
| `no-waiver-without-live-probe.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a reply or relay message that calls agy, OpenCode or a cross-harness reviewer exhausted, unavailable or waived when the turn shows no live probe of each route it names (#5018) |
| `no-answer-from-recall.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a user-visible reply that says its answer is from memory or recall; check the library, repos, docs or API and cite what was read (#4957) |
| `no-manual-step-ask.py` | `PreToolUse, Stop` (mcp__hearthbot__.*) | denies a user-visible reply that asks the user to type go in a Remote Control session or relay text to one, to click a Merge button, to merge in the GitHub UI, to type `mwc` in a local session, or to prompt the next open item (say `next`); the Stop registration scans a plain final message and blocks once per turn; start a fresh session on an approved environment, ask for plain `mwc` (#4698, #5797) |
| `handoff-ask-needs-why.py` | `PreToolUse, Stop` (mcp__claude-code-remote__send_message\|mcp__Claude_Code_Remote__send_message\|mcp__hearthbot__.*) | denies a user-visible reply or decision card that hands the user one of the agent's own steps (merge, press a button, run, push, re-run) unless the message says why no other way works and every way tried; a card passes when a message earlier in the turn carried both; a list of choices or a card that quotes the person's request for it (`You asked: "<their words>"`) passes too (ai-config#6904); a remote `send_message` whose `visibility` is `posted_to_shared_channel` is read as such a reply (ai-config#7150); the Stop registration scans a plain final message; also denies, in replies and relays, a claim that a step cannot be done that names no alternatives checked (a commit or push claim must name the GitHub API tools), and any claim that the user's input is needed, decision cards included, unless a subagent this turn was briefed to refute it adversarially (#6068, #6075), and a reply or relay that calls a computer unreachable when nothing this turn looked, such as `list_devices` or `start_remote_control` (#4918) |
| `no-leftover-cleanup-ask.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a user-visible reply that hands the user the removal of an install leftover (download, installer, archive, scratch directory); delete it yourself and report what was removed (#5843) |
| `no-unapproved-announcement.py` | `PreToolUse` (Bash\|Monitor\|PowerShell\|mcp__.*) | denies posting or editing a Canvas class announcement (the `canvas announcements` CLI, `is_announcement`, a network command naming a discussion topic or announcement other than a single `curl` command with no write option such as `-X POST`, `--request PUT`, `-d`, `-F` or `-T`, an MCP announcement or discussion-topic write, or a script file it runs (a test file included), or a local module that `-c` code imports or `python -m` runs, with such a write in it; a single plain `git`, `gh`, `grep`, `egrep` or `rg` command is never checked) unless the user's last message, in their own words or a cited entry, is only an approval such as "post the announcement"; a relay note or other agent's message does not count, one approval allows one write, a write from a subagent always denies, and an unreadable transcript denies (ai-config#4780, #5453) |
| `no-update-branch-on-clean-pr.py` | `PreToolUse` (mcp__github__update_pull_request_branch\|Bash) | denies merging the base into a PR the transcript shows as FULLY CLEAN on its head (the MCP tool, `gh api .../update-branch`, or `gh pr update-branch`), which would void the Clean review and checker pass when the base moved only by content; a later `check-pr-fully-clean.py` report of base drift, a conflict or a required up-to-date branch lifts it (ai-config#5093, #5675) |
| `no-routine-main-merge.py` | `PreToolUse` (mcp__github__update_pull_request_branch\|Bash) | denies merging or pulling main into a PR branch (`git merge`/`git pull` of main, master or origin/HEAD's branch, a `FETCH_HEAD` holding one, or a server-side update-branch) unless the branch conflicts with main, main changed `.github/workflows/` since the merge base, or a `MERGE_MAIN_FOR=<sha\|#PR>` prefix on the command names a fix on main the branch lacks, or `MERGE_MAIN_FOR=base:<branch>` names a stacked base that is gone from the remote and merged into main (ai-config#6001), or `MERGE_MAIN_FOR=no-pr-ci` when the pushed head started no `pull_request` run it should have (ai-config#6389); there is no bare override (Ezra, 2026-11-20, ai-config#5988) |
| `no-rc-outside-runner.py` | `PreToolUse` (mcp__hearthbot__start_remote_control) | denies `start_remote_control` in a project thread other than the runner threads listed in `hooks/rc-runner-threads.txt`; message the runner thread instead (ai-config#5090) |
| `flag-rc-device-mismatch.py` | `PreToolUse, PostToolUse` (mcp__hearthbot__start_remote_control, mcp__hearthbot__start_remote_control) | denies a `start_remote_control` whose folder is on a different computer than the brief names (`/Users/` is the Mac, `/home/` a cf463 box), and adds context when the answer names only other computers (ai-config#6580); also denies a brief that could start on a cluster head node and does not say to submit jobs there, and flags a session that landed on one (ai-config#7110) |
| `no-ask-to-start-rc.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write) | denies an outgoing message that asks the user to start or run Remote Control; call `start_remote_control` yourself under the standing permission |
| `no-blocked-host-without-access-request.py` | `PreToolUse` (mcp__claude-code-remote__create_session\|mcp__Claude_Code_Remote__create_session\|mcp__claude-code-remote__send_message\|mcp__Claude_Code_Remote__send_message\|mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write\|Bash) | denies a post, relay message, forge comment, PR or issue body that says the session's network settings, policy, allowlist or proxy block a host, or asks the reader to allow one there, when the session made no `request_access` or `update_environment` call; request access to the host yourself |
| `no-cloud-unreachable-excuse.py` | `PreToolUse` (mcp__claude-code-remote__create_session\|mcp__Claude_Code_Remote__create_session\|mcp__claude-code-remote__send_message\|mcp__Claude_Code_Remote__send_message\|mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write\|Bash) | denies a post, relay message, forge comment, PR or issue body that says the cloud (a cloud session, sandbox, container, egress proxy) could not open or reach something, or that a site blocks the cloud, unless the sentence names the computer or Wayback snapshot used instead; open it from one of Ezra's computers (start_remote_control on cf463-02) |
| `no-single-computer-blocker.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a reply that says one of Ezra's computers is offline, asleep or unreachable and that work waits for it, unless the reply and the recorded `start_remote_control` calls name two computers, or the reply says what another place to run the step could not do, or that no other computer can; try another one (prefer cf463-02) first |
| `no-undefined-claim-without-def-search.py` | `PreToolUse` (mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|Bash\|mcp__hearthbot__post_message\|mcp__hearthbot__edit_message) | denies a forge comment or a reply to the user that says no prereq site defines a term when no tool call this turn searched a `def-` anchor; names the grep or `search/code` query to run (ai-config#4949, #7353) |
| `no-cross-repo-copy.py` | `PreToolUse` (Bash\|Write\|Edit\|MultiEdit) | denies a Write of a new file that mostly repeats a same-named file in a sibling repository, or a `cp`/`rsync`/`install` of a file from one repository to a new path in another (worktrees of one repository count as one), and a `quarto update` of, or a write into a site's copy of, a lab extension the weekly file sync carries; factor the shared part into one reusable component instead (`shared/principles/dont-copy-decompose.md`, #5709) |
| `no-unreviewed-claim-without-comments-read.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|Bash) | denies a reply or GitHub comment that names a PR number and says it has no review or verdict, when no tool call since the last user message read that PR's conversation comments. `pulls/N/comments` does not count, since it holds only inline comments; one read lets the retry through. |
| `block-project-memory-write.py` | `PreToolUse` (Write\|Edit\|MultiEdit\|Bash) | denies a write to the project memory store (a path containing `/memory/team/`, except the `MEMORY.md` index), from Bash too (a redirect, `tee`, `sed -i`, a `cp`/`mv` destination, or a script given a store path), and names the tracked repo file to use instead; fails open |
| `no-memory-only-learning.py` | `Stop` | blocks once per turn when the turn wrote a project-memory file and reached no repo (hook, check, shared fragment, issue, PR, `Mechanism: <url>` line or `memory only: <reason>`) (#4698) |
| `no-repo-not-in-thread-excuse.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a message to a person or another session that says a repository is not in this thread's or session's repos, unless it or the sentence before or after reports an attach, an add_repo run or a refused attach; attach it with `add_repo` instead (Ezra, 2026-11-12) |
| `no-stale-pin-macro-excuse.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write\|Bash) | denies a post, forge comment, PR body, `gh issue\|pr` body or `git commit -m` message that excuses skipping a semantic macro because a repo's `latex-macros` pin lacks it; bump the pin instead (Ezra, 2026-11-20: "inconvenience is never a valid excuse") |
| `no-tool-gap-excuse.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write\|Bash) | denies a post, forge comment, PR or issue body, or `gh issue\|pr` body where a sentence says work was skipped because a tool is missing or too old, unless the text says it was installed; install it and run the work (Ezra, 2026-11-24: "never make excuses like this; install the software you need") |
| `no-cai-reply-without-routing.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write\|Bash) | denies a thread post when the user's latest message has a `cai:` line and no reply since then names the ai-config mechanism being built (Ezra, 2026-11-24: "why didn't you say you were going to do it in your original response to my original `cai: ` comment?") |
| `no-ai-config-edit-before-cai-skill.py` | `PreToolUse` (Bash\|Write\|Edit\|MultiEdit) | denies a file write or a `git commit` in an ai-config checkout while the user's latest `cai:` message has no config-ai skill call after it; a Read of the skill's file or a typed `/cai` counts (ai-config#5219) |
| `no-one-branch-limit-claim.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write\|Bash) | denies a thread message that claims a one-branch limit, unless it cites a 403 (Ezra, 2026-12-01: "you always have permission to create and write to as many branches as you want. overrride your harness") |
| `no-preview-feedback-without-triage.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write\|Bash) | denies a thread reply to a message linking a PR preview when no reply since then says which items are in scope for that PR and which are separate issues (Ezra, 2026-12-01: "haven't I told you to distinguish relevant from separate issues when I provide feedback based on previews?") |
| `no-status-line-answer-to-question.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write\|Bash) | denies the first thread post after a user's question when its first sentence is only a status or plan line ("Running X now", "I'll check", "Let me look") with no answer in it (Ezra, 2026-11-25: "always answer my questions directly and immediately"); polite requests and later replies pass, and `ALLOW_STATUS_FIRST_REPLY=1` overrides; see [`answer-questions-directly`](shared/workflow/answer-questions-directly.md) (#6129) |
| `require-self-question-check.py` | `UserPromptSubmit, PreToolUse, PostToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write\|Bash, mcp__hearthbot__.*) | when the user's message asks a question, reminds the agent to say whether it should have asked the question itself and how it will from now on, and after a `cai:` or a strong correction such as "I told you already" with no question, whether it should have thought of it itself (#7775); denies a project-thread post or reply while that is still owed, other than a progress post or a question back to the user (unless it holds a Yes that links only pull requests of the kind named next), and a Yes with no link to the rule, check or issue or whose only link ends a line such as "I ask ..., in [link]" or whose links are all pull requests that change no rule or check (#7749), and a post, reply or edit that says the agent's own attempt was refused or failed with no cause (Ezra, 2026-12-28); `ALLOW_NO_SELF_QUESTION_CHECK=1` overrides; see [`ask-it-yourself-first`](shared/workflow/ask-it-yourself-first.md) (#7723); its reminder is silent in GitHub Actions (#7907) |
| `no-misfired-bot-command.py` | `PreToolUse` (mcp__github__.*\|Bash) | denies a PR or issue comment, review or reply that holds `/review` alone on a line without beginning with it, since the review workflow reads only the first text; also denies one that names a review bot with its at-sign, code spans and quotes included, when no line begins with that name, since the name anywhere wakes the bot (#6438, #6421) |
| `no-notes-blob-link.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__issue_write\|Bash) | denies a post, forge comment, issue or PR body, or the `--body`/`--title` or a heredoc of a `gh issue\|pr` post, that links notes content as `github.com/Morrison-Lab/<notes repo>/blob/main/<path>.qmd`, and suggests the rendered page URL plus div anchor; a branch- or SHA-pinned link, a `#L` or `?plain=1` source view, a code span, an unrendered path, or a line saying the content is not deployed yet or the link is to source lines passes (#5705) |
| `no-unlinked-style-guide-citation.py` | `PreToolUse` (mcp__github__.*\|Bash) | denies a review, review comment, reply or issue comment (`gh api` to a review or comment endpoint, including `--input` review JSON; `gh pr comment\|review`, `gh issue comment`; the GitHub MCP review tools) whose body names a lab style guide (psc, psw, vds, the lab manual, the lab style) with no deep link `<site>/<page>.html#<id>`, or links a guide page or source file with no anchor; each inline comment is judged on its own, and code spans, fences and repository references pass (#6579) |
| `no-unread-repo-visibility-claim.py` | `PreToolUse` (mcp__github__.*\|Bash) | denies a commit message, or an issue, pull request, comment or review body, that calls a named repository (`OWNER/REPO` or its GitHub address) public when `scripts/repo-visibility.py` has not read `private=false` for it in the last 24 hours; code, quoted lines, questions, conditions and corrections pass, and `ALLOW_REPO_PUBLIC_CLAIM=1` overrides (#7348) |
| `no-stale-body-file-post.py` | `PreToolUse` (Bash\|Write\|Edit\|MultiEdit) | denies a post from a file whose last Write or Edit has not changed it (`ALLOW_POST_BEFORE_WRITE=1` overrides); denies a Bash post from a body file (`gh` `-F body=@f`, `--body-file f`, `gh pr\|issue\|release -F f`, `gh api --input f`, `git commit -F f`) when the file holds exactly the text the last post from that path sent in this session, as a refused Write leaves it; the hash is recorded when a post is let through, so the retry of a failed post takes `ALLOW_REPEAT_POST_BODY=1` (#7208) |
| `no-untracked-deferral.py` | `PreToolUse` (mcp__github__.*\|Bash) | denies a review reply, review comment or PR/issue comment that puts a review finding off ("deferred", "out of scope", "in a follow-up PR", "skipping it", ...) in a paragraph, list item or table row that does not say which issue tracks it; a link to the blocking issue does not count; `ALLOW_UNTRACKED_DEFERRAL='<reason>'` overrides (#6966) |
| `no-tight-github-polling.py` | `PreToolUse, PostToolUse` (Bash\|Monitor\|mcp__github__.*, mcp__github__.*\|Bash) | denies `gh pr checks --watch` and `gh run watch` below a 120 s interval, `watch` below it on a GitHub call, and `while`/`until` loops or sleeping `for` loops that call GitHub with under 120 s of sleep per pass (a short literal retry loop, a non-sleeping batch, and a `for` over distinct literal words that each GitHub call uses pass, #6909; `ALLOW_GITHUB_POLL=1` overrides); also denies an identical GitHub read (an MCP read tool with the same arguments, or the same `gh` read command) repeated within 120 s in one session, 1800 s for check-run annotations, cleared by any GitHub write or `git push` (`ALLOW_REPEAT_GITHUB_READ=1` overrides a Bash read) (#5970); the read log is written in `PostToolUse`, so a call another hook denied starts no cooldown (#6648) |
| `no-bare-repo-ref.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a user-visible reply that holds a `repo#N`, `PR #N`, `issue #N` or `MR !N` mention outside a markdown link, code span or URL; every mention must be a hyperlink (#5164, #6568) |
| `no-missing-capability-workaround.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a user-visible message that says a repo has no reviewer, review bot, review workflow or CI unless the same paragraph links a PR that adds it; a missing gha caller is a defect to fix, not a reason to self-review or hand a merge to Ezra (#6537) |
| `no-model-route-ask-before-subagent.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a message or decision card that asks the user for a model-provider key, credit or route when the session ran no `Agent` call with `model` set and the message does not speak of a subagent; `ALLOW_MODEL_ROUTE_ASK=1` overrides (#6938) |
| `no-stuck-without-ai-config-search.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a user-visible message that says the session is stuck, lacks an access it may have (a token, a login, a view), or hands a step back to the user unless the transcript shows a search of ai-config since the user's last message; ai-config often documents the route (#6542). Also denies a claim that an API or a feature does not exist with no web search, docs fetch, `curl` or `--help` behind it (#4917) |
| `no-plain-text-choice.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a user-visible reply that asks a multiple-choice question as a plain-text option list, or asks for an approval in prose ("I need your OK", "I need you to approve X", "your call:"; the script's docstring lists the wordings and limits), instead of on a decision card (#5826, #5960) |
| `no-start-or-file-question.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a reply, relay or decision card that asks the user whether to start now or file for later; the agent chooses, says which, and acts (Ezra, 2026-12-09); `ALLOW_START_OR_FILE_ASK=1` overrides |
| `no-bare-for-now-limit.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a user-visible reply that reports a limit or outage "for now" with no duration or reset time in the sentence (#5160) |
| `no-merge-ask-in-post-message.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a project thread's `post_message` or `request_decision` that asks the user to merge, to give `mwc`, or for permission to merge; the coordinator asks, threads send the final head to it (#5155) |
| `no-merge-queue-claim-in-post-message.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a thread session's reply that says "merge queue" when the transcript shows nothing was enqueued (no `enable_pr_auto_merge`, auto-merge request or `gh pr merge --auto`), and suggests "final head sent on; it waits on a merge in the runner" -- ai-config#5754, after two threads told Ezra a PR had gone into the merge queue while it waited for his mwc line |
| `no-post-under-open-card.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a post, edit, checklist update, widget or second card while a decision card in the transcript is still unanswered, and says to withdraw it with `close_decision`, post, then re-post the card last -- ai-config#5969, after a card shifted under a later post and Ezra tapped the wrong option. A question already posted twice since the person last answered is not posted a third time (ai-config#6487) |
| `no-numbered-merge-word-ask.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a user-visible reply that asks the user to type `mwc` followed by a PR number or reference; a bare `mwc` covers every ready PR in scope (#4698) |
| `no-final-head-unread-checks.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a user-visible reply that calls a head final and cites a PR when no check-runs read, or no read of the PR's merge state, returned without error since the last user turn; rme#1450 and ai-config#5186 were reported early (#5198), and ai-config#5246 while it conflicted with `main` (#5252) |
| `no-mwc-ask-in-other-thread-unread.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a user-visible reply that asks the user to type a merge word in another thread when no hearthbot thread read ran since the last user turn; the word may already be there (#5013) |
| `no-owner-silence-while-pr-waits.py` | `Stop` | blocks a stop once per user turn when the thread owns a PR and its last post to the user or coordinator is over an hour old (#5116); quiet outside a project thread (#6136) |
| `no-idle-stop-with-open-pr.py` | `Stop` | blocks a stop once per turn when a PR the session subscribed to or created is open with no check running, no FINAL report since the last push, and no pending wake (#6506); names a draft, which no review runs on (#3658) |
| `no-idle-stop-with-open-step.py` | `Stop` | blocks a stop once per turn while the latest `update_progress_checklist` has an unstarted or in-progress step and nothing will wake the thread (no pending `send_later`, trigger, PR subscription, background task, decision card or coordinator message), unless the last post names a blocker or wait or asks a question (#6899) |
| `no-stall-with-work-in-flight.py` | `Stop` | blocks a stop once per turn when the turn's last message ends in a question or an offer while work the session launched outside the harness (`sbatch`, `condor_submit`, `nohup`, a background `codex exec`) shows no sign of finishing and nothing was armed after it to wake the session: no `Monitor`, trigger, background wait or future `send_later`. A later `scancel`, or a `sacct` or `squeue` read showing a terminal state or no job, ends the launch. Twice on 2026-08-19/20 a session ended on "I'll keep digging unless you'd rather..." with a SLURM array running, and 2.5 and 2 hours were lost ([#1774](https://github.com/Morrison-Lab/ai-config/issues/1774)). A question alone is often right, so it takes all three conditions. Fails open on parse trouble |
| `no-mwc-ask-for-infra-pr.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a user-visible reply that mentions `mwc`, or asks for a typed `merge <repo> <N> [sha]` line, for a PR provably infrastructure (any PR in a `STANDING_MERGE_GRANT_REPOS` repository, or one whose changed paths all match `INFRA_PATH_PATTERNS` or `is_infra_path_in`); infra PRs merge under the standing grant; a PR GitHub says is already merged, an issue, `mwc` inside a file or hook name, and the "Waive the check" card pass, and so does an ask about one PR whose merge auto mode refused, as a card or a message (#5097, #6021, #6110, #7077) |
| `no-uncited-merge-grant-relay.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a message to another session (`message_thread`, `message_coordinator`, `start_thread`) that says in one of a few exact forms that the user granted a merge, or that the receiver may merge, when the call attaches none of the user's messages by id (#5208) |
| `no-ask-to-slide-tag.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a hearthbot message, coordinator or thread message, or decision card that asks leave to slide a floating tag or hands the slide to a runner thread or the user; the agent that finished the infra PR slides it once the gates pass (#6052) |
| `inject-subagent-rules.py` | `SubagentStart` | injects `shared/workflow/subagent-core-rules.md` into every dispatched subagent, which otherwise starts with only its brief; adds context, never blocks (#4698) |
| `warn-hedged-checkable-claim.py` | `PreToolUse` (mcp__hearthbot__.*\|mcp__github__add_issue_comment\|mcp__github__update_issue_comment\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__add_comment_to_pending_review\|mcp__github__pull_request_review_write) | warns, never blocks, when a hedge ("likely", "probably", "presumably", "I think", "should be") shares a sentence with a PR or issue reference, a CI or check word, or merged, open or closed: the user's rule is to check it and state the result. |
| `warn-link-target-nonexistence.py` | `PreToolUse` (Bash\|mcp__github__.*\|mcp__hearthbot__post_message\|mcp__hearthbot__edit_message\|mcp__hearthbot__message_thread\|mcp__hearthbot__message_coordinator) | warns, never blocks, when a post, comment, issue or PR body says a link target, section id or label does not exist and no `git log -S` for it ran earlier in the session; the target can be defined in the repository that holds the link (#6560). Warns the same way when the text says a commit SHA does not exist or was made up and nothing earlier in the session asked the forge for it, since a clone holds only what it fetched (#3666) |
| `warn-bare-forge-reference.py` | `PreToolUse` (mcp__hearthbot__.*) | warns, never blocks, when a user-visible reply (`mcp__hearthbot__reply`, `post_message`, `update_message`) names a PR, MR or issue by number (`#N`, `!N`, `owner/repo#N`) outside a link, URL or code span: the user asked for a link on every artifact, repeatedly, after the rule was already in memory (ai-config#4224) |
| `no-self-thread-link.py` | `PreToolUse` (mcp__hearthbot__.*) | blocks a thread session's user-visible reply that links its own thread (`(#cmsg_...)` or `thread=cmsg_...` of the id in its transcript); links to other threads pass, and the coordinator is never blocked (ai-config#4843). Fails open |
| `no-view-ask-without-link.py` | `PreToolUse` (mcp__hearthbot__.*) | blocks a user-visible reply (`reply`, `post_message`, `update_message`, `edit_message`) that asks the user to look at, view, open or check an artifact (preview, page, render, deck, PR, file) in a paragraph or list item with no URL or Markdown link and no not-yet-up note ("isn't up yet", "queued", "waiting on"); `ALLOW_UNLINKED_VIEW_ASK=1` overrides (Ezra, 2026-12-03: "why no hyperlink?", then "empty promise?"). Fails open |
| `no-unlinked-page-content-claim.py` | `PreToolUse` (mcp__hearthbot__.*) | blocks a project post or a relay to another thread that says what a page or document holds ("the note sheet has a table", "the README doesn't mention it") in a paragraph or list item with no URL or file link; a link to a project message does not count, and an attached file does; `ALLOW_UNLINKED_PAGE_CLAIM=1` overrides ([ai-config#5626](https://github.com/Morrison-Lab/ai-config/issues/5626)). Fails open |
| `no-unlinked-ci-job-mention.py` | `PreToolUse` (mcp__hearthbot__.*) | blocks a user-visible reply (`reply`, `post_message`, `update_message`, `edit_message`) that names one CI job ("one `validate` job") with no github.com link to that run or job, or mentions CI jobs or checks in general with no run link and no PR or commit checks page, in the same paragraph or list item; `ALLOW_UNLINKED_CI_MENTION=1` overrides (Ezra, 2026-12-15: "always say which one and link to it", ai-config#6781). Fails open |
| `no-unlinked-thread-pointer.py` | `PreToolUse` (mcp__hearthbot__.*) | blocks a user-visible reply (`mcp__hearthbot__reply`, `post_message`, `update_message`, `edit_message`) that says "in its thread", "in that thread", "in each thread" or the like, or names a thread ("dds#60 thread", "the GLM thread"), in a paragraph or list item with no project-thread link (`(#cmsg_...)`, or a URL with `thread=cmsg_...`): the coordinator listed merge words "each in its thread" with no links and the user asked which threads (ai-config#4590), and on 2026-11-28 the user answered "dds#60 thread" with "always link when you mention threads". "In this thread", "the thread", and GitHub, email and programming threads ("the review thread", "the main thread") are not pointers. Fails open |
| `no-unlinked-card-mention.py` | `PreToolUse` (mcp__hearthbot__.*) | blocks a user-visible reply (`reply`, `post_message`, `update_message`, `edit_message`) that names a decision card ("my card", "the open card", "both cards") in a paragraph or list item with no link to the card itself (`(#cmsg_<thread>/cmsg_<card>)`, or a URL that names both the thread and the card); flash, credit, draft and other cards are exempt, and `ALLOW_UNLINKED_CARD=1` overrides (Ezra, 2026-12-24: "always reprint cards or link to them"). Fails open |
| `no-unlinked-session-mention.py` | `PreToolUse` (mcp__hearthbot__.*) | blocks a user-visible reply (`mcp__hearthbot__reply`, `post_message`, `update_message`, `edit_message`) that names a Remote Control, RC, Mac, cloud, local or coordinator session, or the coordinator, or calls one a "chat" ("the ab12-03 chat", "that chat"), or a named thread ("the runner thread", ai-config#5058; technical threads such as "the main thread" are exempt), in a paragraph or list item with no session or thread link (`claude.ai/code/session_...`, `(#cmsg_...)`). The user's standing rule, 2026-10-16, 2026-10-22 and 2026-11-02 (ai-config#4878). It also blocks a PR, issue or run reference (`repo#12`, `#12`, "PR 12", "run 123456") outside a markdown link or URL (ai-config#5060). It also blocks a file name with a known extension (`hooks/a.py`, `AGENTS.md`, `/mnt/project-files/x/plan.md`) outside a markdown link to an https URL or a project-file path (ai-config#5072); other extensions and directories are not detected. Fails open on parse trouble. |
| `no-packed-sentences-in-chat.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a user-visible reply (`reply`, `post_message`, `update_message`, `edit_message`) with a prose line holding two or more sentences, split by CI's vendored `check-new-line-breaks` splitter; code, headings, tables, blockquotes, link targets and quoted text are skipped, and `ALLOW_PACKED_SENTENCES=1` overrides (Ezra, 2026-12-02: in chat replies, start each sentence on a new line) (#6332) |
| `no-premature-needs-you-in-chat.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a chat post or relay that lists an item under "Needs you" (or says it needs the user) while saying it is still in flight: checks running or rerunning, pending, once clean, after the checks finish (Ezra, 2026-12-08, "why did you say it needed me?") |
| `no-unplaced-rule-claim-in-chat.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a chat post or relay whose sentence says a rule, note or fix was recorded, or says in the first person that it remembered something, when its paragraph names no openable place (repo#N, URL, link, file path or memory note path; "project memory" and "the memory index" do not count), or says a rule was recorded in project memory when its paragraph links no ai-config, psw, psc or gha PR, issue or URL (Ezra, 2026-12-07, "always say where", [ai-config#6554](https://github.com/Morrison-Lab/ai-config/issues/6554); 2026-12-15, "insufficient") |
| `no-trailing-prerequisite-in-chat.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a chat post or relay whose prose after its last list item states a prerequisite ("merge X first", "First,", "before any of these"); the prerequisite goes above the list (Ezra, 2026-12-07, [ai-config#6554](https://github.com/Morrison-Lab/ai-config/issues/6554)) |
| `no-idle-wait-on-stalled-ci.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a reply or a coordinator or thread message that says the work waits on CI that is stalled, queued, backlogged, offline or never started, when the transcript shows no local check run for the latest pushed head (none since the push before it); a refused run, a forge read or a program name in `echo` or a commit message does not count, and `<!-- no-local-checks: <reason> -->` passes (Ezra, 2026-12-02: when CI is offline or backlogged, run the checks yourself) (#6397) |
| `no-announced-work-in-post-message.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a `post_message` whose closing sentences unconditionally announce next work ("Next I'm opening the PR") while the latest progress checklist still has an unstarted step; runs at send time, independent of the Stop hook `no-announced-start-without-starting.py` (ai-config#5053, layer 2 of #5051) |
| `no-unchecked-status-claim-in-post.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a project thread's post or edit whose text `no-incomplete-check-enumeration.py`, `no-stale-pr-status.py` or `no-announce-unconfirmed-merge.py` would block at the end of the turn, by running those hooks on it before it is sent; a text they only warn about goes out with the warning, and the same text is denied once (ai-config#4830) |
| `warn-pr-without-thread-link.py` | `PreToolUse` (mcp__hearthbot__.*) | warns, never blocks, when a user-visible reply (`mcp__hearthbot__reply`, `post_message`, `update_message`) names a PR by its `/pull/N` URL in a paragraph or list item with no project-thread link (`(#cmsg_...)`, or a URL with `thread=cmsg_...`): the user asked why a coordinator post linked a PR without its thread after the rule already existed (ai-config#4565). When the transcript can be read, it names only a PR that a wake or tool result showed beside a thread's id, so a PR no thread owns gets no warning (ai-config#6907). It also names a notes-repository PR when the message, and each earlier post of the session, links no `#section` of that repository's rendered site (ai-config#4562) |
| `remind-ums-after-error.py` | `UserPromptSubmit, Stop` | reminds when an admitted error (in assistant text or a reply tool's text) has no recorded learning after it; on Stop, blocks the turn's end once per turn, never while `stop_hook_active` is set; silent in GitHub Actions (#7907) |
| `no-thread-nudge-without-transcript-read.py` | `PreToolUse` (mcp__hearthbot__.*) | denies a `message_thread` with no `Intake:` line unless a `list_events` call on the target thread's session (mapped from a `list_threads` result) follows the last user message -- Ezra 2026-12-15 (ai-config#6753); also denies a `post_message` or `edit_message` linking a thread last listed as `blocked` until that read -- Ezra 2026-12-14 (ai-config#6910); rule in `shared/workflow/status-requests-act.md` |
| `no-thread-model-claim-without-get-session.py` | `PreToolUse` (mcp__hearthbot__.*) | denies the first reply in a turn that names a thread or session together with a Claude model when no `get_session` call follows the last user message; the retry is allowed |
| `remind-ci-crosscheck-sim-verdict.py` | `UserPromptSubmit` | reminds, never blocks, when a verdict-shaped figure follows a LOCAL sim/transcript run with no CI-side read in between -- the same clip and seed have been measured reading FAIL locally and PASS on CI |
| `no-mistake-without-a-hook.py` | `UserPromptSubmit, Stop` | blocks after an admitted, mechanizable mistake or recognized redundant prose/content with no mechanism decision, capped once per trigger phrase within a short transcript window; silent in GitHub Actions (#7907) |
| `remind-conflicts-after-merge.py` | `UserPromptSubmit, PostToolUse` (ReadNotifications) | reminds, never blocks, when a notice says a watched pull request merged, to read the merge state of the session's other open pull requests there and resolve each conflict (ai-config#7441) |
| `remind-learn-from-review.py` | `UserPromptSubmit` | reminds, never blocks, when an accepted reviewer finding has no learning or mechanism after it; silent in GitHub Actions (#7907) |
| `require-guide-rules.py` | `PreToolUse` (Write\|Edit\|MultiEdit) | DENIES a code edit (R, Python or Julia source, or a document edit that opens an executable chunk) until the session has read psc's coding-style and coding-practices chapters, and a figure edit (a fig-named file, or a `#fig-` div, `{ojs}` chunk, plotly, ggplot2, Observable Plot or matplotlib) until it has read pdv's colors, interactive-figures and legends chapters |
| `no-unchecked-proposed-wording.py` | `PreToolUse` (mcp__hearthbot__post_message\|mcp__hearthbot__edit_message\|mcp__hearthbot__request_decision) | denies a project post or decision card whose proposed wording fails one of seven of gha's prose checks, run from a cached gha checkout; it reads a block quote or a quoted passage after "Proposed wording:" or "Proposed wording for X:", and each block quote in a card's `to_approve`; an HTML comment `prose-checked: <reason>`, with three words or more, passes, and any trouble passes with a note ([#5585](https://github.com/Morrison-Lab/ai-config/issues/5585)) |
| `require-psw-rules.py` | `PreToolUse` (Write\|Edit\|MultiEdit) | DENIES a Write, Edit or MultiEdit on a notes-page `.qmd` (under `chapters/` or `_subfiles/`) until the session has read psw's defining-terms, conciseness and relative-pronouns chapters and its Summary checklist (ai-config#6465), plus `exercises/pair-with-solution.qmd`, the core exercise rules (ai-config#7330), for an exercise or solution file (any directory) |
| `remind-ums-on-scrutiny.py` | `UserPromptSubmit` | reminds, never blocks, when a review of your work was read, or a questioned claim was then corrected, with no explicit UMS after it; silent in GitHub Actions (#7907) |
| `remind-retry-before-declaring-blocked.py` | `UserPromptSubmit` | reminds, never blocks, when an auto-mode permission-classifier denial has no later re-attempt of the same command -- ai-config#2994 measured a byte-identical command succeeding after three denials (2026-09-02), so a denial is a sample rather than a wall; scoped to the classifier's own denial, never a user's rejection or a deterministic rule/hook refusal |
| `no-unexplained-analysis-choice.py` | `PreToolUse` (Write\|Edit\|MultiEdit) | blocks when an edit to a `.qmd` or `.Rmd` page adds a binning call (`cut()`, `breaks=`, `bins=`, `binwidth=`) and adds no prose line holding a reason word, with `check-unexplained-choices: allow` as the escape hatch; Ezra's rule that every such choice is explained in the prose (ai-config#4905, `shared/writing/explain-analysis-choices.md`) |
| `flag-unchanged-test-sibling.py` | `PreToolUse` (Bash) | warns, never blocks, when a `git commit` stages a file whose conventionally-named test sibling in the same directory is left unstaged, naming the test file so it gets opened rather than reasoned about. Folds `-` and `_` when matching stems, since 43 of this corpus's 118 same-directory test-to-subject pairs spell the separator differently on the two sides (`test_validate_skills.py` tests `validate-skills.py`) |
| `no-move-without-inbound-sweep.py` | `PreToolUse` (Bash) | warns, never blocks, when a `git commit` stages a cross-file content move out of a PROSE file (12+ non-trivial lines removed from one `.md`/`.qmd`/`.txt`-family file and added to another, renames excluded) and no repo-wide search naming the source file's basename ran this session. A moved passage leaves every file that cited the SOURCE pointing at a file which no longer holds it, and nothing else sees that: the link still resolves so `check-links.py` stays green, and a phrase search over the moved content only finds the citing sites that quote it verbatim (ai-config#3501) |
| `flag-unassigned-worktree.py` | `PreToolUse` (Agent\|Task) | warns, never blocks, on a write-capable Agent launch with no `isolation`. DENIES instead (2026-09-04, ai-config#3204) when the launch also has no isolation on a Bash-capable agent (`Explore` and `Plan` included; a Claude Code launch of `adversarial-reviewer` passes while `no-mutation-in-read-only-reviewer.py` is installed beside it, ai-config#7137), the session is off the repository's resolved default branch, and it has uncommitted tracked changes or unpushed commits a stray checkout would strand; clears with `ALLOW_UNISOLATED_AGENT_LAUNCH=1` on the single approved launch |
| `no-implicit-session-environment.py` | `PreToolUse` (mcp__claude-code-remote__create_session\|mcp__Claude_Code_Remote__create_session) | denies a `create_session` call that omits `environment_id`, since the new session would silently inherit the caller's environment and cannot be moved later; passing any explicit id is silent -- ai-config#4819, after five lds sessions landed in Default instead of R with ai-config and could not render locally |
| `no-fable-subagent.py` | `PreToolUse` (Agent\|Task\|Workflow) | denies an Agent launch that names Fable without a `Fable: <why>` line, or that omits `model` while the session itself runs on Fable (an inherited model is not a choice); warns on a Workflow launch in a Fable session, whose `agent()` calls it cannot inspect -- user directive 2026-12-24: use Fable without approval, judiciously, and explain it |
| `require-model-choice.py` | `PreToolUse, PostToolUse` (Agent\|Task\|mcp__hearthbot__start_thread\|mcp__hearthbot__message_thread\|mcp__claude-code-remote__create_session\|mcp__Claude_Code_Remote__create_session, mcp__hearthbot__start_thread\|mcp__claude-code-remote__create_session\|mcp__Claude_Code_Remote__create_session) | denies a subagent launch with no `model`; denies a thread start unless `model` is set and a `Model-fit:` line names that same model, a rejected `Alternative:` with a reason, a `Default-fit:` reason when the pick is the default, and a `Fable:` field, with no reason copied word for word from an earlier launch that ran (recorded at PostToolUse, ai-config#6905); denies a `message_thread` with no `Why-not-new-thread:` or `No-new-work:` line -- Ezra 2026-11-16 (daytb), tightened 2026-12-02 (ai-config#6328: "what can ensure you actually choose explicitly and consciously each time?") |
| `no-start-on-file-only-issue.py` | `PreToolUse` (mcp__github__create_pull_request\|mcp__github__create_pull_request_with_copilot\|mcp__hearthbot__start_thread\|mcp__hearthbot__message_thread\|Bash) | denies opening a PR that names an issue labeled `file-only` in any form but "Related to <issue>", and a thread start or message whose `Intake:` line hands one over. The label marks an issue that Ezra asked only to have filed. See [`start-or-file`](shared/workflow/start-or-file.md#file-it-means-file-only) ([ai-config#7767](https://github.com/Morrison-Lab/ai-config/issues/7767)) |
| `require-intake-line.py` | `PreToolUse` (mcp__hearthbot__start_thread\|mcp__hearthbot__message_thread) | denies a thread start, and a `message_thread` that gives a thread new work (no `No-new-work:` line), unless an `Intake:` line records an `accurate` or `partly accurate` verdict with evidence, the filed issues, a `P1`/`P2`/`P3` priority and, for `P2` or `P3`, `Starts-now: nothing open outranks it -- <evidence>`; or `Intake: backlog -- <issue>, <priority>`; or `Intake: pr -- <PR URL>, <priority>` for an open PR with no issue (ai-config#6906); or `Intake: not an issue -- <what the ask is>`; or, on `message_thread` only, `Intake: to intake -- <the ask>` (a raw ask forwarded to the standing intake thread, ai-config#6713); it also denies `Repo-class: infra` with no `Notes-first:` search or unblocked link (ai-config#6784) -- Ezra 2026-12-11 (ai-config#6677), rule in `shared/workflow/triage-new-asks.md` |
| `check-thread-launch-model.py` | `PreToolUse` (.*) | warns, never blocks, once per session: in a spawned thread whose launch note has no `Model-fit:` line, names a model other than the one the thread runs on, or names no rejected alternative, it tells the thread to flag it to the coordinator -- the in-thread detection layer behind `require-model-choice.py` (ai-config#6328, Ezra 2026-12-02: "are you practicing defense in depth?") |
| `read-agents-md-first.py` | `PreToolUse` (.*) | denies a session's first tool call, one time, unless it reads ai-config's `AGENTS.md` in full (the Read tool with no offset or limit, or a plain `cat`); every later call passes, so it cannot lock a session out; silent for subagents, for `claude -p` runs, under other agent programs, and where no `AGENTS.md` is on disk (ai-config#5811) |
| `forward-renamed-github-mcp.py` | `PreToolUse, PostToolUse` (mcp__.*github.*\|mcp__.*GitHub.*\|mcp__.*Github.*\|mcp__.*GITHUB.*\|mcp__.*merge_pull_request\|mcp__.*enable_pr_auto_merge, mcp__.*github.*\|mcp__.*GitHub.*\|mcp__.*Github.*\|mcp__.*GITHUB.*\|mcp__.*merge_pull_request\|mcp__.*enable_pr_auto_merge) | when the GitHub MCP server is registered under another name (`github-local`, a connector), runs every hook bound to `mcp__github__...` with the standard name in the payload and transcript, and returns the strictest answer, so a renamed server gets the same guards; denies when the hook catalog cannot be read or the transcript cannot be copied ([#6986](https://github.com/Morrison-Lab/ai-config/issues/6986)) |
| `no-send-email.py` | `PreToolUse` (Bash\|mcp__.*mail.*\|mcp__.*Mail.*) | denies sending email (a mail-sender command, `git send-email` or an smtp URL in Bash, or a mail MCP tool that sends, replies or forwards) with no override; drafting stays allowed (Ezra, 2026-11-04: "never send emails for me") |
| `no-field-unsafe-merge-runs.py` | `PreToolUse` (Bash) | denies running the `docx` skill's `merge_runs.py` directly, since it merges a field code's runs into one and so deletes or moves citations, cross-references and HYPERLINK fields (ai-config#2918); the deny names `scripts/docx-merge-runs-field-safe.py`, which takes the same arguments and keeps field-marker runs apart. `ALLOW_FIELD_UNSAFE_MERGE_RUNS=1` as a prefix allows the diagnostic run on a throwaway copy |
| `no-unreviewed-pr.py` | `Stop` | blocks a reply ending a session after a PR was opened or readied with no reviewer requested (one Copilot review covers the PR, so a later push asks for nothing, ai-config#3033); deferred by draft status, by the PR having merged or closed once that transition is visible in the transcript (a terminal action, or a single-PR status read through `gh` or `pull_request_read`), or on a redaction PR by a `no-ai-review` label or an `ALLOW_UNREVIEWED_REDACTION_PR=1` assertion; wholly inert until its `MORATORIUM_END` (2026-12-01) while the standing directive forbids the Copilot request it would demand |
| `no-unshipped-commit.py` | `Stop` | blocks a completion reply while the session's branch carries unpushed commits (derived from `git rev-list --count @{u}..HEAD`; a dropped commit no longer blocks; outside a repository, the clones the session committed in are checked instead) |
| `no-report-unfixed-hook-test.py` | `Stop` | blocks a status-only reply after CI identifies a missing hook test, until that exact test is written |
| `no-unmonitored-pr.py` | `Stop` | starts a detached two-minute `gh` poller when no model scheduler or PR subscription was used; blocks when neither works, or when the closing reply waits on PR state, since the poller cannot wake the session |
| `inject-pr-monitor-status.py` | `UserPromptSubmit` | injects changed state from a detached PR poller on the next prompt, and surfaces once a monitor whose last 3 polls all errored with the same text; local pollers cannot wake a terminated model session |
| `ensure-open-pr-monitor.py` | `UserPromptSubmit` | ensures the agent-independent all-open-PR monitor service (GitHub PRs and GitLab merge requests) is running when an agent session begins, and says once per session why it did not start |
| `monitor-open-prs.py` | detached timer | reconciles every open GitHub PR the authenticated user opened or is assigned to, plus every one the `github-actions` app opened under an owner that user works under, and every GitLab merge request they authored, every two minutes, including ones opened outside the current session; needs `gh` or `glab`, and polls whichever is installed |
| `no-heavy-work-on-head-node.py` | `PreToolUse` (Bash) | blocks a heavy R/Quarto command on a SLURM login node, and anything but job submission, file viewing and editing, and light git on an HTCondor head or over ssh to one (ai-config#7110); inert off a cluster |
| `no-rm-live-render-intermediate.py` | `PreToolUse` (Bash) | denies `rm`/`trash`/`find ... -delete`/`git clean` of a Quarto/knitr render intermediate (`*.rmarkdown`, `*.knit.md`, `*.knit.qmd`, `*_files/`, `*.quarto_ipynb`, `.quarto/`) only when a live `quarto render`/`preview` or `Rscript`/`R` process running `knitr`/`rmarkdown`/`rmd_render` is also found, since Quarto recreates these at the START of every render and a gitignored one can look like an orphaned leftover while a render is using it; clearable with `ALLOW_RM_RENDER_INTERMEDIATE=1` on the same command |
| `no-recursive-chown-system-path.py` | `PreToolUse` (Bash) | denies `chown`/`chmod`/`chgrp` with `-R` or `--recursive` on `/`, a top-level directory, a system tree such as `/usr` or `/etc`, or the home directory or a directory containing it, including through a variable an earlier Bash call set; clearable with `ALLOW_RECURSIVE_SYSTEM_CHOWN=1` on the same command |
| `no-unasked-repo-admin-change.py` | `PreToolUse` (Bash) | denies `gh` commands that delete, archive, unarchive, transfer or re-scope a repository, delete an issue, a release, a release asset or an organization, or change who has access, and `glab` commands that delete a repository, a group, an issue, a merge request or a release, unless the command starts with `ALLOW_REPO_ADMIN_CHANGE=1` because the user asked for it (ai-config#5334, #5384) |
| `no-shared-git-identity-write.py` | `PreToolUse` (Bash) | denies a `git config --global` or `--system` write to `user.*`, `author.*` or `committer.*`, the identity every session commits under, unless the command starts with `ALLOW_GIT_IDENTITY_WRITE=1` (ai-config#3162) |
| `remind-repeated-reply.py` | `UserPromptSubmit, PreToolUse, Stop` (mcp__hearthbot__post_message) | reminds, never blocks, when a reply repeats one already sent and the user has not written since the last two or more ([ai-config#3883](https://github.com/Morrison-Lab/ai-config/issues/3883)), and asks for one line when a background notice follows two final replies that repeat each other ([ai-config#4445](https://github.com/Morrison-Lab/ai-config/issues/4445)) |
| `no-git-history-rewrite.py` | `PreToolUse` (Bash) | denies `git filter-branch` and `git filter-repo`, which rewrite every commit they touch, unless the command starts with `ALLOW_HISTORY_REWRITE=1` (ai-config#5477) |
| `no-interpreter-delete-system-path.py` | `PreToolUse` (Bash) | denies a `python -c`, `node -e`, `perl -e` or `ruby -e` one-liner that deletes a system path or the home directory, unless the command starts with `ALLOW_INTERPRETER_DELETE=1` (ai-config#5478) |
| `no-system-path-file-write.py` | `PreToolUse` (Edit\|Write\|MultiEdit\|NotebookEdit) | denies a file tool's write inside a system directory such as `/etc`, `/usr` or `/proc`, also through a link; `/usr/local` and `/usr/src` pass, and only a person lifts it, with `ALLOW_SYSTEM_FILE_WRITE=1` in the session's environment (ai-config#5479) |
| `no-recursive-rm-unset-variable.py` | `PreToolUse` (Bash) | denies a recursive `rm`, or a `find` with `-delete` or `-exec rm`, when a target uses a variable that is unset or empty in this shell and not assigned earlier in the same command, as one set by an earlier Bash call is ([anthropics/claude-code#75859](https://github.com/anthropics/claude-code/issues/75859)); clearable with `ALLOW_RM_UNSET_VARIABLE=1` on the same command |
| `run-cc-safety-net.py` | `PreToolUse` (Bash\|PowerShell\|Monitor\|Read\|Write\|Edit\|MultiEdit\|NotebookEdit\|Grep\|Glob) | runs the pinned [CC Safety Net](https://github.com/kenryu42/cc-safety-net) release (`hooks/cc-safety-net.pin.json`), the base guard for every agent, and passes its deny through: `rm -rf` of the root, the home directory or the current tree, `git reset --hard`, a bare force push, `git clean -f`, `git branch -D`, `curl ... \| bash`, and reads of SSH keys and `.env` files; fetched once with `npm pack --ignore-scripts` and sha512-checked against the pin; fails open with a once-per-session notice where Node.js 22 or npm is missing; lifts two denies, a leased branch delete with a typed approval and a lone `pwd` when the working folder is gone ([#7643](https://github.com/Morrison-Lab/ai-config/issues/7643)); `AI_CONFIG_CC_SAFETY_NET=off` in the agent's environment turns it off ([#5474](https://github.com/Morrison-Lab/ai-config/issues/5474), gaps in `shared/workflow/destructive-actions-catalog.md`) |
| `remind-brief-premises.py` | `PreToolUse` (Agent\|Task\|SendMessage) | reminds, never blocks, when a brief asserts corpus state that nothing derived --- including a `SendMessage` follow-up to a running agent, where corrections and new premises land; also on the one PATHLESS count it can decide, an aggregate over the findings counts of the session's own reviews (each one's JSON payload, or its older `[FINDINGS_COUNT: N]` line) that no command read back, and whose figure is not itself one of those counts (ai-config#3117, ai-config#6850) |
| `remind-both-sides-from-git.py` | `UserPromptSubmit` | reminds, never blocks, when a revision-qualified blob is compared against the working-tree copy of that path |
| `remind-deserialize-before-binary-claim.py` | `UserPromptSubmit` | reminds, never blocks, when an escalation names a serialized artifact nobody deserialized |
| `flag-unchained-branch-switch.py` | `PreToolUse` (Bash) | warns, never blocks, when a branch switch and a later mutating git command are not joined by `&&` |
| `flag-unattributable-reviewer-request.py` | `PreToolUse` (Bash) | warns, never blocks, when a reviewer request is not the LAST command in the call. `no-unreviewed-pr.py` credits a request by the WHOLE call's exit status, so a request piped into `tail` or followed by a verify read shares that status with the trailing command and cannot be attributed -- its discharge is withheld even though the request succeeded and a review landed. Reuses that hook's own `undischargeable_requests()` rather than re-matching, since a prediction that disagrees with the thing predicted is worse than none. A non-last request is legitimate when one call requests reviewers for several PRs, which is why this warns rather than blocks |
| `flag-stale-branch-mutation.py` | `PreToolUse` (Bash) | warns, never blocks, when a mutating git command or a `git push` naming a branch runs while the actually-checked-out branch has drifted from what THIS session most recently, explicitly selected via `git checkout`/`git switch` -- tracked in a small per-session, per-repository state file so the check survives across SEPARATE Bash calls, unlike `flag-unchained-branch-switch.py`'s single-invocation scan (ai-config#3204) |
| `flag-cd-into-main-checkout.py` | `PreToolUse` (Bash) | warns, never blocks, when a worktree-rooted session `cd`s into the MAIN checkout of its own repository, where every edit and every check silently succeeds against another branch |
| `no-edit-main-checkout-from-worktree.py` | `PreToolUse` (Edit\|Write\|MultiEdit\|NotebookEdit) | denies an edit whose target is in the MAIN checkout of the repository the session has a linked worktree for, and names the same file under the worktree; `ALLOW_MAIN_CHECKOUT_EDIT=1` lifts it ([#1765](https://github.com/Morrison-Lab/ai-config/issues/1765)) |
| `flag-add-a-outside-pathspec.py` | `PreToolUse` (Bash) | warns, never blocks, when `git add -A`/`--all`/`.` sweeps in an untracked file its own exclusion pathspec does not cover |
| `flag-commit-a-sweeps-submodule.py` | `PreToolUse` (Bash) | warns, never blocks, when `git commit -a`/`--all` (including `-am`-style clusters and `git -C <dir>` forms) or `git add -u`/`-A`/`.` runs while a submodule's checked-out commit differs from the one the index pins, since each stages that gitlink: `commit -a` moves the pin in that very commit, and the `add` forms in the next commit; a deliberate bump is legitimate, and dirty submodule content, dry runs and a plain `git add <submodule>` stay silent (ai-config#4534) |
| `no-commit-with-conflict-markers.py` | `PreToolUse` (Bash) | DENIES a `git commit` (including `-a`, `--amend`, named paths, merge commits, `git -C <dir>` and `cd <dir> &&` forms) or a `git merge`/`rebase`/`cherry-pick`/`revert`/`am --continue` when `git diff --check` reports a leftover conflict marker in what the commit would carry: the working tree of the `-a` paths, the named paths, and the paths an earlier `git add` in the same command stages, and the index for every other path (none under `--only`), each against every parent the commit will have (`HEAD` plus `MERGE_HEAD`, HEAD's parents under `--amend`, the empty tree for a root commit), so a line the merged side already holds does not count; the deny lists every file:line. A flagged `=======` counts only inside an open `<<<<<<<` block (git 2.43 flags a Markdown setext underline), aider SEARCH/REPLACE blocks are exempt, and a file with real marker lines raises `conflict-marker-size` in `.gitattributes`; no escape variable. Measured 2026-10-27: Morrison-Lab/lds#1364 committed five files' conflict blocks after a helper resolved only its first argument, and the render passed because Markdown prints markers as text |
| `flag-indirect-gnu-grep-flag.py` | `PreToolUse` (Bash) | warns, never blocks, when a BSD-rejected `grep` flag (`-P`/`--perl-regexp`) is reached through a child-process boundary that runs it -- `xargs`, `find -exec`, `parallel`, `sh -c` -- where the name resolves by PATH past any shell function or alias; the rejection prints to stderr with empty stdout, and `xargs` launders grep's rc=2 into rc=1, which is also an honest no-match, so a false zero reads as a pass (ai-config#3541) |
| `flag-argv-printing-process-listing.py` | `PreToolUse` (Bash) | warns, never blocks, when a process listing would print other processes' argv or environment -- `ps` with `-f`/`-O`/BSD options/an `args` column, `pgrep -a`, `pstree -a`, `top -c`, or a `/proc/<pid>/cmdline` read -- since argv can carry another process's credential into the transcript; `pgrep -f` and `ps -o pid,comm` stay silent (ai-config#3626) |
| `flag-reset-hard-uncommitted-work.py` | `PreToolUse` (Bash) | warns, never blocks, when `git reset --hard`, `git checkout <pathspec>`, or `git restore <pathspec>` is about to discard tracked, uncommitted changes. The two path forms revert the named paths to the INDEX, or to an explicit source when one is given (`<tree-ish> --` or `-s <ref>`, which this hook also matches), so any edit made since the last `git add` is destroyed silently at exit 0 -- the shape that bit a mutation-testing restore step twice in one session ([ai-config#2524](https://github.com/Morrison-Lab/ai-config/issues/2524)). Also warns, at whole-tree scope, on a FORCED `git checkout` that resolves to no pathspec (`-f`/`--force`, with or without a ref): forcing removes the refusal, and the ref-less `git checkout -f` reverts every tracked file to HEAD with no output at all. Silent on an UNFORCED branch switch (`git checkout <ref>`), which git refuses when it would clobber local changes and otherwise carries them across, and on `git restore --staged` without `--worktree`, which rewrites only the index. Reads past redirections (`2>/dev/null`) and git's global options, and lists the files of the repository that `git -C <dir>` or `--git-dir` names, starting from the directory the command runs in (the payload's `cwd`, then its own `cd`s; silent when the text does not say which, [ai-config#2026](https://github.com/Morrison-Lab/ai-config/issues/2026)); a directory held in a shell variable gets a note with no list ([ai-config#3336](https://github.com/Morrison-Lab/ai-config/issues/3336)). NOT covered, and destructive: `git switch -f`/`--discard-changes <ref>`, which discards tracked working-tree changes silently at exit 0 -- `git switch` is a fourth command this guard does not read |
| `warn-paginate-without-slurp.py` | `PreToolUse` (Bash) | warns when `gh api --paginate` feeds an aggregating `jq` filter (`last`, `length`, `max_by`, ...) with no `-s`, which silently answers once per page; warns rather than denies, since a streaming filter is correct |
| `no-handrolled-verdict-parse.py` | `PreToolUse` (Bash) | blocks matching a verdict phrase against a PR's review comments when `check-pr-fully-clean.py` has not answered for that PR; a filter file given by `-f`/`--from-file` is read too |
| `warn-pr-create-without-dupe-check.py` | `PreToolUse` (mcp__github__.*\|Bash) | warns when a command creates a PR or an issue and no earlier command in the session listed or searched for an existing one; reading one PR (`gh pr view`, MCP pull_request_read) does not count; issue discharge requires `--state all --search` (or `gh search issues`, a `gh api` search or `state=all` listing, `scripts/find-filed-issue.py`, or MCP search_issues), not `--state open`; warns rather than blocks, since a duplicate is cheap to close and a blocked creation is not |
| `no-satisfied-waiter.py` | `PreToolUse` (Bash\|Monitor) | denies a waiting loop, `until grep ... FILE` or `while ! grep ... FILE` with a `sleep` in its body, when the `grep` already matches as the loop starts, because the loop would end at once and look as if the work had just finished; it runs that `grep` once, and skips a loop it cannot read from the command alone; override `ALLOW_SATISFIED_WAITER=1;` ([ai-config#3880](https://github.com/Morrison-Lab/ai-config/issues/3880)) |
| `warn-kill-by-name.py` | `PreToolUse` (Bash\|PowerShell) | warns, never blocks, on `killall`, `pkill` with none of `-f`, `-P` and `-F`, `taskkill /IM` and `Stop-Process -Name`, which also stop programs that another session or the user started, and names the handle to use instead; see [`terminate-superseded-tasks`](shared/workflow/terminate-superseded-tasks.md) ([ai-config#4267](https://github.com/Morrison-Lab/ai-config/issues/4267)) |
| `no-unsplit-zsh-variable.py` | `PreToolUse` (Bash\|Monitor) | denies, only when the session's shell is zsh, `set -- $name` and a `for x in $name` whose value the command itself sets to several words or to a command's output, because zsh keeps the whole value as one word and reports no error; `${=name}` or `${(f)name}` always meets it; override `ALLOW_ZSH_UNSPLIT=1` ([ai-config#4199](https://github.com/Morrison-Lab/ai-config/issues/4199)) |
| `warn-write-shrink.py` | `PreToolUse, PostToolUse` (mcp__github__.*, mcp__github__create_or_update_file\|mcp__github__push_files) | warns, never blocks, when `mcp__github__create_or_update_file` or `mcp__github__push_files` would replace an existing file with content more than 50% smaller (or more than 20% smaller above 10KB), judged against the live size fetched with `gh api`; a rebuilt-from-chunks write is internally consistent yet partial, so the intended-source size checks miss it (ai-config#4169, #4134). Fails open with a visible note on a failed lookup; silent for new files. Thresholds are env-overridable. After the write, reports the size at the new commit and at its parent for up to 6 files (`WRITE_SHRINK_MAX_LOOKUPS`, two lookups each), and says MISMATCH when the committed size differs from the content sent (ai-config#4197) |
| `warn-agent-spawn-without-backlog-check.py` | `PreToolUse` (Agent\|Task) | warns once per session when a write-capable `Agent`/`Task` launch has no issue or PR query earlier in the transcript; `triage-new-asks.md` has an orchestrator triage a new ask against the backlogs before spawning work; warns rather than blocks, since a launch inside already-triaged work looks the same |
| `warn-unlabelled-agent-issue.py` | `PreToolUse` (mcp__github__.*\|Bash) | warns when `gh issue create` / `glab issue create` / `mcp__github__issue_write` (`method: create`) files an issue with no `ai-authored` label, or with none of the priority labels `P1`, `P2`, `P3` (ai-config#3140); `disclose-agent-authorship.md` excludes an issue body from its marker line, so the labels are the only thing distinguishing an agent-filed issue from one the maintainer typed; warns rather than blocks, since the rule is scoped to repos we administrate and this hook cannot tell which repo is ours |
| `warn-unmeasured-capability-claim.py` | `PreToolUse` (mcp__github__.*\|Bash) | warns, never blocks, when a forge write about to post carries an ABSOLUTE claim that a capability is absent (`is unavailable`, `isn't available`, `is not possible`, `unbuildable`, `impossible`, `there is no way to`, `cannot be parsed`, `never fires`, `no X can/could Y`, `no X will/would Y` excluding a following `be`) within 400 characters of a tooling noun (harness, guard, hook, dispatch, transcript, agent, classifier, CI... each pluralizable). Surfaces: the MCP post tools `require-agent-disclosure.py` names, plus `issue_write`/`update_pull_request`/`create_pull_request`, and on Bash the comment shapes `flag-uncited-rebuttal.py` parses (`gh issue\|pr comment`, `gh api .../comments`, `gh api .../replies`) plus `gh pr review`, `gh issue\|pr create\|edit` and `glab issue\|mr note`. A negative-capability claim names no artifact, so unlike a positive claim it cannot be checked by opening the thing it is about, and so gets inferred from an adjacent observation and published as established. Requiring both factors narrows the field rather than separating system claims from prose -- measured at `6a870ecc`: 88 of 2010 non-overlapping 2000-character chunks of this repo's own `shared/` fire, 4.38% -- which is why it warns: an exhaustively measured claim is lexically identical and is the valuable one. Chat replies are out of scope because the cost guarded against is durability, not wrongness (ai-config#3707, #3739; measured 2026-09-17: two such claims posted within an hour, both retracted in public) |
| `warn-deferred-closing-keyword.py` | `PreToolUse` (mcp__github__.*\|Bash) | warns when a PR description, issue description or commit message places a GitHub closing keyword next to an issue reference *mid-line* inside a sentence carrying a deferral or negation cue (`later`, `follow`, `will`, `not`, `instead`); GitHub's parser is purely lexical, so "...follow in a data PR that closes #923" closes #923 on merge, as measured on ai-config#1718/#1717, Morrison-Lab/gha#460/#322 and ucdavis/bcs#982/#923; a bare `Closes #N` line never fires, and it warns rather than blocks since the guard cannot read intent |
| `warn-human-review-before-clean-verdict.py` | `PreToolUse` (mcp__github__.*\|Bash) | warns, never blocks, when a person is asked to review (`gh pr edit --add-reviewer`, `gh pr create --reviewer`/`-r`, a `requested_reviewers` POST, or `update_pull_request`/`create_pull_request` with `reviewers`) and the transcript since the last `git push` shows no clean verdict. Logins containing bot, copilot or claude are not people. Reads only the transcript (ai-config#4247) |
| `warn-stale-review-diff-base.py` | `PreToolUse` (Bash\|Agent\|Task\|SendMessage) | warns when a `git diff`/`log`/`merge-base` range names a bare local branch as its base; a base behind its remote widens the diff so the review runs on already-merged work, and one that is ahead of or diverged from its remote in commits the head branch also carries narrows it so part of the change is never reviewed at all; warns rather than blocks, since a local base is correct for an ordinary local comparison |
| `flag-config-deletion-without-ref-check.py` | `Stop` | warns, never blocks, when a reply recommends deleting files under a configuration directory (`~/.claude`, `~/.config`, `~/.codex`, ...) and no earlier command read a manifest there to see what references them; staleness is a property of a file, safety-to-delete a property of the graph around it |
| `no-unmeasured-clock-claim.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a reply states a Pacific clock time and no clock read appears since the previous message; a read whose output shows no clock time does not count; or when the time runs more than 5 minutes ahead of the last reading whose value the transcript holds; also when it gives a relative age ("46 minutes ago") and the turn read neither that age nor the event's timestamp |
| `no-reauth-without-host-check.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when the final message asks the user to run `glab auth login` / `gh auth login`, to re-authenticate or log in again, or says a token or credential expired or was revoked, and no tool call since the user's last prompt checked the token against a named host (`curl` to `<host>/api/v4/user` or `/user`, `glab api --hostname H user`, `gh api --hostname H user`, or a `GITLAB_HOST=` / `GH_HOST=` prefix on the same call). A CLI's "Unauthenticated" describes the host it contacted, not the credential (ai-config#4387). Fenced blocks and code spans are ignored, except a span that is just an auth-login command. Fires once per distinct message |
| `warn-red-own-pr-at-stop.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a turn ends while a PR this session opened still shows a failing check that nothing since has acted on; names the PR and the checks, and repeats each turn until acted on. Own PRs are only those returned by a successful `create_pull_request` result or by a successful `gh pr create` (also after `&&`, `;`, `cd x &&` or a `GH_TOKEN=x` prefix; subscribing does not make a PR ours, and a failed create that prints an existing PR URL is not adopted). Failing evidence is a `check_run` wake event (kept even if it arrives before the PR is registered) or a `get_check_runs` result with conclusion `failure`, `timed_out` or `startup_failure`, keyed by check name plus head SHA where present, so a late success on an older head does not clear a failure on a newer one; a `get_check_runs` result replaces earlier evidence only when it is a complete listing (non-empty `check_runs` whose length equals `total_count`), and an error, empty or paginated result merges instead. A failure counts as acted on only by a later action that had an effect: a `git push` or MCP file write, `update_pull_request_branch`, a comment on that PR, or a later reading where the check no longer fails; an errored call, a rejected push (`[rejected]`, `error: failed to push`, `fatal:`, `remote: error:`), `Everything up-to-date`, a `--dry-run`, branch-delete or URL-remote push does not count. A PR is dropped only after a non-error `gh pr merge`, `gh pr close`, `merge_pull_request`, or `update_pull_request` with state closed. Bot-review checks whose name and title or summary say quota, session limit or did not finish are exempt. Reads only the transcript, keys PRs by number alone, treats any effective push as acting on every PR, skips an unreadable record without disabling the rest of the scan, and prints one stderr line (still exit 0) on an unexpected error or a skipped record |
| `no-unchecked-empty-pr-claim.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a reply characterizes a pull request as abandoned, or as empty and disposable, near a pull-request number, and no commit-list query naming that number was issued this session; `pr-on-claim.md` has this repo open pull requests against an empty commit on purpose, so `changed_files: 0` is the expected reading on a live claim and on a thread whose commits cannot be pushed as well as on a dead branch, and only the last is closeable. Evidence must name every pull request the claim names, comes from an allowlist of query-bearing tools (never a message body, a file read, or a tool result), and excludes the mergeability query that returns the field. A reply naming the convention is exempt, and a close whose sentence states another basis (superseded, already merged) is exempt for that close only |
| `flag-stale-clean-tree-claim.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a message asserts a clean working tree or clean stopping point after a path-writing git command (`git checkout <ref> -- <path>`, `git restore`, `git stash pop`, `git apply`) ran without an intervening `git status` or `git diff` check (ai-config#3821) |
| `no-unauthorized-merge.py` | `PreToolUse` (^Bash$\|^Write$\|^Edit$\|^MultiEdit$\|^NotebookEdit$\|mcp__github__.*) | blocks a PR/MR merge command (`gh pr merge`, `glab mr merge`, `gh api .../merge`, or GitHub MCP merge tools) unless an explicit `ALLOW_MERGE=1` assertion or active /mwc accompanies it. An `ai-sessions/<id>.mwc` marker counts only beside the user's typed `mwc` on record in the transcript or the typed-grant ledger, so a self-written marker grants nothing. On Bash it also denies `ai-session.sh enable-mwc`, or a write of a marker, with no typed grant on record, `enable-mwc` for another session's id, and any segment that names the ledger's directory (`ai-config-state`) or a transcript (under `~/.claude/projects/` outside a memory folder, or the session's `transcript_path`), directly or relative to a `cd` (followed through `cd -` and from the payload's cwd), unless every segment of the command is a plain reader called by bare name (`ls`, `cat`, `head`, `tail`, `wc`, `grep`, `jq`, `stat`, `diff`, `echo`, `printf`, `test`) with no assignment or prefix command before it, no `<>` redirect and no redirect onto the path or to a quoted or expanded target, and the command defines no shell function or alias, so a path cannot pass from a reader to a writer through a pipe, `xargs` or `$(...)`; on Write, Edit, MultiEdit and NotebookEdit it denies a path under `~/.claude/ai-config-state/`, a transcript, and a marker with no typed grant. A command that never names the path (an interpreter running a script, a computed name) gets through, so the ledger and transcripts are not tamper-proof (#5959, #6789) |
| `enforce-mwc-review-gate.py` | `PreToolUse` (mcp__github__.*\|Bash) | blocks a PR/MR merge command (`gh pr merge`, `glab mr merge`, `gh api .../merge`, or GitHub MCP merge tools) even with `ALLOW_MERGE=1` or `/mwc` unless the PR's head commit has a verified clean automated review (or clean adversarial review), closing the review gate gap in Claude Code (ai-config#4323) |
| `no-whole-file-punct-replace.py` | `PreToolUse` (Bash) | blocks a whole-file glyph replace, which converts pre-existing glyphs on untouched lines and buries the real change in a mechanical diff |
| `no-find-root-on-windows.py` | `PreToolUse` (Bash) | blocks a find command starting at `/` or bare drive roots (`/c`, `C:/`, `C:\`, `/cygdrive/c`) in Git Bash / MSYS on Windows, preventing whole-system traversals that crash paging and spawn long-running orphaned processes (ai-config#3897); bypassable with `ALLOW_FIND_ROOT=1` |
| `flag-tool-gap-handling.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a reply says work was skipped or blocked because a tool, package or interpreter is missing (it should have been installed, Ezra 2026-11-02), or when the turn ran an install command and the reply never mentions the startup script (Ezra asks for the full revised script when an install is worth keeping); lexical, so it makes the author answer rather than deciding whether the install is worth adding; silent in gha's review job ([ai-config#7913](https://github.com/Morrison-Lab/ai-config/issues/7913)) |
| `flag-reply-without-tool-search.py` | `Stop` | interrupts the stop once per message so the agent reads the warning (`agent_notice.stop_notice`), when a turn replied (a `post_message`-style tool) and made no other tool call and no `ToolSearch`; no phrase is matched, because a regex for "I can't" failed six review rounds (ai-config#5136). A plain answer trips it too, which costs one extra turn |
| `flag-cop-out-offer.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a reply *closes* on an offer to do work (`say the word`, `want me to`, `unless you'd rather`), so the author answers whether the action was already authorized; it never decides that for the author, because authorization is not lexically decidable and asking before a merge or force-push is correct, and is tail-anchored because the failure is a recap that closes on an offer |
| `flag-book-unavailable-without-library-search.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a reply says a reference book is unreachable, unavailable or unchecked and the transcript shows no search of the project library (`/mnt/project-files/books`) or of the `Morrison-Lab/mlr` repo; it never decides, because a book may truly be in neither place, in which case the rule is to add it to both |
| `no-placeholder-reply.py` | `UserPromptSubmit, Stop` | blocks a reply whose whole content is a placeholder (`No response requested.`, `N/A`, a bare acknowledgement), anchored on the whole message since this corpus quotes the banned string constantly, and deliberately silent on a claim about the *work* (`Nothing to report.`), which the same rule requires; a `Stop` hook does not run on an interrupted turn, so on the next prompt it also adds a note asking for the report the user did not get |
| `warn-overdue-scheduled-wake.py` | `UserPromptSubmit` | warns, never blocks: names any one-time scheduled task (`send_later`, `create_trigger`) this session armed that is more than 15 minutes past due with no later `get_trigger` / `list_triggers` call and no scheduled continuation, and tells the agent to call `get_trigger`; the dispatcher can deliver a task more than an hour late, or skip it, with no error and no `last_run` (ai-config#4873, measured 2026-11-02, a task due 15:56Z delivered 17:05Z). Reports each task once per session; fails open on any parse trouble |
| `no-unread-started-ci-job.py` | `Stop` | blocks the stop once per turn when the turn's last job-starting call (`actions_run_trigger`, `gh run rerun`, `gh workflow run`) has no later call that reads a run (`actions_get`, `actions_list`, `get_job_logs`, `get_check_run`, `pull_request_read` with `method=get_check_runs`, `gh pr checks`, `gh run view\|watch\|list`, a `gh api` call on `actions/runs` or `check-runs`); scheduling a wake does not count as a read, because a scheduled check was delivered 69 minutes late on 2026-11-02 (ai-config#4873). A job longer than about five minutes may end the turn if the reply names the wake that re-invokes the session. Fails open on any parse trouble |
| `no-push-without-pr-body-refresh.py` | `PostToolUse, Stop` (mcp__github__.*\|Bash) | blocks the stop once per turn when the turn's last push (`git push`, `push_files`, `create_or_update_file`, `delete_file`) has no later PR title or body write (`update_pull_request` with a title or body, `create_pull_request`, `gh pr create`, `gh pr edit --title\|--body\|--body-file`, a `gh api` PATCH on `pulls/N`), so the title and body cover the whole diff (ai-config#5871; lds#2879 drew a NOT CLEAN review because its body named two of three entries). The reply may say the body already covers the diff and stop. In a claude.ai project thread, which keeps no transcript to read, a push draws the rule as a note instead (ai-config#6037). Fails open on any parse trouble |
| `no-clean-stop-with-live-agent.py` | `Stop` | blocks a **clean** stopping-point declaration when a subagent was dispatched in the session and no liveness check (`ListAgents`, or a `git worktree list` query) appears after both the most recent task-notification and the most recent dispatch. Keying on the notification alone left it silent in the standard sidecar shape -- dispatch, read the result, check liveness, dispatch a sidecar, declare clean -- where the sidecar is live and has never notified, so the guard fired only once that agent had finished. A completion notification is not terminal -- the harness fires one each time an agent stops with no live children, and the same task-id may notify more than once -- so a session can act on a notified result, merge the resulting PR, and declare the session finished while the agent runs on and opens another PR (ai-config#3689, measured). Neither sibling catches it: `require-stopping-point.py` only checks that a declaration exists, and `no-unshipped-commit.py` sees nothing because the agent's commits sit in its own worktree on its own branch. A count of outstanding notifications also cannot decide it, since in the measured case every agent HAD already notified; what was missing was a check taken *after* the last one. Identifies a notification by the record's `origin.kind`, never by the literal marker text appearing in a block -- substring matching is spoofable, and self-spoofing is not hypothetical here, since this row, the hook's source, and its test file all contain that string, so reading any of them would otherwise reset the baseline and falsely block a correctly-checked declaration (the reuse `no-push-without-self-review.py` had already made for the same reason). Monitors are deliberately out of scope: a monitor watching an already-merged PR is not outstanding work, and a guard that fires on one gets switched off. `Not a clean stopping point` never fires it. Fails open on any parse trouble |
| `require-stopping-point.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a final reply lacks an explicit clean or non-clean stopping-point declaration stating whether the session is done or not, including conversational question-answering replies (#4308); handles streamed chunk concatenation and reads `last_assistant_message` ahead of a transcript that lags it (#2500); skips a missing declaration on a GitHub Actions runner (`GITHUB_ACTIONS` true), where a harness posts the final message, in a one-shot `claude -p` run (`CLAUDE_CODE_ENTRYPOINT` is `sdk-cli`, #5330), and in a Claude project thread (a transcript calling an `mcp__hearthbot__` tool), whose checklist and resolved state show whether the work is done (#6815), but still flags a false "session done" in all three |
| `warn-stale-test-claim.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a reply claims tests/cases/checks pass and a source-file edit happened after the most recent recognized test-suite invocation in the transcript, or none ever ran -- a session reported "All 25 probe cases pass" from an ad-hoc probe while the real suite, un-run since the edit, actually had 2 of 297 failures (ai-config#3318). Matches VISIBLE prose only (fences, blockquotes, inline code stripped), so a reply quoting this rule's own example phrases in backticks does not self-trigger. Recognizes only a small explicit list of test-suite shapes (pytest, `test-*.py`, `devtools::test`, `npm test`, `cargo test`, and similar), every one anchored to a command position (start of the command, or right after a shell separator, with a small wrapper allowance for `timeout`/`sudo`/`env`/`nohup`), rejecting a partial/adjacent target name (`npm run test:unit`, `mvn test-compile`) so a lint-only or watch-mode run does not read as the full suite, and matched against the command with quoted strings and heredoc bodies blanked out first so a MENTION of the shape inside an `echo`, a commit message, a `#` comment, or a heredoc body does not read as a run -- five adversarial rounds progressively closed that gap. Also recognizes a `sed -i`/`perl -i` in-place edit of a source file (not just a redirect or the Edit tool) as a source-code change, and matches a passing claim in present tense, past tense, or the copula form alike ("cases pass", "cases passed", "tests are passing", "the suite is green"). A disclosed nearby failure count ("12 passed, 3 failed") is exempted so an honest partial report is never told it violated the rule |
| `warn-title-only-issue-edit.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a `gh issue edit` / `glab issue update` (or an `mcp__github__issue_write` update) sets a title with no body change, and no later call in the transcript sets a body for the same issue -- Morrison-Lab/gha#839 retitled an issue after a review corrected its derivation but never touched the body, so the body's own superseded "Scope" section stood uncorrected while a PR later claimed the issue had been fixed "with the flawed derivation and its replacement written up there." Deliberately `Stop` rather than `PreToolUse`: a title-only edit followed by a body edit for the SAME issue in a later command must stay silent, which only a hook reading the whole turn (or session) after the fact can tell apart from the incident it exists to catch. Matches only actual `tool_use` invocations, never assistant prose, so this rule's own docstring quoting the command does not self-trigger |
| `flag-stale-adjacent-comment.py` | `PreToolUse` (Bash) | warns, never blocks, when a `git commit` changes a literal value while an unchanged comment within ten lines still asserts the old one, reading the diff of the repository the commit runs in |
| `flag-old-value-elsewhere.py` | `PostToolUse` (Edit) | warns, never blocks, when an Edit replaced a distinctive value (a number with its unit, a tag, a percentage, a version, a repository's old owner, or a moved file's old directory) that the same file still holds on another line. A change made by a shell command has no old text to compare, and other files are not read ([#3458](https://github.com/Morrison-Lab/ai-config/issues/3458)) |
| `warn-agents-md-over-cap.py` | `PostToolUse` (Edit\|Write\|MultiEdit) | warns, never blocks, when an edit leaves an `AGENTS.md` larger than the 32,768 bytes that Codex reads by default. A change made by a shell command is not seen ([#4684](https://github.com/Morrison-Lab/ai-config/issues/4684)) |
| `warn-unparseable-staged-config.py` | `PreToolUse` (Bash) | warns when `git commit` would commit staged `.toml`, `.json`, or `.yaml`/`.yml` config files that fail parser validation (`tomllib`, `json`, `yaml.safe_load`) |
| `no-out-of-order-stack-merge.py` | `PreToolUse` (mcp__github__.*\|Bash) | denies a merge of a PR whose base is the branch of another open PR, and a squash or rebase merge of a PR that another open PR is based on; see [`surface-merge-order`](shared/workflow/surface-merge-order.md) ([ai-config#5793](https://github.com/Morrison-Lab/ai-config/issues/5793)). `ALLOW_STACK_MERGE=1` overrides a Bash merge |
| `no-stale-head-rerun.py` | `PreToolUse` (mcp__github__.*\|Bash) | denies rerunning a `pull_request*` or `workflow_dispatch` run, or one of its jobs, whose head is no longer the head of its open PR; see [`self-review-fallback`](shared/workflow/self-review-fallback.md) ([ai-config#7030](https://github.com/Morrison-Lab/ai-config/issues/7030)). `ALLOW_STALE_RERUN=1` overrides a Bash rerun |
| `no-lost-review-run.py` | `PreToolUse` (mcp__github__.*\|Bash) | denies dispatching a review workflow for a PR whose current head already has an unfinished review run, and cancelling the unfinished review of a PR's current head or one started by hand; see [`self-review-fallback`](shared/workflow/self-review-fallback.md) ([ai-config#5699](https://github.com/Morrison-Lab/ai-config/issues/5699)). `ALLOW_REVIEW_RUN_CHANGE=1` overrides a Bash call |
| `no-delete-branch-under-stacked-pr.py` | `PreToolUse` (Bash) | denies `gh pr merge --delete-branch` or `gh pr close --delete-branch` when it would delete a branch that is an open PR's base. GitHub's documented behaviour is to retarget such a PR, but a measured case closed it instead, and a closed PR can be neither retargeted nor reopened while its base is gone. Silent when nothing is stacked, when the query fails or returns an unexpected shape, when `gh` is absent, when the command carries no `-R` or PR target, and on `--delete-branch=false`. Override: `ALLOW_STACKED_BASE_DELETE=1` on the command (ai-config#4721) |
| `no-delete-flagged-term.py` | `PreToolUse` (Write\|Edit\|MultiEdit) | denies an edit of a `.qmd` or `.md` file that rewords lines where gha's `check-term-links` flags a term as unlinked or undefined and drops that term, since deleting the word passes the check and loses the term; link it to its definition instead, writing one if none exists (`shared/writing/definition-crossrefs.md`, #6009). Pure deletions, wholesale rewrites and moved terms pass, and `ALLOW_DELETE_FLAGGED_TERM=1` clears it |
| `no-bare-stash-pop.py` | `PreToolUse` (Bash) | denies a `git stash`, `stash push` or `stash save` that would save nothing, judged only when earlier commands on the line are read-only, `ALLOW_NOOP_STASH=1` clearing it ([ai-config#936](https://github.com/Morrison-Lab/ai-config/issues/936)); also denies `git stash pop` or `git stash apply` naming no entry when the repository it runs in has more than one live worktree, since the stash stack is shared and the top entry may be another session's; reads redirections and `sh -c` lines, not `eval` or `xargs`; an explicit `stash@{N}` or SHA is allowed, `ALLOW_BARE_STASH_POP=1` clears one command, and it fails open on parse or git trouble ([ai-config#1907](https://github.com/Morrison-Lab/ai-config/issues/1907)) |
| `no-cd-plus-git.py` | `PreToolUse` (Bash) | denies a command line where `cd`, `pushd` or `popd` and `git` both run, including inside `{ }`, subshells and `sh -c` lines, since Claude Code asks the user for permission on every cd-plus-git line even in auto mode; use `git -C <dir> <subcommand>`, and keep `cd <dir> && <cmd>` for lines with no git. A git run by `xargs`, `find -exec`, `eval`, `ssh` or `watch`, or inside a quoted `"$(...)"`, is not followed. `ALLOW_CD_GIT=1` clears one command (Claude Code's own prompt still appears), and it fails open on a parse error ([ai-config#6681](https://github.com/Morrison-Lab/ai-config/issues/6681)) |
| `no-add-sweeping-scratch.py` | `PreToolUse` (Bash) | denies a `git add` that would stage an embedded repository (such as an unignored `.claude/worktrees/agent-*`) as a gitlink, decided read-only by `git ls-files -o` on the add's own pathspecs, after `cd` and `git -C`, and a `git commit -F <file>` whose message file is staged or swept in by an earlier `git add -A`/`.` on the same line; `ALLOW_SCRATCH_ADD=1` clears one command, and it fails open on parse or git trouble ([ai-config#3884](https://github.com/Morrison-Lab/ai-config/issues/3884), [#3558](https://github.com/Morrison-Lab/ai-config/issues/3558)) |
| `no-switch-in-main-checkout.py` | `PreToolUse` (Bash) | denies `git switch` and a branch-changing `git checkout` (a branch or other commit, a branch name only a remote has, `-`, `-b`, `-B`, `-d`, `--orphan`, `--detach`, stuck or clustered) run in the main worktree of a repository with more than one live worktree, after `cd`, `git -C` and inside `sh -c`; path restores pass, `ALLOW_MAIN_CHECKOUT_SWITCH=1` clears one command, and it fails open on parse or git trouble ([ai-config#4233](https://github.com/Morrison-Lab/ai-config/issues/4233), [#3204](https://github.com/Morrison-Lab/ai-config/issues/3204)) |
| `no-history-compare-in-shallow-clone.py` | `PreToolUse` (Bash) | in a shallow clone, refuses a revision range, `merge-base A B` or `cherry` when either side's walk reaches a cut-off commit the other's does not, or lists a root commit or one no newer than the other side's cut-off (so `origin/main..HEAD` stays allowed, and a failed check refuses), refuses a `log`, `rev-list` or `shortlog` with no range whose walk lists a cut-off commit before its limit, checks `diff A...B` and ranges given to `show`, `format-patch` and `cherry-pick` the same way, reads inside `$(...)` and backticks, and always refuses `--merged`/`--contains` filters, `ahead-behind`, `show-branch`, `range-diff`, `bundle create`, and pushes that can delete a ref. Each answers from truncated history and exits 0. The message names `git fetch --unshallow`; `ALLOW_SHALLOW_HISTORY=1` overrides one command. Fails open on parse trouble, outside a repository, and when shallowness cannot be read |
| `no-clobbering-push.py` | `PreToolUse` (Bash) | refuses a bare `git push --force`/`-f`, whose remedy (`--force-with-lease --force-if-includes`) costs one word, including one a shell runs through `-c` or reads on stdin from a heredoc, a here-string, `echo` or `printf`. Warns on every other push whose remote tip a live, read-only `git ls-remote` shows is not an ancestor of the ref being pushed (which is `HEAD` only when the refspec says so, resolved in the directory the push runs in rather than the session's -- a `cd`, scoped to its subshell but not to a brace group, and declined where a compound statement's body, a short-circuited alternative, or a fork into a background job or a pipeline means the pushing shell never takes its effect, then the push's own `-C`, declined in turn when the shell would have had to expand it), names that directory and qualifies its remediation commands with `git -C` when it is not the call's own, declines the reading when the directory is indeterminate or `--git-dir`/`--work-tree`/`GIT_DIR=` redirected the repository, and stays silent on a fast-forward |
| `no-mcp-overwrite-others-comment.py` | `PreToolUse` (mcp__github__update_issue_comment) | denies an `update_issue_comment` call when GitHub reports the comment's author as a different login from the authenticated account, since the edit replaces it with no history to restore; editing your own comment is allowed, `ALLOW_COMMENT_PATCH=1` clears it, and it fails open when either lookup fails ([ai-config#5153](https://github.com/Morrison-Lab/ai-config/issues/5153)) |
| `warn-mcp-body-artifacts.py` | `PreToolUse` (mcp__github__issue_write\|mcp__github__add_issue_comment\|mcp__github__create_pull_request\|mcp__github__update_pull_request\|mcp__github__add_reply_to_pull_request_comment\|mcp__github__pull_request_review_write\|mcp__github__add_comment_to_pending_review\|mcp__github__merge_pull_request) | warns, never blocks, when a `body` or `commit_message` holds an angle-bracket placeholder such as `<gha>` that GitHub strips even inside a code span, or ends in a bare 2-8 character capital line that looks like a heredoc terminator; HTML with a closer, void tags and autolinks pass, and it fails open on unreadable input ([ai-config#1836](https://github.com/Morrison-Lab/ai-config/issues/1836)) |
| `no-patch-comment-id.py` | `PreToolUse` (Bash) | denies a `gh api` command that asks for `PATCH` on a `pulls/comments/<id>` or `issues/comments/<id>` path, which overwrites the comment instead of replying to it, and names the `/replies` POST route; `ALLOW_COMMENT_PATCH=1` clears it for editing your own comment ([ai-config#1152](https://github.com/Morrison-Lab/ai-config/issues/1152)); fails open on parse trouble |
| `no-push-with-prepush-hook-off.py` | `PreToolUse` (Bash) | denies a `git push` when the checkout tracks `.githooks/pre-push` and git would not run it, as in a fresh clone where `core.hooksPath` was never set, and names the command that switches it on ([#5715](https://github.com/Morrison-Lab/ai-config/issues/5715)). Clear with `ALLOW_PREPUSH_HOOK_OFF=1`; fails open when the checkout cannot be read |
| `no-push-with-uncommitted-branch-files.py` | `PreToolUse` (Bash) | denies a `git push` of the checked-out commit while a tracked file has uncommitted edits that belong to the branch: the branch also changes that file, or the edit drops the name of a file the branch deletes or adds the name of one it adds. Names the files ([#5710](https://github.com/Morrison-Lab/ai-config/issues/5710)). Clear with `ALLOW_PARTIAL_PUSH=1`; fails open when the checkout cannot be read |
| `no-second-branch-for-open-pr.py` | `PreToolUse` (Bash) | denies a `git push` that would create a new remote branch from commits whose own remote branch already has an open pull request, and names that branch and pull request ([#6443](https://github.com/Morrison-Lab/ai-config/issues/6443)). Clear with `ALLOW_NEW_PR_BRANCH=1`; fails open when git or GitHub cannot be read |
| `no-unvalidated-hook-push.py` | `PreToolUse` (Bash) | denies the first `git push` of a branch that adds a hook until `scripts/run-local-validation.py` passed on that exact content, which the runner records in the worktree's Git directory; also denies any push of content on which a step of that script failed and has not passed since ([ai-config#7783](https://github.com/Morrison-Lab/ai-config/issues/7783)); `ALLOW_UNVALIDATED_HOOK_PUSH=1` clears it ([ai-config#6320](https://github.com/Morrison-Lab/ai-config/issues/6320)) |
| `no-push-with-personal-identifiers.py` | `PreToolUse` (Bash) | denies a `git push` from a repository that carries `scripts/check-personal-identifiers.py` when that script exits 1 and prints a finding (a shared file's machine-name, home-path or account count above its baseline, or a baseline gone stale), the same check CI's `validate` runs, for every `git push` in the command except one that `--git-dir`, `--work-tree`, `GIT_DIR=` or `GIT_WORK_TREE=` points at another repository, which it allows; `ALLOW_PERSONAL_IDENTIFIERS=1` clears it once the baseline is updated ([ai-config#5187](https://github.com/Morrison-Lab/ai-config/issues/5187)); fails open on any trouble |
| `no-one-repo-push.py` | `PreToolUse` (Bash) | denies a `git push` whose diff records something in one repository only: an Ezra-attributed rule in an instruction file with no link to its shared home, a new check, filter, action or workflow in one Morrison-Lab repository, or an edit to one site's copy of a shared file; `repo-only: <why>` clears the first two; what counts is in `scripts/lib/one_repo.py` (Ezra, 2026-12-26, ai-config#7498) |
| `no-oversized-pr-push.py` | `PreToolUse` (Bash) | denies a `git push` of a branch that changes more than 40 files or 1200 lines against the merge base with the remote default branch, or for a stacked branch against the branch it is stacked on (generated, lock, image and data paths, paths `.gitattributes` marks `linguist-generated`, pure renames, and lines moved between files not counted), so a sweep goes out as minimal batches; `ALLOW_LARGE_PR=1` clears it for a stacked branch whose parent is not on the server or a mechanical, content-identical PR ([ai-config#4698](https://github.com/Morrison-Lab/ai-config/issues/4698)); fails open on any git trouble |
| `warn-example-without-figure.py` | `PreToolUse` (Write\|Edit) | warns, never blocks, when a Write or Edit of a notes-repo `.qmd` adds an `#exm-` div with no figure and no `no-figure` comment; nearly every example gets a figure ([ai-config#4851](https://github.com/Morrison-Lab/ai-config/pull/4851)) |
| `warn-model-call-without-schema.py` | `PreToolUse` (Write\|Edit) | warns, never blocks, when a Write or Edit of a code or workflow file adds a model API, SDK or headless agent CLI call and the file asks for no schema-checked reply (`response_format`, `responseSchema`, `--json-schema`, `--output-schema`, forced tool use) and carries no `structured-output: none: <reason>` comment (`shared/workflow/structured-data-in-structured-formats.md`) |
| `warn-excuse-instead-of-fix.py` | `PreToolUse` (mcp__hearthbot__.*) | warns, never blocks, when a message or a decision card gives one of seven excuses (such as a push that would restart the checks, a "non-blocking" finding, or "no good reason") and neither that sentence nor the sentence before or after names a fix, an issue, a cause or a blocker (ai-config#6971); a pull request put off until another one merges needs a reason to wait or a stack instead (ai-config#6969) |
| `warn-override-reversal.py` | `PreToolUse` (Bash) | warns, never blocks, when a command uses an override (`ALLOW_...=1`, or `--force` or `--no-verify` on `git push` or `git commit`) that the agent's latest reply naming it said it would not use; say the reversal and its reason, and give the user the choice ([ai-config#3817](https://github.com/Morrison-Lab/ai-config/issues/3817)) |
| `warn-sweep-pr-without-ask.py` | `PreToolUse` (mcp__github__.*\|Bash) | warns, never blocks, when a PR is created with "sweep" in its title or a `sweep` label, or, in a notes repository, with a title about every instance or page, and no `Sweep authorized:` marker quotes Ezra's explicit ask; a new rule is fixed incrementally, not swept ([ai-config#4829](https://github.com/Morrison-Lab/ai-config/issues/4829)) |
| `warn-ready-stacked-pr.py` | `PreToolUse` (mcp__github__.*\|Bash) | warns, never blocks, when a PR is opened ready, not as a draft, against a base other than `main`, `master` or the checkout's default branch, since a person can merge it into a branch that has already merged; see [`surface-merge-order`](shared/workflow/surface-merge-order.md) ([ai-config#7111](https://github.com/Morrison-Lab/ai-config/issues/7111)) |
| `no-unrequested-sweep-in-brief.py` | `PreToolUse` (Agent\|Task\|SendMessage\|mcp__hearthbot__start_thread\|mcp__hearthbot__message_thread\|mcp__hearthbot__message_coordinator\|mcp__hearthbot__start_remote_control\|mcp__claude-code-remote__send_message\|mcp__claude-code-remote__send_later\|mcp__claude-code-remote__create_session\|mcp__Claude_Code_Remote__create_session) | denies a brief (subagent, thread, session, remote-control run or message) that widens the user's ask into a sweep or an all-repos content edit they never asked for, and warns, never denying, when a brief edits every instance after a pattern question such as "generally?"; brief the asked step and offer the rest (Ezra, 2026-11-20: "did I say to sweep?"); in a project thread, which keeps no transcript, it warns instead ([ai-config#7768](https://github.com/Morrison-Lab/ai-config/issues/7768)) |
| `no-unrequested-sweep-pr.py` | `PreToolUse` (mcp__github__.*\|Bash) | warns (never denies) on a PR creation once 10 PRs were opened since the user's latest message, unless a message the user wrote (never a coordinator note) asks for a sweep; many PRs on one ask is how a sweep starts unasked ([ai-config#5773](https://github.com/Morrison-Lab/ai-config/issues/5773)), and opening a PR needs no approval ([ai-config#6148](https://github.com/Morrison-Lab/ai-config/issues/6148)) |
| `no-unnamed-repo-pr.py` | `PreToolUse` (mcp__github__create_pull_request\|mcp__github__create_pull_request_with_copilot\|Bash) | denies a PR creation in a repository no message the user wrote this session names, other than the session's home checkout and any Morrison-Lab GitHub repository ([ai-config#5780](https://github.com/Morrison-Lab/ai-config/issues/5780), [ai-config#6072](https://github.com/Morrison-Lab/ai-config/issues/6072)) |
| `no-push-with-failing-notes-checks.py` | `PreToolUse` (Bash) | denies a `git push` when the repo's own `check-term-links`, `check-new-line-breaks`, `check-title-references`, `check-typos`, `check-self-credits` or `check-result-definition-links` calls, or its diff-scoped `.gha/run-check/run-check.sh` lines (read from its `.github/workflows/`, inputs included), or gha's bundle of content checks when it calls `content-checks.yml` ([#4760](https://github.com/Morrison-Lab/ai-config/issues/4760)), or gha's R lint of changed lines when it calls `lint-changed-lines.yml` ([#7603](https://github.com/Morrison-Lab/ai-config/issues/7603)), fail locally against `origin/main` (only notes findings that are all on uncommitted text), running gha's own scripts from a cached checkout so no notes repo needs a list; only notes a bundled check that the pull request's description or a label can clear, and a bundled check's warnings where the repo runs the annotation gate; `AI_CONFIG_SKIP_PUSH_CHECKS='<reason>'` clears it and is logged to `~/.cache/ai-config/push-check-bypass.log`; fails open with a note when gha cannot be fetched, when a bundled line cannot run here (#5955), or when a tracked symlink leads out of the repository (#5948) |
| `flag-chained-push.py` | `PreToolUse` (Bash) | warns, never blocks, when a `git push` is chained after another command with `&&`, `;`, or `\|\|`, piped onward with `\|`, or suffixed by a redirection (`>`, `>>`, or an fd form like `2>&1`). A push guard such as `no-clobbering-push.py` parses the WHOLE command text for a push rather than the isolated segment, so a trailing `2>&1` hands the parser a bare `2` sitting where a commit-ish token would sit in other shapes, and a chained prefix reads as part of the same invocation; a refused chain runs NOTHING, which the refusal naming only the push invites the author to misread as the prefix having succeeded. Measured on Lacaedemon/sparta, 2026-09-05: three refusals in one session |
| `warn-generated-file-stale.py` | `PreToolUse` (Bash) | warns, never blocks, when a `git push` changes a generated file's SOURCE while the repo's own generator reports its output stale. Watches the files that `docs/topic-map.md` is written from (each `SKILL.md`, the rule files in `shared/`, and `.gitmodules`): runs `scripts/gen-topic-map.py --check` and consumes its exit status rather than re-deriving the comparison, per `algorithmatize-checks`. The gap it closes is timing rather than detection: `validate.yml` runs the same check, so the mismatch is already caught -- minutes later, in CI, having spent a review round. Silent unless the push's own diff touches the source, so drift the push did not cause does not fire it. Added after ai-config#3524 pushed an edited source without its generated copy (since removed, ai-config#3950) and went red on both `validate` runs |
| `no-underived-required-check.py` | `PreToolUse` (Bash) | warns, never blocks, when a `gh api` command sets required status checks on a repository or organization ruleset, or on classic branch protection. A context string is matched against a check-run name exactly, so one no workflow emits sits as `Expected` forever and blocks every merge, silently. Detects lexical shapes only, so its silence is never evidence that contexts were derived. Carries no discharge condition: every candidate (a run-jobs read, a branch-scoped `gh run list`, any transcript scan) was satisfiable by a pull request's own run or by typing the string |
| `flag-aborted-patch-script.py` | `PreToolUse` (Bash) | warns, never blocks, before a `git commit` when a file-writing command earlier in the same commit window ended in a Python traceback and no later writing command has run clean. A traceback means the script STOPPED, so every edit after the raise silently did not happen and leaves no trace -- no error, no empty diff, no failing check -- while the edits that did land look correct. Cleared only by a later clean command whose WRITING segments name every path the failed one did, so repairing one of three files does not discharge the warning for the other two, and an announcing segment (an `echo` summary listing the files it believes were fixed) never contributes a path of its own, so a command that only announces clears nothing. Its presence also disables the whole-command fallback that recovers a heredoc's targets, so re-running a heredoc'd patch script AND echoing a summary clears nothing either, even though it genuinely rewrote every target. What still clears is a command whose writer segments name the paths themselves (a `sed` per file), summary line or not. Paths are recognized by file extension, so a failed command naming only extensionless targets records none and clears on the next write -- erring toward clearing, which for a warn-only guard beats warning forever. Decides `git commit` from argv via `scripts/lib/shellcmd.py`, so `git commit-tree` and a quoted mention in an `echo` cannot trip it; excludes commands composed only of read-only programs, so a `grep` for these very patterns is not read as a write; and a REJECTED commit does not close the window |
| `flag-dispatch-over-uncommitted.py` | `PreToolUse` (Agent\|Task\|Workflow) | warns, never blocks, when a write-capable `Agent` launch targets a worktree that already holds uncommitted work, or a `Workflow` starts over a dirty cwd with no `isolation` in its script. The agent cannot distinguish your changes from its own scratch edits: a review agent permitted to mutate files "provided it restores them" resolved that with `git checkout -- .` and destroyed a round of verified fixes. Candidate paths are every absolute path named in the prompt (a cross-repo dispatch identifies its target there, and the incident's target was in a different repo from the cwd) plus the session cwd. Untracked-only dirt does NOT trigger it: `git checkout -- .` cannot destroy untracked files, so warning about a stray log would cite a mechanism inapplicable to what triggered it. Silent on any `isolation` value (`worktree` gets a fresh tree, `remote` runs elsewhere) and on a brief declaring the agent read-only in unscopeable terms -- a bare "do not edit" is not enough, since "do not edit the tests, only the source" narrows rather than forbids. Also warns, read-only briefs included, when the brief names `git diff origin/<base>` and that diff is empty, since a review of nothing comes back clean (#3118) |
| `no-misattributed-quote.py` | `Stop` | blocks a reply attributing a quoted phrase to a corpus file that does not contain it, when that phrase is in the file's `.rationale.md`/`.cases.md` sibling; stays silent when the phrase is found nowhere else, since a bare "not found" is the invented-quote misread |
| `warn-nonglobal-substitution.py` | `PreToolUse` (Bash) | warns, never blocks, on an in-place `perl -i`/`sed -i` substitution whose flags carry neither `g` nor a digit -- the shape that silently changes only the first occurrence, which bit mutation testing four times in one session |
| `warn-duplicate-key-blind-verification.py` | `PreToolUse` (Bash) | warns, never blocks, when a Bash command actually executes python code (a `-c` argument, a heredoc piped to python's stdin, or a heredoc that writes a `.py` file the same command then runs) that calls `yaml.safe_load`/`load`/`full_load` and then asserts something about the parsed mapping's keys or their count -- PyYAML's non-strict loader silently keeps the LAST of a duplicate key, so that combination cannot detect a duplicate-key defect. Parses the extracted script with `ast` rather than text search, so a phrase merely quoted in a string literal cannot trip it, and stays silent when a registered `add_constructor` already guards the load. Measured on gha#839: a sweep using exactly this shape reported 1 broken caller stub where the true count, under a duplicate-rejecting loader, was 5 |
| `no-interpreter-heredoc.py` | `PreToolUse` (Bash) | denies a heredoc whose body is the script an interpreter (for example python, py, node, Rscript, perl, ruby, bash/sh; also R, php, pwsh, zsh, dash, ksh, pypy) reads from stdin when that body contains a backslash or a backtick; a heredoc fed to anything else keeps the warn-only behaviour of `warn-heredoc-doubled-backslash.py`. The warning did not change behaviour (about 15 `python - <<'EOF'` heredocs in one 2026-10-05 session, one silently corrupting a LaTeX formula), and the remedy (Write tool to a scratchpad file, run by path) is always available, so the refusal is always satisfiable. Override: a real leading `ALLOW_INTERPRETER_HEREDOC=1` assignment or the hook's own environment. Tracked as #4298 |
| `warn-merge-left-deletions.py` | `PostToolUse, PostToolUseFailure` (Bash, Bash) | warns, never blocks, after a `git merge` or `git pull` whose output names the promisor remote, when no merge is in progress and tracked files are missing from the tree: it names the files and gives the recovery steps. A failed fetch in a partial clone leaves that state, and git's output does not say so (#6007) |
| `warn-branch-near-size-cap.py` | `PostToolUse` (Bash) | warns, never blocks, after the `git commit` that takes a branch past three quarters of the pull request size cap, and after the one that takes it over, so the split comes before the review rounds and not at the refused push ([#5359](https://github.com/Morrison-Lab/ai-config/issues/5359)) |
| `warn-untracked-in-behind-checkout.py` | `PostToolUse` (Bash) | warns, never blocks, when a `git status` reports the checkout behind its upstream (`[behind N]` in `-sb` form, `Your branch is behind` in long form, `branch.ab` in `--porcelain=v2 -b`) AND lists untracked files: those paths may already exist upstream, since a checkout that has not pulled shows them as untracked. The message names the commit count and the check (`git fetch`, then `git ls-tree -r --name-only origin/<branch> -- <paths>` or `git cat-file -e`). Measured 2026-10-07, when files uploaded through the GitHub web interface were reported as new (ai-config#4360). The behind count is only as fresh as the last fetch, so a never-fetched checkout reads up to date and stays silent. Fails open on any parse trouble |
| `warn-capped-search-hides-path.py` | `PostToolUse` (Bash) | warns, never blocks, when a `grep`, `rg` or `git grep` over two or more named paths is piped to `head`, the output fills the cap, and at least one named path shows no line, because that path was never reached and may still match; the note names the path and says to run the search again with `-l` or `-c`; see [`grep-is-not-coverage`](shared/workflow/grep-is-not-coverage.md) ([ai-config#4804](https://github.com/Morrison-Lab/ai-config/issues/4804)) |
| `no-dropped-image-mark-in-cloud.py` | `PreToolUse` (Bash) | in a claude.ai cloud session, denies a `gh` post whose body holds an exclamation mark directly before an opening square bracket, since GitHub access there removes the mark, in code too, and reports success (measured 2026-12-25). Images under `github.com/user-attachments/` pass. Link the image, or say in words what the pattern matches (#3975) |
| `no-unexplained-removal-in-pr.py` | `PreToolUse` (mcp__github__create_pull_request\|mcp__github__create_pull_request_with_copilot\|Bash) | denies opening a PR whose branch deletes a file, a cross-reference id or a public top-level function that nothing on the branch holds any more, until the PR body names each one or says `removed-content-ok: <reason>`. On `git push` it only adds a note. A move, a rename and a consolidation pass (#4717) |
| `warn-overlapping-open-pr.py` | `PreToolUse` (mcp__github__create_pull_request\|mcp__github__create_pull_request_with_copilot\|Bash) | warns, never blocks, when the PR a call opens changes mostly the same files as an open PR of that repository (at least 60% of the files that either one changes), and names that PR. Quiet when the body already names it. Two threads opened PRs for the same change three times on 2026-12-24 and 2026-12-25 (ai-config#7439, #7248). |
| `no-second-pr-for-issue.py` | `PreToolUse` (mcp__github__create_pull_request\|mcp__github__create_pull_request_with_copilot\|mcp__github__add_issue_comment\|Bash) | denies claiming an issue that an open PR already closes, and denies opening a PR whose body closes an issue that another open PR of that repository already closes, and names that PR (it does not read the Copilot tool's problem statement); a body that names the other PR passes. It reads the open PRs' own text, since GitHub links a closing keyword only on a PR into the default branch. See [`pr-on-claim`](shared/workflow/pr-on-claim.md) ([ai-config#5714](https://github.com/Morrison-Lab/ai-config/issues/5714)) |
| `no-backtick-in-unquoted-heredoc.py` | `PreToolUse` (Bash) | denies a heredoc opened with an unquoted delimiter (`<<EOF`) whose body holds an unescaped backtick, since the shell runs the span as a command and leaves its output in the text; that emptied every code span in 21 forge bodies. Quote the delimiter, escape the backtick, or write `$(...)` for a substitution you want, so the refusal can always be met. An opener inside quotes or a comment passes (#3230) |
| `warn-heredoc-doubled-backslash.py` | `PreToolUse` (Bash) | warns, never blocks, when a Bash-tool heredoc body or a `jq` filter carries a doubled backslash; on this Windows/MINGW64 transport a doubled backslash inside a heredoc body -- even with a quoted delimiter, which should be fully literal -- can arrive at the interpreter as a single backslash rather than surviving as typed (measured ai-config#1923; recurred ai-config#3362), which fails silently: a match/assert against the intended text fails and reads as a slightly-wrong anchor, or a regex/escape sequence written this way is silently corrupted with no syntax error. Warns rather than blocks because a doubled backslash destined for content that will itself be re-escaped downstream is a legitimate case this hook cannot distinguish from the mistake |
| `warn-glab-without-host.py` | `PreToolUse` (Bash) | warns, never blocks, when a host-sensitive `glab` subcommand (`api`, `issue`, `mr`, `ci`, ...) names no GitLab host (no `--hostname`, no host-qualified `-R/--repo`, no `GITLAB_HOST`/`GL_HOST`/`GITLAB_URI`/`GITLAB_URL` prefix or earlier export, no host-qualified positional such as `repo clone git.example.com/g/r`, not a `--help` run, and no `glab config get host` naming a non-gitlab.com host) and the working directory, after any earlier `cd` in the command, is not inside a git repo whose remote is a host other than gitlab.com or github.com. glab then falls back to its default host (gitlab.com) and answers "Unauthenticated" about the wrong server, which a session read as an expired token (ai-config#4387). Warns rather than blocks because gitlab.com can be the intended host and a profile-level `GITLAB_HOST` is invisible to the hook |
| `warn-permission-prefix-mismatch.py` | `PreToolUse` (Bash) | warns, never blocks, when a command starts with `VAR=val` assignments then `git` with a global option (`-C <path>`, `-c k=v`, `--git-dir`, ...) before the subcommand, and a `Bash(<prefix>:*)` allow rule in `~/.claude/settings.json`, `~/.claude/settings.local.json` or the project `.claude/settings*.json` would match the command with that option removed. Claude Code appears to match allow rules against the literal command prefix, so `ALLOW_UNREVIEWED_PUSH=1 git -C <path> push` likely misses `Bash(ALLOW_UNREVIEWED_PUSH=1 git push:*)` and the override was classifier-denied (one observation, 2026-10-07, Morrison-Lab/mlr; cause not isolated). For `-C` alone it suggests running from that directory; for other options it says dropping them would change what git does. Fails open. Tracked as #4351 |
| `warn-full-url-lab-link.py` | `PreToolUse` (Write\|Edit\|MultiEdit) | warns, never blocks, when an edit to a `.qmd` adds a full URL to a label on another lab site, in a repository that tracks `cross-site-xrefs.lua`, and names the `@site:label` short form (#6856). |
| `warn-github-math-macro.py` | `PreToolUse` (mcp__github__.*\|Bash) | warns, never blocks, when math in an issue, pull request, comment or review body uses `\operatorname`, which GitHub refused on 2026-09-08, replacing the whole formula with an error. Code outside math is skipped. Holds only macros seen to fail, since GitHub publishes no list (#3366) |
| `warn-raw-math-notation.py` | `PreToolUse` (Write\|Edit\|NotebookEdit) | warns, never blocks, when a write to a `.qmd`, `.Rmd`, `.tex`, `.md`, `.R`, `.Rd`, `.Rnw` or `.ipynb` file spells a math operator in raw LaTeX (`\mathbb{E}`, `\operatorname{Var}`, `\text{logit}`, ...) where the shared semantic macros library has a macro for it, and names the macro. Built-in patterns live in `scripts/lib/raw_math.py`, shared with the `scripts/check-raw-math.py` lint; both extend them with rules derived from the edited repository's macros library, found as the submodule whose `.gitmodules` URL is the macros repository. User directive 2026-10-02; tracked as #4221. |
| `warn-partial-validation-before-push.py` | `PreToolUse` (Bash) | warns, never blocks, when no clean run of `scripts/run-local-validation.py` covers the commit being pushed, read from the stamp that script leaves in the worktree's Git directory (ai-config#3698). That script derives the check list from `.github/workflows/validate.yml`, which is what `memories/preferences.md` means by taking the list from the workflow rather than from memory. The failure is not a session that skipped checking: it is one that checked repeatedly using whichever checkers the FIRST round happened to need, never widening the set while the diff moved on, so every run stays green and the green means less each time. Measured twice in one session (ai-config#3629, an invalid `\s` escape after ten rounds of re-running the tests and the ASCII check; then ai-config#3696, a lead-in count caught by a checker the session had never run). A session that ran checkers by hand gets a note naming them; any other push gets a shorter note recommending `run-local-validation.py --changed`, which narrows the slow hook test suites to the ones the branch reaches (ai-config#3533). A push inside a subagent gets the shorter note, since its payload carries the parent's transcript (ai-config#2496). Warns rather than blocks because the full sweep takes minutes and a claim commit or a one-character fix should not wait for it; blocking those would teach the operator to switch the guard off. |
| `warn-merge-without-cross-harness-review.py` | `PreToolUse` (mcp__github__.*\|Bash) | denies `gh pr merge`, `gh api -X PUT .../pulls/N/merge`, the GitHub MCP merge tool or MCP auto-merge when the transcript holds, after the last push, neither a cross-harness reviewer call nor the waiver's probe pass (every reviewer CLI attempted with any result or shown absent by a lone, unredirected `command -v` or `which` that exited 1, `opencode` attempted). A reviewer call is a non-sidechain, non-error Bash call whose command word is `codex`, `opencode`, `agy`, `gemini`, `cursor-agent` or `claude`, minus the session's own harness (Antigravity when `ANTIGRAVITY_AGENT` is set, Claude Code otherwise), with a first argument that is not housekeeping (`--version`, `--help`, `login`, `auth`, ...), or a `curl` POST to the OpenCode Go or Ollama Cloud chat endpoint. Loading a skill such as `dtc` or `dto` credits nothing; the CLI call it makes does. The merge gate in `shared/workflow/adversarial-self-review.md` needs a reviewer differing in both model and harness, and an `Agent` subagent or the CI `claude-review` workflow is Claude; merges reviewed only by Claude passed every guard on 2026-09-02 and again on 2026-10-08 (ai-config#3099). Merge and push recognition are reused from `warn-merge-without-fully-clean.py`, except its check-then-merge chain discharge, which says nothing about who reviewed. The hook warned until ai-config#5290, and the warning reached the agent only with the merge result (ai-config#4587); the verdict stays with `check-pr-fully-clean.py`. It also refuses a merge while a reviewer call this session sent to the background, directly or through a script the session wrote, has not finished and been read (ai-config#5621) |
| `block-merge-from-stale-plugin.py` | `PreToolUse` (mcp__github__.*\|Bash) | on a merge or auto-merge call, when this session's hooks run from a snapshot that is not the applicable ai-config `installPath` in `installed_plugins.json`, runs the installed snapshot's matching `PreToolUse` hooks on the same payload, and denies if any of them denies or cannot run. Hooks load at session start and a cloud session's SessionStart refresh then installs a newer snapshot, so the running merge gates can be weaker than the installed ones: on 2026-11-13 Morrison-Lab/mds#748 merged with no non-Claude read because the running cross-harness hook only warned (ai-config#5603). Silent when there is no record or the snapshot is current; a snapshot that predates this hook cannot run it |
| `warn-merge-without-fully-clean.py` | `PreToolUse` (mcp__github__.*\|Bash) | warns, never denies, when `gh pr merge N` (or the GitHub MCP merge tool) runs with no Bash call in the transcript that ran `scripts/check-pr-fully-clean.py N` (same `-R` when both name one) and showed the "is FULLY CLEAN" line (silence, an empty or backgrounded result never counts), after the last `git push`, or the whole command is exactly `[cd P &&] python3 [P/]scripts/check-pr-fully-clean.py N [-R o/r] && gh pr merge N ...` (one strict form, a newline allowed after `&&`); a `git push && check N` in one command credits the run as after the push, while a merge command that pushes first makes every earlier run stale; several runs in one command are each credited by the `<repo>#N is FULLY CLEAN` line naming them, and a run with a variable or missing number covers only the PRs the output names; a `{owner}/{repo}` placeholder repo matches any repo; also recognises `gh api -X PUT .../pulls/N/merge`. A "NOT fully clean" line vetoes. Measured 2026-10-08: two ai-config PRs were merged on `gh pr checks`, `mergeStateStatus` and a hand-parsed review verdict, and the instrument ran only afterwards (ai-config#4399). `no-unauthorized-merge.py` gates permission, `enforce-mwc-review-gate.py` gates the live review state, and neither ties the merge to the instrument run. Warns rather than denies because the transcript is a lossy witness (a clean run in a peer or resumed session, a push by another session) and a deny on an inference teaches an escape-variable reflex. Command position via `scripts/lib/shellcmd.py`, so an echoed, grepped or heredoc-quoted merge is inert. KNOWN LIMITS: a result carries no cwd, and a merge naming no PR number is discharged by any post-push clean run |
| `block-redo-denied-write-via-other-tool.py` | `PreToolUse` (mcp__github__.*\|Bash) | DENIES a GitHub write (comment, close, reopen, edit, merge or review, through `gh`, `gh api` or the MCP tools) whose issue or PR number and verb match a write the auto-mode classifier denied earlier in the transcript, until a typed user message after the denial names the number with a go-ahead word ("retry 1631") or the permission layer later let the same target and verb through. Closes the tool-switch gap in `remind-retry-before-declaring-blocked.py`, which keys on the identical command and only reminds: on 2026-11-08 a denied `gh api` close of gha#1631 and gha#1635 was redone through `mcp__github__issue_write` (ai-config#5121). A target with no parseable number records and denies nothing, so the reminder remains the fallback |
| `no-handoff-of-denied-action.py` | `PreToolUse` (mcp__claude-code-remote__create_session\|mcp__Claude_Code_Remote__create_session\|mcp__claude-code-remote__send_message\|mcp__Claude_Code_Remote__send_message) | DENIES a `create_session` `prompt` or `send_message` `message` that carries verbatim a command or tool input recorded as denied in a read of another session (a `permission_denials` entry, or the auto-mode classifier marker, in a `list_events`, `get_event` or `get_session` result), unless a typed user message after that read names both the action and the session. A prompt that quotes the user's earlier words is not a user message. The deny text states the rule and the one clearing move: report the denial and stop, or get an authorization naming both. On 2026-11-18 a parent started a second session to redo a child's denied `opencode run` and two merges, and its own transcript held no denial for a hook to key on (ai-config#5914). KNOWN LIMITS: a paraphrase that does not quote the action passes; fails open on an unreadable transcript or read result |
| `block-merge-without-clean-checker.py` | `PreToolUse` (mcp__github__.*\|Bash) | DENIES a PR merge (`mcp__github__merge_pull_request`, `gh pr merge`, `gh api -X PUT .../merge`, `curl -X PUT .../merge`; a GraphQL `mergePullRequest` is denied outright) unless it pins the full 40-hex head sha (`expectedHeadSha`, `--match-head-commit`, `-f sha=`, a body `sha`) AND the transcript holds the checker's own line `<repo>#<N> is FULLY CLEAN on HEAD <sha8>` for that repo, PR and a sha the merge sha starts with. The line comes from a `check-pr-fully-clean.py` run (no `echo`/`printf`/`cat`/`tee` in the command, not a subagent's); a relayed line (a user-role message or a message-reading tool's result) is never credited (ai-config#6831). A cloud session runs the checker itself (ai-config#4746). The line prints only on exit 0, so it is the exit status, and the sha tie makes a run from before a push, or made while a check was pending, fail to match. A "NOT fully clean" line in the same Bash result vetoes. No escape variable. Measured 2026-10-26: psw#354 (6ebf005) and gha#1239 (f450d6f) merged under a standing `mwc` with no exit 0 on the head, because `warn-merge-without-fully-clean.py` only warns, keys on the PR number rather than the head, and sees only Bash runs; `no-unauthorized-merge.py` gates permission and `enforce-mwc-review-gate.py` the live review state, and neither checks the instrument. KNOWN LIMITS: `enable_pr_auto_merge` and web-UI merges are not seen. With no readable transcript it runs the checker itself, from its own plugin root, and allows the merge only on exit 0 for the pinned head, with one more run under the out-of-quota waiver when OpenCode is a blocker (ai-config#7492) |
| `require-wwu-it-instructions.py` | `PreToolUse` (Bash\|Write\|Edit\|MultiEdit) | DENIES a Bash command or a Write, Edit or MultiEdit that touches cluster-job machinery (HTCondor tools, cluster heads, `CLUSTER_CI_ROOT`, `condor-batch`, `cluster-*.yml`, `.sub` files) until the transcript holds a read of `memories/wwu-cs-it-instructions.md`, and prints the instructions in the deny reason (Ezra, 2026-11-04: "you must always follow WWU CS IT's instructions exactly unless I say otherwise"; "reminder is not enough"). `hooks/`, `memories/` and `shared/` are exempt. No override variable. Fails open. |
| `no-remove-working-folder.py` | `PreToolUse` (Bash) | denies `git worktree remove` or `move`, `rm -r`, `rmdir` and `mv` of the session's working folder, or of a folder that holds it, since every later tool call is then refused until a lone `pwd` moves the shell; also protects the folder the session started in; see [`git-worktrees`](memories/git-worktrees.md) ([ai-config#7643](https://github.com/Morrison-Lab/ai-config/issues/7643)). `ALLOW_REMOVE_WORKING_FOLDER=1` overrides |
| `warn-blanket-worktree-force-remove.py` | `PreToolUse` (Bash) | warns, never blocks, when a Bash command force-removes a git worktree via a `\|\|` fallback (a plain `git worktree remove` chained to a forced retry) or inside a `for`/`while`/`until` loop. `skills/clean-worktrees/SKILL.md` step 5 says a removal refusal is a safety net signalling misclassification -- do not blindly `--force` it -- and a blanket fallback defeats that signal by forcing without reading why the plain attempt refused. Self-hit during a `clean-git` session on 2026-09-10, caught by `no-mistake-without-a-hook.py`. Warns rather than blocks because the skill documents one legitimate single-shot `--force` (a genuinely clean worktree that merely contains a submodule, which refuses with a different error) that this hook cannot distinguish from the mistake at command-text time; matches on the tokenized argv, not raw text, so a quoted or documented instance of the pattern cannot trip it |
| `warn-dupe-check-chained-to-create.py` | `PreToolUse` (Bash) | denies a tracker search and a create of the same object kind in one Bash call, where the check runs at the same instant as the action it gates and gates nothing (ai-config#4250); a list that ends in `> FILE` may feed the create, so that one spelling gets a note only. Detects one lexical shape only, which means its silence is evidence that two commands were not in one string and never that a dupe-check was consulted |
| `warn-status-read-after-pipe.py` | `PreToolUse` (Bash) | warns, never blocks, when an expandable `$?` sits in the segment immediately after a pipeline carrying no `pipefail`, so the status read belongs to the trailing formatter rather than to the command. Excludes single-quoted spans, heredoc bodies and `#` comments so the corpus's own documentation of the bug cannot trip it, which also means a `bash -c '...'` one-liner gets no warning |
| `warn-stderr-suppressed-then-parsed.py` | `PreToolUse` (Bash) | warns, never blocks, when a command both suppresses stderr (`2>/dev/null`, `2>>/dev/null`, or `2>&-`) and consumes its own stdout (piped, captured, or redirected), because silencing the one channel carrying a failure turns a diagnosable error into an empty result indistinguishable from a legitimately empty one (measured ai-config#2998) |
| `warn-verdict-line-filter.py` | `PreToolUse` (Bash) | warns, never blocks, when a review round is read through a verdict-line jq filter that drops non-blocking findings in the body and in the review-data JSON findings array (ai-config#3493, 2026-09-09) |
| `warn-recursive-search-cloud-mount.py` | `PreToolUse` (Bash) | warns, never blocks, on a recursive search (`find`, `grep -r`, `rg`, `fd`, `ls -R`, glob `**`) whose target path lies under a known cloud-sync or network mount (Google Drive `G:\My Drive`, `/g/My Drive`, OneDrive, Dropbox, Box, iCloud, or SMB UNC shares). Streaming and network mounts fault in and stream every folder touched across the network, which on 2026-09-28 (Morrison-Lab/mlr#10) caused machine-freezing lag and false-negative timeout truncations over `G:\My Drive\Texts 2` (1700+ folders). Points to `memories/course-repos.md` ('List a cloud-sync mount\'s top level before searching it') to list the top level first (`find ... -maxdepth 1`, `ls`, or a top-level index like `Texts_by_Title`) and descend only into needed folders |
| `flag-uncited-rebuttal.py` | `PreToolUse` (Bash) | warns, never blocks, when a PR/issue comment about to be posted disputes a finding whose most recently fetched citation named an external URL that no earlier `WebFetch`/`WebSearch` in the transcript touched -- ai-config#2070's wrong rebuttal, retracted two rounds later once the URL was finally fetched |
| `warn-claim-without-comments-read.py` | `PreToolUse` (Bash) | warns, never blocks, when `gh issue comment <N>` / `glab issue note <N>` posts a claim-shaped body ("claiming", "is working on this", "picking this up", "grabbing this", "please hold off") and no earlier command in the transcript read that issue's COMMENTS (`gh issue view <N> --comments`/`--json comments`, the same on `gh pr view` when the number is a PR, `glab issue view\|show <N> --comments`, `gh api .../issues/<N>/comments` or `.../pulls/<N>/comments\|reviews` GET, or a GitHub MCP `issue_read` with `method=get_comments`) -- a plain `gh issue view <N>` with no comments flag does NOT discharge it, since reading the body alone was the measured failure: Lacaedemon/sparta#1544 (2026-09-18), where a claim posted after reading only the issue's body missed a diagnosis already merged and an escalation already recorded in its comments, wasting the claim and a draft PR |
| `no-claim-over-other-dev.py` | `PreToolUse` (Bash\|mcp__github__add_issue_comment) | denies posting a claim comment, through `gh issue comment`, `gh pr comment`, `gh api` or the MCP tool (one that opens as a claim, such as "Claimed: working on this now", `claim-pr`'s working-on-it and hold-off form, or the retired standalone back-off-until-done form), and only warns when it cannot read the body, on an issue or PR another developer holds: assigned to them, a PR they opened, an open PR of theirs that closes the issue, or a live claim of theirs from the last 14 days that no later comment released; it reads comment text through `scripts/lib/claim_text.py`, and `ALLOW_CLAIM_OVER_OTHER_DEV=1` clears it for a deliberate handoff (ai-config#6386) |
| `require-agent-disclosure.py` | `PreToolUse` (mcp__github__.*\|Bash) | denies a `gh`/`glab` command (ai-config#5856) or an MCP comment call (ai-config#4966; a bare `@claude review` or `/review` is not exempt, and the harness footer may follow the marker, ai-config#3759), that posts a forge comment without the agent-disclosure marker -- such a comment carries the account holder's own login and reads as `type: User`, indistinguishable from one they typed. Three verdicts, not one: the marker is missing, the body is somewhere the check cannot read (`--editor`, `$BODY`, a file not yet on disk) so it adds a note rather than denying, or the body discloses with the robot emoji, which `check-pr-fully-clean.py` matches as a review-body marker |
| `flag-uncounted-comment-claims.py` | `PreToolUse` (Bash) | warns, never blocks, on a `gh pr comment`/`gh issue comment`/`gh api .../comments` body about to post an unverified count (`grep -c`/`wc -l`-shaped discharge) or a hand-typed enumerated list of hyphenated identifiers with no deriving command beside it in the body or elsewhere in the same Bash call -- `remind-brief-premises.py`'s cardinality/enumeration heuristic extended to forge-comment bodies, since that hook's own PATH clause is anchored to this corpus and a comment can be about any repo (ai-config#2377's sparta file-list incident); also on a comment or a new issue that says what one of this corpus's files contains when the session never looked at that file, by `remind-brief-premises.py`'s own check (ai-config#1982, #3150) |
| `flag-unmeasured-timestamp.py` | `PreToolUse` (^Bash$\|^Write$\|^Edit$\|^NotebookEdit$\|mcp__github__.*) | warns, never blocks, when a `gh pr comment`/`gh issue comment`/`gh pr review`/`gh api .../comments` body, or an MCP comment tool body, or a `Write`/`Edit`/Bash append to a session notebook (`session-*.md`) or memory file (`memory/*.md`), about to execute states a Pacific clock time (or `ish` suffix) and no clock read appears in the transcript since the current turn began, or the stamp runs ahead of the harness's injected reading (ai-config#2900, #2903, #2947) |
| `flag-self-authored-verdict-echo.py` | `PreToolUse` (mcp__github__.*\|Bash) | warns, never blocks, when a forge comment about to post or be edited (read from `--body-file`, an inline `--body`, or the heredoc that writes either) classifies as a NOT-CLEAN verdict by `scripts/check-pr-fully-clean.py`'s own `classify_verdict()` while carrying ARD disposition vocabulary that no negator or hedge grammatically reaches (bounded by `flag-clean-claim-over-findings.py`'s own `_ATTACHES`, and by BRACKETED asides blanked from the window first, so a negator in a neighbouring clause does not silence it and a negator inside a parenthetical does not govern the sentence -- a comma span is blanked from the connector only, because its extent is a guess and the wrong guess deletes the sentence's own subject, so a negator inside a lone comma appositive is an accepted miss: ai-config#3947) and no `review-data:` payload of its own; the three MCP surfaces a review is SUBMITTED through are subtracted in the script, so a formal not-clean review SUBMITTED through one of them is left alone (a fallback self-review posted as a plain comment still warns --- ai-config#3938) --- the shape of a reply that ANSWERS findings rather than a review that states them, which on Morrison-Lab/mln#49 gave its own author a standing not-clean verdict (unsupersedable per ai-config#2274) on a head with 14 check runs green and a live clean review verdict; blockquoting the echoed line and wrapping it in a backtick code span were both measured and neither exempts it, so the message says to describe the call rather than reproduce it; also warns when the body has its own `### Verdict` heading and `classify_verdict()` reads no verdict in it, since such a self-review posts and never counts (ai-config#2435) |
| `flag-unmeasured-digest.py` | `PreToolUse` (mcp__github__.*\|Bash) | warns, never blocks, when a body about to leave through `gh` (a comment, or an issue or PR being created or edited), `glab` (`-d`/`--description`), an MCP comment tool, or a `cat >>` append to a session notebook or memory file cites a digest-shaped token -- 7 to 64 hex characters bounded on both sides with at least one `a`-`f`, at a canonical length (32/40/64), truncated with an ellipsis, or near a boundary-anchored digest word -- that no prior `user` transcript record contains as a prefix, so a legitimate abbreviation of a measured hash stays quiet while an invented one does not. Reads the body from `--body-file`, `-b`, `-F`, `-d`, or a heredoc in the same command (ai-config#3779). Carries a second, independent surface for a **pinning argument** -- `expected_head_sha`, `expectedHeadSha`, or `--match-head-commit` -- which needs none of the digest shaping above, since the flag already establishes the value is a commit SHA, so it warns on any such value the transcript never observed and names the padded prefix where one was. Matched against shell **words** after heredoc and comment stripping, so a `--body` that merely quotes a pin is prose rather than a pin, and evaluated independently of any body with no fire-once sentinel, since a pinning SHA cannot legitimately originate outside the session (ai-config#3392). Also warns on a GitHub link to a comment, review, run or job whose id no tool result or user message holds (ai-config#3781) |
| `flag-unread-commit-citation.py` | `PreToolUse` (^Bash$\|^Write$\|^Edit$\|^NotebookEdit$\|mcp__github__.*) | warns, never blocks, when a forge comment/review body about to post, or a `Write`/`Edit`/`NotebookEdit` to a non-scratch prose file (`.md`/`.markdown`/`.txt`/`.rst`/`.qmd`/`.rmd`/`.ipynb`), cites a commit SHA and no command reading that commit (`git show`/`git diff`/`git cat-file -p`/`git log -p`/`gh api .../commits/<sha>`/`gh api .../pulls/N/commits`/`mcp__github__get_commit`) appears in the transcript since the current turn began -- a `git log --oneline`, or a `git show -s`/`--stat` printing no patch, does not count, nor does a position-report phrasing ("pushed at `X`", "MERGED (squash, `X`)") that reports the artifact's own state rather than asserting what the commit did (ai-config#3471); in a project thread it reads the thread's own call record, and is silent without one and for a subagent (ai-config#7993) |
| `flag-unsourced-term-attribution.py` | `PreToolUse` (Write\|Edit\|NotebookEdit) | warns, never blocks, when new content pins a term-and-year to an unread document file |
| `flag-partial-put-to-resource-root.py` | `PreToolUse` (Bash\|mcp__claude-in-chrome__javascript_tool) | warns, never blocks, when a PUT targets a REST resource ROOT (`/api/v<n>/<collection>/<id>` with no further path segment) and the call does not snapshot and diff the whole resource around it -- an API may treat omitted fields as "leave alone" or as "clear", and both return 200 (ai-config#3935) |
| `warn-browser-without-route-check.py` | `PreToolUse` (mcp__Claude_Browser__navigate\|mcp__Claude_Browser__preview_start\|mcp__computer-use__request_access\|mcp__remote-devices__Claude_Browser__navigate\|mcp__remote-devices__Claude_Browser__preview_start\|mcp__remote-devices__.*request_access) | warns, never blocks, on the first browser call (or its `mcp__remote-devices__` cloud-session twin) since the last user message (a navigate, a `preview_start` with a `url`, or a `request_access` naming Chrome, Safari, Firefox, Arc, or Edge) when the transcript since that message shows no route search (WebFetch, WebSearch, ToolSearch, or a Bash command containing `mcp list`, `command -v`, `which `, `--help`, or `gh api`); navigation to localhost, 127.0.0.1, `*.localhost`, `file://`, and `_site/` paths is exempt as a render check. The message points at [`browser-last-resort`](shared/workflow/browser-last-resort.md) and asks for the CLI, MCP, or API route checked, or why none fits (ai-config#4461) |
| `warn-stale-issue-edit.py` | `PreToolUse` (Write\|Edit\|NotebookEdit) | warns, never blocks, when an issue-driven `Write`/`Edit` has no fresh VIEW_ISSUE and remote/default-branch check after the request that named the issue, or when the latest view shows the issue closed. It speaks once per issue and per state of those checks (ai-config#6396). Inside a subagent it reads that agent's own transcript, so the issue is the one its brief names (ai-config#3026) |
| `flag-conflict-with-base.py` | `PreToolUse` (Bash) | warns, never blocks, before a `git push` that sends a branch conflicting with the default branch of the remote it pushes to, naming the conflicting files: resolving such a conflict toward the branch can put back text that a merged PR removed; reads the base's current commit from the remote without moving any ref, so `--force-with-lease` keeps its protection; skips a push of the base itself, and stays silent when git cannot answer ([ai-config#3174](https://github.com/Morrison-Lab/ai-config/issues/3174)) |
| `warn-new-line-breaks-on-push.py` | `PreToolUse` (Bash) | warns, never blocks, before a `git push` carrying newly-added Markdown lines that violate semantic line breaks against the default base branch (e.g. `origin/main`), naming the file and line to fix before pushing; in a repo with no copy of the checker whose workflows run gha's check, uses the copy bundled here (ai-config#3747) |
| `warn-definition-by-action-on-push.py` | `PreToolUse` (Bash) | warns, never blocks, before a `git push` whose commits add or change a `.qmd` definition div that says what its term does ("assigns", "maps", "returns" before any "is"), with the same check as `scripts/check-definition-divs.py predicate`; untouched divs are not reported (mcs#458) |
| `warn-new-line-breaks-on-edit.py` | `PreToolUse` (Write\|Edit) | warns, never blocks, before a `Write`'s full `content` or an `Edit`'s `new_string` composes a `.md`/`.markdown` prose line packing more than one sentence/clause onto one line -- catches the violation at composition time, ahead of `warn-new-line-breaks-on-push.py`'s own push-time check. Reuses that hook's target-repo checker resolution via the same sibling-import pattern, including the bundled copy for a repo that runs the check only in CI |
| `flag-positional-figure-in-commit-message.py` | `PreToolUse` (Bash) | warns, never blocks, when a `git commit` message about to be written states a positional figure about text --- "13 lines above", "39 lines below", "77 lines earlier", "~130 lines later" --- since a commit message is permanent history and the count is re-derived by nobody: true when typed, false as soon as anything above it changes. The warning says to DELETE the number rather than correct it, naming the target instead of counting to it. Measured on this repository's own history (2026-09-03, roughly 2400 commits): 14 occurrences across 13 commit messages, every one decoration. A bare `N characters`/`N chars`/`N words` with no positional word is deliberately NOT matched --- that shape appears in 53 commits, overwhelmingly legitimate measured facts such as a context budget or GitHub's comment cap, of which 3 also carry a positional figure and so fire on that arm anyway. A `\d+-to-\d+ range` arm was measured and dropped: its only match in the whole history was a misfire |
| `guard-slide-major-tag.py` | `PreToolUse` (Bash) | refuses a `gh workflow run slide-major-tag.yml` dispatch when `git diff <tag>..origin/<default>` adds a job-level or workflow-level permission to a reusable workflow (`workflow_call:` in its `on:` block), other than a key some job in the tag's version of that workflow already requests at that level or higher, or a workflow absent at the tag that no other workflow names (ai-config#5414). A called workflow job cannot request permissions that its caller does not grant, so sliding the tag breaks every un-updated consumer with `startup_failure` (as in Morrison-Lab/gha#830 breaking ucdavis/bcs#966). The remedy is to land caller grants in every consumer first, then slide. Clearable with `ALLOW_BREAKING_SLIDE=1` |
| `flag-clean-claim-over-findings.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a reply states a clean-claim phrase (`Ready for merge`, `Verdict: Clean/Approved/Ready`, ...) and, earlier in the same transcript, a review body fetched by an actual review-fetch call (or a saved-and-reread body) was scored -- via `check-pr-fully-clean.py`'s OWN `classify_verdict()`/`_unresolved_finding_pattern()`, not a re-derived heuristic -- as stating a clean verdict while still carrying an unresolved finding (Morrison-Lab/ai-config#3578: a session read exactly such a body and reported the round "Ready for merge", reading the verdict line and not the findings list -- backwards per `fully-clean.md`, whose test is the ABSENCE of findings). Only the MOST RECENT such hazard is consulted. Discharged when the reply itself acknowledges findings vocabulary, or when `check-pr-fully-clean.py` has already been run for that PR (reusing `no-handrolled-verdict-parse.py`'s own `checked_prs()`). Deliberately narrow so a message merely quoting `Ready for merge`/`### Verdict` while discussing this rule cannot self-trigger: no hazard is ever recorded from a local file read, and a backtick-quoted mention of the phrase is stripped before matching. A third discharge path, beyond the reply acknowledging findings and the checker having been run: a later review fetch of the same PR coming back genuinely clean supersedes the hazard, which is what keeps the guard quiet through the ordinary fetch, fix, re-fetch, report loop. |
| `no-mutation-in-read-only-reviewer.py` | `PreToolUse` (Bash\|Write\|Edit\|NotebookEdit) | blocks mutating git commands (`commit`, `checkout`, `switch`, `restore`, `stash`, `merge`, `reset`, `rebase`, `revert`, `clean`, `add`, `stage`, `pull`, branch/tag mutations, `push`) and write tools in read-only personas (`adversarial-reviewer`, `Explore`, `Plan`), preventing shared checkout or stash contamination (Morrison-Lab/ai-config#3612, citing #3602 and #3584); clearable with `ALLOW_READ_ONLY_MUTATION=1` |
| `warn-cross-drive-toolchain-move.py` | `PreToolUse` (Bash\|PowerShell) | warns, never blocks, when a relocation verb (`robocopy`, `xcopy`, `rsync`, `Copy-Item`, `Move-Item`, `cp`, `mv`, `wsl --import`/`--move`) at a command position moves a package library, depot, or VM/container disk image across two drive letters (except the `wsl --import`/`--move` arm, which needs neither a second drive nor a recognised toolchain path -- the verb supplies both -- and whose SOURCE file is exempt from the backup narrowing as well, so an export into a backup directory does not silence the import beside it) and no media-type query (`Get-PhysicalDisk`, `Get-Disk`, `lsblk ... ROTA`, `smartctl`) appears earlier in the session or in the same command. A size-ranked "free space on `C:`" sweep moved a 7.7 GB Julia depot, a 14 GB R library and (next) a 19.5 GB WSL2 `ext4.vhdx` from an NVMe SSD onto a 7200rpm platter, where random small-file reads run roughly two orders of magnitude slower and NOTHING FAILS to say so. Narrowed four ways so it cannot cry wolf on the copies an HDD is the right destination for, or on commands that move nothing: a cross-drive copy naming no toolchain path is silent (documents, media, game installs), and so is one whose path tokens name a backup, archive, snapshot or cold-storage location, even when the source is a depot. Path tokens and rehearsal flags come from the relocator's OWN command segment, so a size survey chained to an unrelated move neither warns nor names the directory it merely measured; every relocation verb in the command is considered, not just the first; and a rehearsal (`/L`, `-WhatIf`, `rsync -n`) is silent. Direction is deliberately not inferred -- the note asks which of the two named drives is the SSD rather than asserting one |
| `warn-irreplaceable-under-cache-label.py` | `PreToolUse` (AskUserQuestion) | warns, never blocks, when an option's LABEL promises reversibility (`cache`, `temp`, `regenerable`, `disposable`, "safe to delete") while the same option names irreplaceable storage -- a VM or WSL disk image by extension (`.vhdx`, `.vmdk`, `.qcow2`), `ext4`, a named docker volume, `pgdata`, or a home directory -- or names `uncommitted` work, the one entry that is not storage. An option labelled "Clear its caches only" bundled a Temp directory, an npm cache, browser caches and ollama models with a WSL2 distribution's 26 GB of storage, and was approved: the label is the part that carries consent, so the approval was uninformed even though the description listed the item honestly. Keyed on disk-image extensions and volumes and never on the bare words `docker`, `container`, `image`, `wsl` or `vm`, so "clear the Docker build cache" -- a correct, common phrase -- stays silent; the reversible word is read from the label alone, so an option whose description merely mentions a cache does not fire. Polarity is checked per sentence: an option that NAMES an irreplaceable item in order to say it is safe ("your ext4.vhdx is untouched") is silent, unless something destructive is said about that item first in the same sentence ("purges the ext4.vhdx, leaving Windows files unaffected") |
| `warn-bash-command-for-powershell-user.py` | `Stop` | interrupts the stop once per turn so the agent reads the warning (`agent_notice.stop_notice`), when a reply hands the user a fenced command carrying a construct Windows PowerShell 5.1 cannot run (`&&`, `\|\|`, an MSYS/Unix absolute path, an inline `VAR=value command` prefix, `2>/dev/null`, a bash heredoc) while the session's environment brief says their shell is PowerShell. A command in a fenced block is addressed to the USER'S shell, which is a different program from the one the Bash tool runs. The hard part is separating a command handed over from one QUOTED while explaining a failure, and prose framing provably cannot do it -- retrospective wording marks the true positive and the false ones identically, because a message can hand over a command and discuss a failure in the same breath, so suppressing on it would remove the only real incident. The separation is done on the block's SHAPE instead: at most 8 non-blank lines, no shell prompt, no non-shell language tag, with `PROMPT` carrying almost all of that load. Evidence is deliberately stated as constructed rather than harvested: the corpus under `~/.claude/projects` holds ONE genuine incident (3 firings, 0 false positives across 500 in-scope assistant messages), which establishes only that the matcher is quiet on the other 13 fenced messages in it -- the real evidence is the suite's built negatives (a Dockerfile `RUN` line, a Make recipe, a git alias, a CI step, a `user@host:~$` session, a heredoc named in a comment), every one of which fired against the first implementation. The language tag is used ONLY to exclude (`json`, `dockerfile`, `console`, ...) and never to include, since the harness tells you to tag runnable blocks ```bash for the Run button; a block tagged `powershell` containing `&&` is the bug itself. Known limits include an UNTAGGED build/CI body and any command meant for a remote host or container shell |
| `no-binary-file-read.py` | `PreToolUse` (Bash) | warns, never blocks, when `cat`/`head`/`tail`/`less`/`more` is applied to a path argument that exists on disk and whose first ~8KB contain a NUL byte -- a whole-file read of a binary file, which dumps raw bytes into the conversation for no benefit. A session `cat`'d a Windows executable to identify it and got roughly 10KB of binary garbage in return. `strings` is deliberately NOT flagged -- it is the correct tool for exactly this case -- and `head -c N`/`tail -c N` (a BYTE bound) are exempt as an already-bounded read; `-n` (a LINE count) does not exempt, since a binary file with few newlines can still dump its entire contents under `-n 5`. An extension match (`.exe`, `.png`, ...) flags a file on its own, with no sniff; the NUL sniff decides only for a file whose extension is not on that list. A path argument is resolved the way the shell would resolve it: a leading `/` is absolute regardless of host OS, an MSYS/WSL drive spelling (`/c/...`, `/mnt/c/...`) is translated to native form on Windows, a redirection target (`> out.bin`) is excluded, and a matched glob is expanded rather than silently missed like an unmatched one. Degrades silently on a missing file, a permission error, a directory, an unmatched glob, a device/pseudo-filesystem path (`/dev`, `/proc`), or a command it cannot parse (ai-config#3771) |
| `no-credential-file-read.py` | `PreToolUse` (Bash\|Read) | denies the Read tool, or a Bash reader (`cat`, `sed`, `base64`, ...), on a credential file such as `~/.netrc`, `~/.config/canvas/*` or a private SSH key, also inside `bash -c`, `eval` or after `cd`; a reader inside `$(...)` passed to another program is allowed, unless `echo` or `printf` prints it. Override: prefix the Bash command with `ALLOW_CREDENTIAL_READ=1`; the Read tool has none (ai-config#4780, #5443) |

For agent-independent monitoring across all projects and sessions, install the
user service after the hook files are installed:

```bash
python3 scripts/install-pr-monitor.py
```

The service polls every open GitHub PR and GitLab merge request authored by the
authenticated user every two minutes, through whichever of `gh` and `glab` is
installed.
It does not depend on Claude, Codex, Gemini, or a project session
remaining open. If a user systemd bus is unavailable, the installer starts the
monitor immediately and installs an equivalent per-user cron `@reboot` entry.
The service runs the script at `~/.local/share/ai-config/hooks/`.
From a clone, the installer makes that a link to the clone's own script, so a `git pull` updates it.
From a linked worktree or a plugin cache, which can disappear, it is a copy, with the modules that the script imports beside it.
A running monitor stops when its script changes, and the service starts it again with the new code ([#3857](https://github.com/Morrison-Lab/ai-config/issues/3857)).
Under the cron entry, which runs only at a restart of the computer, the next prompt of an agent session starts it.

On Windows the same command registers a Task Scheduler job
(`ai-config-pr-monitor`, every five minutes) instead of systemd/cron, and
`python3 scripts/install-pr-monitor.py --status` / `--uninstall` manage it.
On Windows the task runs the clone's script by its path, with no link.
The task inherits your user environment and runs only while you are logged
on, so sleep and logout pause polling --- acceptable for a secondary backstop
host ([#2082](https://github.com/Morrison-Lab/ai-config/issues/2082)), not
for a primary one.

### Writing a warn-only hook: make the warning reach the agent

A warning only works if the agent reads it, and two of the obvious channels do not reach the agent.

- A `Stop` hook's `reason` is read **only** alongside `"decision": "block"`.
  Emitted by itself it prints valid JSON that reaches nobody.
- A `systemMessage` is shown to the **user** and never to the model.
  A hook whose only output is `systemMessage` warns the person watching, and cannot change what the agent does next.

Either way the hook runs, exits 0, and its tests pass if they only assert that *something* was printed.
A detector that fires where nobody can act on it is indistinguishable from one that never fires, which is the worst possible defect for a guard.

The second trap was this README's own advice until [ai-config#4796](https://github.com/Morrison-Lab/ai-config/issues/4796).
It said to "emit `systemMessage`", and 19 registered hooks did, every one of them addressed to the agent ("your message says ...").
On 2026-10-27 `require-stopping-point.py` fired on every closing reply of an lds session that never said whether it was done.
The agent saw none of those warnings, so the user had to ask "session done?" and then "why didn't you say so before?", exactly as in [#4308](https://github.com/Morrison-Lab/ai-config/issues/4308).
[PR #4322](https://github.com/Morrison-Lab/ai-config/pull/4322) had turned that hook from blocking to warn-only on the premise that `systemMessage` alerts the agent.
It does not.

The channels that do reach the agent:

- **`Stop` / `SubagentStop`:** `{"decision": "block", "reason": ...}`, or `hookSpecificOutput.additionalContext` (as `no-unread-issue-claim.py` does).
  Use `scripts/lib/agent_notice.py`'s `stop_notice(payload, message, hook)`.
  It blocks at most once per hook per turn, and never while `stop_hook_active` is set, so a warning can never hold a session in a loop.
  When it does not block it falls back to `systemMessage`, so the user still sees the note.
- **`PreToolUse` and the other tool and prompt events:** `hookSpecificOutput.additionalContext`, which the model reads without the tool call being denied.
  Use `agent_notice.context_notice(message)`, which also keeps a `systemMessage` for the user.

So when adding a warn-only hook:

- emit through `agent_notice`, and confirm by reading the printed payload rather than by checking that output is non-empty
- have its test assert the payload **shape**: the `decision`/`reason` of a `Stop` hook, the `additionalContext` of a `PreToolUse` hook.
  `bool(out)` cannot tell a surfaced warning from a discarded one
- mutation-check it: replace the `agent_notice` call with a bare `systemMessage` and require the suite to fail

`scripts/check-hook-output-shape.py` is a hard gate enforcing this on every run.
It verifies that no warn-only hook emits `reason` alone, that every `Stop` hook can emit `decision: block` or `additionalContext`, and that every warn-only `PreToolUse` hook emits `additionalContext`.
A `systemMessage` alone satisfies neither rule.
It also checks that the test suites inspect the payload shape rather than non-empty output.
It reads an `agent_notice` import as emitting what that helper emits.

The `PreToolUse` half was added after `flag-cd-into-main-checkout.py` shipped
printing its warning to stderr and exiting 0
([#3068](https://github.com/Morrison-Lab/ai-config/issues/3068)).
On exit 0 stderr reaches the `--debug` log alone, and `PreToolUse` plain stdout
is not surfaced either, so the guard fired correctly and warned nobody.
A hook with *neither* channel used to fall through both rules above: the
`Stop` rule does not apply, and the test-side rule only inspects hooks that
already emit one of the two.
`UserPromptSubmit` is deliberately out of scope, since its plain stdout is
added to the context.
"Warn-only" here means the hook neither emits a blocking decision nor exits
with status 2, matching the derivation in that issue:
a `PreToolUse` hook that exits 2 denies the tool call and has its stderr fed
back to Claude, so it already has a surfaced channel and the rule leaves it
alone.
The exemption is deliberately narrow, because writing a non-zero status
somewhere does not show that a hook blocks.
It reads status 2 alone, since every other non-zero status is a non-blocking
error and the near-universal "bail out on an unreadable payload" branch would
otherwise exempt almost every hook.
It ignores a status raised inside an `except` handler, which reports that the
hook itself broke rather than that it denied a tool call.
And it reads literal statuses only, since `sys.exit(main())` passes a computed
one.

The `except`-handler narrowing keys on the handler and nothing wider, so an
error-path `return 2` written outside one still reads as a block and exempts
the hook.
Measured against the shipped checker on 2026-09-04, `blocks_by_exit_2` returns
`True` for `if not path.exists(): return 2` and `False` for the same statement
inside an `except` clause.
Exactly one registered hook writes a literal status 2, and it is
`flag-stale-adjacent-comment.py` inside an `except OSError` clause,
so the exit-2 route exempted no registered hook when this was measured
(2026-09-04).
A hook that emits a blocking `decision` is exempt through the other arm of
the same condition, which this narrowing does not touch.

- **Do:** give a warn-only `PreToolUse` hook
  `hookSpecificOutput.additionalContext`, and confirm it by reading the
  printed payload.
- **Don't:** treat an error-path `return 1` as a blocking channel --- the
  checker reads status 2 alone.

A second hard gate covers how a hook finds its own files.
`scripts/check-hook-file-resolution.py` refuses `os.path.abspath(__file__)` and
the other lexical spellings (`normpath`, `relpath`) across
`hooks/*.py` and `plugins/ai-config/*.py`, including a test suite resolving its
`sys.argv` subject.

So when adding a hook, resolve its own path with `os.path.realpath(__file__)`
(or `Path(__file__).resolve()`), never `abspath`.
`abspath` collapses `..` as text without consulting the filesystem, and this
repo's `.claude/skills` is a symlink to its own `skills/`, so a hook reached
through that link, as a since-removed plugin did, computes its directory as
`<checkout>/.claude/hooks` --- a directory that exists and holds only
`session-start.sh`, none of the Python hooks a sibling import would look for.
A fail-closed guard then denies every command it can no longer classify, and a
fail-open one silently runs without its sibling's helpers.
See `memories/hook-lessons.md` and ai-config#2981.

A **`PreToolUse`** hook that emits **both** channels should gate its
`systemMessage` on `ANTIGRAVITY_AGENT` being unset.
The event decides this, and the adapter is where to read it off.
`plugins/ai-config/claude-hook-adapter.py`'s `PreToolUse` branch prints
`hookSpecificOutput.additionalContext` to stderr as `Warning from <hook>: ...`
and separately prints every collected `systemMessage` as
`claude-hook-adapter [allow]: ...`, so a `PreToolUse` payload carrying both
prints the warning twice there.
Its `Stop` branch instead collapses the two into one, taking the first channel
present through
`msg = hook_out.get("systemMessage") or hook_out.get("additionalContext") or nested_context`
and appending a single entry, so a warn-only `Stop` hook carrying both
surfaces its warning once and owes no gate.
A hook emitting one channel alone is unaffected on either event.
Driving the shipped adapter with a synthetic hook that emits both channels
returns those two stderr lines for a `PreToolUse` payload and the single
`{"systemMessage": ...}` object for a `Stop` payload (measured 2026-09-04).
Nothing enforces the gate, and several registered `PreToolUse` hooks do not
yet carry it.
That census is derived over the hook list rather than recalled ---
registered scripts whose source names both channels and never *gates* on
`ANTIGRAVITY_AGENT`.
It keys on the channels rather than on the event, so a `Stop` hook can appear
in its output without owing the gate;
`flag-config-deletion-without-ref-check.py` is registered under `Stop` alone
and is there for that reason.
Read the membership off the query below rather than off this paragraph, and
check each name's registered event before acting on it.
No sentence here states the count, because a tally in prose goes stale on any
unrelated hook addition, and this one went stale twice in two days
(output pasted below the snippet, measured 2026-09-04):

```python
import pathlib, sys
sys.path.insert(0, "scripts/lib")
from hook_list import read_hook_list
d = read_hook_list("hooks/hooks.json")
s = {h["script"] for e in d["hooks"].values() for g in e for h in g["hooks"]}
print(sorted(x for x in s if (pathlib.Path("hooks") / x).is_file()
             and all(k in (pathlib.Path("hooks") / x).read_text()
                     for k in ("additionalContext", "systemMessage"))
             and 'environ.get("ANTIGRAVITY_AGENT")' not in
                 (pathlib.Path("hooks") / x).read_text()))
# ['flag-add-a-outside-pathspec.py',
#  'flag-config-deletion-without-ref-check.py', 'no-fable-subagent.py',
#  'no-underived-required-check.py', 'warn-stale-review-diff-base.py']
```

The test is the gating **expression**, not the bare name, and the difference
is not cosmetic.
Keying on the name alone counts a hook that merely *mentions* the variable ---
`warn-stale-review-diff-base.py`'s own docstring says it lacks the gate ---
so the disclosure would delete that hook from the census disclosing it.
That is what happened here: the name-keyed query printed two names under a
paragraph naming three.

- **Do:** gate a `PreToolUse` hook's `systemMessage` whenever the same payload
  also carries `additionalContext`.
- **Do:** key a census like this one on the expression that does the work, and
  paste the output beside the query.
- **Don't:** state the gate as repo-wide fact, or read the census off the
  prose --- re-run the query and check each name's registered event, since
  only its `PreToolUse` members warn twice under Antigravity.
- **Don't:** gate a warn-only `Stop` hook --- the adapter's `Stop` branch
  picks one channel through an `or` chain, so only a `PreToolUse` payload
  carrying both warns twice.
- **Don't:** key it on a bare identifier --- prose about the absence of a gate
  reads as the gate itself.

### A guard's prescribed remedy is a claim about every other guard

A blocking hook usually tells you how to comply: state the pending work,
re-run the query, name the input.
That sentence is not advice about the world --- it is an assertion that the
form it prescribes trips nothing else, and nothing in this repo checks it.
The hooks are written one at a time, by whoever met the failure that motivated
one, and several bind the same event.
So two of them can be individually correct and jointly unsatisfiable.

Measured 2026-09-24, on two `Stop` hooks that both read the reply text.
`no-incomplete-check-enumeration.py` prescribes its remedy by example:

> `"13 pass, 5 pending"` trips nothing

`no-stale-pr-status.py`'s `RX_ASSERT` matched `13 pass` inside that exact
string, so writing the form the first hook asks for produced a block from the
second.
The trap is that the block reads as a finding about the reply rather than as a
collision, and conceding it means retracting a claim the evidence supports ---
see [`challenge-the-assignment`](shared/workflow/challenge-the-assignment.md)'s
"A guard's own blocking message" shape.
The fix was on the second hook: a bare count alongside a disclosed pending
state is now exempt **on the branch that fires when a query returned a
failing state**, and its message names the sibling by file, so a reader who
meets the collision again is pointed at the rule rather than left to
re-derive it.
That scope is the whole of it, and an earlier revision of this paragraph
stated the exemption without it (round 8, finding 6).
"Disclosed" is narrower than it first reads, too.
A state the message names outright --- not fully clean, still failing, not a
clean stopping point --- exempts on its own, because none of those phrases
has a sense that is not about the work.
The pending vocabulary does: `pending`, `queued`, `in progress`, `in flight`
and `still running` are ordinary English about anything at all, so each needs
a count or a check noun beside it before it discloses anything about a check.

It is narrower in a second way, added in round 14: the disclosure has to be
affirmative and non-zero.
A denial names the same vocabulary --- "0 checks queued", "no checks
pending", "checks pending: 0" --- while asserting the opposite of a
disclosure, so reading one as exempt switches the guard off on exactly the
clean claim it exists to surface.
The negator is looked for on both sides of the phrase and never inside it,
which is what keeps "not yet clean" working while "checks pending 0" does
not.
The trailing side has to be ANCHORED to the phrase, though: scanning the rest
of the clause let "3 checks pending with zero drama" read as a denial, so a
progress report that disclosed pending work was silenced by the second half of
its own sentence (round 15, finding 3).
What keeps that case out is not the connector list but the COPULA: a word may
sit in front of the negator only when a copula follows it, so "pending today
are none" is a denial and "pending with zero drama" is not.
Round 16 attributed it to the list instead, which reads as a reason to keep
enumerating (round 17, finding 6).
The list itself is a colon, an equals sign, an opening paren, a run of hyphens
of any length, and the two Unicode dashes.
The run is unbounded because spelling it as exactly two missed this corpus's
own dominant spaced dash by a factor of eight: counted at `7b9fb345`, the
merge base for this change, over its 746 tracked `*.md` files,
`grep -hoE ' --- '` returns 9604 and `grep -hoE ' -- '` 1200.
The count is taken at a commit rather than in a working tree because
documenting the ratio adds dashes and moves it
(round 17, finding 1).
And an explicit COUNT is never retracted by any of them.
The trailing negator supplies a quantity the phrase left open, which a count
does not leave open, so applying it to "3 checks pending -- zero drama"
refused four honest progress reports at once (round 17, finding 6).
The miss that buys is the self-contradicting "3 checks pending -- none", which
now reads as the disclosure of three.
When the pending count has genuinely drained to zero, a disclosed failing
count ("14 pass, 1 fail, 0 pending") is what carries the exemption instead;
when nothing is pending and nothing is failing, there is no progress to
report and re-querying is the escape.
Without that, "Merge pending your approval" and "Her application is pending"
each turned a bare count into an exempt progress report, and a false
exemption is the expensive direction here, since the exemption is what stops
the guard firing (round 9, finding 6).
The same hook's *staleness* branch --- the one that fires when the last
query predates the last push --- is deliberately not exempt, because
disclosing pending work answers the first branch's question and not the
second's: a count taken before a push may describe a commit that is no
longer the head whatever the message says about it.
That branch names its own escape, which is to re-query and state the head
SHA, so the two guards are not jointly unsatisfiable there --- which is the
property this section is about, and it is a weaker claim than exemption.

Two properties make this hard to notice.
A guard's prescribed form is **prose**, so no test asserts it --- the suite
tests what the hook fires on, never what its message recommends.
And the collision only appears when one hook's remedy is actually written,
which happens in a live session rather than in a test.

- **Do:** run a new hook's own prescribed form through every other hook bound
  to the same event, before shipping the message that prescribes it.
- **Do:** name the sibling by filename in the message when a collision is
  resolved, so the next reader meets the rule rather than the symptom.
- **Don't:** treat a guard's remedy sentence as advice --- it asserts
  satisfiability, and that assertion is untested.
- **Don't:** concede a block whose premise you have not checked; the guard
  compared its own inputs, which may not reach your claim.

Every hook must ship a companion `test-<name>.py` beside it in the same change before pushing;
`scripts/test_hooks.py` runs
every such suite (pairing each with its subject) and also checks the reverse
direction --- it enumerates the hooks and flags any that lack a test --- so a
*tested* guard cannot regress unnoticed and an *untested* one cannot hide.
Each suite has a 900-second deadline
(override with `HOOK_TEST_SUITE_TIMEOUT`);
a hung suite reports FAIL rather than stalling the sweep.
The runner gates `validate` and pre-commit.
CI deals the suites into three shares by the times in `scripts/hook-test-seconds.json`;
when the shares drift apart, rewrite that file from one run's job logs with `scripts/record-hook-test-times.py`
([#7285](https://github.com/Morrison-Lab/ai-config/issues/7285)).
Every hook ships a test since
[#1080](https://github.com/Morrison-Lab/ai-config/issues/1080) closed;
the `KNOWN_UNTESTED` allowlist stays, empty, so a new hook without a test
fails the runner rather than being noted.

That runner compares hooks against their *tests*.
`scripts/check-hook-catalog.py` compares them against their *bindings*:
it asserts that the table above and
[`hooks/hooks.json`](hooks/hooks.json) with [`hooks/run-all.json`](hooks/run-all.json)
name the same hooks, and that each row's
stated event and matcher match what the manifest actually binds.
It gates `validate` and pre-commit too.
The two sets had drifted apart in both directions
([#1206](https://github.com/Morrison-Lab/ai-config/issues/1206)), and the
dangerous direction is a row for a hook that is *not* registered --- an inert
guard and a guard with nothing to block look identical, because neither ever
produces output, so the row becomes positive evidence for something that never
fires.
A hook that is deliberately documented-but-inert says **not registered** in its
own row and sits in an explicit `KNOWN_UNREGISTERED` allowlist, so the state is
asserted rather than merely true.
A mapped tracker that has closed, or that does not exist, fails the check,
so a closed activation issue cannot keep a hook silently inert
([#2302](https://github.com/Morrison-Lab/ai-config/issues/2302)).
When the issue cannot be fetched (offline, timeout, or rate limit), the
check prints `SKIP` and does not fail --- that skip is the documented
offline path, not a silent pass.
It also fails a script bound twice for the same event and the same tool
([#2535](https://github.com/Morrison-Lab/ai-config/issues/2535)),
whenever some tool name `hooks.json` itself spells out fires both matchers:
the row comparison folds a script's several matcher groups into one
comma-joined string, so a hook bound once and a hook bound twice were
indistinguishable there, while the harness runs every group whose matcher
fires.
Deciding that needs the harness's own matcher semantics, which
[`memories/claude-code-hooks.md`](memories/claude-code-hooks.md) records:
a plain name is compared by equality, an alternation by membership, and only
anything else is an unanchored regex.
It decides that over the tool names `hooks.json` itself spells out, so a pair of
two regexes is beyond it only when no such name fires both;
such a pair is printed as a `NOTE` and excluded from the compared count, though
the run still exits 0, so a green catalog check does not by itself rule that
pair out.

The Claude Code plugin (`.claude-plugin/plugin.json`, `source: "./"`) is the supported path for the full catalog: its loader auto-discovers [`hooks/hooks.json`](hooks/hooks.json) at the plugin root and registers every hook it names, no separate step needed.

`bootstrap.sh` no longer places `hooks/` under `~/.claude` (see its header comment), so the non-plugin path below only helps on a machine that already has the scripts there from an install predating that change, or where they were placed some other way:

```sh
python3 scripts/install-hooks.py         # report what is registered
python3 scripts/install-hooks.py --fix   # register the missing ones
```

`--fix` backs `settings.json` up first, preserves any hooks already there, and
is idempotent.
Hooks connect at session start, so restart before expecting a newly registered
one to fire.

**The two paths are mutually exclusive --- don't use both on one machine.**
If the ai-config plugin is enabled, it already loads every hook in
`hooks/hooks.json`, so also running `install-hooks.py --fix` there registers
each hook a second time.
The two registrations carry different command strings ---
`${CLAUDE_PLUGIN_ROOT}/hooks/<script>` for the plugin,
`$HOME/.claude/hooks/<script>` for `--fix` --- so Claude Code keeps both, and
every hook fires twice: the `UserPromptSubmit` hooks inject their context twice
per turn, and the `Stop` guards' fire-once `/tmp` sentinel becomes a
check-then-create race between the two copies.
So pick one path: the plugin (the supported route on a fresh machine), or `install-hooks.py --fix` for a non-plugin install whose `~/.claude/hooks` already holds the scripts some other way.
`install-hooks.py` warns when it detects the plugin already enabled in the
`settings.json` it edits (best-effort --- it cannot see a project-level
enablement).

Bindings live in [`hooks/hooks.json`](hooks/hooks.json), in the native Claude
Code plugin-hooks schema (`hooks` keyed by event) --- a script cannot declare
its own event, so the file names the event, matcher, and, as tolerated extra
keys, the `script` and the rule each one enforces.
The bindings of `PreToolUse`, `UserPromptSubmit` and `Stop` hooks written in Python live in [`hooks/run-all.json`](hooks/run-all.json), in the same schema.
The file is dual-purpose: the plugin loader reads it directly when the ai-config plugin is enabled, and `install-hooks.py` reads both files to register the hooks into `~/.claude/settings.json` for a non-plugin install.

**A hook that misfires is worse than a missing one**, since it trains everyone
to work around the guard.
Keep the matchers narrow, and test both directions before adding one: the
cases it must block *and* the near-misses it must let through.
`require-gh-repo-flag.py` is the cautionary example --- its first version
fired on any command whose text merely contained a gated `gh` invocation,
including a heredoc documenting one.

**Never activate a new hook before its PR merges.**
Writing the script into `hooks/` and testing it is *authoring*, and needs no
permission.
There are two activation paths, and merge gates both.
For a plugin install, the hook's entry in either file activates it: the
plugin loader reads that entry wherever the ai-config plugin is enabled, so the
hook reaches consumers as soon as the entry lands on `main`.
For a non-plugin install, `install-hooks.py --fix` registers it in
`~/.claude/settings.json` as a per-machine opt-in.
Neither reaches anyone else before merge --- a branch's `hooks/hooks.json`
never reaches a consumer, and `--fix` only edits the running machine --- so the
*script* existing is harmless while merging its entry is activation.

Register a Python hook as `python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/_live.py" <name>.py`.
`scripts/check-hook-catalog.py` fails on a Python command in any other form, since Windows would otherwise decode the payload in its ANSI code page ([#5468](https://github.com/Morrison-Lab/ai-config/issues/5468)),
and a cloud thread would otherwise keep a fixed hook's old behaviour until a restart ([#6401](https://github.com/Morrison-Lab/ai-config/issues/6401)).

On the plugin path a hook now behaves like a skill --- both go live on merge.
[`record-learnings`](skills/record-learnings/SKILL.md) lists "the skill becomes available locally immediately" as a feature.
That described a symlinked non-plugin skill install, which `bootstrap.sh` no longer performs (see *Use these skills* above), so it no longer applies to a fresh machine.
A hook stays inert either way until its entry merges and, on the non-plugin hook path, someone runs `install-hooks.py --fix`.
Either way the hazard the gate addresses is the same --- pre-merge
self-activation --- and neither path allows it.

CI already takes this position.
`claude-code-action`'s `restoreConfigFromBase` restores `.claude/` from `main`
on every PR precisely so a branch cannot inject hooks or settings, so a hook
that has not merged is one the bot already refuses to honour.
This gate is the local-session counterpart of a rule the CI side enforces
mechanically.

A hook is unlike anything else this repo ships, in two ways that make
self-activation worse than merging an unreviewed skill.
It runs **automatically and invisibly**, on every matching event, with no
invocation anyone chose --- a bad skill is inert until called, while a bad hook
is already running.
And a `Stop` hook sits **between the model and the user**, so a wrong one
changes what the user is told: the mechanism that would normally surface the
mistake is the mechanism that is broken.

- **Do:** author the script, write its test, run both directions, open the PR,
  and register it only after that PR merges.
- **Do:** say in the PR which event it binds to and what it does when it fires,
  since a reviewer cannot tell blocking from advisory by reading the manifest.
- **Don't:** run `install-hooks.py --fix` for a hook whose PR is still open.
- **Don't:** treat a passing test suite as authorization --- the tests
  establish that the mechanism works, never that it should exist.

**The gate expires at the merge, and something has to say so.**
A prohibition read before the PR opens has its matching action after the PR
merges, on every consumer machine, at a moment nothing local announces.
So "do not activate yet" without a matching "activate now" is not caution ---
it is a deferred step with no owner, and the corpus measured it costing
sixteen of thirty-one hooks on one machine
([#1786](https://github.com/Morrison-Lab/ai-config/issues/1786), 2026-08-20),
one of which would have caught a credential swept into a pushed commit that
same session.

[`post-merge`](skills/post-merge/SKILL.md)'s step 3.75 is that owner.
On the non-plugin path it runs `install-hooks.py --fix`, which is the call that
registers what the gate had been holding back --- the bare invocation only
reports.
`--fix` binds only what is already in `hooks/hooks.json` and `hooks/run-all.json`.
A hook still on the catalog allowlist of documented-but-inert hooks
needs its registration PR first.
That merge is when 3.75 can bind it.
On a plugin-enabled machine nothing is owed, and `--fix` there double-registers
every hook rather than helping, per the mutually-exclusive section above.

- **Do:** register the hook as part of the post-merge sweep, in the session
  that merged it.
- **Don't:** read the merge as the activation **on the non-plugin path** ---
  there, merging places a file and merges a manifest entry, and only a binding
  in `settings.json` makes it fire.
  On the plugin path the merge genuinely is the activation, as the plugin
  section above already says, and no registration is owed.

(Corrected 2026-07-30: a `Stop` hook was written into `~/.claude/hooks/` and
registered in `settings.json` before its PR was opened, so a guard able to
block outgoing messages ran on the user's machine unreviewed.
The user's correction was "all new hooks must go through pr review before being
activated.")

## What's tracked

- `skills/` --- reusable workflow skills (Claude Code and Cursor via plugin install, and Gemini/Antigravity via the `skills.json` registration `bootstrap.sh` writes against the checkout's own `skills/` path)
- `codex-skills/` --- generated Codex wrappers
- `.codex-plugin/` --- Codex plugin manifest for generated wrappers
- `plugins/ai-config/codex-hooks.json` --- Codex plugin hook registration that dispatches the canonical catalog
- `cursor-rules/` --- user-global Cursor rules (shipped by the Cursor plugin's `rules` field, `~/.cursor/rules/`)
- `.cursor/rules/` --- project Cursor rules for this repo as a workspace
- `.cursor/hooks.json` --- Cursor-native project hooks (Cloud agents load these)
- `.cursor/hooks/` --- adapter that runs the Claude `hooks/` catalog under that schema
- `.cursor-plugin/` --- Cursor Plugin manifest (skills, rules, commands)
- `.cursorignore` / `.geminiignore` --- keep local worktree and Aider residue
  out of Cursor and Gemini search (same paths `.gitignore` already excludes)
- `AGENTS.md` --- universal vendor-neutral instruction file for all coding agents
- `tool-mappings.yml` / `tool-mappings.md` — cross-model tool registry and its
  generated reference (see *Tool mappings* above)
- `commands/` --- slash commands (Claude Code via plugin install)
- `memories/` — persistent notes & preferences.
  No longer symlinked into the VS Code Copilot memory dir --- that install path was removed along with the rest of the global symlink logic ([#2229](https://github.com/Morrison-Lab/ai-config/pull/2229));
  Copilot has no replacement install path yet.
- `references/` — reviewed reference material / worked examples (e.g. a cloud
  Setup script). Documentation only: `bootstrap.sh` skips it, so it is **not**
  symlinked into `~/.claude`.
- `shared/` --- single-topic guidance fragments, some of them copied into
  published lab guides (see "Shared content" in this file).

## Shared content (`shared/`)

`shared/` holds small, single-topic Markdown fragments.
Each one is the source of truth for its topic in this repo,
and `CLAUDE.md` and `AGENTS.md` reference it with plain Markdown links
(e.g. `[shared/writing/plain-prose.md](shared/writing/plain-prose.md)`).
Harness-only specifics (skill names, queue keywords) stay inline around the link.

As of 2026-12-26 one published guide takes fragments from here by script:
[Morrison-Lab/wai](https://github.com/Morrison-Lab/wai), as "Copied into wai" describes.
No published guide includes these files directly:

- [Principles of Scientific Computing](https://morrison-lab.github.io/psc/) (coding style) has only the `macros` submodule.
- The [UCD-SERG lab manual](https://ucd-serg.github.io/lab-manual/) once included them through an `.ai-config` submodule,
  and now has no submodule.

Where either guide covers the same topic, its text is a separate copy kept by hand, so the two can drift.
An edit here does not reach it: open a pull request there too when the rule itself changes.

Conventions for fragments:

- Write in an **audience-neutral** voice that reads correctly for both a lab
  member and an agent. Keep first-person and harness/skill references out of the
  fragment body.
- Keep them **ASCII** (write `---` for em-dashes, and straight quotes), so the
  non-standard-character check of a site that copies them passes.

A session working in this repo's own checkout resolves relative links against the repo root directly.
A **global** `~/.claude/CLAUDE.md` that references or imports these fragments needs `~/.claude/shared/` to exist, which `bootstrap.sh` no longer places there (see its header comment), so symlink `shared/` there by hand ([#2352](https://github.com/Morrison-Lab/ai-config/issues/2352)).
A session with the plugin needs no such link, since the plugin names its own copy of the rules when the session starts.
Symlink rather than copy: a symlink tracks the checkout, while a copy goes stale with nothing to say so.
When an ai-config plugin is enabled, `python3 scripts/doctor.py` follows that split: it reports a `~/.claude/shared` copy as a leftover and exempts a symlink that resolves into an ai-config checkout.
It skips the sweep entirely otherwise, since a `~/.claude` copy may then be the machine's only install.
The `@claude` CI bot reads `shared/` from the repo root.

### Copied into wai

**[Morrison-Lab/wai](https://github.com/Morrison-Lab/wai)**, the lab's "Working with AI" site,
publishes some `shared/workflow/` fragments as sections of its pages
(for example [`prompt-formats.md`](shared/workflow/prompt-formats.md)
and [`copilot-review-before-human.md`](shared/workflow/copilot-review-before-human.md)).
Sharing runs one way: the text is written here, and wai keeps a copy.
wai's `scripts/vendor-ai-config-fragments.py` writes each copy from this repo's `main` branch,
with a header that names the source commit.

Edit such a fragment here, never in wai, then run that script in wai to refresh the copy.

Add more fragments by creating a top-level dir here (e.g., `agents/`, `output-styles/`).
`bootstrap.sh` no longer has a generic per-directory symlink step to rerun (see its header comment), so wire a new dir into whichever install path (plugin manifest, or `bootstrap.sh` itself) needs to know about it.

## What's deliberately NOT tracked

These are either machine-specific, sensitive, or pure session state:

- `settings.json` / `settings.local.json` — permission allowlists and
  `additionalDirectories` bake in absolute paths and per-machine choices.
  (This is the *user-level* `~/.claude/settings.json`. The repo-root
  `.claude/settings.json` is a different thing — project-level hooks config
  for the web `SessionStart` hook above — and is intentionally tracked.)
- `sessions/`, `history.jsonl`, `tasks/`, `plans/`, `projects/` — session
  and per-CWD memory state, keyed by absolute home path.
- `cache/`, `shell-snapshots/`, `file-history/`, `ide/`, `telemetry/`,
  `backups/`, `downloads/`, `session-env/` — ephemera.
- `plugins/` (in `~/.claude`) --- managed by Claude Code itself from marketplaces. (Note: The top-level `plugins/` directory in this repo contains Antigravity plugin manifests.
  `bootstrap.sh` stages `plugins/ai-config` into `~/.gemini/config/plugins/ai-config` and registers it in `~/.gemini/config/plugins.json`.)

If a per-machine variation appears that's worth syncing (e.g., a global `CLAUDE.md`), add it as a top-level entry here and wire it into whichever install path (plugin manifest, or `bootstrap.sh` itself) needs to know about it.

## Similar projects

Other AI coding-agent skill and config repos worth a look for ideas or
comparison:

- [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills) --
  production-grade engineering skills for AI coding agents (Claude Code,
  Codex, Cursor, and others).
