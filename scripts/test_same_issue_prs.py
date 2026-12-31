#!/usr/bin/env python3
"""Tests for scripts/lib/same_issue_prs.py and the two callers that use it (ai-config#7863)."""
import contextlib
import importlib.util
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "lib"))
from merge_blockers import MergeBlockersError  # noqa: E402
from same_issue_prs import find_untold_prs  # noqa: E402

REPO = "Morrison-Lab/csci201"


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def routes(others, comments=None, body="Closes #335."):
    """The reads for PR 339 beside *others*, a {number: body} map of open PRs."""
    mine = {"number": 339, "title": "Give students at least 4 days", "body": body}
    out = {f"repos/{REPO}/pulls/339": mine,
           f"repos/{REPO}/pulls": [mine] + [{"number": n, "title": "t", "body": b}
                                            for n, b in others.items()],
           f"repos/{REPO}/issues/339/dependencies/blocked_by": [],
           f"repos/{REPO}/issues/335/dependencies/blocked_by": []}
    for n in others:
        out[f"repos/{REPO}/issues/{n}/comments"] = [
            {"body": c} for c in (comments or {}).get(n, [])]
    return out


def getter(table):
    def get_json(path):
        return table[path.split("?", 1)[0]]
    return get_json


def untold(*args, **kwargs):
    return find_untold_prs(REPO, 339, getter(routes(*args, **kwargs)))


class FindUntoldPrs(unittest.TestCase):
    def test_the_csci201_case(self):
        url = f"https://github.com/{REPO}/issues/335"
        found = untold({340: f"Part of {url}.", 342: f"Part of {url}.", 344: "Closes #335."})
        self.assertEqual(len(found), 3)
        self.assertIn("#340", found[0])
        self.assertIn("comment on it", found[0])

    def test_a_comment_naming_this_pr_clears(self):
        self.assertEqual(untold({340: "Part of #335."}, {340: ["#339 moves the same dates."]}), [])

    def test_a_comment_naming_another_pr_does_not_clear(self):
        self.assertEqual(len(untold({340: "Part of #335."}, {340: ["See #33 and #3390."]})), 1)

    def test_either_body_naming_the_other_clears(self):
        self.assertEqual(untold({340: "Part of #335, after #339."}), [])
        self.assertEqual(untold({340: "Part of #335."}, body="Closes #335. Replaces #340."), [])

    def test_a_pr_on_another_issue_is_not_reported(self):
        self.assertEqual(untold({350: "Closes #336."}), [])

    def test_the_same_number_in_another_repository_is_not_the_issue(self):
        self.assertEqual(untold({350: "Part of Morrison-Lab/mcs#335."}), [])

    def test_a_pr_that_closes_nothing_reads_no_listing(self):
        table = routes({340: "Part of #335."}, body="Part of #335.")
        del table[f"repos/{REPO}/pulls"]
        self.assertEqual(find_untold_prs(REPO, 339, getter(table)), [])

    def test_a_failed_read_raises(self):
        for missing in ("pulls/339", "pulls", "issues/340/comments"):
            table = routes({340: "Part of #335."})
            del table[f"repos/{REPO}/{missing}"]
            with self.subTest(missing), self.assertRaises(MergeBlockersError):
                find_untold_prs(REPO, 339, getter(table))


class Callers(unittest.TestCase):
    table = routes({340: "Part of #335."})

    def test_the_checker_blocks(self):
        checker = load("checker_sip", "check-pr-fully-clean.py")
        with patch.object(checker, "_gh_api_json", side_effect=getter(self.table)), \
                contextlib.redirect_stdout(io.StringIO()):
            ok, issues = checker.check_merge_blockers(SimpleNamespace(repo=REPO, pr_num="339"))
        self.assertFalse(ok)
        self.assertIn("#340", issues[0])

    def test_the_payload_builder_records_it(self):
        builder = load("builder_sip", "build-pr-payload.py")
        with patch.object(builder, "rest_get",
                          side_effect=lambda path, token: self.table[path.lstrip("/")]):
            recorded = builder.fetch_merge_blockers(REPO, 339, "t")
        self.assertIn("#340", recorded[0])


if __name__ == "__main__":
    unittest.main()
