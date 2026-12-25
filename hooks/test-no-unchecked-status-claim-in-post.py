#!/usr/bin/env python3
"""Test no-unchecked-status-claim-in-post.py (ai-config#4830).

Every case runs this hook alone, at send time: the Stop hooks whose checks it
borrows are never invoked by the harness here.

Run: python3 hooks/test-no-unchecked-status-claim-in-post.py \
       hooks/no-unchecked-status-claim-in-post.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time

HOOK = sys.argv[1]
POST = "mcp__hearthbot__post_message"
FAILS = []
RUNS = 0


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def tool(name, tid="t1", **inp):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def result(text, tid="t1"):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": text}]}}


def run(records, text, tmp, name=POST, transcript=True):
    """(decision, context) for posting `text` after `records`; `tmp` holds the markers."""
    path = os.path.join(tmp, "session.jsonl")
    with open(path, "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in records)
    payload = {"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": {"text": text}}
    if transcript:
        payload["transcript_path"] = path
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                          encoding="utf-8", env={**os.environ, "TMPDIR": tmp, "TEMP": tmp, "TMP": tmp})
    if proc.returncode:
        return f"exit {proc.returncode}: {proc.stderr[-300:]}", ""
    if not proc.stdout.strip():
        return "allow", ""
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    return (out.get("permissionDecision", "allow"),
            out.get("additionalContext") or out.get("permissionDecisionReason") or "")


def check(label, got, want):
    global RUNS
    RUNS += 1
    if got != want:
        FAILS.append(label)
    print(f"  {'ok  ' if got == want else 'FAIL'}  {label}" + ("" if got == want else f": {got!r}"))


PARTIAL = [user("status?"), tool("mcp__github__pull_request_read", method="get_check_runs", pullNumber=2858),
           result("all success")]
COMPLETE = [user("status?"), tool("Bash", command="python3 scripts/check-pr-fully-clean.py 2858 -R o/r"),
            result("FULLY CLEAN")]
PUSH = tool("Bash", "p1", command="git push origin HEAD")
CLEAN = "[#2858](https://github.com/o/r/pull/2858) is fully clean on its current head."
OTHER = "#651 is fully clean."
WILL = "[#2858](https://github.com/o/r/pull/2858) will be merged as soon as CI passes."
MERGE = tool("Bash", "m1", command="gh api -X PUT repos/o/r/pulls/2858/merge -f sha=abc")

# (label, transcript, text, tool, wanted decision)
CASES = [
    ("clean, read from get_check_runs only", PARTIAL, CLEAN, POST, "deny"),
    ("the same claim in an edit", PARTIAL, CLEAN, "mcp__hearthbot__edit_message", "deny"),
    *((f"the same claim through {t}", PARTIAL, CLEAN, f"mcp__hearthbot__{t}", "deny")
      for t in ("reply", "update_message")),
    ("clean, read from the checker", COMPLETE, CLEAN, POST, "allow"),
    ("a clean claim older than the last push", [*COMPLETE, PUSH, result("ok", "p1")], CLEAN, POST, "deny"),
    ("a future merge nothing confirms", [user("go")], WILL, POST, "deny"),
    ("a merge that was made", [user("go"), MERGE, result("true", "m1")],
     "Merged [#2858](https://github.com/o/r/pull/2858).", POST, "allow"),
    ("counts without a clean claim", PARTIAL, "13 pass, 5 pending.", POST, "allow"),
    ("no claim about a pull request", PARTIAL, "Which of the two names do you prefer?", POST, "allow"),
    ("a message to the coordinator", PARTIAL, CLEAN, "mcp__hearthbot__message_coordinator", "allow"),
    ("an earlier post that names a push is no push",
     [*COMPLETE, tool(POST, "q1", text="I ran `git push origin main`."), result("sent", "q1")], CLEAN, POST, "allow"),
    ("an earlier post that names the checker is no check",
     [*PARTIAL, tool(POST, "q1", text="Running check-pr-fully-clean.py 2858 now."), result("sent", "q1")],
     CLEAN, POST, "deny"),
    ("empty text", PARTIAL, "  ", POST, "allow"),
]
for label, records, text, name, want in CASES:
    with tempfile.TemporaryDirectory() as tmp:
        check(label, run(records, text, tmp, name)[0], want)

with tempfile.TemporaryDirectory() as tmp:
    first, reason = run(PARTIAL, CLEAN, tmp)
    check("the denial names its hook and the way past a false alarm",
          (first, "no-unchecked-status-claim-in-post" in reason, "post the same text again" in reason),
          ("deny", True, True))
    check("the same text is denied once", run(PARTIAL, CLEAN, tmp)[0], "allow")
    check("another claim is still denied", run(PARTIAL, CLEAN + " Nothing is left.", tmp)[0], "deny")
    check("no trial transcript is left behind",
          [f for f in os.listdir(tmp) if f.startswith("tmp")], [])

with tempfile.TemporaryDirectory() as tmp:
    decision, context = run(COMPLETE, OTHER, tmp)
    check("a claim the Stop hook only warns about goes out with the warning",
          (decision, bool(context)), ("allow", True))

with tempfile.TemporaryDirectory() as tmp:
    check("no transcript path fails open or judges the text alone",
          run([], "Which name do you prefer?", tmp, transcript=False)[0], "allow")

for junk in ("", "not json", "[]", '{"tool_name": "%s", "tool_input": []}' % POST):
    proc = subprocess.run([sys.executable, HOOK], input=junk, capture_output=True, encoding="utf-8")
    check(f"fails open on {junk[:20]!r}", (proc.returncode, proc.stdout), (0, ""))

with tempfile.TemporaryDirectory() as tmp:
    filler = [tool("Bash", f"f{n}", command="echo " + "x" * 400) for n in range(10000)]
    start = time.monotonic()
    decision = run([*filler, *PARTIAL], CLEAN, tmp)[0]
    took = time.monotonic() - start
    # The hook's limit is 20 s; a loaded CI machine takes about four times as long as a laptop.
    check(f"a 5 MB transcript is judged well within the 20 s limit ({took:.1f} s)",
          (decision, took < 8), ("deny", True))

print(f"\n{RUNS} checks, {len(FAILS)} failure(s)")
sys.exit(bool(FAILS))
