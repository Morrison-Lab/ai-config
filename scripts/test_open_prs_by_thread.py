#!/usr/bin/env python3
"""Tests for scripts/open-prs-by-thread.py --mergeable (ai-config#7706)."""
import contextlib
import io
import json
import runpy
import sys
import unittest
from pathlib import Path
from unittest import mock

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


def run_cli(state):
    """Run the script on one owned PR in `state`; return its exit code and its printed threads."""
    script = Path(__file__).resolve().parent / "open-prs-by-thread.py"
    main = runpy.run_path(str(script))["main"]
    fakes = {"gh_fetcher": lambda timeout: None, "merge_state": lambda _fetch, _url: state,
             "open_prs_by_thread": lambda _fetch: {"cmsg_a": [URL], "cmsg_b": []}}
    out = io.StringIO()
    with mock.patch.dict(main.__globals__, fakes), \
            mock.patch.object(sys, "argv", ["x", "--thread", "cmsg_a", "--mergeable"]), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = main()
    return code, json.loads(out.getvalue())["threads"]


class CommandTest(unittest.TestCase):
    def test_a_conflict_prints_beside_its_url(self):
        self.assertEqual(run_cli("dirty"), (0, {"cmsg_a": {URL: "dirty"}}))

    def test_an_unknown_state_is_an_incomplete_read(self):
        self.assertEqual(run_cli("unknown"), (2, {"cmsg_a": {URL: "unknown"}}))


class MergeStateTest(unittest.TestCase):
    def test_a_conflict_is_reported(self):
        fetch = fetcher("dirty")
        self.assertEqual(merge_state(fetch, URL), "dirty")
        self.assertEqual(fetch.calls, [["api", "repos/Morrison-Lab/qwx/pulls/45"]])

    def test_unknown_is_asked_again(self):
        self.assertEqual(merge_state(fetcher("unknown", "clean"), URL, wait=0), "clean")

    def test_two_unknowns_stay_unknown(self):
        self.assertEqual(merge_state(fetcher("unknown", "unknown"), URL, wait=0), "unknown")

    def test_a_bad_url_or_answer_raises(self):
        with self.assertRaises(ThreadPrsUnknown):
            merge_state(fetcher("clean"), "https://github.com/Morrison-Lab/qwx/issues/45")
        with self.assertRaises(ThreadPrsUnknown):
            merge_state(lambda _args: "not json", URL)


if __name__ == "__main__":
    unittest.main()
