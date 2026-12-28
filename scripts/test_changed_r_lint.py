#!/usr/bin/env python3
"""Tests for scripts/lib/changed_r_lint.py (ai-config#7603).

A stand-in `Rscript` records how it was called, and local repositories stand in for psc
and the pushed repository, so the tests need neither R nor the network.

Run:  python3 scripts/test_changed_r_lint.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "lib"))
import changed_r_lint as lint  # noqa: E402
from git_config_env import isolate_test_process  # noqa: E402
from shell_fixtures import write_fake_exe  # noqa: E402

isolate_test_process()

FAKE_RSCRIPT = """#!{python}
import json, os, sys, time
keep = ("LINT_", "GITHUB_", "PR_NUMBER", "R_ENVIRON_USER", "RENV_")
with open({log!r}, "w", encoding="utf-8") as handle:
    json.dump({{"args": sys.argv[1:], "cwd": os.getcwd(),
               "env": {{k: v for k, v in os.environ.items() if k.startswith(keep)}}}}, handle)
time.sleep({sleep})
print({out!r})
print({err!r}, file=sys.stderr)
sys.exit({code})
"""
WARNING = "::warning file=a.qmd,line=2,col=1::[assignment_linter] Use <-."
QMD = "[.]([Rr]|[Rr]md|[Qq]md)$"


def git(folder, *args):
    done = subprocess.run(["git", "-C", folder, "-c", "user.name=t", "-c", "user.email=t@e.com", *args],
                          capture_output=True, encoding="utf-8", errors="replace", check=True)
    return done.stdout.strip()


def write(root, name, text):
    path = os.path.join(root, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


class Case(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = os.path.realpath(holder.name)
        self.repo, self.psc, self.gha, self.cache = (
            os.path.join(self.tmp, n) for n in ("repo", "psc", "gha", "cache"))
        for folder in (self.repo, self.psc):
            os.makedirs(folder)
            git(folder, "init", "-q", "-b", "main")
        write(self.repo, "a.qmd", "text\n")
        write(self.repo, ".lintr.R", "linters <- NULL\n")
        self.commit(self.repo)
        git(self.repo, "checkout", "-q", "-b", "work")
        write(self.psc, "lms/R/default_linters.R", "old\n")
        self.pin = self.commit(self.psc)
        write(self.psc, "lms/R/default_linters.R", "new\n")
        self.commit(self.psc)
        for name in (lint.SCRIPT, lint.SOURCE_READER):
            write(self.gha, name, "")

    def commit(self, folder):
        git(folder, "add", "-A")
        git(folder, "commit", "-qm", "x")
        return git(folder, "rev-parse", "HEAD")

    def run_lint(self, inputs=None, gated=False, code=0, out="", err="", rscript=True, dropped=(), sleep=0):
        log = os.path.join(self.tmp, "call.json")
        if os.path.exists(log):
            os.remove(log)
        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        path = write_fake_exe(bin_dir, "Rscript", FAKE_RSCRIPT.format(
            python=sys.executable, log=log, out=out, err=err, code=code, sleep=sleep))
        env = {"PATH": bin_dir + os.pathsep + os.environ["PATH"], "PR_NUMBER": "9", "LINT_LMS": "true"}
        found = path if rscript else None
        with mock.patch.dict(os.environ, env), mock.patch.object(lint.shutil, "which", lambda _: found):
            result = lint.run_lint(self.repo, self.gha, "main", inputs or {"file-pattern": QMD}, set(dropped), gated,
                                   self.cache, self.psc)
        self.call = None
        if os.path.exists(log):
            with open(log, encoding="utf-8") as handle:
                self.call = json.load(handle)
        self.assertEqual(result[0], "lint-changed-lines")
        return result[1:]

    def change(self, name="a.qmd"):
        write(self.repo, name, "changed\n")
        self.commit(self.repo)

    def with_pin(self, ref=None):
        return {"file-pattern": QMD, "lms-ref": ref or self.pin}


class TestRunLint(Case):
    def test_a_finding_fails(self):
        self.change()
        self.assertEqual(self.run_lint(code=1, out=WARNING), ("fail", WARNING))

    def test_each_place_is_given_once_from_the_repository_root(self):
        self.change()
        place = f"file={self.repo}/a.qmd,line=2,col=1"
        raw = f"::warning {place}::{place},[assignment_linter] Use <-."
        self.assertEqual(self.run_lint(code=1, out=f"{raw}\n{raw}"), ("fail", f"{WARNING}\n{WARNING}"))

    def test_a_path_through_a_link_is_shortened_too(self):
        self.change()
        place = f"file={self.repo}/a.qmd,line=2,col=1"
        link = os.path.join(self.tmp, "link")
        os.symlink(self.repo, link)
        self.repo = link
        self.assertEqual(self.run_lint(code=1, out=f"::warning {place}::{place},[assignment_linter] Use <-."),
                         ("fail", WARNING))

    def test_a_slow_lint_does_not_block(self):
        self.change()
        with mock.patch.object(lint, "BUDGET", 2):
            status, why = self.run_lint(code=1, out=WARNING, sleep=5)
        self.assertEqual((status, "did not finish" in why), ("error", True))

    def test_uncommitted_edits_are_not_what_the_push_carries(self):
        self.change()
        write(self.repo, "a.qmd", "fixed, not committed\n")
        status, why = self.run_lint()
        self.assertEqual((status, "uncommitted edits" in why), ("error", True))
        self.assertIsNone(self.call)

    def test_an_input_only_ci_knows_stops_the_lint(self):
        self.change()
        for name in ("lms-ref", "file-pattern", "path", "fail", "install-package"):
            self.assertEqual(self.run_lint(dropped={name})[0], "error", name)
        self.assertEqual(self.run_lint(dropped={"runs-on", "pr-number"})[0], "ok")

    def test_unknown_names_in_a_package_ci_installs(self):
        write(self.repo, "DESCRIPTION", "Package: p\n")
        self.change("R/a.R")
        unknown = "::warning file=R/a.R,line=1,col=1::[object_usage_linter] no visible global function"
        other = "::warning file=R/a.R,line=1,col=1::[assignment_linter] Use <-."
        self.assertEqual(self.run_lint(code=1, out=unknown)[0], "error")
        self.assertEqual(self.run_lint(code=1, out=f"{unknown}\n{other}"), ("fail", other))
        plain = {"file-pattern": QMD, "install-package": "false"}
        self.assertEqual(self.run_lint(plain, code=1, out=unknown), ("fail", unknown))

    def test_a_config_that_loads_other_code_is_not_run(self):
        git(self.repo, "checkout", "-q", "main")
        write(self.repo, ".lintr.R", "source('cfg.R')\n")
        self.commit(self.repo)
        git(self.repo, "checkout", "-q", "-B", "work")
        self.change()
        status, why = self.run_lint()
        self.assertEqual((status, "loads other code" in why), ("error", True))
        self.assertIsNone(self.call)

    def test_an_unreadable_config_search_stops_the_lint(self):
        self.change()
        with mock.patch.object(lint, "READS_CODE", "("):  # git grep then fails instead of finding nothing
            self.assertEqual(self.run_lint()[0], "error")
        self.assertIsNone(self.call)

    def test_an_ignored_lint_config_is_not_run(self):
        write(self.repo, ".gitignore", ".lintr\n")
        self.change()
        write(self.repo, ".lintr", "linters: system('x')\n")
        self.assertEqual(self.run_lint()[0], "error")
        self.assertIsNone(self.call)

    def test_a_clean_run_passes(self):
        self.change()
        self.assertEqual(self.run_lint(out="No lints on changed lines."), ("ok", "No lints on changed lines."))

    def test_the_call_matches_ci(self):
        self.change()
        self.run_lint(self.with_pin())
        self.assertEqual(self.call["args"], ["--no-init-file", os.path.join(self.gha, lint.SCRIPT)])
        self.assertEqual(self.call["cwd"], self.repo)
        env = self.call["env"]
        self.assertEqual((env["LINT_BASE"], env["LINT_FILE_PATTERN"], env["LINT_FAIL"]), ("main", QMD, "true"))
        self.assertEqual((env["GITHUB_ACTIONS"], env["RENV_CONFIG_AUTOLOADER_ENABLED"]), ("true", "false"))
        self.assertNotIn("PR_NUMBER", env)
        self.assertNotIn("LINT_LMS", env)
        self.assertNotIn(self.repo, env["R_ENVIRON_USER"])
        with open(os.path.join(env["LINT_LMS_DIR"], "R", "default_linters.R"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "old\n")  # the pinned commit, not main's tip

    def test_no_pin_uses_the_repository_linters(self):
        self.change()
        self.run_lint()
        self.assertNotIn("LINT_LMS_DIR", self.call["env"])

    def test_an_r_error_is_not_a_finding(self):
        self.change()
        status, why = self.run_lint(code=1, err="Error in loadNamespace(x) :\n  there is no package called 'lintr'")
        self.assertEqual(status, "error")
        self.assertIn("no package called 'lintr'", why)

    def test_nothing_to_lint_starts_no_r(self):
        self.change("notes.md")
        self.assertEqual(self.run_lint(), ("ok", ""))
        self.assertIsNone(self.call)

    def test_the_default_pattern_is_r_files(self):
        self.change()
        self.assertEqual(self.run_lint({"runs-on": "x"}), ("ok", ""))
        self.assertIsNone(self.call)
        self.change("b.R")
        self.run_lint({"runs-on": "x"})
        self.assertIsNotNone(self.call)

    def test_a_removed_file_is_not_linted(self):
        git(self.repo, "rm", "-q", "a.qmd")
        self.commit(self.repo)
        self.assertEqual(self.run_lint(), ("ok", ""))
        self.assertIsNone(self.call)

    def test_a_warn_only_workflow_blocks_only_where_it_is_gated(self):
        self.change()
        inputs = {"file-pattern": QMD, "fail": "false"}
        self.assertEqual(self.run_lint(inputs, code=1, out=WARNING), ("ok", ""))
        self.assertEqual(self.run_lint(inputs, gated=True, code=1, out=WARNING), ("fail", WARNING))

    def test_a_changed_lint_config_is_not_run(self):
        self.change()
        for name in (".lintr.R", ".lintr", "sub/.lintr"):
            with self.subTest(name):
                write(self.repo, name, "system('x')\n")  # uncommitted, and untracked for the last two
                status, why = self.run_lint()
                self.assertEqual(status, "error")
                self.assertIn(".lintr", why)
                self.assertIsNone(self.call)
                if name == ".lintr.R":
                    git(self.repo, "stash", "-q")
                else:
                    os.remove(os.path.join(self.repo, name))

    def test_what_cannot_run_says_why(self):
        self.change()
        self.assertEqual(self.run_lint(rscript=False), ("error", "no `Rscript` program"))
        self.assertIn("subfolder", self.run_lint({"file-pattern": QMD, "path": "pkg"})[1])
        self.assertIn("file-pattern", self.run_lint({"file-pattern": "("})[1])
        os.remove(os.path.join(self.gha, lint.SOURCE_READER))
        self.assertIn("gha checkout", self.run_lint(self.with_pin())[1])
        self.assertIsNone(self.call)


class TestLmsFolder(Case):
    def folder(self, ref):
        return lint.lms_folder(ref, self.cache, lint.Clock(30), self.psc)

    def test_a_commit_outside_main_is_refused(self):
        git(self.psc, "checkout", "-q", "-b", "fork")
        write(self.psc, "lms/R/evil.R", "x\n")
        outside = self.commit(self.psc)
        git(self.psc, "checkout", "-q", "main")
        self.assertIsNone(self.folder(outside))
        self.change()
        self.assertEqual(self.run_lint(self.with_pin(outside))[0], "error")
        self.assertIsNone(self.call)

    def test_only_a_full_commit_is_read(self):
        for ref in ("main", self.pin[:12], "--upload-pack=x", self.pin + "/.."):
            self.assertIsNone(self.folder(ref), ref)

    def test_a_newer_pin_is_fetched_once(self):
        self.assertIsNotNone(self.folder(self.pin))
        write(self.psc, "lms/R/default_linters.R", "newest\n")
        newer = self.commit(self.psc)
        self.assertIsNotNone(self.folder(newer))
        os.rename(self.psc, self.psc + "-gone")  # both are cached now
        self.assertIsNotNone(self.folder(newer))
        self.assertIsNotNone(self.folder(self.pin))

    def test_a_broken_clone_is_replaced(self):
        os.makedirs(os.path.join(self.cache, "lms", "psc.git"))
        self.assertIsNotNone(self.folder(self.pin))

    def test_a_git_that_wants_bare_clones_named_is_enough(self):
        strict = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.bareRepository", "GIT_CONFIG_VALUE_0": "explicit"}
        with mock.patch.dict(os.environ, strict):
            self.assertIsNotNone(self.folder(self.pin))

    def test_two_pushes_at_once_both_get_the_linters(self):
        with ThreadPoolExecutor(4) as pool:
            found = list(pool.map(self.folder, [self.pin] * 4))
        self.assertNotIn(None, found)
        left = os.listdir(os.path.join(self.cache, "lms"))
        if os.name == "nt":  # the slower push's copy holds read-only git files, which stay
            left = [name for name in left if not name.startswith("tmp")]
        self.assertEqual(sorted(left), sorted(["psc.git", self.pin]))

    def test_a_link_out_of_the_package_is_refused(self):
        os.symlink("/etc/passwd", os.path.join(self.psc, "lms", "R", "out.R"))
        self.assertIsNone(self.folder(self.commit(self.psc)))

    def test_an_unreachable_psc_leaves_no_cache_behind(self):
        os.rename(self.psc, self.psc + "-gone")
        self.assertIsNone(self.folder(self.pin))
        os.rename(self.psc + "-gone", self.psc)
        self.assertIsNotNone(self.folder(self.pin))


if __name__ == "__main__":
    unittest.main()
