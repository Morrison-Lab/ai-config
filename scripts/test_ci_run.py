#!/usr/bin/env python3
"""Tests for scripts/lib/ci_run.py and its use in hooks/_live.py (ai-config#7907)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "lib"))

from ci_run import QUIET_IN_CI, in_ci  # noqa: E402
from hook_list import read_hook_list  # noqa: E402

# Lines of gha's review prompt (claude-code-review action), the "user" message of a review run.
REVIEW_PROMPT = """labeled alternative, e.g. **Blocked on human review** for an
escalated impasse). State this status explicitly even when there
are no new findings, "no new findings" or "looks good" can
explain the verdict, but it doesn't substitute for it; the
explicit status line must still be present and unambiguous at a
glance.
"""
# Replies like the ones posted after the review of UCD-SERG/ucd-serg.github.io#126,
# worded so that the admission matcher still reads them as admissions.
SELF_CHECK = ("### Verdict\n\nClean.\n\nShould I have asked myself this? No: the prompt was a "
              "review request, and it hid a choice that I should have surfaced before acting.")
FALSE_POSITIVE = "This is a false positive: the reply says that I made a mistake in the count."
UNTRUE = "No response requested."


def launch(hook, event, reply=None, actions="true"):
    """What HOOK prints when hooks.json starts it on EVENT, in an Actions run or not."""
    with tempfile.TemporaryDirectory() as home:
        records = [{"type": "user", "message": {"role": "user", "content": REVIEW_PROMPT}}]
        payload = {"hook_event_name": event, "session_id": "s1", "cwd": home,
                   "transcript_path": os.path.join(home, "t.jsonl")}
        if reply is None:
            payload["prompt"] = REVIEW_PROMPT
        else:
            records.append({"type": "assistant", "message": {
                "role": "assistant", "content": [{"type": "text", "text": reply}]}})
            payload.update(last_assistant_message=reply, stop_hook_active=False)
        with open(payload["transcript_path"], "w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(record) + "\n" for record in records)
        # A review run is no project thread, whatever session runs this test.
        env = {name: value for name, value in os.environ.items()
               if not name.startswith(("CLAUDE", "AI_CONFIG", "ALLOW_"))}
        env.update(GITHUB_ACTIONS=actions, HOME=home, TMPDIR=home,
                   AI_CONFIG_STOP="1" if event == "Stop" else "")
        done = subprocess.run(
            [sys.executable, "-X", "utf8", os.path.join(ROOT, "hooks", "_live.py"), hook],
            input=json.dumps(payload), capture_output=True, encoding="utf-8", env=env, cwd=home)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


class InCi(unittest.TestCase):
    def test_only_github_actions_true_counts(self):
        for value, expected in (("true", True), ("TRUE ", True), ("false", False), ("", False)):
            with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": value, "CI": "true"}):
                self.assertEqual(in_ci(), expected, value)


class QuietHooks(unittest.TestCase):
    def test_the_review_prompt_draws_no_self_check(self):
        hook = "require-self-question-check.py"
        self.assertIn("Self-question reminder",
                      launch(hook, "UserPromptSubmit", actions=""))
        self.assertEqual(launch(hook, "UserPromptSubmit"), "")

    def test_the_posted_replies_block_no_stop(self):
        for hook in ("remind-ums-after-error.py", "no-mistake-without-a-hook.py"):
            for reply in (SELF_CHECK, FALSE_POSITIVE):
                with self.subTest(hook=hook, reply=reply):
                    self.assertIn('"block"', launch(hook, "Stop", reply, actions=""))
                    self.assertEqual(launch(hook, "Stop", reply), "")

    def test_a_check_on_the_reply_itself_still_runs(self):
        self.assertIn('"block"', launch("no-placeholder-reply.py", "Stop", UNTRUE))

    def test_every_listed_hook_is_registered_at_a_turn_edge(self):
        listed = read_hook_list(os.path.join(ROOT, "hooks", "hooks.json"))["hooks"]
        at_edge = {entry["script"] for event in ("Stop", "UserPromptSubmit")
                   for group in listed[event] for entry in group["hooks"]}
        self.assertEqual(QUIET_IN_CI - at_edge, set())


if __name__ == "__main__":
    unittest.main()
