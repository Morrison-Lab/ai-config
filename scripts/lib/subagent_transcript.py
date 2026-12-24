"""Where a subagent's own transcript is, for a hook that runs inside one.

Claude Code adds `agent_id` to a hook's payload inside a subagent, while
`transcript_path` still names the parent session's file, whose sidechain
records do not hold the subagent's calls (ai-config#2496, #5850, #6352).
"""
from __future__ import annotations

import os


def subagents_dir(transcript_path: str) -> str:
    """The `subagents/` directory a hand-back subagent's own transcript and
    `.meta.json` live under, next to the PARENT session's own transcript file.

    Measured layout (Claude Code desktop, Windows, 2026-09-25): a transcript
    at `<dir>/<session-id>.jsonl` has its subagents under
    `<dir>/<session-id>/subagents/`.

    A transcript that is itself a subagent's (`.../subagents/agent-<id>.jsonl`,
    read when the call is made inside that subagent, ai-config#2496) maps to
    the same `subagents/` directory, on the inference that nested dispatches
    are stored beside it rather than one level deeper. Not yet measured.
    """
    parent = os.path.dirname(transcript_path)
    if os.path.basename(parent) == "subagents":
        return parent
    base = os.path.basename(transcript_path)
    session_id = base[:-len(".jsonl")] if base.lower().endswith(".jsonl") else base
    return os.path.join(os.path.dirname(transcript_path), session_id, "subagents")


def own_subagent_transcript(transcript_path: str, agent_id) -> str:
    """The calling subagent's own transcript, or "" when the call is not
    made inside a subagent or that file does not exist (ai-config#2496).

    The path follows the layout `subagents_dir` documents and the hooks
    reference shows for SubagentStop's `agent_transcript_path`:
    `<dir>/<session-id>/subagents/agent-<agent_id>.jsonl`. An id that is not
    a bare filename component resolves to "" rather than to a traversal.
    """
    if not transcript_path or not isinstance(agent_id, str) or not agent_id:
        return ""
    raw = agent_id[len("agent-"):] if agent_id.startswith("agent-") else agent_id
    if not raw or "/" in raw or "\\" in raw or raw in (".", ".."):
        return ""
    path = os.path.join(subagents_dir(transcript_path), f"agent-{raw}.jsonl")
    return path if os.path.isfile(path) else ""
