#!/usr/bin/env python3
"""PreToolUse: a project thread that resolved itself must reopen before doing more work.

Ezra, 2026-12-02, asked how four PRs got dropped (ai-config#6253, #6256,
#6260 and mlg#465, all opened 2026-12-01), and how their threads could be
resolved with work left. Each thread's main PR merged; it started UMS, which
satisfied `require-ums-before-resolve.py` (that gate sees UMS start, not
finish); it called `set_thread_resolved(true)`; and only then did UMS commit,
push and open a lesson PR, saying it would merge once CI was clean. A
resolved thread gets no further wake, so each PR sat open with nobody
driving it.

`no-resolve-with-open-pr.py` checks for open PRs at the moment of the
resolve, so it cannot see a PR opened after it. This hook closes that order
gap. In a thread session whose last `set_thread_resolved` call on its own
thread (no `thread_id`, or `thread_id` equal to it, with a non-error result)
set `resolved: true`, it DENIES:

  * a PR creation (`scripts/lib/pr_create.py`: the MCP tool, `gh pr create`,
    or a `gh api` call that POSTs to `repos/<owner>/<repo>/pulls`);
  * a push: a `git push` (`pr_create.command_pushes`, which splits the
    command with `shellcmd`, so a push named in a commit message or heredoc
    is not one), or an MCP `push_files` / `create_or_update_file` /
    `delete_file` call, the push route cloud sessions use;
  * a `post_message` whose Stopping Point status line says "Not a clean
    stopping point", since a thread that says work remains must not sit
    resolved.

And on the resolve itself it DENIES `set_thread_resolved(true)` on the own
thread when the thread's newest `post_message` says "Not a clean stopping
point" (the coordinator's 2026-12-02 rule: a not-clean stop never coexists
with a resolved thread).

A later `set_thread_resolved(resolved: false)` lifts the block; after that,
`no-resolve-with-open-pr.py` keeps the thread open until its PRs merge or
close. A user's later message does not lift it: whether a message reopens a
resolved thread is not visible in the transcript, and reopening is one call,
so the hook asks for it rather than guessing.

Only a thread session is checked: its spawn wake, a user turn, says "You are
a Thread Session" and names its own thread in `<thread ts="cmsg_...">`. A
call made inside a subagent is checked against the session's transcript. Fails open on
a malformed payload or an unreadable transcript, since then no resolve can be
shown.
"""
import json
import os
import re
import sys

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"
)
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

from pr_create import creates_pr, pushes  # noqa: E402
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

RESOLVE_TOOL = "set_thread_resolved"
POST_TOOL = "mcp__hearthbot__post_message"
# Only the status line counts, so a reply that quotes the phrase does not.
NOT_CLEAN = re.compile(r"^\W*Stopping Point\W*:\W*Not a clean stopping point", re.I | re.M)
THREAD_SESSION_MARK = "You are a Thread Session"
OWN_THREAD = re.compile(r'<thread ts="(cmsg_[A-Za-z0-9]+)"')

TAG = "[hook: no-open-work-in-resolved-thread]"
DROPPED = ("ai-config#6253, #6256, #6260 and mlg#465 sat open this way after their "
           "threads resolved first, Ezra 2026-12-02")


def outward_work(tool, args):
    """Name the work this call starts, or None."""
    if creates_pr(tool, args):
        return "opening a PR"
    if tool == POST_TOOL and NOT_CLEAN.search(str(args.get("text") or "")):
        return "posting a not-clean stopping point"
    if pushes(tool, args):
        return "pushing"
    return None


def _blocks(entry):
    message = entry.get("message")
    blocks = (message.get("content") if isinstance(message, dict) else None) or entry.get("content")
    if isinstance(blocks, str):
        return [{"type": "text", "text": blocks}]
    return blocks if isinstance(blocks, list) else []


def _text(block):
    if block.get("type") == "text":
        return str(block.get("text") or "")
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text") or "") for b in content if isinstance(b, dict))
    return ""


def session_transcript(path):
    """The thread session's own transcript for `path`.

    Inside a subagent, `transcript_path` is the subagent's own
    `<dir>/<session-id>/subagents/agent-<id>.jsonl`, which holds no spawn wake
    and no resolve; the session's state is in `<dir>/<session-id>.jsonl`. A
    UMS pass handed to a subagent after the resolve pushes from there.
    """
    if not isinstance(path, str):
        return path
    parent = os.path.dirname(path)
    if os.path.basename(parent) == "subagents":
        session = os.path.dirname(parent) + ".jsonl"
        if os.path.isfile(session):
            return session
    return path


def read_state(path):
    """Return (own thread id or None, own thread resolved?, newest post says not clean?)."""
    own, pending, resolved, not_clean = None, {}, False, False
    path = session_transcript(path)
    if not isinstance(path, str) or not os.path.isfile(path):
        return own, resolved, not_clean
    for entry in transcript_records(path):
        for block in _blocks(entry):
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "tool_use":
                tool = str(block.get("name") or "")
                args = block.get("input") if isinstance(block.get("input"), dict) else {}
                if tool.endswith(RESOLVE_TOOL) and isinstance(args.get("resolved"), bool):
                    pending[block.get("id")] = ("resolve", args.get("thread_id"), args["resolved"])
                elif tool == POST_TOOL:
                    pending[block.get("id")] = ("post", None, bool(NOT_CLEAN.search(str(args.get("text") or ""))))
                continue
            if kind == "tool_result" and block.get("tool_use_id") in pending:
                what, target, value = pending.pop(block.get("tool_use_id"))
                if block.get("is_error"):
                    continue
                if what == "post":
                    not_clean = value
                elif own and (not target or target == own):
                    resolved = value
                continue
            # The spawn wake is a user turn; a tool result that quotes
            # another thread's wake must not make that thread ours.
            if own is None and kind == "text" and entry.get("type") == "user":
                text = _text(block)
                if THREAD_SESSION_MARK in text:
                    m = OWN_THREAD.search(text)
                    if m:
                        own = m.group(1)
    return own, resolved, not_clean


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": f"{TAG} {reason}",
    }}))


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    tool = str(payload.get("tool_name") or "")
    args = payload.get("tool_input")
    if not isinstance(args, dict):
        return 0
    is_resolve = tool.endswith(RESOLVE_TOOL) and args.get("resolved") is True
    work = None if is_resolve else outward_work(tool, args)
    if not (is_resolve or work):
        return 0
    try:
        own, resolved, not_clean = read_state(payload.get("transcript_path"))
    except OSError:
        return 0
    if not own:
        return 0
    if is_resolve:
        target = args.get("thread_id")
        if not_clean and (not target or target == own):
            deny("This thread's newest reply says it is not a clean stopping point, so "
                 "work remains and a resolved thread gets no wake to finish it "
                 f"({DROPPED}). Finish the work first (wait until any UMS or lesson PR merges or closes), "
                 "post a clean stopping point, then resolve.")
        return 0
    if resolved:
        deny(f"This thread ({own}) resolved itself earlier, and a resolved thread gets "
             f"no further wake, so {work} now leaves work nobody will drive ({DROPPED}). "
             "Reopen first with set_thread_resolved(resolved: false), then carry on, "
             "subscribe to any PR you open, and resolve only after it merges or closes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
