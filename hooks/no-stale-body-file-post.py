#!/usr/bin/env python3
"""PreToolUse (Bash, Write, Edit): deny a post whose body file still holds old text.

ai-config#7208: an agent wrote a post's text to a scratch file and posted it in the
same step. The file already existed and had not been read since the last context
compaction, so the Write tool refused, and the `gh api ... -F body=@<file>` call beside
it posted what the file held before. It happened twice in one session on 2026-12-23
(an lds issue and an lds PR comment each went out with an earlier post's text).

Two signals deny. The first (ai-config#7099) also covers a file that was never posted:
a PreToolUse hook runs even for a Write the tool then refuses (measured 2026-12-24),
so on Write, Edit and MultiEdit this hook records the file's stamp (inode, size,
modification time) from before the call, and a post from that file is denied while the
stamp is unchanged. That Write was refused, or its result has not come back.
The stamp is compared with itself, never with a clock, since a filesystem that rounds
modification times would make a finished write look older than its own call. `ALLOW_POST_BEFORE_WRITE=1` overrides.

The second denies a Bash call that posts from a body file when that file, read now,
holds exactly the text that the last post from the same path in this session sent.
A refused Write leaves the old text in place, so the repeat is the signal; a file
rewritten with new text passes. The body flags read are `gh` `-F`/`--field` with
`body=@<file>`, `--body-file <file>`, `-F <file>` on `gh pr|issue|release` create and
edit, `gh api --input <file>`, and `git commit -F|--file <file>`.
The hook records each body file's hash when it lets a post through. It has no
PostToolUse half, because hooks.json is at its entry budget (360,
scripts/check-hook-budget.py), so a post that then failed, or that another hook
denied, is recorded too: its retry with the same unchanged file is denied, and
takes the override.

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
UNWRITTEN_OVERRIDE = "ALLOW_POST_BEFORE_WRITE=1"
WRITE_TOOLS = {"Write", "Edit", "MultiEdit"}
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
    """`(overrides present, [paths])` for every body file a Bash command posts from."""
    paths, overrides = [], set()
    for argv in simple_commands(command) or []:
        env, rest = _peel(argv)
        overrides |= {OVERRIDE, UNWRITTEN_OVERRIDE} & set(env)
        paths.extend(body_files(rest))
    return overrides, paths


def _digest(path):
    """The sha256 of a file's bytes, or None when it cannot be read."""
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None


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


def _sent_path(session, full):
    """Where a file's stamp from before its last Write or Edit is kept, one file each,
    so parallel writes don't overwrite one another's record."""
    key = hashlib.sha256(f"{session}\n{os.path.realpath(full)}".encode()).hexdigest()[:32]
    return os.path.join(tempfile.gettempdir(), f".claude-body-write-{key}")


def _stamp(full):
    """What changes when a file is written; empty when there is no file."""
    try:
        st = os.stat(full)
    except FileNotFoundError:
        return ""
    return f"{st.st_ino} {st.st_size} {st.st_mtime_ns}"


def record_write(session, path, cwd):
    full = _resolve(path, cwd)
    with open(_sent_path(session, full), "w", encoding="utf-8") as fh:
        fh.write(_stamp(full))


def unwritten(session, paths, cwd):
    """The first path whose last Write or Edit has not changed the file, else None."""
    for path in paths:
        full = _resolve(path, cwd)
        try:
            with open(_sent_path(session, full), encoding="utf-8") as fh:
                before = fh.read()
        except FileNotFoundError:
            continue  # no write recorded
        if before and _stamp(full) == before:
            return path
    return None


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


# The deny texts live in hooks/messages/ (shared/coding/prose-in-files.md).
MESSAGES = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages")
REASON_FALLBACK = (f"[hook: {NAME}] Denied: `{{path}}` holds old text. Write the body to a "
                   "new file, or prefix `{override}` (ai-config#7208, #7099).")


def deny_text(override):
    """The deny text for one override's case; REASON_FALLBACK if it cannot be read."""
    name = NAME if override == OVERRIDE else f"{NAME}-unwritten"
    path = os.path.join(MESSAGES, f"{name}.md")
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError as exc:
        print(f"{NAME}: cannot read {path} ({exc}); using the short message", file=sys.stderr)
        return REASON_FALLBACK


def find_stale(session, paths, cwd, overrides):
    """`(path, override that lifts it)` for the first stale body file, else `(None, None)`."""
    for check, override in ((unwritten, UNWRITTEN_OVERRIDE), (stale, OVERRIDE)):
        hit = None if override in overrides else check(session, paths, cwd)
        if hit:
            return hit, override
    return None, None


def main() -> int:
    if simple_commands is None or os.environ.get("AI_CONFIG_NO_STALE_BODY_GUARD") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
        tool_input = payload.get("tool_input") or {}
        session = str(payload.get("session_id") or "no-session")
        cwd = payload.get("cwd")
        if payload.get("tool_name") in WRITE_TOOLS:
            if isinstance(tool_input.get("file_path"), str):
                record_write(session, tool_input["file_path"], cwd)
            return 0
        command = tool_input.get("command")
        if payload.get("tool_name") != "Bash" or not isinstance(command, str):
            return 0
        overrides, paths = posts(command)
        if not paths:
            return 0
        hit, override = find_stale(session, paths, cwd, overrides)
        if not hit:
            record(session, paths, cwd)
    except Exception as exc:  # fail open, but say so
        print(f"{NAME}: {type(exc).__name__}: {exc}; not gating", file=sys.stderr)
        return 0
    if not hit:
        return 0
    reason = deny_text(override).replace("{path}", hit).replace("{override}", override)
    out = {"hookEventName": "PreToolUse", "permissionDecision": "deny",
           "permissionDecisionReason": reason}
    print(json.dumps({"hookSpecificOutput": out}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
