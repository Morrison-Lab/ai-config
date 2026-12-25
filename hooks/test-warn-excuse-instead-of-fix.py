#!/usr/bin/env python3
"""Tests for hooks/warn-excuse-instead-of-fix.py (ai-config#6971)."""
import json
import subprocess
import sys
import time
import unittest
from pathlib import Path

HOOK = Path(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith(".py")
            else Path(__file__).resolve().parent / "warn-excuse-instead-of-fix.py")
POST = "mcp__hearthbot__post_message"

# One excuse for each pattern, with words that name the pattern in the warning.
EXCUSES = {
    "I left the typo alone, since a push would restart the checks.": "restarting",
    "I did not fold it in, because it would change the head.": "restarting",
    "Not folding it in, because the head would change and restart checks.": "restarting",
    "The review found one non-blocking issue.": "non-blocking",
    "Two reviewer items are non-blocking.": "non-blocking",
    "I read the comment. It is non-blocking.": "non-blocking",
    "Both failures are pre-existing.": "non-blocking",
    "This cannot be verified from the cloud.": "from here",
    "I couldn\u2019t test the runner from this session.": "from here",
    "The check never matches this case.": "miss the case",
    "The hook doesn't catch that.": "miss the case",
    "I did not read the log, so I cannot say why it failed.": "not read",
    "I haven't checked the page, so I can't tell.": "not read",
    "I had no good reason.": "no cause",
}


def run(tool_input, tool=POST, raw=None):
    """The hook's note for one tool call, or '' when it is silent."""
    payload = raw if raw is not None else json.dumps(
        {"tool_name": tool, "tool_input": tool_input})
    done = subprocess.run([sys.executable, str(HOOK)], input=payload,
                          capture_output=True, text=True, encoding="utf-8", check=True)
    if not done.stdout.strip():
        return ""
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert "permissionDecision" not in out
    return out["additionalContext"]


class Warns(unittest.TestCase):
    def test_each_excuse(self):
        for text, name in EXCUSES.items():
            with self.subTest(text=text):
                self.assertIn(name, run({"text": text}))

    def test_a_promise_or_a_denial_is_no_fix(self):
        for tail in ("I will be fixed on it.", "It is not fixed.", "It isn't tracked.",
                     "It stays unfixed.", "No issue has been filed.",
                     "The issue is not yet filed.", "I haven't yet fixed it.",
                     "I merged it.", "I'm waiting for your reply.",
                     "I never fixed it.", "The page is [here](https://x.org/fixed)."):
            with self.subTest(tail=tail):
                self.assertTrue(run({"text": f"The check never matches this case. {tail}"}))

    def test_a_fix_far_away_does_not_answer_it(self):
        text = ("I fixed the link. The page is live. It has two tabs. "
                "The check never matches this case.")
        self.assertIn("miss the case", run({"text": text}))

    def test_two_excuses_are_both_named(self):
        note = run({"text": "Both failures are pre-existing.\nI had no good reason."})
        self.assertIn("non-blocking", note)
        self.assertIn("no cause", note)

    def test_every_reply_tool_and_a_card(self):
        for tool in ("message_coordinator", "message_thread", "edit_message",
                     "update_message", "reply"):
            with self.subTest(tool=tool):
                self.assertTrue(run({"text": "I had no good reason."},
                                    tool=f"mcp__hearthbot__{tool}"))
        card = {"question": "Merge it?", "options": [
            {"label": "Yes", "consequence": "Two non-blocking findings stay."}]}
        self.assertTrue(run(card, tool="mcp__hearthbot__request_decision"))
        card["options"] = [{"label": "Keep the non-blocking findings", "consequence": "ok"}]
        self.assertTrue(run(card, tool="mcp__hearthbot__request_decision"))


class Silent(unittest.TestCase):
    def test_the_fix_or_the_blocker_is_named(self):
        for text in EXCUSES:
            for tail in ("I fixed it and pushed.", "I filed an issue for it.",
                         "The cause was a stale cache.", "GitHub refused the call.",
                         "It waits for your computer to be on.",
                         "The request was denied.", "The call returned a 403.",
                         "I addressed it.", "I opened an issue.",
                         "See #6971.", "Issue #12 lists it.",
                         "It is [here](https://github.com/o/r/issues/12).",
                         "https://github.com/o/r/issues/12"):
                with self.subTest(text=text, tail=tail):
                    self.assertEqual("", run({"text": f"{text} {tail}"}))

    def test_quotes_and_code(self):
        for text in ('Never write "I had no good reason".',
                     "The phrase `cannot be verified from the cloud` is listed.",
                     "> The check never matches this case.",
                     "```\nBoth failures are pre-existing.\n```"):
            with self.subTest(text=text):
                self.assertEqual("", run({"text": text}))

    def test_plain_reports(self):
        for text in ("The checks restarted and passed.",
                     "The review has no blocking findings.",
                     "I read the log, and the cause is a timeout.",
                     "The check matches every case in the list.",
                     "There is a good reason to wait: the server is down.",
                     "The change keeps the pre-existing layout.",
                     "There are no non-blocking findings.",
                     "I addressed both non-blocking findings in abc1234.",
                     "The hook does not fire on quoted text, by design.",
                     "The check does not read comments.",
                     "Merging main would change the head, so the line needs a new check.",
                     "Pushing this will restart the checks; I'll report when they finish.",
                     "There is no good reason to wait.",
                     "I have not read the log yet; I am reading it now.",
                     "I did not merge it, because the review is still running."):
            with self.subTest(text=text):
                self.assertEqual("", run({"text": text}))

    def test_an_id_is_not_read(self):
        self.assertEqual("", run({"text": "Done.", "message_id": "I had no good reason."}))

    def test_long_input_is_quick(self):
        began = time.monotonic()
        run({"text": "](" * 20000 + " " + "not a/issues/" * 5000})
        self.assertLess(time.monotonic() - began, 5)

    def test_other_tools_and_bad_input(self):
        self.assertEqual("", run({"text": "I had no good reason."}, tool="Bash"))
        for raw in ("not json", "[]", '{"tool_name": "%s", "tool_input": 3}' % POST,
                    '{"tool_name": "%s"}' % POST):
            with self.subTest(raw=raw):
                self.assertEqual("", run(None, raw=raw))


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
