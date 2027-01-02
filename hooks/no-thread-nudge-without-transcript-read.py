#!/usr/bin/env python3
"""PreToolUse deny: a message to an existing thread needs a read of its transcript first.

Ezra, 2026-12-15 (ai-config#6753): "always look under the hood". Three project
threads sat about nine hours in `blocked`. The coordinator nudged them by
`message_thread` twice and read only their thread posts, which said nothing,
because the sessions could not post: every tool call was refused. The cause was
in each session's transcript, a `system` event warning that the machine's hook
list was too large to use, then a `result` whose `permission_denials` listed
every call of the turn. It showed only to `list_events`. Rule:
shared/workflow/status-requests-act.md#read-a-threads-transcript-before-nudging-it.

## What it decides

  - `mcp__hearthbot__message_thread` with no `Intake:` line -> DENY unless a
    `list_events` call on the target thread's session appears since the last
    user message whose `kinds` is absent or names `system` or `result` (a read
    of `assistant` events alone shows only what the thread posted). The thread
    is mapped to its session from a `list_threads` result earlier in the
    transcript: any JSON object in a tool result that holds both `thread_id`
    and `session_id`, parsed as JSON so a brace in a title is fine.
    `cse_X` and `session_X` name the same session. When no result maps the
    thread, the message is denied too, since no read can have named its session.
  - A message carrying an `Intake:` line -> silent. It hands the thread new
    work, and the standing intake thread gets one per forwarded ask; a nudge
    or a relay carries `No-new-work:`. A nudge cannot slip through with a fake
    `Intake:` line cheaply: require-intake-line.py denies one that lacks a
    filed issue and evidence, or a `to intake` forward of the ask.
  - `mcp__hearthbot__post_message` or `edit_message` that links a thread
    (`(#cmsg_...)` or `thread=cmsg_...`, outside code) whose latest `state` in
    a `list_threads` result is `blocked` -> DENY unless a qualifying
    `list_events` call on that thread's session appears since the last user
    message (ai-config#6910). Ezra, 2026-12-14, AMR project: the coordinator
    told him two threads "show as waiting, but neither has asked you
    anything" from their thread posts, while both sessions had every call
    refused. The state and the read are both tool data in this transcript, so
    no wording is judged. A linked thread with no listing, or one whose state
    is not `blocked`, passes: nothing shows the post is about a stall.
  - Everything else -> silent. Never emits `allow`.

Keyed to state, not wording: whether the transcript was read is a tool call
in this session's transcript, so the deny is exact, and it fires every time,
not once per turn.

## Limits

It cannot tell whether the session acted on what the transcript showed;
the adversarial reviewer's "Thread nudged without its transcript" section
checks that. A report that calls a thread stalled without linking it, or
before any listing showed it `blocked`, passes; that residue is wording, and
the same reviewer section covers it. A blocked thread that did post a
question still needs the one read before a post names it, since its state
cannot tell a question from refused calls. Any user-text record, a harness
notification included, starts a new turn and clears earlier reads, so a
mid-turn notification can cost one extra read; never a false pass.

ALLOW_UNREAD_THREAD_NUDGE=1 overrides. Run with `--dry-run '<payload json>'`
to see the verdict without acting. Fails open on parse trouble.
"""
import json
import os
import re
import sys

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

OVERRIDE = "ALLOW_UNREAD_THREAD_NUDGE"
MESSAGE_SUFFIX = "mcp__hearthbot__message_thread"
READ_SUFFIX = "list_events"
INTAKE_LINE = re.compile(r"^[ \t>*_-]*Intake:", re.M | re.I)
HARNESS_KINDS = {"system", "result"}
# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
REASON_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages",
                           "no-thread-nudge-without-transcript-read.md")
REASON_FALLBACK = ("[hook: no-thread-nudge-without-transcript-read] Read thread {thread}'s "
                   "transcript with list_events ({where}) before messaging it. "
                   "shared/workflow/status-requests-act.md.")
DECODER = json.JSONDecoder()
# The report half (ai-config#6910).
REPORT_SUFFIXES = ("mcp__hearthbot__post_message", "mcp__hearthbot__edit_message")
REPORT_STATES = {"blocked"}
# `[title](#cmsg_A)`, `(#cmsg_A/cmsg_B)` (A is the thread) or a URL `?thread=cmsg_A`.
THREAD_LINK = re.compile(r"(?:\(#|[?&]thread=)(cmsg_[A-Za-z0-9]+)")
CODE = re.compile(r"```.*?```|`[^`\n]*`", re.S)
REPORT_REASON_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages",
                                  "no-thread-report-without-transcript-read.md")
REPORT_REASON_FALLBACK = ("[hook: no-thread-nudge-without-transcript-read] Read the transcript "
                          "of each blocked thread this post names with list_events before "
                          "reporting on it: {threads}. shared/workflow/status-requests-act.md.")


def norm(session_id):
    """`cse_X` and `session_X` name one session; compare the X."""
    s = str(session_id or "").strip()
    for prefix in ("cse_", "session_"):
        if s.startswith(prefix):
            return s[len(prefix):]
    return s


def _payload():
    args = sys.argv[1:]
    dry = "--dry-run" in args
    pos = [a for a in args if not a.startswith("-")]
    if dry and pos and pos[0].strip().startswith("{"):
        try:
            return json.loads(pos[0]), True
        except ValueError:
            return {}, True
    try:
        p = json.load(sys.stdin)
        return (p if isinstance(p, dict) else {}), dry
    except ValueError:
        return {}, dry


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def _blocks(rec):
    content = (rec.get("message") or {}).get("content", rec.get("content"))
    return content if isinstance(content, list) else []


def _is_user_text(rec):
    if rec.get("type") != "user" and rec.get("role") != "user":
        return False
    content = (rec.get("message") or {}).get("content", rec.get("content"))
    if isinstance(content, str):
        return bool(content.strip())
    return any(isinstance(b, dict) and b.get("type") == "text"
               and (b.get("text") or "").strip() for b in _blocks(rec))


def scan(path):
    """({thread_id: (session, latest state)}, set of sessions read by list_events since the last user text).

    A thread's state is the `state` of the last listing object naming it, or
    None when no listing gave one.
    """
    threads, read = {}, set()
    for rec in transcript_records(path):
        if rec.get("isSidechain"):
            continue
        if _is_user_text(rec):
            read = set()
            continue
        for b in _blocks(rec):
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and str(b.get("name") or "").endswith(READ_SUFFIX):
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                if reads_harness_events(inp.get("kinds")):
                    read.add(norm(inp.get("session_id")))
            elif b.get("type") == "tool_result":
                for text in _strings(b.get("content")):
                    for obj in _json_dicts(text):
                        tid = obj.get("thread_id")
                        if isinstance(tid, str) and obj.get("session_id"):
                            # A result naming the thread without a state (a
                            # get_session read) keeps the last listed state.
                            state = obj.get("state")
                            prior = threads.get(tid, (None, None))[1]
                            threads[tid] = (norm(obj["session_id"]),
                                            str(state).strip().lower() if state else prior)
    return threads, read


def reads_harness_events(kinds):
    """A read counts when it can show the harness notices: kinds absent, or naming system or result."""
    if kinds is None or kinds == [] or kinds == "":
        return True
    names = [kinds] if isinstance(kinds, str) else kinds if isinstance(kinds, list) else []
    return any(str(k).strip().lower() in HARNESS_KINDS for k in names)


def _walk(value):
    if isinstance(value, dict):
        yield value
        for v in value.values():
            yield from _walk(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v)


def _json_dicts(text):
    """Every dict inside each JSON object embedded in text (a brace in a title is fine)."""
    i = text.find("{")
    while i != -1:
        try:
            value, end = DECODER.raw_decode(text, i)
        except ValueError:
            i = text.find("{", i + 1)
            continue
        yield from _walk(value)
        i = text.find("{", end)


def decide(payload):
    if os.environ.get(OVERRIDE):
        return None
    tool = str(payload.get("tool_name") or "")
    inp = payload.get("tool_input")
    path = payload.get("transcript_path") or ""
    if not isinstance(inp, dict) or not isinstance(path, str) or not os.path.isfile(path):
        return None
    if tool.endswith(MESSAGE_SUFFIX):
        return _nudge(inp, path)
    if tool.endswith(REPORT_SUFFIXES):
        return _report(inp, path)
    return None


def _nudge(inp, path):
    """A message_thread needs a read of its target's session."""
    if INTAKE_LINE.search("\n".join(_strings(inp))):
        return None
    thread_id = str(inp.get("thread_id") or "").strip()
    if not thread_id:
        return None
    threads, read = scan(path)
    session = threads.get(thread_id, (None, None))[0]
    if session and session in read:
        return None
    where = (f"its session (session_{session})" if session else
             "its session (no list_threads result in this transcript "
             "maps the thread to one yet)")
    return reason(REASON_FILE, REASON_FALLBACK).replace("{thread}", thread_id).replace(
        "{where}", where)


def _report(inp, path):
    """A user-visible post linking a thread a listing showed blocked needs a read of its session."""
    text = "\n".join(_strings(inp))
    linked = list(dict.fromkeys(THREAD_LINK.findall(CODE.sub(" ", text))))
    if not linked:
        return None
    threads, read = scan(path)
    unread = [f"{tid} (session_{threads[tid][0]})" for tid in linked
              if tid in threads and threads[tid][1] in REPORT_STATES
              and threads[tid][0] not in read]
    if not unread:
        return None
    return reason(REPORT_REASON_FILE, REPORT_REASON_FALLBACK).replace(
        "{threads}", ", ".join(unread))


def reason(path, fallback):
    """The deny text, read from path; fallback if it cannot be read."""
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError as exc:
        print(f"no-thread-nudge-without-transcript-read: cannot read {path} ({exc}); "
              "using the short message", file=sys.stderr)
        return fallback


def main():
    try:
        payload, dry = _payload()
        reason = decide(payload) if payload else None
    except Exception:
        return 0
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse"}}
    if reason:
        out["hookSpecificOutput"]["permissionDecision"] = "deny"
        out["hookSpecificOutput"]["permissionDecisionReason"] = reason
        print(json.dumps(out))
    elif dry:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
