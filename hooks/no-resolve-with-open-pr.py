#!/usr/bin/env python3
"""PreToolUse: deny resolving a project thread while a PR it owns is open.

ai-config#6224. Ezra, 2026-11-29 5:07 PM PST, on "It was resolved on Nov 17
while the PR was still open": "don't let this happen again". The thread "Fix
HW3 solution release on Canvas" sat resolved for twelve days while mlg#336 was
open; lds#3241 stalled the same way on 2026-11-28.

`require-pr-read-before-resolve.py` only forces a read before a resolve: in a
thread session a `list_prs` call satisfies it, and its rows name no thread (and
the list is truncated, ai-config#6108), so nothing checked the thread's own
PRs. This hook checks them with a live GitHub read.

Rule, on `mcp__hearthbot__set_thread_resolved` with `resolved: true`:

  1. The target thread is the `thread_id` argument, or else this session's own
     thread, read from the first `<thread ts="cmsg_...">` in the transcript.
  2. DENY when any open PR (drafts included) whose body carries the
     `claude-projects-attribution` block links `thread=<target>`
     (`scripts/lib/thread_prs.py`, one GitHub search).
  3. For an own-thread resolve, also DENY when a PR this session created
     (a `create_pull_request` result in the transcript) is open by a live
     read, which covers search-index lag and a PR with no attribution block.
  4. DENY when any of that is unknown: no target thread, `gh` missing or
     failing, `incomplete_results`, or fewer results read than the total.
     An unknown answer never allows a resolve; a resolve can always wait.

Fails open only on a malformed hook payload (not a resolve call it can read).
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

from thread_prs import (  # noqa: E402
    ThreadPrsUnknown,
    gh_fetcher,
    open_prs_by_thread,
    pr_state,
)

RESOLVE_TOOL = "set_thread_resolved"
CREATE_PR_TOOL = re.compile(r"^mcp__github__create_pull_request$")
OWN_THREAD = re.compile(r'<thread ts="(cmsg_[A-Za-z0-9]+)"')
PR_URL = re.compile(r"https://github\.com/([^/\s\"]+)/([^/\s\"]+)/pull/(\d+)")
FETCH_TIMEOUT = 8

TAG = "[hook: no-resolve-with-open-pr]"


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))


def _blocks(entry):
    blocks = (entry.get("message") or {}).get("content") or entry.get("content")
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


def read_transcript(path):
    """Return (own thread id or None, set of (owner, repo, number) created here)."""
    own, created_ids, created = None, set(), set()
    if not isinstance(path, str) or not os.path.isfile(path):
        return own, created
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry, dict):
                continue
            for block in _blocks(entry):
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use" and CREATE_PR_TOOL.match(str(block.get("name") or "")):
                    created_ids.add(block.get("id"))
                    continue
                text = _text(block)
                if own is None:
                    m = OWN_THREAD.search(text)
                    if m:
                        own = m.group(1)
                if block.get("type") == "tool_result" and block.get("tool_use_id") in created_ids:
                    for o, r, n in PR_URL.findall(text):
                        created.add((o, r, int(n)))
    return own, created


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    name = str(payload.get("tool_name") or "")
    inp = payload.get("tool_input")
    if not name.endswith(RESOLVE_TOOL) or not isinstance(inp, dict) or inp.get("resolved") is not True:
        return 0

    own, created = read_transcript(payload.get("transcript_path"))
    target = inp.get("thread_id") if isinstance(inp.get("thread_id"), str) and inp.get("thread_id") else own
    if not target:
        deny(f"{TAG} Cannot tell which thread this resolves, so cannot check its PRs. "
             "Pass thread_id. ai-config#6224.")
        return 0

    fetch = gh_fetcher(timeout=FETCH_TIMEOUT)
    try:
        open_urls = list(open_prs_by_thread(fetch).get(target, []))
        if target == own:
            for o, r, n in sorted(created):
                url = f"https://github.com/{o}/{r}/pull/{n}"
                if url not in open_urls and pr_state(fetch, o, r, n) == "open":
                    open_urls.append(url)
    except ThreadPrsUnknown as exc:
        deny(f"{TAG} Could not read whether thread {target} owns an open PR ({exc}). "
             "An unknown answer does not allow a resolve: leave the thread open and retry "
             "once GitHub answers. ai-config#6224.")
        return 0

    if open_urls:
        deny(f"{TAG} Thread {target} owns open PRs: {' '.join(sorted(open_urls))}. "
             "Ezra, 2026-11-29: a thread with an open PR must not be resolved (\"don't let "
             "this happen again\", after mlg#336 sat open in a resolved thread for twelve "
             "days). Keep the thread open, keep each PR subscribed with a send_later "
             "check-in, and resolve after every one merges or closes. ai-config#6224.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
