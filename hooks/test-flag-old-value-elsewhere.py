#!/usr/bin/env python3
"""Tests for hooks/flag-old-value-elsewhere.py (ai-config#3458).

Run:  python3 hooks/test-flag-old-value-elsewhere.py [hook path]
"""
import json
import os
import subprocess
import sys
import tempfile
import time

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "flag-old-value-elsewhere.py")
failures = 0


def run(old, new, body, tool="Edit", path=None, raw=None):
    """The note for an edit that left `body` in the file, or ""."""
    with tempfile.TemporaryDirectory() as tmp:
        target = path or os.path.join(tmp, "page.md")
        if path is None:
            with open(target, "w", encoding="utf-8") as handle:
                handle.write(body)
        payload = {"hook_event_name": "PostToolUse", "tool_name": tool,
                   "tool_input": {"file_path": target, "old_string": old,
                                  "new_string": new}}
        out = subprocess.run([sys.executable, HOOK],
                             input=json.dumps(payload) if raw is None else raw,
                             capture_output=True, text=True, encoding="utf-8")
    if out.returncode or out.stderr:
        return f"CRASH {out.returncode} {out.stderr[-300:]}"
    if not out.stdout.strip():
        return ""
    return json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]


def check(name, ok, detail=""):
    global failures
    failures += not ok
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  {detail}"))


# (name, old_string, new_string, what the rest of the file holds, wanted value)
EDITS_THAT_WARN = [
    ("the #3457 figure", "It was **46 minutes** old.", "It was **45 minutes** old.",
     'so it guards "as of 04:37 PDT" and not "46 minutes ago"', "46 minutes"),
    ("a value wrapped over a line", "It took 46 minutes in all.",
     "It took 45 minutes in all.", "about 46\nminutes later", "46 minutes"),
    ("a moved tag", "pin it at `@v1` for now", "pin it at `@v2` for now",
     "callers use `@v1`.", "@v1"),
    ("a renamed owner", "see d-morrison/gha for it", "see Morrison-Lab/gha for it",
     "clone d-morrison/gha first", "d-morrison/gha"),
    ("a moved file", "see hooks/a-hook.py here", "see scripts/a-hook.py here",
     "run hooks/a-hook.py", "hooks/a-hook.py"),
    ("a version", "needs lychee 0.24.2 or later", "needs lychee 0.25.0 or later",
     "measured with 0.24.2.", "0.24.2"),
    ("a value ending a sentence", "pin it at @v1.", "pin it at @v2.",
     "callers use @v1", "@v1"),
    ("the word before changes too", "It was 46 minutes old.", "It is 45 minutes old.",
     "46 minutes ago", "46 minutes"),
    ("a unit that turns singular", "It took 46 minutes.", "It took 1 minute.",
     "46 minutes ago", "46 minutes"),
    ("only the tag", "@v1", "@v2", "callers use `@v1`.", "@v1"),
    ("only the version", "1.2.3", "1.2.4", "needs 1.2.3", "1.2.3"),
    ("only the pair", "d-morrison/gha", "Morrison-Lab/gha", "clone d-morrison/gha",
     "d-morrison/gha"),
    ("an estimate", "about ~46 minutes", "about ~45 minutes", "46 minutes ago",
     "46 minutes"),
    ("a percentage", "about 50% of runs", "about 60% of runs", "the 50% figure", "50%"),
    ("a one-digit percentage", "about 5% of runs", "about 8% of runs", "the 5% figure", "5%"),
    ("a bare major tag", "slide v3 now", "slide v4 now", "after v3 moved", "v3"),
    ("a tag after what it pins", "pin it at `@v1` for now", "pin it at `@v2` for now",
     "uses: o/r/x.yml@v1", "@v1"),
]
SILENT = [
    ("a number with no word after it", "the cap is 6.", "the cap is 20.",
     "6 repos, 6 tasks, 6."),
    ("a number before a function word", "between 6 and ten", "between 7 and ten",
     "page 6 and page 7"),
    ("no other copy", "It was 46 minutes old.", "It was 45 minutes old.",
     "nothing else"),
    ("part of a longer number", "It was 46 minutes old.", "It was 45 minutes old.",
     "146 minutes and 0.46 minutes"),
    ("part of a longer name", "see d-morrison/gha for it",
     "see Morrison-Lab/gha for it", "github.com/d-morrison/gha/x and d-morrison/gha-x"),
    ("part of a longer version", "pin it at @v1 for now", "pin it at @v2 for now",
     "@v1.2 and @v10"),
    ("the edit keeps the old value", "It was 46 minutes old.",
     "It was 45 minutes old, not 46 minutes.", "46 minutes"),
    ("a rewritten sentence", "It was 46 minutes old.",
     "The claim predates the push by a wide margin, so drop it.", "46 minutes"),
    ("an issue reference", "fixed in gha#2699 last week", "fixed in gha#2700 last week",
     "see gha#2699"),
    ("code", "return m.group(1) or x", "return m.group(2) or x", "m.group(1)"),
    ("a plain word", "the first round found it", "the second round found it",
     "the first round"),
    ("a slashed word pair", "the text and/or the code", "the text or the code",
     "this and/or that"),
    ("a renamed file", "see hooks/a-hook.py here", "see hooks/b-hook.py here",
     "hooks/a-hook.py"),
    ("one slashed pair for another", "input/output", "input/result", "input/output"),
    ("part of a number with a comma", "It has 500 lines.", "It has 400 lines.",
     "1,500 lines"),
    ("an issue's address", "https://github.com/o/r/pull/3457",
     "https://github.com/o/r/pull/3458", "https://github.com/o/r/pull/3457"),
    ("a priority label", "file it as P2 today", "file it as P3 today", "the P2 list"),
    ("a step number", "see step 3 then stop", "see step 4 then stop",
     "after step 3 then wait"),
    ("a value dropped while another kind arrives", "It was 46 minutes old.",
     "It was fixed at @v2.", "46 minutes"),
    ("a number ending its clause", "In 2026, agents ran it.", "In 2027, agents ran it.",
     "the 2026 agents"),
    ("one of two values dropped", "It took 46 minutes, or 45 minutes.",
     "It took 45 minutes.", "46 minutes"),
    ("a deletion", "It was 46 minutes old.", "It was old.", "46 minutes"),
]

for name, before, after, rest, value in EDITS_THAT_WARN:
    got = run(before, after, f"{after}\n\n{rest}\n")
    check(f"warns: {name}", f"`{value}` on line" in got, got)
for name, before, after, rest in SILENT:
    got = run(before, after, f"{after}\n\n{rest}\n")
    check(f"silent: {name}", got == "", got)

OLD, NEW = "It was 46 minutes old.", "It was 45 minutes old."
got = run(OLD, NEW, NEW + "\n" + "46 minutes\n" * 7)
check("names five lines and counts the rest", "line 2, 3, 4, 5, 6 and 2 more" in got, got)
many = " ".join(f"take {n} minutes then" for n in range(20, 25))
got = run(OLD, NEW, "46 minutes, then 46 minutes")
check("names a line once", "line 1, 1" not in got and "on line 1" in got, got)
got = run(many, many.replace("2", "3"), many)
check("names at most three values", got.count("` on line") == 3, got)

check("silent: another tool", run(OLD, NEW, "46 minutes", tool="Write") == "")
check("silent: a missing file", run(OLD, NEW, "", path="/nonexistent/x.md") == "")
check("silent: a directory", run(OLD, NEW, "", path=tempfile.gettempdir()) == "")
check("silent: a file over the size cap", run(OLD, NEW, "46 minutes\n" * 190_000) == "")
for raw in ("", "[]", "null", '{"tool_name": "Edit"}',
            '{"tool_name": "Edit", "tool_input": []}',
            '{"tool_name": "Edit", "tool_input": {"file_path": 1}}'):
    check(f"silent: input {raw!r}", run(OLD, NEW, "", raw=raw) == "")

start = time.monotonic()
words = " ".join(f"{n} minutes" for n in range(100, 300))
got = run(words, words.replace("1", "7"), "110 minutes of it\n" * 100_000)
check("a large edit in a large file is quick and still noted",
      time.monotonic() - start < 8 and "`110 minutes` on line 1, 2" in got, got)
start = time.monotonic()
LONG = "a/" + "a" * 60_000 + "/"
got = run(OLD + " " + LONG, NEW + " " + LONG[1:], "It was 46 minutes")
check("a very long word is quick and hides nothing",
      time.monotonic() - start < 8 and "`46 minutes` on line 1" in got, got)

print(f"{failures} failure(s)")
sys.exit(bool(failures))
