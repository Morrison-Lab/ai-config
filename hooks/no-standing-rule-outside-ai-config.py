#!/usr/bin/env python3
"""PreToolUse guard: a standing rule from Ezra is recorded in ai-config, not only in one repo.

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
    AND the added text neither mentions ai-config (the pointer to the
        global copy) nor carries a `repo-only:` marker.

`repo-only: <Ezra's words naming the one repository>` is the escape for a
rule Ezra scoped to one repository, because global-by-default lets him name
one. The way past is to record the rule in ai-config first and link it, or to
quote his scoping.

Fails OPEN on any parse trouble.
"""
import json
import os
import re
import sys

TOOLS = {"Write", "Edit", "MultiEdit"}
TARGET_RX = re.compile(
    r"(^|/)(CLAUDE\.md|AGENTS\.md|copilot-instructions\.md)$"
    r"|(^|/)\.github/instructions/[^/]+\.md$"
)
# "Ezra, 2026-12-03" / "Ezra said" / "Ezra asked" / "Ezra's rule" / "Ezra's directive"
ATTRIBUTION_RX = re.compile(
    r"\bEzra(?:,\s*20\d\d-\d\d-\d\d"
    r"|\s+(?:said|asked|wrote|directed|decided|restated)\b"
    r"|\W{1,2}s (?:rule|directive))"
)
POINTER_RX = re.compile(r"ai-config|repo-only:", re.I)


def added_text(tool, inp):
    """The text an edit adds to the file."""
    if tool == "Write":
        return inp.get("content") or ""
    if tool == "Edit":
        return inp.get("new_string") or ""
    edits = inp.get("edits") or []
    return "\n".join(e.get("new_string") or "" for e in edits if isinstance(e, dict))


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


REASON = (
    "[hook: no-standing-rule-outside-ai-config] This edit records a rule attributed to "
    "Ezra in one repository's instruction file and does not point to ai-config. A standing "
    "rule from Ezra goes into Morrison-Lab/ai-config first, where every repository's agents "
    "read it (shared/workflow/global-by-default.md; Ezra, 2026-12-04: the preview-link rule "
    "reached only lds's CLAUDE.md, lds#3672, so mds#959 lacked the links). Record it in "
    "ai-config, then link that copy from here, or, when Ezra named this one repository, "
    "add `repo-only: <his words>` to the entry. A repo's instruction file or project memory "
    "alone does not count."
)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        tool = str(payload.get("tool_name") or "")
        inp = payload.get("tool_input")
        if tool not in TOOLS or not isinstance(inp, dict):
            return 0
        path = str(inp.get("file_path") or "")
        if not TARGET_RX.search(path.replace("\\", "/")) or in_ai_config(path):
            return 0
        text = added_text(tool, inp)
        if not ATTRIBUTION_RX.search(text) or POINTER_RX.search(text):
            return 0
    except Exception:
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": REASON,
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
