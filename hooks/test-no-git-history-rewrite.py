#!/usr/bin/env python3
"""Tests for hooks/no-git-history-rewrite.py (ai-config#5477).

Every case feeds the hook a JSON payload. No git command runs.
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

HOOK = Path(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith(".py")
            else Path(__file__).resolve().parent / "no-git-history-rewrite.py")


def run(command, tool="Bash", raw=None):
    """The hook's deny reason for COMMAND, or '' when it allows."""
    payload = raw if raw is not None else json.dumps(
        {"tool_name": tool, "tool_input": {"command": command}})
    done = subprocess.run([sys.executable, str(HOOK)], input=payload,
                          capture_output=True, text=True, check=True)
    if not done.stdout.strip():
        return ""
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    return out["permissionDecisionReason"]


class Denies(unittest.TestCase):
    def test_each_form(self):
        for command in (
            "git filter-branch --tree-filter 'rm -f x' HEAD",
            "git -C repo filter-branch -f HEAD",
            "git -c a.b=c filter-branch HEAD",
            "/usr/bin/git filter-branch HEAD",
            "FILTER_BRANCH_SQUELCH_WARNING=1 git filter-branch HEAD",
            "git filter-repo --path secret --invert-paths",
            "git-filter-repo --path secret --invert-paths",
            "/usr/local/bin/git-filter-repo --force",
            "sudo git filter-branch HEAD",
            "cd repo && git filter-branch HEAD",
            "if true; then git filter-repo --force; fi",
            "bash -c 'git filter-branch HEAD'",
            "ALLOW_HISTORY_REWRITE=0 git filter-branch HEAD",
            # ai-config#7982: bash runs what a quoted substitution holds.
            'out="$(git filter-repo --force 2>&1)"',
            'echo "$(bash -c "git filter-branch HEAD")"',
            'echo "`git filter-branch HEAD`"',
            'ALLOW_HISTORY_REWRITE=1 echo "$(git filter-branch HEAD)"',
        ):
            with self.subTest(command=command):
                self.assertIn("ALLOW_HISTORY_REWRITE", run(command))

    def test_an_override_on_another_command_does_not_count(self):
        self.assertTrue(run("echo ALLOW_HISTORY_REWRITE=1; git filter-branch HEAD"))
        self.assertTrue(run("ALLOW_HISTORY_REWRITE=1 git status; git filter-branch HEAD"))

    def test_only_filter_repo_mentions_the_deleted_remote(self):
        self.assertIn("`origin`", run("git filter-repo --force"))
        self.assertNotIn("`origin`", run("git filter-branch HEAD"))

    def test_other_shell_tool_names(self):
        self.assertTrue(run("git filter-branch HEAD", tool="run_command"))


class Allows(unittest.TestCase):
    def test_each_form(self):
        for command in (
            "git log --oneline",
            "git log --grep filter-branch",
            "git help filter-branch",
            "git commit -m 'explain git filter-branch'",
            "echo 'git filter-repo --force'",
            "pip install git-filter-repo",
            "git filter-repo --analyze",
            "git filter-repo --path a --dry-run",
            "git filter-branch --help",
            "git-filter-repo --version",
            "ALLOW_HISTORY_REWRITE=1 git filter-branch HEAD",
            "ALLOW_HISTORY_REWRITE=1 git filter-repo --path a",
            "ALLOW_HISTORY_REWRITE=1 git-filter-repo --path a",
            'out="$(ALLOW_HISTORY_REWRITE=1 git filter-repo --path a)"',
            'echo "$(git log --grep filter-branch)"',
            "git commit -m 'explain $(git filter-branch HEAD)'",
            'git commit -m "explain \\$(git filter-branch HEAD)"',
        ):
            with self.subTest(command=command):
                self.assertEqual(run(command), "")

    def test_non_shell_tool_and_bad_input(self):
        self.assertEqual(run("git filter-branch HEAD", tool="Read"), "")
        for raw in ("not json", "[]", "{}", '{"tool_name": "Bash", "tool_input": null}'):
            with self.subTest(raw=raw):
                self.assertEqual(run("", raw=raw), "")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
