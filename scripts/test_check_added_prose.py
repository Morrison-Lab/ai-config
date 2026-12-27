#!/usr/bin/env python3
"""Tests for scripts/check-added-prose.py (ai-config#3396)."""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "check-added-prose.py"
spec = importlib.util.spec_from_file_location("check_added_prose", SCRIPT)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def scan(text):
    """The findings when every line of a file is new."""
    return checker.scan(text, set(range(1, text.count("\n") + 2)))


class Spacing(unittest.TestCase):
    def assert_one(self, text, line, words):
        found = scan(text)
        self.assertEqual([number for number, _ in found], [line], found)
        self.assertIn(words, found[0][1])

    def test_a_heading_right_after_text(self):
        self.assert_one("Some text.\n## Next\n\nMore.", 2, "heading")
        self.assertEqual(scan("Some text.\n\n## Next\n\nMore."), [])

    def test_a_list_right_after_text(self):
        self.assert_one("Two parts:\n- one\n- two", 2, "a list")
        self.assert_one("Two parts:\n1. one\n2. two", 2, "a list")
        self.assertEqual(scan("Two parts:\n\n- one\n- two"), [])

    def test_text_right_after_a_list_item(self):
        self.assert_one("- one\n  wrapped\n**Callout.** Text.", 3, "joins the list item")
        self.assertEqual(scan("- one\n  wrapped\n\n**Callout.** Text."), [])

    def test_ordinary_lists_pass(self):
        self.assertEqual(scan("- one\n  wrapped\n  - nested\n- two\n1. three"), [])
        self.assertEqual(scan("## Heading\n- one\n:::\n- two"), [])
        self.assertEqual(scan("- one\n\n  A second paragraph.\n  - nested"), [])
        self.assertEqual(scan("> Two parts:\n>\n> - one\n> - two"), [])

    def test_text_that_opens_another_block_ends_a_list(self):
        self.assertEqual(scan("- one\n::: note\nx\n:::\n- two\n---\n- three\n| a |"), [])
        self.assertEqual(scan("text\n* * *\n\n- one\n- - -"), [])

    def test_code_front_matter_and_comments_are_skipped(self):
        self.assertEqual(scan("---\ntitle: x\n- y\n---\n\n```\ntext\n- one\n## two\n```"), [])
        self.assertEqual(scan("<!-- text\n- one, 2 hours later\n-->"), [])


class Intervals(unittest.TestCase):
    def test_each_shape_is_listed(self):
        for text in ("1h37m after", "2m16s later", "an hour earlier", "50 minutes before",
                     "Two hours later", "half an hour apart", "fifty-four seconds later"):
            found = scan(f"It merged {text} the review.")
            self.assertEqual(len(found), 1, text)
            self.assertIn(f'"{text}" states an elapsed time', found[0][1])

    def test_two_clock_times_nearby_answer_the_question(self):
        self.assertEqual(scan("The gate posted at 05:52:12Z.\nIt merged at 05:58:47Z, 6 minutes later."), [])
        self.assertEqual(len(scan("The gate posted at 05:52:12Z.\nIt merged 6 minutes later.")), 1)

    def test_a_duration_alone_passes(self):
        self.assertEqual(scan("CI takes 25 minutes. Wait 2 minutes, then `sleep 1h2m after`."), [])


class ForwardPointers(unittest.TestCase):
    def assert_pointer(self, text, line, words):
        found = scan(text)
        self.assertEqual([number for number, _ in found], [line], found)
        self.assertIn(f'"{words}" points to later text', found[0][1])

    def test_each_wording_is_listed(self):
        self.assert_pointer("Try the 2026-10-22 recipe below.", 1, "the 2026-10-22 recipe below")
        self.assert_pointer("See the rule below.", 1, "See the rule below")
        self.assert_pointer("The cases are listed below.", 1, "The cases are listed below")
        self.assert_pointer("The hook appears later in this section.", 1, "later in this section")

    def test_a_step_counts_only_when_it_comes_later(self):
        steps = "1. Pick one (see the end of step 3).\n2. Run it.\n3. Read it."
        self.assert_pointer(steps, 1, "end of step 3")
        self.assertEqual(scan("1. Pick one.\n2. Run it, per step 1."), [])
        self.assertEqual(scan("1. A.\n2. B.\n\n## Notes\n\nSee step 2.\n\n## More\n\n1. C.\n2. D."), [])

    def test_comparisons_links_quotes_and_code_pass(self):
        for text in ("Values fall below zero.", "Keep the file below the cap.", "The score is below 3.", "Set the limit below which it fails.", "Stop once the loss falls below $c$.",
                     "See [the rule below](#rule).", "Search for `see below`.", 'Never write "see the rule below".', "Below, a list."):
            self.assertEqual(scan(text), [], text)


class CommandLine(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.git("init", "-q", "-b", "main")
        self.commit("Old text.\n## Old\n\nMoved text.\n- moved\n")
        self.git("switch", "-q", "-c", "topic")

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(["git", *identity, *args], cwd=self.root, check=True, capture_output=True)

    def commit(self, text):
        (self.root / "a.md").write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")

    def run_script(self, base="main"):
        return subprocess.run(
            [sys.executable, str(SCRIPT), base], cwd=self.root, capture_output=True, encoding="utf-8", check=False
        )

    def test_only_new_lines_are_listed_and_the_run_stays_green(self):
        self.commit("Moved text.\n- moved\n\nOld text.\n## Old\n\nNew text.\n- new\n")
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("a.md:8: a list that follows text", result.stdout)
        self.assertIn(": 1 finding(s)", result.stdout)

    def test_an_unknown_base_fails(self):
        result = self.run_script("no-such-ref")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot diff against no-such-ref", result.stdout)


if __name__ == "__main__":
    unittest.main()
