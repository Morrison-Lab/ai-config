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


@unittest.skipIf(os.name == "nt", "run.sh runs on the Linux cluster")
class RunScriptTest(unittest.TestCase):
    def run_probe(self, fstype):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp, "bin")
            bin_dir.mkdir()
            # Stubs stand in for the execute node's tools; curl must not go out.
            stubs = {
                "df": f"printf 'Filesystem Type\\n/dev/x {fstype}\\n'",
                "quota": "echo quota",
                "nvidia-smi": "echo gpu",
                "apptainer": "echo apptainer",
                "curl": "printf 200",
            }
            for name, body in stubs.items():
                stub = bin_dir / name
                stub.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
                stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
            env = dict(os.environ, _CONDOR_SCRATCH_DIR=tmp, PATH=f"{bin_dir}:{os.environ['PATH']}")
            return subprocess.run(
                ["bash", str(PILOT / "run.sh"), "probe"],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
            )

    def test_local_scratch_runs_the_probe(self):
        for fstype in ("ext2", "ext3", "ext4", "xfs", "btrfs", "zfs", "tmpfs"):
            with self.subTest(fstype=fstype):
                result = self.run_probe(fstype)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_network_scratch_is_refused(self):
        for fstype in ("nfs4", "lustre", "gpfs", "cifs", "ceph"):
            with self.subTest(fstype=fstype):
                result = self.run_probe(fstype)
                self.assertEqual(result.returncode, 1)
                self.assertIn("not a known local filesystem", result.stderr)


if __name__ == "__main__":
    unittest.main()
