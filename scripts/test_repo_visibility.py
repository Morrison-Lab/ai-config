#!/usr/bin/env python3
"""Tests for scripts/repo-visibility.py and its record (ai-config#7348)."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("repo_visibility_cli", HERE / "repo-visibility.py")
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
record = cli.repo_visibility


class RepoVisibility(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"AI_CONFIG_REPO_VISIBILITY": str(Path(tmp.name) / "new")})
        env.start()
        self.addCleanup(env.stop)

    def run_cli(self, *repos, stdout="", stderr="", code=0):
        """(exit code, stdout, stderr, the gh commands run) with a stub `gh`."""
        out, err = io.StringIO(), io.StringIO()
        done = subprocess.CompletedProcess([], code, stdout, stderr)
        with mock.patch.object(cli.subprocess, "run", return_value=done) as gh, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main(list(repos))
        return rc, out.getvalue(), err.getvalue(), [c.args[0] for c in gh.call_args_list]

    def test_prints_and_records_each_value(self):
        for answer, private in (("true\n", True), ("false\n", False)):
            rc, out, _, calls = self.run_cli("O/r.x", stdout=answer)
            self.assertEqual((rc, out), (0, f"O/r.x private={answer}"))
            self.assertEqual(calls, [["gh", "api", "repos/O/r.x", "--jq", ".private"]])
            self.assertIs(record.recent("o/R.x"), private)

    def test_an_unread_field_fails_and_records_nothing(self):
        for stdout, stderr, code in (('{"message":"Not Found"}', "gh: Not Found (HTTP 404)", 1),
                                     ("null\n", "", 0), ("", "", 0)):
            rc, out, err, _ = self.run_cli("o/r", stdout=stdout, stderr=stderr, code=code)
            self.assertEqual((rc, out), (1, ""))
            self.assertIn("o/r private field NOT READ", err)
            self.assertIsNone(record.recent("o/r"))

    def test_a_missing_gh_is_reported(self):
        err = io.StringIO()
        with mock.patch.object(cli.subprocess, "run", side_effect=FileNotFoundError("gh")), \
                contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["o/r"]), 1)
        self.assertIn("NOT READ", err.getvalue())

    def test_bad_usage_calls_nothing(self):
        for args in ((), ("r",), ("o/r/issues",), ("o/r", "../x")):
            rc, _, err, calls = self.run_cli(*args)
            self.assertEqual((rc, calls), (2, []))
            self.assertIn("usage", err)

    def test_an_old_or_broken_record_is_no_read(self):
        record.write("o/r", False)
        path = record.record_path("o/r")
        old = time.time() - record.MAX_AGE - 60
        for text in (json.dumps({"private": False, "read_at": old}), "{", "[]",
                     json.dumps({"private": "no", "read_at": time.time()}),
                     json.dumps({"private": False, "read_at": time.time() + 9999})):
            path.write_text(text, encoding="utf-8")
            self.assertIsNone(record.recent("o/r"), text)


if __name__ == "__main__":
    unittest.main()
