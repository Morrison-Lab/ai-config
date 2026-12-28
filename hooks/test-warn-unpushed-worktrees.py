#!/usr/bin/env python3
"""Tests for the warn-unpushed-worktrees SessionStart hook and the script that shares
its finder, check-unpushed-worktrees.py (ai-config#5902), on a throwaway repository.
Run: python3 hooks/test-warn-unpushed-worktrees.py hooks/warn-unpushed-worktrees.py"""
import json
import os
import posixpath
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402
from shell_fixtures import sh_path  # noqa: E402

isolate_test_process()

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "check-unpushed-worktrees.py")
HOOK = os.path.realpath(sys.argv[1])
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
           GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
OLD = {"GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
FAILS = []


def git(cwd, *args, env=None):
    return subprocess.run(["git", "-C", cwd, *args], env={**ENV, **(env or {})}, check=True,
                          capture_output=True, text=True).stdout.strip()


def commit(cwd, name, content, env=OLD):
    with open(os.path.join(cwd, name), "wb") as fh:
        fh.write(content if isinstance(content, bytes) else content.encode())
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", name, env=env)


def check(name, got, want):
    if got != want:
        FAILS.append(f"{name}: got {got!r}, want {want!r}")


def script(repo, *args):
    return subprocess.run([sys.executable, SCRIPT, "--repo", repo, *args], env=ENV,
                          capture_output=True, text=True)


def hook(cwd):
    r = subprocess.run([sys.executable, HOOK], input=json.dumps({"cwd": cwd}), env=ENV,
                       capture_output=True, text=True)
    check(f"hook exit in {os.path.basename(cwd)}", (r.returncode, r.stderr), (0, ""))
    return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout else ""


with tempfile.TemporaryDirectory() as root:
    root = sh_path(os.path.realpath(root))
    origin, repo = posixpath.join(root, "origin.git"), posixpath.join(root, "repo")
    git(root, "init", "-q", "--bare", "-b", "main", origin)
    git(root, "init", "-q", "-b", "main", repo)
    git(repo, "remote", "add", "origin", origin)
    commit(repo, "base", "1\n2\n3\n")

    check("no remote refs: cannot tell", script(repo).returncode, 2)
    check("no remote refs: hook silent", hook(repo), "")
    git(repo, "push", "-q", "origin", "main")

    def tree(name):
        path = posixpath.join(root, name)
        git(repo, "worktree", "add", "-q", "-b", name, path, "origin/main")
        return path

    tree("untouched")
    check("nothing unpushed", script(repo).returncode, 0)

    pushed = tree("pushed")
    commit(pushed, "pushed", "x\n")
    git(pushed, "push", "-q", "origin", "pushed")

    # The incident: finished work in a locked worktree nobody is using.
    locked = tree("locked")
    commit(locked, "l1", "x\n")
    commit(locked, "l2", "x\n")
    git(repo, "worktree", "lock", "--reason", "claude agent (pid 1)", locked)

    young = tree("young")
    commit(young, "y", "x\n", env={})

    detached = tree("detached")
    git(detached, "checkout", "-q", "--detach")
    commit(detached, "d", "x\n")

    missing = tree("missing")
    commit(missing, "m", "x\n")
    shutil.rmtree(missing)

    # Squash-merged, remote branch gone, and main later changed the same line.
    squashed = tree("squashed")
    commit(squashed, "base", "1\ntwo\n3\n")
    commit(squashed, "base", "1\ntwo\nthree\n")
    # Squash-merged, but the worktree then gained a commit that main lacks.
    more = tree("more")
    commit(more, "more", "1\n")
    # A binary file that main holds with other content.
    binary = tree("binary")
    commit(binary, "bin", b"\0mine")
    commit(repo, "base", "1\ntwo\nthree\n")
    commit(repo, "base", "1\nTWO\nthree\n")
    commit(repo, "more", "1\n")
    commit(repo, "bin", b"\0other")
    commit(more, "more", "1\n2\n")
    git(repo, "push", "-q", "origin", "main")

    r = script(repo, "--json")
    check("exit when work is found", r.returncode, 1)
    rows = {os.path.basename(row["path"]): row for row in json.loads(r.stdout)}
    check("which worktrees", sorted(rows),
          ["binary", "detached", "locked", "missing", "more", "young"])
    check("locked row", [rows["locked"][k] for k in ("commits", "branch", "locked", "lock_reason")],
          [2, "locked", True, "claude agent (pid 1)"])
    check("detached row", rows["detached"]["branch"], None)
    check("missing row", (rows["missing"]["missing"], rows["locked"]["missing"]), (True, False))
    check("young row", rows["young"]["age_days"], 0)

    out = script(repo).stdout
    check("lock reason printed", "locked (claude agent (pid 1))" in out, True)
    check("total printed", "6 of 10 worktree(s)" in out, True)
    check("age filter", "/young:" in script(repo, "--min-age-days", "2").stdout, False)

    text = hook(repo)
    check("hook names the locked worktree", f"{locked}: 2 commit(s)" in text, True)
    check("hook leaves out young work", young in text, False)
    check("hook leaves out its own worktree", f"{locked}:" in hook(locked), False)
    check("hook in a subdirectory of nothing", hook(root), "")
    check("worktrees are left as they were",
          "locked claude agent (pid 1)" in git(repo, "worktree", "list", "--porcelain"), True)

    for n in range(3):
        extra = tree(f"extra{n}")
        commit(extra, f"e{n}", "x\n")
    check("hook caps its list", "- and 3 more" in hook(repo), True)

if FAILS:
    print("\n".join(FAILS))
    sys.exit(1)
print("all warn-unpushed-worktrees tests passed")
