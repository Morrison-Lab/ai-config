#!/usr/bin/env python3
"""Tests for scripts/conflicts-caused-by-merge.py (ai-config#7863).

Each case is a real merge in a throwaway repository, since the script's whole
job is to read what git reports.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "conflicts-caused-by-merge.py"
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
passes = failures = 0


def check(name, cond, detail=""):
    global passes, failures
    if cond:
        passes += 1
        print(f"PASS: {name}")
    else:
        failures += 1
        print(f"FAIL: {name}\n{detail}")


def run(cwd, *args):
    done = subprocess.run(args, cwd=cwd, env=ENV, capture_output=True,
                          encoding="utf-8", errors="replace")
    return done.returncode, done.stdout + done.stderr


def git(cwd, *args):
    code, out = run(cwd, "git", *args)
    if code:
        raise RuntimeError(f"git {args} failed: {out}")
    return out.strip()


def save(repo, message, **files):
    for name, text in files.items():
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


def branch(repo, name, start, **files):
    git(repo, "checkout", "-q", "-b", name, start)
    save(repo, name, **files)
    git(repo, "checkout", "-q", "main")


with tempfile.TemporaryDirectory() as tmp:
    origin = Path(tmp, "origin")
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    save(origin, "start", a="1\n", b="1\n", c="1\n", log="x\n",
         **{".gitattributes": "log merge=union\n"})
    branch(origin, "work", "main", a="merged\n", new="merged\n", log="x\nmerged\n")
    branch(origin, "same-file", "main", a="other\n")
    branch(origin, "same-new-file", "main", new="other\n")
    branch(origin, "old-conflict", "main", b="other\n")
    branch(origin, "both", "main", a="other\n", b="other\n")
    branch(origin, "apart", "main", c="other\n")
    branch(origin, "union", "main", log="x\nother\n")
    branch(origin, "stacked", "work", a="stacked\n")
    save(origin, "main moved", b="main\n")
    git(origin, "merge", "-q", "--squash", "work")
    git(origin, "commit", "-q", "-m", "squash of work")
    git(origin, "update-ref", "refs/pull/7/head", "same-file")

    def compare(*args, cwd=origin):
        return run(cwd, sys.executable, str(SCRIPT), *args)

    code, out = compare("main", "same-file", "same-new-file", "old-conflict", "both",
                        "apart", "union", "stacked", "main~2")
    lines = out.splitlines()
    check("a file the merge only changed is a conflict it caused",
          "CAUSED same-file: a" in lines, out)
    check("a file the merge added is a conflict it caused",
          "CAUSED same-new-file: new" in lines, out)
    check("a conflict that was there before the merge is not",
          "BEFORE old-conflict: b" in lines, out)
    check("a head that already conflicted is charged only for the added path",
          "CAUSED both: a" in lines, out)
    check("a head that shares no file is clean", "CLEAN apart" in lines, out)
    check("a merge=union file conflicts, as it does on GitHub",
          "CAUSED union: log" in lines, out)
    check("a branch stacked on the squashed one is caused",
          "CAUSED stacked: a" in lines, out)
    check("a head already in the base is merged", "MERGED main~2" in lines, out)
    check("the last line counts what was compared",
          lines[-1].startswith("8 of 8 compared: 6 conflict") and
          lines[-1].endswith("5 because of it"), out)
    check("finding conflicts still exits 0", code == 0, out)

    code, out = compare("main", "old-conflict", "--before", "main~2")
    check("--before takes an older base, so its commits count too",
          "CAUSED old-conflict: b" in out.splitlines(), out)

    clone = Path(tmp, "clone")
    git(Path(tmp), "clone", "-q", "-b", "main", str(origin), str(clone))
    code, out = compare("origin/main", "#7", cwd=clone)
    check("a pull request number is fetched", code == 0 and "CAUSED #7: a" in out, out)

    code, out = compare("main", "no-such-ref", "apart")
    check("a head that cannot be read exits 2 and is named",
          code == 2 and "NOT COMPARED no-such-ref" in out, out)
    check("the others are still compared",
          "CLEAN apart" in out and "1 of 2 compared" in out, out)
    code, out = compare("no-such-merge", "apart")
    check("an unreadable merge exits 2", code == 2 and "Could not start" in out, out)

print(f"\n{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
