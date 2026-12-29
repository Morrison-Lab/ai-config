#!/usr/bin/env python3
"""Tests for hooks/no-stale-body-file-post.py (ai-config#7208, #7099).

Run: python3 hooks/test-no-stale-body-file-post.py [hooks/no-stale-body-file-post.py]
"""
import json
import os
import posixpath
import subprocess
import sys
import tempfile
import uuid

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-stale-body-file-post.py")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shell_fixtures import sh_path  # noqa: E402

TMP = sh_path(tempfile.mkdtemp(prefix="test-no-stale-body-file-post-"))
FAILS = []


def run(command, session, cwd=TMP, env=None, tool="Bash"):
    """Run the hook; for a Write or Edit, `command` is the file's path."""
    key = "command" if tool == "Bash" else "file_path"
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "session_id": session,
               "cwd": cwd, "tool_input": {key: command}}
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), text=True,
                          capture_output=True, env={**os.environ, **(env or {})},
                          check=False)
    if proc.returncode != 0:
        FAILS.append(f"exit {proc.returncode} for {command!r}: {proc.stderr}")
    if not proc.stdout.strip():
        return False
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    return out.get("permissionDecision") == "deny"


def write(name, text):
    path = posixpath.join(TMP, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def check(label, got, want):
    if got != want:
        FAILS.append(f"{label}: denied={got}, want {want}")


def main():
    s = str(uuid.uuid4())
    write("a.md", "first post")
    cmd = "gh api repos/o/r/issues/1/comments -F body=@a.md --jq .html_url"
    check("first post passes", run(cmd, s), False)
    # The Write of a new text was refused, so a.md still holds the first post.
    check("same text again is denied", run(cmd, s), True)
    check("override passes", run("ALLOW_REPEAT_POST_BODY=1 " + cmd, s), False)
    write("a.md", "second post")
    check("rewritten file passes", run(cmd, s), False)
    check("its repeat is denied", run(cmd, s), True)
    check("another session is not affected", run(cmd, str(uuid.uuid4())), False)
    check("a relative path from another cwd is another file",
          run(cmd, s, cwd=tempfile.mkdtemp(prefix="other-")), False)

    # Each flag form is read.
    forms = {
        "b.md": "gh api -X PATCH repos/o/r/pulls/2 -F body=@{p}",
        "c.md": "gh api repos/o/r/issues/3/comments --field body=@{p}",
        "d.md": "gh pr create --title t --body-file {p}",
        "e.md": "gh issue create -t x -F {p}",
        "f.json": "gh api repos/o/r/pulls/4/reviews --input {p}",
        "g.txt": "git -C /tmp/x commit -q -F {p}",
        "h.txt": "git commit --file={p}",
        "i.md": "cd /tmp && gh api repos/o/r/issues/7/comments -Fbody=@{p}",
    }
    for name, template in forms.items():
        write(name, f"text of {name}")
        command = template.format(p=posixpath.join(TMP, name))
        check(f"{name} first", run(command, s), False)
        check(f"{name} repeat", run(command, s), True)

    # Not body files: `-f` sends literal text, stdin, a missing file, other programs.
    for command in ["gh api repos/o/r/issues/6/comments -f body=@a.md",
                    "gh api repos/o/r/issues/6/comments -F body=@-",
                    "gh api repos/o/r/issues/6/comments -F body=@missing.md",
                    "cat a.md",
                    "gh api -X PATCH repos/o/r/pulls/2 -F base=main",
                    "git commit -m 'a message'"]:
        run(command, s)
        check(f"passes: {command}", run(command, s), False)

    # A Write or Edit that was sent but has not changed the file (ai-config#7099).
    for n, tool in enumerate(("Write", "Edit", "MultiEdit")):
        path = write(f"w{n}.md", "text from before, never posted")
        command = f"gh api repos/o/r/issues/8/comments -F body=@{path}"
        check(f"{tool}: passes with no write sent", run(command, str(uuid.uuid4())), False)
        check(f"{tool} itself is never denied", run(path, s, tool=tool), False)
        check(f"{tool} refused, post denied", run(command, s), True)
        check(f"{tool} refused, still denied", run(command, s), True)
        check(f"{tool}: another session is not affected", run(command, str(uuid.uuid4())), False)
        check(f"{tool}: the repeat override does not lift it",
              run("ALLOW_REPEAT_POST_BODY=1 " + command, s), True)
        write(f"w{n}.md", "the new text")
        check(f"{tool} landed, post passes", run(command, s), False)
        check(f"{tool} landed, its repeat is denied", run(command, s), True)
    # A filesystem that rounds times down can date a finished write before its call.
    path = write("rounded.md", "text from before")
    run(path, s, tool="Write")
    write("rounded.md", "the new text of the post")
    os.utime(path, (1_000_000_000, 1_000_000_000))
    check("a finished write with a rounded-down time passes",
          run(f"git commit -F {path}", s), False)
    run(posixpath.join(TMP, "made.md"), s, tool="Write")
    path = write("made.md", "a new file")
    check("a file the write created passes", run(f"git commit -F {path}", s), False)
    path = write("override.md", "kept on purpose")
    run(path, s, tool="Write")
    check("the write override passes",
          run(f"ALLOW_POST_BEFORE_WRITE=1 git commit -F {path}", s), False)
    link = posixpath.join(TMP, "link.md")
    os.symlink(path, link)
    run(link, s, tool="Write")
    check("a post through the file's other name is denied", run(f"git commit -F {path}", s), True)
    run(posixpath.join(TMP, "new.md"), s, tool="Write")
    check("a file that does not exist is left to gh",
          run("gh issue create -t x -F new.md", s), False)

    check("disabled", run(cmd, s, env={"AI_CONFIG_NO_STALE_BODY_GUARD": "1"}), False)
    if FAILS:
        print("\n".join(FAILS))
        return 1
    print("test-no-stale-body-file-post: all cases pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
