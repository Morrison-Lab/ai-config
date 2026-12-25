#!/usr/bin/env python3
"""Tests for scripts/check-stop-hook-shapes.py (ai-config#5055).

Run: python3 scripts/test_check_stop_hook_shapes.py
"""
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "check-stop-hook-shapes.py"
spec = importlib.util.spec_from_file_location("cshs", SCRIPT)
cshs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cshs)

FAILS = []


def check(name, got, want):
    ok = got == want
    print(("  ok      " if ok else "  FAIL    ") + name)
    if not ok:
        print(f"          got {got!r}, want {want!r}")
        FAILS.append(name)


# The shape of the pre-#5052 announced-start hook: it read the last assistant
# TEXT block and nothing else, so a post_message reply never reached it.
TEXT_ONLY = '''
import json, sys
payload = json.load(sys.stdin)
for line in open(payload["transcript_path"]):
    m = json.loads(line)
    if m.get("type") == "assistant":
        pass
'''
HANDLES_BOTH = TEXT_ONLY + '\n# reads mcp__hearthbot__post_message and PLANNER_RESPONSE\n'
DECLARES_BOTH = TEXT_ONLY + (
    '\n# transcript-shapes-skip: post_message -- Claude Code only\n'
    '# transcript-shapes-skip: antigravity -- not run there\n')
UNRELATED = 'print("no transcript read here")\n'


def repo_with(hook_source, baseline=""):
    """A throwaway repo root holding one Stop hook, evaluated against *baseline*."""
    root = Path(tempfile.mkdtemp())
    (root / "hooks").mkdir()
    (root / "hooks" / "h.py").write_text(hook_source, encoding="utf-8")
    cfg = {"hooks": {"Stop": [{"hooks": [{"script": "h.py"}]}]}}
    (root / "hooks" / "hooks.json").write_text(json.dumps(cfg), encoding="utf-8")
    pairs = {tuple(line.split()) for line in baseline.splitlines() if line.strip()}
    return cshs.evaluate(root, pairs)


v, stale, n = repo_with(TEXT_ONLY)
check("text-only hook (the pre-#5052 shape) is flagged for both shapes", sorted(v),
      [("h.py", "antigravity"), ("h.py", "post_message")])
check("it is counted as reading the final message", n, 1)

v, stale, n = repo_with(HANDLES_BOTH)
check("a hook naming both shapes passes", (v, stale), ([], []))

v, stale, n = repo_with(DECLARES_BOTH)
check("a hook declaring both skips with a reason passes", (v, stale), ([], []))

v, stale, n = repo_with(TEXT_ONLY + "\n# transcript-shapes-skip: post_message --\n")
check("a skip with no reason does not count", ("h.py", "post_message") in v, True)

v, stale, n = repo_with(UNRELATED)
check("a Stop hook that never reads the transcript is not examined", (v, n), ([], 0))

v, stale, n = repo_with(TEXT_ONLY, "h.py post_message\nh.py antigravity\n")
check("baselined violations pass", (v, stale), ([], []))

v, stale, n = repo_with(HANDLES_BOTH, "h.py post_message\n")
check("a baseline entry the hook now satisfies is stale", (v, stale), ([], [("h.py", "post_message")]))

v, stale, n = repo_with(TEXT_ONLY, "h.py post_message\n")
check("a new shape gap outside the baseline is flagged", v, [("h.py", "antigravity")])

# Negative control on the live repository: the scan examines real hooks, and the
# fixed announced-start hook is not among the violations.
live_v, live_stale, live_n = cshs.evaluate(cshs.REPO, cshs.load_baseline(cshs.BASELINE))
check("live repo examines Stop hooks", live_n > 0, True)
check("live repo is clean against its baseline", (live_v, live_stale), ([], []))
check("announced-start hook handles post_message",
      ("no-announced-start-without-starting.py", "post_message") in
      {(h, s) for h, s in live_v} | cshs.load_baseline(cshs.BASELINE), False)

out = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
check("script exits 0 on the live repo", out.returncode, 0)

# --- the blind run (ai-config#7164) ------------------------------------------
READS_POSTS = '''
import json, sys
hits = []
for line in open(json.load(sys.stdin)["transcript_path"], encoding="utf-8"):
    m = json.loads(line)
    if m.get("type") != "assistant":
        continue
    for b in m["message"]["content"]:
        if b.get("type") == "text":
            hits.append(b["text"])
        elif b.get("name", "").endswith("post_message"):
            hits.append(b["input"]["text"])
print("WARN" if any("bad" in h for h in hits) else "")
'''
# Names the shape in a comment and never reads it: the defect the static check misses.
NAMES_ONLY = READS_POSTS.replace('endswith("post_message")', 'endswith("nothing")') + "# post_message\n"
CASE = '''
import json, os, subprocess, sys, tempfile
def warns(block):
    fd, path = tempfile.mkstemp()
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps({"type": "assistant", "message": {"content": [block]}}))
    out = subprocess.run([sys.executable, sys.argv[1]], input=json.dumps({"transcript_path": path}),
                         capture_output=True, text=True, encoding="utf-8").stdout
    os.unlink(path)
    return "WARN" in out
ok = warns({"type": "text", "text": "bad"})
'''
TEXT_TEST = CASE + "sys.exit(not ok)\n"
POST_TEST = CASE + (
    'ok = ok and warns({"type": "tool_use", "name": "mcp__hearthbot__post_message", "input": {"text": "bad"}})\n'
    "sys.exit(not ok)\n")


def blind_repo(hook, test):
    """A throwaway committed repo with one Stop hook and, unless None, its test."""
    root = Path(tempfile.mkdtemp())
    (root / "hooks").mkdir()
    (root / "hooks" / "h.py").write_text(hook, encoding="utf-8")
    if test is not None:
        (root / "hooks" / "test-h.py").write_text(test, encoding="utf-8")
    (root / "hooks" / "hooks.json").write_text(
        json.dumps({"hooks": {"Stop": [{"hooks": [{"script": "h.py"}]}]}}), encoding="utf-8")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(root), *args], check=True)
    return root


def blind(hook, test, base=None):
    try:
        found, examined = cshs.blind_run(blind_repo(hook, test), base)
    except ValueError as exc:
        return str(exc)
    return len(found), examined


check("blind run: a test with a posted reply passes", blind(READS_POSTS, POST_TEST), (0, 1))
check("blind run: a text-only test is flagged", blind(READS_POSTS, TEXT_TEST), (1, 1))
check("blind run: a handling hook with no test is flagged", blind(READS_POSTS, None), (1, 1))
check("blind run: a hook that only names the shape fails its own test first",
      blind(NAMES_ONLY, POST_TEST), "these tests fail before blinding: h.py")
check("blind run: a hook that only names the shape, with a text-only test, is flagged",
      blind(NAMES_ONLY, TEXT_TEST), (1, 1))
check("blind run: a hook declaring the skip is not examined",
      blind(NAMES_ONLY + "# transcript-shapes-skip: post_message -- why\n", TEXT_TEST), (0, 0))
check("blind run: --base skips an unchanged hook", blind(READS_POSTS, TEXT_TEST, "main"), (0, 0))
edited = blind_repo(READS_POSTS, POST_TEST)
(edited / "hooks" / "test-h.py").write_text(TEXT_TEST, encoding="utf-8")
check("blind run: --base sees an uncommitted edit to the test",
      len(cshs.blind_run(edited, "main")[0]), 1)
shared = blind_repo(READS_POSTS, TEXT_TEST)
(shared / "scripts" / "lib").mkdir(parents=True)
(shared / cshs.POSTING_MODULE).write_text("x = 1\n", encoding="utf-8")
subprocess.run(["git", "-C", str(shared), "add", "-A"], check=True)
check("blind run: --base examines every hook when the posting module changed",
      len(cshs.blind_run(shared, "main")[0]), 1)
check("blind run: the posting module exists in this repository", (cshs.REPO / cshs.POSTING_MODULE).is_file(), True)
out = subprocess.run([sys.executable, str(SCRIPT), "--blind", "--base", "no-such-ref"],
                     capture_output=True, text=True, encoding="utf-8")
check("blind run: an unreadable base is an error", out.returncode, 2)

print(f"\n{len(FAILS)} failure(s)")
sys.exit(1 if FAILS else 0)
