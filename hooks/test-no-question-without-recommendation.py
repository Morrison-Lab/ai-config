#!/usr/bin/env python3
"""Tests for hooks/no-question-without-recommendation.py (ai-config#7762).

Run: python3 hooks/test-no-question-without-recommendation.py [hooks/no-question-without-recommendation.py]
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), "no-question-without-recommendation.py")
POST = "mcp__hearthbot__post_message"
EDIT = "mcp__hearthbot__edit_message"
DEC = "mcp__hearthbot__request_decision"
OPTS = [{"label": "Add the hook"}, {"label": "Skip it"}]

CASES = [
    ("should-we question, no recommendation", POST,
     {"text": "Should we use \\ev or \\E for the expectation?"}, True),
    ("want me to, no recommendation", POST,
     {"text": "I finished the draft. Do you want me to open the PR now?"}, True),
    ("which option, no recommendation", POST,
     {"text": "Two designs fit. Which option do you prefer?"}, True),
    ("edit_message carries the same rule", EDIT,
     {"message_id": "m", "text": "Would you like the long form or the short form?"}, True),
    ("question with I recommend", POST,
     {"text": "Should we use \\ev or \\E? I recommend \\E, because the macros already define it."}, False),
    ("question with I'd go with", POST,
     {"text": "Should I split the PR? I'd go with one PR per page."}, False),
    ("question with my pick", POST,
     {"text": "Which option do you prefer? My pick is the second."}, False),
    ("recommendation tag", POST,
     {"text": "Do you want me to rebase?\n\n\U0001F9ED **RECOMMENDATION**: yes, rebase."}, False),
    ("fact question, which one failed", POST, {"text": "Which one failed?"}, False),
    ("which one should we, no recommendation", POST,
     {"text": "Which one should we keep?"}, True),
    ("short recommendation, I'd wait", POST, {"text": "Should I wait? I'd wait."}, False),
    ("abbreviation does not end a sentence", POST,
     {"text": "Dr. Lee asked for the draft. Should I send it?"}, True),
    ("question ending in ?! still counts", POST,
     {"text": "Should we merge?! Please reply."}, True),
    ("recommend inside a ?! question is not a recommendation", POST,
     {"text": "Should we merge, do you recommend that?!"}, True),
    ("bold-wrapped question still counts", POST,
     {"text": "**Do you want me to open the PR?** It is ready."}, True),
    ("I'd with a non-verb is not a recommendation", POST,
     {"text": "Should I merge? I'd appreciate a reply."}, True),
    ("recommendation as hold off", POST,
     {"text": "Should I merge? The PR is red, so hold off."}, False),
    ("self-check should I have asked", POST,
     {"text": "Should I have asked this myself? Yes: I saw the refusal earlier."}, False),
    ("I'd like to know is not a recommendation", POST,
     {"text": "Do you want me to proceed? I'd like to know."}, True),
    ("recommend inside the question is no recommendation", POST,
     {"text": "Should I merge? Do you recommend merging?"}, True),
    ("which of these options should we pick", POST,
     {"text": "Which of these options should we pick?"}, True),
    ("which option do you mean is a fact question", POST,
     {"text": "Which option do you mean?"}, False),
    ("fact question", POST, {"text": "What is the name of the repository you meant?"}, False),
    ("fact question, which repo", POST, {"text": "Which repo did you mean?"}, False),
    ("status report", POST, {"text": "Opened the PR and the checks are green."}, False),
    ("rhetorical question in a quote", POST,
     {"text": "Review said \"should we merge now?\" and I answered it: merged."}, False),
    ("question in a blockquote", POST,
     {"text": "> Should we use \\ev or \\E?\n\nUsing \\E, as decided."}, False),
    ("question in a code fence", POST,
     {"text": "Fixed.\n```\nShould we? Do you want me to?\n```"}, False),
    ("statement with should", POST, {"text": "We should use the shared macro, and I did."}, False),
    ("card without recommended", DEC,
     {"question": "Add the hook?", "options": OPTS}, True),
    ("card with recommended out of range", DEC,
     {"question": "Add the hook?", "options": OPTS, "recommended": 2}, True),
    ("reply carries the same rule", "mcp__hearthbot__reply",
     {"text": "Should we use \\ev or \\E for the expectation?"}, True),
    ("update_message carries the same rule", "mcp__hearthbot__update_message",
     {"message_id": "m", "text": "Do you want me to open the PR now?"}, True),
    ("card with a boolean recommended", DEC,
     {"question": "Add the hook?", "options": OPTS, "recommended": True}, True),
    ("card with recommended", DEC,
     {"question": "Add the hook?", "options": OPTS, "recommended": 0}, False),
    ("card with recommended 1", DEC,
     {"question": "Add the hook?", "options": OPTS, "recommended": 1}, False),
    ("guidance call with no question", DEC, {}, False),
    ("message to another session", "mcp__hearthbot__message_thread",
     {"thread_id": "t", "text": "Should we use \\ev or \\E?"}, False),
    ("unrelated tool", "Bash", {"command": "echo 'Should we?'"}, False),
]


def run(tool, tool_input, env=None):
    payload = {"tool_name": tool, "tool_input": tool_input}
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, encoding="utf-8", errors="replace", env=env)
    return p.returncode, p.stdout


def main():
    fails = 0
    for name, tool, tool_input, deny in CASES:
        rc, out = run(tool, tool_input)
        denied = '"permissionDecision": "deny"' in out
        warned = '"additionalContext"' in out
        # A card is denied; a text post is only warned, never denied.
        flagged = denied if tool == DEC else warned and not denied
        ok = rc == 0 and flagged == deny and not (tool != DEC and denied)
        print(("  ok      " if ok else "  FAIL    ") + name)
        fails += 0 if ok else 1
    env = dict(os.environ, ALLOW_UNRECOMMENDED_ASK="1")
    rc, out = run(POST, {"text": "Should we use \\ev or \\E?"}, env)
    ok = rc == 0 and not out
    print(("  ok      " if ok else "  FAIL    ") + "override lets a bare question through")
    fails += 0 if ok else 1
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True,
                       encoding="utf-8", errors="replace")
    ok = p.returncode == 0 and not p.stdout
    print(("  ok      " if ok else "  FAIL    ") + "fails open on garbage stdin")
    fails += 0 if ok else 1
    total = len(CASES) + 2
    print(f"\n{total - fails}/{total} correct")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
