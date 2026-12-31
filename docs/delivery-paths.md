# Delivery paths: how ai-config reaches each harness

This page names the one supported way the rules, skills and hooks reach each harness and session kind, and the one fallback the cloud keeps ([ai-config#5309](https://github.com/Morrison-Lab/ai-config/issues/5309), step 1).
Anything else that delivers the same files is a leftover, listed under [Leftover paths](#leftover-paths), except a vendored `.ai-config` submodule, which [#2345](https://github.com/Morrison-Lab/ai-config/issues/2345) decides.
A leftover is never a supported path, even where it is the only one, as for opencode's hooks on a machine with the Claude Code plugin.
At worst it runs older code than `main`, and nothing in a guard's output says which copy fired ([#3094](https://github.com/Morrison-Lab/ai-config/issues/3094), [#3590](https://github.com/Morrison-Lab/ai-config/issues/3590)).
The README's section for each harness carries the setup steps.

Status as of 2026-11-12.

## The supported path for each session kind

| Session kind | Supported path | Rules | Skills | Hooks | Freshness check |
| --- | --- | --- | --- | --- | --- |
| Claude Code on a machine: CLI, desktop app, IDE extension | The `ai-config@Morrison-Lab` plugin at user scope, enabled by [`scripts/wire-user-config.py`](../scripts/wire-user-config.py), which [`bootstrap.sh`](../bootstrap.sh) runs | [`hooks/inject-core-rules.py`](../hooks/inject-core-rules.py) at `SessionStart` | the plugin | the plugin's [`hooks/hooks.json`](../hooks/hooks.json) | [`hooks/warn-stale-plugin-pin.py`](../hooks/warn-stale-plugin-pin.py) at `SessionStart`; [`scripts/check-hook-delivery.py`](../scripts/check-hook-delivery.py) on demand |
| Claude Code over Remote Control | The row above, since the session runs on that machine | as above | as above | as above | as above |
| Claude Code in the cloud: claude.ai/code sessions and project threads, whichever repositories they open, ai-config included | The claude.ai account's plugin sync, which puts a copy in `~/.claude/plugins/synced/`; the environment Setup field holds [`setup-stub.sh`](../references/cloud-setup/setup-stub.sh), which removes the marketplace copy that `cloud-setup.sh` installs, so the synced copy is the only one; a repository hook that installs the plugin is a fallback only for an account that does not sync it, and only in a session that opens that one repository, acting only when `CLAUDE_CODE_REMOTE` is `true` and no synced copy is present | `inject-core-rules.py` | the plugin | the plugin | the account's plugin sync; for a marketplace copy with no synced one beside it, [`hooks/refresh-stale-plugin-pin-cloud.py`](../hooks/refresh-stale-plugin-pin-cloud.py) at each `SessionStart` |
| Claude Code in CI through `Morrison-Lab/gha`: other repositories' `@claude` bot, and every repository's review workflow, ai-config's included | [`claude.yml`](https://github.com/Morrison-Lab/gha/blob/v3/.github/workflows/claude.yml) and [`claude-code-review.yml`](https://github.com/Morrison-Lab/gha/blob/v3/.github/workflows/claude-code-review.yml), which install the plugin when their `use-ai-config` input is true, its default at `@v3` | `inject-core-rules.py` | the plugin | the plugin | none needed: each run installs `main` |
| The `@claude` bot on ai-config itself | The checkout, since [`claude-bot.yml`](../.github/workflows/claude-bot.yml) sets `use-ai-config: false` | `CLAUDE.md` in the checkout | the committed `.claude/skills` symlink | none from the catalog | none needed: the run reads the checkout it was triggered on |
| Codex CLI | The Codex plugin, [`.codex-plugin/plugin.json`](../.codex-plugin/plugin.json), installed by `wire-user-config.py`, which also links the rules | `~/.codex/AGENTS.md`, a link to the checkout's `AGENTS.md` | the plugin, through the wrappers in [`codex-skills/`](../codex-skills/) | [`plugins/ai-config/codex-hooks.json`](../plugins/ai-config/codex-hooks.json), with no `SessionStart` hook | none; `git pull` in the checkout updates the rules, and rerunning `bootstrap.sh`, or `codex plugin marketplace upgrade Morrison-Lab`, updates the plugin |
| Gemini CLI and Antigravity | `bootstrap.sh`, which registers the checkout's `skills/` in `~/.gemini/config/skills.json` and stages a plugin under `~/.gemini/config/plugins/` that links into the checkout | `~/.gemini/GEMINI.md`, whose import block reads `~/.gemini/ai-config-AGENTS.md`, a link to the checkout's `AGENTS.md` | the checkout's `skills/` | Antigravity only: the staged plugin's `hooks.json`, which `bootstrap.sh` renders | none; `git pull` in the checkout updates it, and `bootstrap.sh` must be rerun after `hooks/hooks.json` changes |
| Cursor | The Cursor plugin, [`.cursor-plugin/plugin.json`](../.cursor-plugin/plugin.json), installed from GitHub | `cursor-rules/`, the plugin's user-global rules | the plugin | only in an ai-config workspace, through [`.cursor/hooks.json`](../.cursor/hooks.json) | none |
| opencode | `wire-user-config.py`, which adds the checkout's `AGENTS.md` to opencode's `instructions` | the `instructions` entry | by hand: a link from `~/.config/opencode/skills/`, as the README describes | not delivered by a supported path on a machine with the Claude Code plugin (see the bullets that follow) | none; `git pull` in the checkout updates it |
| Cloud agents of other repositories: Codex cloud, Copilot, Jules, Cursor background agents | [`scripts/wire-repo-config.py`](../scripts/wire-repo-config.py), which writes a pointer block into the repository's `AGENTS.md`, and into a `CLAUDE.md` that does not import it; the marketplace entry it also writes, and the plugin entry `--enable-plugin` adds, reach only Claude Code, covered by the rows above | a pointer to ai-config's `AGENTS.md` on `main` | not delivered | not delivered | none needed: the pointer names `main` |

## What each path cannot deliver

- **No Claude Code plugin delivers instruction files.**
  A plugin has no slot for `AGENTS.md` or `CLAUDE.md`, which is why `inject-core-rules.py` names them at session start ([#4206](https://github.com/Morrison-Lab/ai-config/issues/4206)).
- **An Antigravity cloud session gets `~/.gemini/GEMINI.md` and nothing it imports.**
  The sync leaves out the linked `ai-config-AGENTS.md`, the skills and the staged plugin, and its loader shows the import line as plain text ([#6569](https://github.com/Morrison-Lab/ai-config/issues/6569), seen 2026-12-08).
  So the import block also gives the URL of `AGENTS.md` and the path of a skill, for the session to fetch.
  The hooks do not reach it.
- **A plugin update reaches the next session, not the running one.**
  Claude Code runs a plugin's hooks from the pinned cache snapshot it started with, so a refreshed pin takes effect only after a restart.
  In a cloud session, [`refresh-live-ai-config.py`](../hooks/refresh-live-ai-config.py) also keeps `main` in `~/.claude/ai-config-live/`, outside the plugin directory.
  The merge checker runs from that copy when it is newer, and so do the Python hooks that [`_live.py`](../hooks/_live.py) starts, all but two ([#6401](https://github.com/Morrison-Lab/ai-config/issues/6401)).
  Those two always run from the loaded copy: `inject-core-rules.py`, which names files the session reads later, and `forward-renamed-github-mcp.py`, which starts each of its hooks through `_live.py`.
  A new hook, a changed matcher or a changed timeout still waits for a restart.
- **The local freshness check warns but does not update.**
  `warn-stale-plugin-pin.py` compares the pin with the local marketplace clone and with the tip of origin's default branch, which it reads with `git ls-remote` rather than a fetch, since the clone can itself be weeks behind ([#3149](https://github.com/Morrison-Lab/ai-config/issues/3149), [#3437](https://github.com/Morrison-Lab/ai-config/issues/3437)).
  In a cloud container it skips the origin read for the user-scope pin, which `refresh-stale-plugin-pin-cloud.py` updates itself unless `AI_CONFIG_NO_AUTO_REFRESH` is set.
  It skips the read everywhere when `AI_CONFIG_NO_REMOTE_CHECK` is `1`.
  It does not see hook copies that a leftover path registers ([#3589](https://github.com/Morrison-Lab/ai-config/issues/3589)).
- **A repository's own `SessionStart` hook does not run in a session that opens several repositories.**
  [#5280](https://github.com/Morrison-Lab/ai-config/issues/5280) measured this with lds's render-toolchain hook.
  A repository hook that installs the plugin, such as rme's `install-ai-config.sh`, has the same limit, so the supported cloud path is the account's plugin sync, which reaches a session however many repositories it opens, and such a hook is only its fallback.
  The hook also has to stop when a synced copy is present.
  One that looks only for a marketplace install finds none, installs it, and leaves two copies
  ([#6730](https://github.com/Morrison-Lab/ai-config/issues/6730); lds's `ai-config-skills.sh` checks for the synced copy).
  Since 2026-12-14 the lab's Setup stub ([#6729](https://github.com/Morrison-Lab/ai-config/pull/6729)) runs `cloud-setup.sh` and then uninstalls the marketplace copy.
  An account whose plugin sync does not deliver ai-config then has no copy at all, so ai-config belongs in that account's claude.ai plugin settings
  ([#7611](https://github.com/Morrison-Lab/ai-config/issues/7611): on 2026-12-27 a project thread ran with no ai-config hooks, and nothing said so).
  The stub's `account_syncs_ai_config=no` keeps the marketplace copy for such an account instead.
  On 2026-12-30 a new thread with only that copy, 359 hooks, refused every tool call from its start.
  On 2026-12-31, with 112 hooks, such a thread ran its tools at the start and again after a worker restart ([#7648](https://github.com/Morrison-Lab/ai-config/issues/7648)).
  `refresh-stale-plugin-pin-cloud.py` updates a marketplace copy only where no synced copy is present.
  The stub runs only when a container is built, so a marketplace install already in a container's user state stayed, and on 2026-12-15 threads broke when a worker restart loaded it beside the synced copy ([#6752](https://github.com/Morrison-Lab/ai-config/issues/6752)).
  [#6752](https://github.com/Morrison-Lab/ai-config/issues/6752) makes `refresh-stale-plugin-pin-cloud.py` uninstall the marketplace copy at session start whenever a synced ai-config copy with a hook list is present, unless `AI_CONFIG_KEEP_MARKETPLACE_COPY=1`.
  A session runs it only from a copy that contains the change: an older marketplace pin first refreshes itself and uninstalls at the next start, and under `AI_CONFIG_NO_AUTO_REFRESH` needs one manual `claude plugin uninstall ai-config@Morrison-Lab`.
- **The claude.ai account plugin sync failed from 2026-09-02 until a manual Sync on 2026-11-12** ([#3948](https://github.com/Morrison-Lab/ai-config/issues/3948)).
  Until 2026-12-14 an environment with a current Setup script got its plugin install from the marketplace, not from the sync.
  Where both copies are installed, the synced copy loads beside the marketplace plugin.
  A stale synced copy's hooks fire whether or not the marketplace copy is installed, so it can deny what `main` allows.
  On 2026-11-20 a stale synced copy blocked gha `v3` slides ([#6004](https://github.com/Morrison-Lab/ai-config/issues/6004), [#6060](https://github.com/Morrison-Lab/ai-config/pull/6060)).
  On 2026-11-21 [#6060](https://github.com/Morrison-Lab/ai-config/pull/6060) found that the "R with ai-config" environment's stored Setup script predated the plugin-install step, so project threads in that environment had only the synced copy.
  From 2026-11-21 a `SessionStart` hook, `refresh-synced-plugin-copy.py` ([#6060](https://github.com/Morrison-Lab/ai-config/pull/6060)), copied the marketplace plugin's files over the synced copy and installed the marketplace plugin mid-session when it was missing.
  It was removed on 2026-12-14 as the strongest suspect after cloud project threads stopped starting ([#6720](https://github.com/Morrison-Lab/ai-config/issues/6720)).
  The synced directory belongs to the claude.ai plugin sync, whose `manifest.json` and `.meta.json` sit beside it, and thread containers are reused, so an overwrite can persist into later sessions on the same container.
  The platform's own check is not visible from a session, so the cause is suspected, not proven.
  As of 2026-12-14, no ai-config code writes under `~/.claude/plugins/synced/`.
  As of 2026-12-14, the ai-config plugin card in claude.ai's plugin settings has no Sync button.
  The card showed a greyed **Update** marked "On latest version", and nobody compared the synced copy's files with `main` that day ([#6726](https://github.com/Morrison-Lab/ai-config/issues/6726)).
  Skills uploaded to claude.ai do not reach Claude Code at all.
- **Codex runs no `SessionStart` hook**, since `codex-hooks.json` routes only `UserPromptSubmit`, `PreToolUse` and `Stop`, so `inject-core-rules.py` never runs there.
  `scripts/wire-user-config.py` installs the Codex plugin where the `codex` CLI is present ([#2352](https://github.com/Morrison-Lab/ai-config/issues/2352)).
- **opencode gets skills only by hand, and hooks only through a leftover on a machine with the Claude Code plugin.** oh-my-openagent's Claude-hooks bridge runs the catalog only from `~/.claude/settings.json` entries that `install-hooks.py --fix` writes ([`docs/opencode-hook-mapping.md`](opencode-hook-mapping.md)), and those entries are a leftover wherever the plugin is enabled.
- **Codex, Gemini CLI, Antigravity, Cursor and opencode have no freshness check.**
- **ai-config's own review workflow loads ai-config twice.**
  [`claude-review.yml`](../.github/workflows/claude-review.yml) keeps gha's `use-ai-config` default, so the plugin installs on top of the checkout.
  [`claude-bot.yml`](../.github/workflows/claude-bot.yml) turns its own `use-ai-config` input off to avoid the same double load in the bot's runs.
- **A repository that vendors ai-config as a `.ai-config` submodule is pinned to one commit.**
  The README's opencode consumer setup uses one, and [#2345](https://github.com/Morrison-Lab/ai-config/issues/2345) decides which repositories keep theirs.

## Leftover paths

Each of these either delivered ai-config before the current path did or duplicates it, and still runs where it was installed.
[`scripts/retire-leftover-paths.py`](../scripts/retire-leftover-paths.py) lists the ones on a machine (step 3 of #5309), and with `--retire` then moves each provable leftover into `~/.claude/ai-config-leftovers/` and removes the leftover hook entries from `~/.claude/settings.json`, keeping a copy of the old file.
It leaves to a person a copy or link it cannot trace to ai-config, a skill that only shares a name, a copy of `shared/`, `memories/` in any form, and an ai-config plugin install outside user scope, for which it names the `claude plugin uninstall` command to run, or says to remove the record by hand.

| Leftover | What it does now | Tracking |
| --- | --- | --- |
| Hook scripts in `~/.claude/hooks`, left by the old symlink install or a manual copy, and registered by path in `~/.claude/settings.json` by `scripts/install-hooks.py --fix`, on a machine whose Claude Code has the plugin | Fires a second, usually older, copy of each registered guard; `wire-user-config.py` refuses to enable the plugin while these entries exist | [#3094](https://github.com/Morrison-Lab/ai-config/issues/3094), [#3589](https://github.com/Morrison-Lab/ai-config/issues/3589) |
| More than one enabled `ai-config@*` plugin entry, such as project-scope installs in old worktrees | Can run a pin older than the user-scope one | [#3590](https://github.com/Morrison-Lab/ai-config/issues/3590) |
| A `~/.claude/skills` copy or symlink from a pre-plugin install | Lists every skill twice | [`keep-checkouts-fresh`](../shared/workflow/keep-checkouts-fresh.md), step 2 |
| `~/.claude/shared` or `~/.claude/memories` copies | Serve old text to anything that reads those paths | [#2352](https://github.com/Morrison-Lab/ai-config/issues/2352) |
| A repository hook that installs the plugin without looking for a synced copy, as rme's does, in a cloud session that has one | In a session that opens only its repository, it installs a second copy beside the synced one, which `refresh-stale-plugin-pin-cloud.py` removes at a later start; in a session that opens several it does not run | [#5280](https://github.com/Morrison-Lab/ai-config/issues/5280), [#6730](https://github.com/Morrison-Lab/ai-config/issues/6730) |
