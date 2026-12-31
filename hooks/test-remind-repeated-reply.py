#!/usr/bin/env python3
"""Tests for remind-repeated-reply.py (ai-config#3883, ai-config#4445)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.realpath(sys.argv.pop(1)) if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "remind-repeated-reply.py")

# One unanswered question in slightly different words, the issue's shape.
ASKS = [
    "The site build is done. Should the solutions page be public, or only shown to "
    "people who are signed in? I need your answer before I can merge.",
    "Still waiting on one thing: should the solutions page be public, or only shown to "
    "people who are signed in? Everything else is finished.",
    "No change since my last note. Should the solutions page be public, or only shown to "
    "people who are signed in? I can merge once you pick.",
]
# Three real replies of one project thread, each a different result.
RESULTS = [
    "All 3 unused rule copies are gone from the AI site: "
    "[wai#347](https://github.com/Morrison-Lab/wai/pull/347) and two more are merged. "
    "Nothing needs you; I'm continuing with the ai-config issues.",
    "The araomm site builds again: [araomm#36](https://github.com/Morrison-Lab/araomm/pull/36) "
    "is merged. Its last open change waits for GitHub-hosted minutes, probably until January 1.",
    "The triage of ai-config's 990 open P2 issues is finished. 231 are closed, 157 moved "
    "to P3, and 570 stay at P2. The result for each issue is in the attached file.",
]
PERSON = '<wake reason="mention"><message trigger="true" from="human" trust="principal">hi</message></wake>'
NOTICE = ("<task-notification><task-id>a1</task-id><status>running</status>"
          "<summary>still running; the result may be interim</summary></task-notification>")
RECAPS = [
    "Wave 6: 3 of 8 pull requests are merged and 5 agents are still running. "
    "Should I merge the parser change before the map change? Not a clean stopping point.",
    "Wave 6 status: 3 of 8 pull requests are merged and 5 agents are still running. "
    "Should I merge the parser change before the map change? Work remains queued.",
]
BOT = '<wake reason="pr"><message from="bot" trust="relay">checks passed</message></wake>'


class RepeatedReply(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = {**os.environ, "TMPDIR": tmp.name, "TEMP": tmp.name, "TMP": tmp.name}
        self.env.pop("AI_CONFIG_NO_REPEATED_REPLY_REMINDER", None)

    def run_hook(self, payload, **env):
        out = subprocess.run(
            [sys.executable, HOOK], input=json.dumps({"session_id": "s", **payload}),
            capture_output=True, text=True, encoding="utf-8", env={**self.env, **env}, check=True)
        self.assertEqual(out.stderr, "")
        return out.stdout

    def post(self, text, **env):
        return self.run_hook({"hook_event_name": "PreToolUse", "tool_input": {"text": text}}, **env)

    def prompt(self, text):
        return self.run_hook({"hook_event_name": "UserPromptSubmit", "prompt": text})

    def test_third_repeat_is_flagged(self):
        self.assertEqual([bool(self.post(t)) for t in ASKS], [False, False, True])

    def test_reminder_only_adds_context(self):
        for text in ASKS[:2]:
            self.post(text)
        out = json.loads(self.post(ASKS[2]))["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", out)
        self.assertIn("update_progress_checklist", out["additionalContext"])

    def test_new_results_pass(self):
        self.assertEqual([self.post(t) for t in RESULTS], ["", "", ""])

    def test_repeat_of_an_older_reply_is_flagged(self):
        for text in (ASKS[0], RESULTS[0]):
            self.post(text)
        self.assertTrue(self.post(ASKS[1]))

    def test_a_person_writing_clears_the_count(self):
        for text in ASKS[:2]:
            self.post(text)
        self.prompt(PERSON)
        self.assertEqual(self.post(ASKS[2]), "")

    def test_an_automated_wake_does_not_clear_it(self):
        for text in ASKS[:2]:
            self.post(text)
        self.prompt(BOT)
        self.assertTrue(self.post(ASKS[2]))

    def test_a_resend_after_a_denial_counts_once(self):
        self.post(ASKS[0])
        self.post(ASKS[0])
        self.assertEqual(self.post(ASKS[1]), "")

    def test_short_replies_pass(self):
        self.assertEqual([self.post(t) for t in ("Merged.", "It is merged.", "It is merged.")], [""] * 3)

    def test_shared_links_do_not_count(self):
        link = "(https://github.com/Morrison-Lab/ai-config/pull/7268)"
        for text in (f"First[a]{link} one two three four five six seven", RESULTS[1]):
            self.post(text)
        self.assertEqual(self.post(f"Other[a]{link} eight nine ten red blue green pink"), "")

    def stop(self, text, **extra):
        return self.run_hook({"hook_event_name": "Stop", "last_assistant_message": text, **extra})

    def test_a_notice_after_two_like_recaps_asks_for_one_line(self):
        for text in RECAPS:
            self.assertEqual(self.prompt(NOTICE), "")
            self.assertEqual(self.stop(text), "")
        out = json.loads(self.prompt(NOTICE))["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "UserPromptSubmit")
        self.assertIn("answer in one line", out["additionalContext"])

    def test_a_notice_behind_the_harness_banner_counts(self):
        for text in RECAPS:
            self.stop(text)
        for before in ("[SYSTEM NOTIFICATION - NOT USER INPUT]\nNo human input.\n\n",
                       "<system-reminder>Use the local time.</system-reminder>\n"):
            with self.subTest(before=before):
                self.assertTrue(self.prompt(before + NOTICE))

    def test_a_one_line_answer_does_not_hide_the_recaps(self):
        for text in (*RECAPS, "Still running.", "The parser agent is still running, and "
                     "nothing has changed since the last notice.",
                     "[a#4445](https://github.com/Morrison-Lab/ai-config/issues/4445) and "
                     "[a#7728](https://github.com/Morrison-Lab/ai-config/pull/7728): both agents are still running."):
            self.stop(text)
        self.assertTrue(self.prompt(NOTICE))

    def test_a_typed_prompt_clears_the_recaps(self):
        for text in RECAPS:
            self.stop(text)
        self.assertEqual(self.prompt("what is <task-notification>?"), "")
        self.assertEqual(self.prompt(NOTICE), "")
        for text in RECAPS:
            self.stop(text)
        self.assertEqual(self.prompt(NOTICE + "\nPlease stop that agent."), "")
        self.assertEqual(self.prompt(NOTICE), "")

    def test_a_reminder_alone_is_no_notice(self):
        for text in RECAPS:
            self.stop(text)
        self.assertEqual(self.prompt("<system-reminder>Use the local time.</system-reminder>"), "")

    def test_a_stop_event_without_the_reply_field_records_nothing(self):
        for text in RECAPS:
            self.run_hook({"hook_event_name": "Stop", "reply": text})
        self.assertEqual(self.prompt(NOTICE), "")

    def test_different_or_short_final_replies_pass(self):
        for pair in (RESULTS[:2], ["Still running."] * 2, RECAPS[:1]):
            with self.subTest(pair=pair):
                self.prompt("go on")
                for text in pair:
                    self.stop(text)
                self.assertEqual(self.prompt(NOTICE), "")

    def test_the_required_stopping_line_does_not_count(self):
        rest = " Not a clean stopping point / work remains queued: session not done; UMS executed."
        news = ("The parser change is merged, and its issue closed by itself. The build of the "
                "site passed on the first try, so the branch is deleted. The map is next.",
                "A test fails on Windows, where the path has a drive letter in front. I moved "
                "the check into a helper and pushed it. Both reviews of that push are running.")
        for lead in ("**Stopping Point**:", "**Stopping Point:**", "Stopping Point:",
                     "- **Stopping Point**:", "## Stopping Point:"):
            with self.subTest(lead=lead):
                self.prompt("go on")
                for text in news:
                    self.stop(f"{text}\n\n{lead}{rest}")
                self.assertEqual(self.prompt(NOTICE), "")
        for text in RECAPS:
            self.stop(f"{text}\n\n**Stopping Point**:{rest}")
        self.assertTrue(self.prompt(NOTICE))

    def test_only_the_last_two_replies_count(self):
        for text in (*RECAPS, RESULTS[0]):
            self.stop(text)
        self.assertEqual(self.prompt(NOTICE), "")

    def test_a_reply_rewritten_for_a_stop_hook_counts_once(self):
        self.stop(RECAPS[0])
        self.stop(RECAPS[1], stop_hook_active=True)
        self.assertEqual(self.prompt(NOTICE), "")

    def test_final_replies_and_posts_are_kept_apart(self):
        for text in ASKS[:2]:
            self.stop(text)
        self.assertEqual(self.post(ASKS[2]), "")

    def test_malformed_input_is_reported_and_passes(self):
        for raw in ("not json", "[]", '{"session_id": "s", "tool_input": "x"}'):
            with self.subTest(raw=raw):
                done = subprocess.run([sys.executable, str(HOOK)], input=raw,
                                      capture_output=True, text=True, encoding="utf-8")
                self.assertEqual((done.returncode, done.stdout), (0, ""))
                self.assertIn("not checking", done.stderr)

    def test_disabled(self):
        for text in ASKS[:2]:
            self.post(text)
        self.assertEqual(self.post(ASKS[2], AI_CONFIG_NO_REPEATED_REPLY_REMINDER="1"), "")


if __name__ == "__main__":
    unittest.main()
