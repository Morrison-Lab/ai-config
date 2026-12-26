#!/usr/bin/env python3
"""Tests for scripts/lib/git_config_env.py."""
import os
import subprocess
import sys
import tempfile
from unittest.mock import patch

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib")
sys.path.insert(0, LIB)
import git_config_env as gce  # noqa: E402

failures = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + ("" if ok else f": {detail}"))
    if not ok:
        failures.append(label)


def git(cwd, *args, **kwargs):
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True,
                          encoding="utf-8", errors="replace", **kwargs)


def make_repo(path):
    """An empty repository with one commit, made outside the caller's checkout with signing off."""
    os.makedirs(path)
    with patch.dict(os.environ):
        gce.isolate_test_process()
        git(path, "init", "-q", "-b", "main")
        git(path, "-c", "user.name=t", "-c", "user.email=t", "commit", "-q",
            "--allow-empty", "-m", "start")
        return git(path, "rev-parse", "HEAD").stdout.strip()


with tempfile.TemporaryDirectory(prefix="git-config-env-") as tmp:
    caller, fixture = os.path.join(tmp, "caller"), os.path.join(tmp, "fixture")
    caller_head = make_repo(caller)
    make_repo(fixture)
    hostile = {
        "GIT_DIR": os.path.join(caller, ".git"), "GIT_WORK_TREE": caller,
        "GIT_INDEX_FILE": os.path.join(caller, ".git", "index"),
        "GIT_CONFIG_PARAMETERS": "'commit.gpgsign'='true'",
        "GIT_CONFIG": os.path.join(caller, ".git", "config"),
        "OLDPWD": caller, "CDPATH": tmp,
    }
    commit = ("-c", "user.name=t", "-c", "user.email=t", "commit", "-q",
              "--allow-empty", "-m", "from the suite")

    with patch.dict(os.environ, hostile):
        top = git(fixture, "rev-parse", "--absolute-git-dir").stdout.strip()
        check("control: without the helper, git in the fixture reaches the caller",
              os.path.realpath(top) == os.path.realpath(hostile["GIT_DIR"]), top)

        gce.isolate_test_process()
        done = git(fixture, *commit)
        check("a commit in the fixture succeeds after isolating", done.returncode == 0,
              done.stderr)
        check("the fixture got the commit",
              git(fixture, "log", "-1", "--format=%s").stdout.strip() == "from the suite")
        git(fixture, "config", "user.name", "FIXTURE")
        with open(os.path.join(caller, ".git", "config"), encoding="utf-8", errors="replace") as fh:
            check("`git config` in the fixture does not write the caller's file", "FIXTURE" not in fh.read())
        check("the caller's branch did not move",
              git(caller, "rev-parse", "HEAD").stdout.strip() == caller_head)
        left = [k for k in hostile if k != "OLDPWD" and k in os.environ]
        check("no variable the caller set is left", not left, left)
        check("OLDPWD names the temporary directory, not the caller's checkout",
              os.environ["OLDPWD"] == tempfile.gettempdir(), os.environ["OLDPWD"])
        check("signing is pinned off",
              git(fixture, "config", "commit.gpgsign").stdout.strip() == "false")

    with patch.dict(os.environ, {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.name",
                                 "GIT_CONFIG_VALUE_0": "Kept"}):
        gce.isolate_test_process()
        check("a config pair already set is kept",
              git(fixture, "config", "user.name").stdout.strip() == "Kept")

    names = (*gce.GIT_LOCATION_VARS, "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_LITERAL_PATHSPECS",
             "GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS", "GIT_ICASE_PATHSPECS", "CDPATH")
    env = dict.fromkeys(names, "x")
    gce.drop_caller_checkout(env, "/scratch")
    check("every git location and behavior variable is dropped", env == {"OLDPWD": "/scratch"}, env)

    untouched = {"PATH": "/bin", "HOME": "/h", "PWD": "/p"}
    env = dict(untouched)
    gce.drop_caller_checkout(env, "/scratch")
    check("PATH, HOME and PWD are left alone",
          env == {**untouched, "OLDPWD": "/scratch"}, env)

print(f"{len(failures)} failure(s)")
sys.exit(1 if failures else 0)
