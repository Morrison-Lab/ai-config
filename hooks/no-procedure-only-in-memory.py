#!/usr/bin/env python3
"""PreToolUse guard: a project-memory write keeps a working procedure and names no skill.

Ezra, 2026-12-03 (ai-config#6434): "every time you or any agent figures out
how to do something, they must immediately must write it into at least one
skill". The rule is shared/workflow/write-know-how-into-skills.md. This is its
gate (ai-config#6435).

The issue asked for a Stop hook keyed on words in the reply ("what worked",
"the fix was", "workaround"). In a cloud thread the transcript holds no tool
calls, so a Stop hook there cannot see whether a skill was written. A
project-memory write is where procedures end up, and its text is in the call.

A memory_write, memory_append or memory_str_replace is denied when a line it
adds holds both

    a backticked command with an argument (`git -C <clone> push`), whose
    program is on the fixed list in COMMAND, and
    outside the command, a word from the fixed list in CUE (use, run, rerun,
    pass, prefer, need, work, instead, "Do:", or "first" before a pause)

and the block of lines around it in the call's own text (up to a blank line)
has none of

    a skill's path (`skills/<name>`),
    a `Skill: <path or URL>` entry, or
    `no skill: <reason>`.

memory_str_replace is judged on the lines new_str adds over old_str.
memory_write sends the whole file, old lines included, so on an existing file
only lines dated within the last two days count, as in
no-standing-rule-outside-ai-config.py, whose helpers this hook uses.

Out of scope: a command of another program, in a fence, or with its cue on
another line; a skill named only in the part of the file that the call does not
send; a procedure in a chat reply or an issue; and whether the named skill
really holds the steps.
The adversarial reviewer's "Procedures reported as working with no skill
write" section judges those.

Fails OPEN, with a note on stderr, on any trouble.
"""
import datetime
import json
import os
import re
import sys

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

HERE = os.path.dirname(os.path.realpath(__file__))
MESSAGE = os.path.join(HERE, "messages", "no-procedure-only-in-memory.md")
FALLBACK = ("[hook: no-procedure-only-in-memory] Write this procedure into a skill first, "
            "then name it in the memory line (`skills/<name>/SKILL.md`).")

# A command with at least one argument. A bare name (`git`) or a file name
# (`check-links.py`) is a mention, not a step.
COMMAND = re.compile(
    r"`(?:[A-Z_]+=[^`\n]* )?"
    r"(?:git|gh|glab|python3?|pip3?|npm|npx|node|bash|sh|curl|quarto|Rscript|R|opencode|agy"
    r"|codex|claude|brew|apt|apt-get|ssh|make|jq|sed|uv)"
    r" +[^`\s][^`\n]*`")
CUE = re.compile(
    r"\b(?:use|run|rerun|pass|prefer|needs?|works?|worked|instead)\b|\bDo:"
    r"|\bfirst(?=\s*(?:[,.;:)]|$))", re.I)
HOME = re.compile(r"\bskills/[\w-]+|\bskill:[ \t]*\S", re.I)
BLANK_LINE = re.compile(r"\n[ \t]*\n")


def procedure_lines(text):
    """Lines of TEXT that state a command to run, in a block that names no skill."""
    found = []
    for block in BLANK_LINE.split(text):
        if HOME.search(block):
            continue
        for line in block.splitlines():
            # The cue must stand outside the command: `git worktree prune` tells nothing.
            if COMMAND.search(line) and CUE.search(re.sub(r"`[^`\n]*`", " ", line)):
                found.append(line)
    return found


def owed(tool, inp, rules):
    """The procedure lines this memory call adds with no skill named."""
    kind = rules.MEMORY_TOOL_RX.match(tool).group(1)
    if kind == "str_replace":
        old = set((inp.get("old_str") or "").splitlines())
        return [ln for ln in procedure_lines(inp.get("new_str") or "") if ln not in old]
    lines = procedure_lines(inp.get("content") or "")
    if kind == "write" and inp.get("if_version") != "new":
        today = datetime.date.today()
        lines = [ln for ln in lines if rules.recent(ln, today)]
    return lines


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        tool = str(payload.get("tool_name") or "")
        inp = payload.get("tool_input")
        if not tool.startswith("mcp__memory__") or not isinstance(inp, dict):
            return 0
        from sibling import load_sibling
        rules = load_sibling(__file__, "no-standing-rule-outside-ai-config.py", required=True)
        if not rules.MEMORY_TOOL_RX.match(tool):
            return 0
        lines = owed(tool, inp, rules)
        if lines:
            text = rules.reason(MESSAGE, lines, fallback=FALLBACK,
                                heading="Lines that state a command to run:")
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": text,
            }}))
    except Exception as exc:
        print(f"no-procedure-only-in-memory: not checked ({exc})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
