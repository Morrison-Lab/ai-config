#!/usr/bin/env python3
"""PreToolUse: refuse a write to a project memory store file.

Ezra, 2026-11-03 23:47 UTC (lds thread): "cai: always save memories as tracked
files in repos". The rule already existed (memories/project-memory-store.md,
owner directive 2026-10-16; shared/workflow/encode-reusable-feedback.md), and
the Stop hook no-memory-only-learning.py only asked for a repo change AFTER the
write, and let "memory only: <reason>" through, so a session wrote the memory
anyway and explained it away. This hook stops the write itself.

The project memory store is a directory under a path containing
`/memory/team/` (hosted harness: `/tmp/claude/memory/team/<project>/`). Blocked:
any Write, Edit or MultiEdit whose file_path is inside it, except the
`MEMORY.md` index, which may still hold pointers to repo files.

A Bash command is held to the same rule (ai-config#5485: a script run as
`python3 split.py idx.txt <store>` wrote 14 files there and nothing objected).
Denied: a store path as the target of `>`, `>>`, `>|` or `&>`; as an argument
of `tee` or `sed -i`; as the destination of `cp`, `mv`, `install` or `rsync`;
and as an argument of a script interpreter, since what the script does with the
path cannot be seen. Reading with `cat`, `ls` or `grep`, removing with `rm`, and
moving a file out of the store all pass.

Limit: a store path inside a longer string is not read, so inline code
(`python3 -c "open('<store>/x','w')"`), a path built from a variable, and a
script that names the store in its own source all pass.

The reason names where the memory belongs, so the agent can act at once:
the project's primary repo (a dev-facing file such as
`.claude/project-memory.md`), `ai-config` for a global rule, or a repo's own
CLAUDE.md for a repo rule.

Fails OPEN and SILENT on any parse trouble.
"""
import json
import os
import re
import sys

try:
    _LIB = os.path.join(
        os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
        "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from shellcmd import command_program, simple_commands, without_redirections
except Exception as _exc:  # broken install; the edit tools are still covered
    print(f"block-project-memory-write: cannot load scripts/lib/shellcmd.py "
          f"({_exc}); Bash commands are not checked", file=sys.stderr)
    simple_commands = None

STORE_PATH = re.compile(r"/memory/team/", re.I)
INDEX_FILE = re.compile(r"(?:^|/)MEMORY\.md$")
EDIT_TOOLS = {"Write", "Edit", "MultiEdit"}

# One shell word that is a store path: the store itself or a file in it. A word
# holding a space, quote or parenthesis is code or prose, not a path.
STORE_WORD = re.compile(r"[^\s'\"()]*/memory/team(?:/[^\s'\"()]*)?", re.I)
WRITE_REDIRECT = re.compile(r"&?>{1,2}[|&]?")
COPY_PROGRAMS = {"cp", "mv", "install", "rsync"}
INTERPRETER = re.compile(
    r"(?:python[\d.]*|bash|sh|zsh|dash|node|deno|bun|Rscript|perl|ruby|julia)")
SED_IN_PLACE = re.compile(r"-[A-Za-z]*i|--in-place")
# `-t DIR`, `-tDIR` or `-rt DIR`: the destination comes first. rsync's `-t`
# keeps modification times, so rsync is not read this way.
TARGET_FLAG = re.compile(r"-[abdfilnprsuvxCDHLPRTZ]*t(.*)")
DURATION = re.compile(r"\d[\d.]*[smhd]?")

REASON = (
    "[hook: block-project-memory-write] `{path}` is in the project memory "
    "store, which is not version-controlled: it cannot be reviewed, other "
    "tools and hooks cannot read it, and concurrent writes are silently lost "
    "(memories/project-memory-store.md). Ezra, 2026-10-16 and 2026-11-03: "
    "always save memories as tracked files in repos.\n\n"
    "Write it where it belongs instead, and open the PR:\n"
    "  * the project's primary repo, in a dev-facing file such as "
    "`.claude/project-memory.md`, for a fact or decision true of that project;\n"
    "  * `ai-config` (a `shared/` fragment, `AGENTS.md`, `memories/` or a "
    "hook) for a global rule;\n"
    "  * a repository's own `CLAUDE.md` for a rule about that repo alone.\n"
    "The store may hold `MEMORY.md` pointers to those files, and nothing else.\n"
    "To read the store from Bash, use `cat`, `ls` or `grep`: a script given a "
    "store path is refused, because it may write there."
)


def is_store_word(word):
    return bool(STORE_WORD.fullmatch(word)) and not INDEX_FILE.search(word)


def copy_destination(program, args):
    """The store path a cp-like command writes to, or None."""
    words, target = [], None
    rest = iter(args)
    for arg in rest:
        flag = TARGET_FLAG.fullmatch(arg) if program != "rsync" else None
        if arg == "--target-directory" or flag:
            target = flag and flag.group(1) or next(rest, "")
        elif arg.startswith("--target-directory="):
            target = arg.split("=", 1)[1]
        elif not arg.startswith("-"):
            words.append(arg)
    if target is None:
        if len(words) < 2:
            return None
        target = words.pop()
    # `cp MEMORY.md <store>/` writes the index; `<store>/notes.md` is a file.
    only_index = (
        words
        and all(os.path.basename(w) == "MEMORY.md" for w in words)
        and not re.search(r"\.(md|txt|json|ya?ml)$", target, re.I)
    )
    return target if is_store_word(target) and not only_index else None


def redirects_to(command, target):
    """Whether an unquoted write redirect in COMMAND points at TARGET.

    The split words do not say which were quoted, so `grep '>' <store>/a.md`
    looks like a redirect in them.
    """
    return re.search(r">[|&]?\s*['\"]?" + re.escape(target), command)


def argv_write_path(argv, command):
    """The store path one simple command writes to, or None."""
    for operator, target in zip(argv, argv[1:]):
        if (WRITE_REDIRECT.fullmatch(operator) and is_store_word(target)
                and redirects_to(command, target)):
            return target
    argv = without_redirections(argv)
    start = command_program(argv)
    # `timeout 5 python3 x.py`: step over the wrapper's own duration.
    while start < len(argv) and DURATION.fullmatch(argv[start]):
        start += 1
    if start >= len(argv):
        return None
    program, args = os.path.basename(argv[start]), argv[start + 1:]
    if program in COPY_PROGRAMS:
        return copy_destination(program, args)
    writes = (
        program == "tee"
        or INTERPRETER.fullmatch(program)
        or (program == "sed" and any(SED_IN_PLACE.match(a) for a in args))
    )
    return next((a for a in args if is_store_word(a)), None) if writes else None


def bash_write_path(command):
    """The store path a Bash command writes to, or None."""
    if simple_commands is None or "/memory/team" not in command.lower():
        return None
    paths = (argv_write_path(argv, command) for argv in simple_commands(command) or [])
    return next((path for path in paths if path), None)


def blocked_path(payload):
    tool = payload.get("tool_name")
    inp = payload.get("tool_input")
    inp = inp if isinstance(inp, dict) else {}
    if tool == "Bash":
        return bash_write_path(str(inp.get("command") or ""))
    if tool not in EDIT_TOOLS:
        return None
    path = str(inp.get("file_path") or inp.get("path") or "")
    if STORE_PATH.search(path) and not INDEX_FILE.search(path):
        return path
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        path = blocked_path(payload)
    except Exception:
        return 0
    if not path:
        return 0
    reason = REASON.format(path=path)
    out = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
            "additionalContext": reason,
        },
        "systemMessage": "Blocked: write the memory to a tracked repo file, not the project memory store.",
    }
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
