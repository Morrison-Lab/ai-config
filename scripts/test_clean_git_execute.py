#!/usr/bin/env python3
"""Tests for clean-git-execute.py on a real throwaway repository and origin.
Run: python3 scripts/test_clean_git_execute.py"""
import importlib.util
import json
import os
import posixpath
import shutil
import subprocess
import sys
import tempfile
import time
import types
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "lib"))
from shell_fixtures import sh_path, write_fake_exe  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PLAN = os.path.join(HERE, "clean-git-plan.py")
EXECUTE = os.path.join(HERE, "clean-git-execute.py")
OLD = "2026-01-01T00:00:00Z"
ENV = {**os.environ, "GIT_AUTHOR_DATE": OLD, "GIT_COMMITTER_DATE": OLD,
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
FAILS = []


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, env=ENV, check=True,
                          capture_output=True, text=True).stdout


def commit(cwd, name):
    with open(os.path.join(cwd, name), "w", encoding="utf-8") as fh:
        fh.write(name)
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", name)


def pr(n, head, author="t"):
    return {"number": n, "headRefName": head, "baseRefName": "main", "state": "MERGED",
            "mergedAt": "2026-06-01T00:00:00Z", "author": {"login": author},
            "headRefOid": git(repo, "rev-parse", head).strip()}


def check(name, got, want):
    if got != want:
        FAILS.append(f"{name}: got {got!r}, want {want!r}")


def branches(cwd, pattern):
    return set(git(cwd, "for-each-ref", "--format=%(refname:short)", pattern).split())


with tempfile.TemporaryDirectory() as root:
    origin, repo = os.path.join(root, "origin.git"), os.path.join(root, "repo")
    git(root, "init", "-q", "--bare", "-b", "main", origin)
    git(root, "clone", "-q", "-c", "init.defaultBranch=main", origin, repo)
    commit(repo, "a")
    git(repo, "push", "-q", "origin", "main")
    for name in ("zero-ahead", "landed", "landed-other", "claimed", "unmerged"):
        git(repo, "branch", name)
    for name in ("landed", "landed-other", "claimed", "unmerged"):
        git(repo, "checkout", "-q", name)
        commit(repo, name)
    git(repo, "checkout", "-q", "main")
    git(repo, "push", "-q", "origin", "--all")
    git(repo, "fetch", "-q", "origin")
    dead = os.path.join(root, "wt-dead")
    git(repo, "worktree", "add", "-q", dead, "-b", "wt-dead")
    long_ago = time.time() - 3600
    os.utime(dead, (long_ago, long_ago))  # older than the classifier's live window

    prs = [pr(3, "landed"), pr(5, "landed-other", author="someone"), pr(6, "claimed")]
    prs_file = os.path.join(root, "prs.json")
    with open(prs_file, "w", encoding="utf-8") as fh:
        json.dump(prs, fh)
    stamp = datetime.now(timezone.utc).isoformat()
    comments_file = os.path.join(root, "comments.json")
    with open(comments_file, "w", encoding="utf-8") as fh:
        json.dump({"6": [{"body": "Please hold off, I am rebasing this.", "createdAt": stamp}],
                   "3": [{"body": "hold off -- released now", "createdAt": stamp}]}, fh)

    made = subprocess.run([sys.executable, PLAN, "--repo", repo, "--prs-json", prs_file],
                          capture_output=True, check=False, text=True)
    if made.returncode != 0:
        sys.exit(f"clean-git-plan failed: {made.stderr}")
    plan = json.loads(made.stdout)
    # A row the person confirmed that no longer matches what the repository
    # shows: the executor must re-read it and leave it alone.
    plan[0]["local"].append({"branch": "unmerged", "status": "stale", "action": "delete-d"})
    plan_file = os.path.join(root, "plan.json")
    with open(plan_file, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)
    trees = {os.path.basename(r["path"]): r["action"] for r in plan[0]["worktrees"]}
    check("fixture: the dead worktree is planned for removal", trees.get("wt-dead"), "remove")

    def execute(*extra):
        r = subprocess.run([sys.executable, EXECUTE, "--plan", plan_file, "--prs-json", prs_file,
                            "--comments-json", comments_file, "--user", "t", *extra],
                           capture_output=True, check=False, text=True)
        if r.returncode != 0:
            sys.exit(f"clean-git-execute failed: {r.stdout}{r.stderr}")
        return json.loads(r.stdout)["repos"][0]

    before = branches(repo, "refs/heads") | branches(repo, "refs/remotes")
    dry = execute()
    check("a dry run changes nothing",
          branches(repo, "refs/heads") | branches(repo, "refs/remotes"), before)
    check("a dry run still lists what it would do", bool(dry["done"]), True)

    report = execute("--execute")
    kept = {(k["kind"], k["name"]): k["why"] for k in report["kept"]}
    local = branches(repo, "refs/heads")
    remote = branches(origin, "refs/heads")
    check("dead worktree removed", os.path.isdir(dead), False)
    check("its branch deleted inline", "wt-dead" in local, False)
    check("0-ahead local deleted", "zero-ahead" in local, False)
    check("0-ahead remote deleted with no PR to scope it", "zero-ahead" in remote, False)
    check("landed local deleted (a released claim is no claim)", "landed" in local, False)
    check("in-scope landed remote deleted", "landed" in remote, False)
    check("out-of-scope local still deleted locally", "landed-other" in local, False)
    check("out-of-scope remote kept", "landed-other" in remote, True)
    check("out-of-scope remote says why",
          "out of scope" in kept.get(("remote", "landed-other"), ""), True)
    check("claimed local kept", "claimed" in local, True)
    check("claimed remote kept", "claimed" in remote, True)
    check("claimed row says why", "claim comment" in kept.get(("local", "claimed"), ""), True)
    check("a row that changed since the plan is kept", "unmerged" in local, True)
    check("the changed row says what it is now", kept.get(("local", "unmerged")), "now flag")

with tempfile.TemporaryDirectory() as root:
    root = sh_path(os.path.realpath(root))  # as `git worktree list` names a path
    # Worktrees holding a real submodule, which git removes only with --force.
    library, origin, repo = (os.path.join(root, d) for d in ("library", "origin.git", "repo"))
    git(root, "init", "-q", "-b", "main", library)
    commit(library, "l")
    git(root, "init", "-q", "--bare", "-b", "main", origin)
    git(root, "clone", "-q", "-c", "init.defaultBranch=main", origin, repo)
    LOCAL = ("-c", "protocol.file.allow=always")
    git(repo, *LOCAL, "submodule", "add", "-q", library, "sub")
    git(repo, "commit", "-q", "-m", "sub")
    git(repo, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin")
    names = ("clean", "stuck", "late", "dirty", "unpushed", "stashed", "unlocated", "junk")
    for name in names:
        tree = os.path.join(root, name)
        git(repo, "worktree", "add", "-q", tree, "-b", name)
        if name != "junk":
            git(tree, *LOCAL, "submodule", "update", "-q", "--init")
    gitdirs = os.path.join(repo, ".git", "worktrees")
    # A repository that no longer says where its work tree is.
    git(os.path.join(gitdirs, "unlocated", "modules", "sub"), "config", "--unset", "core.worktree")
    # A modules folder with no repository in it: git refuses the removal, and a person looks.
    os.makedirs(os.path.join(gitdirs, "junk", "modules", "leftover"))
    commit(os.path.join(root, "unpushed", "sub"), "only-here")
    git(os.path.join(root, "unpushed"), "commit", "-q", "-am", "bump")
    git(os.path.join(root, "unpushed"), "push", "-q", "origin", "unpushed:main")
    git(repo, "fetch", "-q", "origin")
    with open(os.path.join(root, "stashed", "sub", "l"), "w", encoding="utf-8") as fh:
        fh.write("changed")
    git(os.path.join(root, "stashed", "sub"), "stash", "-q")
    git(os.path.join(root, "dirty"), "config", "submodule.sub.ignore", "all")

    def scribble(name):
        with open(os.path.join(root, name, "sub", "new"), "w", encoding="utf-8") as fh:
            fh.write("x")

    scribble("dirty")
    long_ago = time.time() - 3600
    for name in names:
        os.utime(os.path.join(root, name), (long_ago, long_ago))
    prs_file, plan_file = os.path.join(root, "prs.json"), os.path.join(root, "plan.json")
    with open(prs_file, "w", encoding="utf-8") as fh:
        json.dump([], fh)
    made = subprocess.run([sys.executable, PLAN, "--repo", repo, "--prs-json", prs_file],
                          capture_output=True, check=True, text=True).stdout
    with open(plan_file, "w", encoding="utf-8") as fh:
        fh.write(made)
    actions = {os.path.basename(r["path"]): r["action"]
               for r in json.loads(made)[0]["worktrees"]}
    check("a submodule worktree is forced only when nothing in it would be lost", actions,
          {"clean": "remove-force", "stuck": "remove-force", "late": "remove-force",
           "dirty": "flag", "unpushed": "flag", "stashed": "flag",
           "unlocated": "flag", "junk": "flag"})

    scribble("late")  # after the plan was confirmed
    # One removal fails: a wrapper git refuses the worktree named "stuck".
    shim = os.path.join(root, "bin")
    os.mkdir(shim)
    real_git = shutil.which("git")
    write_fake_exe(shim, "git", f'#!/bin/sh\ncase "$*" in *"worktree remove"*stuck) echo busy >&2; exit 1;; esac\n'
                   f'exec "{sh_path(real_git)}" "$@"\n')
    r = subprocess.run([sys.executable, EXECUTE, "--plan", plan_file, "--prs-json", prs_file,
                        "--user", "t", "--execute"],
                       env={**os.environ, "PATH": shim + os.pathsep + os.environ["PATH"]},
                       capture_output=True, check=False, text=True)
    if not r.stdout:
        sys.exit(f"clean-git-execute failed: {r.stderr}")
    left = {n for n in names if os.path.isdir(os.path.join(root, n))}
    check("a failed removal exits 1", r.returncode, 1)
    check("the clean submodule worktree is removed, the others stay", left, set(names) - {"clean"})
    local = branches(repo, "refs/heads")
    check("the branch of the removed worktree goes, past an earlier failure", "clean" in local, False)
    check("the branch of the worktree that failed stays", "stuck" in local, True)
    why = {(k["kind"], k["name"]): k["why"] for k in json.loads(r.stdout)["repos"][0]["kept"]}
    check("work added after the plan was confirmed keeps its worktree",
          why.get(("worktree", posixpath.join(root, "late"))), "now flag, was remove-force")

with tempfile.TemporaryDirectory() as root:
    # A teammate pushes after the last fetch, and a stale record holds the only
    # name of a commit: the remote delete and the prune must both hold back.
    origin, repo, mate = (os.path.join(root, d) for d in ("origin.git", "repo", "mate"))
    git(root, "init", "-q", "--bare", "-b", "main", origin)
    git(root, "clone", "-q", "-c", "init.defaultBranch=main", origin, repo)
    commit(repo, "a")
    git(repo, "push", "-q", "origin", "main", "main:shared")
    git(repo, "fetch", "-q", "origin")
    git(root, "clone", "-q", "-b", "shared", origin, mate)
    commit(mate, "late-push")
    git(mate, "push", "-q", "origin", "shared")
    for name in ("gone", "only-copy"):
        git(repo, "worktree", "add", "-q", "--detach", os.path.join(root, name))
    commit(os.path.join(root, "only-copy"), "only-copy")
    for name in ("gone", "only-copy"):
        shutil.rmtree(os.path.join(root, name))
    prs_file, plan_file = os.path.join(root, "prs.json"), os.path.join(root, "plan.json")
    with open(prs_file, "w", encoding="utf-8") as fh:
        json.dump([], fh)
    with open(plan_file, "w", encoding="utf-8") as fh:
        fh.write(subprocess.run([sys.executable, PLAN, "--repo", repo, "--prs-json", prs_file],
                                capture_output=True, check=True, encoding="utf-8").stdout)
    with open(plan_file, encoding="utf-8") as fh:
        planned = {r["branch"]: r["action"] for r in json.load(fh)[0]["remote"]}
    check("fixture: the stale tracking ref is planned for deletion", planned.get("shared"), "delete")
    r = subprocess.run([sys.executable, EXECUTE, "--plan", plan_file, "--prs-json", prs_file,
                        "--user", "t", "--execute"], capture_output=True, check=False, encoding="utf-8")
    report = json.loads(r.stdout)["repos"][0]
    check("a branch pushed to since the fetch survives", "shared" in branches(origin, "refs/heads"), True)
    check("its refused delete is reported", [f["name"] for f in report["failed"]], ["shared"])
    check("no record is pruned while one is the only name of a commit",
          git(repo, "worktree", "list").count("\n"), 3)

spec = importlib.util.spec_from_file_location("clean_git_execute", EXECUTE)
executor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(executor)
check("a claim with no readable timestamp keeps the branch",
      executor.claimed([{"body": "hold off please", "createdAt": ""}], time.time()), True)
bare = executor.Executor(".", [], types.SimpleNamespace(user="t", alias=[], main="origin/main"),
                         lambda number: [], time.time())
check("an ahead remote branch with no PR is kept",
      bool(bare.blocked("orphan", remote=True)), True)
NOW = time.time()


def said(body, minutes_ago, login="t"):
    at = datetime.fromtimestamp(NOW - 60 * minutes_ago, timezone.utc).isoformat()
    return {"body": body, "createdAt": at, "author": {"login": login}}


check("a later release by the same login ends its claim", executor.claimed(
    [said("Please hold off.", 60), said("Done, unclaiming.", 5)], NOW), False)
check("a release before the claim does not end it", executor.claimed(
    [said("Done, unclaiming.", 60), said("Please hold off.", 5)], NOW), True)
check("someone else's release does not end it", executor.claimed(
    [said("Please hold off.", 60), said("Done, unclaiming.", 5, "other")], NOW), True)
check("an old claim does not", executor.claimed(
    [{"body": "hold off please", "createdAt": OLD}], time.time()), False)

if FAILS:
    print("\n".join(FAILS))
    sys.exit(1)
print("clean-git-execute: all cases pass")
