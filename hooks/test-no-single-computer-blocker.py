#!/usr/bin/env python3
"""Tests for hooks/no-single-computer-blocker.py.

Run: python3 hooks/test-no-single-computer-blocker.py [hooks/no-single-computer-blocker.py]
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), "no-single-computer-blocker.py")
POST = "mcp__hearthbot__post_message"
RC = "mcp__hearthbot__start_remote_control"


def rc_call(folder):
    return json.dumps({"message": {"content": [
        {"type": "tool_use", "name": RC, "input": {"folder": folder}}]}})


ASK = json.dumps({"type": "user", "message": {"role": "user", "content": "render it"}})
MAC = rc_call("/Users/ezramorrison/Documents/GitHub")
CF = rc_call("/home/morri313/Documents/GitHub")

# (name, text, transcript lines, should_deny)
CASES = [
    ("blocker after a quoted line", "> earlier note\n\nThe Mac is offline. Waiting on it before I continue.", [], True),
    ("blocker only inside a quoted line", "> The Mac is offline. Waiting on it.\n\nThe run finished.", [], False),
    ("mac closed, waiting", "The MacBook app is closed, so I'm waiting for it to come back online.", [], True),
    ("mac closed, one device tried", "The Mac is offline. Waiting on it before I continue.", [MAC], True),
    ("wait in next sentence", "cf463-02 is unreachable. I will wait until it reconnects.", [], True),
    ("asks to reopen", "The desktop app is closed. Please open the Claude app on the Mac.", [], True),
    ("two devices tried", "The MacBook is offline, waiting on it.", [MAC, CF], False),
    ("no wait", "The MacBook is offline, so I used cf463-02 instead.", [], False),
    ("quoted", 'Ezra wrote "the Mac is offline, waiting for it" earlier.', [], False),
    ("blocker report", "Blocked: the XPS did not pick up, so this is parked.", [], True),
    ("names fallback", "The Mac is offline, blocked there; I fell back to cf463-02 and it served.", [], False),
    ("no other computer", "The Mac is offline and no other computer can run this step; I am blocked.", [], False),
    ("used elsewhere does not bypass", "The Mac is offline and I'm waiting on it. CI used the cached build.", [], True),
    ("generic preview app", "The preview app is closed, waiting for CI.", [], False),
    ("unrelated", "The preview is closed and I am waiting for CI.", [], False),
    ("one computer tried, another named", "The Mac is offline and the XPS did not pick up, so this is parked.", [MAC], False),
    ("a name in backticks", "The Mac is offline and `cf463-02` did not pick up, so this is parked.", [], False),
    ("the down computer in backticks", "`cf463-01` is offline. I am waiting on it.", [], True),
    ("a tried place that is no Remote Control computer",
     "The Mac is offline and a cloud session can't reach the host (403), so this is blocked.", [], False),
    ("the step can run only there", "The Mac is asleep, so this is parked. Nothing else can run it.", [], False),
    ("a reason two sentences later",
     "The Mac is asleep, so this is parked. The step signs the app. No other computer holds the key.", [], False),
    ("a closed issue", "I closed the XPS issue. Waiting on CI for the fix.", [], False),
    ("a closed pull request", "I tested on the Mac and closed the stale PR. Waiting on CI now.", [], False),
    ("a computer that is back", "The Mac was asleep this morning; it is back now. Waiting on your word.", [], False),
    ("a negation", "The Mac is not offline; I'm waiting on the render it is running.", [], False),
    ("a button on a computer", "On the Mac the button is unavailable until you grant it. Please approve the card.", [], False),
    ("a prompt that closed", "The Mac prompt closed before I saw it. Can you open System Settings?", [], False),
    ("down, and waiting for something else", "The Mac is offline. Waiting on CI for the fix.", [], False),
    ("blocked on one", "The Mac is offline, so this is blocked.", [], True),
    ("asks to turn it on", "The Mac's offline. Please turn it on.", [], True),
    ("waiting for nothing named", "The Mac is asleep, so I am waiting.", [], True),
    ("a cloud thread is no second place", "The Mac is offline, so this cloud thread is blocked.", [], True),
    ("a runner that did something else", "The Mac is offline, so this is parked. CI on the runner is green.", [], True),
    ("a file that is only there", "The Mac is asleep, so this is parked. The file is only on that disk.", [], False),
    ("one started, the other named", "The XPS is offline, so this is parked.", [MAC], False),
    ("two others down", "cf463-01 did not pick up and the XPS is offline, so this is parked.", [], False),
    ("a way out only in a quoted line",
     "The Mac is offline, so this is parked.\n\n> no other computer can do it", [], True),
    ("a place in backticks", "The Mac is offline, so this is parked. `csci-lab-head` has no R.", [], False),
    ("a quoted sentence in backticks", "The Mac is offline, so this is parked. `no other computer can do it`", [], True),
    ("a second name only in quotes", 'The Mac is offline, so this is parked. Ezra wrote "use cf463-02".', [], True),
    ("isn't reachable", "The Mac isn't reachable, so this is parked.", [], True),
    ("a cut line in the record", "The Mac is offline, so this is parked.", ['{"start_remote_control', MAC], True),
    ("can't continue", "The Mac is offline. I can't continue.", [], True),
    ("runs once it is back", "The Mac is offline. The render runs once it's back.", [], True),
    ("asks to bring it back", "The Mac is offline. Please bring it back online.", [], True),
    ("runs when the computer is online", "The Mac is offline. The render runs when the Mac is online.", [], True),
    ("a pull request that opens", "The Mac is offline, so I ran CI. I will merge once it's open for review.", [], False),
    ("once something else is back", "The Mac is offline. I will push once CI is back.", [], False),
    ("asks to open it", "The MacBook app is closed. Please open it.", [], True),
    ("asks whether they can start it", "The Mac is offline. Can you start it?", [], True),
    ("turns something into another thing", "The Mac is offline, so I ran CI. I will turn it into an issue.", [], False),
    ("a second place with its error", "The Mac is offline, so this is parked. The cloud session got a 403.", [], False),
    ("a second place that timed out", "The Mac is offline, so this is parked. The runner timed out.", [], False),
    ("not blocked", "The Mac is offline, so this is not blocked.", [], False),
    ("nothing is blocked", "The Mac is offline, but nothing is blocked: CI rendered the PDF.", [], False),
    ("not a blocker", "The Mac is offline. That is not a blocker, since CI rendered the PDF.", [], False),
    ("opens something else", "The Mac is offline, so I rendered in CI and will open it as a draft.", [], False),
    ("fenced", "Example:\n```\nThe Mac is offline, waiting on it\n```\nDone.", [], False),
]


def run(tool, text, lines, in_thread=False):
    """Whether the hook denies TEXT when LINES are in the transcript, or in a project thread's own record."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "s1.jsonl")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join([ASK, *lines]) + "\n")
        payload = {"tool_name": tool, "tool_input": {"text": text}, "session_id": "s1",
                   "transcript_path": "" if in_thread else path}
        env = {key: value for key, value in os.environ.items()
               if key not in ("CLAUDE_CODE_PROJECTS_SESSION", "CLAUDE_CODE_ENTRYPOINT")}
        if in_thread:
            env.update(AI_CONFIG_LEDGER_DIR=folder, CLAUDE_CODE_PROJECTS_SESSION="1")
        result = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), env=env,
                                capture_output=True, encoding="utf-8", check=False)
    return '"deny"' in result.stdout


def main() -> int:
    failures = 0
    for name, text, lines, want in CASES:
        for in_thread in (False, True):
            got = run(POST, text, lines, in_thread)
            if got != want:
                failures += 1
                print(f"FAIL {name} (project thread: {in_thread}): expected deny={want}, got {got}")
    if run("mcp__hearthbot__react", "The Mac is offline, waiting on it.", []):
        failures += 1
        print("FAIL other tool denied")
    bad = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, encoding="utf-8", check=False)
    if bad.stdout or bad.returncode:
        failures += 1
        print("FAIL parse trouble should fail open")
    total = 2 * len(CASES) + 2
    print(f"{total - failures}/{total} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
