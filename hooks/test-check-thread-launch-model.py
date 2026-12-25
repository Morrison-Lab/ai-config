#!/usr/bin/env python3
"""Test check-thread-launch-model.py.

Run:  python3 hooks/test-check-thread-launch-model.py hooks/check-thread-launch-model.py
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1]
TMP = tempfile.mkdtemp(prefix="thread-model-test-")
fails = 0
case_no = 0

FULL = ("<relay from=\"coordinator\" reason=\"spawn\">\n  <note>\n"
        "      Model-fit: claude-opus-5-5 -- hook parsing must handle the payload; "
        "Alternative: sonnet -- missed edge cases before; "
        "Default-fit: careful review of regexes; Fable: not the best fit because bounded\n"
        "  </note>\n</relay>")


def transcript(opening, model="claude-opus-5-5", assistant=True):
    global case_no
    case_no += 1
    path = os.path.join(TMP, f"t{case_no}.jsonl")
    recs = [{"type": "user", "message": {"role": "user", "content": opening}}]
    if assistant:
        recs.append({"type": "assistant", "message": {"model": model, "content": [{"type": "text", "text": "ok"}]}})
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(json.dumps(r) for r in recs) + "\n")
    return path


def run(path, session=None, state=None):
    """(context or None, marker exists afterwards)."""
    session = session or f"s{case_no}"
    state = state or os.path.join(TMP, f"state{case_no}")
    env = dict(os.environ, AI_CONFIG_THREAD_MODEL_STATE=state)
    payload = {"session_id": session, "transcript_path": path, "tool_name": "Bash", "tool_input": {}}
    r = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                       encoding="utf-8", env=env)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout) if r.stdout.strip() else {}
    ctx = (out.get("hookSpecificOutput") or {}).get("additionalContext")
    marker = os.path.join(state, hashlib.sha256(session.encode("utf-8")).hexdigest()[:32])
    return ctx, os.path.exists(marker)


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("PASS: " if ok else "FAIL: ") + name)


ctx, marked = run(transcript(FULL))
check("matching, complete launch note is silent", ctx, None)
check("a completed check leaves a marker", marked, True)

ctx, _ = run(transcript(FULL, model="claude-sonnet-5-5"))
check("running model differs from the note: flagged", bool(ctx and "running on `claude-sonnet-5-5`" in ctx), True)

ON_FABLE = FULL.replace("claude-opus-5-5 --", "claude-fable-5-2 --")
os.environ.pop("AI_CONFIG_FABLE_ASK_FIRST", None)
ctx, _ = run(transcript(ON_FABLE, model="claude-fable-5-2"))
check("on Fable with no stated reason: flagged", bool(ctx and "does not say why" in ctx), True)
ctx, _ = run(transcript(ON_FABLE.replace("Fable: not the best fit because bounded",
                                         "Fable: best fit because the proof spans six files"),
                        model="claude-fable-5-2"))
check("on Fable with a stated reason: silent", ctx, None)

ctx, _ = run(transcript(FULL.replace("Alternative: sonnet -- missed edge cases before; ", "")))
check("no Alternative: flagged", bool(ctx and "no rejected alternative" in ctx), True)

ctx, _ = run(transcript("<relay reason=\"spawn\"><note>do the thing</note></relay>"))
check("spawn with no Model-fit line: flagged", bool(ctx and "no `Model-fit:` line" in ctx), True)

ctx, marked = run(transcript("plain user prompt, Model-fit: none"))
check("not a spawned thread: silent", ctx, None)
check("not a spawned thread: still marked", marked, True)

ctx, marked = run(transcript(FULL, assistant=False))
check("no assistant turn yet: silent", ctx, None)
check("no assistant turn yet: not marked, so it checks again", marked, False)

state = os.path.join(TMP, "once")
path = transcript(FULL, model="claude-haiku-5-5")
first, _ = run(path, session="same", state=state)
second, _ = run(path, session="same", state=state)
check("flags on the first call", bool(first), True)
check("silent once the session is marked", second, None)

later = os.path.join(TMP, "later.jsonl")
with open(later, "w", encoding="utf-8") as fh:
    fh.write(json.dumps({"type": "user", "message": {"content": FULL}}) + "\n")
    fh.write(json.dumps({"type": "assistant", "message": {"model": "claude-opus-5-5"}}) + "\n")
    fh.write(json.dumps({"type": "user", "message": {"content": "<relay reason=\"spawn\">no line</relay>"}}) + "\n")
ctx, _ = run(later)
check("only the opening records count as the launch note", ctx, None)

jail = os.path.join(TMP, "jail")
escape = os.path.join(TMP, "escaped-marker")
run(transcript(FULL), session="../escaped-marker", state=jail)
check("a session id holding '..' cannot write outside the marker directory", os.path.exists(escape), False)
check("and its marker lands inside it", len(os.listdir(jail)), 1)

odd = os.path.join(TMP, "odd.jsonl")
with open(odd, "w", encoding="utf-8") as fh:
    fh.write(json.dumps({"type": "user", "message": "a bare string"}) + "\n")
    fh.write(json.dumps(["not", "a", "record"]) + "\n")
    fh.write(json.dumps({"type": "user", "message": {"content": FULL}}) + "\n")
    fh.write(json.dumps({"type": "assistant", "message": {"model": "claude-opus-5-5"}}) + "\n")
ctx, _ = run(odd)
check("records whose message is not an object are skipped, not fatal", ctx, None)

r = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, encoding="utf-8")
check("malformed stdin exits 0 quietly", (r.returncode, r.stdout.strip()), (0, ""))
ctx, _ = run(os.path.join(TMP, "missing.jsonl"))
check("missing transcript is silent", ctx, None)
print("failures:", fails)
sys.exit(1 if fails else 0)
