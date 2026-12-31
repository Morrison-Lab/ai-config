#!/usr/bin/env python3
"""Tests for hooks/no-unvalidated-hook-push.py (ai-config#6320).

Run: python3 hooks/test-no-unvalidated-hook-push.py [hooks/no-unvalidated-hook-push.py]
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
import validation_stamp  # noqa: E402
from shell_fixtures import sh_path  # noqa: E402

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "no-unvalidated-hook-push.py")
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
fails = 0


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=ENV)


def commit(repo, name, text="x\n"):
    full = os.path.join(repo, name)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as fh:
        fh.write(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", name)


def make_repo(root, name, runner=True):
    """A repository on branch `feature`, whose origin has only `main`."""
    origin, repo = os.path.join(root, name + ".git"), os.path.join(root, name)
    git(root, "init", "-q", "--bare", "-b", "main", origin)
    git(root, "init", "-q", "-b", "main", repo)
    commit(repo, "hooks/old.py")
    if runner:
        commit(repo, "scripts/run-local-validation.py")
    git(repo, "remote", "add", "origin", origin)
    git(repo, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin")
    git(repo, "switch", "-q", "-c", "feature")
    return repo


def denied(command, cwd):
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd}
    r = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                       text=True, encoding="utf-8", env=ENV)
    assert r.returncode == 0, r.stderr
    if not r.stdout.strip():
        return ""
    out = json.loads(r.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny", out
    return out["permissionDecisionReason"]


def check(name, ok):
    global fails
    fails += not ok
    print(("ok   " if ok else "FAIL ") + name)


PUSH = "git push -u origin feature"
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
    repo = make_repo(root, "repo")
    commit(repo, "hooks/old.py", "changed\n")
    commit(repo, "hooks/test-new.py")
    commit(repo, "hooks/_helper.py")
    check("a branch with no new hook passes", not denied(PUSH, repo))
    commit(repo, "hooks/new.py")
    reason = denied(PUSH, repo)
    check("the first push of a new hook is denied", "`hooks/new.py`" in reason)
    check("only the new hook is named", "old.py" not in reason and "helper" not in reason)
    check("the reason gives the command", "run-local-validation.py --changed --base origin/main" in reason)
    check("a push from another directory is denied",
          bool(denied(f"git -C {sh_path(repo)} push origin feature", root)))
    check("the override passes", not denied("ALLOW_UNVALIDATED_HOOK_PUSH=1 " + PUSH, repo))
    check("another git command passes", not denied("git status", repo))

    validation_stamp.write(repo, validation_stamp.tree(repo))
    check("a validated commit passes", not denied(PUSH, repo))
    git(repo, "commit", "-q", "--amend", "-m", "reworded")
    check("a reworded message keeps the validation", not denied(PUSH, repo))
    commit(repo, "hooks/new.py", "edited after the run\n")
    check("an edit after the run is denied", bool(denied(PUSH, repo)))

    git(repo, "push", "-q", "origin", "feature")
    commit(repo, "hooks/new.py", "a later push\n")
    check("a later push of the branch passes", not denied(PUSH, repo))
    git(repo, "switch", "-q", "-c", "second")
    check("the same content on a new branch is a first push",
          bool(denied("git push origin second", repo)))
    # ai-config#7850: the server's branch is the one the push names.
    check("a later push from a local branch with another name passes",
          not denied("git push origin second:feature", repo))
    check("a later push of HEAD to a named branch passes",
          not denied("git push origin HEAD:refs/heads/feature", repo))
    git(repo, "switch", "-q", "feature")
    check("a first push to a new name is denied from a pushed branch",
          bool(denied("git push origin feature:third", repo)))
    check("a first push of another branch at the same commit is denied",
          bool(denied("git push origin second", repo)))
    check("a push of HEAD by that name passes", not denied("git push -u origin HEAD", repo))
    git(repo, "tag", "v1")
    check("a push of a tag passes", not denied("git push origin v1", repo))
    git(repo, "branch", "docs", "origin/main")
    for command in ("git push origin docs", "git push origin docs:docs"):
        check(f"{command!r} sends no new hook, so it passes", not denied(command, repo))
    git(repo, "switch", "-q", "second")
    # Each names `feature`, which the server has. A hook that read the first
    # name it finds would pass them all; the current branch, new here, decides.
    for command in ("git push origin second feature:feature",
                    "git push origin feature:feature second",
                    "git push origin feature:feature && git push origin second",
                    "git push origin feature:feature && bash -c 'git push origin second'",
                    'git push origin feature:feature; out="$(git push origin second)"',
                    "git push origin feature:feature >$(echo /dev/null) second",
                    "git push origin feature:feature\ngit push origin second",
                    "git push fork second:feature",
                    "git push origin second:main"):
        check(f"{command!r} cannot hide a first push", bool(denied(command, repo)))
    git(repo, "remote", "set-url", "origin", os.path.join(root, "gone"))
    check("an unreachable server fails open", not denied("git push origin second", repo))

    plain = make_repo(root, "plain")
    commit(plain, "notes.md")
    check("a push with no recorded run passes", not denied(PUSH, plain))
    head = validation_stamp.tree(plain)
    validation_stamp.write_outcomes(plain, head, {"Hook budget": False, "Check {links}": False, "Lint": True})
    reason = denied(PUSH, plain)
    check("a push of content that failed validation is denied",
          "- Hook budget\n- Check {links}\n\n" in reason and "#7783" in reason)
    check("the override passes a failed run",
          not denied("ALLOW_UNVALIDATED_HOOK_PUSH=1 " + PUSH, plain))
    validation_stamp.write_outcomes(plain, "0" * 40, {"Lint": False})
    check("a failed run on other content keeps the denial", bool(denied(PUSH, plain)))
    validation_stamp.write(plain, "1" * 40)
    check("a clean run on other content keeps the denial", bool(denied(PUSH, plain)))
    git(plain, "push", "-q", "origin", "feature")
    check("a later push of failed content is denied too", bool(denied(PUSH, plain)))
    validation_stamp.write_outcomes(plain, head, {"Hook budget": True})
    reason = denied(PUSH, plain)
    check("a step that passed since is no longer named", "Hook budget" not in reason and "{links}" in reason)
    validation_stamp.write_outcomes(plain, head, {"Check {links}": True})
    check("the push passes once every failed step passed", not denied(PUSH, plain))
    validation_stamp.write_outcomes(plain, head, {"Hook budget": False})
    commit(plain, "notes.md", "fixed\n")
    check("a commit after the failed run passes", not denied(PUSH, plain))
    validation_stamp.write_outcomes(plain, validation_stamp.tree(plain), {"Hook budget": False})
    validation_stamp.write(plain, validation_stamp.tree(plain))
    check("a clean run after the failed one passes", not denied(PUSH, plain))
    validation_stamp.path(plain, validation_stamp.FAILURE_NAME).write_text("{", encoding="utf-8")
    check("a record cut short fails open", not denied(PUSH, plain))

    other = make_repo(root, "other", runner=False)
    commit(other, "hooks/new.py")
    check("a repository without the runner passes", not denied(PUSH, other))
    check("a directory outside any repository passes", not denied(PUSH, root))

print("all passed" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
