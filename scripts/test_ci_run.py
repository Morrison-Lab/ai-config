#!/usr/bin/env python3
"""Tests for scripts/lib/ci_run.py and its use in hooks/_live.py (ai-config#7907, #7913)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "lib"))

from ci_run import QUIET_IN_CI, QUIET_IN_REVIEW, in_ci, skips  # noqa: E402
from hook_list import read_hook_list  # noqa: E402

# Lines of gha's review prompt (claude-code-review action), the "user" message of a review run.
REVIEW_PROMPT = """labeled alternative, e.g. **Blocked on human review** for an
escalated impasse). State this status explicitly even when there
are no new findings, "no new findings" or "looks good" can
explain the verdict, but it doesn't substitute for it; the
explicit status line must still be present and unambiguous at a
glance.
"""
# With the lines that review-guidance.txt adds to that prompt, each reminder below fires.
TEMPLATE = REVIEW_PROMPT + """
takes a picture of it when webshot2 is installed. Do not flag a
file that carries `<!-- static-version: reason -->` with a reason
that holds, such as a figure whose content is the interaction
itself.
"""
# Replies shaped like posted reviews that these two hooks stopped.
MISSING_TOOL = "I did not run the suite because pytest is not installed.\n\n### Verdict\n\nClean."
STATUS = "All checks pass on #7.\n\n### Verdict\n\nClean."
# Replies like the ones posted after the review of UCD-SERG/ucd-serg.github.io#126,
# worded so that the admission matcher still reads them as admissions.
SELF_CHECK = ("### Verdict\n\nClean.\n\nShould I have asked myself this? No: the prompt was a "
              "review request, and it hid a choice that I should have surfaced before acting.")
FALSE_POSITIVE = "This is a false positive: the reply says that I made a mistake in the count."
UNTRUE = "No response requested."


FAILED_CALL = [
    {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "make docs"}}]}},
    {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "a", "is_error": True,
         "content": "Exit code 2\nmake: *** No rule to make target 'docs'."}]}},
]


def launch(hook, event, reply=None, actions="true", root=ROOT, prompt=REVIEW_PROMPT, review=""):
    """What HOOK prints when hooks.json starts it on EVENT, in an Actions run or not."""
    with tempfile.TemporaryDirectory() as home:
        records = [{"type": "user", "message": {"role": "user", "content": prompt}}]
        payload = {"hook_event_name": event, "session_id": "s1", "cwd": home,
                   "transcript_path": os.path.join(home, "t.jsonl")}
        if event == "PreToolUse":
            records += FAILED_CALL
            payload.update(tool_name="Bash", tool_input={"command": "make html"})
        elif reply is None:
            payload["prompt"] = prompt
        else:
            records.append({"type": "assistant", "message": {
                "role": "assistant", "content": [{"type": "text", "text": reply}]}})
            payload.update(last_assistant_message=reply, stop_hook_active=False)
        with open(payload["transcript_path"], "w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(record) + "\n" for record in records)
        # A review run is no project thread, whatever session runs this test.
        env = {name: value for name, value in os.environ.items()
               if not name.startswith(("CLAUDE", "AI_CONFIG", "ALLOW_"))}
        env.update(GITHUB_ACTIONS=actions, AI_CONFIG_REVIEW_RUN=review, HOME=home, TMPDIR=home,
                   AI_CONFIG_STOP="1" if event == "Stop" else "")
        done = subprocess.run(
            [sys.executable, "-X", "utf8", os.path.join(root, "hooks", "_live.py"), hook],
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

    def test_a_failed_command_draws_no_ums_remark(self):
        hook = "remind-ums-on-trigger-events.py"
        self.assertIn("UMS", launch(hook, "PreToolUse", actions=""))
        self.assertEqual(launch(hook, "PreToolUse"), "")

    def test_only_the_listed_events_are_skipped(self):
        def skipped(event):
            return skips("require-self-question-check.py",
                         json.dumps({"hook_event_name": event}).encode())
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}):
            self.assertTrue(skipped("UserPromptSubmit"))
            self.assertFalse(skipped("PreToolUse"))
            self.assertFalse(skipped("PostToolUse"))

    def test_a_hook_runs_when_the_list_cannot_be_read(self):
        with tempfile.TemporaryDirectory() as root:
            os.mkdir(os.path.join(root, "hooks"))
            shutil.copy(os.path.join(ROOT, "hooks", "_live.py"), os.path.join(root, "hooks"))
            with open(os.path.join(root, "hooks", "remind-ums-after-error.py"), "w",
                      encoding="utf-8") as fh:
                fh.write("print('ran')")
            self.assertEqual(
                launch("remind-ums-after-error.py", "UserPromptSubmit", root=root), "ran")

    def test_every_listed_event_has_a_registration(self):
        registered = {}
        for name in ("hooks.json", "run-all.json"):
            listed = read_hook_list(os.path.join(ROOT, "hooks", name))
            for event, groups in listed.get("hooks", listed).items():
                for group in groups:
                    for entry in group["hooks"]:
                        registered.setdefault(entry["script"], set()).add(event)
        for hook, events in [*QUIET_IN_CI.items(), *QUIET_IN_REVIEW.items()]:
            with self.subTest(hook=hook):
                self.assertLessEqual(events, registered.get(hook, set()))


class QuietInReview(unittest.TestCase):
    """Hooks that only the review job skips: the `@claude` bot keeps them."""

    def check(self, hook, event, spoken, **case):
        with self.subTest(hook=hook):
            for elsewhere in ({"actions": ""}, {"actions": "false", "review": "true"}, {"review": "false"}, {}):
                self.assertIn(spoken, launch(hook, event, **case, **elsewhere), elsewhere)
            self.assertEqual(launch(hook, event, **case, review="true"), "")

    REMINDERS = {
        "remind-extend-open-list.py": "non-exhaustive",
        "remind-record-standing-guidance.py": "Standing-guidance reminder",
        "remind-start-or-file-on-question.py": "File-only reminder",
        "remind-treat-wording-as-draft.py": "Hedged-wording reminder",
    }
    STOPS = {"flag-tool-gap-handling.py": MISSING_TOOL, "remind-mergeability-on-status.py": STATUS}

    def test_the_template_draws_no_reminder(self):
        for hook, spoken in self.REMINDERS.items():
            self.check(hook, "UserPromptSubmit", spoken, prompt=TEMPLATE)

    def test_a_review_is_not_stopped_for_work_that_does_not_fit_it(self):
        for hook, reply in self.STOPS.items():
            self.check(hook, "Stop", '"block"', reply=reply)

    def test_the_list_holds_only_the_hooks_tested_here(self):
        self.assertEqual(set(QUIET_IN_REVIEW), {*self.REMINDERS, *self.STOPS})

    def test_the_review_job_skips_the_self_checks_too(self):
        self.assertEqual(
            launch("remind-ums-after-error.py", "Stop", SELF_CHECK, review="true"), "")

    def test_a_check_on_the_reply_itself_still_runs(self):
        self.assertIn('"block"', launch("no-placeholder-reply.py", "Stop", UNTRUE, review="true"))


if __name__ == "__main__":
    unittest.main()
