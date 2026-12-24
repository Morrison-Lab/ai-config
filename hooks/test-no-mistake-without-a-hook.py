"""Test the no-mistake-without-a-hook reminder.

Two properties matter most, and both are negative cases. It must stay silent
when a hook was actually written, and when the mistake was explicitly judged
not mechanizable -- because a reminder that fires after you have done the work
is noise, and noise gets the hook switched off.

It must also never block: an error admission is right to send.

Run: python3 hooks/test-no-mistake-without-a-hook.py \\
         hooks/no-mistake-without-a-hook.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HOOK = sys.argv[1]

WROTE_HOOK = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "name": "create",
     "input": {"path": "hooks/no-unreviewed-pr.py", "file_text": "..."}}]}}
REGISTERED = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "input": {"command": "python3 - <<'PY'\nhooks.json\nPY"}}]}}
MEMORY_WRITE = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "name": "edit",
     "input": {"path": "memories/github.md", "old_str": "a", "new_str": "b"}}]}}
UNRELATED = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "input": {"command": "git status"}}]}}


def say(text):
    return {"type": "assistant", "message": {"content": [
        {"type": "text", "text": text}]}}


# (events, should_remind, label)
CASES = [
    ([say("I was wrong about that."), UNRELATED], True,
     "an admission with no hook work reminds"),
    ([say("My mistake -- the count was 50, not 69."), UNRELATED], True,
     "'my mistake' reminds"),
    ([say("Correcting myself: that regex never matched.")], True,
     "'correcting myself' reminds"),
    ([{"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "mcp__hearthbot__post_message",
         "input": {"text": "You're right, I was wrong on two counts."}}]}},
      UNRELATED], True,
     "an admission sent through post_message reminds (2026-11-12)"),
    ([say("I removed redundant prose because it repeated an existing rule."), UNRELATED], True,
     "recognizing redundant prose with no mechanism reminds"),

    # Paused (ai-config#3911): writing a hook is new work, so no reminder
    # while the user's latest prompt is "pause", and the reminder returns
    # once a later prompt ends the pause.
    ([say("I was wrong about that."), UNRELATED,
      {"type": "user", "message": {"content": "pause"}}], False,
     "a paused session is not reminded"),
    ([say("I was wrong about that."), UNRELATED,
      {"type": "user", "message": {"content": "pause"}},
      {"type": "user", "message": {"content": "ok, carry on"}}], True,
     "the reminder returns after the pause ends"),

    # Discharged by doing the work.
    ([say("I was wrong."), WROTE_HOOK, say("Wrote the guard.")], False,
     "writing a hook file discharges it"),
    ([say("I was wrong."), REGISTERED, say("Registered it.")], False,
     "touching hooks.json discharges it"),

    # Discharged by an explicit judgment that it is not mechanizable.
    ([say("I was wrong. That is not mechanizable -- there is no decidable "
          "condition in the transcript for a domain error like this.")],
     False, "an explicit not-mechanizable judgment discharges it"),
    ([say("My mistake. That isn't mechanizable because it relies on domain knowledge.")],
     False, "an explicit 'isn't mechanizable' judgment discharges it"),
    ([say("I was mistaken. This isn't hookable since the state is external.")],
     False, "an explicit 'isn't hookable' judgment discharges it"),
    ([say("My mistake. That can't be automated reliably.")],
     False, "an explicit 'can't be automated' judgment discharges it"),
    ([say("I was wrong. This can't be caught by a hook.")],
     False, "an explicit 'can't be caught by a hook' judgment discharges it"),
    ([say("The redundant prose is not mechanizable because there is no decidable "
          "condition in the transcript.")], False,
     "an explicit non-mechanizable redundancy judgment discharges it"),
    ([say("My mistake -- we should consider if this is mechanizable."), UNRELATED],
     True, "merely mentioning 'mechanizable' without a negative judgment does not discharge"),

    # Discharged by citing a mechanism built out of this transcript's sight:
    # another repository, or a delegated subagent (ai-config#2389).
    ([say("I was wrong."), UNRELATED,
      say("Mechanism: https://github.com/Morrison-Lab/ai-config/pull/2386 "
          "adds the guard.")],
     False, "a mechanism citation with a PR URL discharges it"),
    ([say("My mistake.\n\n- **Mechanism:** "
          "https://github.com/Morrison-Lab/ai-config/issues/3771")],
     False, "an admission and a bold bulleted citation in one message discharge it"),
    ([say("I was wrong."), UNRELATED,
      say("Mechanism: [" + "a long pull request title " * 6 + "](https://"
          "github.com/Morrison-Lab/ai-config/pull/2386#issuecomment-1)")],
     False, "a Markdown-link citation with a long title discharges it"),
    ([say("My mistake. The mechanism is tracked in "
          "https://github.com/Morrison-Lab/ai-config/issues/3771.")],
     True, "the word mechanism mid-sentence, without the label, does not discharge"),
    ([say("I was wrong; no mechanism exists, unlike "
          "https://github.com/Morrison-Lab/ai-config/issues/9")],
     True, "a negated mechanism mention beside a URL does not discharge"),
    ([say("I was wrong, and there is no mechanism: see "
          "https://github.com/Morrison-Lab/ai-config/issues/9")],
     True, "a label-shaped phrase mid-line does not discharge"),
    ([say("I was wrong."), UNRELATED,
      say("`Mechanism: https://github.com/Morrison-Lab/ai-config/pull/2386`")],
     True, "a citation inside inline code does not discharge"),
    ([say("I was wrong."), UNRELATED,
      say("See https://github.com/Morrison-Lab/ai-config/pull/2386.")],
     True, "a URL without the word mechanism does not discharge"),
    ([say("I was wrong."), UNRELATED,
      say("The mechanism will come later.\n\n"
          "https://github.com/Morrison-Lab/ai-config/pull/2386")],
     True, "a mechanism word and a URL on different lines do not discharge"),
    ([say("I was wrong."), UNRELATED,
      say("Mechanism: https://example.com/Morrison-Lab/ai-config/pull/2386")],
     True, "a non-GitHub URL does not discharge"),

    # A compaction summary is a USER record; an admission quoted inside it is
    # not a fresh admission (ai-config#2389, direction 2).
    ([{"type": "user", "isCompactSummary": True, "message": {"content": [
        {"type": "text", "text": "Summary: I was wrong about the count."}]}},
      UNRELATED],
     False, "an admission inside a compaction summary does not remind"),

    # A UMS/memory write is the SIBLING hook's discharge, not this one's.
    # Recording the learning does not prevent the recurrence.
    ([say("I was wrong."), MEMORY_WRITE, say("Recorded it.")], True,
     "a memory write alone does NOT discharge this"),

    # No admission at all: silence.
    ([UNRELATED, say("All five PRs are clean.")], False,
     "an ordinary recap does not remind"),

    # Discussing the rule must not trip it. Quoting is the main
    # false-positive source, which is why visible_prose strips code and
    # blockquotes before matching.
    ([say("The regex matches `i was wrong` in prose.")], False,
     "an inline-code mention does not remind"),
    ([say("I was wrong about that."), WROTE_HOOK,
      say('The guard for "I was wrong about that" is merged.')], False,
     "quoting the admission back does not owe a second mechanism (ai-config#3287)"),
    ([say("I was wrong about that."), UNRELATED, say('I said "I was wrong about that".')], True,
     "quoting an admission does not discharge it"),
    ([say("> I was wrong about that.\n\nThat is the quoted shape.")], False,
     "a blockquote does not remind"),

    # Ordering: hook work BEFORE the admission does not discharge it.
    ([WROTE_HOOK, say("Separately, I was wrong about the count.")], True,
     "hook work preceding the admission does not count"),

    # Antigravity transcript format: GENERIC tool result vs PLANNER_RESPONSE (ai-config#4635)
    ([{"source": "MODEL", "type": "GENERIC", "content": "I was wrong about that."}], False,
     "Antigravity GENERIC tool result containing admission is not assistant prose"),
    ([{"source": "MODEL", "type": "GENERIC", "content": "Found duplicated content in file."}], False,
     "Antigravity GENERIC tool result containing redundant prose trigger is not assistant prose"),
    ([{"source": "MODEL", "type": "PLANNER_RESPONSE", "content": "I was wrong about that."}], True,
     "Antigravity PLANNER_RESPONSE containing admission reminds"),
    ([{"source": "MODEL", "type": "PLANNER_RESPONSE", "content": "I was wrong about that."},
      {"source": "MODEL", "type": "PLANNER_RESPONSE", "tool_calls": [
          {"name": "write_to_file", "args": {"TargetFile": "hooks/my-guard.py"}},
      ]}], False,
     "Antigravity PLANNER_RESPONSE tool call writing hook discharges admission"),
]


def run(events):
    td = tempfile.mkdtemp()
    try:
        path = os.path.join(td, "transcript.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for e in events:
                fh.write(json.dumps(e) + "\n")
        env = dict(os.environ, TMPDIR=td, TEMP=td, TMP=td)
        r = subprocess.run(
            [sys.executable, HOOK], input=json.dumps({"transcript_path": path}),
            capture_output=True, text=True, env=env,
        )
        # Must NEVER block: an error admission is right to send.
        assert '"decision"' not in r.stdout, "this hook must not block"
        assert r.returncode == 0, "must exit 0"
        return "no-mistake-without-a-hook" in r.stdout
    finally:
        shutil.rmtree(td, ignore_errors=True)


def once_per_phrase():
    """Fires once per distinct phrase per session, per registration."""
    td = tempfile.mkdtemp()
    try:
        path = os.path.join(td, "transcript.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(say("I was wrong about the base branch.")) + "\n")
        payload = json.dumps({"transcript_path": path})

        def invoke(stop=False):
            env = dict(os.environ, TMPDIR=td, TEMP=td, TMP=td)
            env.pop("AI_CONFIG_STOP", None)
            if stop:
                env["AI_CONFIG_STOP"] = "1"
            r = subprocess.run(
                [sys.executable, HOOK], input=payload, capture_output=True,
                text=True, env=env,
            )
            return "no-mistake-without-a-hook" in r.stdout

        checks = [
            (invoke(), True, "an admission reminds on the first prompt"),
            (invoke(), False, "the same phrase does not remind twice"),
            (invoke(stop=True), True,
             "the Stop registration still fires after the prompt-time one"),
            (invoke(stop=True), False,
             "the Stop registration also fires once per phrase"),
        ]
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(say("I miscounted the open PRs.")) + "\n")
        checks.append(
            (invoke(), True,
             "a different admission in the same session still fires"))
        return checks
    finally:
        shutil.rmtree(td, ignore_errors=True)


def window_bound():
    """The once-per-phrase cap is bounded by transcript distance, not by
    session lifetime (ai-config#2997 review finding). An existence-only
    sentinel suppressed a genuinely later, unrelated admission that happened
    to share a short common phrase with an earlier one, for the rest of the
    session. Reuses the sibling's LOOP_WINDOW/`_sentinel_gate` mechanism.
    """
    td = tempfile.mkdtemp()
    try:
        path = os.path.join(td, "transcript.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(say("I was wrong about the base branch.")) + "\n")
        payload = json.dumps({"transcript_path": path})

        def invoke():
            env = dict(os.environ, TMPDIR=td, TEMP=td, TMP=td)
            env.pop("AI_CONFIG_STOP", None)
            r = subprocess.run(
                [sys.executable, HOOK], input=payload, capture_output=True,
                text=True, env=env,
            )
            return "no-mistake-without-a-hook" in r.stdout

        checks = [(invoke(), True, "an admission reminds on the first prompt")]

        # The loop case: a few turns later, re-explaining the same mistake
        # names the same phrase again. That is a repeat, not a new
        # admission, and must not re-fire.
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content": [
                {"type": "text", "text": "was that right?"}]}}) + "\n")
            fh.write(json.dumps(
                say("Confirmed -- I was wrong about the base branch.")) + "\n")
        checks.append(
            (invoke(), False,
             "the same phrase repeated within the window does not re-fire"))

        # The suppressed repeat above never advances the sentinel (still
        # recorded at record index 0), so enough filler records push the
        # NEXT occurrence of the same phrase past LOOP_WINDOW records from
        # that index, and it must read as a new, unrelated admission.
        with open(path, "a", encoding="utf-8") as fh:
            for i in range(8):
                fh.write(json.dumps({"type": "user", "message": {"content": [
                    {"type": "text", "text": f"filler turn {i}"}]}}) + "\n")
            fh.write(json.dumps(
                say("I was wrong about a different thing entirely.")) + "\n")
        checks.append(
            (invoke(), True,
             "the same phrase far beyond the window fires again"))
        return checks
    finally:
        shutil.rmtree(td, ignore_errors=True)


def main():
    passes = failures = 0
    for events, expected, label in CASES:
        try:
            got = run(events)
        except AssertionError as exc:
            print(f"FAIL: {label} ({exc})")
            failures += 1
            continue
        if got == expected:
            print(f"PASS: {label}")
            passes += 1
        else:
            print(f"FAIL: {label} (expected remind={expected}, got {got})")
            failures += 1

    for got, expected, label in once_per_phrase():
        if got == expected:
            print(f"PASS: {label}")
            passes += 1
        else:
            print(f"FAIL: {label} (expected remind={expected}, got {got})")
            failures += 1

    for got, expected, label in window_bound():
        if got == expected:
            print(f"PASS: {label}")
            passes += 1
        else:
            print(f"FAIL: {label} (expected remind={expected}, got {got})")
            failures += 1

    # Degrades to silence rather than crashing if the sibling it imports its
    # detection from is missing.
    td_unreadable = tempfile.mkdtemp()
    try:
        env_unreadable = dict(os.environ, TMPDIR=td_unreadable, TEMP=td_unreadable, TMP=td_unreadable)
        out = subprocess.run(
            [sys.executable, HOOK], input='{"transcript_path": "/nonexistent"}',
            capture_output=True, text=True, env=env_unreadable,
        )
    finally:
        shutil.rmtree(td_unreadable, ignore_errors=True)
    if out.returncode == 0 and "no-mistake" not in out.stdout:
        print("PASS: fails open on an unreadable transcript")
        passes += 1
    else:
        print("FAIL: should fail open on an unreadable transcript")
        failures += 1

    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
