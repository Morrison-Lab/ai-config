#!/usr/bin/env python3
"""PreToolUse guard: a standing rule from Ezra is recorded in ai-config, not only in one repo or in memory.

Ezra, 2026-12-04 00:06 PST, "the preview-link rule only went into lds's own
instructions ... why?" and "empty promise?": the rule that every PR
description links the preview of each changed page landed only in lds's
CLAUDE.md (lds#3672), so a mds PR (mds#959) lacked the links. The thread
that wrote it was editing lds, so it recorded the rule in the file already
open. shared/workflow/global-by-default.md already said instructions are
global; nothing enforced it.

A standing rule in a repository's instruction file is written with Ezra's
attribution ("(Ezra, 2026-12-03, ...)", "Ezra said ..."). That is decidable
from the added text:

    a Write, Edit or MultiEdit adds text attributing a rule to Ezra
    to CLAUDE.md, AGENTS.md, .github/copilot-instructions.md or a
    .github/instructions/*.md file of a repository other than ai-config
    AND the added text neither names the global copy (ai-config, or a psw,
        psc or gha issue or PR) nor carries a `repo-only:` marker.

`repo-only: <Ezra's words naming the one repository>` is the escape for a
rule Ezra scoped to one repository, because global-by-default lets him name
one. The way past is to record the rule in ai-config first and link it, or to
quote his scoping.

The same miss reaches project memory through the memory MCP tools
(mcp__memory__memory_write, memory_str_replace, memory_append), which no
Write/Edit hook sees. Ezra, 2026-12-07 22:58 PST, Machine Learning course
project: "why do you keep doing that?" and "stop making this mistake", after
the project chat saved two of his rules ("always say where", and put a
prerequisite before the list it gates) only to its memory index. For those
tools a line is a rule line when it attributes a rule to Ezra (the forms
above, "Ezra:" with a quotation, "Ezra <date>") or carries a dated quotation,
the shape the project chat writes rules in ('(2026-12-07 22:58, "always say
where")'). It passes only when it names its home concretely (`ai-config#N`,
`ai-config/<path>`, `ai-config <file>.md|.py|.csv`), names a psw, psc or gha
issue or PR (prose and check rules live there), or carries a `repo-only:` or
`project-only:` marker quoting Ezra's scoping. A bare "ai-config" does not
count there, because a memory line is where the pointer has to be checkable.
memory_str_replace is judged on the lines new_str adds over old_str,
memory_append on its content, and memory_write (which rewrites the whole
file, old rules included) only on lines dated within RECENT_DAYS of today,
so an old rule already in the file does not block an unrelated write.

The same holds for a tool. Ezra, 2026-12-26: "and same with the check?", after
the page-free link check went only into lds's tools/ (ai-config#7498). A Write
that creates a check, filter or workflow other repositories could use is
denied by the test in scripts/lib/one_repo.py, unless it says `repo-only: <why>`
near its top.

Fails OPEN on any parse trouble.
"""
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from one_repo import ADVICE, ATTRIBUTION_RX, HOME_RX, new_tool_without_reason  # noqa: E402

TOOLS = {"Write", "Edit", "MultiEdit"}
TARGET_RX = re.compile(
    r"(^|/)(CLAUDE\.md|AGENTS\.md|copilot-instructions\.md)$"
    r"|(^|/)\.github/instructions/[^/]+\.md$"
)

MEMORY_TOOL_RX = re.compile(r"^mcp__memory__memory_(write|str_replace|append)$")
# Ezra-attributed or dated-quotation lines: the shapes a standing rule takes in memory.
MEMORY_RULE_RX = re.compile(
    ATTRIBUTION_RX.pattern
    + r"|\bEzra:\s*[\"\u201c]"
    + r"|\bEzra,?\s+20\d\d-\d\d-\d\d"
    + r"|\(\s*20\d\d-\d\d-\d\d[^)\n]{0,40}?[\"\u201c]"
)
MEMORY_POINTER_RX = re.compile(
    r"ai-config(?:#\d+|/[\w./#-]+|\s+[\w./-]+\.(?:md|py|csv))"
    r"|\b(?:psw|psc|gha)#\d+"
    r"|(?:repo|project)-only:",
    re.I,
)
DATE_RX = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")
RECENT_DAYS = 2


def added_text(tool, inp):
    """The text an edit adds to the file."""
    if tool == "Write":
        return inp.get("content") or ""
    if tool == "Edit":
        return inp.get("new_string") or ""
    edits = inp.get("edits") or []
    return "\n".join(e.get("new_string") or "" for e in edits if isinstance(e, dict))


def recent(line, today):
    """True when the line carries a date within RECENT_DAYS of today."""
    for stamp in DATE_RX.findall(line):
        try:
            when = datetime.date.fromisoformat(stamp)
        except ValueError:
            continue
        if abs((today - when).days) <= RECENT_DAYS:
            return True
    return False


def memory_rule_lines(tool, inp, today=None):
    """Rule lines a memory tool call adds that name no checkable home."""
    kind = MEMORY_TOOL_RX.match(tool).group(1)
    if kind == "str_replace":
        old = set((inp.get("old_str") or "").splitlines())
        lines = [ln for ln in (inp.get("new_str") or "").splitlines() if ln not in old]
    else:
        lines = (inp.get("content") or "").splitlines()
    if kind == "write":
        today = today or datetime.date.today()
        lines = [ln for ln in lines if recent(ln, today)]
    return [ln for ln in lines
            if MEMORY_RULE_RX.search(ln) and not MEMORY_POINTER_RX.search(ln)]


def in_ai_config(path):
    """True when `path` is in the ai-config repository, by its path or its git remote."""
    if "ai-config" in path.replace("\\", "/").split("/"):
        return True
    folder = os.path.dirname(os.path.abspath(path))
    while folder and folder != os.path.dirname(folder):
        git = os.path.join(folder, ".git")
        if os.path.isdir(git):
            with open(os.path.join(git, "config"), encoding="utf-8") as handle:
                return "ai-config" in handle.read()
        if os.path.isfile(git):
            # A linked worktree: .git is a file naming the real git dir.
            with open(git, encoding="utf-8") as handle:
                gitdir = handle.read().strip().removeprefix("gitdir:").strip()
            common = os.path.join(gitdir, "..", "..", "config")
            with open(common, encoding="utf-8") as handle:
                return "ai-config" in handle.read()
        folder = os.path.dirname(folder)
    return False


# realpath, not abspath: the plugin registers hooks through a symlinked path
# (scripts/check-hook-file-resolution.py).
HERE = os.path.dirname(os.path.realpath(__file__))
MESSAGE = os.path.join(HERE, "messages", "no-standing-rule-outside-ai-config.md")
MEMORY_MESSAGE = os.path.join(HERE, "messages", "no-standing-rule-outside-ai-config-memory.md")
FALLBACK = ("[hook: no-standing-rule-outside-ai-config] A standing rule from Ezra goes "
            "into Morrison-Lab/ai-config, not only this repo's instruction file or "
            "project memory.")


def reason(path=MESSAGE, lines=(), fallback=FALLBACK, heading="Lines with no home named:") -> str:
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read().strip()
    except OSError:
        text = fallback
    if lines:
        shown = "\n".join(f"  {ln.strip()[:200]}" for ln in lines[:5])
        text += f"\n\n{heading}\n{shown}"
    return text


def deny(text):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": text,
    }}))


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        tool = str(payload.get("tool_name") or "")
        inp = payload.get("tool_input")
        if not isinstance(inp, dict):
            return 0
        if MEMORY_TOOL_RX.match(tool):
            lines = memory_rule_lines(tool, inp)
            if lines:
                deny(reason(MEMORY_MESSAGE, lines))
            return 0
        if tool not in TOOLS:
            return 0
        path = str(inp.get("file_path") or "")
        if tool == "Write" and new_tool_without_reason(path, added_text(tool, inp)):
            deny("[hook: no-standing-rule-outside-ai-config] " + ADVICE["tool"])
            return 0
        if not TARGET_RX.search(path.replace("\\", "/")) or in_ai_config(path):
            return 0
        text = added_text(tool, inp)
        if not ATTRIBUTION_RX.search(text) or HOME_RX.search(text):
            return 0
    except Exception:
        return 0
    deny(reason())
    return 0


if __name__ == "__main__":
    sys.exit(main())
