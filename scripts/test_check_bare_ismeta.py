#!/usr/bin/env python3
"""Tests for scripts/check-bare-ismeta.py (ai-config#6041)."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "check_bare_ismeta", Path(__file__).resolve().parent / "check-bare-ismeta.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class Findings(unittest.TestCase):
    def check(self, files, allowed):
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in files.items():
                (Path(tmp) / name).write_text(text, encoding="utf-8")
            return MODULE.findings(tmp, allowed)

    def test_a_new_bare_test_is_a_finding(self):
        read, out = self.check({"a.py": 'x = rec.get("isMeta")\n'}, {})
        self.assertEqual((read, len(out)), (1, 1))
        self.assertIn("is_real_user_turn", out[0])

    def test_single_quotes_count(self):
        self.assertEqual(len(self.check({"a.py": "rec.get('isMeta')"}, {})[1]), 1)

    def test_the_allowed_number_passes_and_one_more_does_not(self):
        text = 'rec.get("isMeta")\n'
        self.assertEqual(self.check({"a.py": text}, {"a.py": 1})[1], [])
        self.assertEqual(len(self.check({"a.py": text * 2}, {"a.py": 1})[1]), 1)

    def test_a_number_that_can_fall_must(self):
        self.assertIn("lower its number", self.check({"a.py": "pass\n"}, {"a.py": 1})[1][0])

    def test_a_removed_hook_leaves_the_list(self):
        self.assertIn("is gone", self.check({"b.py": "pass\n"}, {"a.py": 1})[1][0])

    def test_test_files_and_the_predicate_name_are_ignored(self):
        files = {"test-a.py": 'rec.get("isMeta")', "b.py": '{"isMeta": True}'}
        self.assertEqual(self.check(files, {}), (1, []))

    def test_the_real_hooks_are_at_their_numbers(self):
        self.assertEqual(MODULE.findings(MODULE.ROOT / "hooks", MODULE.ALLOWED)[1], [])


if __name__ == "__main__":
    unittest.main()
