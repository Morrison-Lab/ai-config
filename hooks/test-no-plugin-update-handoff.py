#!/usr/bin/env python3
"""Test the no-plugin-update-handoff guard (ai-config#6565).

Run: python3 hooks/test-no-plugin-update-handoff.py hooks/no-plugin-update-handoff.py
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-plugin-update-handoff.py")

CMD = "claude plugin update ai-config@Morrison-Lab"
INCIDENT = ("The plugin is updated on one of your two computers. On the Mac, "
            f"run `{CMD}` when you get a chance.")

CASES = [
    (INCIDENT, True, "the 2026-12-08 incident is refused"),
    (f"Please run `{CMD}` on the XPS.", True, "'please run' is refused"),
    (f"You'll need to run `{CMD}` and restart.", True, "'you'll need to' is refused"),
    (f"To finish:\n\n```\n{CMD}\n```", True, "a fenced block to paste is refused"),
    (f"Run `{CMD}` on each machine.", True, "a line starting with Run is refused"),
    ("You can run `claude plugin marketplace update Morrison-Lab`.", True,
     "the marketplace command is covered"),
    ("Please run `claude plugin install ai-config@Morrison-Lab`.", True,
     "the install command is covered"),

    (f"Updated the plugin on cf463-02 with `{CMD}`; the pin is now ce0ddcd.", False,
     "a past-tense report passes"),
    ("I ran the plugin update on cf463-02 and the Mac.", False,
     "a report without the command passes"),
    ("Please review the PR when you get a chance.", False, "no plugin command passes"),
    ("Done.", False, "unrelated text passes"),
]


def transcript(user_text):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"type": "user",
                             "message": {"role": "user", "content": user_text}}) + "\n")
    return path


def run(payload):
    return subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                          capture_output=True, text=True)


def denied(text, tool="mcp__hearthbot__post_message", path=""):
    out = run({"tool_name": tool, "tool_input": {"text": text},
               "transcript_path": path}).stdout
    if not out.strip():
        return False
    spec = json.loads(out)["hookSpecificOutput"]
    assert "[hook: no-plugin-update-handoff]" in spec["permissionDecisionReason"]
    return spec["permissionDecision"] == "deny"


def main():
    passes = failures = 0

    def check(ok, label):
        nonlocal passes, failures
        print(("PASS: " if ok else "FAIL: ") + label)
        if ok:
            passes += 1
        else:
            failures += 1

    for text, expected, label in CASES:
        check(denied(text) == expected, label)

    for tool in ("mcp__hearthbot__message_coordinator", "mcp__hearthbot__message_thread",
                 "mcp__hearthbot__reply", "mcp__hearthbot__edit_message"):
        check(denied(INCIDENT, tool), f"{tool} is covered")
    check(not denied(INCIDENT, "Bash"), "a non-message tool is ignored")

    asked = transcript("what's the command to update the plugin?")
    check(not denied(INCIDENT, path=asked), "the person asking for the command releases it")
    other = transcript("merge it")
    check(denied(INCIDENT, path=other), "an unrelated prompt does not release it")
    relayed = transcript("<note>what is the plugin command?</note> ok")
    check(denied(INCIDENT, path=relayed), "a relayed note does not release it")

    bad = subprocess.run([sys.executable, HOOK], input="not json",
                         capture_output=True, text=True)
    check(bad.returncode == 0 and not bad.stdout.strip(), "unreadable payload fails open")

    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
