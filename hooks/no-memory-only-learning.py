#!/usr/bin/env python3
"""Stop: a turn that writes project memory must also reach a repo.

ai-config#4698; shared/workflow/lab-operating-rules.md. Ezra, 2026-10-23: "I
hope you're recording everything we learn in one of our repos". Project memory
is not versioned, reviewed or visible to other agents' hooks, so a learning
recorded only there is lost to everything but the next session that happens to
read it ("memory alone isn't enough").

At Stop, look at the assistant records since the latest human message. If one
wrote or edited a file under a memory directory (a path containing `/memory/`,
or named MEMORY.md) and nothing in the same turn reached a repo, block once
per message. "Reached a repo" means any of:

  * a Write, Edit or NotebookEdit on `hooks/<script>.py`, `hooks.json`, a
    `shared/` markdown fragment, a `skills/<name>/SKILL.md` (any repo's,
    `.claude/skills/` included; write-know-how-into-skills), AGENTS.md,
    CLAUDE.md, `check-*/` or `.github/`,
    or a Bash `git add|commit|push` naming one (a mention in an echo, a todo
    item or a search pattern does not count);
  * a tool call that files an issue, opens a PR or pushes files, through a
    GitHub tool, `gh` or `curl` (`scripts/lib/pr_create.py` decides). Closing,
    relabelling, commenting on or merging one records no learning;
  * a line of its own starting "Mechanism: <issue or PR URL>"; or
  * a plain statement that the fact is not repo-worthy, with the reason
    ("memory only: ...").

Fails OPEN and SILENT on any parse trouble.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from tool_names import posted_text, posts_replies  # ai-config#5075
except ImportError as _exc:  # broken install: read text blocks only
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)

    def posted_text(_block):
        return None

    def posts_replies(_records):
        return False
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

from pr_create import creates_issue, creates_pr, pushes  # noqa: E402

MEMORY_PATH = re.compile(r"(?:^|/)(?:memory/|MEMORY\.md$)", re.I)
REPO_WORK = re.compile(
    r"hooks/[\w-]+\.py|(?:hooks|run-all)\.json|shared/[\w/.-]+\.md|AGENTS\.md|CLAUDE\.md"
    r"|skills/[\w-]+/SKILL\.md|check-[\w-]+/|\.github/",
    re.I,
)
GIT_WRITE = re.compile(r"\bgit\s+(?:add|commit|push)\b")
MECHANISM_LINE = re.compile(r"^\s*Mechanism:\s*https?://\S+", re.M)
MEMORY_ONLY_REASON = re.compile(r"\bmemory only:\s*\S", re.I)
FILE_TOOLS = {"Write", "Edit", "NotebookEdit"}
# The hosted project-memory tools write a document by `path`, under a memory
# folder such as `/channel_private/`, not under a `/memory/` directory, so the
# file-tool test above never saw them. Every such write is a memory write,
# however its path is spelled (ai-config#6566). A coordinator and a thread both
# recorded a rule that way and ended the turn with no repo change
# (Ezra, 2026-12-07: "save it in both project memory and ai-config").
MEMORY_TOOLS = re.compile(r"^mcp__memory__memory_(?:write|append|str_replace)$")


def human_text(record):
    if (record.get("type") or record.get("role")) != "user":
        return None
    blocks = (record.get("message") or {}).get("content")
    if blocks is None:
        blocks = record.get("content")
    if isinstance(blocks, str):
        return blocks
    if not isinstance(blocks, list):
        return None
    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in blocks):
        return None
    parts = [b.get("text") or "" for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
    return "\n".join(parts) if parts else None


def reached(name, inp, target):
    """True when a tool call actually changes or files something in a repo.

    A path-shaped string inside free text (an echo, a todo item, a search
    pattern) does not count: the check keys on the work done, not on a mention.
    """
    if name in FILE_TOOLS:
        return bool(REPO_WORK.search(target)) and not MEMORY_PATH.search(target)
    # Counting a merge or a comment let a turn that merged PRs and saved its
    # lessons only to project memory pass as repo work (Ezra, 2026-12-15, on a
    # CSCI 201 thread: "insufficient", "and no ums?").
    if creates_issue(name, inp) or creates_pr(name, inp):
        return True
    if name == "Bash":
        command = str(inp.get("command") or "")
        return bool(GIT_WRITE.search(command) and REPO_WORK.search(command))
    return pushes(name, inp)


def wrote_memory_store(name, inp, target):
    """True for a file tool in a memory directory or a hosted memory-tool write."""
    if name in FILE_TOOLS and MEMORY_PATH.search(target):
        return True
    return bool(MEMORY_TOOLS.search(name))


def failed_calls(records):
    """Ids of the tool calls whose result is an error: such a memory write saved nothing (ai-config#5332)."""
    failed = set()
    for m in records:
        blocks = (m.get("message") or {}).get("content") or m.get("content")
        for b in blocks if isinstance(blocks, list) else []:
            if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error"):
                failed.add(b.get("tool_use_id"))
    return failed


def owed(path):
    """Return a key when the current turn wrote memory and reached no repo."""
    records = [m for m in transcript_records(path) if not m.get("isSidechain")]
    turn_start = 0
    for i, m in enumerate(records):
        text = human_text(m)
        if text is not None and text.strip():
            turn_start = i
    failed = failed_calls(records[turn_start + 1:])
    wrote_memory = reached_repo = False
    posts = posts_replies(records)
    for m in records[turn_start + 1:]:
        if (m.get("type") or m.get("role")) != "assistant":
            continue
        blocks = (m.get("message") or {}).get("content") or m.get("content") or []
        if isinstance(blocks, str):
            blocks = [{"type": "text", "text": blocks}]
        for b in blocks if isinstance(blocks, list) else []:
            if not isinstance(b, dict):
                continue
            # A project thread says its reason in a post_message call, and its
            # text blocks never reach the user, so they give no reason.
            said = posted_text(b)
            if said is None and b.get("type") == "text" and not posts:
                said = b.get("text") or ""
            if said is not None:
                if MECHANISM_LINE.search(said) or MEMORY_ONLY_REASON.search(said):
                    reached_repo = True
            elif b.get("type") == "tool_use":
                name = b.get("name") or ""
                inp = b.get("input") or {}
                target = str(inp.get("file_path") or inp.get("path") or "")
                if wrote_memory_store(name, inp, target):
                    wrote_memory = wrote_memory or b.get("id") is None or b.get("id") not in failed
                elif not reached_repo:
                    reached_repo = reached(name, inp, target)
    if wrote_memory and not reached_repo:
        return hashlib.sha256(f"{path}:{turn_start}".encode()).hexdigest()[:16]
    return None


MESSAGE = (
    "[hook: no-memory-only-learning] This turn wrote project memory and nothing "
    "in it reached a repo. Memory is not versioned or reviewed, and no hook reads "
    "it, so a learning kept only there is lost to every agent that does not load "
    "it (Ezra, 2026-10-23: \"I hope you're recording everything we learn in one "
    "of our repos\").\n\n"
    "Before ending this turn, do one of:\n"
    "  * write the hook or failing check, or the shared/ fragment, in ai-config, "
    "psw or gha (global by default);\n"
    "  * put a line of its own that starts \"Mechanism: <issue or PR URL>\";\n"
    "  * say \"memory only: <reason>\" if the fact really is not repo-worthy "
    "(for example a one-off device detail)."
)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        path = payload.get("transcript_path") or ""
        key = owed(path) if path and os.path.isfile(path) else None
    except Exception:
        return 0
    if not key:
        return 0
    sentinel = os.path.join(tempfile.gettempdir(), f".claude-no-memory-only-{key}")
    if os.path.exists(sentinel):
        return 0
    try:
        with open(sentinel, "w", encoding="utf-8") as fh:
            fh.write("1")
    except Exception:
        pass
    print(json.dumps({"decision": "block", "reason": MESSAGE}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
