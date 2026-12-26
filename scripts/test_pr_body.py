#!/usr/bin/env python3
"""Tests for scripts/lib/pr_body.py (ai-config#6841, #6767)."""
import contextlib
import http.server
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from pr_body import current_body  # noqa: E402

BODY = "skill-impact: none - added later"


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        known = (self.path == "/repos/o/r/pulls/7"
                 and self.headers.get("Authorization") == "Bearer t")
        self.send_response(200 if known else 404)
        self.end_headers()
        self.wfile.write(json.dumps({"body": BODY} if known else {}).encode())

    def log_message(self, *args):
        pass


class CurrentBody(unittest.TestCase):
    def setUp(self):
        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.event = event = Path(tmp.name) / "event.json"
        event.write_text(json.dumps({"pull_request": {"number": 7}}), encoding="utf-8")
        old = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(old)))
        os.environ.update({"GITHUB_API_URL": f"http://127.0.0.1:{server.server_port}",
                           "GITHUB_REPOSITORY": "o/r", "GITHUB_EVENT_PATH": str(event),
                           "PR_BODY_TOKEN": "t", "no_proxy": "127.0.0.1"})

    def test_reads_the_body_as_it_is_now(self):
        self.assertEqual(current_body("old"), BODY)

    def test_a_dispatched_run_reads_the_pull_request_its_input_names(self):
        self.event.write_text(json.dumps({"inputs": {"pr_number": "7"}}), encoding="utf-8")
        self.assertEqual(current_body(""), BODY)

    def test_a_run_that_names_no_pull_request_makes_no_request(self):
        for payload in ({"inputs": None}, {"inputs": {"pr_number": ""}}, {"after": "0"}):
            self.event.write_text(json.dumps(payload), encoding="utf-8")
            out = io.StringIO()
            with self.subTest(payload), contextlib.redirect_stdout(out):
                self.assertEqual(current_body("old"), "old")
                self.assertEqual(out.getvalue(), "")

    def test_without_a_token_the_event_body_stands(self):
        del os.environ["PR_BODY_TOKEN"]
        self.assertEqual(current_body("old"), "old")

    def test_a_failed_request_is_reported_and_falls_back(self):
        os.environ["GITHUB_REPOSITORY"] = "o/other"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(current_body("old"), "old")
        self.assertIn("Could not read the current pull request body", out.getvalue())

    def test_the_skill_impact_check_reads_the_current_body(self):
        scripts = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as repo:
            def git(*args):
                subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *args],
                               cwd=repo, check=True, capture_output=True)
            git("init", "-q", "-b", "main")
            git("commit", "-q", "--allow-empty", "-m", "base")
            (Path(repo) / "shared").mkdir()
            (Path(repo) / "shared" / "rule.md").write_text("A rule.\n", encoding="utf-8")
            git("add", "shared")
            git("commit", "-q", "-m", "rule")
            command = [sys.executable, str(scripts / "check-skill-impact.py"), "--base", "HEAD~1"]
            os.environ["PR_BODY"] = "no line yet"
            now = subprocess.run(command, cwd=repo, capture_output=True, text=True)
            self.assertEqual(now.returncode, 0, now.stdout + now.stderr)
            del os.environ["PR_BODY_TOKEN"]
            self.assertEqual(subprocess.run(command, cwd=repo, capture_output=True).returncode, 1)

    def test_each_step_that_passes_the_body_passes_the_token(self):
        text = (Path(__file__).resolve().parents[1] / ".github/workflows/validate.yml").read_text(encoding="utf-8")
        self.assertEqual(text.count("PR_BODY: ${{ github.event.pull_request.body }}\n"
                                    "          PR_BODY_TOKEN: ${{ github.token }}"),
                         text.count("PR_BODY: "))


if __name__ == "__main__":
    unittest.main()
