#!/usr/bin/env python3
"""Tests for remind-conflicts-after-merge.py (ai-config#7441)."""
import json
import os
import subprocess
import sys
import unittest

HOOK = os.path.join(os.path.dirname(os.path.realpath(__file__)), "remind-conflicts-after-merge.py")


def event(outcome="merged", pr="Morrison-Lab/rme#1700"):
    return ('<wake reason="external-event"><event source="github" kind="pull_request.closed">\n'
            f'    {{"outcome":"{outcome}","pr":"{pr}"}}\n  </event></wake>')


def run(payload):
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    proc = subprocess.run([sys.executable, HOOK], input=raw, capture_output=True, encoding="utf-8", timeout=30)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)["hookSpecificOutput"] if proc.stdout.strip() else None


def prompt(text):
    return run({"hook_event_name": "UserPromptSubmit", "prompt": text})


def tool(name, response):
    return run({"hook_event_name": "PostToolUse", "tool_name": name, "tool_response": response})


class Test(unittest.TestCase):
    def test_a_merge_notice_in_the_prompt_reminds(self):
        out = prompt(event())
        self.assertEqual(out["hookEventName"], "UserPromptSubmit")
        self.assertIn("Morrison-Lab/rme#1700 merged", out["additionalContext"])

    def test_a_merge_notice_in_read_notifications_reminds(self):
        for response in (event(), [{"type": "text", "text": event()}], {"output": json.dumps({"body": event()})}):
            with self.subTest(response=response):
                out = tool("ReadNotifications", response)
                self.assertEqual(out["hookEventName"], "PostToolUse")
                self.assertIn("rme#1700", out["additionalContext"])

    def test_each_merge_is_named_once(self):
        text = prompt(event() + event() + event(pr="Morrison-Lab/lds#5"))["additionalContext"]
        self.assertEqual(text.count("rme#1700"), 1)
        self.assertIn("in Morrison-Lab/rme, Morrison-Lab/lds", text)

    def test_silent_cases(self):
        self.assertIsNone(prompt(event(outcome="closed")))
        self.assertIsNone(prompt("rme#1700 merged, what is next?"))
        self.assertIsNone(tool("Bash", event()))
        self.assertIsNone(run("not json"))
        self.assertIsNone(run("[]"))


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
