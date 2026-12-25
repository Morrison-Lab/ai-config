#!/usr/bin/env python3
"""Tests for hooks/no-stepwise-approval-ask.py (ai-config#4726, ai-config#6881).

Run: python3 hooks/test-no-stepwise-approval-ask.py [hooks/no-stepwise-approval-ask.py]
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), "no-stepwise-approval-ask.py")
POST = "mcp__hearthbot__post_message"

# (name, tool, text, should_deny)
CASES = [
    ("reply yes to re-upload", POST, "Reply `yes` to re-upload the corrected key.", True),
    ("say approve and I will replace", POST, "Say approve and I will replace the PDF in Canvas.", True),
    ("type okay to continue", POST, "Type okay to continue with the upload.", True),
    ("shall I re-upload", POST, "The key changed. Shall I re-upload it?", True),
    ("want me to replace", POST, "Do you want me to replace the posted file?", True),
    ("can I repost", POST, "Can I repost the announcement with the fix?", True),
    ("plain mwc ask", POST, "Type `mwc` to merge them.", False),
    ("replace a variable name", POST, "Should I replace this variable name with a clearer one?", False),
    ("replace deprecated calls", POST, "Do you want me to replace the deprecated function calls?", False),
    ("re-run tests", POST, "Should I re-run the test suite to confirm?", False),
    ("overwrite config", POST, "Can I overwrite the old config file with this one?", False),
    ("resend an email", POST, "Should I resend the review request email?", False),
    ("repost a meme", POST, "Can I repost this meme in the channel?", False),
    ("re-upload the key", POST, "Shall I re-upload the corrected key?", True),
    ("past tense report", POST, "I re-uploaded the corrected key and replaced the old file.", False),
    ("reply if you disagree", POST, "Reply if you disagree; otherwise it stays as posted.", False),
    ("one-line covering ask", POST, "Say `mwc` and I merge all three; nothing else is waiting on you.", False),
    ("yes as an ordinary word", POST, "Yes, the key was posted and the replacement is live.", False),
    ("unrelated tool", "Bash", "Shall I re-upload it?", False),
    ("no text", POST, None, False),
    # ai-config#6881: a grant he gave is never asked for twice. The first is the post he answered.
    ("the incident", POST, "Please send your merge grant for this PR again, worded as before.", True),
    ("resend your approval", POST, "The thread can't see it. Resend your approval there.", True),
    ("retype mwc", POST, "Could you retype `mwc` in this thread?", True),
    ("type mwc again", POST, "The first one was not read, so please type **mwc** once again.", True),
    ("relayed through the coordinator", "mcp__hearthbot__message_coordinator",
     "Ask Ezra to repeat his go-ahead for the push.", True),
    ("relayed to another session", "mcp__claude-code-remote__send_message",
     "Tell him to send the grant again.", True),
    ("in a new session's brief", "mcp__claude-code-remote__create_session",
     "Start by asking Ezra to send the grant again.", True),
    ("in the other spelling of that tool", "mcp__Claude_Code_Remote__create_session",
     "Tell Ezra to repeat the merge approval.", True),
    ("once more", POST, "Please send your approval once more.", True),
    ("on a card", "mcp__hearthbot__request_decision", "Repeat your merge approval?", True),
    ("a first ask", POST, "Type `mwc` to merge it.", False),
    ("no need to", POST, "You do not need to type mwc again.", False),
    ("stating the rule", POST, "Never ask Ezra to repeat a grant.", False),
    ("a new head's own line", POST, "The head moved, so type `mwc lds 12 3f2a91c` again.", False),
    ("a report", POST, "I passed your grant to the thread, and it merged.", False),
    ("the writer repeats a check", POST, "I will repeat the approval check after the push.", False),
    ("a message again", POST, "Send the file again if it is missing.", False),
    ("a grant of another kind", POST, "The NIH grant page is up again.", False),
    ("the other asks stay limited to replies", "mcp__hearthbot__message_thread",
     "Shall I re-upload the corrected key?", False),
]


def run(tool, text):
    field = {"mcp__claude-code-remote__send_message": "message",
             "mcp__Claude_Code_Remote__create_session": "prompt",
             "mcp__claude-code-remote__create_session": "prompt",
             "mcp__hearthbot__request_decision": "question"}.get(tool, "text")
    payload = {"tool_name": tool, "tool_input": {field: text} if text is not None else {}}
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True)
    return p.returncode, p.stdout


def main():
    fails = 0
    for name, tool, text, deny in CASES:
        rc, out = run(tool, text)
        denied = '"permissionDecision": "deny"' in out
        ok = rc == 0 and denied == deny
        print(("  ok      " if ok else "  FAIL    ") + name)
        fails += 0 if ok else 1
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
    ok = p.returncode == 0 and not p.stdout
    print(("  ok      " if ok else "  FAIL    ") + "fails open on garbage stdin")
    fails += 0 if ok else 1
    total = len(CASES) + 1
    print(f"\n{total - fails}/{total} correct")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
