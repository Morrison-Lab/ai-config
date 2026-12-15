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
  - Everything else -> silent. Never emits `allow`.

Keyed to state, not wording: whether the transcript was read is a tool call
in this session's transcript, so the deny is exact, and it fires every time,
not once per turn.

## Limits

It cannot tell whether the session acted on what the transcript showed;
the adversarial reviewer's "Thread nudged without its transcript" section
checks that. A report in `post_message` that calls a thread stalled is
wording, so no hook here judges it. Any user-text record, a harness
notification included, starts a new turn and clears earlier reads, so a
mid-turn notification can cost one extra read; never a false pass.

ALLOW_UNREAD_THREAD_NUDGE=1 overrides. Run with `--dry-run '<payload json>'`
to see the verdict without acting. Fails open on parse trouble.
"""
import json
import os
import re
import sys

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


def scan(path, thread_id):
    """(session of thread_id or None, set of sessions read by list_events since the last user text)."""
    session, read = None, set()
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict) or rec.get("isSidechain"):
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
                            if obj.get("thread_id") == thread_id and obj.get("session_id"):
                                session = norm(obj["session_id"])
    return session, read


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
    if not str(payload.get("tool_name") or "").endswith(MESSAGE_SUFFIX):
        return None
    inp = payload.get("tool_input")
    if not isinstance(inp, dict):
        return None
    if INTAKE_LINE.search("\n".join(_strings(inp))):
        return None
    thread_id = str(inp.get("thread_id") or "").strip()
    path = payload.get("transcript_path") or ""
    if not thread_id or not isinstance(path, str) or not os.path.isfile(path):
        return None
    session, read = scan(path, thread_id)
    if session and session in read:
        return None
    where = (f"its session (session_{session})" if session else
             "its session (no list_threads result in this transcript "
             "maps the thread to one yet)")
    return reason().replace("{thread}", thread_id).replace("{where}", where)


def reason():
    """The deny text, read from REASON_FILE; REASON_FALLBACK if it cannot be read."""
    try:
        with open(REASON_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError as exc:
        print(f"no-thread-nudge-without-transcript-read: cannot read {REASON_FILE} ({exc}); "
              "using the short message", file=sys.stderr)
        return REASON_FALLBACK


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
