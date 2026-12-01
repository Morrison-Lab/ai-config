#!/usr/bin/env python3
"""SessionStart: in a cloud session, register GitHub's MCP server when it is missing.

WHY THIS EXISTS
---------------
The built-in GitHub MCP tools were retired from claude.ai cloud sessions on
2026-11-30. ai-config#6266 added `scripts/install-github-mcp.sh`, which registers
GitHub's official server at user scope as `github`, so its tools keep the
`mcp__github__*` names that this plugin's hooks match. Something has to run it in
every new container. The environment's Setup script is one place, but a pasted
copy of the 400-line script cannot take new lines (the field holds at most 100),
and on 2026-12-01 the environments service rejected swapping it for the 27-line
`references/cloud-setup/setup-stub.sh` (ai-config#6276). This hook needs no change
to any environment.

WHAT IT DOES
------------
Only when CLAUDE_CODE_REMOTE=true, and only when the user-scope MCP config
(`$CLAUDE_CONFIG_DIR/.claude.json`, else `~/.claude.json`) has no `github` entry:
runs `install-github-mcp.sh` from this checkout and reports the result as
additionalContext. Claude Code reads MCP config before SessionStart hooks run, so
the tools load at the next start or resume of the session, not this one.

A config that cannot be read, or is not the shape Claude Code writes, counts as
registered: it is not evidence the server is missing, so the hook leaves it alone.

Opt out with AI_CONFIG_NO_GITHUB_MCP=1. It never blocks and always exits 0; any
failure, an unexpected one included, goes to stderr.
`AI_CONFIG_GITHUB_MCP_INSTALLER` overrides the installer path and
`AI_CONFIG_GITHUB_MCP_TIMEOUT` its timeout in seconds (default 100).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

# The installer downloads a ~10 MB release; it must fit the hook's 120-second budget.
DEFAULT_TIMEOUT = 100


def timeout() -> float:
    try:
        return float(os.environ.get("AI_CONFIG_GITHUB_MCP_TIMEOUT", DEFAULT_TIMEOUT))
    except ValueError:
        return DEFAULT_TIMEOUT


def config_path() -> Path:
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(config_dir) / ".claude.json" if config_dir else Path.home() / ".claude.json"


def registered() -> bool:
    try:
        config = json.loads(config_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        # An unreadable config is not evidence the server is missing; leave it alone.
        return True
    if not isinstance(config, dict):
        return True  # Not the shape Claude Code writes; leave it alone, as above.
    servers = config.get("mcpServers")
    if servers is None:
        return False
    # A non-object mcpServers is malformed too, so it also counts as registered.
    return not isinstance(servers, dict) or "github" in servers


def installer() -> Path:
    override = os.environ.get("AI_CONFIG_GITHUB_MCP_INSTALLER")
    if override:
        return Path(override)
    return Path(__file__).resolve().parent.parent / "scripts" / "install-github-mcp.sh"


def main() -> int:
    if os.environ.get("CLAUDE_CODE_REMOTE") != "true" or os.environ.get("AI_CONFIG_NO_GITHUB_MCP"):
        return 0
    if registered():
        return 0
    script = installer()
    if not script.is_file():
        print(f"register-github-mcp-cloud: {script} not found", file=sys.stderr)
        return 0
    try:
        out = subprocess.run(["bash", str(script)], capture_output=True, text=True, errors="replace",
                             timeout=timeout(), stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as err:
        print(f"register-github-mcp-cloud: {script}: {err}", file=sys.stderr)
        return 0
    if out.returncode != 0:
        print(f"register-github-mcp-cloud: {script} failed: "
              f"{(out.stderr or out.stdout).strip()}", file=sys.stderr)
        return 0
    json.dump({"hookSpecificOutput": {
        "hookEventName": "SessionStart",
        "additionalContext": (
            "Registered GitHub's official MCP server at user scope as `github` "
            "(scripts/install-github-mcp.sh). Its mcp__github__* tools load at the next "
            "start or resume of this session; until then use `gh api`."),
    }}, sys.stdout)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as err:  # noqa: BLE001 -- a setup hook must not fail session start
        print(f"register-github-mcp-cloud: unexpected error: {err!r}", file=sys.stderr)
        sys.exit(0)
