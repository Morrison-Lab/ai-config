#!/usr/bin/env python3
"""Tests for hooks/no-blocked-host-without-access-request.py; optional arg: hook path."""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-blocked-host-without-access-request.py")
POST = "mcp__hearthbot__post_message"
RELAY = "mcp__claude-code-remote__send_message"
PR = "mcp__github__create_pull_request"
# The founding wording (CSCI 201 thread "Link MATH 309 from the course site", 2026-12-10).
FOUNDING = "This session's network settings block stanford.edu."
FOUNDING_ASK = "If you allow stanford.edu in the environment's network settings, I'll read both."


def transcript(lines):
    handle = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
    handle.write("\n".join(lines) + "\n")
    handle.close()
    return handle.name


def call(name):
    return json.dumps({"message": {"content": [
        {"type": "tool_use", "name": name, "input": {"url": "https://stanford.edu/", "scope": "site"}}]}})


def run(tool, tool_input, env=None):
    env = dict(env or {})
    payload = {"tool_name": tool, "tool_input": tool_input}
    if "TRANSCRIPT" in env:
        payload["transcript_path"] = transcript(env.pop("TRANSCRIPT"))
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, text=True, timeout=20, env={**os.environ, **env})
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out.get("permissionDecision") == "deny"


CASES = [
    ("the founding report denies", POST, {"text": FOUNDING}, True, {}),
    ("the founding ask denies", POST, {"text": FOUNDING_ASK}, True, {}),
    ("blocked by the network policy denies", POST,
     {"text": "The syllabus PDF is blocked by the network policy."}, True, {}),
    ("not on the allowlist denies", RELAY,
     {"session_id": "@parent", "message": "stanford.edu isn't on the allowlist, so I skipped it."}, True, {}),
    ("the proxy refused denies", POST,
     {"text": "The agent proxy refused stanford.edu with a 403."}, True, {}),
    ("add it to the allowed domains denies", PR,
     {"title": "t", "body": "Please add stanford.edu to the allowed domains and I'll finish."}, True, {}),
    ("paste into settings denies", POST,
     {"text": "Paste these two lines into the session's settings."}, True, {}),
    ("a gh pr body denies", "Bash",
     {"command": f"gh pr create --title t --body {json.dumps(FOUNDING)}"}, True, {}),
    ("an empty transcript denies", POST, {"text": FOUNDING}, True,
     {"TRANSCRIPT": [json.dumps({"message": {"content": "hello"}})]}),
    ("a browser request_access passes", POST, {"text": FOUNDING}, False,
     {"TRANSCRIPT": [call("mcp__remote-devices__Claude_Browser__request_access")]}),
    ("an update_environment card passes", POST, {"text": FOUNDING_ASK}, False,
     {"TRANSCRIPT": [call("mcp__claude-code-remote__update_environment")]}),
    ("the rule itself passes", POST,
     {"text": "Never ask Ezra to allow a host in the network settings; request access instead."}, False, {}),
    ("stating the request rule passes", POST,
     {"text": "When the session's network policy blocks a host, request it yourself with the browser's "
              "`request_access` or an `update_environment` card."}, False, {}),
    ("reporting the request passes", POST,
     {"text": "The network settings blocked stanford.edu, so I requested access and read it."}, False, {}),
    ("another allowlist passes", POST,
     {"text": "Add the script to the allowlist in the repo so the check skips it."}, False, {}),
    ("adding the host to the allowed domains denies", POST,
     {"text": "Add the host to the allowed domains and I'll read it."}, True, {}),
    ("a quote passes", POST,
     {"text": "The thread said \"the network settings block stanford.edu\", which the hook refuses now."}, False, {}),
    ("a fenced report passes", POST, {"text": "```\n" + FOUNDING + "\n```"}, False, {}),
    ("an unrelated block passes", POST,
     {"text": "The merge gate blocked the merge until the review finished."}, False, {}),
    ("a server 403 passes", POST,
     {"text": "The WWU server itself returns 403 for the page, even in your browser."}, False, {}),
    ("a non-post tool passes", "Read", {"file_path": "/tmp/x", "text": FOUNDING}, False, {}),
    ("the override passes", POST, {"text": FOUNDING}, False, {"ALLOW_BLOCKED_HOST_REPORT": "1"}),
    ("a Bash override prefix passes", "Bash",
     {"command": f"ALLOW_BLOCKED_HOST_REPORT=1 gh pr create --title t --body {json.dumps(FOUNDING)}"},
     False, {}),
]


def main():
    failures = 0
    for name, tool, tool_input, want, env in CASES:
        got = run(tool, tool_input, env)
        if got != want:
            failures += 1
            print(f"FAIL: {name}: want deny={want}, got {got}")
    print(f"{len(CASES) - failures}/{len(CASES)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
