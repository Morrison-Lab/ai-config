#!/usr/bin/env python3
"""Tests for scripts/lib/unviewed_figures.py and its gate in check-pr-fully-clean.py."""
import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
from pull_request import PullRequest  # noqa: E402
from unviewed_figures import unviewed_statement  # noqa: E402

UNVIEWED = [
    "I have not viewed the interactive figure.",
    "I have not viewed the\ninteractive figure.",
    "The interactive 3D version was not viewed.",
    "- **Not checked.** I did not open the interactive version in a browser.",
    "I viewed the PDF. The interactive one hasn't been looked at.",
    "I could not rotate the interactive surface here.",
    "I have not viewed the **interactive** figure.",
    "Use `<!--` to hide.\n\nI have not viewed the interactive figure.",
    "We can\u2019t view the interactive plot from this session.",
]
FINE = [
    None,
    "",
    "I viewed the interactive figure in a browser, from the front, the side and above.",
    "I viewed the interactive figure; I did not check the Word output.",
    "The interactive figure was viewed from four angles and the PDF was not checked in Word.",
    "I viewed the new figure in Chromium, but not the interactive version's PDF fallback.",
    "I did not check the interactive version's alt text.",
    "I opened an issue for the static plot, not the interactive one.",
    "On lds#4424 I did not view the interactive figure.",
    "I did not inspect the interactive widget code.",
    "I did not check the interactive version of the installer.",
    "The interactive figure was not viewed in a browser before this PR; I have now viewed it.",
    "The interactive figure is not clipped when viewed from above.",
    "In the interactive figure, no surface is hidden without rotating.",
    "Readers can see the interactive plot without opening it in a new tab.",
    "The interactive figure does not open a new tab.",
    "In a non-interactive shell the token is not checked.",
    "Adds interactive rebase support; I did not check the Windows path.",
    "It said that it had not viewed the interactive one, and still reported the PR ready.",
    "Adds a check that refuses a PR whose interactive figure was not viewed.",
    "Adds an interactive figure.\nThe spell check was not opened.",
    "<!-- I have not viewed the interactive figure. -->",
    'Ezra asked about a PR that said "I have not viewed the interactive figure".',
    "> I have not viewed the interactive figure.",
    "```\nI have not viewed the interactive figure.\n```",
    "Print `not viewed the interactive figure` as an error.",
]


def load_gate():
    spec = importlib.util.spec_from_file_location("fully_clean", HERE / "check-pr-fully-clean.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UnviewedStatement(unittest.TestCase):
    def test_admissions_are_found(self):
        for body in UNVIEWED:
            with self.subTest(body=body):
                self.assertTrue(unviewed_statement(body))

    def test_other_text_passes(self):
        for body in FINE:
            with self.subTest(body=body):
                self.assertEqual(unviewed_statement(body), "")


class Gate(unittest.TestCase):
    def test_gate_blocks_an_admission_and_passes_other_text(self):
        gate = load_gate()
        for body, want in [(UNVIEWED[0], False), (FINE[2], True), (None, True)]:
            with self.subTest(body=body):
                ok, issues = gate.check_interactive_viewed(SimpleNamespace(_data={"body": body}))
                self.assertEqual((ok, bool(issues)), (want, not want))

    def test_a_payload_with_no_description_says_it_was_not_checked(self):
        ok, issues = load_gate().check_interactive_viewed(SimpleNamespace(_data={}))
        self.assertTrue(ok)
        self.assertTrue(issues[0].startswith("NOTE:"))

    def test_the_live_read_asks_for_the_description(self):
        asked = []

        def fetch(cmd):
            asked.append(cmd[-1])
            return '{"body": "I have not viewed the interactive figure."}'
        pr = PullRequest.__new__(PullRequest)
        pr.pr_num, pr.repo, pr._fetcher = "5", "o/r", fetch
        pr._data = pr._fetch_pr_data()
        self.assertIn("body", asked[0].split(","))
        self.assertFalse(load_gate().check_interactive_viewed(pr)[0])


if __name__ == "__main__":
    unittest.main()
