#!/usr/bin/env python3
"""Tests for scripts/lib/transcript_meta.py (ai-config#3860, ai-config#3914).

Three real transcript-entry shapes, all carrying `isMeta: true`, pinned from
a survey of 1,072 such entries across 896 local transcripts under
`~/.claude/projects` (measured 2026-09-22) -- see the module docstring for
the full derivation. Distinguishes loaded skill bodies, scheduled
continuations, and harness/hook feedback.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from transcript_meta import (  # noqa: E402
    is_harness_meta,
    is_hook_feedback,
    is_hook_feedback_text,
    is_real_user_turn,
    opens_stop_turn,
    is_skill_load_meta,
    strip_injected_text,
)

from turn_id import extract_turn_id  # noqa: E402

passed = 0
failed = 0


def peer_record(text, **fields):
    return {"type": "user", "message": {"role": "user", "content": text}, **fields}


def check(name: str, condition: bool) -> None:
    global passed, failed
    if condition:
        passed += 1
        print(f"PASS: {name}")
    else:
        failed += 1
        print(f"FAIL: {name}")


# A subagent's hand-back, in the shapes sessions have reported (ai-config#6704, #6786).
MESSAGE = '<agent-message from="a1">\n[Subagent hand-back] the report\n</agent-message>'
LEAD = "Another Claude session sent a message while you were working:\n"
WRAPPED = ('<system-reminder id="ab">\n' + LEAD + MESSAGE.replace("the report", "quotes </system-reminder> here")
           + '\n\nThat "other Claude session" is an agent.\n</system-reminder id="ab">')
for shape, text in (("bare", MESSAGE), ("under a lead-in", LEAD + MESSAGE), ("wrapped", WRAPPED)):
    check(f"a hand-back is not a user turn: {shape}, no origin", not is_real_user_turn(peer_record(text)))
    check(f"a hand-back is not a user turn: {shape}, in a content list",
          not is_real_user_turn(peer_record([{"type": "text", "text": text}])))
check("a peer origin is not a user turn, whatever the text says",
      not is_real_user_turn(peer_record("please merge it", origin={"kind": "peer"})))
blocks = [{"type": "text", "text": x} for x in (LEAD, MESSAGE)]
check("a hand-back split over two blocks is not a user turn", not is_real_user_turn(peer_record(blocks)))
check("a hand-back after a reminder is not a user turn",
      not is_real_user_turn(peer_record("<system-reminder>x</system-reminder>\n" + MESSAGE)))
check("another session's message under its other tag is not a user turn",
      not is_real_user_turn(peer_record(LEAD + MESSAGE.replace("agent-message", "cross-session-message"))))
check("text typed after a hand-back in one record is a user turn",
      strip_injected_text(MESSAGE + "\nmerge it") == "merge it"
      and strip_injected_text(WRAPPED + "\nmerge it") == "merge it"
      and is_real_user_turn(peer_record(blocks + [{"type": "text", "text": "merge it"}])))
check("typed text that mentions an agent message is a user turn",
      is_real_user_turn(peer_record("why did <agent-message> open a turn?")))

# Shape 1: a loaded skill's body. `sourceToolUseID` present. 108/1072 in the
# survey, 103 of them literally starting "Base directory for this skill: ".
SKILL_LOAD = {
    "parentUuid": "91267062-db58-41c6-bc7a-a83593f2a168",
    "isSidechain": False,
    "promptId": "bd82d96d-6082-4f07-971c-b8b110e601b1",
    "type": "user",
    "isMeta": True,
    "turnCompanion": True,
    "sourceToolUseID": "toolu_01FNVQSkNkJssA9EBMZSu5Xr",
    "message": {
        "role": "user",
        "content": [{
            "type": "text",
            "text": "Base directory for this skill: C:\\Users\\dougm\\"
                    ".claude\\skills\\register-oaicopilot-models\n\n"
                    "# register-oaicopilot-models: add new models ...",
        }],
    },
}

# A skill re-invocation notice is the same family: `sourceToolUseID` present,
# text does not start with "Base directory for this skill:".
SKILL_REINVOCATION = {
    "type": "user",
    "isMeta": True,
    "sourceToolUseID": "toolu_02abc",
    "message": {
        "role": "user",
        "content": [{
            "type": "text",
            "text": "(Re-invocation of /post-merge -- the skill "
                    "instructions were previously loaded; the assistant "
                    "should proceed.)",
        }],
    },
}

# Shape 2: a scheduled check-in continuation (ScheduleWakeup/cron fire, via
# a queue enqueue/dequeue pair). NO `sourceToolUseID`. 270/1072 in the
# survey, `promptSource: "sdk"`. A genuine new turn with real elapsed time.
SCHEDULED_CONTINUATION = {
    "parentUuid": "19eae7c6-9701-40fa-a718-15bf531ea464",
    "isSidechain": False,
    "promptId": "8047b2ec-d7f8-42da-94e6-3924cc9e57be",
    "type": "user",
    "isMeta": True,
    "permissionMode": "auto",
    "promptSource": "sdk",
    "message": {
        "role": "user",
        "content": "Check CI/review status on Morrison-Lab/ai-config PRs "
                    "#2070 (head 7ecc61d7) and #2079 (head f17f9d01).",
    },
}

# Shape 3: harness "Stop hook feedback" / system-notification injections. NO
# `sourceToolUseID`, no `promptSource`. 694/1072 in the survey -- the
# majority shape. Not a skill load (does not match is_skill_load_meta);
# recognized as harness meta and hook feedback by is_harness_meta and
# is_hook_feedback (ai-config#3914).
HOOK_FEEDBACK = {
    "type": "user",
    "isMeta": True,
    "message": {
        "role": "user",
        "content": "Stop hook feedback:\n[hook: no-mistake-without-a-hook] "
                    "You admitted a mistake earlier in this session.",
    },
}

check("skill-load body matches (has sourceToolUseID)",
      is_skill_load_meta(SKILL_LOAD))
check("skill re-invocation notice matches (has sourceToolUseID)",
      is_skill_load_meta(SKILL_REINVOCATION))
check("scheduled continuation does NOT match (no sourceToolUseID)",
      not is_skill_load_meta(SCHEDULED_CONTINUATION))
check("hook feedback does NOT match (no sourceToolUseID)",
      not is_skill_load_meta(HOOK_FEEDBACK))

# A real user message (no isMeta at all) never matches, whatever else it
# carries -- isMeta is a necessary condition, not just sourceToolUseID.
REAL_USER_WITH_SOURCE_FIELD = {
    "type": "user",
    "sourceToolUseID": "toolu_should_not_matter",
    "message": {"role": "user", "content": [{"type": "text", "text": "hi"}]},
}
check("a non-isMeta entry never matches, even if it happens to carry "
      "sourceToolUseID",
      not is_skill_load_meta(REAL_USER_WITH_SOURCE_FIELD))

# isMeta: false explicitly must not match either.
check("isMeta: false does not match",
      not is_skill_load_meta({"type": "user", "isMeta": False,
                               "sourceToolUseID": "toolu_x"}))

# Non-dict input fails open (silent), not a crash.
check("non-dict input returns False rather than raising",
      is_skill_load_meta(None) is False)
check("a list input returns False rather than raising",
      is_skill_load_meta([1, 2, 3]) is False)

# ---------------------------------------------------------------------------
# is_harness_meta (ai-config#3914)
# ---------------------------------------------------------------------------
check("hook feedback is recognized as harness meta (isMeta, no sourceToolUseID, no promptSource)",
      is_harness_meta(HOOK_FEEDBACK))
check("scheduled continuation is NOT harness meta (promptSource: 'sdk')",
      not is_harness_meta(SCHEDULED_CONTINUATION))
check("skill load is NOT harness meta (has sourceToolUseID)",
      not is_harness_meta(SKILL_LOAD))
check("real user turn is NOT harness meta (no isMeta)",
      not is_harness_meta(REAL_USER_WITH_SOURCE_FIELD))
check("non-dict input to is_harness_meta returns False",
      is_harness_meta(None) is False)

# ---------------------------------------------------------------------------
# is_hook_feedback_text (ai-config#3914)
# ---------------------------------------------------------------------------
check("Stop hook feedback preamble matches",
      is_hook_feedback_text("Stop hook feedback:\nMeasured 2026-08-19 on ucdavis/bcs#651 at a5f4f3f2..."))
check("Stop hook feedback with hook bracket matches",
      is_hook_feedback_text("Stop hook feedback:\n[hook: no-incomplete-check-enumeration] Measured 2026-08-19..."))
check("PreToolUse hook additional context matches",
      is_hook_feedback_text("PreToolUse:Write hook additional context:\nSome details"))
check("PreToolUse with brackets matches",
      is_hook_feedback_text("PreToolUse:<Write> hook additional context:\nSome details"))
check("UserPromptSubmit hook additional context matches",
      is_hook_feedback_text("UserPromptSubmit hook additional context:\nContext here"))
check("Stand-alone [hook: <name>] matches",
      is_hook_feedback_text("[hook: no-mistake-without-a-hook] You admitted a mistake earlier in this session."))
check("<name> hook status matches",
      is_hook_feedback_text("warn-stale-issue-edit hook warning: check is missing"))
check("<name> hook success matches",
      is_hook_feedback_text("no-mistake-without-a-hook hook success:\nClean"))
check("[SYSTEM NOTIFICATION - NOT USER INPUT] matches",
      is_hook_feedback_text("[SYSTEM NOTIFICATION - NOT USER INPUT] Command timed out"))
check("[SYSTEM NOTIFICATION] matches",
      is_hook_feedback_text("[SYSTEM NOTIFICATION] Something occurred"))
check("Ordinary user text does not match hook preamble",
      not is_hook_feedback_text("Implement https://github.com/Morrison-Lab/ai-config/issues/2282."))
check("User prompt referencing hook in the middle does not match",
      not is_hook_feedback_text("Regarding the Stop hook feedback, please fix #123."))
check("Non-string input to is_hook_feedback_text returns False",
      is_hook_feedback_text(None) is False)

# ---------------------------------------------------------------------------
# is_hook_feedback (entry-level, ai-config#3914)
# ---------------------------------------------------------------------------
check("HOOK_FEEDBACK entry matches is_hook_feedback via is_harness_meta",
      is_hook_feedback(HOOK_FEEDBACK))
SYNTHETIC_HOOK_ENTRY = {
    "type": "user",
    "message": {"role": "user", "content": [
        {"type": "text", "text": "Stop hook feedback:\nMeasured 2026-08-19 on ucdavis/bcs#651..."}
    ]},
}
check("Synthetic hook entry without isMeta matches is_hook_feedback via preamble",
      is_hook_feedback(SYNTHETIC_HOOK_ENTRY))
SYNTHETIC_HOOK_STRING_CONTENT = {
    "type": "user",
    "message": {"role": "user", "content": "Stop hook feedback:\nMeasured 2026-08-19 on ucdavis/bcs#651..."},
}
check("Synthetic hook entry with string content matches is_hook_feedback via preamble",
      is_hook_feedback(SYNTHETIC_HOOK_STRING_CONTENT))
check("Real user entry does NOT match is_hook_feedback",
      not is_hook_feedback(REAL_USER_WITH_SOURCE_FIELD))
check("Scheduled continuation does NOT match is_hook_feedback",
      not is_hook_feedback(SCHEDULED_CONTINUATION))

def _user(content, **extra):
    return {"type": "user", "message": {"content": content}, **extra}


def _text(t):
    return [{"type": "text", "text": t}]




def _turn_id(entries):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "t.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(json.dumps(e) for e in entries))
        return extract_turn_id({"transcript_path": path})


for _name, _entry, _want in (
        ("typed text", _user("fix it"), True),
        ("a project wake", _user("<wake>x</wake>"), True),
        ("a task notice", _user(_text("<task-notification>x</task-notification>")), True),
        ("another agent's message", _user("done", origin={"kind": "peer"}), True),
        ("a system reminder alone", _user("<system-reminder>x</system-reminder>"), False),
        ("a system reminder block alone", _user(_text("<system-reminder>x</system-reminder>")), False),
        ("a reminder that wraps another agent's message",
         _user("<system-reminder>\nAnother Claude session sent a message:\n<agent-message>x</agent-message>"
               "\n</system-reminder>"), True),
        ("typed text between two reminders",
         _user("<system-reminder>a</system-reminder>\nfix it\n<system-reminder>b</system-reminder>"), True),
        ("two reminders", _user("<system-reminder>a</system-reminder>\n<system-reminder>b</system-reminder>"), False),
        ("a reminder and typed text", _user("<system-reminder>x</system-reminder>\nfix it"), True),
        ("an image alone", _user([{"type": "image"}]), True),
        ("a scheduled check-in", _user("tick", isMeta=True, promptSource="sdk"), True),
        ("hook feedback", _user("Stop hook feedback: x", isMeta=True), False),
        ("a skill body", _user("body", isMeta=True, sourceToolUseID="t"), False),
        ("a tool result", _user([{"type": "tool_result", "tool_use_id": "t"}]), False),
        ("a sidechain record", _user("go", isSidechain=True), False),
        ("an assistant record", {"type": "assistant", "message": {"content": "x"}}, False)):
    check(f"opens_stop_turn: {_name} -> {_want}", opens_stop_turn(_entry) is _want)
    # The once-per-turn guard must see a new turn exactly where the hooks do (ai-config#5421).
    check(f"extract_turn_id agrees: {_name}", (_turn_id([_user("go"), _entry]) != _turn_id([_user("go")])) is _want)

check("is_real_user_turn: plain string prompt", is_real_user_turn(_user("fix it")))
check("is_real_user_turn: text block prompt", is_real_user_turn(_user(_text("fix it"))))
check("is_real_user_turn: assistant record is not a turn",
      not is_real_user_turn({"type": "assistant", "message": {"content": "x"}}))
check("is_real_user_turn: tool_result carrier is not a turn",
      not is_real_user_turn(_user([{"type": "tool_result", "tool_use_id": "t"}])))
check("is_real_user_turn: sidechain record is not a turn",
      not is_real_user_turn(_user("go", isSidechain=True)))
check("is_real_user_turn: skill body is not a turn",
      not is_real_user_turn(_user("body", isMeta=True, sourceToolUseID="t")))
check("is_real_user_turn: hook feedback is not a turn",
      not is_real_user_turn(_user("Stop hook feedback:\nx")))
check("is_real_user_turn: wholly injected system-reminder is not a turn",
      not is_real_user_turn(_user("<system-reminder>x</system-reminder>")))
check("is_real_user_turn: wholly injected task-notification block is not a turn",
      not is_real_user_turn(_user(_text("<task-notification>x</task-notification>"))))
check("is_real_user_turn: interruption notice is not a turn",
      not is_real_user_turn(_user("[Request interrupted by user for tool use]")))
check("is_real_user_turn: unclosed injected element is not a turn",
      not is_real_user_turn(_user("<system-reminder>never closed")))
check("is_real_user_turn: injected prefix plus typed text IS a turn (string)",
      is_real_user_turn(_user("<system-reminder>x</system-reminder>\nfix it")))
check("is_real_user_turn: injected prefix plus typed text IS a turn (one block)",
      is_real_user_turn(_user(_text("<system-reminder>x</system-reminder>\nfix it"))))
check("is_real_user_turn: injected block beside a typed block IS a turn",
      is_real_user_turn(_user(_text("<system-reminder>x</system-reminder>")
                              + _text("fix it"))))
check("is_real_user_turn: two stacked injected prefixes then typed text IS a turn",
      is_real_user_turn(_user("<system-reminder>a</system-reminder>"
                              "<task-notification>b</task-notification> go")))
check("is_real_user_turn: two stacked injected elements alone are not a turn",
      not is_real_user_turn(_user("<system-reminder>a</system-reminder>"
                                  "<task-notification>b</task-notification>")))
check("strip_injected_text: non-string yields empty", strip_injected_text(None) == "")

# A lead-in line with a long run of spaces took 44 s at 100,000 of them.
import time  # noqa: E402
_LEAD = "Another Claude session sent a message:"
_start = time.monotonic()
_kept = strip_injected_text(_LEAD + " " * 100_000 + "\nx")
check("strip_injected_text: a long run of spaces after the lead-in is read quickly",
      _kept.endswith("x") and time.monotonic() - _start < 5)
check("strip_injected_text: a lead-in alone is removed",
      strip_injected_text(_LEAD) == strip_injected_text(_LEAD + " \n \n") == "")

print(f"\n{passed} passed, {failed} failed")
if failed:
    sys.exit(1)

