#!/usr/bin/env python3
"""Tests for hooks/refresh-stale-plugin-pin-cloud.py.

A fake `claude` script stands in for the CLI: `plugin marketplace update` advances the
fake marketplace repository by one commit, `plugin update` rewrites the pin to its HEAD.
  1. Remote, pin behind the repository after update: refreshes, reports old and new, reloadSkills.
  2. Remote, pin already HEAD: silent, no `plugin update` call.
  3. Not remote: silent, claude never called.
  4. AI_CONFIG_NO_AUTO_REFRESH=1: silent, claude never called.
  5. claude fails: exit 0, nothing on stdout, stderr says so.
  6. Synced copy present: `plugin uninstall`, no marketplace update, reported.
  7. Synced copy present and AI_CONFIG_NO_AUTO_REFRESH=1: still uninstalls.
  8. Synced copy present and AI_CONFIG_KEEP_MARKETPLACE_COPY=1: refreshes as in 1.
  9. Synced copy present, not remote: claude never called.
 10. Synced copy present, uninstall fails: exit 0, nothing on stdout.
 11. Synced copy present, only a project-scope install: no uninstall.
 12. Synced directory with no hooks/hooks.json: not counted, refreshes as in 1.
 13. setup-stub.sh as written: runs cloud-setup.sh, then uninstalls the marketplace copy.
 14. setup-stub.sh with account_syncs_ai_config=no: keeps the marketplace copy (ai-config#7611).
 15. setup-stub.sh with any other value: uninstalls, as the default does.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "lib"))
from shell_fixtures import write_fake_exe  # noqa: E402

HOOK = Path(sys.argv[1] if len(sys.argv) > 1 else
            os.path.join(os.path.dirname(__file__), "refresh-stale-plugin-pin-cloud.py"))
failures = []
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " " + detail))
    if not cond:
        failures.append(name)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True, env=ENV).stdout.strip()


FAKE = """#!/bin/sh
echo "$@" >> "$AI_CONFIG_PLUGINS_DIR/calls.log"
[ -n "$FAKE_FAIL" ] && { echo boom >&2; exit 1; }
case "$3" in
  update) [ -n "$FAKE_ADVANCE" ] && git -C "$AI_CONFIG_PLUGINS_DIR/marketplaces/m" commit -q --allow-empty -m next ;;
esac
if [ "$2" = update ]; then
  sha=$(git -C "$AI_CONFIG_PLUGINS_DIR/marketplaces/m" rev-parse HEAD)
  # No `sed -i`: BSD sed (macOS) reads its next argument as a backup suffix.
  f="$AI_CONFIG_PLUGINS_DIR/installed_plugins.json"
  sed "s/\\"gitCommitSha\\": \\"[0-9a-f]*\\"/\\"gitCommitSha\\": \\"$sha\\"/" "$f" > "$f.new" && mv "$f.new" "$f"
fi
"""


def scenario(remote=True, advance=True, extra=None, synced=False, scope="user"):
    d = Path(tempfile.mkdtemp())
    if synced:
        hooks = d / "synced" / "org_x" / "ai-config" / "hooks"
        hooks.mkdir(parents=True)
        if synced != "empty":
            (hooks / "hooks.json").write_text("{}", encoding="utf-8")
    mkt = d / "marketplaces" / "m"
    mkt.mkdir(parents=True)
    git(mkt, "init", "-q", "-b", "main")
    git(mkt, "commit", "-q", "--allow-empty", "-m", "one")
    old = git(mkt, "rev-parse", "HEAD")
    pin = old
    (d / "installed_plugins.json").write_text(json.dumps({"plugins": {
        "ai-config@m": [{"scope": scope, "gitCommitSha": pin}]}}), encoding="utf-8")
    fake = write_fake_exe(d, "claude", FAKE)
    env = {**ENV, "AI_CONFIG_PLUGINS_DIR": str(d), "AI_CONFIG_CLAUDE_BIN": fake,
           **({"FAKE_ADVANCE": "1"} if advance else {}),
           **(extra or {})}
    env.pop("CLAUDE_CODE_REMOTE", None)
    if remote:
        env["CLAUDE_CODE_REMOTE"] = "true"
    out = subprocess.run([sys.executable, str(HOOK)], input="{}", capture_output=True,
                         text=True, env=env)
    calls = (d / "calls.log").read_text(encoding="utf-8") if (d / "calls.log").exists() else ""
    return out, calls, pin


out, calls, pin = scenario()
data = json.loads(out.stdout or "{}").get("hookSpecificOutput", {})
check("1 refreshes", "plugin update ai-config@m" in calls and data.get("reloadSkills") is True
      and pin[:12] in data.get("additionalContext", ""), out.stdout + out.stderr)
out, calls, _ = scenario(advance=False)
check("2 current pin: no plugin update", out.stdout == "" and "plugin update" not in calls, calls)
out, calls, _ = scenario(remote=False)
check("3 not remote", out.stdout == "" and calls == "", calls)
out, calls, _ = scenario(extra={"AI_CONFIG_NO_AUTO_REFRESH": "1"})
check("4 opt out", out.stdout == "" and calls == "", calls)
out, calls, _ = scenario(extra={"FAKE_FAIL": "1"})
check("5 claude fails", out.returncode == 0 and out.stdout == "" and "boom" in out.stderr, out.stderr)
out, calls, _ = scenario(synced=True)
data = json.loads(out.stdout or "{}").get("hookSpecificOutput", {})
check("6 synced copy present: uninstalls, no refresh",
      calls == "plugin uninstall ai-config@m\n"
      and "Uninstalled ai-config@m" in data.get("additionalContext", ""), calls + out.stdout)
out, calls, _ = scenario(synced=True, extra={"AI_CONFIG_NO_AUTO_REFRESH": "1"})
check("7 synced copy + refresh opt-out: still uninstalls",
      calls == "plugin uninstall ai-config@m\n", calls)
out, calls, _ = scenario(synced=True, extra={"AI_CONFIG_KEEP_MARKETPLACE_COPY": "1"})
check("8 keep opt-out: refreshes as before",
      "uninstall" not in calls and "plugin update ai-config@m" in calls, calls)
out, calls, _ = scenario(synced=True, remote=False)
check("9 synced copy, not remote: claude never called", out.stdout == "" and calls == "", calls)
out, calls, _ = scenario(synced=True, extra={"FAKE_FAIL": "1"})
check("10 uninstall fails: exit 0, nothing on stdout",
      out.returncode == 0 and out.stdout == "" and "boom" in out.stderr, out.stderr)
out, calls, _ = scenario(synced=True, scope="project")
check("11 synced copy, project-scope install only: no uninstall",
      out.stdout == "" and calls == "", calls)
out, calls, _ = scenario(synced="empty")
check("12 synced directory without hooks.json: refreshes, no uninstall",
      "uninstall" not in calls and "plugin update ai-config@m" in calls, calls)


def stub_calls(setting):
    """What setup-stub.sh runs, with a fake `curl` that serves a fake cloud-setup.sh."""
    stub = Path(__file__).resolve().parent.parent / "references" / "cloud-setup" / "setup-stub.sh"
    text = stub.read_text(encoding="utf-8")
    default = "\naccount_syncs_ai_config=yes\n"
    assert text.count(default) == 1, "setup-stub.sh lost its account_syncs_ai_config=yes line"
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        log = d / "calls.log"
        write_fake_exe(d, "curl", """#!/bin/sh
while [ $# -gt 0 ]; do [ "$1" = -o ] && echo 'echo cloud-setup >> "$STUB_LOG"' > "$2"; shift; done
""")
        write_fake_exe(d, "claude", """#!/bin/sh
echo "claude $@" >> "$STUB_LOG"
""")
        (d / "stub.sh").write_text(text.replace(default, f"\naccount_syncs_ai_config={setting}\n"),
                                   encoding="utf-8")
        out = subprocess.run(["bash", str(d / "stub.sh")], capture_output=True, text=True,
                             encoding="utf-8", errors="replace",
                             env={**os.environ, "STUB_LOG": str(log),
                                  "PATH": f"{d}{os.pathsep}{os.environ['PATH']}"})
        return out.returncode, log.read_text(encoding="utf-8") if log.exists() else out.stderr


if sys.platform.startswith("linux"):  # the stub runs only in a Linux container, with GNU mktemp
    got = stub_calls("yes")
    check("13 stub: uninstalls after cloud-setup.sh",
          got == (0, "cloud-setup\nclaude plugin uninstall ai-config@Morrison-Lab\n"), str(got))
    got = stub_calls("no")
    check("14 stub: keeps the marketplace copy", got == (0, "cloud-setup\n"), str(got))
    got = stub_calls("noo")
    check("15 stub: a mistyped setting uninstalls, as the default does",
          got == (0, "cloud-setup\nclaude plugin uninstall ai-config@Morrison-Lab\n"), str(got))
sys.exit(1 if failures else 0)
