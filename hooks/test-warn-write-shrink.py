#!/usr/bin/env python3
"""Tests for hooks/warn-write-shrink.py (the `gh` lookup is stubbed).

Run: python3 hooks/test-warn-write-shrink.py [hook-path]
"""

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts" / "lib"))
from shell_fixtures import write_fake_exe  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
HOOK = (
    pathlib.Path(sys.argv[1]).resolve()
    if len(sys.argv) > 1
    else HERE / "warn-write-shrink.py"
)
CREATE = "mcp__github__create_or_update_file"
PUSH = "mcp__github__push_files"
failures = []

# Stub `gh`: size table keyed by path suffix; "ERR" -> exit 1; missing -> 404.
STUB = """#!PYTHON
import json, os, sys, time
with open(os.environ["STUB_LOG"], "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
time.sleep(float(os.environ.get("STUB_SLEEP", "0")))
sizes = json.loads(os.environ["STUB_SIZES"])
api, _, query = sys.argv[2].partition("?")
for key, val in sizes.items():
    # A key with "?ref=" answers only for that ref.
    if (api + "?" + query if "?" in key else api).endswith("/contents/" + key):
        if val == "ERR":
            sys.stderr.write("HTTP 500 boom")
            sys.exit(1)
        if val == "NOREF":
            sys.stderr.write("gh: No commit found for the ref x (HTTP 404)")
            sys.exit(1)
        print(val)
        sys.exit(0)
sys.stderr.write("gh: Not Found (HTTP 404)")
sys.exit(1)
"""


def run(tool, tool_input, sizes, gh_on_path=True, extra_env=None, calls=None,
        event="PreToolUse", answer=None):
    with tempfile.TemporaryDirectory() as d:
        write_fake_exe(d, "gh", STUB.replace("PYTHON", sys.executable, 1))
        env = dict(os.environ)
        env.pop("ANTIGRAVITY_AGENT", None)
        env["STUB_SIZES"] = json.dumps(sizes)
        logf = pathlib.Path(d) / "calls.log"
        env["STUB_LOG"] = str(logf)
        env.update(extra_env or {})
        # Absolute interpreter path, so PATH can omit the stub dir entirely.
        env["PATH"] = (d + os.pathsep if gh_on_path else "") + "/nonexistent"
        payload = {"hook_event_name": event, "tool_name": tool, "tool_input": tool_input}
        if answer is not None:
            payload["tool_response"] = answer
        payload = json.dumps(payload)
        proc = subprocess.run(
            [sys.executable, str(HOOK)],
            input=payload,
            capture_output=True,
            text=True,
            env=env,
        )
        logf_text = logf.read_text(encoding="utf-8") if logf.exists() else ""
    if calls is not None and logf_text is not None:
        calls.extend(json.loads(x) for x in logf_text.splitlines())
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        failures.append(name)


def text(out):
    return out["hookSpecificOutput"]["additionalContext"] if out else ""


base = {"owner": "o", "repo": "r", "branch": "b"}


def big(n):
    return "x" * n


out = run(CREATE, {**base, "path": "a.md", "content": big(40000)}, {"a.md": 187000})
check("big shrink warns", "SHRINK WARNING" in text(out) and "a.md" in text(out))
check("warning carries systemMessage", bool(out and out.get("systemMessage")))
check(
    "small edit silent",
    run(CREATE, {**base, "path": "a.md", "content": big(4000)}, {"a.md": 4200}) is None,
)
check(
    "growth silent",
    run(CREATE, {**base, "path": "a.md", "content": big(9000)}, {"a.md": 4200}) is None,
)
check(
    "new file silent",
    run(CREATE, {**base, "path": "new.md", "content": big(10)}, {}) is None,
)
check(
    "20% shrink of small file silent",
    run(CREATE, {**base, "path": "a.md", "content": big(4000)}, {"a.md": 5000}) is None,
)
check(
    "25% shrink of 20KB file warns",
    "SHRINK WARNING"
    in text(run(CREATE, {**base, "path": "a.md", "content": big(15000)}, {"a.md": 20000})),
)
check(
    "tiny file ignored",
    run(CREATE, {**base, "path": "a.md", "content": ""}, {"a.md": 100}) is None,
)
out = run(CREATE, {**base, "path": "a.md", "content": big(10)}, {"a.md": "ERR"})
check(
    "lookup failure fails open with note",
    out and "could not fully run" in text(out) and "SHRINK WARNING" not in text(out),
)
out = run(CREATE, {**base, "path": "a.md", "content": big(10)}, {"a.md": "NOREF"})
check("missing branch is noted", "found no commit for b" in text(out))
out = run(
    CREATE, {**base, "path": "a.md", "content": big(10)}, {"a.md": 9000}, gh_on_path=False
)
check("missing gh fails open with note", out and "could not fully run" in text(out))
out = run(
    PUSH,
    {
        **base,
        "files": [
            {"path": "ok.md", "content": big(990)},
            {"path": "cut.md", "content": big(100)},
            {"path": "new.md", "content": "n"},
        ],
    },
    {"ok.md": 1000, "cut.md": 5000},
)
check(
    "push_files flags only the shrunk file",
    "cut.md" in text(out) and "ok.md" not in text(out) and "new.md" not in text(out),
)
check(
    "non-ASCII counted in bytes",
    run(CREATE, {**base, "path": "a.md", "content": "é" * 600}, {"a.md": 1200})
    is None,
)
check(
    "other tool ignored",
    run("mcp__github__get_file_contents", {**base, "path": "a.md", "content": ""}, {"a.md": 9000})
    is None,
)
check("bad payload fails open", run(CREATE, {"path": 3}, {}) is None)


# --- query string, encoding, caps, deadline, boundaries
def argv_api(calls):
    return [c[1] for c in calls]


calls = []
run(CREATE, {**base, "path": "a.md", "content": "x"}, {"a.md": 9000}, calls=calls)
check("?ref sent when branch given", argv_api(calls) == ["repos/o/r/contents/a.md?ref=b"])
calls = []
nb = {"owner": "o", "repo": "r"}
run(CREATE, {**nb, "path": "a.md", "content": "x"}, {"a.md": 9000}, calls=calls)
check("no ?ref when branch omitted", argv_api(calls) == ["repos/o/r/contents/a.md"])
calls = []
run(CREATE, {**base, "path": "d/a b?c#d%e.md", "content": "x"}, {}, calls=calls)
check(
    "path percent-encoded",
    argv_api(calls) == ["repos/o/r/contents/d/a%20b%3Fc%23d%25e.md?ref=b"],
)
calls = []
run(CREATE, {**base, "branch": "feat/x y#1", "path": "a.md", "content": "x"}, {}, calls=calls)
check(
    "branch percent-encoded",
    argv_api(calls) == ["repos/o/r/contents/a.md?ref=feat%2Fx%20y%231"],
)
files = [{"path": f"f{i}.md", "content": "x"} for i in range(5)]
calls = []
out = run(PUSH, {**base, "files": files}, {}, extra_env={"WRITE_SHRINK_MAX_LOOKUPS": "2"}, calls=calls)
check(
    "MAX_LOOKUPS cap stops lookups and emits note",
    len(calls) == 2 and "only the first 2 files were checked" in text(out),
)
calls = []
out = run(
    PUSH,
    {**base, "files": files[:3]},
    {},
    extra_env={"WRITE_SHRINK_BUDGET": "0.3", "STUB_SLEEP": "5"},
    calls=calls,
)
check(
    "subprocess timeout fails open with note",
    "lookup failed (TimeoutExpired)" in text(out) and "SHRINK WARNING" not in text(out),
)
check(
    "exhausted deadline stops lookups and emits note",
    len(calls) == 1 and "time budget exhausted; 2 file(s) not checked" in text(out),
)
check(
    "exactly 50% shrink of 4000 does not warn",
    run(CREATE, {**base, "path": "a.md", "content": big(2000)}, {"a.md": 4000}) is None,
)
check(
    "just over 50% shrink warns",
    "SHRINK WARNING" in text(run(CREATE, {**base, "path": "a.md", "content": big(1999)}, {"a.md": 4000})),
)
check(
    "exactly 20% shrink above 10KB does not warn",
    run(CREATE, {**base, "path": "a.md", "content": big(16000)}, {"a.md": 20000}) is None,
)
check(
    "live size exactly 512 is checked",
    "SHRINK WARNING" in text(run(CREATE, {**base, "path": "a.md", "content": big(100)}, {"a.md": 512})),
)
check(
    "live size 511 is ignored",
    run(CREATE, {**base, "path": "a.md", "content": big(10)}, {"a.md": 511}) is None,
)

# --- PostToolUse: the size report after the write (ai-config#4197)
SHA = "a" * 40
PARENT = SHA + "%5E"
CREATED = json.dumps({"content": {"sha": "b" * 40, "size": 1}, "commit": {"sha": SHA}})
PUSHED = json.dumps({"ref": "refs/heads/b", "object": {"type": "commit", "sha": SHA}})


def after(tool, tool_input, answer, sizes, **kw):
    return run(tool, tool_input, sizes, event="PostToolUse", answer=answer, **kw)


calls = []
one = {**base, "path": "a.md", "content": big(40000)}
out = after(CREATE, one, CREATED, {f"a.md?ref={SHA}": 40000, f"a.md?ref={PARENT}": 187000}, calls=calls)
check("after: old -> new reported", "a.md: 187000 -> 40000 bytes (-147000)" in text(out))
check("after: matching size has no MISMATCH", "MISMATCH" not in text(out))
check("after: event name echoed", out["hookSpecificOutput"]["hookEventName"] == "PostToolUse")
check(
    "after: reads the commit and its parent, not the branch",
    argv_api(calls) == [f"repos/o/r/contents/a.md?ref={SHA}", f"repos/o/r/contents/a.md?ref={PARENT}"],
)
out = after(CREATE, one, CREATED, {f"a.md?ref={SHA}": 21, f"a.md?ref={PARENT}": 50000})
check("after: size differs from the content sent", "MISMATCH: the call sent 40000 bytes" in text(out))
out = after(
    CREATE, {**base, "path": "a.md", "content": "\u00e9" * 10}, CREATED, {f"a.md?ref={SHA}": 20}
)
check("after: new file, counted in bytes", "a.md: new file, 20 bytes" in text(out) and "MISMATCH" not in text(out))
two = {**base, "files": [{"path": "a.md", "content": "xx"}, {"path": "d/c.md", "content": "yyy"}]}
two_sizes = {
    f"a.md?ref={SHA}": 2, f"a.md?ref={PARENT}": 1, f"d/c.md?ref={SHA}": 3, f"d/c.md?ref={PARENT}": 3,
}
for shape, answer in {
    "text": PUSHED,
    "content parts": [{"type": "text", "text": PUSHED}],
    "wrapped parts": {"content": [{"type": "text", "text": PUSHED}]},
    "object": json.loads(PUSHED),
}.items():
    got = text(after(PUSH, two, answer, two_sizes))
    check(
        f"after: push_files answer as {shape}",
        "a.md: 1 -> 2 bytes (+1)" in got and "d/c.md: 3 -> 3 bytes (+0)" in got,
    )
warned = "Warning: File updated without SHA validation. Previous file SHA was " + "c" * 40 + ".\n" + CREATED
got = text(after(CREATE, one, warned, {f"a.md?ref={SHA}": 40000, f"a.md?ref={PARENT}": 9}))
check("after: a warning in front of the JSON is skipped", "a.md: 9 -> 40000 bytes" in got)
got = text(after(CREATE, one, CREATED, {f"a.md?ref={SHA}": 53334}))
check("after: a larger committed size is a MISMATCH too", "MISMATCH: the call sent 40000 bytes" in got)
calls = []
bad_sha = json.dumps({"commit": {"sha": "main"}})
check(
    "after: a malformed sha is not looked up",
    "names no commit" in text(after(CREATE, one, bad_sha, {}, calls=calls)) and not calls,
)
# A lone surrogate cannot be encoded, on every Python version.
lone = {**base, "path": "a.md", "content": chr(0xD800)}
check("after: an unexpected error is reported", "aborted (UnicodeEncodeError)" in text(
    after(CREATE, lone, CREATED, {f"a.md?ref={SHA}": 3})))
began = time.monotonic()
got = text(after(CREATE, one, '{"a":' * 100000, {}))
check("after: a text full of braces is given up on quickly",
      "names no commit" in got and time.monotonic() - began < 10)
for prose in ("[deprecated] ", "Set {owner} first. ", "{} "):
    got = text(after(CREATE, one, prose + CREATED, {f"a.md?ref={SHA}": 40000}))
    check(f"after: {prose.strip()!r} in front of the JSON is skipped", "a.md: new file" in got)
calls = []
out = after(CREATE, one, CREATED, {}, extra_env={"WRITE_SHRINK_MAX_LOOKUPS": "1"}, calls=calls)
check("after: a cap of 1 is respected and said", not calls and "first 0 of 1 files" in text(out))
calls = []
out = after(CREATE, one, "failed to create/update file: 409", {}, calls=calls)
check("after: an answer with no commit says so", "names no commit" in text(out) and not calls)
blob_only = json.dumps({"content": {"sha": "b" * 40}})
check("after: a blob sha is not a commit", "names no commit" in text(after(CREATE, one, blob_only, {})))
check("after: missing answer says so", "names no commit" in text(after(CREATE, one, None, {})))
out = after(CREATE, one, CREATED, {f"a.md?ref={SHA}": 40000, f"a.md?ref={PARENT}": "ERR"})
check(
    "after: a failed parent lookup is not a new file",
    "lookup failed" in text(out) and "new file" not in text(out),
)
check(
    "after: a failed parent lookup keeps the committed size",
    "a.md: 40000 bytes, size before unknown" in text(out) and "MISMATCH" not in text(out),
)
out = after(CREATE, one, CREATED, {f"a.md?ref={SHA}": 21, f"a.md?ref={PARENT}": "ERR"})
check("after: a failed parent lookup keeps the MISMATCH", "MISMATCH: the call sent 40000 bytes" in text(out))
out = after(CREATE, one, CREATED, {f"a.md?ref={SHA}": 40000, f"a.md?ref={PARENT}": "NOREF"})
check(
    "after: an unresolved parent is not a new file",
    "found no commit" in text(out) and "new file" not in text(out),
)
out = after(CREATE, one, CREATED, {})
check("after: file absent at the commit is noted", "not found at the new commit" in text(out))
calls = []
out = after(PUSH, two, PUSHED, two_sizes, extra_env={"WRITE_SHRINK_MAX_LOOKUPS": "2"}, calls=calls)
check(
    "after: the lookup cap covers both reads of a file",
    len(calls) == 2 and "only the first 1 of 2 files were checked" in text(out),
)
out = after(PUSH, two, PUSHED, two_sizes, extra_env={"WRITE_SHRINK_BUDGET": "0"})
check("after: exhausted budget is noted", "a.md: time budget exhausted" in text(out))
check(
    "after: other tool ignored",
    after("mcp__github__get_file_contents", one, CREATED, {f"a.md?ref={SHA}": 1}) is None,
)

sys.exit(1 if failures else 0)
