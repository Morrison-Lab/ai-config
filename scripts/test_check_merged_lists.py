#!/usr/bin/env python3
"""Tests for scripts/check-merged-lists.py (ai-config#4282)."""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "check-merged-lists.py"
spec = importlib.util.spec_from_file_location("check_merged_lists", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
merged_pairs = module.merged_pairs

CASES = "- a case\n- another case\n  that wraps\n"
PAIR = "- **Do:** this\n- **Don't:** that\n"


class MergedPairs(unittest.TestCase):
    def test_a_pair_after_a_blank_line_is_reported_once(self):
        self.assertEqual(merged_pairs(CASES + "\n" + PAIR), [5])

    def test_one_case_before_the_pair_is_enough(self):
        self.assertEqual(merged_pairs("- a case\n\n" + PAIR), [3])

    def test_a_pair_that_opens_with_dont_and_no_colon(self):
        self.assertEqual(merged_pairs(CASES + "\n- **Don\u2019t** do that\n"), [5])

    def test_the_marker_and_the_indentation_must_match(self):
        self.assertEqual(merged_pairs(CASES + "\n" + PAIR.replace("- ", "* ")), [])
        nested = "".join("  " + line + "\n" for line in PAIR.splitlines())
        self.assertEqual(merged_pairs("- a case\n\n" + nested), [])

    def test_a_nested_list_that_merges_is_reported(self):
        self.assertEqual(merged_pairs("- a rule\n  - a case\n\n  - **Do:** this\n"), [4])

    def test_a_case_with_a_second_paragraph(self):
        self.assertEqual(merged_pairs("- a\n- b\n\n  more of b\n\n" + PAIR), [6])

    def test_a_sentence_or_heading_between_the_lists_clears_it(self):
        self.assertEqual(merged_pairs(CASES + "\nIn short:\n\n" + PAIR), [])
        self.assertEqual(merged_pairs(CASES + "\n## In short\n\n" + PAIR), [])

    def test_a_pair_alone_or_in_its_own_list_is_fine(self):
        self.assertEqual(merged_pairs(PAIR), [])
        self.assertEqual(merged_pairs("Text.\n\n" + PAIR + "\n- **Do:** more\n"), [])
        self.assertEqual(merged_pairs(CASES + PAIR), [])

    def test_a_list_spaced_throughout_is_left_alone(self):
        self.assertEqual(merged_pairs("- a\n\n- b\n\n- **Do:** this\n"), [])

    def test_fenced_code_is_skipped(self):
        self.assertEqual(merged_pairs("```md\n" + CASES + "\n" + PAIR + "```\n"), [])

    def test_a_fence_inside_a_case_does_not_hide_the_merge(self):
        self.assertEqual(merged_pairs("- a\n- b\n\n  ```sh\n  x\n  ```\n\n" + PAIR), [8])


class CommandLine(unittest.TestCase):
    def run_on(self, *args):
        done = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True,
                              encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_a_named_file_is_reported_by_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.md"
            path.write_text(CASES + "\n" + PAIR, encoding="utf-8")
            out = self.run_on(str(path))
        self.assertIn("a.md:5: this Do/Don't pair", out)
        self.assertIn("read 1 file(s); 1 finding(s)", out)

    def test_the_corpus_run_says_how_many_files_it_read(self):
        out = self.run_on()
        self.assertRegex(out, r"read [1-9]\d* file\(s\)")
        self.assertNotIn("::warning", out)


if __name__ == "__main__":
    unittest.main()
