#!/usr/bin/env python3
"""Tests for scripts/check-hook-budget.py (ai-config#6752)."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from hook_list import read_hook_list  # noqa: E402

SCRIPT = Path(__file__).resolve().parent / "check-hook-budget.py"
spec = importlib.util.spec_from_file_location("check_hook_budget", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def manifest(n: int, pad: int = 0) -> dict:
    hooks = [{"type": "command", "command": f"python3 h{i}.py"} for i in range(n)]
    if pad:
        hooks[0]["why"] = "x" * pad
    return {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": hooks}]}}


class HookBudget(unittest.TestCase):
    def run_on(self, data) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hooks.json"
            path.write_text(data if isinstance(data, str) else json.dumps(data),
                            encoding="utf-8")
            return subprocess.run([sys.executable, str(SCRIPT), str(path)],
                                  capture_output=True, text=True)

    def test_counts_entries_across_events_and_groups(self):
        data = {"hooks": {"Stop": [{"hooks": [{}, {}]}],
                          "PreToolUse": [{"hooks": [{}]}, {"hooks": [{}, {}, {}]}]}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "h.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(mod.measure(path)[0], 6)

    def test_within_budget_passes(self):
        out = self.run_on(manifest(mod.MAX_ENTRIES))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_one_entry_over_fails(self):
        out = self.run_on(manifest(mod.MAX_ENTRIES + 1))
        self.assertEqual(out.returncode, 1)
        self.assertIn("hook entries", out.stdout)

    def test_bytes_over_fails(self):
        out = self.run_on(manifest(1, pad=mod.MAX_BYTES))
        self.assertEqual(out.returncode, 1)
        self.assertIn("bytes", out.stdout)

    def test_two_copies_of_known_good_list_fail(self):
        # The 2026-12-15 outage: one 334-entry list loaded, two did not.
        one = manifest(334)["hooks"]["PreToolUse"][0]["hooks"]
        doubled = {"hooks": {"PreToolUse": [{"hooks": one + one}]}}
        self.assertEqual(self.run_on(doubled).returncode, 1)

    def test_malformed_exits_2(self):
        self.assertEqual(self.run_on("{not json").returncode, 2)
        self.assertEqual(self.run_on({"hooks": []}).returncode, 2)
        self.assertEqual(self.run_on({"hooks": {"Stop": [{"x": 1}]}}).returncode, 2)

    def split(self, *groups) -> subprocess.CompletedProcess:
        return self.run_on({"hooks": {"PreToolUse": [
            {"matcher": m, "hooks": [{"type": "command", "command": "python3 h.py", **extra}]}
            for m, extra in groups]}})

    def test_one_hook_under_two_name_lists_fails(self):
        out = self.split(("Write", {"why": "a"}), ("Edit|NotebookEdit", {"why": "b"}))
        self.assertEqual(out.returncode, 1)
        self.assertIn("python3 h.py: Write, Edit|NotebookEdit", out.stdout)

    def test_every_name_list_form_the_harness_reads_is_seen(self):
        for matcher in ("mcp__claude-code-remote__create_session", "Write, Edit", "Write,Edit"):
            with self.subTest(matcher=matcher):
                self.assertEqual(self.split((matcher, {}), ("NotebookEdit", {})).returncode, 1)

    def test_a_bash_or_pattern_entry_joins_too(self):
        for pair in (("Bash", "Write|Edit"), ("Bash", "mcp__github__.*"), ("mcp__github__.*", "Write")):
            with self.subTest(pair=pair):
                self.assertEqual(self.split(*((m, {"why": m}) for m in pair)).returncode, 1)

    def test_entries_that_one_matcher_cannot_bind_pass(self):
        for groups in ((("Write|Edit", {}),),
                       (("Write", {"timeout": 5}), ("Edit", {"timeout": 9}))):
            with self.subTest(groups=groups):
                out = self.split(*groups)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_text_for_readers_only_fails(self):
        for extra in ({"why": "x" * (mod.MAX_WHY + 1)}, {"_note_blocks": ["b"]}):
            with self.subTest(extra=list(extra)):
                out = self.split(("Bash", extra))
                self.assertEqual(out.returncode, 1)
                self.assertIn("hook-notes.json", out.stdout)
        self.assertEqual(self.split(("Bash", {"why": "x" * mod.MAX_WHY})).returncode, 0)

    def test_every_note_names_a_registered_hook(self):
        hooks_dir = SCRIPT.parent.parent / "hooks"
        events = read_hook_list(hooks_dir / "hooks.json")["hooks"]
        registered = {(hook["script"], event, group.get("matcher", ""))
                      for event, groups in events.items()
                      for group in groups for hook in group["hooks"]}
        notes = json.loads((hooks_dir / "hook-notes.json").read_text(encoding="utf-8"))["notes"]
        noted = {(script, note["event"], note["matcher"])
                 for script, records in notes.items() for note in records}
        self.assertEqual(noted - registered, set())

    def test_the_list_that_nothing_loads_has_no_size_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "run-all.json"
            path.write_text(json.dumps({"hooks": {"Stop": [
                {"matcher": f"m{n}", "hooks": [{"script": f"{n}.py"}]} for n in range(mod.MAX_ENTRIES + 1)]}}),
                encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual((mod.check(path), mod.check(path, sized=False)), (1, 0))

    def test_repo_list_within_budget(self):
        out = subprocess.run([sys.executable, str(SCRIPT)],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertRegex(out.stdout, r"\AOK \S+hooks\.json: \d+/\d+ hook entries, ")
        self.assertEqual("run-all.json: " in out.stdout, mod.LISTED.is_file())


if __name__ == "__main__":
    unittest.main()
