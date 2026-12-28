#!/usr/bin/env python3
"""PostToolUse note: an edit left an AGENTS.md larger than Codex reads.

OpenAI Codex reads the first 32,768 bytes of project instructions by default
and drops the rest without a message. An agent added a paragraph to this
repository's AGENTS.md when one byte was left, and learned that it was 619
bytes over only from a reviewer (ai-config#4684). `check-context-closure.py`
measures the same size, but it runs when someone calls it and in CI.

The hook measures any file named AGENTS.md after an Edit, a Write or a
MultiEdit, and says how many bytes to move out. The cap is read from
`check-context-closure.py`, so the two cannot disagree.

Limits: a change made by a shell command is not seen, a nested AGENTS.md is
measured alone although Codex adds up the files from the root down, and a user
who raised `project_doc_max_bytes` still gets the note.

Why not deny: the edit has already run, and adding a rule before moving old detail out is a normal order of work (ai-config#4684).
"""
import importlib.util
import json
import os
import sys

TOOLS = ("Edit", "Write", "MultiEdit")
CHECKER = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
    "scripts", "check-context-closure.py")


def cap() -> int:
    """The byte cap that CI applies to AGENTS.md."""
    spec = importlib.util.spec_from_file_location("check_context_closure", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.DEFAULT_AGENTS_MD_CAP_BYTES


def note(path: str, size: int, limit: int) -> str:
    return (f"[hook: warn-agents-md-over-cap] {path} is now {size:,} bytes, "
            f"{size - limit:,} over the {limit:,} that Codex reads by default. "
            "Codex drops the rest without a message. Move detail into a linked "
            "file and leave one line here, before you commit (ai-config#4684).")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if not isinstance(payload, dict) or payload.get("tool_name") not in TOOLS:
        return 0
    tool_input = payload.get("tool_input")
    path = tool_input.get("file_path") if isinstance(tool_input, dict) else None
    if not isinstance(path, str) or os.path.basename(path) != "AGENTS.md":
        return 0
    try:
        size = os.path.getsize(path)
    except (OSError, ValueError):
        return 0
    try:
        limit = cap()
    except Exception as exc:  # a broken install: say so, and leave the edit alone
        print(f"warn-agents-md-over-cap: cannot read the cap from {CHECKER} ({exc}); "
              "not checking", file=sys.stderr)
        return 0
    if size > limit:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": note(path, size, limit)}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
