#!/usr/bin/env python3
"""Tests for scripts/check-psw-home.py (ai-config#7506)."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "check-psw-home.py"
LINK = "[Rule](https://morrison-lab.github.io/psw/chapters/word-choice.html#some-rule)"


class CommandLine(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.git("init", "-q", "-b", "main")
        self.commit("shared/writing/old.md", "# Old rule\n\nNo link here, and that is not new.\n")
        self.git("switch", "-q", "-c", "topic")

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(["git", *identity, *args], cwd=self.root, check=True, capture_output=True)

    def commit(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")

    def run_script(self, base="main"):
        return subprocess.run(
            [sys.executable, str(SCRIPT), base], cwd=self.root, capture_output=True, encoding="utf-8", check=False
        )

    def assert_result(self, code, words):
        result = self.run_script()
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertIn(words, result.stdout)

    def test_a_new_file_with_no_link_fails(self):
        self.commit("shared/writing/new.md", "# New rule\n")
        self.assert_result(1, "shared/writing/new.md: link the psw section")

    def test_a_section_link_passes(self):
        self.commit("shared/writing/new.md", f"# New rule\n\n{LINK}\n")
        self.assert_result(0, "examined 1 new writing file(s)")

    def test_a_link_with_no_section_fails(self):
        self.commit("shared/writing/new.md", LINK.replace("#some-rule", ""))
        self.assert_result(1, "1 finding(s)")

    def test_a_reason_passes_and_an_empty_or_unfilled_one_fails(self):
        self.commit("shared/writing/new.md", "<!-- psw-home: none: about chat replies only -->\n")
        self.assert_result(0, "examined 1 new writing file(s)")
        for text in ("<!-- psw-home: none: -->", "<!-- psw-home: none:  -->", "<!-- psw-home: none: <reason> -->"):
            self.commit("shared/writing/new.md", text)
            self.assert_result(1, "1 finding(s)")

    def test_an_edited_or_renamed_file_is_not_new(self):
        self.commit("shared/writing/old.md", "# Old rule\n\nNo link here, and that is not new.\nEdited.\n")
        self.assert_result(0, "examined 0 new writing file(s)")
        self.git("mv", "shared/writing/old.md", "shared/writing/renamed.md")
        self.git("commit", "-q", "-m", "x")
        self.assert_result(0, "examined 0 new writing file(s)")

    def test_a_file_moved_in_from_another_directory_is_new(self):
        self.git("switch", "-q", "main")
        self.commit("memories/note.md", "# A note\n\nIt states a writing rule.\n")
        self.git("switch", "-q", "-C", "topic")
        self.git("mv", "memories/note.md", "shared/writing/note.md")
        self.git("commit", "-q", "-m", "x")
        self.assert_result(1, "shared/writing/note.md: link the psw section")

    def test_the_committed_text_decides(self):
        self.commit("shared/writing/new.md", "# New rule\n")
        (self.root / "shared/writing/new.md").write_text(LINK, encoding="utf-8")
        self.assert_result(1, "1 finding(s)")

    def test_companions_and_other_directories_are_skipped(self):
        for path in ("shared/writing/a.cases.md", "shared/writing/a.rationale.md",
                     "shared/writing/deep/a.md", "shared/workflow/a.md", "shared/writing/a.py"):
            self.commit(path, f"Text for {path}.\n")
        self.assert_result(0, "examined 0 new writing file(s)")

    def test_a_file_added_on_the_base_is_not_this_branchs(self):
        self.commit("shared/writing/new.md", LINK)
        self.git("switch", "-q", "main")
        self.commit("shared/writing/theirs.md", "# Theirs\n")
        self.git("switch", "-q", "topic")
        self.assert_result(0, "examined 1 new writing file(s)")

    def test_an_unknown_base_is_an_error(self):
        result = self.run_script("no-such-ref")
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot diff against no-such-ref", result.stdout)


if __name__ == "__main__":
    unittest.main()
