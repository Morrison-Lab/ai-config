#!/usr/bin/env python3
"""PreToolUse: reopen a resolved thread before sending it new work.

Ezra, 2026-11-29 12:55 PM, "yes" to the proposal "always reopen a thread when
sending it new work, and have the hourly check also look at resolved threads
that still have open PRs". The thread "Work the top unowned lds issue" was
resolved, then sent more work on lds#3241 without being reopened. It went quiet
waiting on CI, and the hourly backlog check skipped it because it was resolved.

Rule, on `mcp__hearthbot__message_thread` to `thread_id` X:

  DENY when the newest evidence in the transcript says X is resolved:
    - a `set_thread_resolved` call with `thread_id` X and `resolved: true`, or
    - a `list_threads` result whose row for X is marked resolved,
  and no later `set_thread_resolved(thread_id=X, resolved=false)` or
  `list_threads` row for X without a resolved marker.

The fix is one call before the message: `set_thread_resolved` with
`thread_id` X and `resolved: false`.

WHY BEST-EFFORT
---------------
The hook sees only the transcript. When nothing in it says X is resolved (a
thread resolved by the person, or in an earlier session), it allows: it cannot
tell from the message alone. The row format of `list_threads` is not a contract
this repo owns: a JSON row is read by its own `resolved` and `state` fields, and
in any other format the resolved marker is matched loosely within the row's
window, so an unmatched format allows. The hourly backlog routine closes the
remaining gap by listing resolved threads that still have an open PR and
reopening them (shared/workflow/keep-agent-on-backlog.md).

`message_thread`'s own description says a resolved thread is reopened, yet the
2026-11-29 thread stayed out of the backlog check's view, so the explicit
reopen call is required rather than trusted to the send.

Fails open on any parse trouble, including a missing transcript.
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
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

from thread_rows import thread_rows  # noqa: E402

MESSAGE_TOOL = "message_thread"
RESOLVE_TOOL = "set_thread_resolved"
LIST_TOOL = "list_threads"

ROW_WINDOW = 600
OTHER_ID = re.compile(r"\bcmsg_[A-Za-z0-9]+")
# A row marked resolved: a JSON flag, a state field, or the bare word as a
# status token in a list such as "(done, resolved)". The bare word in a title
# ("Fix resolved-issue handling") does not count.
RESOLVED_MARK = re.compile(
    r"[\"']resolved[\"']\s*:\s*true"
    r"|[\"']?state[\"']?\s*[:=]\s*[\"']?resolved\b"
    r"|[(,\[]\s*resolved\s*[),\]]",
    re.I,
)

DENY = (
    "[hook: require-reopen-before-resuming-thread] This thread is resolved, so new work "
    "sent to it drops out of view and the hourly backlog check skips it (lds#3241 stalled "
    "this way on 2026-11-29). Reopen it first, in this same turn: call set_thread_resolved "
    "with this thread_id and resolved: false, then send the message. Ezra, 2026-11-29: "
    "always reopen a thread when sending it new work."
)


def _blocks(entry):
    blocks = (entry.get("message") or {}).get("content") or entry.get("content")
    return blocks if isinstance(blocks, list) else []


def _result_text(block):
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(b.get("text") or "") for b in content if isinstance(b, dict)
        )
    return ""


def row_state(text, thread_id):
    """True if X's row is marked resolved, False if found unmarked, None if absent.

    A JSON row is read by its own fields. The text window is for any other format.
    """
    rows = thread_rows(text, thread_id)
    if rows:
        return any(r.get("resolved") is True or str(r.get("state")).lower() == "resolved" for r in rows)
    found = None
    for m in re.finditer(re.escape(thread_id), text):
        end = min(len(text), m.start() + ROW_WINDOW)
        for other in OTHER_ID.finditer(text, m.end(), end):
            if other.group(0) != thread_id:
                end = other.start()
                break
        # The row runs from its id to the next other message id, as in
        # require-pr-read-before-resolve.py, so a neighbour's flag cannot count.
        found = bool(RESOLVED_MARK.search(text, m.end(), end))
        if found:
            return True
    return found


def last_state(path, thread_id):
    """Newest evidence for thread_id: True resolved, False open, None unknown."""
    state = None
    list_ids = set()
    for entry in transcript_records(path):
        for block in _blocks(entry):
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            name = str(block.get("name") or "")
            if kind == "tool_use" and name.endswith(RESOLVE_TOOL):
                args = block.get("input") or {}
                if isinstance(args, dict) and args.get("thread_id") == thread_id:
                    if args.get("resolved") is True:
                        state = True
                    elif args.get("resolved") is False:
                        state = False
            elif kind == "tool_use" and name.endswith(LIST_TOOL):
                list_ids.add(block.get("id"))
            elif kind == "tool_result" and block.get("tool_use_id") in list_ids:
                seen = row_state(_result_text(block), thread_id)
                if seen is not None:
                    state = seen
    return state


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            return 0
        name = str(payload.get("tool_name") or "")
        inp = payload.get("tool_input")
        if not name.endswith(MESSAGE_TOOL) or not isinstance(inp, dict):
            return 0
        thread_id = inp.get("thread_id")
        path = payload.get("transcript_path")
        if not isinstance(thread_id, str) or not thread_id:
            return 0
        if not isinstance(path, str) or not os.path.isfile(path):
            return 0
        if last_state(path, thread_id) is True:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": DENY,
            }}))
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
