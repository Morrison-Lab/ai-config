#!/usr/bin/env python3
"""Smoke tests for scripts/cluster-llm-pilot. Nothing here reaches a network."""

import importlib.util
import io
import json
import os
import stat
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

PILOT = Path(__file__).resolve().parent / "cluster-llm-pilot"


def load(name):
    spec = importlib.util.spec_from_file_location(name, PILOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


triage = load("triage")
fetch_issues = load("fetch_issues")


class TriageTest(unittest.TestCase):
    def run_main(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            issues = Path(tmp, "issues.jsonl")
            results = Path(tmp, "results.json")
            issues.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            triage.main("http://unused", issues, results)
            return json.loads(results.read_text(encoding="utf-8"))

    def test_agreement_and_baseline(self):
        rows = [{"number": n, "label": label} for n, label in enumerate(["P1", "P2", "P2", "P3"])]
        with mock.patch.object(triage, "classify", return_value="P2"):
            summary = self.run_main(rows)
        self.assertEqual(summary["n"], 4)
        self.assertEqual(summary["agreement"], 0.5)
        self.assertEqual(summary["majority_baseline"], 0.5)

    def test_empty_input_stops_with_a_message(self):
        with self.assertRaisesRegex(SystemExit, "no issues in"):
            self.run_main([])


class ClassifyTest(unittest.TestCase):
    ROW = {"number": 7, "title": "Title", "body": "Body"}

    def classify(self, reply):
        with mock.patch.dict(os.environ, {"LLAMA_API_KEY": "key"}):
            with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(reply)) as opened:
                priority = triage.classify("http://unused", self.ROW)
        return priority, opened.call_args[0][0]

    @staticmethod
    def reply(content):
        return json.dumps({"choices": [{"message": {"content": content}}]}).encode()

    def test_sends_the_issue_with_the_key(self):
        priority, request = self.classify(self.reply('{"priority": "P1"}'))
        self.assertEqual(priority, "P1")
        self.assertEqual(request.full_url, "http://unused/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer key")
        self.assertEqual(json.loads(request.data)["messages"][1]["content"], "Title\n\nBody")

    def test_bad_reply_stops_with_the_issue_number(self):
        replies = [
            b"not json",
            b"{}",
            b'{"choices": []}',
            self.reply(None),
            self.reply("P1"),
            self.reply('{"priority": "P4"}'),
        ]
        for reply in replies:
            with self.subTest(reply=reply):
                with self.assertRaisesRegex(SystemExit, "issue 7: unexpected model reply"):
                    self.classify(reply)


class FetchIssuesTest(unittest.TestCase):
    def test_search_names_a_user_agent(self):
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"items": []}')) as opened:
            self.assertEqual(fetch_issues.search("P1"), [])
        self.assertEqual(opened.call_args[0][0].get_header("User-agent"), "cluster-llm-pilot")

    def test_http_error_stops_with_a_message(self):
        error = urllib.error.HTTPError("u", 403, "rate limit exceeded", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(SystemExit, "P1 failed: HTTP 403"):
                fetch_issues.search("P1")

    def test_connection_error_stops_with_a_message(self):
        error = urllib.error.URLError("name resolution failed")
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(SystemExit, "P1 failed: name resolution failed"):
                fetch_issues.search("P1")

    def test_main_writes_labelled_truncated_rows(self):
        limit = fetch_issues.BODY_CHARS
        item = {"number": 1, "title": "t", "body": "x" * (limit + 1)}
        items = [[item], [dict(item, body=None)], [item]]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "issues.jsonl")
            with mock.patch.object(fetch_issues, "search", side_effect=items):
                fetch_issues.main(path)
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["label"] for r in rows], ["P1", "P2", "P3"])
        self.assertEqual([len(r["body"]) for r in rows], [limit, 0, limit])

    def test_main_stops_when_a_priority_has_no_issues(self):
        with mock.patch.object(fetch_issues, "search", return_value=[]):
            with self.assertRaisesRegex(SystemExit, "no P1 issues found"):
                fetch_issues.main("unused")


@unittest.skipIf(os.name == "nt", "run.sh runs on the Linux cluster")
class RunScriptTest(unittest.TestCase):
    def run_script(self, fstype="ext4", mode="probe", stubs=()):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp, "bin")
            bin_dir.mkdir()
            # Stubs stand in for the execute node's tools; curl must not go out.
            all_stubs = {
                "df": f"printf 'Filesystem Type\\n/dev/x {fstype}\\n'",
                "quota": "echo quota",
                "nvidia-smi": "echo gpu",
                "apptainer": "echo apptainer",
                "curl": "printf 200",
                **dict(stubs),
            }
            for name, body in all_stubs.items():
                stub = bin_dir / name
                stub.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
                stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
            env = dict(os.environ, _CONDOR_SCRATCH_DIR=tmp, PATH=f"{bin_dir}:{os.environ['PATH']}")
            result = subprocess.run(
                ["bash", str(PILOT / "run.sh"), mode],
                cwd=tmp,
                env=env,
                capture_output=True,
                encoding="utf-8",
                stdin=subprocess.DEVNULL,
                timeout=60,
            )
            result.outputs = {p.name: p.read_text(encoding="utf-8") for p in Path(tmp).glob("*.*")}
            return result

    # Downloads succeed; the only probe that passes reads its header on stdin and asks for /props.
    CURL = 'case "$*" in *.gguf) ;; "-K - -sf "*/props) cat > curl_config.txt ;; *) exit 22 ;; esac'

    def test_triage_starts_the_server_and_writes_results(self):
        # The server stub stays up until cleanup kills it.
        # The readiness check waits for the server's arguments, so cleanup cannot kill it before they are logged.
        stubs = {
            "apptainer": 'echo "$*" >> apptainer_args.txt; '
            'case "$*" in "run "*--nv*) exec sleep 30 ;; *) echo apptainer ;; esac',
            "curl": 'case "$*" in */props) for _ in $(seq 100); '
            'do grep -q -e --nv apptainer_args.txt && break; /bin/sleep 0.1; done ;; esac; ' + self.CURL,
            "python3": '[ "$1" = triage.py ] && echo "$LLAMA_API_KEY" > "$4" || echo python',
        }
        result = self.run_script(mode="triage", stubs=stubs)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.outputs["results.json"].strip()), 32)
        self.assertIn("setup_seconds", result.outputs["node_info.txt"])
        self.assertIn("home quota (after)", result.outputs["node_info.txt"])
        key = result.outputs["results.json"].strip()
        self.assertIn(f"Authorization: Bearer {key}", result.outputs["curl_config.txt"])
        # Options after the image would go to the server instead of apptainer.
        runs = [a for a in result.outputs["apptainer_args.txt"].splitlines() if a.startswith("run ")]
        self.assertEqual(len(runs), 2)
        for args in runs:
            self.assertIn(" --cwd /app ", args.partition("/llama.sif")[0])

    def test_failure_leaves_an_error_marker_and_the_quota(self):
        cases = {
            "model server exited early": {
                "apptainer": 'case "$*" in "run --nv"*) exit 1 ;; *) echo apptainer ;; esac',
                "curl": 'case "$*" in */props) exit 22 ;; esac',
                "python3": "echo python",
            },
            "model server did not become ready": {
                # The server must outlive the loop, so it cannot use the stubbed sleep.
                "apptainer": 'case "$*" in "run --nv"*) exec /bin/sleep 60 ;; *) echo apptainer ;; esac',
                "curl": 'case "$*" in */props) exit 22 ;; esac',
                "sleep": "exit 0",
                "python3": "echo python",
            },
            "triage failed": {
                "apptainer": 'case "$*" in "run --nv"*) exec sleep 30 ;; *) echo apptainer ;; esac',
                "curl": self.CURL,
                "python3": '[ "$1" != triage.py ]',
            },
        }
        for message, stubs in cases.items():
            with self.subTest(message=message):
                result = self.run_script(mode="triage", stubs=stubs)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(message, result.stderr)
                self.assertIn("error", json.loads(result.outputs["results.json"]))
                self.assertIn("home quota (after)", result.outputs["node_info.txt"])

    def test_unknown_mode_is_refused_before_any_work(self):
        result = self.run_script(mode="traige")
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage: run.sh", result.stderr)
        self.assertEqual(result.outputs, {})

    def test_local_scratch_runs_the_probe(self):
        for fstype in ("ext2", "ext3", "ext4", "xfs", "btrfs", "zfs", "tmpfs"):
            with self.subTest(fstype=fstype):
                result = self.run_script(fstype)
                self.assertEqual(result.returncode, 0, result.stderr)
                for when in ("before", "after"):
                    self.assertIn(f"home quota ({when})", result.outputs["node_info.txt"])

    def test_home_usage_is_recorded_without_a_quota_command(self):
        stubs = {
            "quota": "exit 127",
            "id": "echo me",
            "timeout": 'shift; exec "$@"',
            "getent": '[ "$*" = "passwd me" ] && echo me:x:1:1:name:/real/home:/bin/bash',
            "df": 'case "$*" in "-P /real/home") echo home-usage ;; *) printf "Type\\n/dev/x ext4\\n" ;; esac',
        }
        result = self.run_script(stubs=stubs)
        self.assertEqual(result.returncode, 0, result.stderr)
        # Once before and once after, both times for the real home.
        self.assertEqual(result.outputs["node_info.txt"].count("home-usage"), 2)

    def test_failed_home_lookup_is_recorded_and_does_not_stop_the_job(self):
        stubs = {
            "timeout": 'shift; exec "$@"',
            "getent": "echo lookup-error >&2; exit 2",
            "df": 'case "$*" in "-P ") exit 1 ;; *) printf "Type\\n/dev/x ext4\\n" ;; esac',
        }
        result = self.run_script(stubs=stubs)
        self.assertEqual(result.returncode, 0, result.stderr)
        for message in ("lookup-error", "df of the home failed"):
            self.assertEqual(result.outputs["node_info.txt"].count(message), 2)

    def test_network_scratch_is_refused(self):
        for fstype in ("nfs4", "lustre", "gpfs", "cifs", "ceph"):
            with self.subTest(fstype=fstype):
                result = self.run_script(fstype)
                self.assertEqual(result.returncode, 1)
                self.assertIn("not a known local filesystem", result.stderr)


if __name__ == "__main__":
    unittest.main()
