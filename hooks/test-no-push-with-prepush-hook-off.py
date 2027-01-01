#!/usr/bin/env python3
"""Test the no-push-with-prepush-hook-off guard on throwaway repositories.

Run: python3 hooks/test-no-push-with-prepush-hook-off.py hooks/no-push-with-prepush-hook-off.py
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
                        else os.path.join(os.path.dirname(__file__), "no-push-with-prepush-hook-off.py"))
# No user or system git config, so a `core.hooksPath` set there cannot leak in.
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
fails = []


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, env=ENV)


def make_repo(ships=True, tracked=True):
    repo = sh_path(os.path.realpath(tempfile.mkdtemp(prefix="prepush-")))
    git(repo, "init", "-q", "-b", "main")
    os.makedirs(os.path.join(repo, "sub"))
    if ships:
        os.makedirs(os.path.join(repo, ".githooks"))
        with open(os.path.join(repo, ".githooks", "pre-push"), "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nexit 0\n")
        if tracked:
            git(repo, "add", ".githooks/pre-push")
    return repo


def run(command, cwd, tool="Bash"):
    payload = {"tool_name": tool, "tool_input": {"command": command}, "cwd": cwd}
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                          encoding="utf-8", env=ENV)
    if proc.returncode != 0:
        sys.exit(f"FATAL exit {proc.returncode}: {proc.stderr}")
    if not proc.stdout.strip():
        return ""
    return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"]


def expect(label, reason, denied, *needles):
    ok = bool(reason) == denied and all(n in reason for n in needles)
    print(("ok   " if ok else "FAIL ") + label)
    if not ok:
        fails.append(f"{label}: {reason!r}")


off, plain = make_repo(), make_repo(ships=False)
expect("a push with the shipped hook off is refused", run("git push -u origin feat", off), True,
       f"git -C {off} config core.hooksPath .githooks", "Read .githooks/pre-push")
expect("a push from a subdirectory is refused", run("git push", os.path.join(off, "sub")), True, off)
expect("`git -C` names the checkout", run(f"git -C {off} push", plain), True, off)
expect("`cd` names the checkout", run(f"cd {off} && git push", plain), True, off)
expect("a push after another command is refused", run("git fetch origin; git push", off), True)
expect("the second of two pushes is checked", run(f"git push; git -C {off} push", plain), True, off)
expect("a repository without the hook is quiet", run("git push", plain), False)
expect("a command that is not a push is quiet", run("git status # push", off), False)
expect("quoted text about a push is quiet", run("echo 'git push'", off), False)
expect("another tool is quiet", run("git push", off, tool="Read"), False)
expect("the override lets a push through", run("ALLOW_PREPUSH_HOOK_OFF=1 git push", off), False)
expect("the override covers only its own push",
       run("ALLOW_PREPUSH_HOOK_OFF=1 git push; git push origin v1", off), True)
expect("an override of 0 does not count", run("ALLOW_PREPUSH_HOOK_OFF=0 git push", off), True)
expect("an untracked hook is not the repository's", run("git push", make_repo(tracked=False)), False)
expect("a missing directory fails open", run("git -C /no/such/dir push", off), False)
# The session's checkout must not answer for a push from another one (ai-config#5340).
expect("a `cd` to a variable fails open", run(f'D={plain}; cd "$D" && git push', off), False)
expect("a `cd` to the session's own top level is checked",
       run('cd "$(git rev-parse --show-toplevel)" && git push', off), True, off)
expect("--git-dir fails open", run(f"git --git-dir={off}/.git push", plain), False)

on = make_repo()
git(on, "config", "core.hooksPath", ".githooks")
expect("a relative hooks path is on", run("git push", on), False)
expect("a relative hooks path is on from a subdirectory", run("git push", os.path.join(on, "sub")), False)
git(on, "config", "core.hooksPath", os.path.join(on, ".githooks"))
expect("an absolute hooks path is on", run("git push", on), False)
git(on, "config", "core.hooksPath", "elsewhere")
expect("a hooks path that points elsewhere is off", run("git push", on), True)

linked = make_repo()
os.symlink(os.path.join(linked, ".githooks", "pre-push"), os.path.join(linked, ".git", "hooks", "pre-push"))
expect("a link from .git/hooks runs the shipped hook", run("git push", linked), False)

proc = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, encoding="utf-8", env=ENV)
expect("an unreadable payload fails open", proc.stdout, False)
if proc.returncode != 0 or "not checked" not in proc.stderr:
    fails.append(f"unreadable payload: exit {proc.returncode}, {proc.stderr!r}")

for line in fails:
    print("FAILED:", line)
sys.exit(1 if fails else 0)
