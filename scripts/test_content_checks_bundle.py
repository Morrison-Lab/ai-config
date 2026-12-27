#!/usr/bin/env python3
"""Tests for scripts/lib/content_checks_bundle.py (ai-config#4760).

A stub bundle runner stands in for gha's, printing what `run-check.sh` prints around each
check. Set GHA_REAL_DIR to a real gha checkout to also list the real bundle's checks.

Run:  python3 scripts/test_content_checks_bundle.py
"""
import os
import subprocess
import sys
import tempfile
import time
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

import content_checks_bundle as bundle  # noqa: E402

# Each line of `.results` is `<check> <exit code> <what it prints>`.
RUNNER = r'''import argparse, os, sys, time
parser = argparse.ArgumentParser()
parser.add_argument("--base-ref"); parser.add_argument("--config")
parser.add_argument("--only", action="append", default=[]); parser.add_argument("--list", action="store_true")
args = parser.parse_args()
rows = [line.rstrip("\n").split(" ", 2) for line in open(".results", encoding="utf-8")]
if args.list:
    print("content-checks: listed")
    print("\n".join(name for name, _, _ in rows))
    sys.exit(0)
for name, code, text in rows:
    if name not in args.only:
        continue
    print(f"::group::{name}", flush=True)
    if text == "SLEEP":
        open("sleeping", "w").close()
        time.sleep(60)
    print(text.replace("BASE", str(args.base_ref)).replace("TOKEN", str("PR_BODY_TOKEN" in os.environ)))
    print("::endgroup::")
    print(f"| {name} | {'pass' if code == '0' else 'FAIL'} | {code} |", flush=True)
'''


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


class RunBundle(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = os.path.join(folder.name, "repo")
        self.gha = os.path.join(folder.name, "gha")
        write(os.path.join(self.gha, "content-checks", "run-content-checks.py"), RUNNER)
        write(os.path.join(self.gha, "check-described", "action.yml"), "inputs:\n  pr-body:\n    default: ''\n")
        os.makedirs(self.repo)

    def run_it(self, *rows, inputs=None, elsewhere=(), timeout=20):
        write(os.path.join(self.repo, ".results"), "".join(f"{row}\n" for row in rows))
        return bundle.run_bundle(self.repo, self.gha, "origin/main", inputs or {}, set(elsewhere), timeout)

    def test_each_check_gets_its_own_result(self):
        self.assertEqual(
            self.run_it("check-a 0 fine", "check-b 1 ::error file=a.qmd,line=2::wrong against BASE",
                        "check-c 0 ::warning file=a.qmd,line=3::maybe",
                        "check-described 1 ::error file=a.qmd,line=4::say why"),
            [("check-a", "ok", "fine"),
             ("check-b", "fail", "::error file=a.qmd,line=2::wrong against origin/main"),
             ("check-c", "warn", "::warning file=a.qmd,line=3::maybe"),
             ("check-described", "body", "::error file=a.qmd,line=4::say why")])

    def test_a_check_that_skipped_does_not_warn(self):
        self.assertEqual([r[1] for r in self.run_it("check-a 0 ::warning title=check-a::Skipping the check: no list")], ["ok"])

    def test_checks_run_elsewhere_and_outside_only_are_left_out(self):
        rows = ("check-a 0 x", "check-b 0 x", "check-c 0 x")
        self.assertEqual([r[0] for r in self.run_it(*rows, elsewhere=["check-a"])], ["check-b", "check-c"])
        self.assertEqual([r[0] for r in self.run_it(*rows, inputs={"only": "check-b check-a"})], ["check-a", "check-b"])

    def test_a_timeout_keeps_the_finished_checks_and_names_the_rest(self):
        start = time.monotonic()
        # Every shard is `cpu_count` checks apart, so the first shard holds both of these.
        shards = max(2, os.cpu_count() or 2)
        rows = ["check-a 1 ::error::early"] + [f"check-m{i} 0 x" for i in range(shards - 1)] + ["check-z 0 SLEEP"]
        results = self.run_it(*rows, timeout=4)
        self.assertLess(time.monotonic() - start, 30)
        self.assertIn(("check-a", "fail", "::error::early"), results)
        self.assertEqual(results[-1][:2], ("content-checks", "error"))
        self.assertIn("timed out after 4s with 1 of", results[-1][2])
        self.assertIn("check-z", results[-1][2])

    def test_the_pull_request_token_does_not_reach_a_check(self):
        os.environ["PR_BODY_TOKEN"] = "x"
        self.addCleanup(os.environ.pop, "PR_BODY_TOKEN")
        self.assertEqual(self.run_it("check-a 0 TOKEN")[0][2], "False")

    def test_a_missing_runner_is_an_error_and_not_a_pass(self):
        os.remove(os.path.join(self.gha, "content-checks", "run-content-checks.py"))
        self.assertEqual(self.run_it("check-a 0 x")[0][:2], ("content-checks", "error"))

    def test_an_unlistable_bundle_is_an_error(self):
        write(os.path.join(self.gha, "content-checks", "run-content-checks.py"), "raise SystemExit('bad config')\n")
        self.assertEqual(self.run_it("check-a 0 x"), [("content-checks", "error", "bad config")])

    def test_a_config_that_leaves_the_repository_is_not_run(self):
        config = os.path.join(self.repo, ".github", "content-checks.yml")
        for text in ("defaults:\n  paths-ignore: '/etc/passwd'\n", "checks:\n  check-a:\n    vocab: ../secret\n",
                     "checks:\n  check-a:\n    vocab: 'a.txt, ~/secret'\n", "checks:\n  check-a:\n    vocab: a/../../b\n",
                     "checks:\n  check-a:\n    vocab: 'C:\\secret'\n", "checks:\n  check-a:\n    output-json: a.json\n",
                     "checks: ["):
            write(config, text)
            self.assertEqual(self.run_it("check-a 0 x")[0][:2], ("content-checks", "error"), text)
        self.assertEqual(self.run_it("check-a 0 x", inputs={"config": "../c.yml"})[0][:2], ("content-checks", "error"))

    def test_an_ordinary_config_runs(self):
        write(os.path.join(self.repo, ".github", "content-checks.yml"),
              "defaults:\n  paths-ignore: '_extensions/**,latex-macros/**'\n"
              "checks:\n  check-b: false\n  check-a:\n    macros: '\\vcoef \\coef'\n    max: 5\n")
        self.assertEqual(self.run_it("check-a 0 x"), [("check-a", "ok", "x")])

    @unittest.skipUnless(os.environ.get("GHA_REAL_DIR"), "needs a gha checkout")
    def test_the_real_bundle_lists_its_checks(self):
        subprocess.run(["git", "init", "-q", "-b", "main", self.repo], check=True)
        results = bundle.run_bundle(self.repo, os.environ["GHA_REAL_DIR"], "", {"only": "check-serial-comma"}, set())
        self.assertEqual([r[0] for r in results], ["check-serial-comma"])


if __name__ == "__main__":
    unittest.main()
