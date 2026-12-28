#!/usr/bin/env python3
"""Tests for hooks/require-self-question-check.py; optional arg: hook path."""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "require-self-question-check.py")
POST = "mcp__hearthbot__post_message"
# The two questions Ezra asked on the day of the rule, as hearthbot delivers them.
WHY = ('<wake reason="mention"><message from="human" id="cmsg_x">'
       "Why didn't you get it right the first time?</message></wake>")
WHERE = '<wake reason="mention"><message from="human" id="cmsg_y">where\'s the session</message></wake>'
BARE = "I started the thread before reading the rules."
NO = BARE + "\nShould I have asked myself this? No: only you know which one you meant."
YES = (BARE + "\n**Should I have asked myself this?** Yes: the refusal was a sign. Next time a call is "
       "refused, I ask what should have told me, in [the rule](https://github.com/o/r/pull/1).")
YES_NO_LINK = BARE + "\nShould I have asked myself this? Yes: I will be more careful from now on."


def user(text):
    """A user record."""
    return {"type": "user", "message": {"content": text}}


def posted(text, error=False):
    """The records of one post and its result."""
    return [{"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "t1", "name": POST, "input": {"text": text}}]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "t1", "is_error": error, "content": "x"}]}}]


def run(payload, env=None):
    """The hook's stdout for one payload."""
    done = subprocess.run([sys.executable, HOOK], input=payload if isinstance(payload, str) else json.dumps(payload),
                          capture_output=True, text=True, encoding="utf-8", timeout=20,
                          env={**os.environ, **(env or {})})
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def denies(records, text, tool=POST, env=None, update_type="result", ledger=False):
    """True when the hook denies this post after these records."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "s-1.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(r) + "\n" for r in records))
        out = run({"hook_event_name": "PreToolUse", "tool_name": tool, "session_id": "s-1",
                   "tool_input": {"text": text, "update_type": update_type},
                   "transcript_path": os.path.join(folder, "gone.jsonl") if ledger else path},
                  {"AI_CONFIG_LEDGER_DIR": folder, **(env or {})})
    if not out:
        return False
    answer = json.loads(out)["hookSpecificOutput"]
    assert answer["permissionDecisionReason"], "a deny needs a reason"
    return answer["permissionDecision"] == "deny"


DENY_CASES = [
    ("an answer with no check denies", [user(WHY)], BARE, True, {}),
    ("a question with no question mark denies", [user(WHERE)], BARE, True, {}),
    ("a plain prompt denies", [user("did you push it")], BARE, True, {}),
    ("the thread's own record is read without a transcript", [user(WHY)], BARE, True, {"ledger": True}),
    ("a No with a reason passes", [user(WHY)], NO, False, {}),
    ("a No with no reason denies", [user(WHY)], BARE + "\nShould I have asked myself this? No.", True, {}),
    ("a Yes with a link passes", [user(WHY)], YES, False, {}),
    ("a Yes with no link denies", [user(WHY)], YES_NO_LINK, True, {}),
    ("a Partly with no link denies", [user(WHY)], YES_NO_LINK.replace("Yes", "Partly"), True, {}),
    ("the other word order passes", [user(WHY)], NO.replace("asked myself this", "thought of that question myself"),
     False, {}),
    ("a progress post passes", [user(WHY)], BARE, False, {"update_type": "progress"}),
    ("a progress post leaves the check owed", [user(WHY), *posted("Looking.")], BARE, True, {}),
    ("a later post after a check passes", [user(WHY), *posted(NO)], BARE, False, {}),
    ("a refused post with a check does not count", [user(WHY), *posted(NO, error=True)], BARE, True, {}),
    ("an instruction before any reply keeps it owed", [user(WHY), user("merge it")], BARE, True, {}),
    ("an instruction after a reply clears it", [user(WHY), *posted(BARE), user("merge it")], BARE, False, {}),
    ("an instruction passes", [user("merge 2196")], BARE, False, {}),
    ("an instruction opening with do passes", [user("Do the P2s next.")], BARE, False, {}),
    ("an instruction opening with when passes", [user("When it is clean, merge it.")], BARE, False, {}),
    ("a statement opening with what passes", [user("What I want is a shorter page.")], BARE, False, {}),
    ("a polite request passes", [user("can you push that?")], BARE, False, {}),
    ("a quoted question passes", [user("> why did it fail?\n\nmerge it")], BARE, False, {}),
    ("a coordinator's question passes",
     [user('<wake reason="x"><message from="coordinator">why did CI fail?</message></wake>')], BARE, False, {}),
    ("another tool passes", [user(WHY)], BARE, False, {"tool": "mcp__hearthbot__react"}),
    ("a refusal with no cause denies", [user("merge it")], "My first try was turned down, so I started it again.",
     True, {}),
    ("a progress post with a causeless failure denies", [user("merge it")], "My second push failed. Trying again.",
     True, {"update_type": "progress"}),
    ("a refusal with its cause passes", [user("merge it")],
     "My first start was refused because it had no Intake line.", False, {}),
    ("a cause in the next sentence passes", [user("merge it")],
     "My first start was refused.\nI hadn't read what a start needs.", False, {}),
    ("someone else's failure passes", [user("merge it")], "The lint check failed on main.", False, {}),
    ("a quoted refusal passes", [user("merge it")], "> my first try was refused\n\nMerged.", False, {}),
    ("the override passes", [user(WHY)], BARE, False, {"env": {"ALLOW_NO_SELF_QUESTION_CHECK": "1"}}),
]


def main():
    """Run every case and report the count."""
    results = [(name, denies(records, text, **kw) == want) for name, records, text, want, kw in DENY_CASES]
    for name, prompt, want in [("a question gets the reminder", WHY, True),
                               ("an instruction gets none", "merge 2196", False)]:
        out = run({"hook_event_name": "UserPromptSubmit", "prompt": prompt})
        results.append((name, ("Should I have asked myself this?" in out) == want))
    results.append(("bad input fails open", run("not json") == ""))
    results.append(("no transcript and no record fails open", run(
        {"hook_event_name": "PreToolUse", "tool_name": POST, "tool_input": {"text": BARE},
         "transcript_path": "/nonexistent/t.jsonl", "session_id": "none"},
        {"AI_CONFIG_LEDGER_DIR": "/nonexistent"}) == ""))
    failed = [name for name, ok in results if not ok]
    for name in failed:
        print(f"FAIL: {name}")
    print(f"{len(results) - len(failed)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
