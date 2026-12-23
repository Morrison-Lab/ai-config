#!/usr/bin/env python3
"""Unified preflight and health check diagnostic for ai-config.

Inspects repository health, git worktree status, generated wrapper
freshness, hook catalogs, context budgets, and submodule integrity in a
single fast pass.

Consumer symlink *freshness* is no longer part of this check: `bootstrap.sh`
no longer symlinks skills/commands into a consumer's home directory (Claude
Code and Cursor now install this repo as a native plugin instead, and Codex
has no replacement install path yet -- see ai-config#2352), so there is
nothing left for a `check-install.py`-style comparison to audit.

Consumer *leftovers* are a separate question, and this check still sweeps for
them: a replacement install does not remove what earlier installs placed. A
`~/.claude/skills` symlink predating the plugin survived one such change and
listed every skill twice (ai-config#2405). `check_consumer_leftovers` reports
what it finds and never deletes -- `~/.claude/skills` also holds a user's own
skills and the client's account-level `synced/` bucket, so removal is a human
decision.

Usage:
    python3 scripts/doctor.py
    python3 scripts/doctor.py --json
    python3 scripts/doctor.py --strict
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent


def run_cmd(cmd: list[str], cwd: Optional[Path] = None, timeout: int = 15) -> tuple[int, str, str]:
    """Execute a subprocess command and return (returncode, stdout, stderr)."""
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd or REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except Exception as exc:
        return 1, "", str(exc)


def check_git_status() -> Dict[str, Any]:
    """Check Git status, current branch, worktree, and clean state."""
    code, out, _ = run_cmd(["git", "rev-parse", "--is-inside-work-tree"])
    if code != 0 or out != "true":
        return {
            "name": "git_status",
            "ok": False,
            "status": "FAIL",
            "details": "Not inside a valid Git repository worktree.",
        }

    _, branch, _ = run_cmd(["git", "branch", "--show-current"])
    _, status_out, _ = run_cmd(["git", "status", "--porcelain"])
    _, worktrees_out, _ = run_cmd(["git", "worktree", "list", "--porcelain"])

    is_dirty = bool(status_out)
    num_worktrees = sum(1 for line in worktrees_out.splitlines() if line.startswith("worktree "))

    return {
        "name": "git_status",
        "ok": True,
        "status": "OK",
        "branch": branch or "detached HEAD",
        "clean": not is_dirty,
        "worktrees_count": num_worktrees,
        "details": f"Branch '{branch or 'detached'}' ({'clean' if not is_dirty else 'dirty'}), {num_worktrees} active worktree(s)",
    }


def check_submodules() -> Dict[str, Any]:
    """Check if git submodules (e.g. shared/sembr-skills) are initialized."""
    code, out, err = run_cmd(["git", "submodule", "status"])
    if code != 0:
        return {
            "name": "submodules",
            "ok": False,
            "status": "FAIL",
            "details": f"git submodule status failed: {err or out}",
        }

    uninitialized = []
    for line in out.splitlines():
        if line.startswith("-"):
            uninitialized.append(line.split()[1] if len(line.split()) > 1 else line)

    if uninitialized:
        return {
            "name": "submodules",
            "ok": False,
            "status": "WARN",
            "uninitialized": uninitialized,
            "details": f"{len(uninitialized)} uninitialized submodule(s): {', '.join(uninitialized)}. Run 'git submodule update --init'",
        }

    return {
        "name": "submodules",
        "ok": True,
        "status": "OK",
        "details": "All Git submodules initialized.",
    }


def check_codex_wrappers() -> Dict[str, Any]:
    """Check if generated Codex skill wrappers are in sync with skills/."""
    code, out, err = run_cmd([sys.executable, str(REPO_ROOT / "scripts" / "sync-codex-skill-wrappers.py"), "--check"])
    if code == 0:
        return {
            "name": "codex_wrappers",
            "ok": True,
            "status": "OK",
            "details": "Codex skill wrappers and tool-mappings.md are in sync with skills/.",
        }
    return {
        "name": "codex_wrappers",
        "ok": False,
        "status": "FAIL",
        "details": f"Codex wrappers out of sync: {err or out}. Run 'python3 scripts/sync-codex-skill-wrappers.py'",
    }


def check_hook_catalog() -> Dict[str, Any]:
    """Check if hooks/hooks.json and README.md catalog agree."""
    code, out, err = run_cmd([sys.executable, str(REPO_ROOT / "scripts" / "check-hook-catalog.py")])
    if code == 0:
        return {
            "name": "hook_catalog",
            "ok": True,
            "status": "OK",
            "details": "hooks/hooks.json bindings match README.md Enforcement hooks table.",
        }
    return {
        "name": "hook_catalog",
        "ok": False,
        "status": "FAIL",
        "details": f"Hook catalog mismatch: {err or out}",
    }


def check_agy_hook_commands() -> Dict[str, Any]:
    """Check that Antigravity hook commands can launch, here and in the repo.

    A hook command that fails to launch leaves every guard inert while
    Antigravity skips it silently and a headless `agy` run still reports
    success (https://github.com/Morrison-Lab/ai-config/issues/3091), so this reports FAIL rather than WARN: the
    machine has no client-side enforcement at all until it is fixed.

    Deviation from https://github.com/Morrison-Lab/ai-config/issues/3091: The static check catches the quoting
    regression the issue measured. A dynamic cmd /c probe would need a
    synthetic stdin payload to avoid firing on a hook's own business logic,
    and a resolvable-but-broken interpreter is therefore out of its reach.
    That probe is tracked separately as https://github.com/Morrison-Lab/ai-config/issues/3556.
    """
    script = REPO_ROOT / "scripts" / "check-agy-hook-commands.py"
    code, out, err = run_cmd([sys.executable, str(script), "--installed", "--json"])
    try:
        report = json.loads(out)
    except Exception:
        return {
            "name": "agy_hook_commands",
            "ok": False,
            "status": "FAIL",
            "details": f"check-agy-hook-commands.py produced no report: {err or out}",
        }

    findings = [f"{r['path']}: {f}" for r in report["reports"] for f in r["findings"]]
    checked = [r for r in report["reports"] if r["present"]]
    if code == 0 and not findings and not checked:
        return {
            "name": "agy_hook_commands",
            "ok": False,
            "status": "FAIL",
            "details": (
                "no Antigravity hook manifest was checked at all; a report "
                "covering zero manifests cannot say the hooks are launchable."
            ),
        }
    if code == 0 and not findings:
        return {
            "name": "agy_hook_commands",
            "ok": True,
            "status": "OK",
            "details": f"Antigravity hook commands launchable in {len(checked)} manifest(s).",
        }
    return {
        "name": "agy_hook_commands",
        "ok": False,
        "status": "FAIL",
        "findings": findings,
        "details": f"{len(findings)} unlaunchable Antigravity hook command(s): {'; '.join(findings)}",
    }


def check_context_closure() -> Dict[str, Any]:
    """Check if CLAUDE.md context closure budget passes."""
    code, out, err = run_cmd([sys.executable, str(REPO_ROOT / "scripts" / "check-context-closure.py")])
    if code == 0:
        return {
            "name": "context_budget",
            "ok": True,
            "status": "OK",
            "details": "Context closure character and fragment budgets are satisfied.",
        }
    return {
        "name": "context_budget",
        "ok": False,
        "status": "FAIL",
        "details": f"Context budget exceeded: {err or out}",
    }


def strip_jsonc_comments(text: str) -> str:
    """Strip comments and trailing commas from JSONC text while preserving string literals."""
    out = []
    i = 0
    n = len(text)
    in_string = False
    escape = False

    while i < n:
        char = text[i]

        if in_string:
            out.append(char)
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            i += 1
            continue

        if char == '"':
            in_string = True
            out.append(char)
            i += 1
            continue

        if char == "/" and i + 1 < n:
            next_char = text[i + 1]
            if next_char == "/":
                i += 2
                while i < n and text[i] != "\n":
                    i += 1
                continue
            elif next_char == "*":
                i += 2
                while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                    i += 1
                i += 2
                continue

        out.append(char)
        i += 1

    no_comments = "".join(out)

    # Second pass: strip trailing commas before } or ] outside string literals
    out2 = []
    i = 0
    n2 = len(no_comments)
    in_string = False
    escape = False

    while i < n2:
        char = no_comments[i]

        if in_string:
            out2.append(char)
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            i += 1
            continue

        if char == '"':
            in_string = True
            out2.append(char)
            i += 1
            continue

        if char == ",":
            j = i + 1
            while j < n2 and no_comments[j] in " \t\r\n":
                j += 1
            if j < n2 and no_comments[j] in ("}", "]"):
                i += 1
                continue

        out2.append(char)
        i += 1

    return "".join(out2)


def check_jsonc_configs() -> Dict[str, Any]:
    """Validate JSON and JSONC configuration files across repository and environment."""
    candidate_paths: List[Path] = [
        REPO_ROOT / "opencode.json",
        REPO_ROOT / "hooks" / "hooks.json",
        REPO_ROOT / "plugins" / "ai-config" / "plugin.json",
        REPO_ROOT / "plugins" / "ai-config" / "hooks.json",
        REPO_ROOT / "skills" / "register-oaicopilot-models" / "models-template.jsonc",
    ]

    user_configs = [
        Path(os.path.expanduser("~/.config/opencode/opencode.jsonc")),
        Path(os.path.expanduser("~/.gemini/config/plugins.json")),
    ]
    for uc in user_configs:
        if uc.is_file():
            candidate_paths.append(uc)

    checked = 0
    failed: List[str] = []

    for path in candidate_paths:
        if not path.is_file():
            continue
        checked += 1
        try:
            raw = path.read_text(encoding="utf-8")
            clean = strip_jsonc_comments(raw)
            json.loads(clean)
        except Exception as exc:
            failed.append(f"{path} ({exc})")

    if failed:
        return {
            "name": "jsonc_configs",
            "ok": False,
            "status": "FAIL",
            "failed_files": failed,
            "details": f"Invalid JSON/JSONC in {len(failed)} file(s): {'; '.join(failed)}",
        }

    return {
        "name": "jsonc_configs",
        "ok": True,
        "status": "OK",
        "checked_count": checked,
        "details": f"Validated {checked} JSON/JSONC configuration file(s).",
    }


def check_ai_clis() -> Dict[str, Any]:
    """Check availability of AI CLI subagents and developer tools."""
    from lib import ai_cli

    report = ai_cli.get_tool_status_report()
    available_engines = report.get("available_engines", [])
    gh_available = report.get("forge_tools", {}).get("gh", {}).get("available", False)

    if not available_engines:
        return {
            "name": "ai_clis",
            "ok": False,
            "status": "WARN",
            "available_engines": [],
            "gh_available": gh_available,
            "details": "No local AI CLI subagents detected (claude, cursor, codex, opencode, antigravity).",
        }

    return {
        "name": "ai_clis",
        "ok": True,
        "status": "OK",
        "available_engines": available_engines,
        "gh_available": gh_available,
        "details": f"Available AI engines: {', '.join(available_engines)}; GitHub CLI (gh): {'available' if gh_available else 'not found'}",
    }


# `bootstrap.sh` placed these three under `~/.claude` before the plugin
# install replaced it, and no plugin equivalent has landed (ai-config#2352),
# so a copy or symlink found there today was placed by an earlier install,
# or by the one manual step README.md still documents while that issue is
# open -- which `DOCUMENTED_MANUAL_LINKS` exempts and reports separately.
LEFTOVER_NAMES = ("shared", "hooks", "memories")

# README.md tells a reader with a global `~/.claude/CLAUDE.md` to *symlink*
# `shared/` there by hand until ai-config#2352 lands, so a `~/.claude/shared`
# symlink resolving into a checkout is the documented configuration rather
# than a leftover, and reporting it red would leave `--strict` red by
# construction on a README-conformant machine. A *copy* is not that step:
# README names only the symlink, precisely because a copy does not track the
# checkout and so goes stale silently. `copy_note` below says that to a
# reader who has one, rather than reporting it as an unexplained leftover.
DOCUMENTED_MANUAL_LINKS = ("shared",)


def claude_home() -> Path:
    """Return the consumer Claude Code home, honoring CLAUDE_HOME."""
    return Path(os.environ.get("CLAUDE_HOME") or (Path.home() / ".claude"))


def read_settings(path: Path) -> tuple[Dict[str, Any], Optional[str]]:
    """Return (settings, parse_error) for a Claude Code settings file.

    A missing file is not an error -- it simply enables no plugin *here*.
    A file that exists and does not yield a settings object is reported
    rather than swallowed: it leaves the sweep unable to say whether the
    plugin route is in use. That covers a top level that parses to
    something other than an object (a list, a string, `null`) as well as
    one that does not parse at all -- returning `{}` for either would be
    read as "this scope names no entry" and let a lower scope decide, which
    is the silent fallback `shared/principles/fail-fast.md` rules out.

    One scope per call; `resolve_plugin_enabled` walks them in order.
    """
    if not path.is_file():
        return {}, None
    try:
        data = json.loads(strip_jsonc_comments(path.read_text(encoding="utf-8")))
    except Exception as exc:
        return {}, str(exc)
    if not isinstance(data, dict):
        return {}, f"top-level value is {type(data).__name__}, not an object"
    return data, None


def settings_scope_paths(home: Path) -> List[Path]:
    """Return the `enabledPlugins` settings files to read, highest scope first.

    Local, then project, then user, matching the *scope walk* in
    `plugins/ai-config-hooks/run-hook.sh`. The walk is the only part the two
    share; each reads a file differently -- see `resolve_plugin_enabled`.
    The project root is `CLAUDE_PROJECT_DIR` when the harness exports it,
    and this checkout otherwise.
    """
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or REPO_ROOT)
    return [
        project / ".claude" / "settings.local.json",
        project / ".claude" / "settings.json",
        home / "settings.json",
    ]


def resolve_plugin_enabled(home: Path) -> tuple[Optional[bool], Optional[Path], Optional[str]]:
    """Resolve whether an ai-config plugin is enabled, by scope precedence.

    Returns `(enabled, source, parse_error)`. `source` is the file that
    decided, or None when no scope named an `ai-config@*` entry at all.
    `enabled` is None only when a settings file exists and does not yield
    usable settings, which leaves the answer unknown rather than false.

    Scope-resolved rather than read from one file, per
    `memories/claude-code-settings.md`: `enabledPlugins` resolves by
    precedence rather than by unioning truthy names across files, so the
    first file that names an entry decides and an explicit `false` there is
    final. Within one file any truthy `ai-config@*` entry counts, since a
    second marketplace's copy loads the same plugin.

    Only the scope walk is shared with `plugins/ai-config-hooks/run-hook.sh`,
    which parses nothing: it greps the raw file text and takes the *first*
    match of `"ai-config@...": true|false` wherever it lands. That diverges
    from this function twice. Within `enabledPlugins` the two disagree on
    `{"ai-config@Morrison-Lab": false, "ai-config@other": true}`: this reads
    the plugin as enabled, the runner as disabled. And the runner's match
    need not be an entry at all -- a commented-out
    `// "ai-config@Morrison-Lab": true`, or one inside any other object,
    reads as enabled there while this function, which strips comments and
    reads `enabledPlugins` only, does not see it.
    See `memories/claude-code-settings.md`.

    Two scopes above these three stay unread, so the answer can still be
    wrong in both directions: a managed-settings `false` over a walked
    `true` makes the sweep run on a machine whose plugin is disabled and
    report its only install as leftovers, and a managed-settings or
    command-line `true` with no walked entry makes the sweep skip. Managed
    settings live at an OS-specific path and command-line arguments are not
    readable from here at all.
    """
    from lib.plugin_overlap import ai_config_entries

    for path in settings_scope_paths(home):
        settings, parse_error = read_settings(path)
        if parse_error is not None:
            return None, path, parse_error
        if "enabledPlugins" in settings and not isinstance(settings["enabledPlugins"], dict):
            kind = type(settings["enabledPlugins"]).__name__
            return None, path, f"enabledPlugins is {kind}, not an object"
        entries = ai_config_entries(settings)
        if entries:
            return any(entries.values()), path, None
    return False, None, None


def describe_path(path: Path) -> str:
    """Describe a leftover path as a symlink (with its target) or a copy."""
    if path.is_symlink():
        try:
            return f"symlink -> {os.readlink(path)}"
        except OSError:
            return "symlink"
    return "copy"


def points_into_ai_config(path: Path) -> bool:
    """Report whether `path` resolves inside something shaped like this repo.

    Provenance, not a name or content test: the account-level skill sync
    carries this repo's skill names and differing contents alike, so only a
    link that lands in a checkout identifies a leftover install.

    The walk stops at the Claude home rather than climbing through it,
    because that directory reaches the checkout shape on exactly the
    machines this sweep targets: `~/.claude/CLAUDE.md` is the standard
    user memory file, and a leftover `hooks/` copy supplies
    `~/.claude/hooks/hooks.json`. A candidate must also carry `.git`, so
    a directory merely holding both files is not read as a checkout.
    """
    try:
        resolved = path.resolve()
    except OSError:
        return False
    home = claude_home().resolve()
    for candidate in (resolved, *resolved.parents):
        if candidate == home:
            return False
        if not (candidate / ".git").exists():
            continue
        if (candidate / "CLAUDE.md").is_file() and (candidate / "hooks" / "hooks.json").is_file():
            return True
    return False


def find_skill_leftovers(home: Path) -> tuple[List[Path], List[Path]]:
    """Return (linked, doubled) skill leftover paths under `home`/skills.

    `linked` entries resolve into an ai-config checkout, so their provenance
    is settled. `doubled` entries only share a name with this repo's skills,
    which is the doubled-listing symptom rather than proof of a leftover --
    a user's own skill may legitimately carry the same name.

    The two tests run in that order rather than on disjoint entry kinds: an
    entry whose provenance test fails still gets the name test, so a symlink
    landing outside a checkout is reported as a doubled name exactly as a
    real directory is. The client loads both the same way, so the symptom
    does not turn on which one a user happens to have.

    The walk is one level deep, which is what keeps the client's
    account-level `synced/` bucket out of both lists: its skill-named
    directories sit at `synced/<bucket-id>/<name>` and are never reached,
    so only the `synced` entry itself is examined and it matches neither
    test. Deepening the walk would need a skip for that bucket.
    """
    skills = home / "skills"
    if skills.is_symlink() and points_into_ai_config(skills):
        return ([skills], [])
    if not skills.is_dir():
        return ([], [])

    repo_skills = {p.name for p in (REPO_ROOT / "skills").iterdir() if p.is_dir()}
    linked: List[Path] = []
    doubled: List[Path] = []
    for entry in sorted(skills.iterdir()):
        if entry.is_symlink() and points_into_ai_config(entry):
            linked.append(entry)
        elif entry.is_dir() and entry.name in repo_skills:
            doubled.append(entry)
    return (linked, doubled)


def check_consumer_leftovers() -> Dict[str, Any]:
    """Report `~/.claude` copies and symlinks left by pre-plugin installs."""
    home = claude_home()
    enabled, source, parse_error = resolve_plugin_enabled(home)
    if parse_error is not None:
        return {
            "name": "consumer_leftovers",
            "ok": False,
            "status": "WARN",
            "plugin_enabled": None,
            "leftovers": [],
            "doubled_skills": [],
            "documented": [],
            "details": f"Not swept: {source} did not yield usable settings ({parse_error}), so whether the plugin route is in use is unknown.",
        }

    if not enabled:
        decided = (
            f"{source} disables the ai-config plugin"
            if source is not None
            else "no local, project, or user settings file names an ai-config plugin"
        )
        return {
            "name": "consumer_leftovers",
            "ok": True,
            "status": "OK",
            "plugin_enabled": False,
            "leftovers": [],
            "doubled_skills": [],
            "documented": [],
            "details": f"Skipped: {decided} (managed settings and command-line arguments are not read), so a ~/.claude copy may be this machine's only install.",
        }

    leftovers: List[str] = []
    documented: List[str] = []
    manual_copies: List[str] = []
    for name in LEFTOVER_NAMES:
        path = home / name
        if not (path.is_symlink() or path.exists()):
            continue
        entry = f"{path} ({describe_path(path)})"
        if name in DOCUMENTED_MANUAL_LINKS and path.is_symlink() and points_into_ai_config(path):
            documented.append(entry)
            continue
        if name in DOCUMENTED_MANUAL_LINKS and not path.is_symlink():
            manual_copies.append(str(path))
        leftovers.append(entry)
    linked_skills, doubled_paths = find_skill_leftovers(home)
    leftovers.extend(f"{p} ({describe_path(p)})" for p in linked_skills)
    doubled_skills = [p.name for p in doubled_paths]

    documented_note = (
        f" {len(documented)} documented manual link(s), not leftovers: {'; '.join(documented)}"
        " -- README.md documents symlinking ~/.claude/shared by hand while ai-config#2352 is open."
        if documented
        else ""
    )
    copy_note = (
        f" {'; '.join(manual_copies)} is a copy: README.md documents symlinking that path by hand"
        " while ai-config#2352 is open, and a copy does not track the checkout, so replace it with"
        " a symlink into one rather than deleting it."
        if manual_copies
        else ""
    )

    if not leftovers and not doubled_skills:
        return {
            "name": "consumer_leftovers",
            "ok": True,
            "status": "OK",
            "plugin_enabled": True,
            "leftovers": [],
            "doubled_skills": [],
            "documented": documented,
            "details": f"No pre-plugin install leftovers under {home}.{documented_note}",
        }

    parts = []
    if leftovers:
        parts.append(f"{len(leftovers)} leftover(s): {'; '.join(leftovers)}")
    if doubled_skills:
        parts.append(
            f"{len(doubled_skills)} skill name(s) shared with this repo, so the listing may be doubled: {', '.join(doubled_skills)}"
        )
    return {
        "name": "consumer_leftovers",
        "ok": False,
        "status": "WARN",
        "plugin_enabled": True,
        "leftovers": leftovers,
        "doubled_skills": doubled_skills,
        "documented": documented,
        "details": f"Under {home}: {'. '.join(parts)}. Swept because {source} enables the ai-config plugin.{documented_note}{copy_note} Reported only -- inspect each by hand before removing anything: ~/.claude/skills also holds your own skills (see shared/workflow/keep-checkouts-fresh.md).",
    }


def check_linked_hooks_ref() -> Dict[str, Any]:
    """Report which ref a symlinked `~/.claude/hooks` runs, and whether it is behind.

    A hooks directory linked into a checkout runs whatever branch that checkout
    has out, not `origin/<default>`, so a merged hook fix can fail to reach the
    running guards (ai-config#1815). Nothing here fails on a plain directory or
    an absent link: only a link into a git checkout has a ref to report.
    """
    link = claude_home() / "hooks"
    name = "linked_hooks_ref"
    if not link.is_symlink():
        return {"name": name, "ok": True, "status": "OK",
                "details": f"{link} is not a symlink; no linked checkout to compare."}
    target = link.resolve()
    if not target.is_dir():
        return {"name": name, "ok": False, "status": "WARN",
                "details": f"{link} points at {target}, which is not a directory."}
    checkout = target.parent
    code, branch, err = run_cmd(["git", "-C", str(checkout), "branch", "--show-current"])
    if code != 0:
        return {"name": name, "ok": False, "status": "WARN",
                "details": f"{checkout} is not a readable git checkout: {err or 'git failed'}"}
    branch = branch or "detached HEAD"
    code, count, err = run_cmd(
        ["git", "-C", str(checkout), "rev-list", "--count", "HEAD..origin/main"])
    if code != 0:
        return {"name": name, "ok": False, "status": "WARN",
                "details": f"{checkout} is on '{branch}' but origin/main is unreadable "
                           f"({err or 'git failed'}); run `git fetch` there."}
    behind = int(count or 0)
    if branch != "main" or behind:
        return {"name": name, "ok": False, "status": "WARN", "branch": branch,
                "behind": behind,
                "details": f"Running hooks come from {checkout} on '{branch}', "
                           f"{behind} commit(s) behind origin/main."}
    return {"name": name, "ok": True, "status": "OK", "branch": branch, "behind": 0,
            "details": f"Running hooks come from {checkout} on main, level with origin/main."}


def run_doctor() -> Dict[str, Any]:
    """Execute all diagnostic health checks."""
    checks = [
        check_git_status(),
        check_submodules(),
        check_codex_wrappers(),
        check_hook_catalog(),
        check_agy_hook_commands(),
        check_context_closure(),
        check_jsonc_configs(),
        check_ai_clis(),
        check_consumer_leftovers(),
        check_linked_hooks_ref(),
    ]

    all_ok = all(c["ok"] for c in checks)
    has_fail = any(c.get("status") == "FAIL" for c in checks)
    has_warn = any(c.get("status") == "WARN" for c in checks)

    overall_status = "HEALTHY" if all_ok else ("DEGRADED" if not has_fail else "CRITICAL")

    return {
        "overall_status": overall_status,
        "all_ok": all_ok,
        "has_failures": has_fail,
        "has_warnings": has_warn,
        "checks": checks,
    }


def format_text_report(report: Dict[str, Any]) -> str:
    """Format diagnostic report for human terminal reading."""
    lines = []
    lines.append("=" * 60)
    lines.append("ai-config Doctor Diagnostic Report")
    lines.append("=" * 60)

    for c in report["checks"]:
        badge = f"[{c['status']}]"
        lines.append(f"{badge:8} {c['name']:20} : {c['details']}")

    lines.append("-" * 60)
    lines.append(f"Overall System Health: {report['overall_status']}")
    lines.append("=" * 60)
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    parser.add_argument("--strict", action="store_true", help="Exit 1 on any check failure or warning")
    args = parser.parse_args()

    report = run_doctor()

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_text_report(report))

    if args.strict and not report["all_ok"]:
        return 1
    if report["has_failures"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
