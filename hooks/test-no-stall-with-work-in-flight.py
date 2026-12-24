#!/usr/bin/env python3
"""Tests for hooks/no-stall-with-work-in-flight.py (ai-config#1774)."""
import json
import os
import subprocess
import sys
import tempfile
import uuid

# structured-output: none: the codex command is fixture text for the hook's launch matcher.
HOOK = os.path.join(os.path.dirname(os.path.realpath(__file__)), "no-stall-with-work-in-flight.py")
NOW = "2026-08-20T17:40:00Z"
POST = "mcp__hearthbot__post_message"
LATER = "mcp__claude-code-remote__send_later"
TRIGGER = "mcp__claude-code-remote__create_trigger"
SBATCH = "sbatch --array=1-40 run_fits.sh"
NOHUP = "nohup python3 sweep.py > sweep.log 2>&1 &"
CODEX = "codex exec 'review the diff' > review.txt 2>&1 &"
# The two stalls of 2026-08-19/20 ended on offers of this shape.
INCIDENT_1 = "I'll keep digging into the slow tasks unless you'd rather I stop here."
INCIDENT_2 = "The array is at 31 of 40. Want me to look at the failed tasks next?"
STATEMENT = "The array is at 31 of 40. I will check it again at 10:30 PT."

_n = [0]


def user(ts, text="wake"):
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": text}}


def assistant_text(ts, text):
    return {"type": "assistant", "timestamp": ts,
            "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}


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


def bash(ts, command, **kw):
    background = kw.pop("background", False)
    inp = {"command": command}
    if background:
        inp["run_in_background"] = True
    return tool(ts, "Bash", inp, **kw)


def flat(*parts):
    return [e for p in parts for e in (p if isinstance(p, list) else [p])]


def turn(*calls, closing=INCIDENT_1):
    """A wake, the given calls, then a closing post."""
    parts = [user("2026-08-20T17:00:00Z")]
    parts.extend(calls)
    if closing is not None:
        parts.append(tool("2026-08-20T17:35:00Z", POST, {"text": closing}))
    return flat(*parts)


LAUNCH = bash("2026-08-20T17:05:00Z", SBATCH, result="Submitted batch job 4417")

CASES = [
    # (name, entries, expect block)
    ("incident 1: sbatch, then an offer 'unless you'd rather'", turn(LAUNCH), True),
    ("incident 2: sbatch, then 'Want me to ...?'", turn(LAUNCH, closing=INCIDENT_2), True),
    ("a nohup job in the background of the shell", turn(
        bash("2026-08-20T17:05:00Z", NOHUP)), True),
    ("a codex exec sent to the background", turn(
        bash("2026-08-20T17:05:00Z", CODEX)), True),
    ("the closing text is the assistant's own, not a post", flat(
        user("2026-08-20T17:00:00Z"), LAUNCH,
        assistant_text("2026-08-20T17:35:00Z", INCIDENT_1)), True),
    ("a launch from an earlier turn still counts", flat(
        turn(LAUNCH, closing="Submitted."), user("2026-08-20T17:30:00Z"),
        tool("2026-08-20T17:35:00Z", POST, {"text": INCIDENT_2})), True),
    ("a question that ends in a link still counts", turn(
        LAUNCH, closing="Should I open [the log](https://example.org/log) next?"), True),
    # Negative controls.
    ("a question with no background work", turn(
        bash("2026-08-20T17:05:00Z", "ls")), False),
    ("a launch and a closing statement, no question", turn(LAUNCH, closing=STATEMENT), False),
    ("a launch whose closing is a link's query string", turn(
        LAUNCH, closing="Logged at [the run](https://example.org/r?id=4417)."), False),
    ("a question inside code is no question", turn(
        LAUNCH, closing="The job runs `what next?` and is done at 10:30 PT."), False),
    ("a stopping-point line is not the closing question", turn(
        LAUNCH, closing=STATEMENT + "\n\n**Stopping Point**: Not a clean stopping point?"), False),
    ("grep for sbatch is no launch", turn(
        bash("2026-08-20T17:05:00Z", "grep sbatch notes.md")), False),
    ("a foreground-tracked background Bash is no launch", turn(
        bash("2026-08-20T17:05:00Z", SBATCH, background=True)), False),
    ("a failed submission is no launch", turn(
        bash("2026-08-20T17:05:00Z", SBATCH, error=True, result="sbatch: error")), False),
    # Wakes armed after the launch.
    ("a Monitor armed after the launch", turn(
        LAUNCH, tool("2026-08-20T17:06:00Z", "Monitor", {"command": "tail -f run.log"})), False),
    ("a send_later still in the future", turn(
        LAUNCH, tool("2026-08-20T17:06:00Z", LATER, {"delay_minutes": 120})), False),
    ("a send_later that already fired", turn(
        LAUNCH, tool("2026-08-20T17:06:00Z", LATER, {"delay_minutes": 1})), True),
    ("a ScheduleWakeup after the launch", turn(
        LAUNCH, tool("2026-08-20T17:06:00Z", "ScheduleWakeup", {"delaySeconds": 600})), False),
    ("a trigger after the launch", turn(
        LAUNCH, tool("2026-08-20T17:06:00Z", TRIGGER, {})), False),
    ("a background wait after the launch", turn(
        LAUNCH, bash("2026-08-20T17:06:00Z", "sleep 3000", background=True)), False),
    ("a Monitor armed BEFORE the launch covers nothing", turn(
        tool("2026-08-20T17:01:00Z", "Monitor", {"command": "tail -f old.log"}), LAUNCH), True),
    ("a failed send_later does not count", turn(
        LAUNCH, tool("2026-08-20T17:06:00Z", LATER, {"delay_minutes": 120}, error=True)), True),
    # The work reaches a terminal state.
    ("scancel ends it", turn(
        LAUNCH, bash("2026-08-20T17:20:00Z", "scancel 4417")), False),
    ("sacct shows every task COMPLETED", turn(
        LAUNCH, bash("2026-08-20T17:30:00Z", "sacct -j 4417 -o State",
                     result="COMPLETED\nCOMPLETED")), False),
    ("sacct shows a task still RUNNING", turn(
        LAUNCH, bash("2026-08-20T17:30:00Z", "sacct -j 4417 -o State",
                     result="COMPLETED\nRUNNING")), True),
    ("squeue lists no job", turn(
        LAUNCH, bash("2026-08-20T17:30:00Z", "squeue -u me",
                     result="JOBID PARTITION NAME USER ST TIME")), False),
    ("a failed squeue query does not show the work finished", turn(
        LAUNCH, bash("2026-08-20T17:30:00Z", "squeue -u me",
                     result="squeue: error: Unable to contact slurm controller")), True),
    ("a wake armed between two launches covers only the first", turn(
        LAUNCH, tool("2026-08-20T17:10:00Z", "Monitor", {"command": "tail -f log"}),
        bash("2026-08-20T17:20:00Z", "sbatch --array=1-8 retry.sh")), True),
    ("squeue lists a job row", turn(
        LAUNCH, bash("2026-08-20T17:30:00Z", "squeue -u me",
                     result="JOBID PARTITION NAME USER ST TIME\n 4417 cpu fits me R 3:00")), True),
    ("a second launch after the first finished", turn(
        LAUNCH, bash("2026-08-20T17:20:00Z", "scancel 4417"),
        bash("2026-08-20T17:21:00Z", "sbatch --array=1-8 retry.sh")), True),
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
    blocked = out1.get("decision") == "block" and "still running" in out1.get("reason", "")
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
