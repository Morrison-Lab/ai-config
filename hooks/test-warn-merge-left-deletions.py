#!/usr/bin/env python3
"""Tests for hooks/warn-merge-left-deletions.py (ai-config#6007).

The last case makes a real partial clone, breaks its promisor remote, and runs
the merge, so the hook reads what git itself prints and leaves behind.

Run: python3 hooks/test-warn-merge-left-deletions.py [hooks/warn-merge-left-deletions.py]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

HERE = os.path.dirname(os.path.realpath(__file__))
HOOK = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(
    HERE, "warn-merge-left-deletions.py")
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
from git_config_env import disable_signing  # noqa: E402

for _name in [n for n in os.environ if n.startswith("GIT_")]:
    del os.environ[_name]  # a caller's GIT_DIR must not redirect the fixture repos
disable_signing(os.environ)
FAILED = "Exit code 128\nfatal: could not fetch 1a2b3c from promisor remote"
failures = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}   {label}")
    if not ok:
        failures.append(f"{label}: got {got!r}, want {want!r}")


def git(directory, *args, ok=True):
    done = subprocess.run(["git", "-C", directory, "-c", "user.name=t", "-c", "user.email=t@example.com",
                           *args], capture_output=True, text=True, encoding="utf-8")
    if ok and done.returncode:
        raise RuntimeError(f"git {args}: {done.stderr}")
    return done


def write(directory, name, text):
    path = os.path.join(directory, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def new_repo(path):
    os.makedirs(path)
    git(path, "init", "-q", "-b", "main")
    for name in ("a.txt", "sub/b c.txt", "keep.txt"):
        write(path, name, name)
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "one")
    return path


def run_hook(command, cwd, error=FAILED, event="PostToolUseFailure", tool="Bash", stdout=None, response=None):
    payload = {"hook_event_name": event, "tool_name": tool, "cwd": cwd,
               "tool_input": {"command": command}}
    if stdout is None:
        payload["error"] = error
    else:
        payload["tool_response"] = response or {"stdout": stdout, "stderr": ""}
    done = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                          text=True, encoding="utf-8", timeout=30)
    check(f"exit 0 for {command!r}", done.returncode, 0)
    return json.loads(done.stdout)["hookSpecificOutput"] if done.stdout.strip() else None


def main():
    root = tempfile.mkdtemp()
    try:
        repo = new_repo(os.path.join(root, "repo"))
        check("no file missing: silent", run_hook("git merge origin/main", repo), None)
        os.remove(os.path.join(repo, "a.txt"))
        os.remove(os.path.join(repo, "sub", "b c.txt"))

        out = run_hook("git merge origin/main", repo) or {}
        text = out.get("additionalContext", "")
        check("a failed merge: names both files", ("a.txt" in text, "'sub/b c.txt'" in text), (True, True))
        check("and no other", "keep.txt" in text, False)
        check("answers on the event that called it", out.get("hookEventName"), "PostToolUseFailure")
        out = run_hook("git pull 2>&1 | tail -5", repo, event="PostToolUse", stdout=FAILED) or {}
        check("a piped pull reaches PostToolUse", out.get("hookEventName"), "PostToolUse")

        check("a response that is plain text is read", bool(run_hook(
            "git pull | tail -5", repo, event="PostToolUse", stdout="", response=FAILED)), True)

        for label, command, cwd in (
            ("git -C", "git -C repo merge origin/main", root),
            ("another global option", "git --no-pager -c a.b=c merge origin/main", repo),
            ("cd first", "cd repo && git merge origin/main", root),
            ("cwd already moved by the command's cd", "cd repo && git merge origin/main", repo),
            ("run from a subfolder", "git merge origin/main", os.path.join(repo, "sub")),
        ):
            check(f"{label}: fires", bool(run_hook(command, cwd)), True)
        for label, kwargs in (
            ("another failure", {"command": "git merge origin/main", "error": "Exit code 1\nCONFLICT"}),
            ("a fetch", {"command": "git fetch origin"}),
            ("a merge only quoted", {"command": "echo 'git merge origin/main'"}),
            ("merge-base", {"command": "git merge-base HEAD origin/main"}),
            ("another tool", {"command": "git merge origin/main", "tool": "Read"}),
            ("not a repository", {"command": "git merge origin/main", "cwd": root}),
        ):
            check(f"{label}: silent", run_hook(**{"cwd": repo, **kwargs}), None)
        write(repo, ".git/MERGE_HEAD", "0" * 40)
        check("a merge in progress: silent", run_hook("git merge origin/main", repo), None)

        real_partial_clone(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("\n".join(failures) or "\nall passed")
    return 1 if failures else 0


def real_partial_clone(root):
    """Merge in a partial clone whose promisor remote has gone."""
    origin = new_repo(os.path.join(root, "origin"))
    git(origin, "config", "uploadpack.allowFilter", "true")
    copy = os.path.join(root, "copy")
    git(root, "clone", "-q", "-b", "main", "--filter=blob:none", "file://" + origin, copy)
    write(copy, "mine.txt", "mine")
    git(copy, "add", "-A")
    git(copy, "commit", "-q", "-m", "mine")
    os.remove(os.path.join(origin, "keep.txt"))
    write(origin, "a.txt", "changed")
    git(origin, "add", "-A")
    git(origin, "commit", "-q", "-m", "two")
    git(copy, "fetch", "-q", "origin")
    os.rename(origin, origin + "-gone")
    done = git(copy, "merge", "origin/main", ok=False)
    printed = done.stdout + done.stderr
    lost = git(copy, "ls-files", "--deleted").stdout.split()
    print(f"  real merge: exit {done.returncode}, missing files {lost}, output:\n{printed}")
    check("the real merge fails and names the promisor remote",
          (done.returncode != 0, "promisor remote" in printed), (True, True))
    out = run_hook("git merge origin/main", copy, error=f"Exit code {done.returncode}\n{printed}")
    check("the hook speaks exactly when that merge lost files", bool(out), bool(lost))


if __name__ == "__main__":
    sys.exit(main())
