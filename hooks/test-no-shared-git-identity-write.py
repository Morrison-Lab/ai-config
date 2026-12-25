#!/usr/bin/env python3
"""Tests for hooks/no-shared-git-identity-write.py (ai-config#3162).

Every case feeds the hook a JSON payload. No git command runs.
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

HOOK = Path(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith(".py")
            else Path(__file__).resolve().parent / "no-shared-git-identity-write.py")


def run(command, tool="Bash", raw=None):
    """The hook's deny reason for COMMAND, or '' when it allows."""
    payload = raw if raw is not None else json.dumps(
        {"tool_name": tool, "tool_input": {"command": command}})
    done = subprocess.run([sys.executable, str(HOOK)], input=payload,
                          capture_output=True, text=True, encoding="utf-8",
                          check=True)
    if not done.stdout.strip():
        return ""
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    return out["permissionDecisionReason"]


G = "git config --global "


class Denies(unittest.TestCase):
    def test_each_form(self):
        for command in (
            G + "user.name Test",
            G + "user.email test@example.com",
            G + "User.Name Test",
            G + "user.signingkey ABC",
            G + "author.name Test",
            "git config user.name Test --global",
            "git config --system user.name Test",
            G + "--unset user.name",
            G + "--unset-all user.name",
            G + "--add user.name Test",
            G + "--replace-all user.name Test",
            G + "--type string user.name Test",
            G + "--remove-section user",
            G + "--rename-section user old",
            "git config set --global user.name Test",
            "git config --global set user.name Test",
            "git config unset --global user.email",
            "git config remove-section --global user",
            "git -C /tmp/x config --global user.name Test",
            "/usr/bin/git config --global user.name Test",
            "sudo git config --system user.name Test",
            G + "user.name Test 2>/dev/null",
            G + "user.name Test > /tmp/x 2>&1",
            "env -i " + G + "user.name Test",
            "git init -b main x && git config --global user.name Test",
            "bash -c 'git config --global user.name Test'",
            "HOME=/tmp/x git config --system user.name Test",
            "ALLOW_GIT_IDENTITY_WRITE=0 " + G + "user.name Test",
        ):
            with self.subTest(command=command):
                self.assertIn("ALLOW_GIT_IDENTITY_WRITE=1", run(command))

    def test_an_override_on_another_command_does_not_count(self):
        self.assertTrue(run("ALLOW_GIT_IDENTITY_WRITE=1 git status; " + G + "user.name T"))

    def test_the_message_names_the_key_and_the_remedy(self):
        reason = run(G + "user.email t@example.com")
        self.assertIn("`user.email`", reason)
        self.assertIn("git -c user.name=", reason)
        self.assertNotIn("{", reason)


class Allows(unittest.TestCase):
    def test_each_form(self):
        for command in (
            G + "user.name",
            G + "--get user.name",
            G + "user.name 2>/dev/null",
            G + "user.name 2>&1",
            G + "user.name > /tmp/x",
            'name="$(' + G + 'user.name 2>/dev/null)"',
            "XDG_CONFIG_HOME=/tmp/x " + G + "user.name Test",
            "env -i HOME=/tmp/x " + G + "user.name Test",
            "HOME=/tmp/git " + G + "user.name Test",
            "GIT_CONFIG_GLOBAL=/tmp/cfg/git " + G + "user.name Test",
            "GIT_BIN=/usr/bin/git HOME=/tmp/x " + G + "user.name Test",
            "env -u GIT_DIR HOME=/tmp/x " + G + "user.name Test",
            G + "--get-all user.name",
            G + "--list",
            G + "-l",
            G + "--edit",
            "git config get --global user.name",
            "git config list --global",
            "git config --global --help",
            G + "init.defaultBranch main",
            G + "--unset core.pager",
            G + "alias.user.name x",
            G + "username x",
            "git config user.name Test",
            "git -C /tmp/x config user.name Test",
            "git config --local user.name Test",
            "git config --file /tmp/x/cfg user.name Test",
            "git -c user.name=Test -c user.email=t@example.com commit -m x",
            "GIT_AUTHOR_NAME=Test git commit -m x",
            "HOME=/tmp/x " + G + "user.name Test",
            "GIT_CONFIG_GLOBAL=/tmp/x/cfg " + G + "user.name Test",
            "ALLOW_GIT_IDENTITY_WRITE=1 " + G + "user.name Test",
            "echo 'git config --global user.name Test'",
            "git commit -m 'explain git config --global user.name x'",
            "grep -rn 'config --global user.name' .",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(command), "")

    def test_non_shell_tool_and_bad_input(self):
        self.assertEqual(run(G + "user.name T", tool="Read"), "")
        for raw in ("not json", "[]", "{}", '{"tool_name": "Bash", "tool_input": null}'):
            with self.subTest(raw=raw):
                self.assertEqual(run("", raw=raw), "")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
