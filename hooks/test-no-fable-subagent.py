#!/usr/bin/env python3
"""Test no-fable-subagent.py: a subagent runs on Fable only by a choice with reasons.

Run:  python3 hooks/test-no-fable-subagent.py hooks/no-fable-subagent.py
"""
import json
import os
import shutil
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
check("the denial shows the line to write and the cheaper tiers",
      "Model-fit: fable --" in out["hookSpecificOutput"]["permissionDecisionReason"]
      and "sonnet" in out["hookSpecificOutput"]["permissionDecisionReason"])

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

WHY = ("Model-fit: fable -- the proof has three interacting cases to check; "
       "Alternative: opus -- it missed one of those cases on the last round")
for value in ("fable", "claude-fable-5-2", "Claude Fable 5.2"):
    rc, out = run(agent(model=value, prompt="review the proof\n" + WHY))
    check(f"model={value} with written reasons is allowed", out == {})

rc, out = run(agent(prompt="review the proof\n" + WHY))
check("reasons do not excuse an inherited launch: `model` is still required", decision(out) == "deny")

rc, out = run(agent(model="sonnet", prompt="review the proof\n" + WHY))
check("a launch on another tier is not judged here", out == {})

for name, line in (
    ("no Alternative", WHY.split("; Alternative")[0]),
    ("an Alternative that is Fable too", WHY.replace("Alternative: opus", "Alternative: fable")),
    ("an Alternative with no reason", WHY.split(" -- it missed")[0]),
    ("a Model-fit line for another model", WHY.replace("Model-fit: fable", "Model-fit: sonnet")),
    ("a one-word reason", WHY.replace("the proof has three interacting cases to check", "hard")),
    ("no reason", WHY.replace(" -- the proof has three interacting cases to check", "")),
    ("the template unfilled", "Model-fit: fable -- <why it fits this task>; "
                              "Alternative: opus -- <why it was rejected for this task>"),
):
    rc, out = run(agent(model="fable", prompt="review the proof\n" + line))
    check(f"model=fable with {name} is denied", decision(out) == "deny")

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

NOT_BEST = "; Fable: not the best fit because this is mechanical renaming work"
rc, out = run(agent(model="fable", prompt=WHY + NOT_BEST))
check("a line that argues against Fable is denied", decision(out) == "deny")
rc, out = run(agent(model="fable", prompt=WHY + "; Fable: chosen because every case has to be held at once"))
check("the full thread form is accepted for a subagent", out == {})
rc, out = run(agent(model="fable", description=WHY))
check("reasons outside the prompt do not count", decision(out) == "deny")
p = agent(model="fable", message="review the proof\n" + WHY)
p["tool_name"] = "spawn_agent"
del p["tool_input"]["prompt"]
rc, out = run(p)
check("spawn_agent's `message` is read as the prompt", out == {})

lone = tempfile.mkdtemp()
shutil.copy(HOOK, lone)
res = subprocess.run([sys.executable, os.path.join(lone, os.path.basename(HOOK))],
                     input=json.dumps(agent(model="fable", prompt=WHY)), capture_output=True, encoding="utf-8")
check("without require-model-choice.py beside it, a Fable launch is denied and says why",
      '"deny"' in res.stdout and "did not load" in res.stdout)
shutil.rmtree(lone)

rc, out = run(agent(model="fable"), {"FABLE_SUBAGENT_OK": "1"})
check("the retired FABLE_SUBAGENT_OK=1 does not stand in for reasons", decision(out) == "deny")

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
