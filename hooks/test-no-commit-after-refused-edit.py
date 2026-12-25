#!/usr/bin/env python3
"""Tests for hooks/no-commit-after-refused-edit.py (ai-config#5831).

Run: python3 hooks/test-no-commit-after-refused-edit.py [hooks/no-commit-after-refused-edit.py]

Each case is a list of calls in one session. A call that "ran" sends the hook
its Pre and Post events; one that was "refused" sends the Pre event alone.
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-commit-after-refused-edit.py")
CHAIN = "python3 /tmp/edit.py; git add a.qmd; git commit -m x; git push"
COMMIT = "git commit -m x"
MCP_PUSH = ("mcp__github__push_files", {"owner": "o", "repo": "r", "branch": "b"})
MCP_PR = ("mcp__github__create_pull_request", {"owner": "o", "repo": "r", "head": "b"})
AFTER = {"ran": "PostToolUse", "failed": "PostToolUseFailure"}


def send(event, call, use_id, tmp, **fields):
    """The hook's deny reason, or None. CALL is a command or a (tool, input) pair."""
    tool, tool_input = ("Bash", {"command": call}) if isinstance(call, str) else call
    payload = {"hook_event_name": event, "session_id": "s", "tool_use_id": use_id,
               "tool_name": tool, "tool_input": tool_input, **fields}
    done = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), text=True,
                          capture_output=True, encoding="utf-8", check=True,
                          env={**os.environ, "TMPDIR": tmp, "TEMP": tmp, "TMP": tmp})
    assert not done.stderr, done.stderr
    if not done.stdout:
        return None
    return json.loads(done.stdout)["hookSpecificOutput"]["permissionDecisionReason"]


def last_answer(calls, **last_fields):
    """The answer to the last of CALLS, after the earlier (outcome, call) pairs."""
    with tempfile.TemporaryDirectory() as tmp:
        for i, (outcome, call) in enumerate(calls[:-1]):
            send("PreToolUse", call, f"t{i}", tmp)
            if outcome in AFTER:
                send(AFTER[outcome], call, f"t{i}", tmp)
        return send("PreToolUse", calls[-1], "last", tmp, **last_fields)


DENIED = {
    "the incident": [("refused", CHAIN), COMMIT],
    "a push": [("refused", CHAIN), "git push -u origin b"],
    "a PR through gh": [("refused", CHAIN), "gh pr create --fill"],
    "a PR through MCP": [("refused", CHAIN), MCP_PR],
    "a push through MCP": [("refused", CHAIN), MCP_PUSH],
    "a refused diff": [("refused", CHAIN), ("refused", "git diff"), COMMIT],
    "a diff that failed": [("refused", CHAIN), ("failed", "git diff nowhere"), COMMIT],
    "sed -i": [("refused", "sed -i s/a/b/ f.md && git commit -am x"), COMMIT],
    "perl -i": [("refused", "perl -pi -e s/a/b/ f.md && git commit -am x"), COMMIT],
    "an edit inside bash -c": [
        ("refused", "bash -c 'sed -i s/a/b/ f.md; git commit -am x'"), COMMIT],
    "a diff read before the refusal": [("ran", "git diff"), ("refused", CHAIN), COMMIT],
    "git status is not a diff": [("refused", CHAIN), ("ran", "git status"), COMMIT],
    "a diff in the same call as the commit": [("refused", CHAIN), "git diff; git commit -m x"],
    "a different edit made since": [
        ("refused", CHAIN), ("ran", "python3 /tmp/other.py; git add b"), COMMIT],
    "two refusals, one repeated": [
        ("refused", CHAIN), ("refused", "sed -i s/a/b/ f.md; git add f.md"),
        ("ran", CHAIN), COMMIT],
}
ALLOWED = {
    "nothing refused": [("ran", CHAIN), COMMIT],
    "a call that ran and failed": [("failed", CHAIN), COMMIT],
    "a diff read since": [("refused", CHAIN), ("ran", "git diff"), COMMIT],
    "a diff with git options": [
        ("refused", CHAIN), ("ran", "git -C /r --no-pager diff --stat"), COMMIT],
    "git show": [("refused", CHAIN), ("ran", "git show HEAD"), COMMIT],
    "the refused call sent again": [("refused", CHAIN), CHAIN],
    "the edit repeated in a call that ran": [
        ("refused", CHAIN), ("ran", "python3 /tmp/edit.py"), COMMIT],
    "a refused call with no edit": [("refused", "git add a; git commit -m x; git push"), COMMIT],
    "a refused edit with no git write": [("refused", "sed -i s/a/b/ f.md"), COMMIT],
    "a refused test run by -m": [("refused", "python3 -m pytest; git commit -m x"), COMMIT],
    "a message in the scratch directory": [
        ("refused", "echo x > /tmp/m; git commit -F /tmp/m"), "git commit -F /tmp/m"],
    "a call that does not ship": [("refused", CHAIN), "git add a.qmd"],
    "a quoted mention": [("refused", "echo 'sed -i s/a/b/ f; git commit'"), COMMIT],
}


def main():
    failed = [name for name, calls in DENIED.items() if not last_answer(calls)]
    failed += [name for name, calls in ALLOWED.items() if last_answer(calls)]
    reason = last_answer(DENIED["the incident"]) or ""
    if "python3 /tmp/edit.py" not in reason or "git diff" not in reason:
        failed.append("the reason names the edit and the way out")
    if last_answer(DENIED["the incident"], agent_id="a1"):
        failed.append("a subagent is not held for the session's own refusal")
    if last_answer(DENIED["the incident"], session_id="other"):
        failed.append("another session is not held")
    done = subprocess.run([sys.executable, HOOK], input="[]", text=True, capture_output=True,
                          encoding="utf-8", check=False)
    if done.returncode or done.stdout or "not checked" not in done.stderr:
        failed.append("a payload it cannot read denies nothing and says so")
    for name in failed:
        print(f"FAILED: {name}")
    total = len(DENIED) + len(ALLOWED) + 4
    print(f"{total - len(failed)} of {total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
