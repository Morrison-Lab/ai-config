"""Tests for scripts/tracked-sources-digest.py on fixture API responses."""

import contextlib
import http.server
import importlib.util
import io
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import yaml

SPEC = importlib.util.spec_from_file_location(
    "tracked_sources_digest", Path(__file__).with_name("tracked-sources-digest.py"))
tsd = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tsd)

CSV = ("kind,source,branch,baseline,fetch,note\ngithub,a/busy,main,b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0,api,busy repo\n"
       "github,a/quiet,main,d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0,api,quiet repo\ngithub,a/back,main,c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1,api,force-pushed back\n"
       "subreddit,r/mcp,,,manual,high tier\n")
API = {"/repos/a/busy/commits/main": {"sha": "b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2"}, "/repos/a/quiet/commits/main": {"sha": "d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0"},
       "/repos/a/count/commits/main": {"sha": "e2" * 20}, f"/repos/a/count/compare/{'e1' * 20}...{'e2' * 20}": {
           "ahead_by": "1", "status": "ahead", "html_url": "https://example.test/count", "commits": []},
       "/repos/a/rewritten/commits/main": {"sha": "e2" * 20},
       "/repos/a/back/commits/main": {"sha": "c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0"}, "/repos/a/odd/commits/main": {"sha": "main"},
       "/repos/a/num/commits/main": {"sha": "e2" * 20}, f"/repos/a/num/compare/{'e1' * 20}...{'e2' * 20}": {
           "ahead_by": 1, "status": "ahead", "html_url": "https://example.test/num", "commits": [{"commit": {"message": 5}}]},
       "/repos/a/back/compare/c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1...c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0": {
           "ahead_by": 0, "status": "behind", "html_url": "https://example.test/back", "commits": []},
       "/repos/a/busy/compare/b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0...b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2": {
           "ahead_by": 5, "status": "ahead", "html_url": "https://example.test/cmp",
           "commits": [{"commit": {"message": m}} for m in ("one\n\nbody", "", "two", "th`ree @x <!-- x -->")]}}


def run(csv_text=CSV, previous=None, max_subjects="2"):
    with tempfile.TemporaryDirectory() as name:
        return run_in(Path(name), csv_text, previous, max_subjects)


def run_in(tmp, csv_text, previous, max_subjects, output="o"):
    (tmp / "s.csv").write_text(csv_text, encoding="utf-8")
    args = ["--sources", str(tmp / "s.csv"), "--max-subjects", max_subjects, "--github-output", str(tmp / output)]
    if previous is not None:
        (tmp / "p.md").write_text(previous, encoding="utf-8")
        args += ["--previous", str(tmp / "p.md")]
    calls = []

    def fetch(path):
        calls.append(path)
        if path not in API:
            raise tsd.NotFound(f"GET {path} failed: HTTP Error 404")
        return API[path]
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = tsd.main(args, fetch=fetch)
    gh = (tmp / "o").read_text(encoding="utf-8") if (tmp / "o").exists() else ""
    return code, out.getvalue(), err.getvalue(), calls, gh


class DigestTest(unittest.TestCase):
    def test_digest_lists_new_commits_and_counts_sources(self):
        code, out, _, calls, gh = run()
        self.assertEqual((code, gh), (0, "new_commits=5\nmoved=2\nunread=[]\n"))
        self.assertIn("Repositories examined: 3 (moved: 2, new commits: 5). Repositories not read: 0. Manual sources listed: 1.", out)
        self.assertIn("### [a/busy](https://example.test/cmp): ahead, new commits: 5", out)
        self.assertIn("- `two`\n- `th'ree @x < !-- x -->`\n- ... and 3 more", out)  # last two, inert
        self.assertIn("### [a/back](https://example.test/back): behind, new commits: 0", out)
        self.assertNotIn("a/quiet](", out)
        self.assertFalse(any(c.startswith("/repos/a/quiet/compare/") for c in calls))  # unchanged head
        self.assertIn("- r/mcp (manual): high tier", out)
        self.assertEqual(out.splitlines()[-1], '<!-- tracked-sources-state: {"a/back": "c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0", "a/busy": "b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2", "a/quiet": "d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0"} -->')
        self.assertTrue(tsd.read_sources(tsd.ROOT / "memories" / "tracked-sources.csv"))  # checked-in list

    def test_previous_digest_state_overrides_baseline(self):
        state = '<!-- tracked-sources-state: {"a/back": "c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0", "a/busy": "b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2"} -->'
        code, out, _, calls, gh = run(previous=state)
        self.assertEqual((code, gh), (0, "new_commits=0\nmoved=0\nunread=[]\n"))
        self.assertIn("(moved: 0, new commits: 0)", out)
        self.assertFalse(any("/compare/" in c for c in calls))

    def test_forged_marker_in_previous_digest_is_ignored(self):
        forged = '<!-- tracked-sources-state: {"a/busy": "b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2"} -->'
        real = '<!-- tracked-sources-state: {"a/busy": "b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0"} -->'
        code, out, _, calls, gh = run(previous=f"- `{forged}`\n\n{real}")
        self.assertEqual((code, gh), (0, "new_commits=5\nmoved=2\nunread=[]\n"))
        self.assertIn("/repos/a/busy/compare/b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0...b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2", calls)

    def test_max_subjects_zero_lists_no_subjects(self):
        code, out, _, _, _ = run(max_subjects="0")
        self.assertEqual(code, 0)
        self.assertIn("new commits: 5\n- ... and 5 more", out)

    def test_non_sha_state_is_refused_before_any_fetch(self):
        code, out, err, calls, _ = run(previous='<!-- tracked-sources-state: {"a/busy": "main"} -->')
        self.assertEqual((code, out, calls), (2, "", []))
        self.assertIn("non-sha head for ['a/busy']", err)
        code, _, err, calls, _ = run(previous='<!-- tracked-sources-state: {"a/busy": 7} -->')
        self.assertEqual((code, calls), (2, []))
        self.assertIn("non-sha head", err)

    def test_bad_github_row_is_refused_before_any_fetch(self):
        b0 = "b0" * 20
        for bad in (CSV.replace(f",main,{b0},", f",,{b0},"),  # no branch
                    CSV.replace(f",{b0},", ",main,")):  # baseline that is not a sha
            with self.subTest(csv=bad):
                code, out, err, calls, _ = run(bad)
                self.assertEqual((code, out, calls), (2, "", []))
                self.assertIn("needs a branch and a full-sha baseline", err)

    def test_long_subject_is_cut(self):
        self.assertEqual(tsd.inert("x" * 500), "x" * 200 + "...")
        self.assertEqual(tsd.inert("x" * 200), "x" * 200)

    def footer(self, body):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "body.md"
            path.write_bytes(body.encode("utf-8"))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = tsd.main(["--footer", str(path)])
        return code, out.getvalue()

    def test_footer_is_the_digest_state(self):
        code, out, *_ = run()
        footer = self.footer(out)
        self.assertEqual(footer[0], 0)
        self.assertEqual(footer, self.footer(out.replace("\n", "\r\n") + "  \n"))  # CRLF, trailing space
        self.assertIn('"a/busy": "' + "b2" * 20, footer[1])
        self.assertEqual(self.footer("no marker\n"), (0, "\n"))
        self.assertEqual(self.footer('<!-- tracked-sources-state: {"b": "1", "a": "2"} -->'), (0, '{"a": "2", "b": "1"}\n'))
        # A full marker earlier in the body, as a subject would carry one, does not count.
        forged = '- `<!-- tracked-sources-state: {"a/busy": "' + "f0" * 20 + '"} -->`\n\n'
        self.assertEqual(self.footer(forged + out), footer)
        other = out.replace("b2" * 20 + '"', "b0" * 20 + '"')
        self.assertNotEqual(self.footer(other), footer)

    def test_body_over_the_limit_is_refused(self):
        limit = tsd.MAX_BODY
        tsd.MAX_BODY = 100
        try:
            code, out, err, _, gh = run()
        finally:
            tsd.MAX_BODY = limit
        self.assertEqual((code, out, gh), (2, "", ""))
        self.assertIn("over 100; lower --max-subjects", err)

    def test_unwritable_github_output_prints_no_digest(self):
        with tempfile.TemporaryDirectory() as name:
            code, out, err, _, _ = run_in(Path(name), CSV, None, "2", output=".")
        self.assertEqual((code, out), (2, ""))
        # Windows refuses to open a directory with PermissionError instead.
        self.assertRegex(err, "IsADirectoryError|PermissionError")

    def test_unreadable_source_does_not_stop_the_others(self):
        base = "e1" * 20
        for repo, reason in (("a/gone", "HTTP Error 404"),  # the repository is missing
                             ("a/rewritten", "HTTP Error 404"),  # the head reads, the compare does not
                             ("a/odd", "non-sha head for a/odd"),
                             ("a/count", "non-integer ahead_by"),
                             ("a/num", "AttributeError")):  # a message that is not text
            with self.subTest(repo=repo):
                code, out, err, _, gh = run(CSV + f"github,{repo},main,{base},api,x\n")
                self.assertEqual((code, gh), (0, "new_commits=5\nmoved=2\nunread=[\"%s\"]\n" % repo))
                self.assertIn("examined: 3 (moved: 2, new commits: 5). Repositories not read: 1.", out)
                self.assertIn("### [a/busy](https://example.test/cmp): ahead, new commits: 5", out)
                self.assertRegex(out, f"### Not read\n- {repo}: `.*{reason}")
                self.assertRegex(err, f"^::warning::.*{repo} was not read: .*{reason}")
                self.assertEqual(tsd.footer_state(out)[repo], base)  # its starting point is kept

    def test_unreadable_source_keeps_its_sifted_head(self):
        state = '<!-- tracked-sources-state: {"a/gone": "' + "e3" * 20 + '"} -->'
        code, out, *_ = run(CSV + "github,a/gone,main," + "e1" * 20 + ",api,x\n", previous=state)
        self.assertEqual((code, tsd.footer_state(out)["a/gone"]), (0, "e3" * 20))

    def test_vanished_sifted_head_falls_back_to_the_baseline(self):
        state = '<!-- tracked-sources-state: {"a/busy": "' + "e3" * 20 + '"} -->'
        code, out, err, *_ = run(previous=state)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("ahead, new commits: 5", out)
        self.assertIn("since the last sifted head is gone: a/busy.", out)
        self.assertEqual(tsd.footer_state(out)["a/busy"], "b2" * 20)

    def test_restart_is_reported_when_the_head_is_the_baseline(self):
        state = '<!-- tracked-sources-state: {"a/quiet": "' + "e3" * 20 + '"} -->'
        code, out, *_ = run(previous=state)
        self.assertEqual(code, 0)
        self.assertIn("since the last sifted head is gone: a/quiet.", out)

    def test_only_a_missing_commit_restarts_a_source(self):
        calls = []

        def fetch(path):
            calls.append(path)
            raise tsd.DigestError("HTTP Error 500")
        row = {"source": "a/busy", "branch": "main", "baseline": "b0" * 20}
        out = tsd.review_or_error(row, {"a/busy": "e3" * 20}, fetch, 2)
        self.assertEqual((out["head"], len(calls)), ("e3" * 20, 1))

    def test_http_404_is_not_found(self):
        def urlopen(code):
            def opener(req, timeout):
                raise tsd.urllib.error.HTTPError(req.full_url, code, "x", None, None)
            return opener
        for code, kind in ((404, tsd.NotFound), (500, tsd.DigestError)):
            with self.subTest(code=code), mock.patch.object(tsd.urllib.request, "urlopen", urlopen(code)):
                with self.assertRaises(tsd.DigestError) as caught:
                    tsd.http_fetch("https://example.test", "")("/x")
                self.assertIs(type(caught.exception), kind)

    def test_no_readable_source_is_an_error(self):
        code, out, err, _, gh = run("kind,source,branch,baseline,fetch,note\ngithub,a/gone,main," + "e1" * 20 + ",api,x\n")
        self.assertEqual((code, out, gh), (2, "", ""))
        self.assertIn("no source could be read", err)

    def test_negative_max_subjects_is_refused(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            run(max_subjects="-1")

    def test_errors_exit_2_with_no_digest(self):
        for csv_text, previous in (
            (CSV.replace(",b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0,", ",,"), None),  # github row without a baseline
            (CSV.replace(",manual,", ",api,"), None),  # subreddit marked fetchable
            (CSV.replace(",api,busy repo", ",manual,busy repo"), None),  # github row marked manual
            (CSV, "no marker"),
            (CSV, "<!-- tracked-sources-state: {oops} -->"),
            (CSV, '<!-- tracked-sources-state: {"a/busy": "' + "b2" * 20 + '"} -->\ntrailing'),  # not the last line
            (CSV + "subreddit,r/x,,,manual,note,extra\n", None),  # a row with an extra field
            (CSV + "subreddit,r/y,,,manual," + "n" * 200000 + "\n", None),  # a field over csv's limit
        ):
            with self.subTest(csv=csv_text, previous=previous):
                code, out, err, _, gh = run(csv_text, previous)
                self.assertEqual((code, out, gh), (2, "", ""))
                self.assertIn("tracked-sources-digest:", err)


# Stands in for gh in the workflow's posting step: issue 7 is the newest open digest.
FAKE_GH = """#!/usr/bin/env bash
echo "$*" >> "$RUNNER_TEMP/calls"
case "$*" in
  "issue list"*"--limit 1 "*) cat "$RUNNER_TEMP/7.md" ;;
  "issue list"*) printf '7\\n8\\n' ;;
  "issue view "*) cat "$RUNNER_TEMP/$3.md" ;;
  "issue create"*) echo https://example.test/issues/9 ;;
esac
"""


# The workflow runs on ubuntu only, and on Windows a bare "bash" can start WSL.
@unittest.skipUnless(os.name == "posix" and shutil.which("bash") and shutil.which("jq"), "needs POSIX, bash and jq")
class PostingStepTest(unittest.TestCase):
    def closed(self, unread, older):
        """The issues the step closes when this run's digest has a/x at 0 and a/y at 2, issue 7
        has a/x at 1, and issue 8's body is *older*."""
        workflow = yaml.safe_load((tsd.ROOT / ".github/workflows/tracked-sources.yml").read_text(encoding="utf-8"))
        steps = workflow["jobs"]["digest"]["steps"]
        script = next(s["run"] for s in steps if s.get("name") == "Open the digest issue")
        marker = '<!-- tracked-sources-state: {"a/x": "%s", "a/y": "%s"} -->'
        with tempfile.TemporaryDirectory() as name:
            tmp = Path(name)
            for file, text in (("digest.md", marker % (0, 2)), ("7.md", marker % (1, 1)),
                               ("8.md", older), ("gh", FAKE_GH)):
                (tmp / file).write_text(text, encoding="utf-8")
            (tmp / "gh").chmod(0o755)
            env = {**os.environ, "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}", "RUNNER_TEMP": name,
                   "REPO": "o/r", "TITLE": "t", "UNREAD": unread}
            subprocess.run(["bash", "-e", "-c", script], cwd=tsd.ROOT, env=env, check=True, stdout=subprocess.DEVNULL)
            calls = (tmp / "calls").read_text(encoding="utf-8").splitlines()
        return [c.split()[2] for c in calls if c.startswith("issue close")]

    def test_only_covered_digests_are_superseded(self):
        same = '<!-- tracked-sources-state: {"a/x": "0", "a/y": "1"} -->'
        no_key = '<!-- tracked-sources-state: {"a/y": "1"} -->'
        for unread, older, closed in (
            ("[]", same, ["7", "8"]),  # every source was read
            ('["a/x"]', same, ["8"]),  # 7 lists a/x commits that this run could not read
            ('["a/x"]', no_key, ["8"]),  # 8 predates a/x, so it lists none of its commits
            ('["a/x"]', "no marker", []),  # what 8 lists is unknown
        ):
            with self.subTest(unread=unread, older=older):
                self.assertEqual(self.closed(unread, older), closed)

    def test_any_failed_step_files_an_issue(self):
        workflow = yaml.safe_load((tsd.ROOT / ".github/workflows/tracked-sources.yml").read_text(encoding="utf-8"))
        last = workflow["jobs"]["digest"]["steps"][-1]
        self.assertEqual(last["if"], "failure()")
        self.assertIn("/open-failure-issue@", last["uses"])
        # The title is the key that finds the open issue, so it must not vary by run.
        self.assertNotIn("${{", last["with"]["title"])


class FakeApi(http.server.BaseHTTPRequestHandler):
    """Records each request, and answers by path."""

    def do_GET(self):
        self.server.seen.append((self.path, self.headers.get("Authorization"), self.headers.get("Accept")))
        code, body = {"/api/v3/ok": (200, b'{"sha": "x"}'), "/api/v3/text": (200, b"<html>"),
                      "/api/v3/gone": (404, b"{}")}.get(self.path, (500, b"{}"))
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        """Keep the test output quiet."""


class HttpFetch(unittest.TestCase):
    """http_fetch against a local server (ai-config#5931)."""

    def setUp(self):
        self.server = http.server.HTTPServer(("127.0.0.1", 0), FakeApi)
        self.server.seen = []
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.api = f"http://127.0.0.1:{self.server.server_port}/api/v3"
        # A proxy from the environment must not take a request for this machine.
        no_proxy = mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"})
        no_proxy.start()
        self.addCleanup(no_proxy.stop)

    def test_url_and_headers(self):
        self.assertEqual(tsd.http_fetch(self.api + "/", "t0k")("/ok"), {"sha": "x"})
        self.assertEqual(self.server.seen, [("/api/v3/ok", "Bearer t0k", "application/vnd.github+json")])

    def test_no_token_sends_no_authorization(self):
        tsd.http_fetch(self.api, "")("/ok")
        self.assertIsNone(self.server.seen[0][1])

    def test_failures_become_digest_errors(self):
        fetch = tsd.http_fetch(self.api, "")
        with self.assertRaises(tsd.NotFound):
            fetch("/gone")
        for path in ("/broken", "/text"):  # a server error, and a body that is not JSON
            with self.subTest(path=path), self.assertRaises(tsd.DigestError) as caught:
                fetch(path)
            self.assertNotIsInstance(caught.exception, tsd.NotFound)
            self.assertIn(f"GET {path} failed", str(caught.exception))

    def test_unreachable_server_is_a_digest_error(self):
        with http.server.HTTPServer(("127.0.0.1", 0), FakeApi) as closed:
            port = closed.server_port
        with self.assertRaises(tsd.DigestError):
            tsd.http_fetch(f"http://127.0.0.1:{port}", "")("/ok")


if __name__ == "__main__":
    unittest.main()
