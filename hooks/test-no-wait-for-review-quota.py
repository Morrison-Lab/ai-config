#!/usr/bin/env python3
"""Test the no-wait-for-review-quota guard (Ezra, 2026-12-26, ai-config#7582).

Run: python3 hooks/test-no-wait-for-review-quota.py hooks/no-wait-for-review-quota.py
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-wait-for-review-quota.py")
TAG = "[hook: no-wait-for-review-quota]"
POST = "mcp__hearthbot__post_message"
LATER = "mcp__claude-code-remote__send_later"

DENIED = [
    "mds#1049 is parked until the OpenCode reset.",
    "OpenCode hit its limit. I will wait for the reset. CI was clean.",
    "OpenCode is limited. Parked until Monday.",
    "OpenCode hit its limit. Waiting for the OpenCode reset because the Claude review is still pending.",
    "OpenCode hit its limit, so the read is deferred until Monday.",
    "After the OpenCode reset, I need to wait for the review.",
    "After the OpenCode reset, we need to rerun it.",
    "After the OpenCode reset, I needed to wait for the review.",
    "After the OpenCode reset, I planned to wait for the review.",
    "OpenCode hit its limit. I'll park this since OpenCode resets tomorrow.",
    "OpenCode hit its limit. I'll wait because OpenCode resets Monday.",
    "OpenCode hit its limit. I will wait until OpenCode resets the limit.",
    "OpenCode hit its limit. I will wait until OpenCode resets its weekly quota.",
    "The hook denies waiting and I'll wait until the OpenCode reset.",
    "This blocks waiting, so park it until the OpenCode reset.",
    "OpenCode is throttled, so I'll revisit next week.",
    "Waiting for OpenCode Go's weekly limit to reset.",
    "I'll get the non-Claude read once OpenCode resets on Monday.",
    "OpenCode resets Monday, and I'll run the read after that.",
    "The cross-model review is blocked until the quota refills.",
    "The PR is on hold until the OpenCode usage limit lifts.",
    "iceman hit its limit, so the merge waits until the next window.",
    "I'll post the waiver once OpenCode resets.",
    "The merge is ready.\nIt waits for the OpenCode quota to come back.",
    "- Fixed the nit.\n- The read waits until OpenCode is back.",
    "GoUsageLimitError again, so I'll check back when the weekly limit resets.",
    "OpenCode Go is at its weekly limit. Parked until the reset.",
    "OpenCode Go hit its usage limit.\nI'll finish this after it resets.",
    "Waiting on OpenCode quota.",
    "Blocked on the OpenCode usage limit.",
    "Holding for the OpenCode reset.",
    "OpenCode Go is at its weekly limit; I'll retry Monday.",
    "Waiting for OpenCode to reset. I merged main into it.",
    "Waiting for the OpenCode reset, since it has not reviewed the head.",
    "Waiting for the OpenCode reset. I got the go-ahead to do it.",
    "Waiting for the Ollama Cloud limit to reset.",
    "Parked until Cursor's usage resets.",
    "OpenCode Go hit GoUsageLimitError. Waiting.",
    "OpenCode at limit. Parked.",
    "OpenCode Go is rate limited; I'll rerun the review later.",
    "OpenCode Go hit its limit. Will try again in a few hours.",
    "OpenCode Go hit its weekly limit; the review is queued for the reset.",
    "OpenCode Go quota exhausted. Parked until Monday.",
    "The policy denies waiting, but I'm parked until the OpenCode reset.",
    "OpenCode is at its limit. I will retry the OpenCode read tomorrow.",
    "OpenCode is at its limit, so I'm waiting until Monday.",
]
PASSED = [
    "Nothing waits for the OpenCode reset now.",
    "Never wait for an OpenCode reset: take the next route.",
    "OpenCode was at its limit, so I posted the waiver and an adversarial review.",
    "OpenCode hit its weekly limit. I used the waiver on the head.",
    "Waiting for the OpenCode reset is not allowed. The waiver is posted.",
    "OpenCode Go is at its limit; the PR was reviewed by an adversarial subagent instead of waiting.",
    "When OpenCode hit its limit, the read failed.",
    "OpenCode's weekly limit resets Monday.",
    "I'll check CI again once the render returns.",
    "Your rule says \"never wait for an opencode reset\", and I added it.",
    "The hook denies `parked until the OpenCode reset`.",
    "The review is done, and I'll merge when CI returns clean.",
    "The adversarial review waived nothing; the merge still needs mwc.",
    "The OpenCode read was clean; I'll merge when CI returns.",
    "OpenCode returned CLEAN, and I'll post the result after the render is back.",
    "I'll merge once OpenCode returns a clean verdict.",
    "When the OpenCode review returns, I'll address the findings.",
    "The merge waits until the OpenCode check is back.",
    "Waiting until the Gemini read is back.",
    "Once I push, the OpenCode verdict resets and I'll ask again.",
    "I force-reset the branch after the OpenCode finding.",
    "OpenCode resets Monday; I'm using Argon now rather than wait until then.",
    "I won't wait until OpenCode resets.",
    "OpenCode resets Monday; after one pass of the ladder I'm posting the waiver.",
    "Don't park PRs until the quota resets.",
    "Waiting for the OpenCode read on the new head.",
    "The merge waits until the Claude reviewer's quota resets.",
    "Claude usage limit hit; merge waits for the reviewer quota to reset.",
    "Waiting on the GitHub API rate limit to reset.",
    "Blocked on a GitHub API rate limit; retrying in a minute.",
    "#12 is blocked on the size limit; I'll split it.",
    "OpenCode flagged one nit; after fixing it I reset the branch to origin/main.",
    "The OpenCode read was clean, so I'll merge once CI is green and the reset is pushed.",
    "pds#700 edits the limit theorems page. I'll post the preview link after it resets the figure cache.",
    "Waiting on CI; the Cursor position resets after each keypress, which the new test covers.",
    "No PR is waiting for the OpenCode reset.",
    "None of my PRs are waiting on the OpenCode reset.",
    "I stopped waiting for the OpenCode reset.",
    "OpenCode Go read: VERDICT CLEAN. Merging once CI is green.",
    "The OpenCode Go weekly limit was hit at 14:00, so I posted the waiver.",
    "OpenCode answered with its usage limit, so I'm using the waiver.",
    "OpenCode returned a GoUsageLimitError. Then I ran an adversarial subagent review.",
    "The OpenCode quota is fine; I'll merge after CI finishes.",
    "OpenCode Go was at its weekly limit, so I posted the waiver and an adversarial review. CI is still running; I'll check back later.",
    "I ran the adversarial review because OpenCode hit its quota. I'll re-run the flaky test tomorrow.",
    "Status: cross-model review done with Argon. GitHub API rate limit hit; I'll retry later.",
    "Codex usage report: CI pending, I'll retry the deploy later if the flaky test fails.",
    "Waiting on the Claude review quota; the OpenCode read was clean.",
    "OpenCode is back; I'll merge after CI returns.",
    "OpenCode is back, then I'll run the read.",
    "Waiting for the OpenCode reset is not allowed.",
    "After the OpenCode reset, I took the read.",
    "OpenCode read clean. Waiting on the GitHub API rate limit to reset.",
    "After the OpenCode reset, I checked the result.",
    "OpenCode comes back, then I'll run the read.",
    "OpenCode is at its weekly limit. CI is green until next week.",
    "Waiting for OpenCode to reset the figure cache.",
    "After the OpenCode reset, I confirmed the verdict.",
    "Waiting for the OpenCode reset is disallowed.",
    "Waiting for the OpenCode reset isn't permitted.",
    "OpenCode is at its limit. CI is green until Monday.",
    "OpenCode hit its limit, so I switched to OpenRouter instead. I'll merge when CI returns.",
    "OpenCode read clean. The Claude review hit its usage limit, so the merge waits until it resets.",
    "The cross-model read was clean. Holding for the Claude review, which hit its quota and resets at 5pm.",
    "I added a hook that denies waiting until the OpenCode reset.",
    "The hook now blocks posts that park work until the OpenCode quota resets.",
    "After the OpenCode reset this morning, I ran the read and it was clean.",
    "Once OpenCode's weekly limit reset, the read came back clean.",
    "The OpenCode usage limit resets Monday; until then the waiver covers the read.",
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

    note = DENIED[0]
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
    check(decision(LATER, {"message": note, "initiation": "human_schedule"}) == "",
          "a reminder on the person's schedule passes")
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
