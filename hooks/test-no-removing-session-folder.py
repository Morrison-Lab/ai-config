#!/usr/bin/env python3
"""Tests for no-removing-session-folder.py.

Each case feeds the hook a payload for a throwaway tree; no command runs.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith(".py")
            else Path(__file__).with_name("no-removing-session-folder.py")).resolve()


class SessionFolder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name).resolve()
        cls.wt = cls.root / "wt-split"
        cls.sub = cls.wt / "scripts"
        cls.repo = cls.root / "repo"
        cls.other = cls.root / "wt-other"
        for folder in (cls.sub, cls.repo, cls.other):
            folder.mkdir(parents=True)
        (cls.wt / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
        (cls.root / "link").symlink_to(cls.wt)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_hook(self, command, cwd, tool="Bash", started=None):
        payload = {"tool_name": tool, "cwd": str(cwd), "tool_input": {"command": command}}
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        if started:
            env["CLAUDE_PROJECT_DIR"] = str(started)
        proc = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload),
                              capture_output=True, text=True, encoding="utf-8", check=False,
                              env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        if not proc.stdout.strip():
            return None
        out = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        return out["permissionDecisionReason"]

    def assert_denied(self, commands, cwd):
        for command in commands:
            with self.subTest(command=command):
                self.assertIsNotNone(self.run_hook(command, cwd))

    def assert_allowed(self, commands, cwd):
        for command in commands:
            with self.subTest(command=command):
                self.assertIsNone(self.run_hook(command, cwd))

    def test_removing_the_working_folder_is_denied(self):
        wt = self.wt
        self.assert_denied([
            f"git worktree remove {wt}",
            f"git worktree remove --force {wt}",
            f"git -C {self.repo} worktree remove {wt}",
            f"git -C {self.repo} worktree remove ../wt-split",
            f"git -C {self.repo} worktree remove wt-split",
            f"git worktree move {wt} {self.root}/moved",
            f"rm -rf {wt}",
            f"rm -r -f -- {wt}/",
            f"sudo -u me rm -rf {wt}",
            f"/bin/rm --recursive {wt}",
            f"rm -rf {self.root}/wt-*",
            f"rm -rf {self.root}",
            f"mv {wt} {self.root}/moved",
            f"mv -t {self.repo} {wt}",
            f"rmdir {wt}",
            f"cd {self.repo} && git worktree remove {wt}",
            f"cd {self.repo}; rm -rf ../wt-split",
            f"bash -c 'rm -rf {wt}'",
            f"echo start\nrm -rf {wt} 2>/dev/null || true",
            'rm -rf "$PWD"',
            'git worktree remove "$(pwd)"',
        ], wt)

    def test_wrapped_and_grouped_forms_are_denied(self):
        wt = self.wt
        self.assert_denied([
            f"{{ rm -rf {wt}; }}",
            f"(cd {self.repo} && rm -rf {wt})",
            f"if true; then rm -rf {wt}; fi",
            f"for d in a; do git worktree remove {wt}; done",
            f"timeout 60 git worktree remove {wt}",
            f"env X=1 rm -rf {wt}",
            f"X=1 rm -rf {wt}",
            f"git -c core.quotepath=false worktree remove {wt}",
            f"rm -fR '{wt}'",
            f'rm -rf "{wt}"',
            f"git worktree prune && git worktree remove {wt}",
            f"rm -rf {self.other} {wt}",
            f"rm {wt} -rf",
        ], wt)

    def test_a_parent_of_the_working_folder_is_denied(self):
        self.assert_denied([f"git worktree remove {self.wt}", f"rm -rf {self.wt}"], self.sub)

    def test_removing_the_folder_a_cd_leaves_the_shell_in_is_denied(self):
        self.assert_denied([
            f"cd {self.wt} && git worktree remove {self.wt}",
            f"cd {self.wt}\nrm -rf {self.wt}",
        ], self.repo)

    def test_other_folders_and_harmless_forms_pass(self):
        self.assert_allowed([
            f"git worktree remove {self.other}",
            f"git worktree add {self.root}/new",
            "git worktree list",
            f"rm -rf {self.sub}",
            f"rm -rf {self.other} {self.root}/missing",
            f"rm -f {self.wt}/scripts/x.log",
            "rm -rf ./*",
            "rm -rf .",
            f"mv {self.other} {self.wt}",
            f"cp -r {self.wt} {self.root}/copy",
            f"echo 'rm -rf {self.wt}'",
            f"# git worktree remove {self.wt}",
            'rm -rf "$SOMEWHERE_UNSET/x"',
            f"cd {self.wt} && make && cd {self.repo} && rm -rf {self.other}",
        ], self.wt)

    def test_from_outside_the_tree_it_passes(self):
        self.assert_allowed([
            f"git worktree remove {self.wt}",
            f"rm -rf {self.wt}",
            f"cd {self.wt} && git status && cd {self.repo} && git worktree remove {self.wt}",
        ], self.repo)

    def test_removing_a_symlink_the_folder_was_reached_through(self):
        self.assert_denied([f"rm -rf {self.root}/link"], self.root / "link")
        self.assert_allowed([f"rm -rf {self.root}/link"], self.wt)

    def test_other_tools_and_bad_input_pass(self):
        self.assertIsNone(self.run_hook(f"rm -rf {self.wt}", self.wt, tool="Write"))
        self.assertIsNone(self.run_hook(f"rm -rf {self.wt}", self.root / "gone"))
        self.assertIsNone(self.run_hook("rm -rf 'unbalanced", self.wt))
        proc = subprocess.run([sys.executable, str(HOOK)], input="not json",
                              capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))

    def test_targets_the_command_text_settles(self):
        wt, root = self.wt, self.root
        self.assert_denied([
            f'wt={wt}; git worktree remove "$wt"',
            f'D={wt} && rm -rf "${{D}}"',
            f'for d in {self.other} {wt}; do git worktree remove "$d"; done',
            f"rm -rf {root}/{{wt-other,wt-split}}",
            'git worktree remove "$(git rev-parse --show-toplevel)"',
            f"mv {wt} -t {self.repo}",
            f"mv -vt {self.repo} {wt}",
            f"bash <<'EOF'\nrm -rf {wt}\nEOF",
        ], wt)
        self.assert_allowed([
            f'D={self.other} && rm -rf "$D"',
            f"mv {self.other} -t {root}",
        ], self.sub)
        self.assert_allowed(['cd "$elsewhere" && rm -rf "$PWD"'], wt)

    def test_git_dash_c_does_not_move_what_the_shell_expands(self):
        self.assert_denied([
            f'git -C {self.repo} worktree remove "$PWD"',
            f'git -C "$REPO_UNSET" worktree remove "$(pwd)"',
            'git -C "$repo" worktree remove "../wt-split"',
        ], self.wt)

    def test_a_child_shells_cd_does_not_move_the_session(self):
        self.assert_allowed([
            f"bash -c 'cd {self.other} && rm -rf {self.other}'",
            f"bash <<'EOF'\ncd {self.other}\nrm -rf {self.other}\nEOF",
            'D="" && rm -rf "$D"',
        ], self.repo)

    def test_removal_by_name_from_inside_a_submodule(self):
        module = self.wt / "macros"
        module.mkdir(exist_ok=True)
        (module / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
        self.assert_denied([f"git -C {self.repo} worktree remove wt-split"], module)

    def test_the_start_folder_is_kept(self):
        reason = self.run_hook(f"rm -rf {self.wt}", self.repo, started=self.wt)
        self.assertIn("the folder this session started in", reason)
        self.assertIsNone(self.run_hook(f"rm -rf {self.other}", self.repo, started=self.wt))

    def test_the_start_folder_reason_wins_over_the_cwd_one(self):
        reason = self.run_hook(f"rm -rf {self.wt}", self.wt, started=self.wt)
        self.assertIn("leave it in place", reason)

    def test_a_same_command_cd_gets_its_own_remedy(self):
        reason = self.run_hook(f"cd {self.wt} && make && rm -rf {self.wt}", self.repo)
        self.assertIn("the folder this command's own `cd`", reason)
        self.assertIn("`( )`", reason)

    def test_the_reason_says_how_to_get_out(self):
        reason = self.run_hook(f"rm -rf {self.wt}", self.wt)
        for part in (str(self.wt), "cd <another existing folder>", "Push any finished branch"):
            self.assertIn(part, reason)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
