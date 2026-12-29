"""Tests for scripts/fetch-ci-base.sh on throwaway repositories (ai-config#5447)."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from findbash import native_bash  # noqa: E402

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "fetch-ci-base.sh"
WORKFLOW = HERE.parent / ".github" / "workflows" / "validate.yml"
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], env=ENV, check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout.strip()


class FetchCiBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.origin, self.clone = Path(tmp.name, "origin"), Path(tmp.name, "clone")
        self.origin.mkdir()
        git(self.origin, "init", "-q", "-b", "main")
        git(self.origin, "commit", "-q", "--allow-empty", "-m", "main")
        git(self.origin, "checkout", "-q", "-b", "stack/lower")
        git(self.origin, "commit", "-q", "--allow-empty", "-m", "lower")
        git(self.origin, "checkout", "-q", "main")
        self.main, self.lower = (git(self.origin, "rev-parse", b) for b in ("main", "stack/lower"))
        self.clone.mkdir()
        git(self.clone, "init", "-q", "-b", "main")
        git(self.clone, "remote", "add", "origin", str(self.origin))

    def fetch(self, base, actions="true"):
        done = subprocess.run([native_bash(), SCRIPT.as_posix(), base], cwd=self.clone,
                              env={**ENV, "GITHUB_ACTIONS": actions},
                              capture_output=True, text=True, encoding="utf-8")
        refs = [git(self.clone, "rev-parse", r) for r in ("FETCH_HEAD", f"origin/{base}")] if not done.returncode else []
        return done, refs

    def test_an_existing_base_is_fetched(self):
        done, refs = self.fetch("stack/lower")
        self.assertEqual((refs, done.stdout), ([self.lower] * 2, ""))

    def test_a_deleted_base_falls_back_to_the_default_branch(self):
        self.fetch("stack/lower")  # a checkout that ran before the deletion holds the old tip
        git(self.origin, "branch", "-D", "stack/lower")
        done, refs = self.fetch("stack/lower")
        self.assertEqual(refs, [self.main] * 2)
        self.assertIn("::notice::The base branch stack/lower no longer exists", done.stdout)

    def test_outside_actions_a_deleted_base_keeps_the_local_ref(self):
        self.fetch("stack/lower", actions="")
        git(self.origin, "branch", "-D", "stack/lower")
        done, _ = self.fetch("stack/lower", actions="")
        self.assertEqual(done.returncode, 1)
        self.assertIn("origin has no branch stack/lower", done.stderr)
        self.assertEqual(git(self.clone, "rev-parse", "origin/stack/lower"), self.lower)

    def test_a_branch_that_only_ends_in_the_name_does_not_count(self):
        done, refs = self.fetch("lower")
        self.assertEqual(refs, [self.main] * 2)
        self.assertIn("no longer exists", done.stdout)

    def test_an_unreachable_remote_is_an_error_not_a_fallback(self):
        git(self.clone, "remote", "set-url", "origin", str(self.clone / "gone"))
        done, _ = self.fetch("stack/lower")
        self.assertEqual(done.returncode, 1)
        self.assertIn("::error::Could not ask origin", done.stderr)

    def test_a_remote_with_no_default_branch_is_an_error(self):
        git(self.origin, "checkout", "-q", "--detach")
        done, _ = self.fetch("gone")
        self.assertEqual(done.returncode, 1)
        self.assertIn("names no default branch", done.stderr)

    def test_no_step_fetches_the_base_by_name_itself(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"git fetch[^\n]*(?:base_ref|\$BASE)[^\n]*", text), [])


if __name__ == "__main__":
    unittest.main()
