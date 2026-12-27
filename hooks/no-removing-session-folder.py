#!/usr/bin/env python3
"""PreToolUse guard: refuse to remove or move the session's own working folder.

A cloud session ran a lone `cd` into a temporary worktree, which made it the
session's working folder, and later removed that worktree (ai-config#7643).
CC Safety Net (`cwd.session-unusable`) then refused every Bash, Read and Write
call, the `mkdir` that would repair it included, and a restart came back to the
same deleted folder. Nothing inside the session can undo it, so deny first.

DENIES `git worktree remove` or `move`, a recursive `rm`, `rmdir` and `mv`
when a target is, or contains, the working folder: the payload's `cwd`, or the
folder a `cd` in the same command leaves the shell in. A `cd` away in the same
command does not clear the payload's `cwd`, since the shell keeps the new
folder only if the whole command succeeds.
Not read: `find -delete`, `xargs`, PowerShell, a variable or substitution the
text does not settle (`$PWD` and `$(pwd)` are read), a script file, and a
relative path inside `bash -c`. No override: moving out first is always open.
Fails open.
Writer and reviewer layers: shared-git-state.md, adversarial-reviewer.md.
"""
import glob
import json
import os
import sys

try:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
        os.path.realpath(__file__))), "scripts", "lib"))
    from shellcmd import (COMMAND_WRAPPERS, ENV_ASSIGNMENT, SHELL_KEYWORDS,
                          WRAPPER_ARG_WINDOW, commands_with_dir, git_target,
                          shell_c_expansions, without_redirections)
except Exception as _exc:  # broken install: say so and pass
    print(f"no-removing-session-folder: not evaluating ({_exc})", file=sys.stderr)
    commands_with_dir = None

SHELL_TOOLS = ("Bash", "bash", "run_command", "execute_command", "terminal", "shell")
PROGRAMS = ("git", "rm", "rmdir", "mv")

DENY = ("Blocked: `{segment}` would remove or move `{target}`, which holds this session's "
        "working folder `{cwd}`. Without that folder every later Bash, Read and Write call "
        "is refused, and a restart comes back to it. Push any finished branch there, run "
        "`cd <another existing folder>` as its own Bash call, confirm with `pwd`, then run "
        "this again. If the shell returns to `{cwd}`, it is where the session started: "
        "leave it in place.")


def _program_argv(argv):
    """ARGV from the program token, past assignments, keywords and wrappers."""
    i, wrapped = 0, False
    while i < len(argv):
        tok = argv[i]
        if ENV_ASSIGNMENT.match(tok) or tok in SHELL_KEYWORDS:
            wrapped = False
        elif os.path.basename(tok) in COMMAND_WRAPPERS:
            wrapped = True
        else:
            break
        i += 1
    if wrapped:  # a wrapper's own options: `sudo -u me rm ...`
        for k, tok in enumerate(argv[i:i + WRAPPER_ARG_WINDOW]):
            if os.path.basename(tok) in PROGRAMS:
                return argv[i + k:]
    return argv[i:]


def _operands(args):
    """`(options, operands)` of ARGS, honouring `--`."""
    end = args.index("--") if "--" in args else len(args)
    options = [a for a in args[:end] if a.startswith("-") and a != "-"]
    return options, [a for a in args[:end] if a not in options] + args[end + 1:]


def _targets(argv, cur):
    """`(kind, operands, folder)` for what ARGV removes or moves away, or None."""
    program = os.path.basename(argv[0])
    if program == "git":
        rest, where = git_target(["git", *argv[1:]], cur)
        if rest[1:2] != ["worktree"] or rest[2:3] not in (["remove"], ["move"]):
            return None
        operands = _operands(rest[3:])[1]
        return "worktree", operands[:1], where
    options, operands = _operands(argv[1:])
    if program == "rm":
        recursive = any(o == "--recursive" or (not o.startswith("--") and ("r" in o or "R" in o))
                        for o in options)
        return ("rm", operands, cur) if recursive else None
    if program == "rmdir":
        return "rm", operands, cur
    if program != "mv":
        return None
    into = any(o.startswith(("-t", "--target-directory")) for o in options)
    if "-t" in options or "--target-directory" in options:
        operands = operands[1:]  # the first operand is the option's folder
    return "mv", operands if into else operands[:-1], cur


def _paths(operand, folder, cwd):
    """The absolute paths OPERAND names when the shell stands in FOLDER."""
    here = folder or cwd
    for spelling in ("$(pwd)", "`pwd`", "${PWD}", "$PWD"):
        if folder:
            operand = operand.replace(spelling, here)
    operand = os.path.expandvars(os.path.expanduser(operand))
    if "$" in operand or "`" in operand:
        return []
    if not os.path.isabs(operand):
        if folder is None:
            return []
        operand = os.path.join(folder, operand)
    if any(ch in operand for ch in "*?["):
        return glob.glob(operand)
    return [operand]


def _holds(path, folder):
    """True when removing PATH takes FOLDER with it."""
    path = os.path.normpath(path)
    parent, name = os.path.split(path)
    spellings = {path, os.path.join(os.path.realpath(parent), name)}
    inside = {os.path.normpath(folder), os.path.realpath(folder)}
    return any(f == s or f.startswith(s.rstrip(os.sep) + os.sep)
               for s in spellings for f in inside)


def _named_worktree(operand, folder):
    """The linked worktree above FOLDER that git would match OPERAND to by its
    last path components, or None."""
    suffix = os.sep + os.path.normpath(operand)
    while folder != os.path.dirname(folder):
        if os.path.isfile(os.path.join(folder, ".git")):
            return folder if folder.endswith(suffix) else None
        folder = os.path.dirname(folder)
    return None


def _hit(command, cwd):
    """`(segment, target, working folder)` for the first refused command, or None."""
    for depth, piece in enumerate(shell_c_expansions(command)):
        start = cwd if depth == 0 else None
        cmds = commands_with_dir(piece, start)
        if cmds is None:
            continue
        ending = commands_with_dir(piece + "\n:", start)
        protected = [cwd] + [d for d in [ending[-1][1] if ending else None]
                             if d and os.path.isdir(d)]
        for argv, cur in cmds:
            argv = _program_argv(without_redirections(argv))
            found = _targets(argv, cur) if argv else None
            if not found:
                continue
            kind, operands, folder = found
            for operand in operands:
                if kind != "worktree" and os.path.basename(operand.rstrip("/")) in (".", ".."):
                    continue  # rm, rmdir and mv refuse these themselves
                paths = _paths(operand, folder, cwd)
                if kind == "worktree" and not any(os.path.exists(p) for p in paths):
                    paths = [p for p in [_named_worktree(operand, cwd)] if p]
                for path in paths:
                    for kept in protected:
                        if os.path.isdir(path) and _holds(path, kept):
                            return " ".join(argv), path, kept
    return None


def main() -> int:
    try:  # unreadable input, or a guard bug, must not block every command
        payload = json.load(sys.stdin)
        inp = payload.get("tool_input") or {}
        command = inp.get("command") or inp.get("CommandLine") or inp.get("cmd") or ""
        cwd = inp.get("Cwd") or payload.get("cwd") or ""
        hit = (commands_with_dir and payload.get("tool_name") in SHELL_TOOLS
               and isinstance(command, str) and os.path.isabs(cwd) and os.path.isdir(cwd)
               and _hit(command, cwd))
    except Exception as exc:
        print(f"no-removing-session-folder: not evaluated ({exc})", file=sys.stderr)
        return 0
    if hit:
        segment, target, kept = hit
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": DENY.format(segment=segment, target=target,
                                                    cwd=kept)}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
