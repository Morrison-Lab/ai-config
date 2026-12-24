#!/usr/bin/env python3
"""Tests for hooks/warn-mcp-body-artifacts.py.

Run: python3 hooks/test-warn-mcp-body-artifacts.py
"""
import importlib.util
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
HOOK_PATH = os.path.join(HERE, "warn-mcp-body-artifacts.py")
spec = importlib.util.spec_from_file_location("hook", HOOK_PATH)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


def call(tool, **args):
    return {"tool_name": "mcp__github__" + tool, "tool_input": args}


# (name, payload, expected number of warnings)
CASES = [
    ("placeholder in prose", call("add_issue_comment", body="run <gha>/check.py"), 1),
    ("placeholder in a code span", call("add_issue_comment", body="run `<gha>/check.py`"), 1),
    ("placeholder in a fence",
     call("create_pull_request", body="```\npython3 <gha>/x.py\n```"), 1),
    ("repeated placeholder is one warning",
     call("add_issue_comment", body="<a1> and <a1> again"), 1),
    ("two different placeholders still one warning per field",
     call("add_issue_comment", body="<a1> and <b2>"), 1),
    ("details tag with closer is html",
     call("add_issue_comment", body="<details>\nx\n</details>"), 0),
    ("details tag with no closer is flagged",
     call("add_issue_comment", body="<details>\nx"), 1),
    ("void tag is html", call("add_issue_comment", body="a<br>b"), 0),
    ("autolink survives", call("add_issue_comment", body="see <https://example.com>"), 0),
    ("email autolink survives", call("add_issue_comment", body="mail <a@b.co>"), 0),
    ("closing tag alone is not a placeholder", call("add_issue_comment", body="x</gha>"), 0),
    ("heredoc terminator ends a commit message",
     call("merge_pull_request", commit_message="Fix it\n\nRefs #1\nMSG\n"), 1),
    ("terminator with trailing blank lines",
     call("merge_pull_request", commit_message="Fix it\nEOF\n\n\n"), 1),
    ("a one-line message of capitals is not a terminator",
     call("merge_pull_request", commit_message="OK"), 0),
    ("a closing sentence is not a terminator",
     call("merge_pull_request", commit_message="Fix it\n\nDone."), 0),
    ("a nine-letter shouted word is not a terminator",
     call("add_issue_comment", body="Fix\nABCDEFGHI"), 0),
    ("both problems in one body give two warnings",
     call("add_issue_comment", body="run <gha>\nEOF"), 2),
    ("title field is not read", call("issue_write", title="<x>", body="fine"), 0),
    ("a read tool is ignored", call("pull_request_read", body="<x>"), 0),
    ("another server is ignored",
     {"tool_name": "mcp__other__add_issue_comment", "tool_input": {"body": "<x>"}}, 0),
    ("non-string body is ignored", call("add_issue_comment", body=5), 0),
    ("missing input is ignored", {"tool_name": "mcp__github__add_issue_comment"}, 0),
]


def run_hook(payload):
    return subprocess.run([sys.executable, HOOK_PATH], input=json.dumps(payload),
                          capture_output=True, text=True, timeout=20)


def main() -> int:
    bad = 0
    for name, payload, want in CASES:
        got = len(hook.warnings(payload))
        ok = got == want
        bad += not ok
        print(("ok   " if ok else f"FAIL (got {got}, want {want}) ") + name)

    proc = run_hook(call("add_issue_comment", body="run <gha>"))
    out = json.loads(proc.stdout) if proc.stdout.strip() else {}
    ctx = out.get("hookSpecificOutput", {}).get("additionalContext", "")
    ok = proc.returncode == 0 and "<gha>" in ctx and "permissionDecision" not in proc.stdout
    bad += not ok
    print(("ok   " if ok else "FAIL ") + "end to end: warns with context and never denies")

    for name, raw in (("garbage stdin", "not json"), ("non-object stdin", "[1]")):
        proc = subprocess.run([sys.executable, HOOK_PATH], input=raw,
                              capture_output=True, text=True, timeout=20)
        ok = proc.returncode == 0 and not proc.stdout.strip()
        bad += not ok
        print(("ok   " if ok else "FAIL ") + f"fails open on {name}")

    print(f"{len(CASES) + 3 - bad} of {len(CASES) + 3} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
