#!/usr/bin/env python3
"""Test the no-wait-for-hosted-minutes guard (Ezra, 2026-12-25, ai-config#7500).

Run: python3 hooks/test-no-wait-for-hosted-minutes.py hooks/no-wait-for-hosted-minutes.py
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-wait-for-hosted-minutes.py")
TAG = "[hook: no-wait-for-hosted-minutes]"
POST = "mcp__hearthbot__post_message"
LATER = "mcp__claude-code-remote__send_later"

DENIED = [
    "The setup check is waiting for Actions minutes.",
    "This PR is blocked on GitHub-hosted minutes, so nothing to do now.",
    "I'll rerun the job once the hosted minutes reset on January 1.",
    "Hosted minutes reset January 1, and I'll rerun it after that.",
    "The render has to wait until the billing cycle resets.",
    "I'll merge it after the next billing month starts.",
    "The macOS job is on hold until the minutes come back.",
    "It is done except one check.\nThat check waits for CI minutes to return.",
    "- Moved the R check to the cluster.\n- The macOS job waits for Actions minutes.",
    "I moved the R check to the cluster. The macOS job waits for Actions minutes.",
    "I'll run it on private-runner when the Actions minutes reset.",
    "Once the hosted minutes reset, I'll move it to the cluster.",
    "It runs on private-runner once the Actions minutes reset.",
    "The hosted minutes ran out, so wait until they reset.",
    "The hosted minutes ran out, so the job waits for Actions minutes.",
]
PASSED = [
    "Nothing is waiting for Actions minutes now.",
    "Never wait for GitHub minutes: move the job.",
    "I moved it instead of waiting for hosted minutes.",
    "The hosted minutes ran out, so I moved the job to the cluster.",
    "When the hosted minutes ran out, the setup job failed.",
    "The check waits for Actions minutes, so I moved it to private-runner.",
    "Note that nothing waits for Actions minutes.",
    "The hosted minutes ran out. I'll post the results when they are ready.",
    "The job was waiting for Actions minutes. It now runs on private-runner.",
    "The check waits for Actions minutes. It runs on private-runner.",
    "The check waits for Actions minutes. I reran it on private-runner.",
    "I'll check again in 20 minutes, once CI finishes.",
    "Wait 5 minutes after CI returns.",
    "Your rule says \"never wait for github minutes\", and I added it.",
    "The hook denies `waiting for Actions minutes`.",
    "CI takes about 25 minutes, and I'll merge when it returns clean.",
    "The private repos have 3,000 included minutes a month.",
    "I'll look when the review is done.",
]


def decision(tool, inp):
    done = subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps({"tool_name": tool, "tool_input": inp}),
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if not done.stdout.strip():
        return ""
    spec = json.loads(done.stdout)["hookSpecificOutput"]
    if TAG not in spec["permissionDecisionReason"]:
        return "untagged"
    return spec["permissionDecision"]


def main():
    passes = failures = 0

    def check(ok, label):
        nonlocal passes, failures
        print(("PASS: " if ok else "FAIL: ") + label)
        if ok:
            passes += 1
        else:
            failures += 1

    for text in DENIED:
        check(decision(POST, {"text": text}) == "deny", "denied: " + text[:70])
    for text in PASSED:
        check(decision(POST, {"text": text}) == "", "passes: " + text[:70])

    note = DENIED[2]
    for tool in ("message_coordinator", "message_thread", "edit_message",
                 "update_progress_checklist"):
        check(decision("mcp__hearthbot__" + tool, {"text": note}) == "deny",
              tool + " is covered")
    own = {"message": note, "initiation": "own_followup"}
    check(decision(LATER, own) == "deny", "an own reminder is denied")
    check(decision("mcp__Claude_Code_Remote__send_later", own) == "deny",
          "the server's other spelling is covered")
    check(decision("mcp__claude-code-remote__create_trigger",
                   {"name": "x", "prompt": note, "initiation": "own_initiative"})
          == "deny", "a scheduled task's prompt is read")
    updated = "mcp__claude-code-remote__update_trigger"
    check(decision(updated, {"prompt": note, "initiation": "own_initiative"})
          == "deny", "an edited scheduled task's prompt is read")
    check(decision(updated, {"prompt": note, "initiation": "human_request"}) == "",
          "an edit the person asked for passes")
    check(decision(LATER, {"message": note, "initiation": "human_request"}) == "",
          "a reminder the person asked for passes")
    check(decision(POST, {"text": note, "initiation": "human_request"}) == "deny",
          "that release does not reach a post")
    check(decision("Bash", {"command": note, "text": note}) == "",
          "another tool is ignored")

    bad = subprocess.run([sys.executable, HOOK], input="not json",
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace")
    check(bad.returncode == 0 and not bad.stdout.strip(),
          "an unreadable payload fails open")

    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
