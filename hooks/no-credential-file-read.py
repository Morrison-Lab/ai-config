#!/usr/bin/env python3
"""PreToolUse guard: refuse printing a credential file into the transcript.

On 2026-10-27 a session ran `cat` on `~/.config/canvas/token` through a `sed`
redaction that matched nothing, and the bare token landed in the transcript
(ai-config#4780). The read is the leak, so this denies rather than warns.
It fires on the Read tool, and on a Bash simple command whose program is a
reader (`cat`, `sed`, `base64`, ...) naming a credential path. A reader inside
`$(...)` is allowed, since its output feeds another program, unless the
enclosing command is `echo` or `printf`. The text of `bash -c`, `eval` and
`env -S`, a reader named after `xargs`, a `cp` to /dev/stdout, and a relative
path after `cd` are read too (ai-config#5443). Writing to such a file, and a
`grep` that prints no line (`-q`, `-c`, `-l`), are allowed. Fails open on stderr.
Override, in Bash only: ALLOW_CREDENTIAL_READ=1.
Layers: "Credential files printed".

Not covered: this stops an accidental print, not a determined one, so a wrapper
missing from WRAPPERS is not a gap to chase one at a time. Code given
to `python3 -c` or `perl -e` is not read, because a script that opens a token
to use it looks the same as one that prints it, and `xargs` does not see the
paths it reads from a pipe. A heredoc fed to `bash` is not read either.
ai-config#7644 lists the forms left out, and says when to add one.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import sys

try:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
        os.path.realpath(__file__))), "scripts", "lib"))
    from shellcmd import (COMMAND_WRAPPERS, SHELL_KEYWORDS, is_operator_token,
                          nested_shell_commands, resolve_cd_target, shell_tokens)
except Exception as _exc:  # broken install: degrade, never block
    print(f"no-credential-file-read: no shellcmd ({_exc})", file=sys.stderr)
    shell_tokens = None
    COMMAND_WRAPPERS = SHELL_KEYWORDS = frozenset()

OVERRIDE = "ALLOW_CREDENTIAL_READ=1"
READERS = {
    "cat", "head", "tail", "less", "more", "sed", "awk", "grep", "egrep",
    "fgrep", "rg", "bat", "nl", "xxd", "od", "hexdump", "strings", "base64",
    "tac", "cut", "sort", "uniq", "diff", "jq", "yq", "type", "Get-Content",
    "paste", "column", "fold",
}
TERMINALS = {"/dev/stdout", "/dev/stderr", "/dev/tty"}  # `cp x /dev/stdout` prints x

HOME_PATTERNS = (
    ".netrc", "_netrc", ".git-credentials", ".pgpass", ".npmrc", ".pypirc",
    ".aws/credentials", ".docker/config.json", ".kube/config",
    ".config/gh/hosts.yml", ".config/canvas/*", ".ssh/id_*",
    ".env", ".claude/.credentials.json", ".config/gcloud/legacy_credentials/*",
)
# A ~/.config file named for a secret word between separators, not inside
# a longer word (`api_token.json`, not `tokenize.lua`).
CONFIG_SECRET_NAME = re.compile(
    r"^(?:.*[._-])?(?:token|tokens|secret|secrets|credentials?)(?:[._-].*)?$",
    re.IGNORECASE)
CODE_SUFFIXES = (".py", ".lua", ".js", ".ts", ".sh", ".md", ".vim", ".el")
# Programs that print their arguments, so `echo $(cat token)` still prints.
PRINTERS = {"echo", "printf", "print"}
CHANGES_DIR = {"cd", "pushd", "popd"}
# Every program this guard acts on, so that each one is found behind a wrapper.
KNOWN = READERS | PRINTERS | CHANGES_DIR | {"cp", "eval"}
WRAPPERS = COMMAND_WRAPPERS | {"xargs", "setsid", "flock", "watch"}
ARG_WINDOW = 16  # how far past a wrapper to look: room for two, `xargs -P 4 -n 1 -I {} timeout -k 5 10 cat`
SUBSTITUTION = re.compile(r"\$\(([^()]*)\)")
GREPS = {"grep", "egrep", "fgrep", "rg"}
PATTERN_FIRST = GREPS | {"sed", "awk"}
# `-q`, `-c` or `-l`, alone or clustered; `-e` and `-f` would take the rest as a value.
NO_LINES = re.compile(r"-(?![A-Za-z]*[ef])[A-Za-z]*[qcl][A-Za-z]*|--(?:quiet|silent|count|files-with-matches)")
VALUE_OPTS = {"-e", "-f", "-m", "-A", "-B", "-C", "-g"}  # options taking a value


def is_credential_path(raw, cwd):
    """True when `raw` names a credential file under the home directory."""
    if not raw or raw.startswith("-"):
        return False
    path = re.sub(r"^\$\{?HOME\}?(?=/|$)", "~", raw)
    path = re.sub(r"^\$\{?XDG_CONFIG_HOME\}?(?=/|$)", "~/.config", path)
    path = os.path.expanduser(path)
    if not os.path.isabs(path):
        path = os.path.join(cwd, path)
    path = os.path.normpath(path)
    home = os.path.expanduser("~")
    if not path.startswith(home + os.sep):
        return False
    rel = path[len(home) + 1:].replace(os.sep, "/")
    if rel.endswith(".pub"):
        return False
    if any(fnmatch.fnmatchcase(rel, pat) for pat in HOME_PATTERNS):
        return True
    name = rel.rsplit("/", 1)[-1]
    return (rel.startswith(".config/") and not name.endswith(CODE_SUFFIXES)
            and bool(CONFIG_SECRET_NAME.match(name)))


def _printed_commands(tokens, cwd):
    """Yield (argv, frame) for each argv outside `$( ... )` or inside one under a printer.

    A frame is one subshell. Its "cwd" starts as its parent's, and the caller
    moves it on a `cd`, so a `cd` in a subshell ends with that subshell.
    """
    frames = [{"argv": [], "printed": True, "cwd": cwd}]
    prev = None
    for tok in tokens:
        if not is_operator_token(tok) and tok != "(<":
            frames[-1]["argv"].append(tok)
            prev = tok
            continue
        for ch in tok:
            top = frames[-1]
            if ch in "<>":  # `(<`, as in `$(<file)`: a redirection starts the command
                top["argv"].append(ch)
                continue
            if ch == "(" and prev and prev.endswith("$"):
                outer = _program(top["argv"])[0]
                frames.append({"argv": [], "printed": top["printed"]
                               and outer in PRINTERS, "cwd": top["cwd"]})
                continue
            if top["argv"] and top["printed"]:
                yield top["argv"], top
            top["argv"] = []
            if ch == "(":
                frames.append({"argv": [], "printed": top["printed"], "cwd": top["cwd"]})
            elif ch == ")" and len(frames) > 1:
                frames.pop()
            prev = ch
        prev = tok
    for frame in frames:
        if frame["argv"] and frame["printed"]:
            yield frame["argv"], frame


def _base(word):
    """The program a command word names, so that `/usr/bin/timeout` counts as `timeout`."""
    return word.rsplit("/", 1)[-1]


def _program(argv):
    """(program name, its arguments), skipping assignments, keywords (`do`) and wrappers (`timeout 5`)."""
    i, wrapped = 0, False
    while i < len(argv) and (_base(argv[i]) in WRAPPERS | SHELL_KEYWORDS or (
            "=" in argv[i] and argv[i].split("=", 1)[0].isidentifier())):
        wrapped = wrapped or _base(argv[i]) in WRAPPERS
        i += 1
    if i >= len(argv):
        return None, []
    if wrapped:  # a wrapper's own arguments come before the program
        i += next((k for k, a in enumerate(argv[i:i + ARG_WINDOW])
                   if _base(a) in KNOWN), 0)
    return _base(argv[i]), argv[i + 1:]


def _nested_scripts(name, argv, args):
    """The texts `argv` runs as commands: `bash -c`, `env -S`, `eval`, and `xargs bash -c`."""
    if name == "eval":
        return [" ".join(args)]
    # shellcmd looks a shorter way past fewer wrappers, so try each start here.
    wrapped = any(_base(a) in WRAPPERS for a in argv[:ARG_WINDOW])
    starts = range(min(len(argv), ARG_WINDOW)) if wrapped else [0]
    return [text for k in starts for text in nested_shell_commands(argv[k:])]


def _split_redirections(argv):
    """(the command's words, the files it reads with `<`); a redirection may stand anywhere."""
    words, sources, i = [], [], 0
    while i < len(argv):
        if not set(argv[i]) & set("<>") or set(argv[i]) - set("<>&|"):
            words.append(argv[i])
            i += 1
            continue
        if words and words[-1].isdigit():  # the descriptor of `2>`
            words.pop()
        if argv[i] in ("<", "<>"):
            sources += argv[i + 1:i + 2]
        i += 2
    return words, sources


def _prints_no_line(name, args):
    """True for a search told to print no matching line."""
    return name in GREPS and any(NO_LINES.fullmatch(a) for a in args)


def offending_bash_path(command, cwd):
    """The credential path a reader in `command` would print, or None."""
    command = re.sub(r"`([^`]*)`", r"$(\1)", command)  # backticks as $( )
    tokens = shell_tokens(command) if shell_tokens else None
    start = cwd
    for argv, frame in _printed_commands(tokens or [], start):
        cwd = frame["cwd"]
        argv, sources = _split_redirections(argv)
        name, args = _program(argv)
        if name in CHANGES_DIR:
            # A target this cannot resolve (`$X`, `popd`) counts as the starting directory.
            frame["cwd"] = resolve_cd_target([name, *args], cwd) or start
            continue
        if OVERRIDE in argv[:len(argv) - len(args)]:
            continue
        for script in _nested_scripts(name, argv, args):
            hit = offending_bash_path(script, cwd)
            if hit:
                return hit
        if _prints_no_line(name, args):
            continue
        if name in PATTERN_FIRST:  # drop option values and the search pattern
            vals = {k + 1 for k, a in enumerate(args) if a in VALUE_OPTS}
            keep = [a for k, a in enumerate(args) if k not in vals]
            pos = [k for k, a in enumerate(keep) if not a.startswith("-")]
            args = keep[:pos[0]] + keep[pos[0] + 1:] if pos and not {
                "-e", "-f"} & set(args) else keep
        if name in PRINTERS:  # a quoted "$(cat token)" stays one token
            for inner in SUBSTITUTION.findall(" ".join(args)):
                hit = offending_bash_path(inner, cwd)
                if hit:
                    return hit
        if argv and name not in READERS and not (name == "cp" and args and args[-1] in TERMINALS):
            continue
        for arg in [*args, *sources]:
            if is_credential_path(arg, cwd):
                return arg
    return None


def evaluate(payload):
    """Deny reason for `payload`, or None."""
    tool = payload.get("tool_name")
    inp = payload.get("tool_input")
    if not isinstance(inp, dict): return None  # noqa: E701
    cwd = str(payload.get("cwd") or os.getcwd())
    if tool == "Read":
        path = inp.get("file_path") or ""
        hit = path if is_credential_path(path, cwd) else None
    elif tool in ("Bash", "bash", "run_command", "execute_command", "shell"):
        command = inp.get("command") or inp.get("CommandLine") or ""
        hit = offending_bash_path(command, cwd)
    else:
        return None
    return hit and (
        f"Refused: this would print the credential file `{hit}` into the "
        "transcript (ai-config#4780: a Canvas token leaked this way).\n\n"
        "Pass it to the program that needs it, as in `curl -H \"Authorization:"
        " Bearer $(cat <path>)\" ...`, or check it with `test -s <path>`.\n"
        f"For a read the user approved, run it in Bash prefixed `{OVERRIDE}`.")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"no-credential-file-read: unreadable input ({exc})",
              file=sys.stderr)
        return 0
    if not isinstance(payload, dict):
        return 0
    try:
        reason = evaluate(payload)
    except Exception as exc:  # fail open on parse trouble, saying so
        print(f"no-credential-file-read: could not check call ({exc})",
              file=sys.stderr)
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
