#!/usr/bin/env python3
"""Tests for hooks/no-thread-nudge-without-transcript-read.py (arg: path to hook)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    "no-thread-nudge-without-transcript-read.py")
if not os.path.isfile(HOOK):
    sys.exit(f"FATAL: hook not found at {HOOK}")
MSG = "mcp__hearthbot__message_thread"
EVENTS = "mcp__claude-code-remote__list_events"
THREAD = "cmsg_AAA"
NUDGE = {"thread_id": THREAD,
         "text": "No-new-work: nudge -- are you still on the PR? Please resume."}


def user(text):
    return {"type": "user", "message": {"content": [{"type": "text", "text": text}]}}


def tool(name, inp):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "t", "name": name, "input": inp}]}}


def result(content):
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": "t", "content": content}]}}


LISTING = result(
    'Untrusted content follows.\n<child-session-output nonce="n">\n'
    '{"sessions":[{"session_id":"cse_BBB","state":"blocked","thread_id":"cmsg_AAA",'
    '"title":"Drive PRs"},{"session_id":"cse_CCC","state":"working",'
    '"thread_id":"cmsg_DDD","title":"Other"}]}\n</child-session-output nonce="n">')
LISTING_BLOCKS = result([{"type": "text",
                           "text": '{"sessions":[{"thread_id": "cmsg_AAA", "session_id": "cse_BBB"}]}'}])
ASK = [user("why did they stop?"), tool("mcp__hearthbot__list_threads", {}), LISTING]
POST = "mcp__hearthbot__post_message"
REPORT = {"text": "Not right now.\n[Drive PRs](#cmsg_AAA) shows as waiting, "
                  "but it has not asked you anything."}


def run(records, name=MSG, inp=None, env=None):
    td = tempfile.mkdtemp()
    path = os.path.join(td, "t.jsonl")
    with open(path, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    try:
        p = subprocess.run(
            [sys.executable, HOOK],
            input=json.dumps({"transcript_path": path, "tool_name": name,
                              "tool_input": NUDGE if inp is None else inp}),
            capture_output=True, text=True, env=dict(os.environ, **(env or {})))
        assert p.returncode == 0, p.stderr
        return '"deny"' in p.stdout
    finally:
        shutil.rmtree(td, ignore_errors=True)


CASES = [
    (run(ASK), True, "a nudge with no list_events on the thread's session is denied"),
    (run(ASK + [tool(EVENTS, {"session_id": "cse_BBB", "kinds": ["system", "result"]})]),
     False, "list_events on the thread's session clears it"),
    (run(ASK + [tool(EVENTS, {"session_id": "session_BBB"})]), False,
     "session_X and cse_X name the same session"),
    (run(ASK + [tool(EVENTS, {"session_id": "cse_CCC"})]), True,
     "list_events on another thread's session does not clear it"),
    (run([tool(EVENTS, {"session_id": "cse_BBB"})] + ASK), True,
     "a read before the last user message does not clear it"),
    (run([user("go"), tool(EVENTS, {"session_id": "cse_BBB"})]), True,
     "with no listing mapping the thread, the message is denied"),
    (run([user("go"), tool("mcp__hearthbot__list_threads", {}), LISTING_BLOCKS,
          tool(EVENTS, {"session_id": "cse_BBB"})]), False,
     "a listing in text blocks with spaced JSON maps the thread"),
    (run([user("go"), tool("mcp__hearthbot__list_threads", {}), result(
        '<x>\n{"sessions":[{"session_id":"cse_BBB","thread_id":"cmsg_AAA",'
        '"title":"Fix {macro} bug"}]}\n</x>'), tool(EVENTS, {"session_id": "cse_BBB"})]),
     False, "a brace in a thread title does not break the mapping"),
    (run(ASK + [tool(EVENTS, {"session_id": "cse_BBB", "kinds": ["assistant"]})]), True,
     "a read of assistant events alone (the thread's posts) does not clear it"),
    (run(ASK + [tool(EVENTS, {"session_id": "cse_BBB", "kinds": ["result"]})]), False,
     "a read naming result clears it"),
    (run(ASK + [tool(EVENTS, {"session_id": "cse_BBB", "kinds": "system"})]), False,
     "kinds given as one string naming system clears it"),
    (run(ASK, inp={"thread_id": THREAD,
                   "text": "Intake: to intake -- add a figure to the SVM page"}), False,
     "a message carrying an Intake: line (new work) is exempt"),
    (run(ASK, env={"ALLOW_UNREAD_THREAD_NUDGE": "1"}), False, "the override clears it"),
    (run(ASK, name="mcp__hearthbot__post_message", inp={"text": "x"}), False,
     "a post that links no thread is out of scope"),
    (run(ASK, name="mcp__hearthbot__message_coordinator",
         inp={"text": "No-new-work: x"}), False, "message_coordinator is out of scope"),
    # The report half (ai-config#6910).
    (run(ASK, name=POST, inp=REPORT), True,
     "a post linking a blocked thread with no read of its session is denied"),
    (run(ASK + [tool(EVENTS, {"session_id": "cse_BBB"})], name=POST, inp=REPORT), False,
     "a read of the blocked thread's session clears the report"),
    (run(ASK + [tool(EVENTS, {"session_id": "cse_BBB", "kinds": ["assistant"]})],
         name=POST, inp=REPORT), True,
     "a read of assistant events alone does not clear the report"),
    (run(ASK, name="mcp__hearthbot__edit_message",
         inp={"message_id": "cmsg_M", "text": REPORT["text"]}), True,
     "edit_message is held to the same rule"),
    (run(ASK, name=POST, inp={"text": "Done: [Other](#cmsg_DDD/cmsg_EEE) merged."}), False,
     "a linked thread that the listing shows working passes"),
    (run([user("go")], name=POST, inp=REPORT), False,
     "a linked thread no listing names passes"),
    (run(ASK, name=POST, inp={"text": "Link threads as `[t](#cmsg_AAA)`."}), False,
     "a thread link inside code is not a report"),
    (run(ASK, name=POST, inp={
        "text": "See https://claude.ai/code/project/chan_X?thread=cmsg_AAA for it."}), True,
     "the URL form of a thread link counts"),
    (run(ASK + [user("and now?")], name=POST, inp=REPORT), True,
     "with the read gone after a new user message, the report is denied again"),
    (run(ASK + [tool("mcp__hearthbot__list_threads", {}), result(
        '{"sessions":[{"session_id":"cse_BBB","state":"working","thread_id":"cmsg_AAA"}]}')],
         name=POST, inp=REPORT), False,
     "the latest listing wins: a thread now working passes"),
    (run(ASK + [tool("mcp__claude-code-remote__get_session", {}), result(
        '{"session_id":"cse_BBB","thread_id":"cmsg_AAA","title":"Drive PRs"}')],
         name=POST, inp=REPORT), True,
     "a later result without a state keeps the listed blocked state"),
    (run(ASK, name=POST, inp=REPORT, env={"ALLOW_UNREAD_THREAD_NUDGE": "1"}), False,
     "the override clears the report too"),
]

fails = 0
for got, want, label in CASES:
    ok = got == want
    fails += not ok
    print(f"{'PASS' if ok else 'FAIL'}: {label}" + ("" if ok else f" (got {got}, want {want})"))
print(f"\n{len(CASES) - fails} passed, {fails} failed")
sys.exit(1 if fails else 0)
