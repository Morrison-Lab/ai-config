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

    # Review of the first version (ai-config#6565): hand-offs a cue list missed.
    (f"The Mac still needs `{CMD}`.", True, "'still needs' is refused"),
    (f"Try `{CMD}` there.", True, "'try' is refused"),
    (f"Next step for you: {CMD}", True, "'next step for you' is refused"),
    (CMD, True, "a bare command is refused"),
    (f"The Mac still runs the old pin. If you update it ({CMD}) you get the fix.", True,
     "a conditional hand-off is refused"),
    ("Run `/plugin update ai-config` in the Mac app.", True, "the slash form is refused"),
    ("Please add it with `claude plugin marketplace add Morrison-Lab/ai-config`.", True,
     "marketplace add is refused"),

    (f"Updated the plugin on cf463-02 with `{CMD}`; the pin is now ce0ddcd.", False,
     "a past-tense report passes"),
    (f"I ran `{CMD}` on cf463-02; you can see the output above.", False,
     "a report with a reader cue in another clause passes"),
    (f"Ran `{CMD}` on both. You can now start a new session.", False,
     "a report followed by 'you can' passes"),
    (f"Updated on cf463-02: `{CMD}`. Please restart your session to pick it up.", False,
     "a report followed by 'please' passes"),
    (f"Ran on cf463-02:\n\n```\n{CMD}\n```", False, "a fence after 'Ran:' passes"),
    (f"The hook denies a message that says `{CMD}`. You can read the rule.", False,
     "discussing the hook passes"),
    (f"Ezra asked me not to hand over {CMD}; please confirm that is the rule.", False,
     "quoting the request passes"),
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

    for tool in ("mcp__hearthbot__message_coordinator",
                 "mcp__hearthbot__reply", "mcp__hearthbot__edit_message"):
        check(denied(INCIDENT, tool), f"{tool} is covered")
    check(not denied(INCIDENT, "mcp__hearthbot__message_thread"),
          "a brief to another thread is delegation and passes")
    check(denied(f"Run `{CMD}` on the Mac, I updated the XPS."),
          "a report word after the command does not excuse it")
    check(denied(f"See the issue: run `{CMD}` on the Mac.") is False,
          "a discussion word before the command passes (documented limit)")
    check(not denied(INCIDENT, "Bash"), "a non-message tool is ignored")

    asked = transcript("what's the command to update the plugin?")
    check(not denied(INCIDENT, path=asked), "the person asking for the command releases it")
    howto = transcript("how do I update the plugin on the Mac?")
    check(not denied(INCIDENT, path=howto), "'how do I update' releases it")
    complaint = transcript("why did you give me a command to update the plugin?")
    check(denied(INCIDENT, path=complaint), "a complaint mentioning a command does not release it")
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
