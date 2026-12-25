#!/usr/bin/env python3
"""Test no-fable-subagent.py: a subagent runs on Fable only when its launch says why.

Run:  python3 hooks/test-no-fable-subagent.py hooks/no-fable-subagent.py
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1]
passes = failures = 0


def transcript(model):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        fh.write(json.dumps({"type": "user", "message": {"content": "hi"}}) + "\n")
        fh.write(json.dumps({"type": "assistant", "message": {"model": model, "content": []}}) + "\n")
        fh.write(json.dumps({"type": "user", "message": {"content": "next"}}) + "\n")
    return path


def run(payload, env_extra=None):
    env = dict(os.environ)
    env.pop("FABLE_SUBAGENT_OK", None)
    env.update(env_extra or {})
    res = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                         capture_output=True, encoding="utf-8", env=env)
    out = json.loads(res.stdout) if res.stdout.strip() else {}
    return res.returncode, out


def check(name, cond):
    global passes, failures
    passes += cond
    failures += (not cond)
    print(("PASS: " if cond else "FAIL: ") + name)


FABLE = transcript("claude-fable-5-1")
SONNET = transcript("claude-sonnet-5")


def agent(model=None, tpath=FABLE, **extra):
    inp = {"description": "x", "prompt": "do it", "subagent_type": "general-purpose"}
    if model is not None:
        inp["model"] = model
    inp.update(extra)
    p = {"tool_name": "Agent", "tool_input": inp}
    if tpath:
        p["transcript_path"] = tpath
    return p


def decision(out):
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision")


rc, out = run(agent(model="fable", tpath=SONNET))
check("model=fable is denied even in a non-Fable session", decision(out) == "deny")
check("the denial names the Fable-fit line and the cheaper tiers",
      "Fable-fit:" in out["hookSpecificOutput"]["permissionDecisionReason"]
      and "sonnet" in out["hookSpecificOutput"]["permissionDecisionReason"])

REASON = "Fable-fit: the proof has three interacting invariants a smaller tier missed\n"
rc, out = run(agent(model="fable", prompt=REASON + "do it"))
check("model=fable with a Fable-fit reason is silent", out == {})

rc, out = run(agent(model="fable", prompt="do it\n  Fable-fit: the bug spans four hooks and two harnesses"))
check("a Fable-fit line anywhere in the prompt counts", out == {})

rc, out = run(agent(model="fable", prompt="Fable-fit: hard task\ndo it"))
check("a Fable-fit reason under four words is denied", decision(out) == "deny")

rc, out = run(agent(model="fable", prompt="Fable-fit: <why this task needs Fable here>\ndo it"))
check("an unfilled Fable-fit template is denied", decision(out) == "deny")

rc, out = run(agent(model="fable", prompt="do it; Fable-fit: the proof has three hard invariants"))
check("Fable-fit must start its own line", decision(out) == "deny")

rc, out = run(agent(prompt=REASON + "do it"))
check("an inherited Fable launch is denied even with a Fable-fit reason", decision(out) == "deny")

rc, out = run(agent())
check("no model in a Fable session is denied (inherit is the violation)", decision(out) == "deny")
check("the denial names the inherited session model",
      "claude-fable-5-1" in out["hookSpecificOutput"]["permissionDecisionReason"])

rc, out = run(agent(model="sonnet"))
check("model=sonnet in a Fable session is silent", out == {})

rc, out = run(agent(model="haiku"))
check("model=haiku in a Fable session is silent", out == {})

rc, out = run(agent(tpath=SONNET))
check("no model in a Sonnet session is silent", out == {})

rc, out = run(agent(tpath=None))
check("no model and no transcript is not denied", decision(out) is None)
check("no model and no transcript adds a note",
      "could not be read" in (out.get("hookSpecificOutput") or {}).get("additionalContext", ""))

rc, out = run(agent(tpath="/nonexistent/transcript.jsonl"))
check("no model and an unreadable transcript is not denied", decision(out) is None)

rc, out = run(agent(model="fable"), {"FABLE_SUBAGENT_OK": "1"})
check("the retired FABLE_SUBAGENT_OK=1 no longer stands in for a reason", decision(out) == "deny")

rc, out = run(agent(model="Claude Fable 5.1"))
check("a display-name model containing Fable is denied", decision(out) == "deny")

wf = {"tool_name": "Workflow", "tool_input": {"script": "export const meta={}"}, "transcript_path": FABLE}
rc, out = run(wf)
check("Workflow in a Fable session warns, never denies",
      decision(out) is None and "agent()" in (out.get("hookSpecificOutput") or {}).get("additionalContext", ""))
check("Workflow warning carries a systemMessage", bool(out.get("systemMessage")))

wf["transcript_path"] = SONNET
rc, out = run(wf)
check("Workflow in a Sonnet session is silent", out == {})

rc, out = run({"tool_name": "Bash", "tool_input": {"command": "echo fable"}, "transcript_path": FABLE})
check("a Bash call is ignored", out == {})

res = subprocess.run([sys.executable, HOOK, "--dry-run", json.dumps(agent(model="sonnet"))],
                     capture_output=True, encoding="utf-8")
check("--dry-run prints the empty PreToolUse shape when silent",
      json.loads(res.stdout) == {"hookSpecificOutput": {"hookEventName": "PreToolUse"}})

res = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, encoding="utf-8")
check("malformed stdin exits 0 with no output", res.returncode == 0 and not res.stdout.strip())

# `spawn_agent` is Codex's launch tool, which the hook ignored until
# ai-config#3740 moved the names into scripts/lib/tool_names.py.
for name in ("Task", "invoke_subagent", "spawn_agent", "collaboration.spawn_agent"):
    p = agent(); p["tool_name"] = name
    rc, out = run(p)
    check(f"tool name {name} is judged like Agent (denied when inheriting Fable)", decision(out) == "deny")

rc, out = run(agent(model=""))
check("an empty-string model is treated as absent and denied in a Fable session", decision(out) == "deny")


fd, big = tempfile.mkstemp(suffix=".jsonl")
with os.fdopen(fd, "w") as fh:
    fh.write(json.dumps({"type": "assistant", "message": {"model": "claude-sonnet-5", "content": []}}) + "\n")
    for _ in range(3000):
        fh.write(json.dumps({"type": "user", "message": {"content": "x" * 200}}) + "\n")
    fh.write(json.dumps({"type": "assistant", "message": {"model": "claude-fable-5-1", "content": []}}) + "\n")
rc, out = run(agent(tpath=big))
check("a transcript larger than the tail window is read from its tail", decision(out) == "deny")
os.unlink(big)

for p in (FABLE, SONNET):
    os.unlink(p)
print(f"\n{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
