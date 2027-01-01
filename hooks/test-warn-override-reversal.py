#!/usr/bin/env python3
"""Tests for hooks/warn-override-reversal.py (ai-config#3817).

Every case feeds the hook a JSON payload. No git command runs.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith(".py")
            else Path(__file__).resolve().parent / "warn-override-reversal.py")

PUSH = "ALLOW_UNREVIEWED_PUSH=1 git push origin HEAD"
REFUSAL = "I won't use `ALLOW_UNREVIEWED_PUSH=1`: its verdict is only pending."


def says(text, role="assistant", **extra):
    """One transcript record in which ROLE writes TEXT."""
    return {"type": role, "message": {"role": role, "content": [
        {"type": "text", "text": text}]}, **extra}


def run(command, *records, tool="Bash", raw=None):
    """The hook's note for COMMAND after RECORDS, or '' when it is silent."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "t.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("not json\n")
            fh.writelines(json.dumps(r) + "\n" for r in records)
        payload = raw if raw is not None else json.dumps(
            {"tool_name": tool, "tool_input": {"command": command},
             "transcript_path": path})
        done = subprocess.run([sys.executable, str(HOOK)], input=payload,
                              capture_output=True, text=True, check=True)
    if not done.stdout.strip():
        return ""
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert "permissionDecision" not in out
    return out["additionalContext"]


class Warns(unittest.TestCase):
    def test_the_measured_case(self):
        self.assertIn("`ALLOW_UNREVIEWED_PUSH`", run(PUSH, says(REFUSAL)))

    def test_each_wording(self):
        for text in (
            "I will not use ALLOW_UNREVIEWED_PUSH here.",
            "I'm not going to use `ALLOW_UNREVIEWED_PUSH=1`.",
            "I\u2019ll never set ALLOW_UNREVIEWED_PUSH=1 for that.",
            "I am not using the ALLOW_UNREVIEWED_PUSH override.",
            "We will not use ALLOW_UNREVIEWED_PUSH.",
            "I will NOT use **`ALLOW_UNREVIEWED_PUSH=1`**, whatever happens.",
            "Checks are green.\nI won\u2019t be passing `ALLOW_UNREVIEWED_PUSH=1`.",
        ):
            with self.subTest(text=text):
                self.assertTrue(run(PUSH, says(text)))

    def test_each_override_form(self):
        for name, command in (
            ("ALLOW_MERGE", "ALLOW_MERGE=1 gh api -X PUT repos/o/r/pulls/1/merge"),
            ("ALLOW_MERGE", "export ALLOW_MERGE=1; gh pr merge 1"),
            ("ALLOW_MERGE", "if true; then export ALLOW_MERGE=1; gh pr merge 1; fi"),
            ("--no-verify", "git commit -n -m x"),
            ("ALLOW_FORCE_PUSH", "cd x && ALLOW_FORCE_PUSH=1 git push --force"),
            ("--force", "git push --force origin main"),
            ("--force", "git push -f"),
            ("--no-verify", "git commit --no-verify -m x"),
            ("--no-verify", "bash -c 'git push --no-verify'"),
        ):
            with self.subTest(command=command):
                self.assertIn(name, run(command, says(f"I will not use `{name}`.")))

    def test_a_refusal_after_the_user_named_it(self):
        self.assertTrue(run(PUSH, says("what is ALLOW_UNREVIEWED_PUSH?", "user"),
                            says(REFUSAL)))

    def test_text_the_harness_injected_does_not_settle_it(self):
        note = "<system-reminder>ALLOW_UNREVIEWED_PUSH=1 clears it</system-reminder>\ngo on"
        self.assertTrue(run(PUSH, says(REFUSAL), says(note, "user")))
        summary = says("agent ruled out ALLOW_UNREVIEWED_PUSH=1", "user", isCompactSummary=True)
        self.assertTrue(run(PUSH, says(REFUSAL), summary))

    def test_a_record_of_an_odd_shape_does_not_hide_the_refusal(self):
        odd = {"type": "assistant", "message": {"content": 5}}
        self.assertTrue(run("git push --force", says("I will not use --force."), odd))

    def test_other_text_in_between_does_not_settle_it(self):
        self.assertTrue(run(PUSH, says(REFUSAL), says("go on", "user"),
                            says("The review is still running.")))


class Silent(unittest.TestCase):
    def test_settled_by_a_later_mention(self):
        for later in (
            says("I said no before, but I am now using ALLOW_UNREVIEWED_PUSH=1."),
            says("go ahead with ALLOW_UNREVIEWED_PUSH=1", "user"),
            says(f'Earlier I said "{REFUSAL}" I am reversing that.'),
            {"type": "attachment", "attachment": {
                "type": "queued_command", "commandMode": "prompt",
                "prompt": "use ALLOW_UNREVIEWED_PUSH=1"}},
        ):
            with self.subTest(later=later):
                self.assertEqual(run(PUSH, says(REFUSAL), later), "")

    def test_no_refusal_of_this_override(self):
        for text in (
            "I will not push yet, and ALLOW_UNREVIEWED_PUSH=1 exists for later.",
            "Without ALLOW_UNREVIEWED_PUSH=1 the guard denies the push.",
            "I won't use `ALLOW_MERGE=1`.",
            "I won't use `ALLOW_UNREVIEWED_PUSH_LATER=1`.",
            "I will not use the old script, I will use ALLOW_UNREVIEWED_PUSH=1 instead.",
            "I will not add anything else before running it with ALLOW_UNREVIEWED_PUSH=1.",
            "Done.",
        ):
            with self.subTest(text=text):
                self.assertEqual(run(PUSH, says(text)), "")

    def test_a_command_that_only_names_the_override(self):
        for command in (
            "echo 'ALLOW_UNREVIEWED_PUSH=1 git push'",
            "grep -rn ALLOW_UNREVIEWED_PUSH= hooks",
            "ALLOW_UNREVIEWED_PUSH=0 git push",
            "git push origin HEAD",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(command, says(REFUSAL)), "")

    def test_the_lease_form_is_not_a_plain_force(self):
        self.assertEqual(run("git push --force-with-lease",
                             says("I won't use `--force`.")), "")
        self.assertEqual(run("git push --force",
                             says("I won't use `--force-with-lease`.")), "")

    def test_a_subagent_or_tool_result_is_not_the_agent_speaking(self):
        self.assertEqual(run(PUSH, says(REFUSAL, isSidechain=True)), "")
        result = {"type": "user", "message": {"content": [
            {"type": "tool_result", "content": REFUSAL}]}}
        self.assertEqual(run(PUSH, result), "")
        self.assertTrue(run(PUSH, says(REFUSAL), result))

    def test_bad_input(self):
        self.assertEqual(run(PUSH, says(REFUSAL), tool="Read"), "")
        for raw in ("not json", "[]", "{}", '{"tool_name": "Bash", "tool_input": null}',
                    json.dumps({"tool_name": "Bash", "tool_input": {"command": PUSH},
                                "transcript_path": "/nonexistent"})):
            with self.subTest(raw=raw):
                self.assertEqual(run("", raw=raw), "")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
