#!/usr/bin/env python3
"""Tests for hooks/no-final-head-unread-checks.py (ai-config#5198).

Run: python3 hooks/test-no-final-head-unread-checks.py [hooks/no-final-head-unread-checks.py]
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-final-head-unread-checks.py")
COORD = "mcp__hearthbot__message_coordinator"
POST = "mcp__hearthbot__post_message"

USER = {"type": "user", "message": {"role": "user", "content": "check the PRs"}}


def call(name, tool_input=None, tid="t1"):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": tid, "name": name, "input": tool_input or {}}]}}


def result(text="total_count 20", is_error=False, tid="t1"):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": text, "is_error": is_error}]}}


RUNS_MCP = call("mcp__github__pull_request_read", {"method": "get_check_runs", "pullNumber": 5165})
RUNS_BASH = call("Bash", {"command": "gh api repos/o/r/commits/abc/check-runs?per_page=100"})
FULLY = call("Bash", {"command": "python3 scripts/check-pr-fully-clean.py 5165"})
STATE_BASH = call("Bash", {"command": "gh api repos/o/r/pulls/5165 --jq .mergeable_state"}, "t2")
WHOLE_PR = call("Bash", {"command": "gh api repos/o/r/pulls/5165"}, "t2")
STATE_GREP = call("Bash", {"command": "grep -rn mergeable_state shared"}, "t2")
STATE_MCP = call("mcp__github__pull_request_read", {"method": "get", "pullNumber": 5165}, "t2")
STATE = [STATE_MCP, result('{"mergeable_state": "clean"}', tid="t2")]
OTHER_PR_READ = call("mcp__github__pull_request_read", {"method": "get", "pullNumber": 5165})
FINAL_MSG = "Final head: [ai-config#5165](https://github.com/Morrison-Lab/ai-config/pull/5165) at f592a252."
IS_FINAL = "ai-config#5173 at 1c28ea4b is final: review Clean, CI green."

# (name, tool, text, transcript entries or None for no transcript, should_deny)
CASES = [
    ("final head, no read", COORD, FINAL_MSG, [USER], True),
    ("is final, no read", POST, IS_FINAL, [USER], True),
    ("final head, MCP check-runs read", COORD, FINAL_MSG, [USER, RUNS_MCP, result(), *STATE], False),
    ("final head, Bash check-runs read", COORD, FINAL_MSG, [USER, RUNS_BASH, result(), STATE_BASH, result("clean", tid="t2")], False),
    ("merge state in a whole-PR result", COORD, FINAL_MSG, [USER, RUNS_BASH, result(), WHOLE_PR, result('{"mergeable_state": "dirty"}', tid="t2")], False),
    ("whole-PR result without the state", COORD, FINAL_MSG, [USER, RUNS_BASH, result(), WHOLE_PR, result("title only", tid="t2")], True),
    ("check runs read, merge state not", COORD, FINAL_MSG, [USER, RUNS_MCP, result()], True),
    ("merge state read, check runs not", COORD, FINAL_MSG, [USER, *STATE], True),
    ("merge-state read that errored", COORD, FINAL_MSG, [USER, RUNS_MCP, result(), STATE_BASH, result("HTTP 403: nope", tid="t2")], True),
    ("mergeable field counts", COORD, FINAL_MSG, [USER, RUNS_MCP, result(), call("Bash", {"command": "gh pr view 5165 --json mergeable"}, "t2"), result("MERGEABLE", tid="t2")], False),
    ("graphql merge state counts", COORD, FINAL_MSG, [USER, RUNS_MCP, result(), call("Bash", {"command": "gh api graphql -f query='{ mergeStateStatus }'"}, "t2"), result("CLEAN", tid="t2")], False),
    *((f"checker run counts: {run}", COORD, FINAL_MSG, [USER, call("Bash", {"command": run}), result()], False)
      for run in ("python3 -X utf8 scripts/check-pr-fully-clean.py 5",
                  "ALLOW_REPEAT_GITHUB_READ=1 python3 scripts/check-pr-fully-clean.py 5",
                  "timeout 600 scripts/check-pr-fully-clean.py 5",
                   "bash -c 'cd /r && python3 scripts/check-pr-fully-clean.py 5'")),
    *((f"no checker run: {other}", COORD, FINAL_MSG, [USER, call("Bash", {"command": other}), result()], True)
      for other in ("nl scripts/check-pr-fully-clean.py",
                    "sudo cat scripts/check-pr-fully-clean.py",
                    "python3 -m py_compile scripts/check-pr-fully-clean.py",
                    "python3 scripts/test_check-pr-fully-clean.py.bak",
                     "cat > f <<'E'\npython3 scripts/check-pr-fully-clean.py 5\nE",
                     "bash -c 'head \"$1\"' _ scripts/check-pr-fully-clean.py",
                     "files=(scripts/check-pr-fully-clean.py x.py); ruff check \"${files[@]}\"")),
    *((f"checker run: {run_form}", COORD, FINAL_MSG, [USER, call("Bash", {"command": run_form}), result()], False)
      for run_form in ("if ! python3 scripts/check-pr-fully-clean.py 5; then echo no; fi",
                       "time env A=1 uv run python scripts/check-pr-fully-clean.py 5",
                       "(timeout -k 5 600 python3 -W ignore scripts/check-pr-fully-clean.py 5)",
                       'python3 "$(git rev-parse --show-toplevel)/scripts/check-pr-fully-clean.py" 5')),
    ("reading the checker's file is no read", COORD, FINAL_MSG, [USER, call("Bash", {"command": "grep -n mergeable scripts/check-pr-fully-clean.py"}), result()], True),
    ("a grep for the word is no merge-state read", COORD, FINAL_MSG, [USER, RUNS_MCP, result(), STATE_GREP, result("mergeable_state", tid="t2")], True),
    ("final head, fully-clean script", COORD, FINAL_MSG, [USER, FULLY, result()], False),
    ("read before the last user turn does not count", COORD, FINAL_MSG, [RUNS_MCP, result(), USER], True),
    ("a plain PR read is not a check-runs read", COORD, FINAL_MSG, [USER, OTHER_PR_READ, result()], True),
    ("read with no result yet", COORD, FINAL_MSG, [USER, RUNS_MCP], True),
    ("read that errored", COORD, FINAL_MSG, [USER, RUNS_MCP, result(is_error=True)], True),
    ("read whose output is an HTTP error", COORD, FINAL_MSG, [USER, RUNS_BASH, result("HTTP 403: nope")], True),
    ("read whose output ends in gh's error", COORD, FINAL_MSG, [USER, RUNS_BASH, result(
        '{"message":"Not Found","status":"404"}gh: Not Found (HTTP 404)'), *STATE], True),
    ("read that lists a failed run", COORD, FINAL_MSG, [USER, RUNS_BASH, result(
        "validate completed failed\nlint: exit code 1"), *STATE], False),
    ("negated claim", COORD, "ai-config#5167 is not final yet: validate is running.", [USER], False),
    ("neither denies the claim", COORD, "Neither ai-config#5167 nor ai-config#5168 is a final head yet.", [USER], False),
    ("no PR cited", COORD, "The final head will be reported soon.", [USER], False),
    ("no final claim", COORD, "ai-config#5167: Clean review, CI running.", [USER], False),
    ("unrelated tool", "Bash", FINAL_MSG, [USER], False),
    ("no transcript path", COORD, FINAL_MSG, None, False),
]


# Runs the hook as if scripts/lib/shellcmd.py were missing.
NO_SPLITTER = [sys.executable, "-c", "import runpy, sys; sys.modules['shellcmd'] = None; "
               "runpy.run_path(sys.argv[1], run_name='__main__')", HOOK]


def run(tool, text, entries, env=None, hook=(sys.executable, HOOK)):
    payload = {"tool_name": tool, "tool_input": {"text": text}}
    path = None
    if entries is not None:
        fd, path = tempfile.mkstemp(suffix=".jsonl")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(e) + "\n" for e in entries))
        payload["transcript_path"] = path
    try:
        p = subprocess.run(hook, input=json.dumps(payload),
                           capture_output=True, encoding="utf-8", env=env)
    finally:
        if path:
            os.unlink(path)
    return p.returncode, p.stdout


def main():
    fails = 0
    for name, tool, text, entries, deny in CASES:
        rc, out = run(tool, text, entries)
        denied = '"permissionDecision": "deny"' in out
        ok = rc == 0 and denied == deny
        print(("  ok      " if ok else "  FAIL    ") + name)
        fails += 0 if ok else 1
    for name, entries, want, unwanted in (
        ("denial names only the merge state", [USER, RUNS_MCP, result()], "read the PR's merge state.", "check runs or"),
        ("denial names only the check runs", [USER, *STATE], "read that head's check runs.", "check runs or"),
        ("denial names both", [USER], "read that head's check runs or the PR's merge state.", "{"),
    ):
        reason = json.loads(run(COORD, FINAL_MSG, entries)[1])["hookSpecificOutput"]["permissionDecisionReason"]
        ok = want in reason and unwanted not in reason
        print(("  ok      " if ok else "  FAIL    ") + name)
        fails += 0 if ok else 1
    env = dict(os.environ, ALLOW_FINAL_HEAD="1")
    rc, out = run(COORD, FINAL_MSG, [USER], env=env)
    ok = rc == 0 and not out
    print(("  ok      " if ok else "  FAIL    ") + "ALLOW_FINAL_HEAD=1 overrides")
    fails += 0 if ok else 1
    for name, entries, denied in (("a checker run", [USER, FULLY, result()], False), ("no read", [USER], True)):
        rc, out = run(COORD, FINAL_MSG, entries, hook=NO_SPLITTER)
        ok = rc == 0 and bool(out) == denied
        print(("  ok      " if ok else "  FAIL    ") + f"without the shared splitter, {name}")
        fails += 0 if ok else 1
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
    ok = p.returncode == 0 and not p.stdout
    print(("  ok      " if ok else "  FAIL    ") + "fails open on garbage stdin")
    fails += 0 if ok else 1
    total = len(CASES) + 7
    print(f"\n{total - fails}/{total} correct")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
