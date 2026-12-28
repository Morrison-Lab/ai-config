#!/usr/bin/env python3
"""Tests for scripts/open-prs-by-thread.py --mergeable (ai-config#7706)."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from thread_prs import ThreadPrsUnknown, merge_state  # noqa: E402

URL = "https://github.com/Morrison-Lab/qwx/pull/45"


def fetcher(*states):
    """A stand-in for `gh`: each call answers with the next merge state."""
    left = list(states)
    calls = []

    def fetch(args):
        calls.append(args)
        return json.dumps({"mergeable_state": left.pop(0)})
    fetch.calls = calls
    return fetch


class MergeStateTest(unittest.TestCase):
    def test_a_conflict_is_reported(self):
        fetch = fetcher("dirty")
        self.assertEqual(merge_state(fetch, URL), "dirty")
        self.assertEqual(fetch.calls, [["api", "repos/Morrison-Lab/qwx/pulls/45"]])

    def test_unknown_is_asked_again(self):
        self.assertEqual(merge_state(fetcher("unknown", "clean"), URL), "clean")

    def test_two_unknowns_stay_unknown(self):
        self.assertEqual(merge_state(fetcher("unknown", "unknown"), URL), "unknown")

    def test_a_bad_url_or_answer_raises(self):
        with self.assertRaises(ThreadPrsUnknown):
            merge_state(fetcher("clean"), "https://github.com/Morrison-Lab/qwx/issues/45")
        with self.assertRaises(ThreadPrsUnknown):
            merge_state(lambda _args: "not json", URL)


if __name__ == "__main__":
    unittest.main()
