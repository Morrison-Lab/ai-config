#!/usr/bin/env python3
"""Tests for scripts/update-plugin-pins.py.

A fake `claude` executable records each call (its arguments and working
directory) and, on `plugin update`, moves the matching pin in a fake
`installed_plugins.json`, so the tests can check that each scope is updated
from its own folder and that a missing folder is reported, not touched.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from shell_fixtures import write_fake_exe  # noqa: E402

SCRIPT = Path(__file__).resolve().parent / "update-plugin-pins.py"

FAKE_CLAUDE = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
log = Path(os.environ["FAKE_LOG"])
with log.open("a") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd()}) + "\\n")
if sys.argv[1:3] == ["plugin", "update"]:
    if os.environ.get("FAKE_FAIL") and os.environ["FAKE_FAIL"] in os.getcwd():
        print("boom"); sys.exit(1)
    if os.environ.get("FAKE_LATEST") and "--scope" in sys.argv:
        print(f"ai-config is already at the latest version ({os.environ['FAKE_LATEST']}).")
        sys.exit(0)
    path = Path(os.environ["AI_CONFIG_PLUGINS_DIR"]) / "installed_plugins.json"
    rec = json.loads(path.read_text())
    scope = sys.argv[sys.argv.index("--scope") + 1] if "--scope" in sys.argv else "user"
    cwd = os.path.realpath(os.getcwd())
    for e in rec["plugins"]["ai-config@Morrison-Lab"]:
        if e["scope"] == scope and (scope == "user" or os.path.realpath(e["projectPath"]) == cwd):
            e["gitCommitSha"] = "new" + "0" * 37
    path.write_text(json.dumps(rec))
print("ok")
"""


class UpdatePluginPins(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.plugins = self.tmp / "plugins"
        self.plugins.mkdir()
        self.proj = self.tmp / "proj"
        self.proj.mkdir()
        fake = write_fake_exe(self.tmp, "claude", FAKE_CLAUDE)
        self.log = self.tmp / "log.jsonl"
        entries = [
            {"scope": "user", "gitCommitSha": "a" * 40},
            {"scope": "project", "projectPath": str(self.proj), "gitCommitSha": "b" * 40},
            {"scope": "project", "projectPath": str(self.tmp / "gone"),
             "gitCommitSha": "c" * 40},
        ]
        (self.plugins / "installed_plugins.json").write_text(
            json.dumps({"version": 2, "plugins": {"ai-config@Morrison-Lab": entries}}),
            encoding="utf-8")
        self.env = {**os.environ, "AI_CONFIG_PLUGINS_DIR": str(self.plugins),
                    "CLAUDE_BIN": fake, "FAKE_LOG": str(self.log),
                    "HOME": str(self.tmp)}

    def run_script(self, *argv, **extra):
        return subprocess.run([sys.executable, str(SCRIPT), *argv], capture_output=True,
                              text=True, env={**self.env, **extra})

    def calls(self):
        return [json.loads(x) for x in self.log.read_text(encoding="utf-8").splitlines()]

    def test_each_scope_updates_from_its_own_folder(self):
        out = self.run_script()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        calls = self.calls()
        self.assertEqual(calls[0]["argv"], ["plugin", "marketplace", "update", "Morrison-Lab"])
        project = [c for c in calls if "--scope" in c["argv"]]
        self.assertEqual(len(project), 1, calls)
        self.assertEqual(os.path.realpath(project[0]["cwd"]), os.path.realpath(self.proj))
        self.assertIn("bbbbbbbbbbbb -> new000000000", out.stdout)
        self.assertIn("aaaaaaaaaaaa -> new000000000", out.stdout)

    def test_missing_folder_is_reported_and_skipped(self):
        out = self.run_script()
        self.assertIn("gone", out.stdout)
        self.assertFalse(any(str(self.tmp / "gone") in c["cwd"] for c in self.calls()))
        rec = json.loads((self.plugins / "installed_plugins.json").read_text(encoding="utf-8"))
        gone = [e for e in rec["plugins"]["ai-config@Morrison-Lab"]
                if e.get("projectPath", "").endswith("gone")]
        self.assertEqual(gone[0]["gitCommitSha"], "c" * 40)

    def test_failure_exits_nonzero(self):
        out = self.run_script(FAKE_FAIL="proj")
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("FAILED", out.stdout)

    def test_a_pin_that_did_not_move_is_a_failure(self):
        # ai-config#6742: the update answered for another install record.
        out = self.run_script(FAKE_LATEST="fad8c6d7e7eb")
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("FAILED  bbbbbbbbbbbb -> bbbbbbbbbbbb", out.stdout)
        self.assertIn("another install record", out.stdout)

    def test_a_pin_already_at_the_latest_is_ok(self):
        out = self.run_script(FAKE_LATEST="bbbbbbbbbbbb")
        self.assertEqual(out.returncode, 0, out.stdout)

    def test_dry_run_runs_nothing(self):
        out = self.run_script("--dry-run")
        self.assertEqual(out.returncode, 0)
        self.assertFalse(self.log.exists())
        self.assertIn("would run", out.stdout)


if __name__ == "__main__":
    unittest.main()
