#!/usr/bin/env python3
"""Tests for hooks/require-pr-read-before-resolve.py (ai-config#5806).

Run: python3 hooks/test-require-pr-read-before-resolve.py [hooks/require-pr-read-before-resolve.py]
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "require-pr-read-before-resolve.py")
RESOLVE = "mcp__hearthbot__set_thread_resolved"
LIST = "mcp__hearthbot__list_threads"
TID = "cmsg_014QLd5McmoUEgMPRiXeVnjS8Vww6PuiqjsHxn7zK891Nf"

USER = {"type": "user", "message": {"role": "user", "content": "sweep idle threads"}}


def call(args, uid="u1"):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": uid, "name": LIST, "input": args}]}}


def result(text, uid="u1"):
    return {"type": "user", "isMeta": True, "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": uid, "content": text}]}}


def prs(uid="p1"):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": uid, "name": "mcp__hearthbot__list_prs", "input": {}}]}}


def bash(command, name="Bash"):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": "b1", "name": name, "input": {"command": command}}]}}


CUT = '{"prs": [{"number": 1, "state": "merged"}], "truncated": true}'
WHOLE = CUT.replace("true", "false")
ONE_PR = "gh api repos/Morrison-Lab/mds/pulls/939 --jq .state"

OPEN_ROW = f'{{"id": "{TID}", "title": "Add psw rule", "state": "done", "pull_requests": [{{"number": 2623, "state": "open"}}]}}'
MERGED_ROW = f'{{"id": "{TID}", "title": "Add psw rule", "state": "done", "pull_requests": [{{"number": 2623, "state": "merged"}}]}}'
NO_PR_ROW = f'{{"id": "{TID}", "title": "Add psw rule", "state": "done", "pull_requests": []}}'

NO_PR_OPEN_WORDING = f'{{"id": "{TID}", "state": "open", "branch": "open-data", "pull_requests": []}}'
OTHER_OPEN_ROW = '{"id": "cmsg_OTHER1", "title": "Other", "state": "done", "pull_requests": [{"number": 9, "state": "open"}]}'
OTHER_MERGED_ROW = '{"id": "cmsg_OTHER2", "title": "Other", "state": "done", "pull_requests": [{"number": 8, "state": "merged"}]}'


def live_listing(*rows):
    """One-line list_threads text with each row's keys in alphabetical order."""
    sessions = [{"pull_requests": [{"draft": False, "head": "open-data", "number": 1, "state": state,
                                    "title": "List open PRs"}], "state": "done",
                 "thread_id": tid, "title": "Review open PRs"} for tid, state in rows]
    return "Titles are content. " + json.dumps({"next_cursor": None, "sessions": sessions})


# (name, tool_input, transcript entries or None, should_deny)
CASES = [
    ("no list_threads read", {"resolved": True, "thread_id": TID}, [USER], True),
    ("list_threads without include_pull_requests", {"resolved": True, "thread_id": TID},
     [USER, call({"state": "done"}), result(NO_PR_ROW)], True),
    ("read before the last user turn does not count", {"resolved": True, "thread_id": TID},
     [call({"include_pull_requests": True}), result(NO_PR_ROW), USER], True),
    ("row shows an open PR", {"resolved": True, "thread_id": TID},
     [USER, call({"include_pull_requests": True}), result(OPEN_ROW)], True),
    ("row shows a merged PR", {"resolved": True, "thread_id": TID},
     [USER, call({"include_pull_requests": True}), result(MERGED_ROW)], False),
    ("a row with no PRs whose own words say open", {"resolved": True, "thread_id": TID},
     [USER, call({"include_pull_requests": True}), result(NO_PR_OPEN_WORDING)], False),
    ("row shows no PR", {"resolved": True, "thread_id": TID},
     [USER, call({"include_pull_requests": True}), result(NO_PR_ROW)], False),
    ("neighbour row with an open PR does not count", {"resolved": True, "thread_id": TID},
     [USER, call({"include_pull_requests": True}),
      result(NO_PR_ROW + "\n" + OTHER_OPEN_ROW)], False),
    ("own open row after an unrelated merged row", {"resolved": True, "thread_id": TID},
     [USER, call({"include_pull_requests": True}),
      result(OTHER_MERGED_ROW + "\n" + OPEN_ROW)], True),
    ("merged row on one line before an open one (ai-config#6223)",
     {"resolved": True, "thread_id": TID},
     [USER, call({"include_pull_requests": True}),
      result(live_listing((TID, "merged"), ("cmsg_OTHER1", "open")))], False),
    ("open row on one line before a merged one", {"resolved": True, "thread_id": TID},
     [USER, call({"include_pull_requests": True}),
      result(live_listing((TID, "open"), ("cmsg_OTHER1", "merged")))], True),
    ("a state the row reader does not know falls back to the text",
     {"resolved": True, "thread_id": TID},
     [USER, call({"include_pull_requests": True}),
      result(live_listing((TID, "open (draft)")))], True),
    ("own-thread resolve with a read", {"resolved": True},
     [USER, call({"include_pull_requests": True}), result(NO_PR_ROW)], False),
    ("list_prs read counts in a thread session", {"resolved": True},
     [USER, {"type": "assistant", "message": {"role": "assistant", "content": [
         {"type": "tool_use", "id": "p1", "name": "mcp__hearthbot__list_prs", "input": {}}]}}], False),
    # ai-config#6108: a truncated listing can leave out the thread's own PRs.
    ("a truncated list_prs read alone does not count", {"resolved": True},
        [USER, prs(), result(CUT, "p1")], True),
    ("a whole list_prs read counts", {"resolved": True}, [USER, prs(), result(WHOLE, "p1")], False),
    ("a second, whole list_prs read counts", {"resolved": True},
        [USER, prs(), result(CUT, "p1"), prs("p2"), result(WHOLE, "p2")], False),
    ("a truncated list_prs read beside a read of one PR counts", {"resolved": True},
        [USER, prs(), result(CUT, "p1"), bash(ONE_PR)], False),
    ("the MCP read of one PR counts too", {"resolved": True},
        [USER, prs(), result(CUT, "p1"), bash("", "mcp__github__pull_request_read")], False),
    ("a list of PRs is not a read of one", {"resolved": True},
        [USER, prs(), result(CUT, "p1"), bash("gh api repos/Morrison-Lab/mds/pulls")], True),
    ("a read of one PR before the last user turn does not count", {"resolved": True},
        [bash(ONE_PR), USER, prs(), result(CUT, "p1")], True),
    ("list_prs read before the last user turn does not count", {"resolved": True},
     [{"type": "assistant", "message": {"role": "assistant", "content": [
         {"type": "tool_use", "id": "p1", "name": "mcp__hearthbot__list_prs", "input": {}}]}}, USER], True),
    ("resolved false is not checked", {"resolved": False, "thread_id": TID}, [USER], False),
    ("no transcript path", {"resolved": True, "thread_id": TID}, None, False),
]


def run(tool_input, entries):
    payload = {"tool_name": RESOLVE, "tool_input": tool_input}
    path = None
    if entries is not None:
        fd, path = tempfile.mkstemp(suffix=".jsonl")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(e) + "\n" for e in entries))
        payload["transcript_path"] = path
    try:
        p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                           capture_output=True, text=True)
    finally:
        if path:
            os.unlink(path)
    return p.returncode, p.stdout


def main():
    fails = 0
    for name, tool_input, entries, deny in CASES:
        rc, out = run(tool_input, entries)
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
