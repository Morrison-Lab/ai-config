#!/usr/bin/env python3
"""Tests for check-version-claims.py (ai-config#5911). No test uses the network."""
import contextlib
import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).with_name("check-version-claims.py")
spec = importlib.util.spec_from_file_location("check_version_claims", SCRIPT)
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)

# `git ls-remote` output: v7 and v7.0.1 are one commit, and v7.0.1 is annotated.
REFS = """\
aaaa\trefs/heads/main
4444\trefs/tags/v4
7777\trefs/tags/v7
7700\trefs/tags/v7.0.0
9999\trefs/tags/v7.0.1
7777\trefs/tags/v7.0.1^{}
8888\trefs/tags/v8.0.0-beta
"""
PAGES = {
    "https://pypi.org/pypi/tool/json":
        {"info": {"version": "2.10.0"}, "releases": {"2.9.0": [], "2.10.0": []}},
    "https://registry.npmjs.org/@org%2Ftool":
        {"dist-tags": {"latest": "3.1.0"}, "versions": {"3.0.0": {}, "3.1.0": {}}},
}


def verdicts(report):
    """[(line, verdict)] for a report, with every registry replaced."""
    with patch.object(subject.subprocess, "run",
                      return_value=subprocess.CompletedProcess([], 0, stdout=REFS)), \
            patch.object(subject, "fetch_json", PAGES.get):
        return [(number, verdict) for number, _, verdict, _ in subject.check(report)]


class Claims(unittest.TestCase):
    def expect(self, verdict, *lines):
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual([(1, verdict)] if verdict else [], verdicts(line))

    def test_a_listed_version_said_not_to_exist_is_refuted(self):
        self.expect("REFUTED",
                    "`acme/tool@v7` does not exist.",
                    "`acme/tool/sub/action@v7.0.0` doesn't exist yet",
                    "There is no such version as `tool==2.9.0`.",
                    "`tool==2.9.0`: no such release",
                    "`acme/tool@v7` has not been released.",
                    "**`acme/tool@v7` does not exist** (blocking)",
                    "| `acme/tool@v7` does not exist | line 3 |",
                    "`tool==2.9.0` was never published.",
                    "`@org/tool@3.0.0` is not a real release.")

    def test_a_missing_version_is_confirmed(self):
        self.expect("CONFIRMED",
                    "`acme/tool@v99` does not exist.",
                    "`tool==9.9` does not exist.",
                    "`missing==1.0` does not exist.",
                    "`@org/tool@9.0.0` is nonexistent.")

    def test_the_newest_version_said_to_be_old_is_refuted(self):
        self.expect("REFUTED",
                    "`acme/tool@v7.0.1` is outdated.",
                    "`acme/tool@v7` is not the latest.",
                    "`tool==2.10.0` is not the newest release.",
                    "`@org/tool@3.1.0` is out-dated.")

    def test_an_old_version_said_to_be_old_is_confirmed(self):
        self.expect("CONFIRMED",
                    "`acme/tool@v4` is outdated.",
                    "`acme/tool@v7.0.0` is not the latest.",
                    "`tool==2.9.0` is not the latest.")

    def test_only_the_denied_version_is_looked_up(self):
        self.expect("CONFIRMED",
                    "`acme/tool@v4` is outdated; use `acme/tool@v7`.",
                    "`acme/tool@v99` does not exist, but `acme/tool@v7` does.")
        self.assertEqual([(1, "CONFIRMED"), (1, "REFUTED")], sorted(verdicts(
            "`acme/tool@v99` does not exist, and `acme/tool@v7.0.1` is outdated.")))

    def test_lines_that_deny_no_version(self):
        self.expect(None,
                    "`acme/tool@v7` exists.",
                    "The file does not exist.",
                    "`acme/tool@main` does not exist.",
                    "acme/tool@v7 does not exist, but it is not in a code span.")

    def test_a_denial_of_something_else_is_not_about_the_version(self):
        self.expect(None,
                    "In `acme/tool@v4`, the `token` input does not exist.",
                    "The option does not exist in `tool==2.9.0`.",
                    "`acme/tool@v7` reads a file that does not exist.",
                    "`tool==2.9.0` does not exist in the lockfile.",
                    "`tool==2.9.0` did not exist before 2020.",
                    "`acme/tool@v7` does not exist on main.",
                    "`acme/tool@v7` is not the current problem.",
                    "The docs are outdated; `acme/tool@v7` is fine.")

    def test_one_version_is_reported_once(self):
        self.expect("CONFIRMED", "No such version as `tool==9.9` does not exist.")

    def test_no_newest_version_is_unknown(self):
        page = {"https://pypi.org/pypi/tool/json": {"releases": {"2.9.0": []}}}
        with patch.object(subject, "fetch_json", page.get):
            found = list(subject.check("`tool==2.9.0` is outdated."))
        self.assertEqual("UNKNOWN", found[0][2])

    def test_an_answer_of_another_shape_is_unknown(self):
        for answer in (["x"], "oops", {"releases": 5}, {"info": [], "releases": {}}):
            with self.subTest(answer=answer), \
                    patch.object(subject, "fetch_json", return_value=answer):
                found = list(subject.check("`tool==2.9.0` does not exist."))
                self.assertEqual("UNKNOWN", found[0][2])

    def test_a_failed_lookup_is_unknown(self):
        failure = subprocess.CalledProcessError(128, "git", stderr="no route")
        with patch.object(subject.subprocess, "run", side_effect=failure):
            found = list(subject.check("`acme/tool@v7` does not exist."))
        self.assertEqual("UNKNOWN", found[0][2])
        self.assertIn("no route", found[0][3])

    def test_only_a_404_means_that_a_package_is_missing(self):
        for code, missing in ((404, True), (503, False)):
            error = urllib.error.HTTPError("u", code, "m", None, None)
            with self.subTest(code=code), \
                    patch.object(subject.urllib.request, "urlopen", side_effect=error):
                if missing:
                    self.assertIsNone(subject.fetch_json("u"))
                else:
                    self.assertRaises(subject.LookupFailed, subject.fetch_json, "u")


class ExitCodes(unittest.TestCase):
    def run_main(self, text):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder, "review.md")
            if text is not None:
                report.write_text(text, encoding="utf-8")
            out = io.StringIO()
            with patch.object(sys, "argv", ["x", str(report)]), \
                    patch.object(subject, "fetch_json", PAGES.get), \
                    patch.object(subject, "github_versions",
                                 side_effect=subject.LookupFailed("down")), \
                    contextlib.redirect_stdout(out):
                return subject.main(), out.getvalue()

    def test_exit_codes(self):
        for text, code, words in (
                ("`tool==2.9.0` does not exist.", 1, "1 refuted"),
                ("`tool==9.9` does not exist.", 0, "0 refuted"),
                ("Nothing here.", 0, "looked up 0"),
                ("`a/b@v1` does not exist.", 2, "1 unknown"),
                (None, 2, "cannot read the report")):
            with self.subTest(text=text):
                got, out = self.run_main(text)
                self.assertEqual(code, got)
                self.assertIn(words, out)


if __name__ == "__main__":
    unittest.main()
