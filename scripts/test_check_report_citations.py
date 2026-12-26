#!/usr/bin/env python3
"""Tests for scripts/check-report-citations.py (ai-config#3634)."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "check-report-citations.py"


class ReportCitations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.scratch.cleanup)
        cls.root = Path(cls.scratch.name)
        cls.git("init", "-q", "-b", "main")
        (cls.root / "R").mkdir()
        (cls.root / "R/fit.R").write_text("a\nb\nc\n", encoding="utf-8")
        (cls.root / "_targets.R").write_text("a\n" * 94, encoding="utf-8")
        cls.git("add", "-A")
        cls.git("commit", "-q", "-m", "one")
        (cls.root / "NEWS.md").write_text("x\n", encoding="utf-8")
        cls.git("add", "-A")
        cls.git("commit", "-q", "-m", "two")
        cls.sha = cls.git("rev-parse", "HEAD").strip()

    @classmethod
    def git(cls, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        return subprocess.run(
            ["git", *identity, *args], cwd=cls.root, check=True, capture_output=True, encoding="utf-8"
        ).stdout

    def run_script(self, report, *options):
        path = self.root.parent / f"{self.root.name}-report.md"
        path.write_text(report, encoding="utf-8")
        self.addCleanup(path.unlink, missing_ok=True)
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(path), "--repo", str(self.root), *options],
            capture_output=True, encoding="utf-8", check=False,
        )

    def assert_fails(self, report, expected):
        result = self.run_script(report)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(expected, result.stdout)

    def assert_passes(self, report, examined):
        result = self.run_script(report)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"examined {examined} citation(s)", result.stdout)

    def test_the_two_shapes_of_the_invented_audit(self):
        self.assert_fails("Fixed in R/sojourn_density.R.", "1: `R/sojourn_density.R` is not in")
        self.assert_fails("See\n`_targets.R:145`.", "2: `_targets.R:145` is outside the file, which has 94 lines")

    def test_real_citations_pass(self):
        self.assert_passes("`R/fit.R:3`, R/fit.R:1-3, `./R/fit.R`, `_targets.R:94`, `fit.R`", 5)

    def test_a_range_past_the_end_and_a_line_zero_fail(self):
        self.assert_fails("R/fit.R:2-9", "`R/fit.R:2-9` is outside")
        self.assert_fails("R/fit.R:0", "`R/fit.R:0` is outside")

    def test_a_bare_name_counts_in_backticks_or_with_a_line(self):
        self.assert_fails("`missing.R`", "`missing.R` is not in")
        self.assert_fails("missing.R:4", "`missing.R` is not in")
        self.assert_passes("missing.R, `lm(missing.R)` and `head.sha` beside `NEWS.md`", 1)

    def test_other_text_is_not_a_citation(self):
        self.assert_passes(
            "https://example.com/R/none.R:7, e.g. v1.2.3, and/or.md, other/none.R, 10:30 beside `NEWS.md`", 1
        )

    def test_a_commit_must_exist(self):
        self.assert_passes(f"commit {self.sha}", 1)
        self.assert_fails("fixed in commit `fe789c25`", "commit `fe789c25` is not in this clone")
        self.assert_fails("`fe789c2500aa`", "commit `fe789c2500aa` is not in")
        self.assert_passes("`1234567` and `defaced` beside `NEWS.md`", 1)

    def test_a_commit_that_did_not_change_the_cited_file_is_a_note(self):
        result = self.run_script(f"R/fit.R was fixed in commit {self.sha}")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("changed none of the files cited on this line", result.stdout)
        result = self.run_script(f"`NEWS.md` was added in commit {self.sha}")
        self.assertNotIn("note:", result.stdout)

    def test_the_ref_decides_which_files_exist(self):
        self.assertEqual(self.run_script("`NEWS.md`", "--ref", "HEAD~1").returncode, 1)

    def test_a_report_with_no_citation_does_not_pass(self):
        self.assert_fails("All 59 issues were examined.", "cites no file, line or commit")

    def test_an_unreadable_input_is_an_error(self):
        self.assertEqual(self.run_script("`NEWS.md`", "--ref", "no-such-ref").returncode, 2)
        missing = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.root / "none.md")], capture_output=True, check=False
        )
        self.assertEqual(missing.returncode, 2)


if __name__ == "__main__":
    unittest.main()
