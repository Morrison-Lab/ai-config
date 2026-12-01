#!/usr/bin/env python3
"""Tests for hooks/register-github-mcp-cloud.py.

A fake installer stands in for scripts/install-github-mcp.sh: it appends to a log,
and fails when FAKE_FAIL is set.
  1. Remote, no MCP config file: runs the installer, reports additionalContext.
  2. Remote, config holds other servers only, or an empty mcpServers, or
     CLAUDE_CONFIG_DIR does not exist yet: runs the installer.
  3. Remote, `github` already registered: silent, installer not run.
  4. Remote, `github` registered under CLAUDE_CONFIG_DIR only: silent, installer not run.
  5. Remote, config is not JSON: silent, installer not run.
  6. Not remote: silent, installer not run.
  7. AI_CONFIG_NO_GITHUB_MCP=1: silent, installer not run.
  8. Installer fails: exit 0, nothing on stdout, stderr says so, even when its
     output is not UTF-8.
  9. Config is JSON but not an object (null, a list), or mcpServers is not an object
     (a list, null): silent, installer not run.
 10. Installer path missing: exit 0, nothing on stdout, stderr names it.
 11. Installer outlives AI_CONFIG_GITHUB_MCP_TIMEOUT: exit 0, nothing on stdout, stderr
     says so, and a child the installer started is stopped too. A child that left
     the process group and holds the pipes open does not keep the hook waiting.
     The timeout setting keeps only a finite, positive value up to the default.
 12. Another copy of the hook holds the lock: silent, installer not run.
On a non-POSIX machine the hook does nothing, so only that is checked (case 0).
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HOOK = Path(sys.argv[1] if len(sys.argv) > 1 else
            os.path.join(os.path.dirname(__file__), "register-github-mcp-cloud.py"))
failures = []

FAKE = """#!/bin/sh
echo ran >> "$FAKE_LOG"
if [ -n "$FAKE_CHILD" ]; then sleep 30 & echo $! > "$FAKE_CHILD"; fi
[ -n "$FAKE_ESCAPE" ] && { setsid sleep 30 & }
[ -n "$FAKE_SLEEP" ] && sleep "$FAKE_SLEEP"
[ -n "$FAKE_BYTES" ] && printf 'bad \\377 byte\\n' >&2
[ -n "$FAKE_FAIL" ] && { echo boom >&2; exit 1; }
exit 0
"""


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " " + detail))
    if not cond:
        failures.append(name)


def scenario(remote=True, home_config=None, dir_config=None, extra=None):
    d = Path(tempfile.mkdtemp())
    home = d / "home"
    home.mkdir()
    fake = d / "install.sh"
    fake.write_text(FAKE, encoding="utf-8")
    log = d / "calls.log"
    env = {k: v for k, v in os.environ.items()
           if k not in ("CLAUDE_CODE_REMOTE", "CLAUDE_CONFIG_DIR", "AI_CONFIG_NO_GITHUB_MCP")}
    env.update({"HOME": str(home), "AI_CONFIG_GITHUB_MCP_INSTALLER": str(fake),
                "FAKE_LOG": str(log)})
    if remote:
        env["CLAUDE_CODE_REMOTE"] = "true"
    if home_config is not None:
        (home / ".claude.json").write_text(home_config, encoding="utf-8")
    if dir_config is not None:
        cfg = d / "cfg"
        cfg.mkdir()
        (cfg / ".claude.json").write_text(dir_config, encoding="utf-8")
        env["CLAUDE_CONFIG_DIR"] = str(cfg)
    env.update(extra or {})
    out = subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, env=env)
    ran = log.exists()
    return out, ran


def silent(name, out, ran):
    check(f"{name}: exit 0", out.returncode == 0, out.stderr)
    check(f"{name}: installer not run", not ran)
    check(f"{name}: no stdout", out.stdout == "", out.stdout)


if os.name != "posix":
    # The hook does nothing off POSIX (cloud containers are Linux), so check only that.
    silent("0 non-POSIX remote session", *scenario())
    if failures:
        sys.exit(1)
    print("all passed (non-POSIX: only case 0 applies)")
    sys.exit(0)

import fcntl  # noqa: E402 -- POSIX only, after the platform gate above

GITHUB = json.dumps({"mcpServers": {"github": {"type": "stdio", "command": "x"}}})
OTHER = json.dumps({"mcpServers": {"other": {"type": "stdio", "command": "y"}}})

out, ran = scenario()
check("1 no config: exit 0", out.returncode == 0, out.stderr)
check("1 no config: installer run", ran)
try:
    ctx = json.loads(out.stdout)["hookSpecificOutput"]
    check("1 no config: SessionStart event", ctx.get("hookEventName") == "SessionStart")
    check("1 no config: names the next start", "next" in ctx.get("additionalContext", ""))
except (ValueError, KeyError) as err:
    check("1 no config: stdout is hook JSON", False, f"{err}: {out.stdout!r}")

out, ran = scenario(home_config=OTHER)
check("2 other servers: installer run", ran)
check("2 other servers: reports", "additionalContext" in out.stdout, out.stdout)

out, ran = scenario(extra={"CLAUDE_CONFIG_DIR": str(Path(tempfile.mkdtemp()) / "not" / "yet")})
check("2c CLAUDE_CONFIG_DIR not created yet: installer run", ran, out.stderr)

silent("3 registered", *scenario(home_config=GITHUB))
silent("4 registered under CLAUDE_CONFIG_DIR", *scenario(home_config=OTHER, dir_config=GITHUB))
silent("5 config not JSON", *scenario(home_config="{not json"))
silent("6 not remote", *scenario(remote=False))
silent("7 opted out", *scenario(extra={"AI_CONFIG_NO_GITHUB_MCP": "1"}))

out, ran = scenario(extra={"FAKE_FAIL": "1"})
check("8 installer fails: exit 0", out.returncode == 0, out.stderr)
check("8 installer fails: installer run", ran)
check("8 installer fails: no stdout", out.stdout == "", out.stdout)
check("8 installer fails: stderr says so", "failed" in out.stderr, out.stderr)

out, ran = scenario(home_config=json.dumps({"mcpServers": {}}))
check("2b empty mcpServers: installer run", ran)

out, ran = scenario(extra={"FAKE_FAIL": "1", "FAKE_BYTES": "1"})
check("8b non-UTF-8 installer output: exit 0", out.returncode == 0, out.stderr)
check("8b non-UTF-8 installer output: reported as a failure", "failed" in out.stderr, out.stderr)

silent("9a config is null", *scenario(home_config="null"))
silent("9b config is a list", *scenario(home_config="[]"))
silent("9c mcpServers is a list", *scenario(home_config=json.dumps({"mcpServers": []})))
silent("9d mcpServers is null", *scenario(home_config=json.dumps({"mcpServers": None})))

out, ran = scenario(extra={"AI_CONFIG_GITHUB_MCP_INSTALLER": "/nonexistent/install.sh"})
check("10 installer missing: exit 0", out.returncode == 0, out.stderr)
check("10 installer missing: no stdout", out.stdout == "", out.stdout)
check("10 installer missing: stderr names it", "not found" in out.stderr, out.stderr)

child_pid_file = Path(tempfile.mkdtemp()) / "child.pid"
started = time.monotonic()
out, ran = scenario(extra={"FAKE_SLEEP": "5", "AI_CONFIG_GITHUB_MCP_TIMEOUT": "1",
                           "FAKE_CHILD": str(child_pid_file)})
elapsed = time.monotonic() - started
# The child sleeps 30 s holding the output pipe: a hook that killed only the shell
# would wait on that pipe until the child exits.
check("11 installer times out: hook returns promptly", elapsed < 15, f"{elapsed:.1f} s")
check("11 installer times out: exit 0", out.returncode == 0, out.stderr)
check("11 installer times out: installer run", ran)
check("11 installer times out: no stdout", out.stdout == "", out.stdout)
check("11 installer times out: stderr says so", "timed out" in out.stderr, out.stderr)
child_alive = True
try:
    child_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
    for _ in range(20):  # a killed child may take a moment to be reaped by init
        try:
            os.kill(child_pid, 0)
        except ProcessLookupError:
            child_alive = False
            break
        # A container whose PID 1 never reaps leaves the killed child a zombie, which
        # os.kill still finds; a zombie has stopped running, so it counts as stopped.
        try:
            stat = Path(f"/proc/{child_pid}/stat").read_text(encoding="utf-8")
            if stat.rsplit(")", 1)[1].split()[0] == "Z":
                child_alive = False
                break
        except (OSError, IndexError):
            pass
        time.sleep(0.1)
except (OSError, ValueError) as err:
    check("11 installer times out: child pid recorded", False, str(err))
check("11 installer times out: installer's child stopped", not child_alive)

# 11b. A child that left the process group keeps the pipes open: the hook still returns.
started = time.monotonic()
out, ran = scenario(extra={"FAKE_SLEEP": "5", "AI_CONFIG_GITHUB_MCP_TIMEOUT": "1", "FAKE_ESCAPE": "1"})
elapsed = time.monotonic() - started
check("11b escaped child holds the pipes: exit 0", out.returncode == 0, out.stderr)
check("11b escaped child holds the pipes: hook returns promptly", elapsed < 15, f"{elapsed:.1f} s")

# 11c. timeout() keeps only a finite, positive value no longer than the default.
spec = importlib.util.spec_from_file_location("register_hook", HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)
for raw, want in (("1", 1.0), ("180", hook.DEFAULT_TIMEOUT), ("nan", hook.DEFAULT_TIMEOUT),
                  ("inf", hook.DEFAULT_TIMEOUT), ("0", hook.DEFAULT_TIMEOUT),
                  ("-5", hook.DEFAULT_TIMEOUT), ("abc", hook.DEFAULT_TIMEOUT)):
    os.environ["AI_CONFIG_GITHUB_MCP_TIMEOUT"] = raw
    got = hook.timeout()
    check(f"11c timeout {raw!r} -> {want}", got == want, f"got {got}")
os.environ.pop("AI_CONFIG_GITHUB_MCP_TIMEOUT", None)

# 12. Another copy holds the lock: this one does nothing.
d12 = Path(tempfile.mkdtemp())
(d12 / "home").mkdir()
with open(d12 / "home" / ".claude.json.github-mcp.lock", "a", encoding="utf-8") as held:
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    fake12 = d12 / "install.sh"
    fake12.write_text(FAKE, encoding="utf-8")
    env12 = {k: v for k, v in os.environ.items()
             if k not in ("CLAUDE_CONFIG_DIR", "AI_CONFIG_NO_GITHUB_MCP")}
    env12.update({"HOME": str(d12 / "home"), "CLAUDE_CODE_REMOTE": "true",
                  "AI_CONFIG_GITHUB_MCP_INSTALLER": str(fake12), "FAKE_LOG": str(d12 / "calls.log")})
    out = subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, env=env12)
silent("12 lock held by another copy", out, (d12 / "calls.log").exists())

if failures:
    print(f"{len(failures)} failure(s)")
    sys.exit(1)
print("all passed")
