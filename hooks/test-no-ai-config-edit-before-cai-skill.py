#!/usr/bin/env python3
"""Tests for hooks/no-ai-config-edit-before-cai-skill.py; optional arg: hook path."""
import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402
from shell_fixtures import sh_path  # noqa: E402

isolate_test_process()

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-ai-config-edit-before-cai-skill.py")
CAI = "cai: never assume anything that could be checked empirically"
WAKE = ('<wake reason="mention"><message from="human" id="cmsg_x">&lt;!-- reply 1 --&gt;\n'
        + CAI + "</message></wake>")
FAILS = []


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def call(name, **inp):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": "t", "name": name, "input": inp}]}}


def denied(records, tool, inp, cwd, env=None):
    path = os.path.join(cwd, "session.jsonl")
    with open(path, "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in records)
    clean = {k: v for k, v in os.environ.items() if k != "ALLOW_EDIT_BEFORE_CAI_SKILL"}
    proc = subprocess.run([sys.executable, HOOK], capture_output=True, encoding="utf-8", timeout=20,
                          input=json.dumps({"tool_name": tool, "tool_input": inp, "cwd": cwd,
                                            "transcript_path": path}), env={**clean, **(env or {})})
    assert proc.returncode == 0, proc.stderr
    return bool(proc.stdout.strip()) and json.loads(
        proc.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def check(label, got, want):
    if got != want:
        FAILS.append(label)
    print(f"  {'ok  ' if got == want else 'FAIL'}  {label}")


with tempfile.TemporaryDirectory() as tmp:
    tmp = sh_path(os.path.realpath(tmp))
    for repo in ("rules", "other"):
        subprocess.run(["git", "init", "-q", "-b", "main", os.path.join(tmp, repo)], check=True)
    # A checkout under another folder name is known by its remote.
    subprocess.run(["git", "-C", os.path.join(tmp, "rules"), "remote", "add", "origin",
                    "https://github.com/Morrison-Lab/ai-config"], check=True)
    rule = {"file_path": os.path.join(tmp, "rules", "shared", "x.md"), "content": "x"}
    other = {"file_path": os.path.join(tmp, "other", "x.md"), "content": "x"}
    commit = {"command": f"git -C {tmp}/rules commit -qm x"}
    skill = call("Skill", skill="config-ai")
    cases = [
        ("a rule written before the skill", [user(CAI)], "Write", rule, True),
        ("the same from a project thread's wake", [user(WAKE)], "Write", rule, True),
        ("an edit", [user(CAI)], "Edit", rule, True),
        ("a commit there", [user(CAI)], "Bash", commit, True),
        ("a commit after a cd there", [user(CAI)], "Bash", {"command": f"cd {tmp}/rules && git commit -m x"}, True),
        ("ca: counts too", [user("ca: link the rendered page")], "Write", rule, True),
        ("after the skill", [user(CAI), skill], "Write", rule, False),
        ("after the skill under its alias", [user(CAI), call("Skill", skill="cai")], "Write", rule, False),
        ("after the plugin's copy", [user(CAI), call("Skill", skill="ai-config:config-ai")], "Write", rule, False),
        ("after reading the skill file", [user(CAI), call("Read", file_path="/r/skills/config-ai/SKILL.md")],
         "Write", rule, False),
        ("after another skill", [user(CAI), call("Skill", skill="ums")], "Write", rule, True),
        ("a new cai: after the skill", [user(CAI), skill, user("cai: another rule")], "Write", rule, True),
        ("a later plain message does not clear it", [user(CAI), user("status?")], "Write", rule, True),
        ("the user typed /cai", [user("<command-name>/cai</command-name> " + CAI)], "Write", rule, False),
        ("no cai: message", [user("fix the typo")], "Write", rule, False),
        ("a quoted cai:", [user("> cai: something\n\nwhat do you think?")], "Write", rule, False),
        ("a file in another repository", [user(CAI)], "Write", other, False),
        ("a commit in another repository", [user(CAI)], "Bash", {"command": f"git -C {tmp}/other commit -m x"}, False),
        ("a command that only names commit", [user(CAI)], "Bash", {"command": f"git -C {tmp}/rules log --grep commit"},
         False),
        ("the override on the commit", [user(CAI)], "Bash",
         {"command": "ALLOW_EDIT_BEFORE_CAI_SKILL=1 " + commit["command"]}, False),
        ("a relative path", [user(CAI)], "Write", {"file_path": "x.md"}, False),
    ]
    for label, records, tool, inp, want in cases:
        check(label, denied(records, tool, inp, tmp), want)
    check("the override in the environment",
          denied([user(CAI)], "Write", rule, tmp, {"ALLOW_EDIT_BEFORE_CAI_SKILL": "1"}), False)
    filler = [call("Bash", command="echo " + "x" * 400) for _ in range(20000)]
    start = time.monotonic()
    got = denied([user(CAI), *filler], "Write", rule, tmp)
    took = time.monotonic() - start
    check(f"a 10 MB transcript stays fast ({took:.1f} s)", (got, took < 5), (True, True))

for junk in ("", "not json", "[]", '{"tool_name": "Write", "tool_input": []}'):
    proc = subprocess.run([sys.executable, HOOK], input=junk, capture_output=True, encoding="utf-8")
    check(f"fails open on {junk[:12]!r}", (proc.returncode, proc.stdout), (0, ""))

print(f"\n{len(FAILS)} failure(s)")
sys.exit(bool(FAILS))
