import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

HOOK = (
    sys.argv[1]
    if len(sys.argv) > 1
    else os.path.join(os.path.dirname(__file__), "require-stopping-point.py")
)

import importlib.util
_spec = importlib.util.spec_from_file_location("subject", HOOK)
subject = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(subject)

_LIB = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "scripts", "lib")
)
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

from stopping_point_test_support import (  # noqa: E402
    has_warning,
    make_test_env,
    streamed_chunks_transcript,
)

_has_warning = has_warning


def run(text, tmpdir=None, raw_lines=None, key_name="transcript_path", env=None):
    if tmpdir is None:
        tmpdir = tempfile.mkdtemp()
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        if raw_lines is not None:
            for l in raw_lines:
                f.write(l + "\n")
        else:
            f.write(
                json.dumps(
                    {
                        "type": "assistant",
                        "message": {"content": [{"type": "text", "text": text}]},
                    }
                )
                + "\n"
            )
    res = subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps({key_name: path}),
        text=True,
        capture_output=True,
        env=make_test_env(tmpdir, env),
    )
    os.unlink(path)
    assert res.returncode == 0, f"Hook exited with code {res.returncode}: {res.stderr}"
    return _has_warning(res.stdout)


def run_direct_payload(payload, env=None, tmpdir=None):
    if tmpdir is None:
        tmpdir = tempfile.mkdtemp()
    res = subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        env=make_test_env(tmpdir, env),
    )
    assert res.returncode == 0, f"Hook exited with code {res.returncode}: {res.stderr}"
    return _has_warning(res.stdout)


def reply_transcript(reply_text, narration_text=None, env=None):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        blocks = []
        if narration_text:
            blocks.append({"type": "text", "text": narration_text})
        blocks.append(
            {
                "type": "tool_use",
                "name": "mcp__chat__reply",
                "input": {"text": reply_text},
            }
        )
        f.write(
            json.dumps({"type": "assistant", "message": {"content": blocks}})
            + "\n"
        )
    tmpdir = tempfile.mkdtemp()
    res = subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps({"transcript_path": path}),
        text=True,
        capture_output=True,
        env=make_test_env(tmpdir, env),
    )
    os.unlink(path)
    assert res.returncode == 0, f"Hook exited with code {res.returncode}: {res.stderr}"
    return _has_warning(res.stdout)


cases = [
    ("Completed the checks.", True),
    ("Completed the checks.\n\n**Stopping Point**: Clean stopping point reached.", True),
    ("Completed the checks.\n\n**Stopping Point**: Clean stopping point reached --- session done.", False),
    ("Completed the task.\n\n- **Stopping Point**: Clean stopping point reached --- session done.", False),
    ("Indented list:\n  - **Stopping Point**: Clean stopping point reached --- session done.", False),
    ("Colon inside bold:\n**Stopping Point:** Clean stopping point reached --- session done.", False),
    ("### Stopping Point: Clean stopping point reached --- session done.", False),
    ("**Stopping Point**: Not a clean stopping point / work remains queued: finish X.", True),
    ("**Stopping Point**: Not a clean stopping point / work remains queued: session not done; finish X.", False),
    ("**Stopping Point**: Not clean --- CI is still running.", True),
    ("**Stopping Point**: Not clean --- session not done; CI is still running.", False),
    ("**Stopping Point**: Clean stopping point reached --- session done; UMS executed; no follow-up items pending.", False),
    ("**Stopping Point**: Not a clean stopping point / work remains queued: session not done; PR #123 is waiting on CI.", False),
    ("**Stopping Point**: Clean stopping point reached.\n\nThe session is done; UMS was run and all follow-ups are filed.", False),
    ("**Stopping Point**: Not a clean stopping point / work remains queued:\n\nSession not done; PR #4136 is waiting on CI.", False),
    ("**Stopping Point**: Clean stopping point reached.\n\n## Next Steps\nSession done.", True),
    ("**Stopping Point**: Clean stopping point reached.\n\n- Next item: session done.", True),
    ("**Stopping Point**: Clean stopping point reached.\n\n* Next item: session done.", True),
    ("**Stopping Point**: Clean stopping point reached.\n\n+ Next item: session done.", True),
    ("**Stopping Point**: Clean stopping point reached.\n\n1. Next item: session done.", True),
    ("This PR adds a hook that requires text like `**Stopping Point**: Clean stopping point reached --- session done` in every final reply.", True),
    ("Discussion of rule:\n```\n**Stopping Point**: Clean stopping point reached --- session done\n```\nStill working on task.", True),
    ("Discussion of rule:\n```markdown\n**Stopping Point**: Clean stopping point reached --- session done\n```\nDone with task.\n\n**Stopping Point**: Clean stopping point reached --- session done.", False),
    ("**Stopping Point**: Cleanup pending, more work needed.", True),
    ("To open a fence type ``` on its own line.\n\n**Stopping Point**: Clean stopping point reached --- session done\n\n```\ncode\n```", False),
    ("Don't write a bare declaration like this:\n```\n**Stopping Point**: Clean stopping point reached --- session done\n```\nI have not actually finished; more work remains.\n\nAlso, here's a separate unrelated snippet I was about to show:\n```\n", True),
    ("```\n**Stopping Point**: Clean stopping point reached --- session done\n```\n```\n", True),
    # ai-config#3748: unterminated fence must not swallow subsequent declaration
    ("Snippet below:\n```python\nprint(1)\n\n**Stopping Point**: Clean stopping point reached --- session done.", False),
    # ai-config#3748: 4-backtick fence wrapping 3-backtick fence
    ("Code sample:\n````markdown\n```\n**Stopping Point**: Clean stopping point reached --- session done\n```\n````\nStill working.", True),
]

failed = 0
for text, expected in cases:
    got = run(text)
    status = "PASS" if got == expected else "FAIL"
    print(status, repr(text.splitlines()[0]))
    if got != expected:
        failed += 1

# Test per-line transcript error resilience (blank/malformed lines before assistant reply)
raw = [
    "",
    "malformed json {",
    json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "Completed the checks. No declaration here."}]}}),
]
got_resilient = run("", raw_lines=raw)
if not got_resilient:
    print("FAIL per-line transcript resilience (did not block when declaration was missing)")
    failed += 1
else:
    print("PASS per-line transcript resilience on malformed lines")

# Test fail-safe / sentinel retry on identical text
tmp = tempfile.mkdtemp()
blocked_first = run("Missing stopping point.", tmpdir=tmp)
blocked_second = run("Missing stopping point.", tmpdir=tmp)
if not (blocked_first is True and blocked_second is False):
    print("FAIL sentinel retry behavior")
    failed += 1
else:
    print("PASS sentinel retry allows next attempt")

# Alternative transcript payload keys
for key in ("transcriptPath", "transcript", "history_file"):
    got = run("Missing declaration.", key_name=key)
    if got:
        print(f"PASS payload key '{key}' resolves transcript correctly")
    else:
        print(f"FAIL payload key '{key}' failed to trigger block")
        failed += 1

# Reply-tool visibility tests (ai-config#3798 / #3804)
CLEAN_DECL = "**Stopping Point**: Clean stopping point reached --- session done; UMS executed; no follow-up items pending."
MISSING_DECL = "Completed the task successfully without a stopping point."

if reply_transcript(CLEAN_DECL):
    print("FAIL: reply-tool payload with clean stopping point blocked")
    failed += 1
else:
    print("PASS: reply-tool payload with clean stopping point passes")

if not reply_transcript(MISSING_DECL):
    print("FAIL: reply-tool payload missing stopping point did not block")
    failed += 1
else:
    print("PASS: reply-tool payload missing stopping point blocks")

if reply_transcript(CLEAN_DECL, narration_text=MISSING_DECL):
    print("FAIL: clean reply-tool payload blocked when narration lacked stopping point")
    failed += 1
else:
    print("PASS: delivered clean reply-tool wins over narration missing stopping point")

if not reply_transcript(MISSING_DECL, narration_text=CLEAN_DECL):
    print("FAIL: reply-tool missing stopping point did not block when narration had clean declaration")
    failed += 1
else:
    print("PASS: undelivered narration with stopping point does not save missing reply-tool declaration")

# The transcript lags the final message (ai-config#2500)
def lagging_transcript(entry, final):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "t.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "assistant",
                                "message": {"content": [entry]}}) + "\n")
        return run_direct_payload(
            {"transcript_path": path, "last_assistant_message": final})


OLD_REPLY = {"type": "text", "text": MISSING_DECL}
OLD_CLEAN = {"type": "text", "text": CLEAN_DECL}
TOOL_CLEAN = {"type": "tool_use", "name": "mcp__chat__reply",
              "input": {"text": CLEAN_DECL}}
for entry, final, want, label in (
    (OLD_REPLY, CLEAN_DECL, False, "final message beats a lagging transcript"),
    (OLD_CLEAN, MISSING_DECL, True, "an earlier declaration does not count"),
    (OLD_CLEAN, "  ", False, "a blank final message falls back"),
    (TOOL_CLEAN, MISSING_DECL, False, "a reply-tool post beats narration"),
):
    if lagging_transcript(entry, final) != want:
        print(f"FAIL: {label}")
        failed += 1
    else:
        print(f"PASS: {label}")

# Direct payload tests
direct_cases = [
    ({"reply": CLEAN_DECL}, False, "direct reply field with clean stopping point passes"),
    ({"reply": MISSING_DECL}, True, "direct reply field missing stopping point blocks"),
    ({"last_assistant_message": CLEAN_DECL}, False, "direct last_assistant_message field passes"),
    ({"last_assistant_message": MISSING_DECL}, True, "direct last_assistant_message field missing blocks"),
    (
        {"message": {"content": [{"type": "text", "text": CLEAN_DECL}]}},
        False,
        "direct message object with text passes",
    ),
    (
        {"message": {"content": [{"type": "text", "text": MISSING_DECL}]}},
        True,
        "direct message object with missing text blocks",
    ),
    (
        {
            "message": {
                "content": [
                    {"type": "text", "text": MISSING_DECL},
                    {"type": "tool_use", "name": "mcp__chat__reply", "input": {"text": CLEAN_DECL}},
                ]
            }
        },
        False,
        "direct message narration missing + clean reply-tool passes",
    ),
    (
        {
            "message": {
                "content": [
                    {"type": "text", "text": CLEAN_DECL},
                    {"type": "tool_use", "name": "mcp__chat__reply", "input": {"text": MISSING_DECL}},
                ]
            }
        },
        True,
        "direct message narration clean + missing reply-tool blocks",
    ),
    (
        {
            "message": {
                "content": [
                    {"type": "text", "text": "Work completed.\n\n**Stopping Point**: Clean stopping point reached --- "},
                    {"type": "text", "text": "session done; UMS executed; no follow-up items pending."},
                ]
            }
        },
        False,
        "direct message with declaration split across text blocks passes",
    ),
    (
        {
            "message": {
                "content": [
                    {"type": "text", "text": "Work completed.\n\n**Stopping Point**: Incomplete draft --- "},
                    {"type": "text", "text": "session not completed without clean stopping point."},
                ]
            }
        },
        True,
        "direct message with split text blocks missing declaration blocks",
    ),
]

for payload, expected, label in direct_cases:
    got = run_direct_payload(payload)
    if got == expected:
        print(f"PASS {label}")
    else:
        print(f"FAIL {label} (expected block={expected}, got {got})")
        failed += 1

def multi_turn_transcript(turn1_reply, turn2_text, env=None):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps({"type": "user", "message": {"content": "do turn 1"}}) + "\n")
        f.write(json.dumps({
            "type": "assistant",
            "message": {"content": [{
                "type": "tool_use",
                "name": "mcp__chat__reply",
                "input": {"text": turn1_reply},
            }]},
        }) + "\n")
        f.write(json.dumps({"type": "user", "message": {"content": "do turn 2"}}) + "\n")
        f.write(json.dumps({
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": turn2_text}]},
        }) + "\n")
    tmpdir = tempfile.mkdtemp()
    res = subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps({"transcript_path": path}),
        text=True,
        capture_output=True,
        env=make_test_env(tmpdir, env),
    )
    os.unlink(path)
    assert res.returncode == 0, f"Hook exited with code {res.returncode}: {res.stderr}"
    return _has_warning(res.stdout)

# Multi-turn test: turn 1 reply-tool state must not leak into turn 2 plain-text
if not multi_turn_transcript(CLEAN_DECL, MISSING_DECL):
    print("FAIL: turn 2 plain-text missing stopping point did not warn after turn 1 used reply-tool")
    failed += 1
else:
    print("PASS: turn 2 plain-text missing stopping point warns after turn 1 reply-tool")

if multi_turn_transcript(MISSING_DECL, CLEAN_DECL):
    print("FAIL: turn 2 plain-text clean stopping point warned because turn 1 reply-tool lacked declaration")
    failed += 1
else:
    print("PASS: turn 2 plain-text clean stopping point passes despite turn 1 reply-tool lacking declaration")


def tool_result_transcript(reply_text, env=None):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps({"type": "user", "message": {"content": "do task"}}) + "\n")
        f.write(json.dumps({
            "type": "assistant",
            "message": {"content": [{
                "type": "tool_use",
                "name": "mcp__chat__reply",
                "input": {"text": reply_text},
            }]},
        }) + "\n")
        f.write(json.dumps({
            "type": "user",
            "message": {"content": [{"type": "tool_result", "tool_use_id": "call_1", "content": "delivered"}]},
        }) + "\n")
    tmpdir = tempfile.mkdtemp()
    res = subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps({"transcript_path": path}),
        text=True,
        capture_output=True,
        env=make_test_env(tmpdir, env),
    )
    os.unlink(path)
    assert res.returncode == 0, f"Hook exited with code {res.returncode}: {res.stderr}"
    return _has_warning(res.stdout)


if not tool_result_transcript(MISSING_DECL):
    print("FAIL: reply-tool followed by tool_result did not warn when declaration was missing")
    failed += 1
else:
    print("PASS: reply-tool followed by tool_result warns when declaration is missing")

if tool_result_transcript(CLEAN_DECL):
    print("FAIL: reply-tool followed by tool_result warned despite clean declaration")
    failed += 1
else:
    print("PASS: reply-tool followed by tool_result passes when declaration is present")


def meta_mid_turn_transcript(reply_text):
    """A loaded skill body arrives mid-turn as a `type: "user"` entry with
    `isMeta: true`, AFTER the reply-tool already delivered the final content
    and with no further reply-tool call afterward. It must not be treated as
    a new user turn -- doing so wipes the delivered reply the same way a real
    turn 2 legitimately would (ai-config#3860)."""
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps({"type": "user", "message": {"content": "do task"}}) + "\n")
        f.write(json.dumps({
            "type": "assistant",
            "message": {"content": [{
                "type": "tool_use",
                "name": "mcp__chat__reply",
                "input": {"text": reply_text},
            }]},
        }) + "\n")
        f.write(json.dumps({
            "type": "user",
            "isMeta": True,
            "sourceToolUseID": "toolu_x",
            "message": {
                "role": "user",
                "content": [{
                    "type": "text",
                    "text": "Base directory for this skill: ...\\skills\\mwc\n"
                            "... https://github.com/Morrison-Lab/ai-config/issues/3021 ...",
                }],
            },
        }) + "\n")
        f.write(json.dumps({
            "type": "assistant",
            "message": {"content": [{
                "type": "tool_use", "name": "Bash", "input": {"command": "echo hi"},
            }]},
        }) + "\n")
    tmpdir = tempfile.mkdtemp()
    res = subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps({"transcript_path": path}),
        text=True,
        capture_output=True,
        env=make_test_env(tmpdir),
    )
    os.unlink(path)
    assert res.returncode == 0, f"Hook exited with code {res.returncode}: {res.stderr}"
    return _has_warning(res.stdout)


if meta_mid_turn_transcript(CLEAN_DECL):
    print(
        "FAIL: reply-tool delivery with a clean declaration warned after a "
        "mid-turn skill load (isMeta) (ai-config#3860)"
    )
    failed += 1
else:
    print(
        "PASS: reply-tool delivery with a clean declaration survives a "
        "mid-turn skill load (isMeta)"
    )

# The discriminating case: a MISSING declaration must still be caught after
# a mid-turn skill load. If the isMeta entry is (wrongly) treated as a new
# user turn, it wipes `saw_reply_tool`/`last_reply`, the trailing tool-only
# assistant entry sets nothing, and `extract_text_from_payload` returns "" --
# which the hook reads as "nothing to check" rather than "no declaration",
# so the miss silently produces NO warning instead of the warning it should.
if not meta_mid_turn_transcript(MISSING_DECL):
    print(
        "FAIL: reply-tool delivery missing its declaration did not warn "
        "after a mid-turn skill load (isMeta) -- the load silently erased "
        "the missing-declaration signal (ai-config#3860)"
    )
    failed += 1
else:
    print(
        "PASS: reply-tool delivery missing its declaration still warns "
        "after a mid-turn skill load (isMeta)"
    )


def scheduled_continuation_transcript(reply_text, env=None):
    """A scheduled check-in continuation (ScheduleWakeup/cron fire, via a
    queue enqueue/dequeue pair) ALSO arrives as `isMeta: true`, but with no
    `sourceToolUseID`. Unlike a loaded skill's body it IS a genuine new
    turn, so it MUST reset the accumulated reply -- an old turn's
    (missing-declaration) reply-tool content must not leak past it into a
    later turn that said nothing at all (ai-config#3860 coordinator review
    finding). See scripts/lib/transcript_meta.py for the transcript
    survey."""
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps({"type": "user", "message": {"content": "do task"}}) + "\n")
        f.write(json.dumps({
            "type": "assistant",
            "message": {"content": [{
                "type": "tool_use",
                "name": "mcp__chat__reply",
                "input": {"text": reply_text},
            }]},
        }) + "\n")
        f.write(json.dumps({
            "type": "user",
            "isMeta": True,
            "promptId": "p1",
            "promptSource": "sdk",
            "message": {
                "role": "user",
                "content": "Scheduled check-in: continue the task.",
            },
        }) + "\n")
        f.write(json.dumps({
            "type": "assistant",
            "message": {"content": [{
                "type": "tool_use", "name": "Bash", "input": {"command": "echo hi"},
            }]},
        }) + "\n")
    tmpdir = tempfile.mkdtemp()
    res = subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps({"transcript_path": path}),
        text=True,
        capture_output=True,
        env=make_test_env(tmpdir, env),
    )
    os.unlink(path)
    assert res.returncode == 0, f"Hook exited with code {res.returncode}: {res.stderr}"
    return _has_warning(res.stdout)


if scheduled_continuation_transcript(MISSING_DECL):
    print(
        "FAIL: an old turn's missing-declaration reply-tool content leaked "
        "past a scheduled check-in continuation (isMeta, no "
        "sourceToolUseID) into a later turn that said nothing at all "
        "(ai-config#3860)"
    )
    failed += 1
else:
    print(
        "PASS: a scheduled check-in continuation (isMeta, no "
        "sourceToolUseID) opens a new turn, expiring an old turn's "
        "missing-declaration reply exactly as a real user message would"
    )

# Streamed chunks test cases (ai-config#2500)


# Test 1: Declaration split across chunk boundary (#2500)
split_chunks = [
    "Here is the final summary of the work done.\n\n**Stopping Point**: Clean stopping point reached --- ",
    "session done; UMS executed; no follow-up items pending.",
]
if streamed_chunks_transcript(split_chunks):
    print("FAIL: streamed chunks with declaration split across chunk boundary warned (#2500)")
    failed += 1
else:
    print("PASS: streamed chunks with declaration split across chunk boundary passes (#2500)")

# Test 2: Streamed chunks with cumulative updates
cumulative_chunks = [
    "Completed task.",
    "Completed task.\n\n**Stopping Point**: Clean stopping point reached --- session done.",
]
if streamed_chunks_transcript(cumulative_chunks, cumulative=True):
    print("FAIL: streamed chunks with cumulative update warned (#2500)")
    failed += 1
else:
    print("PASS: streamed chunks with cumulative update passes (#2500)")

# Test 2b: Assistant cumulative update where final snapshot removes declaration warns
cumulative_removal_chunks = [
    "Completed task.\n\n**Stopping Point**: Clean stopping point reached --- session done.",
    "Completed task without declaration.",
]
if not streamed_chunks_transcript(cumulative_removal_chunks, cumulative=True):
    print("FAIL: assistant cumulative snapshot removing declaration did not warn (replacement not exercised)")
    failed += 1
else:
    print("PASS: assistant cumulative snapshot removing declaration warns")

# Test 3: Declaration in first chunk, trailing prose in second chunk
trailing_chunks = [
    "Completed task.\n\n**Stopping Point**: Clean stopping point reached --- session done.\n",
    "\nHave a great day!",
]
if streamed_chunks_transcript(trailing_chunks):
    print("FAIL: declaration in first chunk with trailing chunk warned (#2500)")
    failed += 1
else:
    print("PASS: declaration in first chunk with trailing chunk passes (#2500)")

# Test 4: Streamed chunks missing declaration entirely
missing_chunks = [
    "Here is the answer to your question.\n",
    "Nothing is left for you to do.",
]
if not streamed_chunks_transcript(missing_chunks):
    print("FAIL: streamed chunks missing declaration did not warn (#2500)")
    failed += 1
else:
    print("PASS: streamed chunks missing declaration warns (#2500)")

# Test 5: Delta fragments where second chunk starts with first chunk text (Copilot review finding)
asterisk_delta_chunks = [
    "*",
    "*Stopping Point**: Clean stopping point reached --- session done.",
]
if streamed_chunks_transcript(asterisk_delta_chunks):
    print("FAIL: assistant delta fragments starting with first chunk text lost asterisk")
    failed += 1
else:
    print("PASS: assistant delta fragments starting with first chunk text preserve all text")

asterisk_model_chunks = [
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_star",
        "content": "*",
    }),
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_star",
        "content": "*Stopping Point**: Clean stopping point reached --- session done.",
    }),
]
if run("", raw_lines=asterisk_model_chunks):
    print("FAIL: MODEL delta fragments starting with first chunk text lost asterisk")
    failed += 1
else:
    print("PASS: MODEL delta fragments starting with first chunk text preserve all text")

# Test 5b: MODEL cumulative update tests (passes when final snapshot has declaration, warns when removed)
model_cumulative_pass_chunks = [
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_cum_1",
        "cumulative": True,
        "content": "Work in progress...",
    }),
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_cum_1",
        "cumulative": True,
        "content": "Completed task.\n\n**Stopping Point**: Clean stopping point reached --- session done.",
    }),
]
if run("", raw_lines=model_cumulative_pass_chunks):
    print("FAIL: MODEL cumulative update warned")
    failed += 1
else:
    print("PASS: MODEL cumulative update passes")

model_cumulative_warn_chunks = [
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_cum_2",
        "cumulative": True,
        "content": "Completed task.\n\n**Stopping Point**: Clean stopping point reached --- session done.",
    }),
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_cum_2",
        "cumulative": True,
        "content": "Completed task without declaration.",
    }),
]
if not run("", raw_lines=model_cumulative_warn_chunks):
    print("FAIL: MODEL cumulative snapshot removing declaration did not warn (replacement not exercised)")
    failed += 1
else:
    print("PASS: MODEL cumulative snapshot removing declaration warns")

# Test 6: User-shaped isMeta harness event between same-ID fragments does not reset accumulated reply (Copilot review finding)
harness_interleaved_chunks = [
    json.dumps({
        "type": "user",
        "message": {"content": "do task"},
    }),
    json.dumps({
        "type": "assistant",
        "message": {
            "id": "msg_interleaved_1",
            "content": [{"type": "text", "text": "**Stopping Point**: Clean stopping point reached --- "}],
        },
    }),
    json.dumps({
        "type": "user",
        "isMeta": True,
        "content": "[SYSTEM NOTIFICATION: Hook execution completed]",
    }),
    json.dumps({
        "type": "assistant",
        "message": {
            "id": "msg_interleaved_1",
            "content": [{"type": "text", "text": "session done; UMS executed; no follow-up items pending."}],
        },
    }),
]
if run("", raw_lines=harness_interleaved_chunks):
    print("FAIL: harness isMeta event interleaved between same-ID fragments reset reply and caused false warning")
    failed += 1
else:
    print("PASS: harness isMeta event interleaved between same-ID fragments preserves reply")


# Conversational question-answering final replies (ai-config#4308)
qa_reply_without_decl = (
    "The branch was already auto-deleted on merge.\n"
    "We encountered proxy denials earlier.\n\n"
    "Nothing is left for you to do."
)
if not run(qa_reply_without_decl):
    print("FAIL: conversational question-answering reply without stopping point did not warn (#4308)")
    failed += 1
else:
    print("PASS: conversational question-answering reply without stopping point warns (#4308)")

qa_reply_with_decl = (
    "The branch was already auto-deleted on merge.\n"
    "We encountered proxy denials earlier.\n\n"
    "Nothing is left for you to do.\n\n"
    "**Stopping Point**: Clean stopping point reached --- session done; UMS executed; no follow-up items pending."
)
if run(qa_reply_with_decl):
    print("FAIL: conversational question-answering reply with clean stopping point warned (#4308)")
    failed += 1
else:
    print("PASS: conversational question-answering reply with clean stopping point passes (#4308)")

# Regression test: Different message.id sequence (msg_prior with declaration, msg_final without declaration)
diff_msg_id_transcript = [
    json.dumps({
        "type": "assistant",
        "message": {
            "id": "msg_prior",
            "content": [{"type": "text", "text": "Task complete.\n\n**Stopping Point**: Clean stopping point reached --- session done."}],
        },
    }),
    json.dumps({
        "type": "assistant",
        "message": {
            "id": "msg_final",
            "content": [{"type": "text", "text": "By the way, here is some follow-up info."}],
        },
    }),
]
if not run("", raw_lines=diff_msg_id_transcript):
    print("FAIL: different message.id sequence without stopping point did not warn")
    failed += 1
else:
    print("PASS: different message.id sequence without stopping point warns")

diff_msg_id_clean_transcript = [
    json.dumps({
        "type": "assistant",
        "message": {
            "id": "msg_prior",
            "content": [{"type": "text", "text": "Task complete."}],
        },
    }),
    json.dumps({
        "type": "assistant",
        "message": {
            "id": "msg_final",
            "content": [{"type": "text", "text": "Final response.\n\n**Stopping Point**: Clean stopping point reached --- session done."}],
        },
    }),
]
if run("", raw_lines=diff_msg_id_clean_transcript):
    print("FAIL: different message.id sequence with stopping point warned")
    failed += 1
else:
    print("PASS: different message.id sequence with stopping point passes")

# Regression test: Gemini / Antigravity transcript with tool_calls boundary
# Uses same-ID text fragments separated by a tool-call-only MODEL record, with no intervening
# USER_INPUT reset, so that disabling the has_tool_calls guard fails the test.
gemini_tool_boundary_transcript = [
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_tc_1",
        "content": "Initial step.\n\n**Stopping Point**: Clean stopping point reached --- session done.",
    }),
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_tc_1",
        "tool_calls": [{"name": "run_command", "args": {"CommandLine": "dir"}}],
    }),
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_tc_1",
        "content": "Here is the directory listing: file1.txt, file2.txt.",
    }),
]
if not run("", raw_lines=gemini_tool_boundary_transcript):
    print("FAIL: Antigravity transcript with tool_calls boundary without stopping point did not warn")
    failed += 1
else:
    print("PASS: Antigravity transcript with tool_calls boundary without stopping point warns")

gemini_tool_boundary_clean_transcript = [
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_tc_2",
        "content": "Initial step.",
    }),
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_tc_2",
        "tool_calls": [{"name": "run_command", "args": {"CommandLine": "dir"}}],
    }),
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_tc_2",
        "content": "Here is the listing.\n\n**Stopping Point**: Clean stopping point reached --- session done.",
    }),
]
if run("", raw_lines=gemini_tool_boundary_clean_transcript):
    print("FAIL: Antigravity transcript with tool_calls boundary with clean stopping point warned")
    failed += 1
else:
    print("PASS: Antigravity transcript with tool_calls boundary with clean stopping point passes")

# Regression test: Back-to-back MODEL events with no tool_calls (reviewer finding)
back_to_back_model_warn_transcript = [
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "content": "First response.\n\n**Stopping Point**: Clean stopping point reached --- session done.",
    }),
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "content": "Second response without stopping point declaration.",
    }),
]
if not run("", raw_lines=back_to_back_model_warn_transcript):
    print("FAIL: back-to-back MODEL events without stopping point did not warn")
    failed += 1
else:
    print("PASS: back-to-back MODEL events without stopping point warns")

back_to_back_model_clean_transcript = [
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "content": "First response without declaration.",
    }),
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "content": "Second response.\n\n**Stopping Point**: Clean stopping point reached --- session done.",
    }),
]
if run("", raw_lines=back_to_back_model_clean_transcript):
    print("FAIL: back-to-back MODEL events with clean stopping point warned")
    failed += 1
else:
    print("PASS: back-to-back MODEL events with clean stopping point passes")

# Regression test: Back-to-back assistant events without IDs
back_to_back_assistant_no_id_transcript = [
    json.dumps({
        "type": "assistant",
        "message": {
            "content": [{"type": "text", "text": "First response.\n\n**Stopping Point**: Clean stopping point reached --- session done."}],
        },
    }),
    json.dumps({
        "type": "assistant",
        "message": {
            "content": [{"type": "text", "text": "Second response without stopping point declaration."}],
        },
    }),
]
if not run("", raw_lines=back_to_back_assistant_no_id_transcript):
    print("FAIL: back-to-back assistant events without IDs and without stopping point did not warn")
    failed += 1
else:
    print("PASS: back-to-back assistant events without IDs and without stopping point warns")

# Test: Scope sentinel deduplication to session and turn
shared_sentinel_tmpdir = tempfile.mkdtemp()
sess_turn_payload_1 = {
    "reply": "No stopping point declaration here.",
    "session_id": "sess_1",
    "turn_id": "turn_1",
}
sess_turn_payload_retry = {
    "reply": "No stopping point declaration here.",
    "session_id": "sess_1",
    "turn_id": "turn_1",
}
sess_turn_payload_next_turn = {
    "reply": "No stopping point declaration here.",
    "session_id": "sess_1",
    "turn_id": "turn_2",
}
sess_turn_payload_next_sess = {
    "reply": "No stopping point declaration here.",
    "session_id": "sess_2",
    "turn_id": "turn_1",
}

if not run_direct_payload(sess_turn_payload_1, tmpdir=shared_sentinel_tmpdir):
    print("FAIL: first invocation with session/turn did not warn")
    failed += 1
else:
    print("PASS: first invocation with session/turn warns")

if run_direct_payload(sess_turn_payload_retry, tmpdir=shared_sentinel_tmpdir):
    print("FAIL: same-turn retry was not deduplicated")
    failed += 1
else:
    print("PASS: same-turn retry is deduplicated")

if not run_direct_payload(sess_turn_payload_next_turn, tmpdir=shared_sentinel_tmpdir):
    print("FAIL: identical missing-declaration in later turn was silently ignored")
    failed += 1
else:
    print("PASS: identical missing-declaration in later turn warns")

if not run_direct_payload(sess_turn_payload_next_sess, tmpdir=shared_sentinel_tmpdir):
    print("FAIL: identical missing-declaration in another session was silently ignored")
    failed += 1
else:
    print("PASS: identical missing-declaration in another session warns")

# Test: Scope sentinel deduplication with realistic Claude Code fields (session_id, prompt_id, transcript_path)
claude_sess_dir = tempfile.mkdtemp()
claude_payload_turn1 = {
    "session_id": "claude_sess_1",
    "prompt_id": "prompt_001",
    "reply": "No stopping point declaration here.",
}
claude_payload_turn1_retry = {
    "session_id": "claude_sess_1",
    "prompt_id": "prompt_001",
    "reply": "No stopping point declaration here.",
}
claude_payload_turn2 = {
    "session_id": "claude_sess_1",
    "prompt_id": "prompt_002",
    "reply": "No stopping point declaration here.",
}

if not run_direct_payload(claude_payload_turn1, tmpdir=claude_sess_dir):
    print("FAIL: Claude Code prompt_id turn 1 did not warn")
    failed += 1
else:
    print("PASS: Claude Code prompt_id turn 1 warns")

if run_direct_payload(claude_payload_turn1_retry, tmpdir=claude_sess_dir):
    print("FAIL: Claude Code prompt_id turn 1 retry was not deduplicated")
    failed += 1
else:
    print("PASS: Claude Code prompt_id turn 1 retry is deduplicated")

if not run_direct_payload(claude_payload_turn2, tmpdir=claude_sess_dir):
    print("FAIL: Claude Code prompt_id turn 2 was silently suppressed by turn 1 sentinel")
    failed += 1
else:
    print("PASS: Claude Code prompt_id turn 2 warns")

# Test: Scope sentinel deduplication using transcript event IDs when payload lacks turn_id/prompt_id
tscript_turn1 = os.path.join(claude_sess_dir, "transcript1.jsonl")
with open(tscript_turn1, "w", encoding="utf-8") as f:
    f.write(json.dumps({"type": "user", "promptId": "p_turn_1", "message": {"content": "hello"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"id": "msg_turn_1", "content": "No stopping point"}}) + "\n")

payload_tscript_turn1 = {
    "session_id": "claude_sess_2",
    "transcript_path": tscript_turn1,
}
payload_tscript_turn1_retry = {
    "session_id": "claude_sess_2",
    "transcript_path": tscript_turn1,
}

tscript_turn2 = os.path.join(claude_sess_dir, "transcript2.jsonl")
with open(tscript_turn2, "w", encoding="utf-8") as f:
    f.write(json.dumps({"type": "user", "promptId": "p_turn_1", "message": {"content": "hello"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"id": "msg_turn_1", "content": "No stopping point"}}) + "\n")
    f.write(json.dumps({"type": "user", "promptId": "p_turn_2", "message": {"content": "hello again"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"id": "msg_turn_2", "content": "No stopping point"}}) + "\n")

payload_tscript_turn2 = {
    "session_id": "claude_sess_2",
    "transcript_path": tscript_turn2,
}

if not run_direct_payload(payload_tscript_turn1, tmpdir=claude_sess_dir):
    print("FAIL: transcript turn 1 did not warn")
    failed += 1
else:
    print("PASS: transcript turn 1 warns")

if run_direct_payload(payload_tscript_turn1_retry, tmpdir=claude_sess_dir):
    print("FAIL: transcript turn 1 retry was not deduplicated")
    failed += 1
else:
    print("PASS: transcript turn 1 retry is deduplicated")

if not run_direct_payload(payload_tscript_turn2, tmpdir=claude_sess_dir):
    print("FAIL: transcript turn 2 was silently suppressed by turn 1 sentinel")
    failed += 1
else:
    print("PASS: transcript turn 2 warns")

# Test: step_index 0 preservation in extract_turn_id
tscript_step_zero = os.path.join(claude_sess_dir, "step_zero.jsonl")
with open(tscript_step_zero, "w", encoding="utf-8") as f:
    f.write(json.dumps({"step_index": 0, "content": "hello world"}) + "\n")

extracted_zero = subject.extract_turn_id({"transcript_path": tscript_step_zero})
if extracted_zero != "0":
    print(f"FAIL: extract_turn_id for step_index: 0 returned {extracted_zero!r}, expected '0'")
    failed += 1
else:
    print("PASS: extract_turn_id preserves step_index: 0")

# Test: claude-hook-adapter shape (session_id + transcript_path only, multi-turn)
adapter_sess_dir = tempfile.mkdtemp()
adapter_tscript_t1 = os.path.join(adapter_sess_dir, "t1.jsonl")
with open(adapter_tscript_t1, "w", encoding="utf-8") as f:
    f.write(json.dumps({"type": "user", "message": {"content": "turn 1"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"id": "msg_a1", "content": "identical undeclared reply"}}) + "\n")

adapter_payload_t1 = {
    "session_id": "sess_adapter_1",
    "transcript_path": adapter_tscript_t1,
}

adapter_tscript_t1_retry = os.path.join(adapter_sess_dir, "t1_retry.jsonl")
with open(adapter_tscript_t1_retry, "w", encoding="utf-8") as f:
    f.write(json.dumps({"type": "user", "message": {"content": "turn 1"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"id": "msg_a1", "content": "identical undeclared reply"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"id": "msg_a1_retry", "content": "identical undeclared reply"}}) + "\n")

adapter_payload_t1_retry = {
    "session_id": "sess_adapter_1",
    "transcript_path": adapter_tscript_t1_retry,
}

adapter_tscript_t2 = os.path.join(adapter_sess_dir, "t2.jsonl")
with open(adapter_tscript_t2, "w", encoding="utf-8") as f:
    f.write(json.dumps({"type": "user", "message": {"content": "turn 1"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"id": "msg_a1", "content": "identical undeclared reply"}}) + "\n")
    f.write(json.dumps({"type": "user", "message": {"content": "turn 2"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"id": "msg_a2", "content": "identical undeclared reply"}}) + "\n")

adapter_payload_t2 = {
    "session_id": "sess_adapter_1",
    "transcript_path": adapter_tscript_t2,
}

if not run_direct_payload(adapter_payload_t1, tmpdir=adapter_sess_dir):
    print("FAIL: adapter-shaped turn 1 did not warn")
    failed += 1
else:
    print("PASS: adapter-shaped turn 1 warns")

if run_direct_payload(adapter_payload_t1_retry, tmpdir=adapter_sess_dir):
    print("FAIL: adapter-shaped turn 1 retry with appended assistant message was not deduplicated")
    failed += 1
else:
    print("PASS: adapter-shaped turn 1 retry with appended assistant message is deduplicated")

if not run_direct_payload(adapter_payload_t2, tmpdir=adapter_sess_dir):
    print("FAIL: adapter-shaped turn 2 was silently suppressed by turn 1 sentinel")
    failed += 1
else:
    print("PASS: adapter-shaped turn 2 warns")

# Test: id-less 2-line non-cumulative transcripts sharing the same missing declaration text
idless_sess_dir = tempfile.mkdtemp()
idless_tscript_t1 = os.path.join(idless_sess_dir, "t1.jsonl")
with open(idless_tscript_t1, "w", encoding="utf-8") as f:
    f.write(json.dumps({"type": "user", "message": {"content": "turn 1"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"content": "identical undeclared reply"}}) + "\n")

idless_payload_t1 = {
    "session_id": "sess_idless_1",
    "transcript_path": idless_tscript_t1,
}

idless_tscript_t1_retry = os.path.join(idless_sess_dir, "t1_retry.jsonl")
with open(idless_tscript_t1_retry, "w", encoding="utf-8") as f:
    f.write(json.dumps({"type": "user", "message": {"content": "turn 1"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"content": "identical undeclared reply"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"content": "identical undeclared reply"}}) + "\n")

idless_payload_t1_retry = {
    "session_id": "sess_idless_1",
    "transcript_path": idless_tscript_t1_retry,
}

idless_tscript_t2 = os.path.join(idless_sess_dir, "t2.jsonl")
with open(idless_tscript_t2, "w", encoding="utf-8") as f:
    f.write(json.dumps({"type": "user", "message": {"content": "turn 2"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"content": "identical undeclared reply"}}) + "\n")

idless_payload_t2 = {
    "session_id": "sess_idless_1",
    "transcript_path": idless_tscript_t2,
}

if not run_direct_payload(idless_payload_t1, tmpdir=idless_sess_dir):
    print("FAIL: id-less turn 1 did not warn")
    failed += 1
else:
    print("PASS: id-less turn 1 warns")

if run_direct_payload(idless_payload_t1_retry, tmpdir=idless_sess_dir):
    print("FAIL: id-less turn 1 retry was not deduplicated")
    failed += 1
else:
    print("PASS: id-less turn 1 retry is deduplicated")

if not run_direct_payload(idless_payload_t2, tmpdir=idless_sess_dir):
    print("FAIL: id-less turn 2 was silently suppressed by turn 1 sentinel")
    failed += 1
else:
    print("PASS: id-less turn 2 warns")

# Test: Mixed identified turn 1 followed by ID-less turn 2 with identical reply text
mixed_sess_dir = tempfile.mkdtemp()
mixed_tscript_t1 = os.path.join(mixed_sess_dir, "t1.jsonl")
with open(mixed_tscript_t1, "w", encoding="utf-8") as f:
    f.write(json.dumps({"type": "user", "message": {"content": "turn 1 prompt"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"id": "msg_identified_1", "content": "same missing declaration"}}) + "\n")

mixed_payload_t1 = {
    "session_id": "sess_mixed_1",
    "transcript_path": mixed_tscript_t1,
}
mixed_payload_t1_retry = {
    "session_id": "sess_mixed_1",
    "transcript_path": mixed_tscript_t1,
}

mixed_tscript_t2 = os.path.join(mixed_sess_dir, "t2.jsonl")
with open(mixed_tscript_t2, "w", encoding="utf-8") as f:
    f.write(json.dumps({"type": "user", "message": {"content": "turn 1 prompt"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"id": "msg_identified_1", "content": "same missing declaration"}}) + "\n")
    f.write(json.dumps({"type": "user", "message": {"content": "turn 2 prompt"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"content": "same missing declaration"}}) + "\n")

mixed_payload_t2 = {
    "session_id": "sess_mixed_1",
    "transcript_path": mixed_tscript_t2,
}

if not run_direct_payload(mixed_payload_t1, tmpdir=mixed_sess_dir):
    print("FAIL: mixed identified/ID-less turn 1 did not warn")
    failed += 1
else:
    print("PASS: mixed identified/ID-less turn 1 warns")

if run_direct_payload(mixed_payload_t1_retry, tmpdir=mixed_sess_dir):
    print("FAIL: mixed identified/ID-less turn 1 retry was not deduplicated")
    failed += 1
else:
    print("PASS: mixed identified/ID-less turn 1 retry is deduplicated")

if not run_direct_payload(mixed_payload_t2, tmpdir=mixed_sess_dir):
    print("FAIL: mixed identified/ID-less turn 2 was silently suppressed by turn 1 identifier leakage")
    failed += 1
else:
    print("PASS: mixed identified/ID-less turn 2 warns")

# Test: Retry fixture containing harness Stop-hook feedback record (Copilot review finding)
harness_feedback_sess_dir = tempfile.mkdtemp()
harness_feedback_tscript_t1 = os.path.join(harness_feedback_sess_dir, "t1.jsonl")
with open(harness_feedback_tscript_t1, "w", encoding="utf-8") as f:
    f.write(json.dumps({"type": "user", "message": {"content": "user prompt"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"content": "initial reply missing stopping point"}}) + "\n")

harness_feedback_tscript_t1_retry = os.path.join(harness_feedback_sess_dir, "t1_retry.jsonl")
with open(harness_feedback_tscript_t1_retry, "w", encoding="utf-8") as f:
    f.write(json.dumps({"type": "user", "message": {"content": "user prompt"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"content": "initial reply missing stopping point"}}) + "\n")
    f.write(json.dumps({
        "type": "user",
        "isMeta": True,
        "content": "Stop hook blocked termination: State stopping point before ending the turn.",
    }) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"content": "initial reply missing stopping point"}}) + "\n")

harness_feedback_payload_t1 = {
    "session_id": "sess_harness_feedback_1",
    "transcript_path": harness_feedback_tscript_t1,
}
harness_feedback_payload_t1_retry = {
    "session_id": "sess_harness_feedback_1",
    "transcript_path": harness_feedback_tscript_t1_retry,
}

if not run_direct_payload(harness_feedback_payload_t1, tmpdir=harness_feedback_sess_dir):
    print("FAIL: harness feedback turn 1 did not warn")
    failed += 1
else:
    print("PASS: harness feedback turn 1 warns")

if run_direct_payload(harness_feedback_payload_t1_retry, tmpdir=harness_feedback_sess_dir):
    print("FAIL: harness feedback retry was not deduplicated (hook feedback altered turn_id)")
    failed += 1
else:
    print("PASS: harness feedback retry is deduplicated across Stop hook feedback injection")

harness_feedback_tscript_sdk = os.path.join(harness_feedback_sess_dir, "t_sdk.jsonl")
with open(harness_feedback_tscript_sdk, "w", encoding="utf-8") as f:
    f.write(json.dumps({"type": "user", "message": {"content": "user prompt"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"content": "initial reply missing stopping point"}}) + "\n")
    f.write(json.dumps({
        "type": "user",
        "isMeta": True,
        "promptSource": "sdk",
        "content": "Scheduled check-in continuation.",
    }) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"content": "initial reply missing stopping point"}}) + "\n")

harness_feedback_payload_sdk = {
    "session_id": "sess_harness_feedback_1",
    "transcript_path": harness_feedback_tscript_sdk,
}

if not run_direct_payload(harness_feedback_payload_sdk, tmpdir=harness_feedback_sess_dir):
    print("FAIL: scheduled sdk continuation was wrongly skipped as harness meta")
    failed += 1
else:
    print("PASS: scheduled sdk continuation is recognized as a new turn")

# Test: a CI run (a review or @claude bot reply, posted by a harness) is not asked
# for the declaration (flag-session-boundaries.md; mds#591)
for gha_value in ("true", "TRUE"):
    if run_direct_payload({"reply": "No stopping point declaration here."}, env={"GITHUB_ACTIONS": gha_value}):
        print(f"FAIL: missing-declaration reply with GITHUB_ACTIONS={gha_value} warned")
        failed += 1
    else:
        print(f"PASS: missing-declaration reply with GITHUB_ACTIONS={gha_value} does not warn")

if run_direct_payload(
    {"reply": "Review done.\n\n**Stopping Point**: Not a clean stopping point / work remains queued: session not done; awaiting fixes."},
    env={"GITHUB_ACTIONS": "true"},
):
    print("FAIL: declared reply with GITHUB_ACTIONS=true warned")
    failed += 1
else:
    print("PASS: declared reply with GITHUB_ACTIONS=true does not warn")

# Test: a one-shot `claude -p` run is not asked for the declaration, since its
# caller keeps only the last message (#5330)
if run_direct_payload({"reply": "No stopping point declaration here."}, env={"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}):
    print("FAIL: missing-declaration reply in a claude -p run warned")
    failed += 1
else:
    print("PASS: missing-declaration reply in a claude -p run does not warn")

# Negative controls: an interactive or unknown entrypoint, CI=true alone (devcontainers, Docker images) and a falsy
# GITHUB_ACTIONS are not a harness-read run, so the check still fires
for ci_env in ({"CI": "true"}, {"GITHUB_ACTIONS": "false"},
               {"CLAUDE_CODE_ENTRYPOINT": "cli"}, {"CLAUDE_CODE_ENTRYPOINT": "remote"}):
    if not run_direct_payload({"reply": "No stopping point declaration here."}, env=ci_env):
        print(f"FAIL: missing-declaration reply with {ci_env} did not warn")
        failed += 1
    else:
        print(f"PASS: missing-declaration reply with {ci_env} warns")

# Test: Whitespace preservation during chunk reconstruction (assistant branch)
whitespace_assistant_transcript = [
    json.dumps({
        "type": "assistant",
        "message": {
            "id": "msg_ws",
            "content": "**Stopping Point**: Clean stopping point reached --- session",
        },
    }),
    json.dumps({
        "type": "assistant",
        "message": {
            "id": "msg_ws",
            "content": " ",
        },
    }),
    json.dumps({
        "type": "assistant",
        "message": {
            "id": "msg_ws",
            "content": "done.",
        },
    }),
]
if run("", raw_lines=whitespace_assistant_transcript):
    print("FAIL: assistant string chunks with whitespace-only chunk warned")
    failed += 1
else:
    print("PASS: assistant string chunks with whitespace-only chunk passes")

# Test: Whitespace preservation in MODEL/PLANNER_RESPONSE reconstruction
whitespace_model_transcript = [
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_ws",
        "content": "**Stopping Point**: Clean stopping point reached --- session",
    }),
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_ws",
        "content": " ",
    }),
    json.dumps({
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "id": "model_ws",
        "content": "done.",
    }),
]
if run("", raw_lines=whitespace_model_transcript):
    print("FAIL: MODEL string chunks with whitespace-only chunk warned")
    failed += 1
else:
    print("PASS: MODEL string chunks with whitespace-only chunk passes")


# Tests for #4328: limitations on "session done"
def make_git_repo(dirty=False, unpushed=False):
    tmpdir = tempfile.mkdtemp()
    subprocess.run(["git", "init", "-b", "main"], cwd=tmpdir, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmpdir, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmpdir, capture_output=True, check=True)
    readme = os.path.join(tmpdir, "README.md")
    with open(readme, "w", encoding="utf-8") as f:
        f.write("Initial\n")
    subprocess.run(["git", "add", "README.md"], cwd=tmpdir, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=tmpdir, capture_output=True, check=True)
    if unpushed:
        subprocess.run(["git", "checkout", "-b", "feature"], cwd=tmpdir, capture_output=True, check=True)
        feature_file = os.path.join(tmpdir, "feature.txt")
        with open(feature_file, "w", encoding="utf-8") as f:
            f.write("feature\n")
        subprocess.run(["git", "add", "feature.txt"], cwd=tmpdir, capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "Unpushed feature commit"], cwd=tmpdir, capture_output=True, check=True)
    if dirty:
        with open(readme, "a", encoding="utf-8") as f:
            f.write("Dirty modification\n")
    return tmpdir


dirty_repo = make_git_repo(dirty=True)
payload_dirty = {
    "cwd": dirty_repo,
    "text": "**Stopping Point**: Clean stopping point reached --- session done; UMS executed; no follow-up items pending.",
}
if not run_direct_payload(payload_dirty):
    print("FAIL: clean declaration over dirty working tree did not warn (#4328)")
    failed += 1
else:
    print("PASS: clean declaration over dirty working tree warns (#4328)")

if not run_direct_payload(payload_dirty, env={"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}):
    print("FAIL: a false 'session done' in a claude -p run was not flagged")
    failed += 1
else:
    print("PASS: a false 'session done' in a claude -p run is still flagged")

if not run_direct_payload(payload_dirty, env={"GITHUB_ACTIONS": "true"}):
    print("FAIL: clean declaration over dirty working tree did not warn in CI (#4328)")
    failed += 1
else:
    print("PASS: clean declaration over dirty working tree still warns in CI (#4328)")

payload_not_done = {
    "cwd": dirty_repo,
    "text": "**Stopping Point**: Not a clean stopping point / work remains queued: session not done; uncommitted changes in working tree.",
}
# Test: a Claude project thread (a transcript calling an mcp__hearthbot__ tool)
# is not asked for the declaration, but a false "session done" is still
# flagged there (ai-config#6815).
def project_thread_payload(reply_text, cwd=""):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps({"type": "assistant", "message": {"content": [{
            "type": "tool_use", "name": "mcp__hearthbot__post_message",
            "input": {"text": reply_text}}]}}) + "\n")
    return {"transcript_path": path, "cwd": cwd}


if run_direct_payload(project_thread_payload("Opened the PR and subscribed to it.")):
    print("FAIL: project-thread reply missing the declaration warned (#6815)")
    failed += 1
else:
    print("PASS: project-thread reply missing the declaration does not warn (#6815)")

if not run_direct_payload(project_thread_payload(
        "**Stopping Point**: Clean stopping point reached --- session done; UMS executed; "
        "no follow-up items pending.", cwd=dirty_repo)):
    print("FAIL: false session-done claim in a project thread did not warn (#6815)")
    failed += 1
else:
    print("PASS: false session-done claim in a project thread still warns (#6815)")

if not reply_transcript("Opened the PR."):
    print("FAIL: a non-project reply tool missing the declaration did not warn (#6815)")
    failed += 1
else:
    print("PASS: a non-project reply tool missing the declaration still warns (#6815)")

if run_direct_payload(payload_not_done):
    print("FAIL: not-done declaration over dirty working tree warned (#4328)")
    failed += 1
else:
    print("PASS: not-done declaration over dirty working tree passes (#4328)")

clean_repo = make_git_repo(dirty=False)
payload_clean = {
    "cwd": clean_repo,
    "text": "**Stopping Point**: Clean stopping point reached --- session done; UMS executed; no follow-up items pending.",
}
if run_direct_payload(payload_clean):
    print("FAIL: clean declaration over clean repo warned (#4328)")
    failed += 1
else:
    print("PASS: clean declaration over clean repo passes (#4328)")

unpushed_repo = make_git_repo(dirty=False, unpushed=True)
payload_unpushed = {
    "cwd": unpushed_repo,
    "text": "**Stopping Point**: Clean stopping point reached --- session done; UMS executed; no follow-up items pending.",
}
if not run_direct_payload(payload_unpushed):
    print("FAIL: clean declaration over unpushed commits did not warn (#4328)")
    failed += 1
else:
    print("PASS: clean declaration over unpushed commits warns (#4328)")

payload_unpushed_not_done = {
    "cwd": unpushed_repo,
    "text": "**Stopping Point**: Not a clean stopping point / work remains queued: session not done; unpushed feature branch.",
}
if run_direct_payload(payload_unpushed_not_done):
    print("FAIL: not-done declaration over unpushed commits warned (#4328)")
    failed += 1
else:
    print("PASS: not-done declaration over unpushed commits passes (#4328)")

# Direct tests for cwd absent: safely returns "" rather than inspecting unrelated working tree
disq = subject.check_session_done_disqualification(
    "**Stopping Point**: Clean stopping point reached --- session done; UMS executed; no follow-up items pending.",
    cwd="",
)
if disq != "":
    print(f"FAIL: check_session_done_disqualification without cwd should return empty string, got {disq!r}")
    failed += 1
else:
    print("PASS: check_session_done_disqualification safely returns empty string when cwd is empty")

# Direct tests for asserts_session_done and scan helper
if not subject.asserts_session_done("**Stopping Point**: Clean stopping point reached --- session done; UMS executed."):
    print("FAIL: asserts_session_done returned False for session done")
    failed += 1
else:
    print("PASS: asserts_session_done recognizes session done")

if subject.asserts_session_done("**Stopping Point**: Not a clean stopping point / work remains queued: session not done; details"):
    print("FAIL: asserts_session_done returned True for session not done")
    failed += 1
else:
    print("PASS: asserts_session_done correctly rejects session not done")

# Antigravity transcript format: GENERIC tool result vs PLANNER_RESPONSE (ai-config#4635)
raw_ag_with_generic = [
    json.dumps({"source": "MODEL", "type": "PLANNER_RESPONSE", "content": "**Stopping Point**: Clean stopping point reached --- session done; UMS executed; no follow-up items pending."}),
    json.dumps({"source": "MODEL", "type": "GENERIC", "content": "tool stdout without stopping point"}),
]
if run("", raw_lines=raw_ag_with_generic):
    print("FAIL: Antigravity GENERIC tool result overwrote last_text and warned")
    failed += 1
else:
    print("PASS: Antigravity GENERIC tool result does not overwrite assistant prose")

raw_ag_missing = [
    json.dumps({"source": "MODEL", "type": "PLANNER_RESPONSE", "content": "Assistant finished work without stopping point."}),
]
if not run("", raw_lines=raw_ag_missing):
    print("FAIL: Antigravity PLANNER_RESPONSE without stopping point did not warn")
    failed += 1
else:
    print("PASS: Antigravity PLANNER_RESPONSE without stopping point warns")

# JSON, but no record (ai-config#5307).
if not run("", raw_lines=["null", *raw_ag_missing]):
    print("FAIL: a null line hid the reply after it")
    failed += 1
else:
    print("PASS: a null line does not hide the reply after it")

raise SystemExit(bool(failed))
