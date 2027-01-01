#!/usr/bin/env python3
"""Tests for hooks/no-guessed-pr-subscription.py (ai-config#5458).

Run: python3 hooks/test-no-guessed-pr-subscription.py hooks/no-guessed-pr-subscription.py
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-guessed-pr-subscription.py")
SUBSCRIBE = "mcp__claude-code-remote__subscribe_pr_activity"
ENV = {k: v for k, v in os.environ.items()
       if k not in ("ALLOW_GUESSED_PR_SUBSCRIPTION", "CLAUDE_CODE_PROJECTS_SESSION", "CLAUDE_CODE_ENTRYPOINT")}


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def result(content):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t1", "content": content}]}}


def call(name, **tool_input):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": "t1", "name": name, "input": tool_input}]}}


CREATE = call("mcp__github__create_pull_request", owner="o", repo="r", title="Fix")
CREATED = '{"html_url": "https://github.com/o/r/pull/5457", "number": 5457}'

# (name, transcript entries, number, denied)
CASES = [
    ("the 2026-11-12 batch: no creation result yet", [user("open it"), CREATE], 5455, True),
    ("the creation result gives another number", [user("open it"), CREATE, result(CREATED)], 5455, True),
    ("the number the creation result gives", [user("open it"), CREATE, result(CREATED)], 5457, False),
    ("a --jq .number result", [user("open it"), result("5457\tabc123\tdef456")], 5457, False),
    ("a result in text parts", [user("go"), result([{"type": "text", "text": "PR #5457 is open"}])], 5457, False),
    ("a number the user typed", [user("watch https://github.com/o/r/pull/5457")], 5457, False),
    ("a number only the assistant wrote", [user("go"), call("Bash", command="echo 5457")], 5457, True),
    ("part of a longer number", [user("go"), result("run 154570 at 5457.25")], 5457, True),
    ("a number at a sentence end", [user("watch 5457.")], 5457, False),
]


def run(entries, number, tool=SUBSCRIBE, env=None, raw=None, in_thread=False, **fields):
    """The hook's answer with ENTRIES in the transcript, or in a project thread's own record."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "t.jsonl")
        if entries is not None:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("".join(json.dumps(e) + "\n" for e in entries))
        env = {"AI_CONFIG_LEDGER_DIR": tmp if in_thread else os.path.join(tmp, "none"), **(env or {})}
        if in_thread:
            env.setdefault("CLAUDE_CODE_PROJECTS_SESSION", "1")
        payload = {"tool_name": tool, "transcript_path": "" if in_thread else path, "session_id": "t",
                   "tool_input": {"owner": "o", "repo": "r", "pullNumber": number}, **fields}
        p = subprocess.run([sys.executable, HOOK], input=raw or json.dumps(payload), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", env={**ENV, **env})
    assert p.returncode == 0, p.stderr
    if not p.stdout.strip():
        return "silent"
    out = json.loads(p.stdout)["hookSpecificOutput"]
    return out.get("permissionDecision") or "notice"


def main():
    batch = CASES[0][1]
    checks = [(name, run(entries, number), "deny" if denied else "silent")
              for name, entries, number, denied in CASES]
    checks += [(f"{name}, in a project thread", run(entries, number, in_thread=True), "deny" if denied else "silent")
               for name, entries, number, denied in CASES]
    checks += [
        ("unsubscribing is not checked", run(batch, 5455, tool=SUBSCRIBE.replace("subscribe", "unsubscribe")), "silent"),
        ("the override passes", run(batch, 5455, env={"ALLOW_GUESSED_PR_SUBSCRIPTION": "1"}), "silent"),
        ("a call with no number passes", run(batch, None), "silent"),
        ("bad input fails open", run(batch, 1, raw="not json"), "silent"),
        ("a subagent is checked where there is a transcript", run(batch, 5455, agent_id="a1"), "deny"),
        ("a subagent, whose reads are not recorded, gets a notice",
         run(batch, 5455, in_thread=True, agent_id="a1"), "notice"),
        ("a project thread with no record gets a notice", run(None, 5455, in_thread=True), "notice"),
        ("a record is not read outside a project thread",
         run(batch, 5455, in_thread=True, env={"CLAUDE_CODE_PROJECTS_SESSION": "0"}), "notice"),
    ]
    failed = 0
    for name, got, want in checks:
        if got != want:
            failed += 1
            print(f"FAIL: {name}: got {got}, want {want}")
    print(f"{len(checks) - failed}/{len(checks)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
