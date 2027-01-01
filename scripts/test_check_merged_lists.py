#!/usr/bin/env python3
"""Tests for scripts/check-merged-lists.py (ai-config#4282)."""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent / "check-merged-lists.py"
sys.path.insert(0, str(SCRIPT.parent / "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()
spec = importlib.util.spec_from_file_location("check_merged_lists", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
merged_pairs = module.merged_pairs

CASES = "- a case\n- another case\n  that wraps\n"
PAIR = "- **Do:** this\n- **Don't:** that\n"
MERGED = CASES + "\n" + PAIR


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


class Branch(unittest.TestCase):
    """--base-ref: only a pair that the merge base lacks is a finding."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q", "-b", "main")
        self.save(**{"old.md": MERGED, "plain.md": PAIR})
        self.git("checkout", "-q", "-b", "work")

    def git(self, *args):
        return module.git(self.root, "-c", "user.name=T", "-c", "user.email=t@example.com", *args)

    def save(self, **files):
        for name, text in files.items():
            (self.root / name).write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")

    def new(self):
        return module.new_pairs(self.root, "main")

    def test_an_old_pair_in_a_changed_file_passes(self):
        self.save(**{"old.md": "Intro.\n\n" + MERGED})
        self.assertEqual(self.new(), (1, []))

    def test_a_new_file_with_a_merged_pair_fails(self):
        self.save(**{"new.md": MERGED.replace("**Do:**", "**Do:** always")})
        self.assertEqual(self.new(), (1, [("new.md", 5)]))

    def test_a_second_copy_of_an_old_pair_fails(self):
        self.save(**{"old.md": MERGED + "\nText.\n\n" + MERGED})
        self.assertEqual(self.new(), (1, [("old.md", 14)]))

    def test_an_edit_anywhere_in_the_pair_fails(self):
        wrapped = MERGED + "  and more\n"
        for text in (MERGED.replace("this", "these"), MERGED.replace("that\n", "those\n"),
                     wrapped, MERGED + "\n  More.\n", MERGED + "- **Don't:** a third\n",
                     MERGED.replace("- **Don't:** that\n", ""), MERGED + "unindented\n",
                     MERGED.replace("this\n", "this\nunindented\n").replace("that", "those")):
            with self.subTest(text=text):
                self.save(**{"old.md": text})
                self.assertEqual(self.new(), (1, [("old.md", 5)]))

    def test_an_edit_around_the_pair_passes(self):
        for text in (MERGED.replace("- a case", "- one case"), MERGED + "\nAfter.\n",
                     MERGED.replace("wraps", "wraps here"), MERGED + "- another case\n",
                     MERGED + "# Heading\n", MERGED + "\n```\ncode\n```\n"):
            with self.subTest(text=text):
                self.save(**{"old.md": text})
                self.assertEqual(self.new(), (1, []))

    def test_a_list_that_now_runs_into_an_untouched_pair_fails(self):
        self.save(**{"plain.md": MERGED})
        self.assertEqual(self.new(), (1, [("plain.md", 5)]))

    def test_a_change_far_above_that_merges_the_pair_fails(self):
        self.git("checkout", "-q", "main")
        self.save(**{"star.md": "* a case\n  wraps\n\n" + PAIR, "loose.md": "- a\n\n- b\n  wraps\n\n" + PAIR})
        self.git("checkout", "-q", "-B", "work")
        self.assertEqual(self.new(), (0, []))
        self.save(**{"star.md": "- a case\n  wraps\n\n" + PAIR, "loose.md": "- a\n- b\n  wraps\n\n" + PAIR})
        self.assertEqual(self.new(), (2, [("loose.md", 5), ("star.md", 4)]))

    def test_a_deleted_sentence_that_merges_two_lists_fails(self):
        self.git("checkout", "-q", "main")
        self.save(**{"split.md": CASES + "\nIn short:\n\n" + PAIR})
        self.git("checkout", "-q", "-B", "work")
        self.save(**{"split.md": MERGED})
        self.assertEqual(self.new(), (1, [("split.md", 5)]))

    def test_a_renamed_deleted_or_other_file_passes(self):
        self.git("mv", "old.md", "moved.md")
        self.save(**{"notes.txt": MERGED})
        self.assertEqual(self.new(), (1, []))
        self.git("rm", "-q", "moved.md")
        self.save()
        self.assertEqual(self.new(), (0, []))

    def test_a_name_that_git_quotes(self):
        name = "a caf\u00e9, tab\t.md"
        self.save(**{name: MERGED.replace("this", "these")})
        self.assertEqual(self.new(), (1, [(name, 5)]))

    def test_what_the_base_gained_is_not_the_branchs(self):
        self.save(**{"mine.md": "Text.\n"})
        self.git("checkout", "-q", "main")
        self.save(**{"old.md": "Gone.\n"})
        self.git("checkout", "-q", "work")
        self.assertEqual(self.new(), (1, []))

    def test_exit_codes(self):
        self.save(**{"plain.md": MERGED})
        with mock.patch.object(module, "ROOT", self.root):
            self.assertEqual(module.main(["--base-ref", "main"]), 1)
            self.assertEqual(module.main(["--base-ref", "HEAD"]), 0)
            self.assertEqual(module.main(["--base-ref", "no-such-ref"]), 2)
            self.assertEqual(module.main([str(self.root / "plain.md")]), 0)
            with self.assertRaises(SystemExit) as refused:
                module.main(["--base-ref", "main", "plain.md"])
            self.assertEqual(refused.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
