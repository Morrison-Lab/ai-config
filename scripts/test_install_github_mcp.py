#!/usr/bin/env python3
"""Tests for scripts/install-github-mcp.sh (ai-config#6265).

No network and no real `claude`: a fake `claude` on PATH keeps the user-scope
`mcpServers` map in $CLAUDE_CONFIG_DIR/.claude.json, the file the installer
reads. It stores a simplified entry and accepts only the exact command forms
the installer uses, so it tests the installer's control flow, not the real
CLI's entry schema. A fake `github-mcp-server` on PATH lets the wrapper's
`--fetch` succeed without a download. Environment knobs make the fake fail an `add`,
leave a partial entry behind, or fail the restore, so each rollback branch runs.

Run: python3 scripts/test_install_github_mcp.py
"""
import json
import os
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
INSTALLER = os.path.join(HERE, "install-github-mcp.sh")

sys.path.insert(0, os.path.join(HERE, "lib"))
from findbash import isolated_bash  # noqa: E402
from shell_fixtures import sh_path, system_env  # noqa: E402

FAKE_CLAUDE = """#!{python}
import json, os, sys
path = os.path.join(os.environ["CLAUDE_CONFIG_DIR"], ".claude.json")
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
try:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
except FileNotFoundError:
    data = {{}}
servers = data.setdefault("mcpServers", {{}})
def save():
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
args = sys.argv[1:]
# Accept only the exact forms install-github-mcp.sh uses, so a change to how it
# calls claude fails these tests instead of being misread by this fake.
expected = (
    ["mcp", "remove", "github", "--scope", "user"],
    ["mcp", "get", "github"],
)
if not (args in expected
        or args[:3] == ["mcp", "add", "github"] and args[3:6] == ["--scope", "user", "--"] and len(args) == 7
        or args[:3] == ["mcp", "add-json", "github"] and args[4:] == ["--scope", "user"]):
    sys.exit(2)
if args[:2] == ["mcp", "remove"]:
    if os.environ.get("FAKE_REMOVE_FAIL") or args[2] not in servers:
        sys.exit(1)
    del servers[args[2]]
    save()
elif args[:2] == ["mcp", "get"]:
    sys.exit(0 if args[2] in servers else 1)
elif args[:2] == ["mcp", "add-json"]:
    if os.environ.get("FAKE_ADDJSON_FAIL") or args[2] in servers:
        sys.exit(1)
    servers[args[2]] = json.loads(args[3])
    save()
elif args[:2] == ["mcp", "add"]:
    if args[2] in servers:
        sys.exit(1)
    if os.environ.get("FAKE_ADD_FAIL"):
        if os.environ.get("FAKE_ADD_PARTIAL"):
            servers[args[2]] = {{"partial": True}}
            save()
        sys.exit(1)
    servers[args[2]] = {{"command": args[args.index("--") + 1]}}
    save()
else:
    sys.exit(2)
"""


def write_exe(path, body):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(body)
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)


def main():
    failures = []

    def check(name, cond, detail=""):
        if not cond:
            failures.append(f"{name}: {detail}")

    with tempfile.TemporaryDirectory() as tmp:
        bindir = os.path.join(tmp, "bin")
        os.makedirs(bindir)
        write_exe(os.path.join(bindir, "claude"), FAKE_CLAUDE.format(python=sh_path(sys.executable)))
        write_exe(os.path.join(bindir, "github-mcp-server"), "#!/bin/sh\nexit 0\n")
        old = {"command": "/old/github-mcp-server.sh"}
        case_no = [0]
        bash, system_dirs = isolated_bash()
        if os.name == "nt":
            # The installer calls python3, which Git for Windows does not ship.
            system_dirs.append(os.path.dirname(sys.executable))

        def run(old_entry, path=None, old_wrapper=None, **knobs):
            case_no[0] += 1
            root = os.path.join(tmp, f"case{case_no[0]}")
            config = os.path.join(root, "config")
            data_home = sh_path(os.path.join(root, "data"))
            os.makedirs(config)
            if old_wrapper is not None:
                os.makedirs(os.path.join(data_home, "ai-config"))
                write_exe(os.path.join(data_home, "ai-config", "github-mcp-server.sh"), old_wrapper)
            if old_entry is not None:
                with open(os.path.join(config, ".claude.json"), "w", encoding="utf-8") as fh:
                    json.dump({"mcpServers": {"github": old_entry}}, fh)
            log = os.path.join(root, "claude.log")
            env = {**system_env(), "HOME": os.path.join(root, "home"),
                   "PATH": os.pathsep.join([path or bindir, *system_dirs]),
                   "CLAUDE_CONFIG_DIR": config, "XDG_DATA_HOME": data_home,
                   "FAKE_LOG": log}
            env.update({k: "1" for k in knobs})
            r = subprocess.run([bash, INSTALLER], env=env, capture_output=True,
                               text=True, timeout=60, check=False)
            try:
                with open(os.path.join(config, ".claude.json"), encoding="utf-8") as fh:
                    servers = json.load(fh).get("mcpServers", {})
            except FileNotFoundError:
                servers = {}
            calls = open(log, encoding="utf-8").read() if os.path.exists(log) else ""
            wrapper = f"{data_home}/ai-config/github-mcp-server.sh"
            return r, servers.get("github"), calls, wrapper

        # 1. A first install copies the wrapper and registers it.
        r, entry, calls, wrapper = run(None)
        check("fresh exit", r.returncode == 0, r.stderr)
        check("fresh wrapper", os.access(wrapper, os.X_OK), wrapper)
        check("fresh entry", entry == {"command": wrapper}, str(entry))
        check("fresh no remove", "mcp remove" not in calls, calls)

        # 2. A re-install finds the old entry under CLAUDE_CONFIG_DIR and replaces it.
        r, entry, calls, wrapper = run(old)
        check("replace exit", r.returncode == 0, r.stderr)
        check("replace entry", entry == {"command": wrapper}, str(entry))
        check("replace removed first", calls.startswith("mcp remove github"), calls)

        # 3. A failed add puts the old entry back and says so.
        r, entry, calls, _ = run(old, FAKE_ADD_FAIL=1)
        check("restore exit", r.returncode != 0, r.stdout)
        check("restore entry", entry == old, str(entry))
        check("restore message", "restored the earlier one" in r.stderr, r.stderr)

        # 4. A failed add that leaves a partial entry has it cleared before the restore.
        r, entry, calls, _ = run(old, FAKE_ADD_FAIL=1, FAKE_ADD_PARTIAL=1)
        check("partial exit", r.returncode != 0, r.stdout)
        check("partial entry", entry == old, str(entry))
        check("partial cleared", calls.count("mcp remove github") == 2, calls)

        # 5. A failed first install reports it and leaves nothing registered.
        r, entry, calls, _ = run(None, FAKE_ADD_FAIL=1)
        check("fail fresh exit", r.returncode != 0, r.stdout)
        check("fail fresh entry", entry is None, str(entry))
        check("fail fresh message", "registering the github MCP server failed" in r.stderr,
              r.stderr)

        # 6. A failed restore says the server is now unregistered.
        r, entry, calls, _ = run(old, FAKE_ADD_FAIL=1, FAKE_ADDJSON_FAIL=1)
        check("lost exit", r.returncode != 0, r.stdout)
        check("lost entry", entry is None, str(entry))
        check("lost message", "now unregistered" in r.stderr, r.stderr)

        # 7. A partial entry that cannot be removed stops before any restore.
        r, entry, calls, _ = run(None, FAKE_ADD_FAIL=1, FAKE_ADD_PARTIAL=1, FAKE_REMOVE_FAIL=1)
        check("stuck exit", r.returncode != 0, r.stdout)
        check("stuck message", "could not be removed" in r.stderr, r.stderr)
        check("stuck no restore", "add-json" not in calls, calls)
        check("stuck entry left", entry == {"partial": True}, str(entry))

        # 8. A failed binary download leaves the installed wrapper and the
        # registration untouched, and calls claude for nothing.
        nofetch = os.path.join(tmp, "nofetch")
        os.makedirs(nofetch)
        write_exe(os.path.join(nofetch, "claude"), FAKE_CLAUDE.format(python=sh_path(sys.executable)))
        write_exe(os.path.join(nofetch, "curl"), "#!/bin/sh\nexit 22\n")
        r, entry, calls, wrapper = run(old, path=nofetch, old_wrapper="#!/bin/sh\necho old\n")
        check("fetch fail exit", r.returncode != 0, r.stdout)
        # A platform with no pinned checksum fails the fetch before the download.
        check("fetch fail message",
              "download failed" in r.stderr or "no pinned checksum" in r.stderr, r.stderr)
        with open(wrapper, encoding="utf-8") as fh:
            check("fetch fail wrapper kept", fh.read() == "#!/bin/sh\necho old\n", wrapper)
        check("fetch fail no staged file",
              os.listdir(os.path.dirname(wrapper)) == ["github-mcp-server.sh"],
              str(os.listdir(os.path.dirname(wrapper))))
        check("fetch fail entry kept", entry == old, str(entry))
        check("fetch fail no claude calls", calls == "", calls)

    if failures:
        print("FAIL")
        for f in failures:
            print("  " + f)
        return 1
    print("ok: 8 cases")
    return 0


if __name__ == "__main__":
    sys.exit(main())
