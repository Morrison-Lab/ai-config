#!/usr/bin/env python3
"""Test the warn-branch-near-size-cap note on throwaway repositories.

Run: python3 hooks/test-warn-branch-near-size-cap.py hooks/warn-branch-near-size-cap.py
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402
from shell_fixtures import sh_path  # noqa: E402

isolate_test_process()

HOOK = os.path.realpath(sys.argv[1] if len(sys.argv) > 1
                        else os.path.join(os.path.dirname(__file__), "warn-branch-near-size-cap.py"))
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
fails = []


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, env=ENV)


def make_repo():
    """A clone-like repo on branch `feat`, with `origin/main` set."""
    repo = sh_path(os.path.realpath(tempfile.mkdtemp(prefix="nearcap-")))
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@example.invalid")  # phi-allow
    commit(repo, "base.txt", 1)
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "checkout", "-q", "-b", "feat")
    return repo


def commit(repo, name, lines, files=1):
    """Commit `files` new files of `lines` distinct lines each."""
    for index in range(files):
        path = f"{index}-{name}"
        with open(os.path.join(repo, path), "w", encoding="utf-8") as handle:
            handle.writelines(f"line {path} number {number}\n" for number in range(lines))
        git(repo, "add", path)
    git(repo, "commit", "-qm", f"add {name}")


def run(command, cwd, tool="Bash"):
    payload = {"tool_name": tool, "tool_input": {"command": command}, "cwd": cwd,
               "hook_event_name": "PostToolUse"}
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                          encoding="utf-8", env=ENV)
    if proc.returncode != 0:
        sys.exit(f"FATAL exit {proc.returncode}: {proc.stderr}")
    return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"] if proc.stdout.strip() else ""


def expect(label, text, noted, *needles):
    ok = bool(text) == noted and all(needle in text for needle in needles)
    print(("ok   " if ok else "FAIL ") + label)
    if not ok:
        fails.append(f"{label}: {text!r}")


lines = make_repo()
commit(lines, "a.txt", 900)
expect("a branch at three quarters of the line cap is quiet", run("git commit -m x", lines), False)
commit(lines, "b.txt", 1)
expect("the commit that passes three quarters is noted", run("git commit -m x", lines), True,
       "is near", "2 files and 901 lines", "origin/main")
expect("`git -C` names the checkout", run(f"git -C {lines} commit -m x", "/"), True, lines)
expect("`cd` names the checkout", run(f"cd {lines} && git add -A && git commit -m x", "/"), True, lines)
expect("another git command is quiet", run("git log --grep commit", lines), False)
expect("quoted text about a commit is quiet", run("echo 'git commit'", lines), False)
expect("another tool is quiet", run("git commit -m x", lines, tool="Read"), False)
commit(lines, "c.txt", 100)
expect("a later commit in the same band is quiet", run("git commit -m x", lines), False)
commit(lines, "d.txt", 200)
expect("the commit that passes the cap is noted", run("git commit -m x", lines), True, "is over", "1201 lines")
commit(lines, "e.txt", 5)
expect("a commit past the cap is not noted again", run("git commit -m x", lines), False)

many = make_repo()
commit(many, "a.txt", 1, files=30)
expect("a branch at three quarters of the file cap is quiet", run("git commit -m x", many), False)
commit(many, "b.txt", 1)
expect("a commit that passes three quarters of the file cap is noted", run("git commit -m x", many), True,
       "31 files")

on_main = make_repo()
git(on_main, "checkout", "-q", "main")
commit(on_main, "a.txt", 2000)
expect("the default branch is quiet", run("git commit -m x", on_main), False)

no_base = make_repo()
commit(no_base, "a.txt", 2000)
git(no_base, "update-ref", "-d", "refs/remotes/origin/main")
expect("no known default branch is quiet", run("git commit -m x", no_base), False)
expect("a missing directory is quiet", run("git -C /no/such/dir commit -m x", "/"), False)

proc = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, encoding="utf-8", env=ENV)
expect("an unreadable payload adds nothing", proc.stdout, False)
if proc.returncode != 0 or "could not check" not in proc.stderr:
    fails.append(f"unreadable payload: exit {proc.returncode}, {proc.stderr!r}")

for line in fails:
    print("FAILED:", line)
sys.exit(1 if fails else 0)
