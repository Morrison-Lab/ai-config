#!/usr/bin/env python3
"""Tests for hooks/no-open-work-in-resolved-thread.py.

Run: python3 hooks/test-no-open-work-in-resolved-thread.py [hooks/no-open-work-in-resolved-thread.py]
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-open-work-in-resolved-thread.py")
RESOLVE = "mcp__hearthbot__set_thread_resolved"
OWN = "cmsg_014QLd5McmoUEgMPRiXeVnjS4BoPcuu2peeai1pGZnWpdv"
OTHER = "cmsg_014QLd5McmoUEgMPRiXeVnjSOTHER"

WAKE = {"type": "user", "message": {"role": "user", "content":
        f'<wake reason="spawn"><thread ts="{OWN}"><message>You are a Thread Session created '
        'by this project</message></thread></wake>'}}
COORD_WAKE = {"type": "user", "message": {"role": "user", "content":
              f'<wake reason="mention"><thread ts="{OWN}"></thread></wake>'}}

_uid = [0]


def resolve(value, thread_id=None, error=False):
    _uid[0] += 1
    uid = f"r{_uid[0]}"
    args = {"resolved": value}
    if thread_id:
        args["thread_id"] = thread_id
    return [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": uid, "name": RESOLVE, "input": args}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": uid, "is_error": error,
             "content": "denied by hook" if error else "ok"}]}},
    ]


def bash(cmd):
    return ("Bash", {"command": cmd})


API_CREATE = bash("gh api repos/Morrison-Lab/ai-config/pulls -f title=t -f head=b -f base=main")
MCP_CREATE = ("mcp__github__create_pull_request", {"owner": "o", "repo": "r"})

POST = "mcp__hearthbot__post_message"
NOT_CLEAN_TEXT = ("PR is open; I'll merge it once CI is clean.\n\n**Stopping Point**: "
                  "Not a clean stopping point / work remains queued: the lesson PR is open.")
CLEAN_TEXT = "**Stopping Point**: Clean stopping point reached. UMS executed: recorded X."
NOT_CLEAN_POST = (POST, {"text": NOT_CLEAN_TEXT})
CLEAN_POST = (POST, {"text": CLEAN_TEXT})
RESOLVE_CALL = (RESOLVE, {"resolved": True})


def post(text):
    _uid[0] += 1
    uid = f"p{_uid[0]}"
    return [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": uid, "name": POST, "input": {"text": text}}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": uid, "content": "{}"}]}},
    ]


def ums_started():
    _uid[0] += 1
    uid = f"s{_uid[0]}"
    return [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": uid, "name": "Skill", "input": {"skill": "ums"}}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": uid, "content": "Launching skill: ums"}]}},
    ]


# (name, (tool, input), transcript entries, should_deny)
CASES = [
    ("gh api create after own resolve denies", API_CREATE, [WAKE, *resolve(True)], True),
    ("MCP create after own resolve denies", MCP_CREATE, [WAKE, *resolve(True)], True),
    ("gh pr create after own resolve denies", bash("git push -u origin b && gh pr create --fill"),
     [WAKE, *resolve(True)], True),
    ("create with -X POST after own resolve denies",
     bash("gh api -X POST repos/o/r/pulls --input body.json"), [WAKE, *resolve(True)], True),
    ("create via thread_id equal to own denies", API_CREATE, [WAKE, *resolve(True, OWN)], True),
    ("reopened after resolve allows", API_CREATE, [WAKE, *resolve(True), *resolve(False)], False),
    ("never resolved allows", API_CREATE, [WAKE], False),
    ("resolve denied by a hook does not count", API_CREATE, [WAKE, *resolve(True, error=True)], False),
    ("resolving another thread does not count", API_CREATE, [WAKE, *resolve(True, OTHER)], False),
    ("coordinator is not checked", API_CREATE, [COORD_WAKE, *resolve(True)], False),
    ("listing PRs is not a create", bash("gh api repos/o/r/pulls?state=open"),
     [WAKE, *resolve(True)], False),
    ("GET with fields is not a create", bash("gh api -X GET repos/o/r/pulls -f state=open"),
     [WAKE, *resolve(True)], False),
    ("commenting on a PR is not a create",
     bash("gh api repos/o/r/pulls/5/comments -f body=x"), [WAKE, *resolve(True)], False),
    ("merging is not a create", bash("gh api -X PUT repos/o/r/pulls/5/merge"),
     [WAKE, *resolve(True)], False),
    ("other tool is not checked", ("Read", {"file_path": "x"}), [WAKE, *resolve(True)], False),
    ("git push after own resolve denies", bash("git push -u origin claude/x"),
     [WAKE, *resolve(True)], True),
    ("git push before any resolve allows", bash("git push -u origin claude/x"), [WAKE], False),
    ("not-clean post after own resolve denies", NOT_CLEAN_POST, [WAKE, *resolve(True)], True),
    ("clean post after own resolve allows", CLEAN_POST, [WAKE, *resolve(True)], False),
    ("resolve after a not-clean post denies", RESOLVE_CALL, [WAKE, *post(NOT_CLEAN_TEXT)], True),
    ("resolve after a later clean post allows", RESOLVE_CALL,
     [WAKE, *post(NOT_CLEAN_TEXT), *post(CLEAN_TEXT)], False),
    ("resolving another thread after a not-clean post allows",
     (RESOLVE, {"resolved": True, "thread_id": OTHER}), [WAKE, *post(NOT_CLEAN_TEXT)], False),
    ("reopening is never denied", (RESOLVE, {"resolved": False}),
     [WAKE, *post(NOT_CLEAN_TEXT), *resolve(True)], False),
    # Regression for the 2026-12-01 order: main PR merged, UMS started, the
    # thread resolved, then UMS committed, pushed and opened its lesson PR.
    ("regression: UMS started, resolved, then push",
     bash("git commit -qm 'ums: lesson' && git push -u origin claude/ums"),
     [WAKE, *ums_started(), *resolve(True)], True),
    ("regression: UMS started, resolved, then lesson PR", API_CREATE,
     [WAKE, *ums_started(), *resolve(True)], True),
    ("regression fixed: reopened before the lesson PR", API_CREATE,
     [WAKE, *ums_started(), *resolve(True), *resolve(False)], False),
]


def run(tool, tool_input, entries):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "t.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for e in entries:
                fh.write(json.dumps(e) + "\n")
        payload = {"tool_name": tool, "tool_input": tool_input, "transcript_path": path}
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                             capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise AssertionError(f"exit {out.returncode}: {out.stderr}")
    if not out.stdout.strip():
        return False
    return json.loads(out.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def main() -> int:
    failures = 0
    for name, (tool, tool_input), entries, want in CASES:
        got = run(tool, tool_input, entries)
        if got != want:
            failures += 1
            print(f"FAIL {name}: deny={got}, want {want}")
        else:
            print(f"ok   {name}")
    # A malformed payload fails open.
    out = subprocess.run([sys.executable, HOOK], input="not json",
                         capture_output=True, text=True, timeout=30)
    if out.returncode != 0 or out.stdout.strip():
        failures += 1
        print("FAIL malformed payload should pass silently")
    print(f"{len(CASES) + 1 - failures}/{len(CASES) + 1} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
