#!/usr/bin/env python3
"""Test the no-second-branch-for-open-pr guard on throwaway repositories.

Run: python3 hooks/test-no-second-branch-for-open-pr.py hooks/no-second-branch-for-open-pr.py
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

HOOK = os.path.realpath(sys.argv[1] if len(sys.argv) > 1
                        else os.path.join(os.path.dirname(__file__), "no-second-branch-for-open-pr.py"))
PR_BRANCH = "claude/project-thread-wemuuw-variance-as-example"
STRAY = "claude/variance-as-example"
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t", "NO_SECOND_BRANCH_PRS_JSON": json.dumps({PR_BRANCH: 3582})}
fails = []


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, env=ENV)


def commit(repo, text):
    git(repo, "commit", "-q", "--allow-empty", "-m", text)


base = os.path.realpath(tempfile.mkdtemp(prefix="second-branch-"))
server, clone = os.path.join(base, "server.git"), os.path.join(base, "clone")
subprocess.run(["git", "init", "-q", "--bare", "-b", "main", server], check=True, env=ENV)
subprocess.run(["git", "init", "-q", "-b", "main", clone], check=True, env=ENV)
git(clone, "remote", "add", "origin", server)
commit(clone, "first")
git(clone, "push", "-q", "-u", "origin", "main")
git(clone, "checkout", "-q", "-b", PR_BRANCH)
commit(clone, "the PR")
git(clone, "push", "-q", "-u", "origin", PR_BRANCH)
git(clone, "push", "-q", "origin", "main:existing")
# `fix` tracks the PR's branch, `plain` tracks nothing, and `fresh` tracks main.
git(clone, "branch", "-q", "--track", "fix", f"origin/{PR_BRANCH}")
git(clone, "branch", "-q", "--no-track", "plain", f"origin/{PR_BRANCH}")
git(clone, "branch", "-q", "--track", "fresh", "origin/main")


def run(command, on="fix", detach=False, tool="Bash", cwd=clone, **env):
    git(clone, "checkout", "-q", *(["--detach"] if detach else []), on)
    payload = {"tool_name": tool, "tool_input": {"command": command}, "cwd": cwd}
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                          encoding="utf-8",
                          env={k: v for k, v in {**ENV, **env}.items() if v is not None})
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


stray = f"git push origin HEAD:{STRAY}"
expect("the lds push is refused, with the push that updates the PR", run(stray), True,
       "#3582", f"git push origin HEAD:{PR_BRANCH}")
expect("options and a full ref name change nothing",
       run(f"git push -u --force-with-lease origin HEAD:refs/heads/{STRAY}"), True)
expect("a named source branch is refused", run(f"git push origin fix:{STRAY}", on="main"), True,
       f"git push origin fix:{PR_BRANCH}")
expect("`git -C` names the checkout", run(f"git -C {clone} push origin HEAD:{STRAY}", cwd=base), True)
expect("a detached HEAD on the PR's commits is refused", run(stray, detach=True), True, PR_BRANCH)
expect("a branch that tracks nothing is refused", run(stray, on="plain"), True, PR_BRANCH)
expect("the second refspec is checked", run(f"git push origin main:main HEAD:{STRAY}"), True)
expect("the PR's own branch is quiet", run(f"git push origin HEAD:{PR_BRANCH}"), False)
expect("a branch already on the remote is quiet", run("git push origin HEAD:existing"), False)
expect("the source branch's own name is quiet", run("git push origin HEAD:fix"), False)
expect("the default branch is quiet", run("git push origin HEAD:main"), False)
expect("a branch cut from main is quiet", run(stray, on="fresh"), False)
expect("a push with no destination is quiet", run("git push origin fix"), False)
expect("deleting a branch is quiet", run(f"git push origin :{STRAY}"), False)
expect("a tag is quiet", run("git push origin HEAD:refs/tags/v1"), False)
expect("an unexpanded name is quiet", run('git push origin "HEAD:$branch"'), False)
expect("a branch with no open PR is quiet", run(stray, NO_SECOND_BRANCH_PRS_JSON="{}"), False)
expect("a remote that is not GitHub is quiet",
       run(stray, NO_SECOND_BRANCH_PRS_JSON=None), False)
# `mirror` and `gone` have the same tracking branch; only `mirror` answers.
for name, address in (("mirror", server), ("gone", server + "-gone")):
    git(clone, "remote", "add", name, address)
    for branch in ("main", PR_BRANCH):
        git(clone, "update-ref", f"refs/remotes/{name}/{branch}", branch)
expect("a second remote is checked", run(f"git push mirror HEAD:{STRAY}", on="plain"), True)
expect("a remote that does not answer is quiet",
       run(f"git push gone HEAD:{STRAY}", on="plain"), False)
expect("another tool is quiet", run(stray, tool="Read"), False)
expect("quoted text about a push is quiet", run(f"echo '{stray}'"), False)
expect("the override lets a push through", run(f"ALLOW_NEW_PR_BRANCH=1 {stray}"), False)
expect("an override of 0 does not count", run(f"ALLOW_NEW_PR_BRANCH=0 {stray}"), True)

spec = importlib.util.spec_from_file_location("hook", HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)
os.environ.pop("NO_SECOND_BRANCH_PRS_JSON", None)
hook.run = lambda args, directory, timeout=8: json.dumps([{"number": 7}])
for url, number in (("https://github.com/o/r.git", 7), ("git@github.com:o/r", 7),
                    ("ssh://git@github.com/o/r.git", 7), ("https://gitlab.com/o/r.git", None)):
    hook.git = lambda directory, *args, url=url: url
    got = hook.open_pr_number(clone, "origin", "b")
    expect(f"the pull request of {url} is {number}", "" if got == number else str(got), False)

if fails:
    print("\n".join(fails))
    sys.exit(f"{len(fails)} failed")
print("all passed")
