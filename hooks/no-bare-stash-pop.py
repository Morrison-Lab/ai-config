#!/usr/bin/env python3
"""PreToolUse guard: a bare `git stash pop` or `apply` in a repository with
more than one worktree, and a `git stash` that would save nothing.

A no-op `git stash push` prints "No local changes to save" and exits 0, so a
"stash, compare, restore" check runs the committed code twice and reports the
two versions as identical (ai-config#936). Denies `git stash`, `stash push`
and `stash save` when `git status` shows nothing they would save, judged only
when every earlier command on the line is read-only, so an edit earlier on the
same line passes. `ALLOW_NOOP_STASH=1` clears it.

`refs/stash` is shared by every worktree, so a bare pop takes `stash@{0}`,
whoever pushed it (ai-config#1907, #3584); a clean foreign pop drops the entry
and exits 0. Denies `git stash pop|apply` with no argument but options and
redirections, run (after `cd`/`pushd`/`popd`, `git -C`, and inside `sh -c`)
in a repository with more than one live worktree. `-h`/`--help` and a named
entry, even `stash@{0}`, pass. `ALLOW_BARE_STASH_POP=1` clears it. Fails open
when shellcmd cannot load, the line does not parse, `--git-dir`,
`--work-tree` or `GIT_DIR` redirect the repository, or `git worktree list`
fails. Rule: [`shared-git-state`](../shared/workflow/shared-git-state.md).
"""

import json
import os
import re
import subprocess
import sys

_HERE = os.path.dirname(os.path.realpath(__file__))
try:
    _LIB = os.path.join(os.path.dirname(_HERE), "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from shellcmd import (simple_commands_with_scope, strip_env, walk_dirs,
                          git_subcommand, env_value, nested_shell_commands,
                          GIT_VALUE_OPTS)
except Exception as _exc:  # broken install: degrade, never block
    print(f"no-bare-stash-pop: shellcmd did not load ({_exc})", file=sys.stderr)
    simple_commands_with_scope = None

SHELL_TOOLS = {"Bash", "bash", "run_command", "execute_command", "terminal", "shell"}
OVERRIDE = "ALLOW_BARE_STASH_POP"
TAKERS = frozenset({"pop", "apply"})
NOOP_OVERRIDE = "ALLOW_NOOP_STASH"
# Commands that cannot change what a later stash on the same line would save.
INERT_COMMANDS = frozenset({"cd", "pushd", "popd", "echo", "pwd", "true"})
INERT_GIT = frozenset({"status", "diff", "log", "show", "rev-parse"})
# Characters the shell expands after this hook has read the line.
EXPANDED = frozenset("$`*?[{~")

NOOP_DENY = (
    "Refused: `{segment}` would save nothing, because git finds no change it "
    "would take. It usually exits 0 anyway, so a comparison that follows runs "
    "the committed code and reports no difference (ai-config#936). To run "
    "another revision, use `git worktree add --detach /tmp/wt <ref>` or "
    "`git show <ref>:<path>`. Override: ALLOW_NOOP_STASH=1. Rule: "
    "memories/git-stash.md.")
# A redirection token: group 1 is its target when attached (`>f`, `2>&1`).
REDIR = re.compile(r"^(?:\d+|&)?(?:>>|>&|<&|<<<|<<|>|<)(.*)$")

DENY = (
    "Refused: `{segment}` names no stash entry, and this repository has "
    "{count} worktrees sharing one stash stack, so the top entry may be "
    "another session's (ai-config#1907). Apply by the SHA you recorded after "
    "`git stash push -u -m \"<tag>\"`, or use `git worktree add --detach` or "
    "`git show <ref>:<path>` for a baseline. Override: ALLOW_BARE_STASH_POP=1."
    " Rule: shared/workflow/shared-git-state.md.")


def _git_dir_opt(argv):
    """`(dirs, ok)`: the command's `git -C` values in order, and False when
    `--git-dir` or `--work-tree` redirect the repository."""
    _env, rest = strip_env(argv)
    dirs, i = [], 1
    while i < len(rest) and rest[i].startswith("-"):
        opt = rest[i]
        if opt.split("=")[0] in ("--git-dir", "--work-tree"):
            return dirs, False
        if opt == "-C" and i + 1 < len(rest):
            dirs.append(rest[i + 1])
        i += 2 if opt in GIT_VALUE_OPTS else 1
    return dirs, True


def _without_redirections(args):
    """`args` minus redirections, which shlex leaves in argv."""
    kept, i = [], 0
    while i < len(args):
        arg, nxt = args[i], args[i + 1] if i + 1 < len(args) else ""
        redir = REDIR.match(arg)
        if arg.isdigit() and REDIR.match(nxt):
            i += 1
        elif redir:
            i += 1 if redir.group(1) else 2
        else:
            kept.append(arg)
            i += 1
    return kept


def stash_save(argv):
    """`(untracked, ignored, staged, paths)` when `argv` is a `git stash` that
    saves, else None. None too when the line cannot be judged."""
    sub, rest, _env = git_subcommand(argv) or (None, [], None)
    if sub != "stash":
        return None
    args = _without_redirections(rest)
    verb = "push"
    if args and not args[0].startswith("-"):
        verb, args = args[0], args[1:]
    if verb not in ("push", "save"):
        return None
    untracked = ignored = staged = False
    paths, i = [], 0
    while i < len(args):
        arg = args[i]
        i += 1
        if arg == "--":
            paths += args[i:]
            break
        if arg in ("-h", "--help") or arg.startswith("--pathspec-from-file"):
            return None
        if arg.startswith("--"):
            untracked |= arg == "--include-untracked"
            ignored |= arg == "--all"
            staged |= arg == "--staged"
            i += 1 if arg == "--message" else 0
        elif arg.startswith("-") and len(arg) > 1:
            for n, flag in enumerate(arg[1:], 1):
                if flag == "h":
                    return None
                if flag == "m":  # the rest of the cluster, or the next word
                    i += 1 if n == len(arg) - 1 else 0
                    break
                untracked |= flag == "u"
                ignored |= flag == "a"
                staged |= flag == "S"
        else:
            paths.append(arg)
    if verb == "save":  # its words are the message, not pathspecs
        paths = []
    if any(EXPANDED & set(p) for p in paths):
        return None
    return untracked, ignored, staged, paths


def saves_nothing(directory, untracked, ignored, staged, paths):
    """True when git reports nothing this stash would save."""
    if staged:
        cmd = ["diff", "--cached", "--name-only"]
    else:
        mode = "normal" if untracked or ignored else "no"
        cmd = ["status", "--porcelain", f"--untracked-files={mode}"]
        if ignored:
            cmd.append("--ignored")
    try:
        proc = subprocess.run(
            ["git", "--no-optional-locks", "-C", directory, *cmd, "--", *paths],
            capture_output=True, text=True, timeout=8, encoding="utf-8")
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0 and not proc.stdout.strip()


def inert(argv):
    """True when `argv` cannot give a later stash something to save. A word
    the shell expands can run a command, and `--output` writes a file."""
    _env, rest = strip_env(argv)
    if not rest:
        return False
    if any(REDIR.match(a) or "$" in a or "`" in a or a.startswith("--output")
           for a in rest[1:]):
        return False
    if os.path.basename(rest[0]) == "git":
        sub, args, _e = git_subcommand(argv) or (None, [], None)
        return sub in INERT_GIT or (sub == "stash" and args[:1] == ["list"])
    return rest[0] in INERT_COMMANDS


def bare_take(argv):
    """True when `argv` is `git stash pop|apply` naming no entry. shlex leaves
    redirections in argv (`2`, `>&`, `1`, or whole `2>/dev/null`): skip them.
    shlex drops spacing, so `pop 0 > f` reads `0` as an fd and is denied."""
    sub, rest, _env = git_subcommand(argv) or (None, [], None)
    if sub != "stash" or not rest or rest[0] not in TAKERS:
        return False
    args, i = rest[1:], 0
    while i < len(args):
        arg, nxt = args[i], args[i + 1] if i + 1 < len(args) else ""
        redir = REDIR.match(arg)
        if arg.isdigit() and REDIR.match(nxt):
            i += 1
        elif redir:
            i += 1 if redir.group(1) else 2
        elif arg in ("-h", "--help") or not arg.startswith("-"):
            return False
        else:
            i += 1
    return True


def worktree_count(directory):
    """Live worktrees of the repository at `directory`, or None when unknown.
    An entry git marks `prunable` (its directory is gone) is not counted."""
    try:
        proc = subprocess.run(
            ["git", "-C", directory, "worktree", "list", "--porcelain"],
            capture_output=True, text=True, timeout=8, encoding="utf-8")
    except (OSError, subprocess.SubprocessError):
        return None
    blocks = proc.stdout.strip().split("\n\n") if proc.returncode == 0 else None
    return None if blocks is None else sum(
        1 for b in blocks if b.startswith("worktree ") and "\nprunable" not in b)


def evaluate(command, cwd, environ=None, depth=0, fresh=True):
    """The deny reason, or None. A nested `sh -c` line (three levels deep at
    most) is checked from the directory its shell starts in, and inherits an
    override or redirect prefixed to it; `eval`, `xargs`, `$VAR` git are not."""
    environ = os.environ if environ is None else environ
    if simple_commands_with_scope is None:
        return None
    takes_on = environ.get(OVERRIDE) != "1"
    saves_on = environ.get(NOOP_OVERRIDE) != "1"
    unchanged = fresh  # nothing earlier on the line could have edited
    for argv, env, _rest, cur in walk_dirs(
            simple_commands_with_scope(command) or [], cwd):
        judge_save, unchanged = unchanged, unchanged and inert(argv)
        if cur is None or any(
                env_value(env, v) is not None for v in ("GIT_DIR", "GIT_WORK_TREE")):
            continue
        take_on = takes_on and env_value(env, OVERRIDE) != "1"
        inner_env = dict(environ)
        if not take_on:
            inner_env[OVERRIDE] = "1"
        if env_value(env, NOOP_OVERRIDE) == "1":
            inner_env[NOOP_OVERRIDE] = "1"
        for inner in nested_shell_commands(argv) if depth < 3 else []:
            reason = evaluate(inner, cur, inner_env, depth + 1, judge_save)
            if reason:
                return reason
        save = None
        # `<(...)` splits the command at `)`, losing the stash's real words.
        whole = "<(" not in command and ">(" not in command
        if judge_save and whole and saves_on and env_value(env, NOOP_OVERRIDE) != "1":
            save = stash_save(argv)
        take = take_on and bare_take(argv)
        if save is None and not take:
            continue
        dirs, ok = _git_dir_opt(argv)
        if not ok:
            continue
        for d in dirs:
            cur = os.path.normpath(os.path.join(cur, os.path.expanduser(d)))
        if save is not None and saves_nothing(cur, *save):
            return NOOP_DENY.format(segment=" ".join(argv))
        count = worktree_count(cur) if take else None
        if count is not None and count > 1:
            return DENY.format(segment=" ".join(argv), count=count)
    return None


def main():
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict) or payload.get("tool_name") not in SHELL_TOOLS:
        return 0
    inp = payload.get("tool_input")
    command = inp.get("command") if isinstance(inp, dict) else None
    cwd = payload.get("cwd")
    if not isinstance(cwd, str) or not os.path.isabs(cwd):
        cwd = os.getcwd()
    try:
        reason = evaluate(command, cwd) if isinstance(command, str) else None
    except Exception as exc:  # fail open
        print(f"no-bare-stash-pop: could not evaluate ({exc})", file=sys.stderr)
        return 0
    if not reason:
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
