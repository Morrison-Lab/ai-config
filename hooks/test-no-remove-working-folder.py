#!/usr/bin/env python3
"""Tests for hooks/no-remove-working-folder.py (ai-config#7643).

Every case feeds the hook a JSON payload. No removal runs: the folders are
throwaway ones, and the last test checks that they are all still there.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith(".py")
            else Path(__file__).resolve().parent / "no-remove-working-folder.py")
ROOT = Path(tempfile.mkdtemp()).resolve()
WT, REPO = ROOT / "trees" / "wt", ROOT / "repo"
FOLDERS = [WT / "sub", REPO, ROOT / "trees" / "wt2", ROOT / "with space"]
for _folder in FOLDERS:
    _folder.mkdir(parents=True)
(WT / ".git").touch()  # as in a linked worktree, so its top folder can be found


def run(command, cwd=WT, tool="Bash", raw=None, start=""):
    """The hook's deny reason for COMMAND, or '' when it allows."""
    command = command.replace("ROOT", ROOT.as_posix())
    payload = raw if raw is not None else json.dumps(
        {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(cwd)})
    done = subprocess.run([sys.executable, str(HOOK)], input=payload,
                          capture_output=True, text=True, encoding="utf-8", check=True,
                          env={**os.environ, "CLAUDE_PROJECT_DIR": str(start)})
    if not done.stdout.strip():
        return ""
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    return out["permissionDecisionReason"]


class Denies(unittest.TestCase):
    def test_each_form(self):
        for command in (
            "git worktree remove ROOT/trees/wt",
            "git -C ROOT/repo worktree remove ../trees/wt",
            "git worktree remove --force ROOT/trees/wt/",
            "git worktree move ROOT/trees/wt ROOT/trees/new",
            "git worktree remove .",
            "rm -rf ROOT/trees/wt",
            "rm -r -f -- ROOT/trees",
            "rm --recursive ROOT/trees/wt",
            "rm -rf ROOT/trees/*",
            "rm -rf ../wt",
            "rm -rf $PWD",
            "rm -rf \"$(pwd)\"",
            "rm -rf `pwd`",
            "git worktree remove `git rev-parse --show-toplevel`",
            "git worktree remove \"$(git rev-parse --show-toplevel)\"",
            "W=$(git rev-parse --show-toplevel); git worktree remove \"$W\"",
            "W=ROOT/trees/wt; rm -rf \"$W\"",
            "W=ROOT/trees; git worktree remove ${W}/wt",
            "rmdir ROOT/trees/wt",
            "mv ROOT/trees/wt ROOT/old",
            "mv -t ROOT/repo ROOT/trees/wt",
            "mv -tROOT/repo ROOT/trees/wt",
            "mv --target-directory ROOT/repo -- ROOT/trees/wt",
            "mv --target-directory=ROOT/repo ROOT/trees/wt",
            "sudo rm -rf ROOT/trees/wt",
            "bash -c 'rm -rf ROOT/trees/wt'",
            "echo done && rm -rf ROOT/trees/wt",
            "(cd ROOT/repo && git worktree remove ROOT/trees/wt)",
            "cd ROOT/trees/wt/sub && rm -rf ROOT/trees/wt",
            "git worktree remove ROOT/trees/wt && cd ROOT/missing",
            "ALLOW_REMOVE_WORKING_FOLDER=1 true; rm -rf ROOT/trees/wt",
            "sudo -u me rm -rf ROOT/trees/wt",
            "timeout 60 rm -rf ROOT/trees/wt",
            "sudo -E git worktree remove ROOT/trees/wt",
            "T=ROOT/trees/wt; rm -rf \"${T:?}\"",
            "export T=ROOT/trees/wt; rm -rf \"$T\"",
            "rm -rf ROOT/trees/wt 2>/dev/null",
            "mv ROOT/trees/wt ROOT/old > log 2>&1",
            "if true; then rm -rf ROOT/trees/wt; fi",
            "for f in a b; do rm -rf ROOT/trees/wt; done",
            "bash -c 'cd ROOT/repo && rm -rf ROOT/trees/wt'",
            "(cd ROOT/trees && bash -c 'rm -rf wt')",
        ):
            with self.subTest(command=command):
                self.assertIn("working folder", run(command))

    def test_from_a_folder_inside_the_target(self):
        for command in ("git worktree remove ROOT/trees/wt", "rm -rf \"$(pwd)\"",
                        "git worktree remove \"$(git rev-parse --show-toplevel)\"",
                        "rm -rf \"$(git rev-parse --show-toplevel)/sub\""):
            with self.subTest(command=command):
                self.assertTrue(run(command, cwd=WT / "sub"))

    def test_the_message_names_the_folder_and_the_way_out(self):
        reason = run("rm -rf ROOT/trees/wt")
        self.assertIn(WT.as_posix(), reason.replace("\\", "/"))
        self.assertIn("in a call of its own", reason)
        self.assertIn("ALLOW_REMOVE_WORKING_FOLDER=1", reason)

    def test_other_shell_tool_names(self):
        self.assertTrue(run("rm -rf ROOT/trees/wt", tool="run_command"))


class Allows(unittest.TestCase):
    def test_each_form(self):
        for command in (
            "git worktree remove ROOT/trees/wt2",
            "rm -rf ROOT/trees/wt/sub",
            "rm -rf sub build",
            "rm ROOT/trees/wt",
            "rm -f notes.md",
            "mv a.txt b.txt",
            "mv ROOT/trees/wt2 ROOT/trees/wt",
            "mv -t ROOT/trees/wt ROOT/trees/wt2",
            "mv -vt \"$PWD\" ROOT/repo/out.csv",
            "mv --target-directory ROOT/trees/wt ROOT/repo/out.csv",
            "mv --target-directory=ROOT/trees/wt ROOT/repo/out.csv",
            "git worktree list",
            "git worktree add ROOT/trees/wt",
            "cd ROOT/repo && git worktree remove ROOT/trees/wt",
            "git worktree remove ROOT/trees/wt; cd ROOT/repo",
            "ALLOW_REMOVE_WORKING_FOLDER=1 rm -rf ROOT/trees/wt",
            "mv ROOT/repo/out.csv . >/dev/null 2>&1",
            "mv ROOT/repo/out.csv \"$PWD\" 2>/dev/null",
            "d=$(mktemp -d); cd \"$d\" && make && rm -rf \"$PWD\"",
            "R=ROOT/repo; cd \"$R\" && git worktree remove ROOT/trees/wt",
            "cd ROOT/repo && bash -c 'rm -rf .'",
            "cd ROOT/repo && sh -c 'rm -rf \"$PWD\"'",
            "pushd ROOT/repo && rm -rf ROOT/trees/wt",
            "sudo echo ROOT/trees/wt",
            "cat > notes.md <<'EOF'\nrm -rf ROOT/trees/wt\nEOF",
            "ALLOW_REMOVE_WORKING_FOLDER=1 git worktree remove ROOT/trees/wt",
            "echo rm -rf ROOT/trees/wt",
            "git commit -m 'rm -rf ROOT/trees/wt'",
            "rm -rf \"$UNKNOWN_FOLDER_NAME/wt\"",
            "rm -rf $(cat list)",
            "rm -rf \"$(pwd)/build\"",
            "GIT_TOP=ROOT/repo; rm -rf \"$GIT_TOP\"",
            "W=\"$(pwd)\"; cd ROOT/repo; git worktree remove \"$W\"",
            "cd ROOT/repo && rm -rf \"$(pwd)/build\"",
            "rm -rf 'unclosed",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(command), "")

    def test_leaving_through_the_top_folder(self):
        for command in (
                "cd \"$(git rev-parse --show-toplevel)/..\" && git worktree remove ROOT/trees/wt",
                "cd \"$(git rev-parse --show-toplevel)\" && rm -rf sub"):
            with self.subTest(command=command):
                self.assertEqual(run(command, cwd=WT / "sub"), "")

    def test_no_repository_around_the_folder(self):
        command = "git worktree remove \"$(git rev-parse --show-toplevel)\""
        for cwd in (REPO, "/"):
            with self.subTest(cwd=cwd):
                self.assertEqual(run(command, cwd=cwd), "")

    def test_a_sibling_whose_name_starts_the_same(self):
        self.assertEqual(run("rm -rf ROOT/trees/wt", cwd=ROOT / "trees" / "wt2"), "")

    def test_a_working_folder_that_is_already_gone(self):
        self.assertEqual(run("rm -rf ROOT/trees", cwd=ROOT / "trees" / "gone"), "")

    def test_other_tools_and_bad_input(self):
        self.assertEqual(run("rm -rf ROOT/trees/wt", tool="Read"), "")
        self.assertEqual(run("", raw="not json"), "")
        self.assertEqual(run("", raw="[]"), "")


class StartFolder(unittest.TestCase):
    def test_denied_from_elsewhere_and_after_a_cd(self):
        for command in ("git worktree remove ROOT/trees/wt",
                        "cd ROOT/repo && git worktree remove ROOT/trees/wt",
                        "cd \"$(mktemp -d)\" && rm -rf ROOT/trees"):
            with self.subTest(command=command):
                self.assertIn("started in", run(command, cwd=REPO, start=WT))

    def test_allows_other_folders_and_the_override(self):
        for command in ("rm -rf ROOT/trees/wt/sub",
                        "git worktree remove ROOT/trees/wt2",
                        "ALLOW_REMOVE_WORKING_FOLDER=1 rm -rf ROOT/trees/wt"):
            with self.subTest(command=command):
                self.assertEqual(run(command, cwd=REPO, start=WT), "")


class ZLeavesTheFoldersAlone(unittest.TestCase):
    def test_folders_exist(self):
        self.assertTrue(all(folder.is_dir() for folder in FOLDERS))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
