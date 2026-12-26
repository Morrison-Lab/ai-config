#!/usr/bin/env python3
"""Tests for hooks/no-idle-stop-with-open-pr.py (ai-config#6506)."""
import json
import os
import subprocess
import sys
import tempfile
import uuid

HOOK = os.path.join(os.path.dirname(os.path.realpath(__file__)), "no-idle-stop-with-open-pr.py")
NOW = "2026-12-04T18:30:00Z"
SUB = "mcp__claude-code-remote__subscribe_pr_activity"
UNSUB = "mcp__claude-code-remote__unsubscribe_pr_activity"
POST = "mcp__hearthbot__post_message"
LATER = "mcp__claude-code-remote__send_later"
CARD = "mcp__hearthbot__request_decision"
CREATE = "mcp__github__create_pull_request"
LDS = {"owner": "Morrison-Lab", "repo": "lds", "pullNumber": 3710}

_n = [0]


def user(ts, text="continue"):
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": text}}


def tool(ts, name, inp=None, error=False, result="ok"):
    """A tool_use entry followed by its tool_result, as the transcript records them."""
    _n[0] += 1
    ident = f"t{_n[0]}"
    return [
        {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": ident, "name": name, "input": inp or {}}]}},
        {"type": "user", "timestamp": ts, "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": ident, "is_error": error, "content": result}]}},
    ]


def flat(*parts):
    return [e for p in parts for e in (p if isinstance(p, list) else [p])]


OPEN_IDLE = {"morrison-lab/lds#3710": {"state": "open", "running": 0}}
OPEN_RUNNING = {"morrison-lab/lds#3710": {"state": "open", "running": 2}}
MERGED = {"morrison-lab/lds#3710": {"state": "closed", "running": 0}}
PUSH = {"command": "git push -u origin claude/x"}

BASE = flat(user("2026-12-04T17:00:00Z", "wake"), tool("2026-12-04T17:01:00Z", SUB, LDS))

CASES = [
    # (name, entries, live state, expect block)
    ("the lds#3710 stall: open, idle, not FINAL, no wake", flat(
        BASE, user("2026-12-04T18:20:00Z", "wake"),
        tool("2026-12-04T18:25:00Z", POST, {"text": "Every check on lds#3710 passes except the review gate."})),
     OPEN_IDLE, True),
    ("a check still running: the subscription will wake it", flat(
        BASE, tool("2026-12-04T18:25:00Z", POST, {"text": "lds#3710 CI running."})),
     OPEN_RUNNING, False),
    ("PR merged", flat(BASE), MERGED, False),
    ("reported FINAL", flat(
        BASE, tool("2026-12-04T18:25:00Z", POST, {"text": "lds#3710 is FINAL: type merge lds#3710."})),
     OPEN_IDLE, False),
    ("a push after the FINAL report re-arms", flat(
        BASE, tool("2026-12-04T18:00:00Z", POST, {"text": "lds#3710 is FINAL."}),
        tool("2026-12-04T18:10:00Z", "Bash", PUSH)),
     OPEN_IDLE, True),
    ("a later non-FINAL report supersedes FINAL", flat(
        BASE, tool("2026-12-04T18:00:00Z", POST, {"text": "lds#3710 is FINAL."}),
        tool("2026-12-04T18:10:00Z", POST, {"text": "lds#3710 has a new review finding."})),
     OPEN_IDLE, True),
    ("send_later pending in the future", flat(
        BASE, tool("2026-12-04T18:25:00Z", LATER, {"delay_minutes": 20, "message": "check"})),
     OPEN_IDLE, False),
    ("send_later with a zoned clock time in the future", flat(
        BASE, tool("2026-12-04T18:25:00Z", LATER, {"at": "2026-12-04T11:00:00[America/Los_Angeles]"})),
     OPEN_IDLE, False),
    ("send_later that already fired does not count", flat(
        BASE, tool("2026-12-04T17:05:00Z", LATER, {"delay_minutes": 10, "message": "check"})),
     OPEN_IDLE, True),
    ("a failed send_later does not count", flat(
        BASE, tool("2026-12-04T18:25:00Z", LATER, {"delay_minutes": 20}, error=True)),
     OPEN_IDLE, True),
    ("decision card this turn", flat(
        BASE, user("2026-12-04T18:20:00Z", "wake"), tool("2026-12-04T18:25:00Z", CARD, {"question": "q"})),
     OPEN_IDLE, False),
    ("decision card in an earlier turn does not count", flat(
        BASE, tool("2026-12-04T17:10:00Z", CARD, {"question": "q"}), user("2026-12-04T18:20:00Z", "wake")),
     OPEN_IDLE, True),
    ("unsubscribed", flat(BASE, tool("2026-12-04T18:00:00Z", UNSUB, LDS)), OPEN_IDLE, False),
    ("a failed subscribe owns nothing", flat(
        user("2026-12-04T17:00:00Z"), tool("2026-12-04T17:01:00Z", SUB, LDS, error=True)),
     OPEN_IDLE, False),
    ("created by the MCP tool, never subscribed", flat(
        user("2026-12-04T17:00:00Z"),
        tool("2026-12-04T17:01:00Z", CREATE, {}, result='{"html_url": "https://github.com/Morrison-Lab/lds/pull/3710"}')),
     OPEN_IDLE, True),
    ("unknown live state fails open", flat(BASE), {}, False),
]


def run(entries, state, extra=None):
    """Run the hook twice on one payload, returning both stdout strings."""
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "t.jsonl")
        with open(p, "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(e) for e in entries) + "\n")
        s = os.path.join(d, "state.json")
        with open(s, "w", encoding="utf-8") as f:
            json.dump(state, f)
        env = dict(os.environ, NO_IDLE_PR_NOW=NOW, NO_IDLE_PR_STATE=s)
        # A fresh session id keeps agent_notice's once-per-turn sentinel unique to this run.
        payload = dict({"transcript_path": p, "session_id": uuid.uuid4().hex}, **(extra or {}))
        text = json.dumps(payload)
        return [subprocess.run([sys.executable, HOOK], input=text, capture_output=True,
                               text=True, env=env).stdout for _ in range(2)]


fails = 0
for name, entries, state, deny in CASES:
    first, second = run(entries, state)
    out1 = json.loads(first) if first else {}
    out2 = json.loads(second) if second else {}
    blocked = out1.get("decision") == "block" and "lds#3710" in out1.get("reason", "")
    # The second run of a blocked turn degrades to a systemMessage, never a second block.
    ok = blocked == deny and out2.get("decision") != "block"
    print(("PASS: " if ok else "FAIL: ") + name)
    fails += not ok
out = run(CASES[0][1], OPEN_IDLE, {"stop_hook_active": True})[0]
ok = out == ""
print(("PASS: " if ok else "FAIL: ") + "stop_hook_active yields")
fails += not ok
for draft in (True, False):
    row = {"morrison-lab/lds#3710": {"state": "open", "running": 0, "draft": draft}}
    out = json.loads(run(CASES[0][1], row)[0])["reason"]
    ok = ("mark it ready for review" in out) == draft
    print(("PASS: " if ok else "FAIL: ") + f"draft={draft}: the block names the draft only when it is one")
    fails += not ok
r = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
ok = r.returncode == 0 and r.stdout == ""
print(("PASS: " if ok else "FAIL: ") + "bad input fails open")
fails += not ok
sys.exit(1 if fails else 0)
