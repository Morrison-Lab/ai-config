#!/usr/bin/env python3
"""PreToolUse: never resolve a thread without reading its PR state this turn.

ai-config#5806. On 2026-11-17 the coordinator resolved the thread "Add psw rule
for choosing result div types" in an idle-thread sweep while its PR (lds#2623)
was still open. A resolved thread is hidden from the user and loses its message
box, so a thread that owns an open PR must never be resolved.

Rule, on `mcp__hearthbot__set_thread_resolved` with `resolved: true`:

  1. DENY when no `list_threads` call with `include_pull_requests` set, and no
     `list_prs` call (the thread-session equivalent), ran since the last real
     user turn. This part is lexically decidable and always on.
  2. DENY when such a call ran and its result, in the row for the target thread
     (the `thread_id` argument, when the call carries one), shows an open or
     draft PR.
     A `list_prs` read satisfies part 1 only: its rows carry no thread id, so
     part 2 cannot run for a thread session, and nothing enforces that the
     thread's own PRs are merged or closed. A `list_prs` result that says
     `"truncated": true` can leave the thread's own PRs out (five recorded cases,
     ai-config#6108), so it counts only beside a direct read of a PR this turn.

WHY PART 2 IS BEST-EFFORT
-------------------------
The hook sees the tool result only as text in the transcript, and the row format
of `list_threads` is not a contract this repo owns. Part 2 therefore looks for
the thread id and an `open`/`draft` pull-request marker within that row's
window, and gives up quietly (allows) when the id is absent from the result.
Part 1 is the narrow deny that cannot depend on the format: it forces the read
that the 2026-11-17 miss skipped. The denial text tells the agent to skip any
thread whose row shows an open or draft PR, so a missed pattern in part 2 still
meets a human-readable instruction.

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

from thread_rows import thread_rows  # noqa: E402

try:
    from tool_names import standard_lines  # ai-config#7004
except ImportError as _exc:  # broken install: miss a renamed server's calls only
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)
    standard_lines = iter

RESOLVE_TOOL = "set_thread_resolved"
LIST_TOOL = re.compile(r"^mcp__hearthbot__list_threads$")
# A project thread's list_threads has no include_pull_requests argument (only the
# project chat's does), so a thread reads PR state through list_prs instead.
# list_prs rows carry no thread id, so that read satisfies part 1 only (ai-config#5812).
LIST_PRS_TOOL = re.compile(r"^mcp__hearthbot__list_prs$")

TRUNCATED = re.compile(r"[\"']truncated[\"']\s*:\s*true\b", re.I)
# A read of one PR: the GitHub MCP tool, or `gh` in a shell command.
ONE_PR_TOOL = re.compile(r"^mcp__github__pull_request_read$")
ONE_PR_COMMAND = re.compile(r"\bgh\s+(?:api\s[^|;&\n]*\brepos/[\w.-]+/[\w.-]+/pulls/[\w$\"{]|pr\s+view\b)")

# A pull request marker that is not merged or closed, within one row's window.
OPEN_PR = re.compile(
    r"(?:\bpull[_ ]?requests?\b|\bprs?\b)[^\n]{0,200}?\b(?:open|draft)\b"
    r"|\b(?:open|draft)\b[^\n]{0,40}?\b(?:pull[_ ]?requests?|prs?)\b"
    r"|[\"']state[\"']\s*:\s*[\"'](?:open|draft)[\"']",
    re.I,
)
ROW_WINDOW = 600
OTHER_ID = re.compile(r"\bcmsg_[A-Za-z0-9]+")

DENY_UNREAD = (
    "[hook: require-pr-read-before-resolve] Do not resolve this thread yet: no list_threads "
    "call with include_pull_requests ran since the last user turn. On 2026-11-17 a thread "
    "was resolved while its PR (lds#2623) was still open. Call list_threads with "
    "include_pull_requests (page state=done with every cursor, plus review_ready and "
    "blocked, for a sweep), then resolve only a thread whose row shows no open or draft "
    "PR. A project thread's list_threads has no such argument: call list_prs instead and "
    "check that this thread's PRs are merged or closed. ai-config#5806, #5812."
)
DENY_TRUNCATED = (
    "[hook: require-pr-read-before-resolve] Do not resolve this thread yet: every list_prs "
    "result this turn was cut short (`truncated: true`), so it can leave out this thread's "
    "own PRs. Read each PR this thread opened, from every task and not only the last "
    "(`gh api repos/O/R/pulls/N --jq '.state,.merged'`), and resolve only when each is "
    "merged or closed. ai-config#6108."
)
DENY_OPEN = (
    "[hook: require-pr-read-before-resolve] The list_threads row for this thread shows an "
    "open or draft PR. A thread with an open PR stays unresolved until the PR merges or "
    "closes. Skip it. ai-config#5806."
)


def _is_user_turn(entry):
    try:
        from transcript_meta import is_real_user_turn

        return is_real_user_turn(entry)
    except Exception:
        return entry.get("type") == "user" and not entry.get("isMeta")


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


def reads_one_pr(block):
    """Whether a tool_use block reads one pull request."""
    if ONE_PR_TOOL.match(str(block.get("name") or "")):
        return True
    args = block.get("input")
    command = args.get("command") if isinstance(args, dict) else None
    return isinstance(command, str) and bool(ONE_PR_COMMAND.search(command))


def list_reads_this_turn(path):
    """Result texts of list_threads calls with include_pull_requests since the last user turn.

    Returns (ran, texts, cut). `ran` is True when the call itself ran, even if its
    result is not in the transcript. `cut` is True when the only reads were
    list_prs calls with a truncated result and no single PR was read.
    """
    ids, texts, ran = set(), [], False
    pr_lists, full_list, one_pr = {}, False, False
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in standard_lines(fh):
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry, dict):
                continue
            if _is_user_turn(entry):
                ids, texts, ran = set(), [], False
                pr_lists, full_list, one_pr = {}, False, False
                continue
            for block in _blocks(entry):
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use" and LIST_PRS_TOOL.match(str(block.get("name") or "")):
                    ran = True
                    pr_lists[block.get("id")] = False
                elif block.get("type") == "tool_use" and LIST_TOOL.match(str(block.get("name") or "")):
                    args = block.get("input") or {}
                    if isinstance(args, dict) and args.get("include_pull_requests"):
                        ran = full_list = True
                        ids.add(block.get("id"))
                elif block.get("type") == "tool_result" and block.get("tool_use_id") in ids:
                    texts.append(_result_text(block))
                elif block.get("type") == "tool_result" and block.get("tool_use_id") in pr_lists:
                    pr_lists[block.get("tool_use_id")] = bool(TRUNCATED.search(_result_text(block)))
                elif block.get("type") == "tool_use" and reads_one_pr(block):
                    one_pr = True
    cut = bool(pr_lists) and all(pr_lists.values()) and not full_list and not one_pr
    return ran, texts, cut


def json_row_has_open_pr(row):
    """True when a parsed row lists an open or draft PR.

    A PR's title or branch may hold the word "open", so its `state` decides.
    A row that lists its PRs in another shape is searched as text, title aside.
    """
    prs = row.get("pull_requests", row.get("prs"))
    if isinstance(prs, list):
        states = {str(pr.get("state") if isinstance(pr, dict) else None).lower() for pr in prs}
        if states <= {"open", "draft", "merged", "closed"}:
            return bool(states & {"open", "draft"})
    return bool(OPEN_PR.search(json.dumps({k: v for k, v in row.items() if k != "title"})))


def row_shows_open_pr(texts, thread_id):
    for text in texts:
        rows = thread_rows(text, thread_id)
        if rows:
            if any(json_row_has_open_pr(row) for row in rows):
                return True
            continue
        for m in re.finditer(re.escape(thread_id), text):
            # The row runs from its id to the next other message id, so a
            # neighbouring row's PR marker cannot count against this one.
            end = m.start() + ROW_WINDOW
            for other in OTHER_ID.finditer(text, m.end(), end):
                if other.group(0) != thread_id:
                    end = other.start()
                    break
            window = text[m.start(): end]
            if OPEN_PR.search(window):
                return True
    return False


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            return 0
        name = str(payload.get("tool_name") or "")
        inp = payload.get("tool_input")
        if not name.endswith(RESOLVE_TOOL) or not isinstance(inp, dict) or inp.get("resolved") is not True:
            return 0
        path = payload.get("transcript_path")
        if not isinstance(path, str) or not os.path.isfile(path):
            return 0
        ran, texts, cut = list_reads_this_turn(path)
        if not ran or cut:
            deny(DENY_TRUNCATED if cut else DENY_UNREAD)
            return 0
        thread_id = inp.get("thread_id")
        if isinstance(thread_id, str) and thread_id and row_shows_open_pr(texts, thread_id):
            deny(DENY_OPEN)
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
