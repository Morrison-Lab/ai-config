#!/usr/bin/env python3
"""Tests for hooks/no-idle-stop-with-open-step.py (ai-config#6899)."""
import json
import os
import subprocess
import sys
import tempfile
import uuid

HOOK = os.path.join(os.path.dirname(os.path.realpath(__file__)), "no-idle-stop-with-open-step.py")
NOW = "2026-12-17T21:40:00Z"
CHECK = "mcp__hearthbot__update_progress_checklist"
POST = "mcp__hearthbot__post_message"
NOREPLY = "mcp__hearthbot__no_reply_needed"
LATER = "mcp__claude-code-remote__send_later"
TRIGGER = "mcp__claude-code-remote__create_trigger"
SUB = "mcp__claude-code-remote__subscribe_pr_activity"
UNSUB = "mcp__claude-code-remote__unsubscribe_pr_activity"
CARD = "mcp__hearthbot__request_decision"
COORD = "mcp__hearthbot__message_coordinator"
LDS = {"owner": "Morrison-Lab", "repo": "lds", "pullNumber": 3843}

OPEN = "Per-site issues\n\n✓ lds#3843 first half\n○ Rest of lds#3843 and the other per-site issues"
RUNNING = "Per-site issues\n\n✓ lds#3843 first half\n✱ Rest of lds#3843"
DONE = "Per-site issues\n\n✓ lds#3843 first half\n✓ Rest of lds#3843"
NEXT_IS = "Next is the rest of lds#3843, and then the remaining per-site issues."

_n = [0]


def user(ts, text="wake"):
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


def turn(checklist, *calls, closing=NEXT_IS):
    """One turn: a wake, a checklist, the given calls, then the closing post."""
    parts = [user("2026-12-17T21:30:00Z"), tool("2026-12-17T21:31:00Z", CHECK, {"text": checklist})]
    parts.extend(calls)
    if closing is not None:
        parts.append(tool("2026-12-17T21:35:00Z", POST, {"text": closing, "last_message": True}))
    return flat(*parts)


CASES = [
    # (name, entries, expect block)
    ("the 2026-12-17 idle: 'Next is X' with an unstarted step", turn(OPEN), True),
    ("an in-progress step counts as open", turn(RUNNING), True),
    ("every step done", turn(DONE), False),
    ("no checklist at all", flat(
        user("2026-12-17T21:30:00Z"),
        tool("2026-12-17T21:35:00Z", POST, {"text": NEXT_IS})), False),
    ("turn ended with no_reply_needed and an open step", flat(
        turn(OPEN, closing=None), tool("2026-12-17T21:35:00Z", NOREPLY, {"reason": "nothing_to_add"})),
     True),
    ("only the latest checklist counts: later all done", flat(
        turn(OPEN, tool("2026-12-17T21:34:00Z", CHECK, {"text": DONE}))), False),
    ("only the latest checklist counts: later reopened", flat(
        turn(DONE, tool("2026-12-17T21:34:00Z", CHECK, {"text": OPEN}))), True),
    ("an open step from an earlier turn still counts", flat(
        turn(OPEN, closing="Opened lds#3844."), user("2026-12-17T21:38:00Z"),
        tool("2026-12-17T21:39:00Z", POST, {"text": "Thanks."})), True),
    ("send_later pending", turn(OPEN, tool("2026-12-17T21:34:00Z", LATER, {"delay_minutes": 30})), False),
    ("send_later with a zoned clock time in the future", turn(
        OPEN, tool("2026-12-17T21:34:00Z", LATER, {"at": "2026-12-17T14:00:00[America/Los_Angeles]"})),
     False),
    ("send_later that already fired does not count", turn(
        OPEN, tool("2026-12-17T21:34:00Z", LATER, {"delay_minutes": 1})), True),
    ("a failed send_later does not count", turn(
        OPEN, tool("2026-12-17T21:34:00Z", LATER, {"delay_minutes": 30}, error=True)), True),
    ("a trigger this turn", turn(OPEN, tool("2026-12-17T21:34:00Z", TRIGGER, {})), False),
    ("a trigger in an earlier turn does not count", flat(
        user("2026-12-17T20:00:00Z"), tool("2026-12-17T20:01:00Z", TRIGGER, {}), turn(OPEN)), True),
    ("a PR subscription", turn(OPEN, tool("2026-12-17T21:34:00Z", SUB, LDS)), False),
    ("a subscription since unsubscribed", turn(
        OPEN, tool("2026-12-17T21:33:00Z", SUB, LDS), tool("2026-12-17T21:34:00Z", UNSUB, LDS)), True),
    ("a background Bash task this turn", turn(
        OPEN, tool("2026-12-17T21:34:00Z", "Bash", {"command": "quarto render", "run_in_background": True})),
     False),
    ("a foreground Bash call is no wake", turn(
        OPEN, tool("2026-12-17T21:34:00Z", "Bash", {"command": "ls"})), True),
    ("a decision card this turn", turn(OPEN, tool("2026-12-17T21:34:00Z", CARD, {"question": "q"})), False),
    ("a message to the coordinator this turn", turn(OPEN, tool("2026-12-17T21:34:00Z", COORD, {"text": "q"})),
     False),
    ("closing names a blocker", turn(OPEN, closing="The rest of lds#3843 is blocked on lds#3842 merging."),
     False),
    ("closing says it waits for the person", turn(OPEN, closing="Waiting for your merge line on lds#3843."),
     False),
    ("closing asks a question", turn(OPEN, closing="Should the rest go in one PR or two?"), False),
    ("a blocker word inside code does not count", turn(OPEN, closing="Next is `blocked` cleanup in lds#3843."),
     True),
    ("a link's query string is no question", turn(
        OPEN, closing="Next is the rest of lds#3843, from "
                      "[the thread](https://claude.ai/code/project/chan_1?thread=cmsg_2)."), True),
    ("a question that ends in a link still counts", turn(
        OPEN, closing="Should the rest go in [lds#3843](https://github.com/Morrison-Lab/lds/pull/3843)?"),
     False),
    # Accepted false negative: "once" also opens past-tense reports.
    ("a past-tense 'once' report passes (accepted gap)", turn(
        OPEN, closing="Once lds#3842 merged, I opened lds#3843."), False),
    ("'when' and 'after' are not waits", turn(
        OPEN, closing="I opened lds#3844 after the render passed, as when lds#3843 did."), True),
]


def run(entries, extra=None):
    """Run the hook twice on one payload, returning both stdout strings."""
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "t.jsonl")
        with open(p, "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(e) for e in entries) + "\n")
        env = dict(os.environ, NO_IDLE_STEP_NOW=NOW)
        # A fresh session id keeps agent_notice's once-per-turn sentinel unique to this run.
        payload = dict({"transcript_path": p, "session_id": uuid.uuid4().hex}, **(extra or {}))
        text = json.dumps(payload)
        return [subprocess.run([sys.executable, HOOK], input=text, capture_output=True,
                               text=True, env=env).stdout for _ in range(2)]


fails = 0
for name, entries, deny in CASES:
    first, second = run(entries)
    out1 = json.loads(first) if first else {}
    out2 = json.loads(second) if second else {}
    blocked = out1.get("decision") == "block" and "Rest of lds#3843" in out1.get("reason", "")
    # The second run of a blocked turn degrades to a systemMessage, never a second block.
    ok = blocked == deny and out2.get("decision") != "block"
    print(("PASS: " if ok else "FAIL: ") + name)
    fails += not ok
out = run(CASES[0][1], {"stop_hook_active": True})[0]
ok = out == ""
print(("PASS: " if ok else "FAIL: ") + "stop_hook_active yields")
fails += not ok
r = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
ok = r.returncode == 0 and r.stdout == ""
print(("PASS: " if ok else "FAIL: ") + "bad input fails open")
fails += not ok
sys.exit(1 if fails else 0)
