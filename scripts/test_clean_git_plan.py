#!/usr/bin/env python3
"""Tests for clean-git-plan.py on a real throwaway repository and origin.
Run: python3 scripts/test_clean_git_plan.py"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
from unittest import mock

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "clean-git-plan.py")
OLD = "2026-01-01T00:00:00Z"
ENV = {**os.environ, "GIT_AUTHOR_DATE": OLD, "GIT_COMMITTER_DATE": OLD,
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
FAILS = []


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, env=ENV, check=True, capture_output=True)


def commit(cwd, name):
    with open(os.path.join(cwd, name), "w", encoding="utf-8") as fh:
        fh.write(name)
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", name)


def pr(n, head, state, base="main", merged=None, sha=None, fork=False):
    return {"number": n, "headRefName": head, "headRefOid": sha, "baseRefName": base, "state": state,
            "isCrossRepository": fork,
            "mergedAt": merged, "author": {"login": "t"}}


def check(name, got, want):
    if got != want:
        FAILS.append(f"{name}: got {got!r}, want {want!r}")


with tempfile.TemporaryDirectory() as root:
    origin, repo = os.path.join(root, "origin.git"), os.path.join(root, "repo")
    git(root, "init", "-q", "--bare", "-b", "main", origin)
    git(root, "clone", "-q", "-c", "init.defaultBranch=main", origin, repo)
    commit(repo, "a")
    git(repo, "push", "-q", "origin", "main")
    for name in ("open-head", "stack-base", "zero-ahead", "reused", "landed", "behind", "unpushed",
                 "unknown-head", "fork-name", "unmerged", "closed"):
        git(repo, "branch", name)
    for name in ("open-head", "landed", "behind", "unpushed", "unknown-head", "fork-name", "unmerged", "closed"):
        git(repo, "checkout", "-q", name)
        commit(repo, name)
    git(repo, "checkout", "-q", "main")
    git(repo, "push", "-q", "origin", "--all")
    git(repo, "fetch", "-q", "origin")

    def sha(ref):
        return subprocess.run(["git", "rev-parse", ref], cwd=repo, check=True,
                              capture_output=True, encoding="utf-8").stdout.strip()

    # `behind` missed the PR's last commit; `unpushed` holds one the PR never
    # had, older than the merge all the same (every commit here is dated OLD).
    heads = {name: sha(name) for name in ("landed", "behind", "unpushed", "fork-name")}
    git(repo, "checkout", "-q", "behind")
    commit(repo, "behind2")
    heads["behind"] = sha("behind")
    git(repo, "push", "-q", "origin", "behind")
    git(repo, "checkout", "-q", "-B", "behind", "behind~1")
    git(repo, "checkout", "-q", "unpushed")
    commit(repo, "unpushed2")
    git(repo, "checkout", "-q", "main")
    git(repo, "worktree", "add", "-q", os.path.join(root, "wt-unpushed"), "-b", "unpushed-wt", "unpushed")
    os.utime(os.path.join(root, "wt-unpushed"), (0, 0))  # past the live-worktree window
    git(repo, "worktree", "add", "-q", os.path.join(root, "wt-dirty"), "unmerged")
    with open(os.path.join(root, "wt-dirty", "x"), "w", encoding="utf-8") as fh:
        fh.write("x")
    git(repo, "worktree", "add", "-q", os.path.join(root, "wt-gone"), "-b", "gone")
    shutil.rmtree(os.path.join(root, "wt-gone"))
    # Two detached worktrees whose directories are gone: one's commit is on
    # main, the other's is named by nothing but the worktree record.
    for name in ("wt-gone-main", "wt-gone-only-copy"):
        git(repo, "worktree", "add", "-q", "--detach", os.path.join(root, name))
    commit(os.path.join(root, "wt-gone-only-copy"), "only-copy")
    for name in ("wt-gone-main", "wt-gone-only-copy"):
        shutil.rmtree(os.path.join(root, name))
    git(repo, "worktree", "add", "-q", os.path.join(root, "wt-broken"), "-b", "broken")
    # "r+", since Git hides this file on Windows, which then refuses "w".
    with open(os.path.join(root, "wt-broken", ".git"), "r+", encoding="utf-8") as fh:
        fh.truncate()
        fh.write("gitdir: /nonexistent\n")  # git status now fails there
    prs = [pr(1, "open-head", "OPEN"), pr(2, "child", "OPEN", base="stack-base"),
           pr(3, "landed", "MERGED", merged="2026-06-01T00:00:00Z", sha=heads["landed"]),
           pr(5, "behind", "MERGED", merged="2026-06-01T00:00:00Z", sha=heads["behind"]),
           pr(6, "unpushed", "MERGED", merged="2026-06-01T00:00:00Z", sha=heads["unpushed"]),
           pr(9, "reused", "MERGED", merged="2026-06-01T00:00:00Z", sha="2" * 40),
           pr(10, "fork-name", "MERGED", merged="2026-06-01T00:00:00Z", sha=heads["fork-name"], fork=True),
           pr(7, "unknown-head", "MERGED", merged="2026-06-01T00:00:00Z", sha="1" * 40),
           pr(8, "unpushed-wt", "MERGED", merged="2026-06-01T00:00:00Z", sha=heads["unpushed"]),
           pr(4, "closed", "CLOSED")]
    prs_file = os.path.join(root, "prs.json")
    with open(prs_file, "w", encoding="utf-8") as fh:
        json.dump(prs, fh)
    run = subprocess.run([sys.executable, SCRIPT, "--repo", repo, "--prs-json", prs_file],
                         capture_output=True, check=False, text=True)
    if run.returncode != 0:
        sys.exit(f"clean-git-plan failed: {run.stderr}")
    plan = json.loads(run.stdout)[0]
    remote = {r["branch"]: r["action"] for r in plan["remote"]}
    local = {r["branch"]: r["action"] for r in plan["local"]}
    trees = {os.path.basename(r["path"]): r["action"] for r in plan["worktrees"]}
    for name, want in [("open-head", "skip"), ("stack-base", "skip"),
                       ("zero-ahead", "delete"), ("landed", "delete"), ("behind", "delete"),
                       ("unpushed", "delete"), ("unknown-head", "flag"),
                       ("reused", "delete"), ("fork-name", "flag"),
                       ("unmerged", "flag"), ("closed", "flag")]:
        check(f"remote {name}", remote.get(name), want)
    for name, want in [("open-head", "skip"), ("stack-base", "skip"),
                       ("zero-ahead", "delete-d"), ("landed", "delete-D"), ("behind", "delete-D"),
                       ("unpushed", "flag"), ("unknown-head", "flag"),
                       ("reused", "delete-d"), ("fork-name", "flag"),
                       ("closed", "flag")]:
        check(f"local {name}", local.get(name), want)
    check("local branch held by a live worktree is not listed", "unmerged" in local, False)
    check("dirty worktree", trees.get("wt-dirty"), "flag")
    check("clean worktree with a commit its merged PR never had", trees.get("wt-unpushed"), "flag")
    check("worktree whose directory is gone", trees.get("wt-gone"), "prune")
    check("detached, directory gone, commit on main", trees.get("wt-gone-main"), "prune")
    check("detached, directory gone, commit nowhere else", trees.get("wt-gone-only-copy"), "flag")
    check("worktree where git status fails", trees.get("wt-broken"), "flag")
    many = subprocess.run([sys.executable, SCRIPT, "--repo", root, "--prs-json", prs_file],
                          capture_output=True, check=False, text=True)
    check("non-repo parent classifies its child repositories, not their worktrees",
          [os.path.basename(p["repo"]) for p in json.loads(many.stdout or "[]")], ["repo"])
    git(root, "init", "-q", "-b", "main", os.path.join(root, "repo2"))
    check("one --prs-json file refused for two repositories",
          subprocess.run([sys.executable, SCRIPT, "--repo", root, "--prs-json", prs_file],
                         capture_output=True, check=False, text=True).returncode != 0, True)

spec = importlib.util.spec_from_file_location("clean_git_plan", SCRIPT)
planner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(planner)


def rest_row(n, merged=None, state="closed"):
    return {"number": n, "head": {"ref": f"b{n}", "sha": f"{n}" * 40,
                                                      "repo": {"full_name": "O/r"} if n == 1 else None}, "base": {"ref": "main"},
            "state": state, "merged_at": merged, "user": {"login": "t"}}


ROWS = [rest_row(1, merged=OLD), rest_row(2), rest_row(3, state="open"), rest_row(4)]


def fake_gh(argv, **_kwargs):
    """GraphQL answers 503; REST serves ROWS two to a page."""
    if argv[0] == "git":
        return types.SimpleNamespace(returncode=0, stdout="https://github.com/o/r.git", stderr="")
    if argv[1] == "pr":
        return types.SimpleNamespace(returncode=1, stdout="", stderr="HTTP 503")
    page = int(argv[2].rsplit("page=", 1)[1])
    return types.SimpleNamespace(returncode=0, stderr="",
                                 stdout=json.dumps(ROWS[2 * page - 2:2 * page]))


with mock.patch.object(planner.subprocess, "run", fake_gh), \
        mock.patch.object(planner, "PER_PAGE", 2), \
        contextlib.redirect_stderr(io.StringIO()) as said:
    got = planner.load_prs(".", None, 4000)
check("REST fallback reads every page", [p["number"] for p in got], [1, 2, 3, 4])
check("REST states match gh pr list's", [p["state"] for p in got],
      ["MERGED", "CLOSED", "OPEN", "CLOSED"])
check("REST rows carry the fields the plan reads", got[0],
      {"number": 1, "headRefName": "b1", "headRefOid": "1" * 40, "baseRefName": "main", "state": "MERGED",
       "mergedAt": OLD, "author": {"login": "t"}, "isCrossRepository": False})
check("a deleted fork counts as another repository", got[1]["isCrossRepository"], True)
check("the fallback is announced", "using REST" in said.getvalue(), True)

if FAILS:
    print("\n".join(FAILS))
    sys.exit(1)
print("clean-git-plan: all cases pass")
