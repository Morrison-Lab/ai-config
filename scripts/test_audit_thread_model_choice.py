#!/usr/bin/env python3
"""Test scripts/audit-thread-model-choice.py.

Run:  python3 scripts/test_audit_thread_model_choice.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "audit-thread-model-choice.py"
TMP = tempfile.mkdtemp(prefix="audit-model-test-")
fails = 0
GOOD = ("Model-fit: sonnet -- one-file typo fix in the syllabus page; "
        "Alternative: opus -- deep reasoning is wasted on a one-word edit; "
        "Fable: not the best fit because nothing here needs long careful reading")


def transcript(name, starts):
    path = os.path.join(TMP, name)
    recs = [{"type": "assistant", "message": {"model": "claude-opus-5-5", "content": [
        {"type": "tool_use", "name": tool, "input": inp}]}} for tool, inp in starts]
    recs.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {}}]}})
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(json.dumps(r) for r in recs) + "\n")
    return path


def run(*paths):
    r = subprocess.run([sys.executable, str(SCRIPT), *paths], capture_output=True, encoding="utf-8")
    return r.returncode, r.stdout


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("PASS: " if ok else "FAIL: ") + name)


ST = "mcp__hearthbot__start_thread"
code, out = run(transcript("good.jsonl", [(ST, {"instructions": "do x\n" + GOOD, "model": "sonnet"})]))
check("a clean launch exits 0", code, 0)
check("it reports what it examined", "examined 1 thread/session start(s)" in out, True)

code, out = run(transcript("nomodel.jsonl", [(ST, {"instructions": "do x\n" + GOOD})]))
check("a launch without model exits 1", code, 1)
check("and names the problem", "`model` is not set" in out, True)

code, out = run(transcript("dupe.jsonl", [(ST, {"instructions": "a\n" + GOOD, "model": "sonnet"}),
                                          (ST, {"instructions": "b\n" + GOOD, "model": "sonnet"})]))
check("two launches sharing a reason exit 1", code, 1)
check("and the shared reason is named", "reason shared with 1 other launch" in out, True)

code, out = run(transcript("retry.jsonl", [(ST, {"instructions": "a\n" + GOOD, "model": "sonnet"}),
                                           (ST, {"instructions": "a\n" + GOOD, "model": "sonnet"})]))
check("an identical retry is one launch, not a shared reason", code, 0)

odd = transcript("odd.jsonl", [(ST, {"instructions": "do x\n" + GOOD, "model": "sonnet"})])
with open(odd, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({"type": "assistant", "message": "a bare string"}) + "\n")
    fh.write(json.dumps([1, 2]) + "\n")
code, out = run(odd)
check("malformed records are skipped, not fatal", code, 0)

code, out = run(transcript("none.jsonl", []))
check("a transcript with no launch exits 2, not 0", code, 2)

code, out = run(os.path.join(TMP, "missing.jsonl"))
check("a missing transcript examines nothing and exits 2", code, 2)
print("failures:", fails)
sys.exit(1 if fails else 0)
