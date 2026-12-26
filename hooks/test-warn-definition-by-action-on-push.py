#!/usr/bin/env python3
"""Test the warn-definition-by-action-on-push guard (mcs#458).

A push that adds a definition saying what a term does must warn; a push that
adds one saying what it is, or that leaves an old offending definition
untouched, must stay silent.

Run: python3 hooks/test-warn-definition-by-action-on-push.py hooks/warn-definition-by-action-on-push.py
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

HOOK = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "warn-definition-by-action-on-push.py")

ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}

DOES = ":::{#def-function}\nA **function** $f : A \\to B$ assigns to each $a$ one $f(a)$.\n:::\n"
IS = ":::{#def-function}\nA **function** $f : A \\to B$ is a subset of $A \\times B$.\n:::\n"
OTHER = ":::{#def-set}\nA **set** is a collection.\n:::\n"


def git(d, *args):
    subprocess.run(["git", "-C", d, *args], check=True, capture_output=True, env=ENV)


def repo(base_files, branch_files):
    d = tempfile.mkdtemp(prefix="def-action-push-")
    git(d, "init", "-q", "-b", "main")
    for name, text in base_files.items():
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            f.write(text)
    git(d, "add", "-A")
    git(d, "commit", "-qm", "base", "--allow-empty")
    git(d, "checkout", "-q", "-b", "feat")
    for name, text in branch_files.items():
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            f.write(text)
    git(d, "add", "-A")
    git(d, "commit", "-qm", "change")
    return d


def run(command, cwd):
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
    res = subprocess.run([sys.executable, HOOK], input=payload, capture_output=True, text=True, cwd=cwd)
    assert res.returncode == 0, res.stderr
    return res.stdout.strip()


failures = 0


def check(name, cond):
    global failures
    print(("ok   " if cond else "FAIL ") + name)
    failures += not cond


d = repo({}, {"f.qmd": DOES})
out = run(f"git -C {d} push -u origin feat", d)
context = json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""
check("new does-definition warns in additionalContext", "def-function" in context and "assigns" in context)
check("warning names the rule", "says what the term is, not what it does" in context)

d = repo({}, {"f.qmd": IS})
check("new is-definition is silent", run(f"git -C {d} push -u origin feat", d) == "")

d = repo({"f.qmd": DOES + "\n" + OTHER}, {"f.qmd": DOES + "\n" + OTHER.replace("collection", "collection of objects")})
check("untouched old definition is not swept", run(f"git -C {d} push -u origin feat", d) == "")

WAS_IS = ":::{#def-function}\nA **function** $f$\nis a rule that\nassigns to each $a$ one $f(a)$.\n:::\n"
NOW_DOES = ":::{#def-function}\nA **function** $f$\nassigns to each $a$ one $f(a)$.\n:::\n"
d = repo({"f.qmd": WAS_IS}, {"f.qmd": NOW_DOES})
out = run(f"git -C {d} push -u origin feat", d)
check("a pure deletion that leaves a does-definition warns", "def-function" in out)

d = repo({}, {"f.qmd": DOES})
check("non-push command is silent", run(f"git -C {d} status", d) == "")

sys.exit(1 if failures else 0)
