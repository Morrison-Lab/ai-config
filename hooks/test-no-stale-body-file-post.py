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


def run(event, command, session, cwd=TMP, env=None, response=None):
    payload = {"hook_event_name": event, "tool_name": "Bash", "session_id": session,
               "cwd": cwd, "tool_input": {"command": command}}
    if response is not None:
        payload["tool_response"] = response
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


def posted(command, session):
    """A post that ran: PreToolUse passes, then PostToolUse records it."""
    denied = run("PreToolUse", command, session)
    run("PostToolUse", command, session)
    return denied


def main():
    s = str(uuid.uuid4())
    write("a.md", "first post")
    cmd = "gh api repos/o/r/issues/1/comments -F body=@a.md --jq .html_url"
    check("first post passes", posted(cmd, s), False)
    # The Write of a new text was refused, so a.md still holds the first post.
    check("same text again is denied", run("PreToolUse", cmd, s), True)
    check("override passes", run("PreToolUse", "ALLOW_REPEAT_POST_BODY=1 " + cmd, s), False)
    write("a.md", "second post")
    check("rewritten file passes", run("PreToolUse", cmd, s), False)
    check("another session is not affected", run("PreToolUse", cmd, str(uuid.uuid4())), False)

    # Each flag form is read, and only after a post from it ran.
    forms = {
        "b.md": "gh api -X PATCH repos/o/r/pulls/2 -F body=@{p}",
        "c.md": "gh api repos/o/r/issues/3/comments --field body=@{p}",
        "d.md": "gh pr create --title t --body-file {p}",
        "e.md": "gh issue create -t x -F {p}",
        "f.json": "gh api repos/o/r/pulls/4/reviews --input {p}",
        "g.txt": "git -C /tmp/x commit -q -F {p}",
        "h.txt": "git commit --file={p}",
    }
    for name, template in forms.items():
        write(name, f"text of {name}")
        command = template.format(p=os.path.join(TMP, name))
        check(f"{name} first", posted(command, s), False)
        check(f"{name} repeat", run("PreToolUse", command, s), True)

    # A denied call never ran, so it records nothing.
    s2 = str(uuid.uuid4())
    write("i.md", "text i")
    cmd_i = "gh api repos/o/r/issues/5/comments -F body=@i.md"
    run("PreToolUse", cmd_i, s2)
    check("no record without PostToolUse", run("PreToolUse", cmd_i, s2), False)

    # A post that failed records nothing, so its retry passes.
    for resp in ({"stdout": "", "stderr": "gh: Not Found (HTTP 404)"},
                 {"stdout": "", "stderr": "", "interrupted": True},
                 {"stdout": "", "stderr": "", "exit_code": 1}):
        s3 = str(uuid.uuid4())
        run("PostToolUse", cmd_i, s3, response=resp)
        check(f"retry after failure {resp}", run("PreToolUse", cmd_i, s3), False)
    s4 = str(uuid.uuid4())
    run("PostToolUse", cmd_i, s4, response={"stdout": "https://x", "stderr": ""})
    check("repeat after a successful post", run("PreToolUse", cmd_i, s4), True)

    # Not body files: `-f` sends literal text, stdin, a missing file, other programs.
    for command in ["gh api repos/o/r/issues/6/comments -f body=@a.md",
                    "gh api repos/o/r/issues/6/comments -F body=@-",
                    "gh api repos/o/r/issues/6/comments -F body=@missing.md",
                    "cat a.md",
                    "gh api -X PATCH repos/o/r/pulls/2 -F base=main"]:
        posted(command, s)
        check(f"passes: {command}", run("PreToolUse", command, s), False)

    check("disabled", run("PreToolUse", cmd.replace("a.md", "b.md"), s,
                          env={"AI_CONFIG_NO_STALE_BODY_GUARD": "1"}), False)
    if FAILS:
        print("\n".join(FAILS))
        return 1
    print("test-no-stale-body-file-post: all cases pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
