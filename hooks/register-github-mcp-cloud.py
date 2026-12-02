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
Only when CLAUDE_CODE_REMOTE=true on a POSIX system, and only when the user-scope MCP config
(`$CLAUDE_CONFIG_DIR/.claude.json`, else `~/.claude.json`) has no `github` entry:
runs `install-github-mcp.sh` from this checkout and reports the result as
additionalContext. Claude Code reads MCP config before SessionStart hooks run, so
the tools load at the next start or resume of the session, not this one.

A config that cannot be read, or is not the shape Claude Code writes, counts as
registered: it is not evidence the server is missing, so the hook leaves it alone.
A lock file beside the config (`.claude.json.github-mcp.lock`) lets only one copy of
the hook install at a time; a copy that finds it held does nothing. On timeout the
installer's whole process group is killed, so no download is left running.

Opt out with AI_CONFIG_NO_GITHUB_MCP=1. It never blocks and always exits 0; any
failure, an unexpected one included, goes to stderr.
`AI_CONFIG_GITHUB_MCP_INSTALLER` overrides the installer path and
`AI_CONFIG_GITHUB_MCP_TIMEOUT` its timeout in seconds (default and maximum 100; a
value that is not a finite positive number falls back to the default).
"""
from __future__ import annotations

import json
import math
import os
import signal
import subprocess
import sys
from pathlib import Path

# The installer downloads a ~10 MB release; it must fit the hook's 120-second budget.
DEFAULT_TIMEOUT = 100


def timeout() -> float:
    """The installer's timeout: a finite, positive value no longer than the default.

    The default leaves room, inside the hook's 120-second budget in hooks.json, for the
    5-second drain after a kill; a longer value would let the host kill this hook first
    and leave the installer's process group running.
    """
    try:
        value = float(os.environ.get("AI_CONFIG_GITHUB_MCP_TIMEOUT", DEFAULT_TIMEOUT))
    except ValueError:
        return DEFAULT_TIMEOUT
    if not math.isfinite(value) or value <= 0:
        return DEFAULT_TIMEOUT
    return min(value, DEFAULT_TIMEOUT)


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
    if "mcpServers" not in config:
        return False
    servers = config["mcpServers"]
    # A non-object mcpServers, null included, is malformed too, so it counts as registered.
    return not isinstance(servers, dict) or "github" in servers


def installer() -> Path:
    override = os.environ.get("AI_CONFIG_GITHUB_MCP_INSTALLER")
    if override:
        return Path(override)
    return Path(__file__).resolve().parent.parent / "scripts" / "install-github-mcp.sh"


def run_installer(script: Path) -> tuple[int, str] | None:
    """Run the installer in its own process group; on timeout, kill the whole group.

    Killing only the shell would leave its download wrapper and curl running.
    Returns (returncode, output) or None when it failed to start or timed out.
    """
    try:
        proc = subprocess.Popen(["bash", str(script)], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, errors="replace", start_new_session=True)
    except OSError as err:
        print(f"register-github-mcp-cloud: {script}: {err}", file=sys.stderr)
        return None
    try:
        out, err = proc.communicate(timeout=timeout())
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            # A descendant that left the group could hold the pipes open; do not wait on it.
            proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        print(f"register-github-mcp-cloud: {script} timed out after {timeout():g} s; "
              "stopped it and its children", file=sys.stderr)
        return None
    return proc.returncode, (err or out).strip()


def main() -> int:
    if os.environ.get("CLAUDE_CODE_REMOTE") != "true" or os.environ.get("AI_CONFIG_NO_GITHUB_MCP"):
        return 0
    if os.name != "posix":
        return 0  # cloud containers are Linux; the lock and process group need POSIX
    if registered():
        return 0
    script = installer()
    if not script.is_file():
        print(f"register-github-mcp-cloud: {script} not found", file=sys.stderr)
        return 0
    # Two copies of this plugin (the marketplace one and the claude.ai-synced one) can
    # run this hook at once. The installer removes a registration whose re-add fails,
    # so one copy's failure could undo the other's success. Hold one lock per config
    # across the check and the install; a copy that finds it held leaves the work to
    # the holder.
    import fcntl  # POSIX only; imported here so a local Windows session never loads it
    lock_path = config_path().with_name(config_path().name + ".github-mcp.lock")
    try:
        # A fresh container's CLAUDE_CONFIG_DIR may not exist yet; the installer makes it.
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock = open(lock_path, "a", encoding="utf-8")
    except OSError as err:
        print(f"register-github-mcp-cloud: cannot open {lock_path}: {err}", file=sys.stderr)
        return 0
    with lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        if registered():
            return 0
        result = run_installer(script)
    if result is None:
        return 0
    code, output = result
    if code != 0:
        print(f"register-github-mcp-cloud: {script} failed: {output}", file=sys.stderr)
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
