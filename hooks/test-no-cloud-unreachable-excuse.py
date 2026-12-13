#!/usr/bin/env python3
"""Tests for hooks/no-cloud-unreachable-excuse.py; optional arg: hook path."""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-cloud-unreachable-excuse.py")
POST = "mcp__hearthbot__post_message"
RELAY = "mcp__claude-code-remote__send_message"
PR = "mcp__github__create_pull_request"
# The founding wording (lds#3705, 2026-12-04).
FOUNDING = "The Samsung account rests on Bloomberg's report, which I could not open from the cloud."


def transcript(lines):
    handle = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
    handle.write("\n".join(lines) + "\n")
    handle.close()
    return handle.name


RC_CALL = json.dumps({"message": {"content": [
    {"type": "tool_use", "name": "mcp__hearthbot__start_remote_control",
     "input": {"folder": "/home/user/Documents/GitHub"}}]}})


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
    ("the founding PR body denies", PR, {"title": "t", "body": FOUNDING}, True, {}),
    ("a site that blocks the cloud denies", PR,
     {"title": "t", "body": "I read it in a snapshot because acm.org blocks the cloud."}, True, {}),
    ("a reply denies", POST, {"text": "I couldn't fetch the article from this sandbox."}, True, {}),
    ("the relay denies", RELAY,
     {"session_id": "@parent", "message": "The cloud session can't reach bloomberg.com, so I skipped it."},
     True, {}),
    ("an issue comment denies", "mcp__github__add_issue_comment",
     {"body": "The egress proxy blocked the download."}, True, {}),
    ("unreachable from the container denies", POST,
     {"text": "The PDF is unreachable from the container."}, True, {}),
    ("a gh pr body denies", "Bash",
     {"command": f"gh pr create --title t --body {json.dumps(FOUNDING)}"}, True, {}),
    ("a domain inside the window denies", POST,
     {"text": "I was unable to reach acm.org from this sandbox."}, True, {}),
    ("a URL inside the window denies", POST,
     {"text": "I couldn't fetch https://www.bloomberg.com/x from the cloud."}, True, {}),
    ("a progressive block denies", POST, {"text": "acm.org is blocking cloud sessions."}, True, {}),
    ("isn't reachable denies", POST, {"text": "The report isn't reachable from the cloud."}, True, {}),
    ("an excuse after a blockquote still denies", POST,
     {"text": "> Ezra asked for the article.\n\nI couldn't open it from the cloud."}, True, {}),
    ("handing it to the user on the Mac denies", POST,
     {"text": "I couldn't open it from the cloud; can you check on your Mac?"}, True, {}),
    ("an empty Wayback denies", POST,
     {"text": "I couldn't reach it from the cloud and the Wayback Machine didn't have it."}, True, {}),
    ("the relay's create_session brief denies", "mcp__claude-code-remote__create_session",
     {"prompt": FOUNDING}, True, {}),
    ("the computer in the next sentence passes", POST,
     {"text": "acm.org blocks the cloud. I opened it on cf463-02 instead."}, False, {}),
    ("a cloud runner blocked on CI passes", POST,
     {"text": "The cloud runner is blocked on CI until the queue drains."}, False, {}),
    ("a local container error passes", POST,
     {"text": "The container failed to read /etc/config, so I fixed the mount."}, False, {}),
    ("a Bash override prefix passes", "Bash",
     {"command": f"ALLOW_CLOUD_UNREACHABLE=1 gh pr create --title t --body {json.dumps(FOUNDING)}"}, False, {}),
    ("naming the computer used passes", POST,
     {"text": "acm.org blocks the cloud, so I read it on cf463-02 instead."}, False, {}),
    ("naming the Wayback Machine passes", PR,
     {"title": "t", "body": "acm.org blocks the cloud, so I read the Wayback Machine snapshot."}, False, {}),
    ("the rule itself passes", POST,
     {"text": "Never say you can't open something from the cloud; use one of the computers."}, False, {}),
    ("a quote passes", POST,
     {"text": "The PR said \"I could not open it from the cloud\", which the hook now refuses."}, False, {}),
    ("an unrelated cloud sentence passes", POST,
     {"text": "The cloud session pushed the branch and opened the PR."}, False, {}),
    ("an unrelated block passes", POST,
     {"text": "The merge gate blocked the merge until the review finished."}, False, {}),
    ("a non-post tool passes", "Read", {"file_path": "/tmp/x", "text": FOUNDING}, False, {}),
    ("a session that tried Remote Control passes", POST, {"text": FOUNDING}, False, {"TRANSCRIPT": [RC_CALL]}),
    ("a session that requested host access passes", POST, {"text": FOUNDING}, False,
     {"TRANSCRIPT": [json.dumps({"message": {"content": [
         {"type": "tool_use", "name": "mcp__remote-devices__Claude_Browser__request_access",
          "input": {"url": "https://www.bloomberg.com/", "scope": "once"}}]}})]}),
    ("a sentence naming the access request passes", POST,
     {"text": "When the network policy blocks a host, request access to it yourself."}, False, {}),
    ("a transcript without Remote Control denies", POST, {"text": FOUNDING}, True,
     {"TRANSCRIPT": [json.dumps({"message": {"content": "hello"}})]}),
    ("a fenced excuse passes", POST, {"text": "```\nI could not open it from the cloud.\n```"}, False, {}),
    ("the override passes", POST, {"text": FOUNDING}, False, {"ALLOW_CLOUD_UNREACHABLE": "1"}),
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
