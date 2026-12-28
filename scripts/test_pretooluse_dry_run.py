#!/usr/bin/env python3
"""Test suite for PreToolUse hooks --dry-run and simulation mode.

Verifies that PreToolUse hooks accept `--dry-run` and `--simulate` offline,
parsing CLI strings and JSON stdin payloads directly and emitting
standard JSON decision/context payloads without live network/forge access.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOKS_DIR = REPO_ROOT / "hooks"


def run_hook(hook_name: str, args: list[str], stdin_data: str = "", env_extra: dict = None) -> tuple[int, dict, str]:
    """Run a hook with given args and stdin, returning (exit_code, json_output, stderr)."""
    env = dict(os.environ)
    env.pop("ANTIGRAVITY_AGENT", None)
    if env_extra:
        env.update(env_extra)

    hook_path = HOOKS_DIR / hook_name
    proc = subprocess.Popen(
        [sys.executable, str(hook_path)] + args,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    stdout, stderr = proc.communicate(input=stdin_data)
    out_json = {}
    if stdout.strip():
        try:
            out_json = json.loads(stdout.strip())
        except json.JSONDecodeError:
            pass
    return proc.returncode, out_json, stderr


class TestPreToolUseDryRun(unittest.TestCase):
    """Test offline execution of PreToolUse hooks with --dry-run."""

    def test_require_gh_repo_flag(self):
        code, out, _ = run_hook("require-gh-repo-flag.py", ["--dry-run", "gh secret set MY_SECRET"])
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertEqual(hso.get("permissionDecision"), "deny")
        self.assertIn("Blocked: `gh secret set/delete` without an explicit target", hso.get("permissionDecisionReason", ""))

        code, out, _ = run_hook("require-gh-repo-flag.py", ["--dry-run", "gh secret set MY_SECRET -R owner/repo"])
        self.assertEqual(code, 0)
        self.assertNotIn("permissionDecision", out.get("hookSpecificOutput", {}))

    def test_no_unauthorized_merge(self):
        code, out, _ = run_hook("no-unauthorized-merge.py", ["--dry-run", "gh pr merge 123 --squash"])
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertEqual(hso.get("permissionDecision"), "deny")
        self.assertIn("MECHANISTIC PROHIBITION", hso.get("permissionDecisionReason", ""))

        code, out, _ = run_hook("no-unauthorized-merge.py", ["--dry-run", "ALLOW_MERGE=1 gh pr merge 123 --squash"])
        self.assertEqual(code, 0)
        self.assertNotIn("permissionDecision", out.get("hookSpecificOutput", {}))

    def test_no_whole_file_punct_replace(self):
        code, out, _ = run_hook("no-whole-file-punct-replace.py", ["--dry-run", "sed -i '' 's/\u2014/--/g' file.txt"])
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertEqual(hso.get("permissionDecision"), "deny")
        self.assertIn("replaces punctuation glyphs", hso.get("permissionDecisionReason", ""))

    def test_flag_unchained_branch_switch(self):
        code, out, _ = run_hook("flag-unchained-branch-switch.py", ["--dry-run", "git checkout feat ; git merge main"])
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertIn("additionalContext", hso)

    def test_no_clobbering_push(self):
        code, out, _ = run_hook("no-clobbering-push.py", ["--dry-run", "git push --force origin main"])
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertEqual(hso.get("permissionDecision"), "deny")
        self.assertIn("bare `git push --force`", hso.get("permissionDecisionReason", ""))

    def test_no_heavy_work_on_head_node(self):
        code, out, _ = run_hook(
            "no-heavy-work-on-head-node.py",
            ["--dry-run", "R -e 'devtools::test()'"],
            env_extra={"SIMULATE_HEAD_NODE": "1"},
        )
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertEqual(hso.get("permissionDecision"), "deny")
        self.assertIn("on the head node", hso.get("permissionDecisionReason", ""))

    def test_no_handrolled_verdict_parse(self):
        code, out, _ = run_hook(
            "no-handrolled-verdict-parse.py",
            ["--dry-run", "gh pr view 123 --json comments | grep -i 'Ready for merge'"],
        )
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertEqual(hso.get("permissionDecision"), "deny")
        self.assertIn("hand-rolled verdict parse", hso.get("permissionDecisionReason", ""))

    def test_flag_add_a_outside_pathspec(self):
        code, out, _ = run_hook(
            "flag-add-a-outside-pathspec.py",
            ["--dry-run", "git add -A ':!file.txt'"],
            env_extra={"SIMULATE_UNTRACKED": "foo.txt,bar.txt"},
        )
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertIn("additionalContext", hso)

    def test_flag_reset_hard_uncommitted_work(self):
        code, out, _ = run_hook(
            "flag-reset-hard-uncommitted-work.py",
            ["--dry-run", "git reset --hard"],
            env_extra={"SIMULATE_DIRTY": "script.py"},
        )
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertIn("additionalContext", hso)

    def test_warn_nonglobal_substitution(self):
        code, out, _ = run_hook("warn-nonglobal-substitution.py", ["--dry-run", "sed -i 's/foo/bar/' script.sh"])
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertIn("additionalContext", hso)

    def test_warn_dupe_check_chained_to_create(self):
        code, out, _ = run_hook("warn-dupe-check-chained-to-create.py", ["--dry-run", "gh issue list && gh issue create --title 'x'"])
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertEqual(hso.get("permissionDecision"), "deny")

    def test_warn_status_read_after_pipe(self):
        code, out, _ = run_hook("warn-status-read-after-pipe.py", ["--dry-run", "echo test | grep foo; echo $?"])
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertIn("additionalContext", hso)

    def test_require_agent_disclosure(self):
        code, out, _ = run_hook("require-agent-disclosure.py", ["--dry-run", "gh pr comment 123 --body 'I fixed this bug.'"])
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertIn("permissionDecisionReason", hso)

    def test_flag_uncounted_comment_claims(self):
        code, out, _ = run_hook("flag-uncounted-comment-claims.py", ["--dry-run", "gh pr comment 123 --body '5 files: foo.py, bar.py'"])
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertIn("additionalContext", hso)

    def test_flag_unmeasured_timestamp(self):
        # ai-config#2903: a Pacific clock time in a comment body with no
        # transcript (so no clock read) warns; a body with no stamp is silent.
        code, out, _ = run_hook(
            "flag-unmeasured-timestamp.py",
            ["--dry-run", 'gh issue comment 96 -R d-morrison/wai --body "Claiming this -- 12:47 PT."'])
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertIn("additionalContext", hso)
        self.assertIn("12:47 PT", hso["additionalContext"])
        self.assertNotIn("permissionDecision", hso)

        code, out, _ = run_hook(
            "flag-unmeasured-timestamp.py",
            ["--dry-run", 'gh issue comment 96 -R d-morrison/wai --body "Claiming this."'])
        self.assertEqual(code, 0)
        self.assertNotIn("additionalContext", out.get("hookSpecificOutput", {}))

    def test_flag_unassigned_worktree(self):
        # The hook reads the git state at `cwd`, so a directory outside any
        # repository keeps the caller's own branch out of the result (ai-config#3431).
        with tempfile.TemporaryDirectory() as outside_git:
            code, out, _ = run_hook(
                "flag-unassigned-worktree.py",
                ["--dry-run"],
                stdin_data=json.dumps({"tool_name": "Agent", "cwd": outside_git,
                                       "tool_input": {"prompt": "implement feature"}}),
            )
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertIn("additionalContext", hso)
        self.assertNotIn("permissionDecision", hso)

    def test_no_fable_subagent(self):
        payload = json.dumps({"tool_name": "Agent", "tool_input": {"prompt": "x", "model": "fable"}})
        code, out, _ = run_hook("no-fable-subagent.py", ["--dry-run", payload])
        self.assertEqual(code, 0)
        hso = out.get("hookSpecificOutput", {})
        self.assertEqual(hso.get("permissionDecision"), "deny")

    def test_non_dict_tool_input_degrades_silently(self):
        """PreToolUse hooks must degrade silently on non-dict tool_input (ai-config#3772)."""
        hooks_to_test = [
            ("flag-aborted-patch-script.py", "Bash"),
            ("flag-argv-printing-process-listing.py", "Bash"),
            ("flag-add-a-outside-pathspec.py", "Bash"),
            ("flag-cd-into-main-checkout.py", "Bash"),
            ("flag-chained-push.py", "Bash"),
            ("flag-commit-a-sweeps-submodule.py", "Bash"),
            ("flag-indirect-gnu-grep-flag.py", "Bash"),
            ("flag-reset-hard-uncommitted-work.py", "Bash"),
            ("flag-stale-adjacent-comment.py", "Bash"),
            ("flag-unattributable-reviewer-request.py", "Bash"),
            ("flag-unchanged-test-sibling.py", "Bash"),
            ("flag-unmeasured-digest.py", "Bash"),
            ("guard-slide-major-tag.py", "Bash"),
            ("no-clobbering-push.py", "Bash"),
            ("no-commit-with-conflict-markers.py", "Bash"),
            ("no-delete-branch-under-stacked-pr.py", "Bash"),
            ("no-fable-subagent.py", "Agent"),
            ("no-handrolled-verdict-parse.py", "Bash"),
            ("no-heavy-work-on-head-node.py", "Bash"),
            ("no-mutation-in-read-only-reviewer.py", "Bash"),
            ("no-push-without-self-review.py", "Bash"),
            ("no-unauthorized-merge.py", "Bash"),
            ("no-underived-required-check.py", "Bash"),
            ("no-whole-file-punct-replace.py", "Bash"),
            ("require-agent-disclosure.py", "Bash"),
            ("require-gh-repo-flag.py", "Bash"),
            ("warn-generated-file-stale.py", "Bash"),
            ("warn-paginate-without-slurp.py", "Bash"),
            ("warn-partial-validation-before-push.py", "Bash"),
            ("warn-merge-without-fully-clean.py", "Bash"),
            ("warn-merge-without-cross-harness-review.py", "Bash"),
            ("warn-unmeasured-capability-claim.py", "Bash"),
            ("warn-verdict-line-filter.py", "Bash"),
        ]
        non_dict_values = ["not-a-dict", 42, ["a", "b"], None]

        for hook_name, tool_name in hooks_to_test:
            for val in non_dict_values:
                payload = json.dumps({"tool_name": tool_name, "tool_input": val})
                code, out, err = run_hook(hook_name, [], stdin_data=payload)
                self.assertEqual(
                    code, 0,
                    f"{hook_name} exited {code} on tool_input={val!r}: {err}"
                )
                self.assertEqual(
                    err.strip(), "",
                    f"{hook_name} printed to stderr on tool_input={val!r}: {err}"
                )


if __name__ == "__main__":
    unittest.main()
