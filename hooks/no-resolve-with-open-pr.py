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
     thread, read from the `<thread ts="cmsg_...">` of the spawn wake that says
     "You are a Thread Session" (a coordinator has no own thread here).
  2. DENY when any open PR (drafts included) whose body carries the
     `claude-projects-attribution` block links `thread=<target>`
     (`scripts/lib/thread_prs.py`, one GitHub search).
  3. For an own-thread resolve, also DENY when a PR this session created
     (`scripts/lib/pr_create.py`: the MCP tool, `gh pr create`, or a `gh api`
     POST to `repos/<o>/<r>/pulls`, ai-config#6256 and #6260) is
     open by a live read, which covers search-index lag and a PR with no
     attribution block.
     A cloud project thread keeps no transcript with a turn in it, so its own
     thread id is nowhere to read, and its resolve tool may take no
     `thread_id` (ai-config#6651). There the session's own id
     (`CLAUDE_CODE_REMOTE_SESSION_ID`) stands in: DENY when an open attributed
     PR's body links that session, or when a PR in the transcript's `pr-link`
     records links that session and is open. Such a PR's body also names the
     thread, whose other open PRs then deny as in rule 2.
  4. DENY when any of that is unknown: no target thread or session, `gh` missing or
     failing, `incomplete_results`, fewer results read than the total, the
     20 s read budget spent, or any other error.
     An unknown answer never allows a resolve; a resolve can always wait.
     When only the search fails, the denial still names any open PR that rule 3
     finds, so the reader knows what to wait for (ai-config#7844).

Known gaps, each an allow: in a thread with no transcript, a PR opened by an
earlier session of the same thread when no PR of this session names the
thread, and an open PR that search does not list yet and that is older than
the newest 5 `pr-link` records; a PR outside the searched owners
(`THREAD_PRS_OWNERS`), a private repo the token cannot see, and a PR opened in
the last minute or so by another thread (search-index lag) when a coordinator
resolves that thread by `thread_id`.

Fails open only on a malformed hook payload (not a resolve call it can read).
"""
import glob
import json
import os
import re
import sys

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"
)
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

from pr_create import created_pr_repo, creates_pr  # noqa: E402
from thread_prs import (  # noqa: E402
    THREAD_IN_BODY,
    ThreadPrsUnknown,
    gh_fetcher,
    open_attributed_prs,
    pr_state,
    pr_state_and_body,
)
from transcript_meta import is_project_session, transcript_readable  # noqa: E402
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

RESOLVE_TOOL = "set_thread_resolved"
# Only a thread session's spawn wake names its own thread; a coordinator's
# transcript shows many threads, so its first thread tag is not its own (the
# same marker no-self-thread-link.py trusts).
THREAD_SESSION_MARK = "You are a Thread Session"
OWN_THREAD = re.compile(r'<thread ts="(cmsg_[A-Za-z0-9]+)"')
BARE_NUMBER = re.compile(r"\A\s*(\d+)\s*\Z")
PR_URL = re.compile(r"https://github\.com/([^/\s\"]+)/([^/\s\"]+)/pull/(\d+)")
REMOTE_SESSION = re.compile(r"\Acse_([A-Za-z0-9]+)\Z")
# The newest `pr-link` records to read live: each is one request, and search
# already covers every PR older than a few minutes.
MAX_LINKED_PRS = 5
FETCH_TIMEOUT = 8
# hooks.json gives this hook 30 s; a hook killed by its timeout lets the call
# through, so every read together must finish well inside it.
TOTAL_BUDGET = 20

TAG = "[hook: no-resolve-with-open-pr]"


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))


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


def _session_files(path):
    """The session transcript and its subagents' transcripts.

    A UMS pass handed to a subagent opens its PR from
    `<dir>/<session-id>/subagents/agent-<id>.jsonl`, which the session's own
    transcript never shows, so a PR with no attribution block opened there
    was invisible to this hook."""
    stem = path[:-len(".jsonl")] if path.endswith(".jsonl") else path
    return [path] + sorted(glob.glob(os.path.join(stem, "subagents", "*.jsonl")))


def read_transcript(path):
    """Return (own thread id or None, set of (owner, repo, number) created here)."""
    own, created_ids, created = None, {}, set()
    if not isinstance(path, str) or not os.path.isfile(path):
        return own, created
    for file_path in _session_files(path):
        own = _read_one(file_path, own, created_ids, created)
    return own, created


def _read_one(path, own, created_ids, created):
    """Scan one transcript file, adding to `created_ids` and `created`; return `own`."""
    for entry in transcript_records(path):
        for block in _blocks(entry):
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                tool = str(block.get("name") or "")
                args = block.get("input") if isinstance(block.get("input"), dict) else {}
                if creates_pr(tool, args):
                    created_ids[block.get("id")] = created_pr_repo(args.get("command"))
                continue
            text = _text(block)
            if own is None and THREAD_SESSION_MARK in text:
                m = OWN_THREAD.search(text)
                if m:
                    own = m.group(1)
            if block.get("type") == "tool_result" and block.get("tool_use_id") in created_ids:
                # The new PR's own URL comes first; a body echoed after it
                # may link other PRs ("Stacked on .../pull/5").
                m = PR_URL.search(text)
                repo = created_ids.get(block.get("tool_use_id"))
                bare = BARE_NUMBER.match(text)
                if m:
                    created.add((m.group(1), m.group(2), int(m.group(3))))
                elif repo and bare:
                    # `gh api .../pulls -f ... --jq .number` prints only the number.
                    created.add((repo[0], repo[1], int(bare.group(1))))
    return own


def blind_session(path):
    """This session's id as PR bodies link it, or "" unless the thread keeps no transcript."""
    if not is_project_session() or transcript_readable(path):
        return ""
    m = REMOTE_SESSION.match(os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID", ""))
    return f"session_{m.group(1)}" if m else ""


def linked_prs(path):
    """The newest PRs in the transcript's `pr-link` records, as (owner, repo, number)."""
    if not isinstance(path, str) or not os.path.isfile(path):
        return []
    found = {}
    for entry in transcript_records(path):
        if entry.get("type") != "pr-link":
            continue
        m = PR_URL.match(str(entry.get("prUrl") or ""))
        if m:
            key = (m.group(1), m.group(2), int(m.group(3)))
            found.pop(key, None)
            found[key] = True
    return list(found)[-MAX_LINKED_PRS:]


def session_open_prs(fetch, items, session, path):
    """(URLs of the open PRs of the thread that `session` works in, that thread's ids)."""
    link = re.compile(re.escape(session) + r"(?![A-Za-z0-9])")
    urls, threads = set(), set()
    for url, body in items:
        if link.search(body):
            urls.add(url)
            threads.update(THREAD_IN_BODY.findall(body))
    for o, r, n in linked_prs(path):
        state, body = pr_state_and_body(fetch, o, r, n)
        if not link.search(body):
            continue
        threads.update(THREAD_IN_BODY.findall(body))
        if state == "open":
            urls.add(f"https://github.com/{o}/{r}/pull/{n}")
    urls.update(url for url, body in items if threads.intersection(THREAD_IN_BODY.findall(body)))
    return sorted(urls), threads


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

    # From here on any failure denies: a crashed hook is a non-blocking error,
    # which would let the resolve through.
    try:
        path = payload.get("transcript_path")
        own, created = read_transcript(path)
        arg = inp.get("thread_id")
        target = arg if isinstance(arg, str) and arg else own
        session = blind_session(path)
        if not target and not session:
            deny(f"{TAG} Cannot tell which thread this resolves, so cannot check its PRs. "
                 "Pass thread_id if the tool takes one. Otherwise leave the thread open and "
                 "tell the user that it is ready to resolve. ai-config#6224, ai-config#6651.")
            return 0
        fetch = gh_fetcher(timeout=FETCH_TIMEOUT, budget=TOTAL_BUDGET)
        unread = None
        try:
            items = open_attributed_prs(fetch)
        except ThreadPrsUnknown as exc:
            # The reads below use another GitHub limit, so they can still name
            # an open PR that this session is known to have opened.
            unread, items = exc, []
        open_urls = [url for url, body in items if target and target in THREAD_IN_BODY.findall(body)]
        if session and not open_urls:
            urls, threads = session_open_prs(fetch, items, session, path)
            # A `thread_id` naming another thread is judged by that thread's PRs alone.
            if not target or target in threads:
                open_urls = urls
        if target and target == own:
            for o, r, n in sorted(created):
                url = f"https://github.com/{o}/{r}/pull/{n}"
                if url not in open_urls and pr_state(fetch, o, r, n) == "open":
                    open_urls.append(url)
        if unread and not open_urls:
            raise unread
    except Exception as exc:  # noqa: BLE001 -- fail closed on any error
        reason = str(exc) if isinstance(exc, ThreadPrsUnknown) else f"{type(exc).__name__}: {exc}"
        deny(f"{TAG} Could not read whether this thread owns an open PR ({reason}). "
             "An unknown answer does not allow a resolve: leave the thread open and retry "
             "once GitHub answers. ai-config#6224.")
        return 0

    if open_urls:
        partial = f"GitHub search could not be read ({unread}), so there may be others. " if unread else ""
        deny(f"{TAG} {f'Thread {target}' if target else 'This thread'} owns open PRs: {' '.join(sorted(open_urls))}. {partial}"
             "Ezra, 2026-11-29: a thread with an open PR must not be resolved (\"don't let "
             "this happen again\", after mlg#336 sat open in a resolved thread for twelve "
             "days). Keep the thread open, keep each PR subscribed with a send_later "
             "check-in, and resolve after every one merges or closes. ai-config#6224.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
