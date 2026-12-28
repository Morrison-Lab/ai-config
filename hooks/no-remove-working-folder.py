#!/usr/bin/env python3
"""PreToolUse guard: refuse removing the folder the session is working in.

On 2026-12-27 a session ran a lone `cd` into a temporary git worktree, which
made it the session's working folder, and later removed that worktree. From
then on CC Safety Net (rule `cwd.session-unusable`) refused every Bash, Read
and Write call, a worker restart came back in the same missing folder, and two
finished, unpushed branches could not be reached (ai-config#7643). The trap was
already written down in memories/git-worktrees.md (measured 2026-11-30).

DENIES, when the target is the payload's `cwd` or a folder that contains it:

  * `git worktree remove <folder>` and `git worktree move <folder> <new>`;
  * `rm` with `-r`, `-R` or `--recursive`;
  * `rmdir <folder>`;
  * `mv <folder>... <destination>`.

It denies the same commands on the folder the session started in
(`CLAUDE_PROJECT_DIR`), even after a `cd` out of it, because the shell can be
returned there.

They are read under a wrapper such as `sudo` and inside `sh -c` too. A target
is resolved against the directory the command runs in, with `~`, `$HOME`,
`$PWD`, `$(pwd)`, `$(git rev-parse --show-toplevel)`, a glob, and a name
assigned earlier in the same command expanded.

ALLOWS a command whose own `cd` leaves the session outside the target, as in
`cd /repo && git worktree remove /tmp/wt`, or goes somewhere the text does not
say (`cd "$(mktemp -d)"`), unless the target holds the start folder, and any command prefixed
`ALLOW_REMOVE_WORKING_FOLDER=1`, for a removal that is the session's last call.

NOT READ, by choice: `find -delete`, `xargs rm`, a script file, a path from any
other `$(...)`, a worktree given by its name rather than its path, a folder the
same command moves into and removes, and a folder removed by another session.
Fails open on input it cannot parse, and says so.
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys

try:
    _LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                        "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from shellcmd import (COMMAND_WRAPPERS, SHELL_KEYWORDS, env_value, git_subcommand,
                          git_target, move_dir, nested_shell_commands, payload_dir,
                          simple_commands_with_scope, strip_env, unreachable_cd, walk_dirs,
                          without_redirections)
    from tool_names import is_shell_tool, shell_command
except Exception as _exc:  # broken install: say so, then allow
    print(f"no-remove-working-folder: cannot load scripts/lib ({_exc}); "
          "not evaluating", file=sys.stderr)
    walk_dirs = None

OVERRIDE = "ALLOW_REMOVE_WORKING_FOLDER"
RECURSIVE = re.compile(r"-[A-Za-z]*[rR][A-Za-z]*|--recursive")
VARIABLE = re.compile(r"\$(?:(\w+)|\{(\w+)(?::?[-?=][^}]*)?\})")  # `$D`, `${D}`, `${D:?}`
ASSIGNMENT = re.compile(r"(\w+)=(.*)", re.S)
GIT_TOP = "_no_remove_working_folder_git_top"  # a name no command would use
# Commands that print a folder known before they run, and the name each is read as.
PRINTS_FOLDER = ((re.compile(r"\$\(\s*pwd\s*\)|`pwd`"), "${PWD}"),
                 (re.compile(r"\$\(\s*git rev-parse --show-toplevel\s*\)"
                             r"|`git rev-parse --show-toplevel`"), "${%s}" % GIT_TOP))
DECLARERS = {"export", "declare", "local", "readonly", "typeset"}
REMOVERS = {"rm", "rmdir", "mv", "git"}
# `mv`'s option for the folder to move into; that folder is the next word when nothing follows it.
TARGET_OPTION = re.compile(r"-[A-Za-z]*t|--target-directory")
MAX_NESTED = 3
# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
DENY_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                         "messages", "no-remove-working-folder.md")
START_DENY_FILE = os.path.join(os.path.dirname(DENY_FILE), "no-remove-start-folder.md")
START_DENY_FALLBACK = "Refused: `{target}` holds the folder this session started in, `{cwd}`."
DENY_FALLBACK = ("Refused: `{target}` holds this session's working folder, `{cwd}`. "
                 "Run `cd` to another existing folder in a call of its own first.")


def _deny_text(target, folder, started):
    """The deny text for FOLDER, the start folder when STARTED, else the working folder."""
    path, fallback = ((START_DENY_FILE, START_DENY_FALLBACK) if started
                      else (DENY_FILE, DENY_FALLBACK))
    try:
        with open(path, encoding="utf-8") as handle:
            template = handle.read().strip()
    except OSError:
        template = fallback
    return template.format(target=target, cwd=folder, override=OVERRIDE)


def _operands(words):
    """The words that are not options; after `--` every word is one."""
    if "--" in words:
        cut = words.index("--")
        return _operands(words[:cut]) + words[cut + 1:]
    return [w for w in words if not w.startswith("-")]


def _moved(words):
    """The paths `mv WORDS` moves away: all but the last, or but the folder `-t` names."""
    sources = []
    for before, word in zip(["", *words], words):
        if not TARGET_OPTION.fullmatch(before):
            sources.append(word)
    into = any(TARGET_OPTION.match(w) for w in words)
    return _operands(sources) if into else _operands(sources)[:-1]


def _program_words(argv):
    """ARGV from its program on, past redirections, keywords and wrappers (`timeout 60`)."""
    words = without_redirections(argv)
    while words and words[0] in SHELL_KEYWORDS:
        words = words[1:]
    rest = strip_env(words)[1]
    before = words[:len(words) - len(rest) + 1]
    if any(os.path.basename(w) in COMMAND_WRAPPERS for w in before):
        at = [k for k, w in enumerate(rest) if os.path.basename(w) in REMOVERS]
        return rest[at[0]:] if at else []
    return rest


def _removed(argv, where):
    """`(paths this command removes or moves away, the directory they are read in)`."""
    words = _program_words(argv)
    program = os.path.basename(words[0]) if words else ""
    paths = _operands(words[1:])
    if program == "git":
        name, rest, _env = git_subcommand(words) or ("", [], [])
        if name != "worktree" or not rest or rest[0] not in ("remove", "move"):
            return [], where
        return _operands(rest[1:])[:1], git_target(["git", *words[1:]], where)[1]
    if program == "rmdir" or program == "rm" and any(map(RECURSIVE.fullmatch, words[1:])):
        return paths, where
    if program == "mv":
        return _moved(words[1:]), where
    return [], where


def _fill(word, names):
    """WORD with the names this command has set, and `~`, filled in."""
    word = VARIABLE.sub(lambda m: names.get(m.group(1) or m.group(2), m.group(0)), word)
    return os.path.expanduser(word)


def _expand(path, where, names):
    """The absolute paths PATH names, or [] when the text does not say."""
    path = _fill(path, names)
    if "$" in path or "`" in path or not (os.path.isabs(path) or where):
        return []
    path = os.path.join(where or "", path)
    return [os.path.realpath(p) for p in (glob.glob(path) or [path])]


def _git_top(where):
    """The top folder of the repository WHERE is in, or None."""
    while not os.path.exists(os.path.join(where, ".git")):
        if where == os.path.dirname(where):
            return None
        where = os.path.dirname(where)
    return where


def _record_names(argv, where, names):
    """Add ARGV's assignments, also under `export`, to NAMES, and set PWD and GIT_TOP's name."""
    for name, folder in (("PWD", where), (GIT_TOP, where and _git_top(where))):
        names.pop(name, None)
        if folder:
            names[name] = folder
    for word in argv:
        found = ASSIGNMENT.fullmatch(word)
        if found:
            names[found.group(1)] = _fill(found.group(2), names)
        elif word not in DECLARERS and not word.startswith("-"):
            break


def _steps(line, start, names):
    """Yield `(argv, directory, names so far)` for each command of LINE, nested shells apart."""
    commands = simple_commands_with_scope(line + "\n:")
    if commands is None:
        return
    piped = unreachable_cd(line)

    def move(rest, cur):
        return None if piped else move_dir([rest[0], *(_fill(w, names) for w in rest[1:])], cur)

    for argv, _env, _rest, where in walk_dirs(commands, start, move=move):
        _record_names(argv, where, names)
        yield argv, where, names


def _targets(line, start, names, depth=0):
    """`(targets, end)`: each path LINE removes with the folders it names, and where LINE ends."""
    targets, end = [], start
    for printed, name in PRINTS_FOLDER:
        line = printed.sub(name, line)
    for argv, where, known in _steps(line, start, dict(names)):
        end = where
        if env_value(strip_env(argv)[0], OVERRIDE) == "1":
            continue
        paths, base = _removed(argv, where)
        targets += [(path, _expand(path, base, known)) for path in paths]
        for text in nested_shell_commands(argv) if depth < MAX_NESTED else []:
            targets += _targets(text, where, known, depth + 1)[0]
    return targets, end


def _holds(folder, inner):
    """True when INNER is FOLDER or inside it."""
    return inner == folder or inner.startswith(folder.rstrip(os.sep) + os.sep)


def offending_target(command, cwd, start=""):
    """`(path, folder, started)`: the removal in COMMAND that takes away the folder
    the session started in (START) or works in (CWD), or None."""
    inner = os.path.realpath(cwd)
    targets, end = _targets(command, cwd, {"HOME": os.path.expanduser("~")})
    if start and os.path.isdir(start):
        home = os.path.realpath(start)
        for path, folders in targets:
            if any(_holds(f, home) for f in folders):
                return path, start, True
    if end is None:  # a `cd` this cannot follow: take it that the session leaves
        return None
    end = os.path.realpath(end) if os.path.isdir(end) else inner
    return next(((path, cwd, False) for path, folders in targets
                 if any(_holds(f, inner) and _holds(f, end) for f in folders)), None)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        print(f"no-remove-working-folder: unreadable hook input ({exc})", file=sys.stderr)
        return 0
    if (walk_dirs is None or not isinstance(payload, dict)
            or not is_shell_tool(payload.get("tool_name"))):
        return 0
    command, cwd = shell_command(payload.get("tool_input")), payload_dir(payload)
    if not re.search(r"\b(?:rm|rmdir|mv|worktree)\b", command) or not os.path.isdir(cwd):
        return 0
    try:
        found = offending_target(command, cwd, os.environ.get("CLAUDE_PROJECT_DIR", ""))
    except Exception as exc:  # fail open on parse trouble, saying so
        print(f"no-remove-working-folder: could not read the command ({exc})", file=sys.stderr)
        return 0
    if found:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": _deny_text(*found),
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
