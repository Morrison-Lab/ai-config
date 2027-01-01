"""Tool names that harnesses spell differently, shared by the hooks.

Claude Code, Antigravity, Codex and Cursor name the same tool differently
(`Agent`, `Task`, `invoke_subagent`; `Write`, `write_to_file`), and most hooks
that recognise a tool still keep their own copy of these lists. Each copy gets
them partly wrong: `remind-record-standing-guidance` accepted `task` and
`agent` but not `invoke_subagent`, so a subagent launched under that name never
cleared its reminder (ai-config#4266). New hooks import the sets from here;
moving the existing copies here is ai-config#3740.

Every set is lowercase; compare with `name.lower()`, or use the `is_*` helpers.
Generic write names (`create`, `update`) are left out: they mean other things
in other harnesses, so only a hook that knows its harness should accept them.
"""
from __future__ import annotations

import json
import re

# Tools that launch a subagent with a written brief. `collaboration.spawn_agent`
# has not been seen in a real transcript yet (ai-config#3741).
SUBAGENT_TOOLS = frozenset({
    "agent", "task", "invoke_subagent", "dispatch_agent", "run_agent",
    "spawn_agent", "collaboration.spawn_agent",
})

# Tools that write a file (`write_file` is unmeasured).
WRITE_TOOLS = frozenset({
    "write", "edit", "multiedit", "notebookedit", "write_to_file", "write_file",
    "replace_file_content", "apply_diff", "strreplace", "editnotebook",
    "edit_file", "create_file", "apply_patch", "str_replace_editor",
})

# Tools that run a shell command.
SHELL_TOOLS = frozenset({
    "bash", "powershell", "run_command", "execute_command", "terminal", "shell",
})

# Keys naming a write tool's target file, in lookup order (`Path` unmeasured).
WRITE_TARGET_KEYS = (
    "file_path", "notebook_path", "path", "Path", "TargetFile", "target_file",
    "filePath", "target_notebook",
)

# Input keys that carry a shell tool's command, in lookup order.
SHELL_COMMAND_KEYS = ("command", "CommandLine", "cmd")

# Keys of a subagent launch, and of each entry of its `Subagents` list,
# whose text is part of the brief. Which key carries the brief of a
# `spawn_agent` launch has not been measured (ai-config#3741).
_BRIEF_KEYS = ("prompt", "Prompt", "description", "Description",
               "toolAction", "toolSummary")
_ENTRY_KEYS = ("Prompt", "prompt", "Role", "role", "TypeName", "typeName")


def _lower(name) -> str:
    return name.lower() if isinstance(name, str) else ""


def is_subagent_tool(name) -> bool:
    """True when `name` launches a subagent, in any harness's spelling."""
    return _lower(name) in SUBAGENT_TOOLS


def is_write_tool(name) -> bool:
    """True when `name` writes or edits a file, in any harness's spelling."""
    return _lower(name) in WRITE_TOOLS


def is_shell_tool(name) -> bool:
    """True when `name` runs a shell command, in any harness's spelling."""
    return _lower(name) in SHELL_TOOLS


def _first(inp, keys) -> str:
    if not isinstance(inp, dict):
        return ""
    for key in keys:
        value = inp.get(key)
        if value:
            return str(value)
    return ""


def write_target(inp) -> str:
    """The file a write tool's input names, or ''."""
    return _first(inp, WRITE_TARGET_KEYS)


def shell_command(inp) -> str:
    """The command a shell tool's input carries, or ''."""
    return _first(inp, SHELL_COMMAND_KEYS)


def subagent_brief(inp) -> str:
    """Every piece of brief text a subagent launch carries, joined by spaces.

    Covers the single-agent form (`prompt`, `description`) and Antigravity's
    `invoke_subagent` form: a `Subagents` list (as flag-unassigned-worktree
    reads it) of dicts or strings, or a JSON string of either.
    """
    if not isinstance(inp, dict):
        return ""
    parts = [str(inp[k]) for k in _BRIEF_KEYS if inp.get(k)]
    subagents = inp.get("Subagents") or inp.get("subagents")
    if isinstance(subagents, str):
        try:
            parsed = json.loads(subagents)
        except (ValueError, RecursionError):
            parsed = None
        if isinstance(parsed, (list, dict)):
            subagents = parsed
        else:
            parts.append(parsed if isinstance(parsed, str) else subagents)
            subagents = None
    if isinstance(subagents, dict):
        subagents = [subagents]
    if isinstance(subagents, list):
        for entry in subagents:
            if isinstance(entry, dict):
                parts.extend(str(entry[k]) for k in _ENTRY_KEYS if entry.get(k))
            elif isinstance(entry, str):
                parts.append(entry)
    return " ".join(parts)


# Reply tools, keyed by the input field holding the text the user reads. A
# Claude project thread replies only through these, not in `text` blocks.
REPLY_TOOLS = {
    "mcp__hearthbot__post_message": "text",
    "mcp__hearthbot__edit_message": "text",
    "mcp__hearthbot__reply": "text",
    "mcp__hearthbot__update_message": "text",
    "mcp__hearthbot__message_coordinator": "text",
    "mcp__hearthbot__message_thread": "text",
}


def reply_text(name, inp) -> str:
    """The reply text a reply tool's input carries, or ''."""
    key = REPLY_TOOLS.get(name) if isinstance(name, str) else None
    if not key or not isinstance(inp, dict):
        return ""
    value = inp.get(key)
    return value if isinstance(value, str) else ""


# The tools that post a message the USER reads. `REPLY_TOOLS` above also holds
# edits and messages to other agents, which a guard on the final reply must
# not read as that reply.
REPLY_TOOL_RX = re.compile(r"(^|__)(reply|post_message|update_message)$", re.I)


def posted_text(block):
    """The text a `tool_use` block posts to the user, or None if it posts none.

    None means the block is not a posting call at all. A posting call with no
    readable text gives "", since the call alone shows that this session's
    plain text blocks never reach the user.
    """
    if not isinstance(block, dict) or block.get("type") != "tool_use":
        return None
    name = block.get("name")
    if not isinstance(name, str) or not REPLY_TOOL_RX.search(name):
        return None
    inp = block.get("input")
    text = inp.get("text") if isinstance(inp, dict) else None
    return text if isinstance(text, str) else ""


def posts_replies(records) -> bool:
    """True when an assistant record posts a reply, so plain text is only narration."""
    for record in records:
        if not isinstance(record, dict) or (record.get("type") or record.get("role")) != "assistant":
            continue
        message = record.get("message")
        blocks = (message.get("content") if isinstance(message, dict) else None) or record.get("content")
        if isinstance(blocks, list) and any(posted_text(b) is not None for b in blocks):
            return True
    return False


# The prefix a server registered as `github` gives its tools, and the hooks'
# standard spelling of a GitHub MCP tool.
GITHUB_PREFIX = "mcp__github__"
MERGE_TOOLS = frozenset({"merge_pull_request", "enable_pr_auto_merge"})
# A `name` field of the record, at any depth. A name quoted in prose has escaped
# quotes around it inside the JSON line, so it is left alone.
_NAME_FIELD = re.compile(r'("name"\s*:\s*")(mcp__[A-Za-z0-9_-]+)(")')
# Antigravity records the server apart from the tool, in a call_mcp_tool record,
# and its short transcript puts escaped quotes around the value. Claude Code turns
# a dot or a space in a server name into `_`, but Antigravity's record may keep
# them, so both can stand beside `github`. A URL cannot, since it names no server.
_SERVER_FIELD = re.compile(r'("(?:ServerName|serverName|server)"\s*:\s*(?P<open>"(?:\\")?))'
                           r'[\w .-]{0,80}(?i:github)[\w .-]{0,80}(?P<close>(?:\\")?")')


def standard_github_name(tool):
    """`mcp__github__<tool>` for a GitHub tool under another server name, else None.

    A GitHub tool is one whose server name contains `github` in any case, or a
    merge tool on any server (ai-config#6986).

    The tool is what follows the last `__`, since a server name can hold `__`
    itself. A split at the first one would miss the merge in
    `mcp__my__github__merge_pull_request`. A tool with `__` in its own name loses
    the part before it, which is safe: no GitHub tool has such a name
    (ai-config#7038).
    """
    if not isinstance(tool, str) or not tool.startswith("mcp__") or tool.startswith(GITHUB_PREFIX):
        return None
    server, sep, action = tool[len("mcp__"):].rpartition("__")
    if not sep or not server or not action:
        return None
    if "github" in server.lower() or action in MERGE_TOOLS:
        return GITHUB_PREFIX + action
    return None


def _standardize(match):
    name = standard_github_name(match.group(2))
    return match.group(1) + (name or match.group(2)) + match.group(3)


def standard_line(line):
    """One transcript line with standard GitHub tool names."""
    if "mcp__" in line:
        line = _NAME_FIELD.sub(_standardize, line)
    if "call_mcp_tool" in line:
        line = _SERVER_FIELD.sub(r"\1github\g<close>", line)
    return line


def _record_uuid(line):
    """The record's own `uuid`, or None when the line has none or is not a JSON object."""
    if '"uuid"' not in line:
        return None
    try:
        record = json.loads(line)
    except ValueError:
        return None
    uuid = record.get("uuid") if isinstance(record, dict) else None
    return uuid if isinstance(uuid, str) and uuid else None


def standard_lines(lines):
    """Each transcript line once, with standard GitHub tool names (ai-config#7004).

    A hook that looks in the transcript for an `mcp__github__...` call reads the
    file through this, so that a call made through a server registered under
    another name (`mcp__github-local__...`) counts too.

    After a compaction the file can repeat its earlier lines under the same
    `uuid` (4000 of 5135, ai-config#2996), and a hook that counts events or pairs
    them would count each one twice. A line whose `uuid` was already read becomes
    an empty line, so `enumerate` still gives line numbers in the file. A line
    with no `uuid` is kept, since nothing marks it as a repeat (ai-config#4390).
    """
    seen = set()
    for line in lines:
        uuid = _record_uuid(line)
        if uuid in seen:
            yield "\n"
            continue
        if uuid:
            seen.add(uuid)
        yield standard_line(line)
