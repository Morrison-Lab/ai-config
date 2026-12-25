#!/usr/bin/env python3
"""Tests for check-stack-need.py, on throwaway repositories."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "check-stack-need.py"
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull,
       "GIT_CONFIG_SYSTEM": os.devnull}
FILLER = "".join(f"filler line {i}\n" for i in range(30))


class StackNeed(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.com")  # phi-allow
        self.commit({"notes.md": FILLER, "old.md": "See def-spanning here.\n"})

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True,
                       env=ENV, capture_output=True)

    def commit(self, files):
        for name, text in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")

    def stack(self, base, top):
        self.git("checkout", "-q", "-b", "a")
        self.commit(base)
        self.git("checkout", "-q", "-b", "b")
        self.commit(top)

    def run_check(self, *args):
        done = subprocess.run(
            [sys.executable, str(SCRIPT), *(args or ("a", "b")), "--main", "main"],
            cwd=self.repo, env=ENV, capture_output=True, text=True,
            encoding="utf-8")
        return done.returncode, done.stdout + done.stderr

    def assert_verdict(self, code, *needles):
        got, text = self.run_check()
        self.assertEqual(got, code, text)
        for needle in needles:
            self.assertIn(needle, text)

    def test_unrelated_branches(self):
        self.stack({"rank.md": "The rank-nullity theorem.\n"},
                   {"sums.md": "Direct sums of subspaces.\n"})
        self.assert_verdict(1, "NOT NEEDED")

    def test_reference_to_a_new_id(self):
        self.stack({"span.md": "::: {#def-span}\n:::\n"},
                   {"basis.md": "By @def-span, it holds.\n"})
        self.assert_verdict(0, "NEEDED", "Test A", "def-span")

    def test_longer_name_on_main_does_not_hide_a_new_one(self):
        self.stack({"n.md": "{#def-span}\n"}, {"m.md": "@def-span\n"})
        self.assert_verdict(0, "Test A")

    def test_name_main_already_has(self):
        self.stack({"n.md": "@def-spanning again\n"},
                   {"m.md": "@def-spanning too\n"})
        self.assert_verdict(1, "NOT NEEDED")

    def test_path_of_a_new_file(self):
        self.stack({"helper_tool.py": "1\n"}, {"m.md": "Run helper_tool.py.\n"})
        self.assert_verdict(0, "Test A", "helper_tool")

    def test_conflict_with_main(self):
        self.stack({"notes.md": FILLER.replace("line 3\n", "line three\n")},
                   {"notes.md": FILLER.replace("line 3\n", "line 3 again\n")})
        self.assert_verdict(0, "Test B")

    def test_shared_file_apart(self):
        first = FILLER.replace("line 3\n", "line three\n")
        self.stack({"notes.md": first},
                   {"notes.md": first.replace("line 25\n", "line twentyfive\n")})
        self.assert_verdict(0, "UNDECIDED", "notes.md")

    def test_main_moved_on(self):
        self.stack({"rank.md": "Rank.\n"}, {"sums.md": "Sums.\n"})
        self.git("checkout", "-q", "main")
        self.commit({"other.md": "Other.\n"})
        self.assert_verdict(1, "NOT NEEDED")

    def test_removed_and_header_lines_are_not_added_names(self):
        self.stack({"notes.md": FILLER.replace("filler line 3\n", "")},
                   {"m.md": "zzz\n"})
        self.assert_verdict(1, "NOT NEEDED")

    def test_word_on_main_that_the_base_defines(self):
        self.git("checkout", "-q", "main")
        self.commit({"words.md": "load data, get values, strict, rebase-first\n",
                     "lib.py": "def run(name):\n    return name\n"})
        cases = (
            ("load", {"data.py": "def load():\n    return 1\n"},
             {"use.py": "from data import load\n"}),
            ("strict", {"lib.py": "def run(name, strict=False):\n    return name\n"},
             {"use.py": "run(1, strict=True)\n"}),
            ("values", {"conf.py": "values: int=3\n"},
             {"use2.py": "print(values)\n"}),
            ("rebase-first", {"doc.md": "## Rebase first\n"},
             {"link.md": "See rebase-first.\n"}),
        )
        for number, (word, base, top) in enumerate(cases):
            with self.subTest(word=word):
                self.git("checkout", "-q", "-b", f"a{number}", "main")
                self.commit(base)
                self.git("checkout", "-q", "-b", f"b{number}")
                self.commit(top)
                code, text = self.run_check(f"a{number}", f"b{number}")
                self.assertEqual(code, 0, text)
                self.assertIn(word, text)
                self.assertIn("UNDECIDED", text)

    def test_prose_and_urls_define_nothing(self):
        self.git("checkout", "-q", "main")
        self.commit({"words.md": "Note https\n"})
        self.stack({"n.md": "Note: run with x=1\nhttps://example.com/?a=b\n"},
                   {"use.md": "Note this: https\n"})
        self.assert_verdict(1, "NOT NEEDED")

    def test_base_already_merged(self):
        self.stack({"a.md": "alpha\n"}, {"b.md": "beta\n"})
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "m", "a")
        self.assert_verdict(1, "already in main")

    def test_cannot_decide(self):
        self.stack({"a.md": "x\n"}, {"b.md": "y\n"})
        for args in (("a", "gone"), ("a", "a")):
            with self.subTest(args=args):
                code, text = self.run_check(*args)
                self.assertEqual(code, 2, text)
                self.assertIn("cannot decide", text)


if __name__ == "__main__":
    unittest.main()
