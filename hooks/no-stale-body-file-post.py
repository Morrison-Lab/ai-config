#!/usr/bin/env python3
"""PreToolUse and PostToolUse (Bash): deny a post whose body file still holds the last post's text.

ai-config#7208: an agent wrote a post's text to a scratch file and posted it in the
same step. The file already existed and had not been read since the last context
compaction, so the Write tool refused, and the `gh api ... -F body=@<file>` call beside
it posted what the file held before. It happened twice in one session on 2026-12-23
(an lds issue and an lds PR comment each went out with an earlier post's text).

PreToolUse denies a Bash call that posts from a body file when that file, read now,
holds exactly the text that the last post from the same path in this session sent.
A refused Write leaves the old text in place, so the repeat is the signal; a file
rewritten with new text passes. The body flags read are `gh` `-F`/`--field` with
`body=@<file>`, `--body-file <file>`, `-F <file>` on `gh pr|issue|release` create and
edit, `gh api --input <file>`, and `git commit -F|--file <file>`.
PostToolUse records each body file's hash after the call has run, so a call that
another hook denied, which never ran, records nothing (as ai-config#6648 does for
no-tight-github-polling).

A deny, not a warning (#4741): the writer instruction (a fresh file name per post,
and the post in the step after the Write) was already recorded in the CSCI 201
project's notes and still read past. `ALLOW_REPEAT_POST_BODY=1` overrides a
deliberate repost; `AI_CONFIG_NO_STALE_BODY_GUARD=1` disables. Writer and reviewer
layers: shared/coding/heredoc-backslash-collapse.md and
.claude/agents/adversarial-reviewer.md. Fails open, reporting on stderr.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

_LIB = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "scripts", "lib")
sys.path.insert(0, _LIB)
try:
    from shellcmd import simple_commands
except ImportError as exc:
    print(f"no-stale-body-file-post: cannot load scripts/lib/shellcmd.py ({exc}); "
          "not gating", file=sys.stderr)
    simple_commands = None

NAME = "no-stale-body-file-post"
OVERRIDE = "ALLOW_REPEAT_POST_BODY=1"
KEYWORDS = {"!", "{", "}", "if", "then", "elif", "else", "fi", "do", "done", "time"}
WRAPPERS = {"env", "command", "nohup", "exec", "builtin", "timeout", "nice"}
GH_VALUE_FLAGS = {"-R", "--repo", "--hostname"}
GH_FILE_SUBS = {"pr", "issue", "release"}  # whose `-F` is a body file
ASSIGNMENT = re.compile(r"\A[A-Za-z_][A-Za-z0-9_]*=")
WRAPPER_ARG = re.compile(r"\A(?:-.*|[\d.]+[smhd]?)\Z")


def _peel(argv):
    """`(assignments, argv from the program on)`, keywords and wrappers dropped."""
    rest, env = list(argv), []
    while rest:
        tok = rest[0]
        if ASSIGNMENT.match(tok):
            env.append(tok)
        elif os.path.basename(tok) in WRAPPERS:
            rest = rest[1:]
            while rest and (WRAPPER_ARG.match(rest[0]) or ASSIGNMENT.match(rest[0])):
                rest = rest[1:]
            continue
        elif tok not in KEYWORDS:
            break
        rest = rest[1:]
    return env, rest


def _value(args, i, names):
    """The value of a flag at args[i] in any of `names` (`--f v`, `--f=v`, `-fv`), else None."""
    arg = args[i]
    for name in names:
        if arg == name:
            return args[i + 1] if i + 1 < len(args) else None
        if name.startswith("--") and arg.startswith(name + "="):
            return arg[len(name) + 1:]
        if not name.startswith("--") and arg.startswith(name) and len(arg) > len(name):
            return arg[len(name):]
    return None


def body_files(rest):
    """The body-file paths one peeled argv posts from, in order."""
    if not rest:
        return []
    prog, args, out = os.path.basename(rest[0]), rest[1:], []
    if prog == "git":
        while args and args[0].startswith("-"):  # `git -C dir`, `git -c k=v`
            args = args[2:] if args[0] in ("-C", "-c") else args[1:]
        if args[:1] != ["commit"]:
            return []
        for i in range(1, len(args)):
            val = _value(args, i, ["--file", "-F"])
            if val is not None:
                out.append(val)
        return out
    if prog != "gh":
        return []
    while args and args[0].startswith("-"):
        args = args[2:] if args[0] in GH_VALUE_FLAGS else args[1:]
    sub = args[0] if args else ""
    for i in range(len(args)):
        field = _value(args, i, ["--field", "-F"])  # `-f` sends `@...` as literal text
        if field is not None and field.startswith("body=@"):
            out.append(field[len("body=@"):])
            continue
        val = _value(args, i, ["--body-file", "--input"])
        if val is not None:
            out.append(val)
            continue
        if sub in GH_FILE_SUBS:
            val = _value(args, i, ["-F"])
            if val is not None and not val.startswith("body=") and "=" not in val:
                out.append(val)
    return [p for p in out if p and p != "-"]


def posts(command):
    """`(override, [paths])` for every body file a Bash command posts from."""
    paths, override = [], False
    for argv in simple_commands(command) or []:
        env, rest = _peel(argv)
        override = override or OVERRIDE in env
        paths.extend(body_files(rest))
    return override, paths


def _digest(path):
    """The sha256 of a file's bytes, or None when it cannot be read."""
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None


FAILURE = re.compile(r"HTTP [45]\d\d|^(?:error|fatal|gh: )", re.I | re.M)


def failed(resp):
    """Whether a Bash tool response shows the post did not go out.

    A post that failed (an HTTP error, a refused commit) records nothing, so a
    retry of the same text is not denied. The response carries no exit status in
    every client version, so this reads the fields that are there."""
    if not isinstance(resp, dict):
        return False
    if resp.get("interrupted") is True:
        return True
    for key in ("exit_code", "exitCode", "returnCode"):
        if isinstance(resp.get(key), int) and resp[key] != 0:
            return True
    return bool(FAILURE.search(str(resp.get("stderr") or "")))


def _log_path(session):
    key = hashlib.sha256(session.encode()).hexdigest()[:16]
    return os.path.join(tempfile.gettempdir(), f".claude-post-bodies-{key}.json")


def _load(session):
    try:
        with open(_log_path(session), encoding="utf-8") as fh:
            log = json.load(fh)
    except (FileNotFoundError, ValueError):
        log = {}
    return log if isinstance(log, dict) else {}


def _resolve(path, cwd):
    return os.path.abspath(os.path.join(cwd or os.getcwd(), os.path.expanduser(path)))


def stale(session, paths, cwd):
    """The first path whose text matches the last post from it in this session, else None."""
    log = _load(session)
    for path in paths:
        full = _resolve(path, cwd)
        digest = _digest(full)
        if digest is not None and log.get(full) == digest:
            return path
    return None


def record(session, paths, cwd):
    log = _load(session)
    for path in paths:
        full = _resolve(path, cwd)
        digest = _digest(full)
        if digest is not None:
            log[full] = digest
    target = _log_path(session)
    tmp = f"{target}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(log, fh)
    os.replace(tmp, target)


def main() -> int:
    if simple_commands is None or os.environ.get("AI_CONFIG_NO_STALE_BODY_GUARD") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
        command = (payload.get("tool_input") or {}).get("command")
        if payload.get("tool_name") != "Bash" or not isinstance(command, str):
            return 0
        session = str(payload.get("session_id") or "no-session")
        cwd = payload.get("cwd")
        override, paths = posts(command)
        if not paths:
            return 0
        if payload.get("hook_event_name") == "PostToolUse":
            if not failed(payload.get("tool_response")):
                record(session, paths, cwd)
            return 0
        hit = None if override else stale(session, paths, cwd)
    except Exception as exc:  # fail open, but say so
        print(f"{NAME}: {type(exc).__name__}: {exc}; not gating", file=sys.stderr)
        return 0
    if not hit:
        return 0
    reason = (
        f"[hook: {NAME}] Denied: `{hit}` holds exactly the text that the last post from it "
        "sent in this session, so this call would post that text again. A Write that was "
        "refused (\"File has not been read yet\") leaves the old text in place, and a post sent "
        "beside it publishes the old text (ai-config#7208, twice on 2026-12-23). Give each "
        "post's body a new file name, and post it in the step after the Write succeeds. "
        "The file is read before this command runs, so a command that rewrites it and posts "
        "it in the same step is denied too: write it in one step and post in the next. If "
        f"reposting the same text is intended, prefix `{OVERRIDE}` and say why. See "
        "shared/coding/heredoc-backslash-collapse.md.")
    out = {"hookEventName": "PreToolUse", "permissionDecision": "deny",
           "permissionDecisionReason": reason}
    print(json.dumps({"hookSpecificOutput": out}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
