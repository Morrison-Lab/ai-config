#!/usr/bin/env python3
"""PreToolUse deny: commit, push or open a PR while a refused call's edit is unread.

Rule: `shared/workflow/check-before-pushing.md` (ai-config#5831).
On 2026-11-18 a session ran `python3 <edit script>; git add; git commit; git
push` as one Bash call, and a hook refused it. The refusal spoke only of the
push, so the session took the edit as made, committed, and opened lds#2809 with
a body that listed a change its diff did not hold.

A refused call never reaches PostToolUse or PostToolUseFailure, so this hook
keeps one note per call and needs no transcript, which project threads lack:

  - PreToolUse writes a note for a Bash call that holds both an edit and a
    `git add`, `git commit` or `git push`.
  - PostToolUse and PostToolUseFailure remove the note, since that call ran,
    and the note of any refused call whose edits the finished call repeats.
  - PreToolUse denies a `git commit`, a `git push` or a new PR while a note
    from another call is left, unless this call repeats that note's edits.
  - `git diff` or `git show`, in a call that does none of those three, removes
    every note once it has succeeded. It is the one way out, so there is no
    override variable.

An edit is what no-chained-edit-and-commit-in-cloud.py counts (`sed -i`,
`perl -i`, a redirect into a file outside the scratch directories), or a Python
run other than `python -m`.

Deliberate limits:
  - A Python run that edits nothing counts too, and costs one `git diff`.
  - A call that is still running counts as refused.
  - A refused edit in a call with no git write leaves no note: nothing in such a
    refusal reads as being about another step.
Fails open: trouble is named on stderr and denies nothing.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
from pr_create import creates_pr, pushes  # noqa: E402
from shellcmd import git_subcommand, shell_c_expansions, simple_commands, strip_env  # noqa: E402
from sibling import load_sibling  # noqa: E402

PYTHON = re.compile(r"python[\d.]*(?:\.exe)?$")
MESSAGE = (
    "[hook: no-commit-after-refused-edit] An earlier Bash call held this edit and was refused, "
    "or has not finished, so nothing in it ran:\n\n    {edits}\n\n"
    "Run `git diff` in a call of its own, check that every change you mean to ship is there, "
    "make the missing ones, then try this again (ai-config#5831, "
    "shared/workflow/check-before-pushing.md).")


def simple(command):
    """Every simple command in COMMAND, with those inside `bash -c`."""
    return [argv for line in shell_c_expansions(command) for argv in simple_commands(line) or []]


def edits_in(argvs, inplace_edit):
    """The edits among ARGVS, each as one string."""
    found = []
    for argv in argvs:
        rest = strip_env(argv)[1]
        if not rest:
            continue
        runs_python = PYTHON.match(os.path.basename(rest[0])) and "-m" not in rest[1:2]
        if runs_python or inplace_edit(rest):
            found.append(" ".join(rest))
    return found


def notes_dir(payload):
    """Where this session's notes are, or this subagent's own."""
    who = f"{payload['session_id']} {payload.get('agent_id') or ''}"
    name = "ai-config-refused-edits-" + hashlib.sha256(who.encode()).hexdigest()[:16]
    return os.path.join(tempfile.gettempdir(), name)


def read_notes(directory):
    """{path: its edits} for each note left."""
    notes = {}
    for name in os.listdir(directory) if os.path.isdir(directory) else []:
        path = os.path.join(directory, name)
        try:
            with open(path, encoding="utf-8") as f:
                notes[path] = json.load(f)
        except FileNotFoundError:
            pass  # another call of this session removed it meanwhile
    return notes


def remove(paths):
    for path in paths:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass  # as above


def check(payload, inplace_edit):
    """The edits that a refused call left unread, when PAYLOAD must wait for them."""
    tool, tool_input = payload.get("tool_name"), payload.get("tool_input") or {}
    argvs = simple(tool_input.get("command") or "") if tool == "Bash" else []
    edits = edits_in(argvs, inplace_edit)
    git = {sub[0] for sub in map(git_subcommand, argvs) if sub}
    directory = notes_dir(payload)
    own = os.path.join(directory, hashlib.sha256(payload["tool_use_id"].encode()).hexdigest()[:16])
    notes = read_notes(directory)
    ships = "commit" in git or pushes(tool, tool_input) or creates_pr(tool, tool_input)
    if payload["hook_event_name"] != "PreToolUse":
        succeeded = payload["hook_event_name"] == "PostToolUse"
        read_diff = succeeded and git & {"diff", "show"} and not ships
        remove([path for path, held in notes.items()
                if read_diff or path == own or set(held) <= set(edits)])
        return []
    if edits and git & {"add", "commit", "push"}:
        os.makedirs(directory, mode=0o700, exist_ok=True)
        with open(own, "w", encoding="utf-8") as f:
            json.dump(edits, f)
    if not ships:
        return []
    return [edit for path, held in notes.items() if path != own and not set(held) <= set(edits)
            for edit in held]


def main():
    try:
        chained = load_sibling(__file__, "no-chained-edit-and-commit-in-cloud.py", required=True)
        waiting = check(json.load(sys.stdin), chained._inplace_edit)
    except Exception as exc:
        print(f"no-commit-after-refused-edit: not checked ({type(exc).__name__}: {exc})",
              file=sys.stderr)
        return 0
    if waiting:
        shown = "\n    ".join(edit if len(edit) <= 200 else edit[:200] + " ..." for edit in waiting)
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": MESSAGE.replace("{edits}", shown)}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
