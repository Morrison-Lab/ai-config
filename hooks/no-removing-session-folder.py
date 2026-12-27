#!/usr/bin/env python3
"""PreToolUse guard: refuse to remove or move the session's own working folder.

A cloud session ran a lone `cd` into a temporary worktree, which made it the
session's working folder, and later removed that worktree (ai-config#7643).
CC Safety Net (`cwd.session-unusable`) then refused every Bash, Read and Write
call, the `mkdir` that would repair it included, and a restart came back to the
same deleted folder. Nothing inside the session can undo it, so deny first.

DENIES `git worktree remove` or `move`, a recursive `rm`, `rmdir` and `mv`
when a target is, or contains, the payload's `cwd`, the folder the session
started in (`CLAUDE_PROJECT_DIR`), or the folder a `cd` in the same command
leaves the shell in. A `cd` away in the same command does not clear the
payload's `cwd`, since the shell keeps the new folder only if the whole command
succeeds.
Reads `$PWD`, quoted `"$(pwd)"` and `"$(git rev-parse --show-toplevel)"`, a
literal assignment or `for` list earlier in the same command, and one brace list.
Not read: `find`, `xargs`, PowerShell, an interpreter's delete call, a script
file, any other variable or substitution not set in the hook's environment, and
a relative path inside `bash -c` or a heredoc script.
No override: a `cd` in its own call, or the removal in its own call, clears
every case but the start folder, which is left in place. Fails open.
Writer and reviewer layers: shared-git-state.md, adversarial-reviewer.md.
"""
import glob
import json
import os
import re
import sys

try:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
        os.path.realpath(__file__))), "scripts", "lib"))
    from shellcmd import (COMMAND_WRAPPERS, ENV_ASSIGNMENT, SHELL_KEYWORDS,
                          WRAPPER_ARG_WINDOW, commands_with_dir, git_target,
                          shell_c_expansions, stdin_shell_scripts,
                          without_redirections)
except Exception as _exc:  # broken install: say so and pass
    print(f"no-removing-session-folder: not evaluating ({_exc})", file=sys.stderr)
    commands_with_dir = None

SHELL_TOOLS = ("Bash", "bash", "run_command", "execute_command", "terminal", "shell")
PROGRAMS = ("git", "rm", "rmdir", "mv")

DENY = ("Blocked: `{segment}` would remove or move `{target}`, which holds {what} "
        "`{folder}`. Without that folder every later Bash, Read and Write call is refused, "
        "and a restart comes back to it. {remedy}")

# `(what the folder is, how to get out)` for each way a folder is protected.
CASES = {
    "cwd": ("this session's working folder",
            "Push any finished branch there, run `cd <another existing folder>` as its own "
            "Bash call, confirm with `pwd`, then run this again."),
    "start": ("the folder this session started in",
              "The shell returns there, so leave it in place. Push any finished branch there."),
    "cd": ("the folder this command's own `cd` leaves the shell in",
           "Put the `cd` and its command in `( )`, so the session does not move."),
}

ASSIGNMENT = re.compile(r"\A([A-Za-z_][A-Za-z0-9_]*)=(.*)\Z", re.S)
BRACES = re.compile(r"(?<!\$)\{([^{}]*,[^{}]*)\}")
TOPLEVEL = "$(git rev-parse --show-toplevel)"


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
    """`(kind, operands, base)` for what ARGV removes or moves away, or None.
    `base` is the folder a relative operand is joined to."""
    program = os.path.basename(argv[0])
    if program == "git":
        rest, where = git_target(["git", *argv[1:]], cur)
        if rest[1:2] != ["worktree"] or rest[2:3] not in (["remove"], ["move"]):
            return None
        operands = _operands(rest[3:])[1]
        return "worktree", operands[:1], where
    args, into = argv[1:], False
    if program == "mv":
        args, into = _without_target_folder(args)
    options, operands = _operands(args)
    if program == "rm":
        recursive = any(o == "--recursive" or (not o.startswith("--") and ("r" in o or "R" in o))
                        for o in options)
        return ("rm", operands, cur) if recursive else None
    if program == "rmdir":
        return "rm", operands, cur
    if program != "mv":
        return None
    return "mv", operands if into else operands[:-1], cur


def _without_target_folder(args):
    """`(args, named)`: `mv` ARGS less the folder `-t` or `--target-directory`
    names, which is a destination rather than a source."""
    out, named, take = [], False, False
    for k, arg in enumerate(args):
        if take:
            take = False
        elif arg == "--":
            return out + args[k:], named
        elif arg == "--target-directory" or re.match(r"\A-[A-Za-z]*t\Z", arg):
            named = take = True
        elif arg.startswith(("--target-directory=", "-t")):
            named = True
        else:
            out.append(arg)
    return out, named


def _worktree_root(folder):
    """The nearest folder at or above FOLDER that holds `.git`, or None."""
    while folder != os.path.dirname(folder):
        if os.path.exists(os.path.join(folder, ".git")):
            return folder
        folder = os.path.dirname(folder)
    return None


def _spellings(operand, settled):
    """OPERAND with the command's literal variables and one brace list expanded."""
    found = [operand]
    for name, values in settled.items():
        ref = re.compile(r"\$(?:\{%s\}|%s(?![A-Za-z0-9_]))" % (name, name))
        found = [ref.sub(lambda _m, v=value: v, word)
                 for word in found for value in (values if ref.search(word) else [""])]
    out = []
    for word in found:
        brace = BRACES.search(word)
        out += ([word[:brace.start()] + part + word[brace.end():]
                 for part in brace.group(1).split(",")] if brace else [word])
    return out


def _settle(argv, settled):
    """Record the literal assignments or `for` list ARGV makes."""
    words = [w for w in argv if w not in ("do", "then", "{", "export")]
    if words[:1] == ["for"] and words[2:3] == ["in"]:
        values = [w for word in words[3:] for w in _spellings(word, settled)]
        if not any("$" in v or "`" in v for v in values):
            settled[words[1]] = values
        return
    pairs = [ASSIGNMENT.match(w) for w in words]
    if pairs and all(pairs):
        for match in pairs:
            values = _spellings(match.group(2), settled)
            if len(values) == 1 and "$" not in values[0] and "`" not in values[0]:
                settled[match.group(1)] = values
            else:
                settled.pop(match.group(1), None)


def _paths(operand, shell, base):
    """The absolute paths OPERAND names: the shell, standing in SHELL, expands it,
    and a relative result is joined to BASE. Either is None when unknown."""
    for spelling in ("$(pwd)", "`pwd`", "${PWD}", "$PWD"):
        if spelling in operand:
            if shell is None:  # never the hook's own PWD
                return []
            operand = operand.replace(spelling, shell)
    if TOPLEVEL in operand:
        root = shell and _worktree_root(shell)
        if not root:
            return []
        operand = operand.replace(TOPLEVEL, root)
    operand = os.path.expandvars(os.path.expanduser(operand))
    if not operand or "$" in operand or "`" in operand:
        return []
    if not os.path.isabs(operand):
        if base is None:
            return []
        operand = os.path.join(base, operand)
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
    parts = os.path.normpath(operand).split(os.sep)
    while parts and parts[0] == "..":  # `git -C "$repo"` left the base unknown
        parts = parts[1:]
    suffix = os.sep + os.sep.join(parts)
    while folder != os.path.dirname(folder):
        # A submodule has its own `.git` file, so a miss keeps walking up.
        if os.path.isfile(os.path.join(folder, ".git")) and folder.endswith(suffix):
            return folder
        folder = os.path.dirname(folder)
    return None


def _hit(command, cwd):
    """`(segment, target, case, folder)` for the first refused command, or None."""
    started = os.environ.get("CLAUDE_PROJECT_DIR") or ""
    pieces = shell_c_expansions(command)
    pieces += [script for script, _ in stdin_shell_scripts(command) if script not in pieces]
    for depth, piece in enumerate(pieces):
        start = cwd if depth == 0 else None
        cmds = commands_with_dir(piece, start)
        if cmds is None:
            continue
        ending = commands_with_dir(piece + "\n:", start)
        end = ending[-1][1] if ending else None
        protected = [("cwd", cwd)]
        if os.path.isabs(started) and os.path.isdir(started):
            protected.insert(0, ("start", started))
        # A child shell's `cd` never moves the session.
        if depth == 0 and end and os.path.isdir(end):
            protected.append(("cd", end))
        settled = {}
        for argv, cur in cmds:
            _settle(argv, settled)
            argv = _program_argv(without_redirections(argv))
            found = _targets(argv, cur) if argv else None
            if not found:
                continue
            kind, operands, base = found
            for operand in [w for o in operands for w in _spellings(o, settled)]:
                if kind != "worktree" and os.path.basename(operand.rstrip("/")) in (".", ".."):
                    continue  # rm, rmdir and mv refuse these themselves
                paths = _paths(operand, cur, base)
                if kind == "worktree" and not any(os.path.exists(p) for p in paths):
                    paths = [p for p in [_named_worktree(operand, cwd)] if p]
                for path in paths:
                    for case, kept in protected:
                        if os.path.isdir(path) and _holds(path, kept):
                            return " ".join(argv), path, case, kept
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
        segment, target, case, kept = hit
        what, remedy = CASES[case]
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": DENY.format(
                segment=segment, target=target, what=what, folder=kept,
                remedy=remedy)}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
