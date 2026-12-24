#!/usr/bin/env python3
"""Tests for hooks/no-stale-body-file-post.py (ai-config#7208).

Run: python3 hooks/test-no-stale-body-file-post.py [hooks/no-stale-body-file-post.py]
"""
import json
import os
import subprocess
import sys
import tempfile
import uuid

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-stale-body-file-post.py")
TMP = tempfile.mkdtemp(prefix="test-no-stale-body-file-post-")
FAILS = []


def run(command, session, cwd=TMP, env=None):
    payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": session,
               "cwd": cwd, "tool_input": {"command": command}}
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
    path = os.path.join(TMP, name)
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
        command = template.format(p=os.path.join(TMP, name))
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

    check("disabled", run(cmd, s, env={"AI_CONFIG_NO_STALE_BODY_GUARD": "1"}), False)
    if FAILS:
        print("\n".join(FAILS))
        return 1
    print("test-no-stale-body-file-post: all cases pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
