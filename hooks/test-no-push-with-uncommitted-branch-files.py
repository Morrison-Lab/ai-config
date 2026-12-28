#!/usr/bin/env python3
"""Test the no-push-with-uncommitted-branch-files guard on throwaway repositories.

Run: python3 hooks/test-no-push-with-uncommitted-branch-files.py hooks/no-push-with-uncommitted-branch-files.py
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
                        else os.path.join(os.path.dirname(__file__), "no-push-with-uncommitted-branch-files.py"))
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
fails = []


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, env=ENV)


def write(repo, path, text):
    full = os.path.join(repo, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as handle:
        handle.write(text)


def make_repo(default="main"):
    """A clone-like repo: a page that includes a part, on `feat`, with `origin/<default>` set."""
    repo = sh_path(os.path.realpath(tempfile.mkdtemp(prefix="partial-")))
    git(repo, "init", "-q", "-b", default)
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@example.invalid")  # phi-allow
    write(repo, "page.qmd", "include _parts/_old.qmd\n")
    write(repo, "_parts/_old.qmd", "old\n")
    write(repo, "code.py", "a = 1\n")
    write(repo, "notes.md", "notes\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    git(repo, "update-ref", f"refs/remotes/origin/{default}", "HEAD")
    git(repo, "checkout", "-q", "-b", "feat")
    return repo


def commit(repo, path, text):
    write(repo, path, text)
    git(repo, "add", path)
    git(repo, "commit", "-qm", f"edit {path}")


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


# The mcs#181 case: the split is committed, the page's rewrite is not.
split = make_repo()
git(split, "rm", "-q", "_parts/_old.qmd")
write(split, "_parts/_new.qmd", "new\n")
git(split, "add", "_parts/_new.qmd")
git(split, "commit", "-qm", "split")
expect("a clean tree is quiet", run("git push", split), False)
write(split, "notes.md", "unrelated edit\n")
expect("an unrelated uncommitted edit is quiet", run("git push", split), False)
write(split, "page.qmd", "no includes\n")
expect("an edit that drops a deleted file's name is refused", run("git push -u origin feat", split), True,
       "page.qmd (drops _parts/_old.qmd, which the branch deletes)", "ALLOW_PARTIAL_PUSH=1")
write(split, "page.qmd", "include _parts/_old.qmd\ninclude _parts/_new.qmd\n")
expect("an edit that adds an added file's name is refused", run("git push", split), True,
       "page.qmd (adds _parts/_new.qmd, which the branch adds)")
write(split, "page.qmd", "include _parts/_old.qmd\nother words\n")
expect("an edit that touches neither name is quiet", run("git push", split), False)

half = make_repo()
commit(half, "code.py", "a = 2\n")
write(half, "code.py", "a = 3\n")
expect("an unstaged edit to a branch file is refused", run("git push", half), True,
       "code.py (the branch also changes it)", f"git -C {half} diff HEAD")
expect("a push from a subdirectory is refused", run("git push", os.path.join(half, "_parts")), True)
expect("`git -C` names the checkout", run(f"git -C {half} push", split), True, half)
expect("`cd` names the checkout", run(f"cd {half} && git push", split), True, half)
expect("a push of the branch by name is refused", run("git push origin feat", half), True)
expect("a push of HEAD to a branch is refused", run("git push origin HEAD:refs/heads/x", half), True)
expect("a push after a fetch is refused", run("git fetch origin; git push", half), True)
expect("a change to the tree after the push does not excuse it", run("git push && git checkout main", half), True)
expect("a branch named like a git command is checked", run("git branch -m commit && git push", half), True)
for first in ("git add -A && git commit -m x", "git stash", "git commit -am x"):
    expect(f"a command that runs `{first}` first is quiet", run(f"{first} && git push", half), False)
expect("a push of another commit is quiet", run("git push origin main", half), False)
expect("a deletion is quiet", run("git push origin --delete feat", half), False)
expect("a deletion by empty source is quiet", run("git push origin :feat", half), False)
expect("a dry run is quiet", run("git push --dry-run", half), False)
git(half, "tag", "v1")
expect("a tag is quiet", run("git push origin v1", half), False)
expect("a push of all tags is quiet", run("git push --tags", half), False)
expect("`--follow-tags` still sends the branch", run("git push --follow-tags", half), True)
expect("`--tags` beside a branch still sends it", run("git push --tags origin feat", half), True)
for flag in ("-nv", "-qn", "--dry", "-fd"):
    expect(f"a push with {flag} is quiet", run(f"git push {flag} origin feat", half), False)
expect("a forced push is refused", run("git push -fu origin feat", half), True)
expect("the override lets a push through", run("ALLOW_PARTIAL_PUSH=1 git push", half), False)
expect("an override of 0 does not count", run("ALLOW_PARTIAL_PUSH=0 git push", half), True)
expect("quoted text about a push is quiet", run("echo 'git push'", half), False)
expect("another tool is quiet", run("git push", half, tool="Read"), False)
git(half, "add", "code.py")
expect("a staged edit to a branch file is refused", run("git push", half), True, "code.py")

spaced = make_repo()
commit(spaced, "a b/é.txt", "1\n")
write(spaced, "a b/é.txt", "2\n")
expect("a path with a space and an accent is named", run("git push", spaced), True, "a b/é.txt")

many = make_repo()
for number in range(7):
    commit(many, f"f{number}.txt", "1\n")
    write(many, f"f{number}.txt", "2\n")
expect("a long list is cut", run("git push", many), True, "f4.txt", "and 2 more")

moved = make_repo()
git(moved, "checkout", "-q", "main")
write(moved, "page.qmd", "include old/part.qmd\n")
write(moved, "old/part.qmd", "part\n")
git(moved, "add", "-A")
git(moved, "commit", "-qm", "base with a part")
git(moved, "update-ref", "refs/remotes/origin/main", "HEAD")
git(moved, "checkout", "-q", "-B", "feat")
os.makedirs(os.path.join(moved, "new"))
git(moved, "mv", "old/part.qmd", "new/part.qmd")
git(moved, "commit", "-qm", "move")
write(moved, "page.qmd", "include ../new/part.qmd\n")
expect("a repoint of a file moved under the same name is refused", run("git push", moved), True, "part.qmd")

named = make_repo()
commit(named, "a.py", "1\n")
commit(named, "sub/index.md", "1\n")
for text in ("see data.py", "see a.pyx", "see my-a.py", "see docs/index.md",
             "see mysub/index.md", "see other/sub/index.md"):
    write(named, "notes.md", text + "\n")
    expect(f"`{text}` does not name an added file", run("git push", named), False)
for text in ("see `a.py`.", "see sub/index.md", "see (./sub/index.md)", "x/a.py then a.py"):
    write(named, "notes.md", text + "\n")
    expect(f"`{text}` names an added file", run("git push", named), True, "notes.md")

folder = make_repo()
commit(folder, "my dir (1)/new.qmd", "1\n")
write(folder, "notes.md", "include my dir (1)/new.qmd\n")
expect("a folder name with a space and parentheses is read", run("git push", folder), True, "notes.md")
write(folder, "notes.md", "include ../my dir (1)/new.qmd\n")
expect("a relative path to that folder is read", run("git push", folder), True, "notes.md")

large = make_repo()
git(large, "rm", "-q", "_parts/_old.qmd")
git(large, "commit", "-qm", "delete")
write(large, "page.qmd", "include _parts/_old.qmd\n" + "x" * 2_100_000)
expect("a file too large to scan is quiet", run("git push", large), False)

untracked = make_repo()
commit(untracked, "code.py", "a = 2\n")
write(untracked, "scratch.txt", "x\n")
expect("an untracked file is quiet", run("git push", untracked), False)

gone = make_repo()
commit(gone, "code.py", "a = 2\n")
os.remove(os.path.join(gone, "code.py"))
expect("an uncommitted deletion of a branch file is refused", run("git push", gone), True, "code.py")

master = make_repo(default="master")
commit(master, "code.py", "a = 2\n")
write(master, "code.py", "a = 3\n")
expect("a default branch named master is found", run("git push", master), True)

on_main = make_repo()
git(on_main, "checkout", "-q", "main")
write(on_main, "code.py", "a = 3\n")
expect("a branch with no commits of its own is quiet", run("git push", on_main), False)

no_remote = make_repo()
commit(no_remote, "code.py", "a = 2\n")
write(no_remote, "code.py", "a = 3\n")
git(no_remote, "update-ref", "-d", "refs/remotes/origin/main")
expect("no known default branch fails open", run("git push", no_remote), False)
expect("a missing directory fails open", run("git -C /no/such/dir push", half), False)

proc = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, encoding="utf-8", env=ENV)
expect("an unreadable payload fails open", proc.stdout, False)
if proc.returncode != 0 or "not checked" not in proc.stderr:
    fails.append(f"unreadable payload: exit {proc.returncode}, {proc.stderr!r}")

for line in fails:
    print("FAILED:", line)
sys.exit(1 if fails else 0)
