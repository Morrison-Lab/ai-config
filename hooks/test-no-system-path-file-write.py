#!/usr/bin/env python3
"""Tests for hooks/no-system-path-file-write.py (ai-config#5479).

Every case feeds the hook a JSON payload. No file outside a temporary
directory is written.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "lib"))
from hook_list import read_hook_list  # noqa: E402

HOOK = Path(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith(".py")
            else Path(__file__).resolve().parent / "no-system-path-file-write.py")


def run(path, tool="Write", key="file_path", cwd="/work/project", raw=None, env=None, hook=HOOK):
    """The hook's deny reason for a write to PATH, or '' when it allows."""
    payload = raw if raw is not None else json.dumps(
        {"tool_name": tool, "cwd": cwd, "tool_input": {key: path, "content": "x"}})
    clean = {k: v for k, v in os.environ.items() if k != "ALLOW_SYSTEM_FILE_WRITE"}
    done = subprocess.run([sys.executable, str(hook)], input=payload,
                          capture_output=True, text=True, encoding="utf-8", check=True,
                          env={**clean, **(env or {})})
    if not done.stdout.strip():
        return ""
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    return out["permissionDecisionReason"]


class Denies(unittest.TestCase):
    def test_system_files(self):
        for path in ("/etc/passwd", "/etc/sudoers.d/me", "/usr/bin/python3", "/usr/lib/x.so",
                     "/bin/sh", "/sbin/init", "/lib/x", "/lib64/x", "/boot/grub/grub.cfg",
                     "/var/lib/dpkg/status", "/proc/sys/kernel/panic", "/sys/power/state",
                     "/System/x", "/Library/LaunchDaemons/x.plist", "/private/etc/hosts",
                     "/System/Volumes/Data/private/etc/hosts", "/System/Volumes/Data"):
            with self.subTest(path=path):
                self.assertIn("Refused", run(path))

    def test_the_path_is_resolved_first(self):
        for path in ("/tmp/../etc/hosts", "//etc/hosts", "/etc//hosts", "../../etc/hosts"):
            with self.subTest(path=path):
                self.assertIn("`/etc/hosts`", run(path))

    def test_every_write_tool(self):
        for tool, key in (("Edit", "file_path"), ("MultiEdit", "file_path"),
                          ("NotebookEdit", "notebook_path"), ("write_to_file", "TargetFile")):
            with self.subTest(tool=tool):
                self.assertIn(tool, run("/etc/hosts", tool=tool, key=key))

    @unittest.skipIf(os.name == "nt", "symbolic links need a privilege on Windows")
    def test_a_link_to_a_system_file(self):
        with tempfile.TemporaryDirectory() as folder:
            link = os.path.join(folder, "settings")
            os.symlink("/etc", link)
            self.assertIn("system tree", run(os.path.join(link, "hosts")))

    def test_a_missing_or_broken_message_file_still_denies(self):
        for text in (None, "Refused: {unknown}", "Refused: {"):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as folder:
                copy = Path(folder) / "hooks" / HOOK.name
                (copy.parent / "messages").mkdir(parents=True)
                shutil.copy(HOOK, copy)
                shutil.copytree(HOOK.parent.parent / "scripts" / "lib",
                                Path(folder) / "scripts" / "lib",
                                ignore=shutil.ignore_patterns("__pycache__"))
                if text is not None:
                    (copy.parent / "messages" / f"{HOOK.stem}.md").write_text(text, encoding="utf-8")
                found = run("/etc/hosts", hook=copy)
                self.assertIn("`/etc/hosts`", found)
                self.assertIn("ALLOW_SYSTEM_FILE_WRITE=1", found)


class Allows(unittest.TestCase):
    def test_ordinary_files(self):
        for path in ("/work/project/etc/passwd", "notes.md", "etc/hosts", "/tmp/etc/hosts",
                     "/etcetera/x", "/usr/local/bin/tool", "/usr/local/etc/tool.conf",
                     "/usr/src/app/main.py",
                     "/opt/tool/x", "/home/tester/.bashrc", "~/usr/x", "/app/main.py",
                     "/var/lib/postgresql/x", "/usr/share/nginx/html/index.html",
                     "/syslog/x", "/process/x",
                     "/System/Volumes/Data/Users/me/x.py"):
            with self.subTest(path=path):
                self.assertEqual("", run(path))

    def test_other_tools(self):
        for tool in ("Read", "Bash", "Grep"):
            with self.subTest(tool=tool):
                self.assertEqual("", run("/etc/hosts", tool=tool))

    def test_the_session_override(self):
        self.assertEqual("", run("/etc/hosts", env={"ALLOW_SYSTEM_FILE_WRITE": "1"}))
        self.assertIn("Refused", run("/etc/hosts", env={"ALLOW_SYSTEM_FILE_WRITE": "0"}))

    def test_unreadable_input(self):
        for raw in ("", "[]", "not json", '{"tool_name": "Write"}',
                    '{"tool_name": "Write", "tool_input": "/etc/hosts"}',
                    '{"tool_name": 3, "tool_input": {"file_path": "/etc/hosts"}}'):
            with self.subTest(raw=raw):
                self.assertEqual("", run(None, raw=raw))


class Registration(unittest.TestCase):
    def test_hooks_json_sends_every_file_tool(self):
        hooks = read_hook_list(HOOK.parent / "hooks.json")
        matchers = [group["matcher"] for group in hooks["hooks"]["PreToolUse"]
                    if any(h.get("script") == HOOK.name for h in group["hooks"])]
        self.assertEqual(1, len(matchers))
        self.assertEqual({"Edit", "Write", "MultiEdit", "NotebookEdit"},
                         set(matchers[0].split("|")))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
