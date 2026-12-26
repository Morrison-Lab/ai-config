#!/usr/bin/env python3
"""Stop-hook guard: warn when a stopping-point declaration is missing from a final reply.

Treats the last reply of a turn as a stopping point, including conversational
question-answering replies (#4308). When that reply omits an explicit statement
of whether the session is done or not, blocks once per turn through
scripts/lib/agent_notice.py's stop_notice, so the agent reads the warning and
adds the statement. #4322 had made it warn through systemMessage only, which the
user sees and the agent never does, so the miss recurred unchanged (#4796).
Handles streamed assistant chunk concatenation (#2500).
Skips a missing declaration on a GitHub Actions runner, in a one-shot
`claude -p` run (#5330), and in a Claude project thread (a transcript that
calls an mcp__hearthbot__ tool), whose checklist and resolved state already
show whether the work is done (#6815); a false "session done" claim is still
flagged in all three.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

_AGENT_NOTICE_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"
)
if _AGENT_NOTICE_LIB not in sys.path:
    sys.path.insert(0, _AGENT_NOTICE_LIB)
from agent_notice import stop_notice  # noqa: E402 -- reaches the agent (ai-config#4796)

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"
)
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

try:
    from tool_names import standard_lines  # ai-config#7004, #4390
except ImportError as _exc:  # broken install: a repeated line counts twice
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)
    standard_lines = iter

try:
    from fences import strip_code, strip_fences
except Exception:
    strip_code = strip_fences = None

try:
    from transcript_meta import is_harness_meta, is_skill_load_meta
except Exception as _exc:  # broken install: degrade, do not fail open silently
    print(f"require-stopping-point: cannot load scripts/lib/transcript_meta.py "
          f"({_exc}); a mid-turn skill load or hook feedback will wrongly "
          f"reset the accumulated turn",
          file=sys.stderr)

    def is_skill_load_meta(entry):  # noqa: D103 -- fail-open fallback
        return bool(isinstance(entry, dict) and entry.get("isMeta") and entry.get("sourceToolUseID"))

    def is_harness_meta(entry):  # noqa: D103 -- fail-open fallback
        return bool(
            isinstance(entry, dict)
            and entry.get("isMeta")
            and not entry.get("sourceToolUseID")
            and entry.get("promptSource") != "sdk"
        )

try:
    from turn_id import extract_turn_id
except Exception as _exc:
    print(
        f"require-stopping-point: cannot load scripts/lib/turn_id.py ({_exc}); "
        f"turn id extraction will fail back to empty",
        file=sys.stderr,
    )

    def extract_turn_id(payload: dict) -> str:  # noqa: D103 -- fallback
        return ""

# In a project-thread session every user-visible sentence is the `text` input
# of an `mcp__hearthbot__reply` tool call, never an assistant text block.
# Measured on ai-config#3798/#3804: a reader that only walks `type == "text"` blocks
# is blind to the whole reply.
REPLY_TOOL_RX = re.compile(r"(^|__)(reply|post_message|update_message)$", re.I)

RX_LINE = re.compile(
    r"^\s*(?:[-*]\s+|\d+\.\s+|#{1,6}\s+)?(?:\*\*)?Stopping Point:?(?:\*\*)?:?\s*(?:Clean\b|Not (?:a )?clean\b)",
    re.IGNORECASE,
)
RX_SESSION_STATUS = re.compile(
    r"\bsession\s+(?:is\s+)?(?:not\s+done|done|not\s+finished|finished|not\s+complete|complete|ongoing|in\s+progress)\b",
    re.IGNORECASE,
)
RX_SESSION_NOT_DONE = re.compile(
    r"\bsession\s+(?:is\s+)?(?:not\s+done|not\s+finished|not\s+complete|ongoing|in\s+progress)\b",
    re.IGNORECASE,
)
RX_SESSION_DONE = re.compile(
    r"\bsession\s+(?:is\s+)?(?:done|finished|complete)\b",
    re.IGNORECASE,
)
RX_SECTION_BREAK = re.compile(r"^(?:#{1,6}\s+|[-*+]\s+|\d+\.\s+)")
RX_INDENTED_CODE = re.compile(r"^(?: {4,}|\t)(?![-*]\s+|\d+\.\s+)")
INLINE_CODE_RX = re.compile(r"`[^`\n]+`")


def _reply_payload(block):
    """The user-visible text of a reply-tool call, or '' for any other block."""
    if not isinstance(block, dict) or block.get("type") != "tool_use":
        return ""
    if not REPLY_TOOL_RX.search(block.get("name") or ""):
        return ""
    inp = block.get("input")
    if not isinstance(inp, dict):
        return ""
    txt = inp.get("text")
    return txt if isinstance(txt, str) else ""


def _scan_stopping_point_candidates(text: str):
    """Yield combined candidate text blocks around stopping point / status line anchors."""
    if not text:
        return
    if strip_code is not None:
        stripped = strip_code(text, swallow_unclosed=False)
    elif strip_fences is not None:
        stripped = strip_fences(text, swallow_unclosed=False)
    else:
        stripped = text
    lines = stripped.splitlines()
    for i, line in enumerate(lines):
        if RX_INDENTED_CODE.match(line):
            continue
        line_no_inline = INLINE_CODE_RX.sub("", line)
        if RX_LINE.search(line_no_inline):
            combined_parts = [line_no_inline]
            for j in range(i + 1, min(len(lines), i + 6)):
                nxt = INLINE_CODE_RX.sub("", lines[j]).strip()
                if not nxt:
                    continue
                if RX_SECTION_BREAK.match(nxt) and not RX_LINE.search(nxt):
                    break
                combined_parts.append(nxt)
            yield " ".join(combined_parts)


def has_stopping_point_declaration(text: str) -> bool:
    for candidate in _scan_stopping_point_candidates(text):
        if RX_SESSION_STATUS.search(candidate):
            return True
    return False


def asserts_session_done(text: str) -> bool:
    """Return True if text asserts that the session is done/finished/complete, rather than not done."""
    for candidate in _scan_stopping_point_candidates(text):
        if RX_SESSION_DONE.search(candidate) and not RX_SESSION_NOT_DONE.search(candidate):
            return True
    return False


def check_session_done_disqualification(text: str, cwd: str = "") -> str:
    """Return a reason string if text asserts 'session is done' but local git state disqualifies it.

    Checks the local repository conditions of #4328 (uncommitted changes or unpushed
    commits). Conditions requiring forge access (un-PRed branches or open session
    PRs) are enforced via reviewer and workflow policies rather than local git hooks.

    Without a `cwd` in the hook payload, repository state is unknowable (falling back
    to os.getcwd() would inspect the hook process's parent directory, which falsely
    couples unrelated test runners or daemon processes to whatever working directory
    launched them). When `cwd` is absent or invalid, the check safely returns "" and
    falls back to the transcript-only stopping point declaration check.
    """
    if not text or not cwd or not os.path.isdir(cwd):
        return ""

    if not asserts_session_done(text):
        return ""

    # 1. Check uncommitted changes in working tree or index
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode == 0 and res.stdout.strip():
            return "uncommitted changes in working tree"
    except Exception:
        pass

    # 2. Check unpushed commits relative to upstream or default branch
    try:
        res = subprocess.run(
            ["git", "rev-list", "--count", "@{u}..HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode == 0:
            count = int(res.stdout.strip() or "0")
            if count > 0:
                return f"{count} unpushed commit(s)"
        else:
            for base in ("origin/HEAD", "origin/main", "origin/master", "main", "master"):
                base_res = subprocess.run(
                    ["git", "rev-list", "--count", f"{base}..HEAD"],
                    cwd=cwd,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                if base_res.returncode == 0:
                    count = int(base_res.stdout.strip() or "0")
                    if count > 0:
                        return f"{count} unpushed commit(s)"
                    break
    except Exception:
        pass

    return ""


def last_text(path: str) -> str:
    """The final reply the transcript holds."""
    return read_transcript(path)[0]


def read_transcript(path: str) -> tuple:
    """Return `(final reply, whether it went through a reply tool)`."""
    last_text_val = ""
    last_reply = ""
    saw_reply_tool = False
    curr_msg_id = None
    consecutive_assistant = False
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in standard_lines(f):
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except Exception:
                    continue
                etype = event.get("type") or event.get("role") or ""
                source = event.get("source") or ""
                if is_skill_load_meta(event) or is_harness_meta(event):
                    # A loaded skill body or harness metadata (system notification,
                    # hook feedback) carries `isMeta: true`. It was never a real
                    # user prompt, so it must not reset the accumulated reply the way
                    # a genuine new user turn does (ai-config#3860, ai-config#4308).
                    # A scheduled check-in continuation (promptSource: "sdk") is a
                    # genuine new turn and is not matched by is_harness_meta.
                    continue
                if (
                    etype == "user"
                    or etype == "USER_INPUT"
                    or source == "USER_EXPLICIT"
                ) and not event.get("isSidechain"):
                    blocks = (
                        (event.get("message") or {}).get("content")
                        or event.get("content")
                        or []
                    )
                    is_tool_result = (
                        event.get("type") == "tool_result"
                        or (
                            isinstance(blocks, list)
                            and any(
                                isinstance(b, dict) and b.get("type") == "tool_result"
                                for b in blocks
                            )
                        )
                    )
                    if not is_tool_result:
                        last_text_val = ""
                        last_reply = ""
                        saw_reply_tool = False
                    curr_msg_id = None
                    consecutive_assistant = False
                    continue
                if event.get("isSidechain"):
                    continue
                if event.get("type") == "assistant" or event.get("role") == "assistant":
                    blocks = (
                        (event.get("message") or {}).get("content")
                        or event.get("content")
                        or []
                    )
                    msg_id = (event.get("message") or {}).get("id") or event.get("id")
                    has_non_reply_tool = (
                        isinstance(blocks, list)
                        and any(
                            isinstance(b, dict)
                            and b.get("type") == "tool_use"
                            and not REPLY_TOOL_RX.search(b.get("name") or "")
                            for b in blocks
                        )
                    )
                    if isinstance(blocks, list):
                        text = "".join(
                            b.get("text", "")
                            for b in blocks
                            if isinstance(b, dict) and b.get("type") == "text"
                        )
                        for b in blocks:
                            if (
                                isinstance(b, dict)
                                and b.get("type") == "tool_use"
                                and REPLY_TOOL_RX.search(b.get("name") or "")
                            ):
                                saw_reply_tool = True
                            payload = _reply_payload(b)
                            if payload.strip():
                                last_reply = payload
                    elif isinstance(blocks, str):
                        text = blocks
                    else:
                        text = ""

                    if has_non_reply_tool:
                        if text.strip():
                            last_text_val = text
                        consecutive_assistant = False
                        curr_msg_id = None
                    elif text:
                        is_same_message = bool(
                            msg_id and curr_msg_id and msg_id == curr_msg_id
                        )
                        if is_same_message:
                            is_cumulative = bool(
                                event.get("cumulative")
                                or (event.get("message") or {}).get("cumulative")
                                or event.get("update_mode") == "cumulative"
                                or event.get("mode") in {"replace", "cumulative"}
                            )
                            if is_cumulative:
                                last_text_val = text
                            else:
                                last_text_val += text
                        else:
                            last_text_val = text
                            consecutive_assistant = True
                            curr_msg_id = msg_id
                elif event.get("type") == "PLANNER_RESPONSE":
                    msg_id = (
                        (event.get("message") or {}).get("id")
                        or event.get("id")
                        or (str(event["step_index"]) if "step_index" in event else None)
                    )
                    has_tool_calls = bool(event.get("tool_calls"))
                    content = event.get("content")
                    if isinstance(content, str):
                        text = content
                    elif isinstance(content, list):
                        text = "".join(
                            (b.get("text", "") if isinstance(b, dict) else str(b))
                            for b in content
                        )
                    else:
                        text = ""

                    if has_tool_calls:
                        if text.strip():
                            last_text_val = text
                        consecutive_assistant = False
                        curr_msg_id = None
                    elif text:
                        is_same_message = bool(
                            msg_id and curr_msg_id and msg_id == curr_msg_id
                        )
                        if is_same_message:
                            is_cumulative = bool(
                                event.get("cumulative")
                                or (event.get("message") or {}).get("cumulative")
                                or event.get("update_mode") == "cumulative"
                                or event.get("mode") in {"replace", "cumulative"}
                            )
                            if is_cumulative:
                                last_text_val = text
                            else:
                                last_text_val += text
                        else:
                            last_text_val = text
                            consecutive_assistant = True
                            curr_msg_id = msg_id
    except Exception:
        return "", False
    chosen = last_reply if saw_reply_tool else last_text_val
    return (chosen if chosen.strip() else ""), saw_reply_tool


def _extract_from_blocks(blocks):
    """Extract assistant text from a list of blocks respecting reply-tool precedence."""
    last_text_parts = []
    last_reply = ""
    saw_reply_tool = False
    for b in blocks:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text":
            txt = b.get("text") or ""
            if txt:
                last_text_parts.append(txt)
        if b.get("type") == "tool_use" and REPLY_TOOL_RX.search(b.get("name") or ""):
            saw_reply_tool = True
        payload = _reply_payload(b)
        if payload.strip():
            last_reply = payload
    last_text_val = "".join(last_text_parts)
    chosen = last_reply if saw_reply_tool else last_text_val
    return chosen if chosen.strip() else ""


def extract_text_from_payload(payload):
    """Extract last assistant text from payload transcript path or direct payload fields."""
    if not isinstance(payload, dict):
        return ""
    tpath = (
        payload.get("transcript_path")
        or payload.get("transcriptPath")
        or payload.get("transcript")
        or payload.get("history_file")
        or ""
    )
    if tpath:
        text, from_reply_tool = read_transcript(tpath)
        # The transcript is written behind the session, so at Stop time it can
        # still end at an earlier message (ai-config#2500). The payload's own
        # field is the final message, so it wins, except over a reply tool:
        # there the final message is narration the user never sees.
        final = payload.get("last_assistant_message")
        if isinstance(final, str) and final.strip() and not from_reply_tool:
            return final
        if text:
            return text

    # Fallback to direct payload fields if transcript is not provided or empty
    for key in ("reply", "last_assistant_message", "message", "content", "text"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return val
        if isinstance(val, dict):
            content = val.get("content")
            if isinstance(content, str) and content.strip():
                return content
            if isinstance(content, list):
                res = _extract_from_blocks(content)
                if res:
                    return res
            txt = val.get("text")
            if isinstance(txt, str) and txt.strip():
                return txt
        if isinstance(val, list):
            res = _extract_from_blocks(val)
            if res:
                return res
    return ""


def _in_ci() -> bool:
    """True on a GitHub Actions runner, where a harness posts the final message.

    Keyed on GITHUB_ACTIONS alone: a bare CI=true is also set by devcontainers
    and some Docker images used interactively, which would lose the check.
    """
    return (os.environ.get("GITHUB_ACTIONS") or "").strip().lower() == "true"


def _in_one_shot_run() -> bool:
    """True in a headless `claude -p` run, whose caller keeps only the last message.

    Blocking the stop there makes the declaration the last message, so the
    answer is lost (ai-config#5330). Claude Code sets CLAUDE_CODE_ENTRYPOINT to
    `sdk-cli` for such a run and `cli` for an interactive one, as reported in
    anthropics/claude-code#97074; the variable is undocumented, so any other
    value, or none, keeps the check.
    """
    return (os.environ.get("CLAUDE_CODE_ENTRYPOINT") or "").strip() == "sdk-cli"


PROJECT_THREAD_TOOL = re.compile(r'"name"\s*:\s*"mcp__hearthbot__')


def _in_project_thread(payload) -> bool:
    """True when the transcript calls a Claude project-thread tool (mcp__hearthbot__*).

    A project thread shows the user its state in a checklist card and the
    thread's resolved flag, and the coordinator summarizes its replies, so a
    per-reply declaration duplicates what the user already sees. In the
    2026-12 gate-cost audit this hook was the most frequent Stop block (15 of
    62) in project threads (ai-config#6815).
    """
    tpath = payload.get("transcript_path") or payload.get("transcriptPath") or ""
    if not isinstance(tpath, str) or not tpath:
        return False
    try:
        with open(tpath, encoding="utf-8", errors="ignore") as fh:
            return any(PROJECT_THREAD_TOOL.search(line) for line in fh)
    except OSError:
        return False


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    # shared/workflow/flag-session-boundaries.md permits omitting the declaration
    # in a non-interactive run whose output a harness posts, such as a CI review
    # or the @claude bot. The Stop payload carries no interactivity field, so the
    # runner's own GITHUB_ACTIONS variable is the discriminator. #4322
    # dropped an earlier env check because the test helpers inherited the
    # runner's variables; make_test_env now blanks them. The exemption mattered
    # little while the hook only warned the user, but since #4799 it blocks the
    # agent once, which made CI reviews append the line (mds#591). A false
    # "session done" claim is still flagged in CI.
    harness_posts = _in_ci() or _in_one_shot_run()
    text = extract_text_from_payload(payload)
    if not text:
        return 0

    cwd = payload.get("cwd") or ""
    disqualification = check_session_done_disqualification(text, cwd)
    has_decl = has_stopping_point_declaration(text)

    if has_decl and not disqualification:
        return 0
    if (harness_posts or _in_project_thread(payload)) and not disqualification:
        return 0

    # Scope sentinel deduplication to current session and turn so identical replies
    # in later turns or other sessions are not silently suppressed.
    session_id = (
        payload.get("session_id")
        or payload.get("sessionId")
        or os.environ.get("CLAUDE_SESSION_ID")
        or os.environ.get("SESSION_ID")
        or ""
    )
    turn_id = extract_turn_id(payload)
    key_src = f"{session_id}:{turn_id}:{text}:{disqualification}"
    key = hashlib.sha256(key_src.encode()).hexdigest()[:16]
    sentinel = os.path.join(tempfile.gettempdir(), f".claude-stopping-point-{key}")
    if os.path.exists(sentinel):
        return 0
    try:
        open(sentinel, "w", encoding="utf-8").close()
    except Exception:
        pass

    if disqualification:
        msg = (
            f"Never say a session is done when there are uncommitted, unpushed, or un-PRed changes, "
            f"or open PRs authored by that session (#4328; shared/workflow/flag-session-boundaries.md). "
            f"The session has {disqualification}; state that the session is not done "
            f"(e.g. `**Stopping Point**: Not a clean stopping point / work remains queued: session not done; <details>`)."
        )
    else:
        msg = (
            "State whether the session is done or not using "
            "`**Stopping Point**: Clean stopping point reached --- session done; UMS executed; no follow-up items pending` or "
            "`**Stopping Point**: Not a clean stopping point / work remains queued: session not done; <details>` "
            "before ending the turn. "
            "Never say a session is done when there are uncommitted, unpushed, or un-PRed changes, or open PRs authored by that session (#4328)."
        )

    print(stop_notice(payload, msg, "require-stopping-point"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
