#!/usr/bin/env python3
"""Test the warn-stale-global-claude-md SessionStart hook (ai-config#6430).

Each case builds a throwaway origin and clone, links a fake
`~/.claude/CLAUDE.md` into the clone, and runs the hook with
AI_CONFIG_CLAUDE_HOME pointing at the fake home.

Case S1 is the 2026-12-03 incident's shape: the clone sits on a feature
branch while origin/main has moved on.

Run:  python3 hooks/test-warn-stale-global-claude-md.py \\
          hooks/warn-stale-global-claude-md.py
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = os.path.realpath(sys.argv[1])
ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
FAILURES = []


def git(cwd, *args):
    subprocess.run(
        ["git", "-C", cwd, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "-c", "commit.gpgsign=false", *args],
        check=True, capture_output=True, env=ENV,
    )


def commit(cwd, text):
    with open(os.path.join(cwd, "CLAUDE.md"), "w", encoding="utf-8") as handle:
        handle.write(text)
    git(cwd, "add", "CLAUDE.md")
    git(cwd, "commit", "-q", "-m", text)


def build(tmp):
    """Return (origin, work, home) with the work checkout current on main."""
    origin = os.path.join(tmp, "origin")
    work = os.path.join(tmp, "work")
    home = os.path.join(tmp, "home")
    os.makedirs(origin)
    os.makedirs(home)
    git(origin, "init", "-q", "-b", "main")
    commit(origin, "v1")
    subprocess.run(["git", "clone", "-q", "-b", "main", origin, work], check=True,
                   capture_output=True, env=ENV)
    return origin, work, home


def run(home):
    env = dict(ENV, AI_CONFIG_CLAUDE_HOME=home)
    proc = subprocess.run([sys.executable, HOOK], input="{}", capture_output=True,
                          text=True, env=env, timeout=30)
    if proc.returncode != 0:
        FAILURES.append(f"hook exited {proc.returncode}: {proc.stderr}")
    if not proc.stdout.strip():
        return ""
    return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]


def expect(name, text, want_warn, needle=None):
    warned = bool(text)
    if warned != want_warn:
        FAILURES.append(f"{name}: warned={warned}, expected {want_warn}: {text!r}")
    elif needle and needle not in text:
        FAILURES.append(f"{name}: missing {needle!r} in {text!r}")
    else:
        print(f"ok   {name}")


def link(home, target):
    os.symlink(target, os.path.join(home, "CLAUDE.md"))


def case_current():
    with tempfile.TemporaryDirectory() as tmp:
        _, work, home = build(tmp)
        link(home, os.path.join(work, "CLAUDE.md"))
        expect("C1 current main is silent", run(home), False)


def case_behind():
    with tempfile.TemporaryDirectory() as tmp:
        origin, work, home = build(tmp)
        commit(origin, "v2")
        commit(origin, "v3")
        git(work, "fetch", "-q")
        link(home, os.path.join(work, "CLAUDE.md"))
        expect("B1 main behind origin warns with count", run(home), True,
               "2 commit(s) behind `origin/main`")


def case_feature_branch():
    with tempfile.TemporaryDirectory() as tmp:
        origin, work, home = build(tmp)
        git(work, "switch", "-q", "-c", "guard/old")
        commit(origin, "v2")
        git(work, "fetch", "-q")
        link(home, os.path.join(work, "CLAUDE.md"))
        text = run(home)
        expect("S1 feature branch behind main warns", text, True, "switch main")
        expect("S1 names the branch", text, True, "`guard/old`")


def case_feature_branch_not_behind():
    with tempfile.TemporaryDirectory() as tmp:
        _, work, home = build(tmp)
        git(work, "switch", "-q", "-c", "topic")
        link(home, os.path.join(work, "CLAUDE.md"))
        expect("S2 off main but not behind still warns", run(home), True,
               "0 commit(s) behind")


def case_not_a_checkout():
    with tempfile.TemporaryDirectory() as tmp:
        home = os.path.join(tmp, "home")
        os.makedirs(home)
        with open(os.path.join(home, "CLAUDE.md"), "w", encoding="utf-8") as handle:
            handle.write("plain file")
        expect("N1 plain file outside git is silent", run(home), False)


def case_missing():
    with tempfile.TemporaryDirectory() as tmp:
        home = os.path.join(tmp, "home")
        os.makedirs(home)
        expect("N2 no CLAUDE.md is silent", run(home), False)


def case_no_origin():
    with tempfile.TemporaryDirectory() as tmp:
        repo = os.path.join(tmp, "repo")
        home = os.path.join(tmp, "home")
        os.makedirs(repo)
        os.makedirs(home)
        git(repo, "init", "-q", "-b", "main")
        commit(repo, "v1")
        git(repo, "switch", "-q", "-c", "topic")
        link(home, os.path.join(repo, "CLAUDE.md"))
        expect("N3 checkout with no origin ref is silent", run(home), False)


def main():
    for case in (case_current, case_behind, case_feature_branch,
                 case_feature_branch_not_behind, case_not_a_checkout,
                 case_missing, case_no_origin):
        case()
    for failure in FAILURES:
        print(f"FAIL {failure}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
