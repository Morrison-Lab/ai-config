#!/usr/bin/env python3
"""PreToolUse guard: a post_message must not announce next work while steps remain unstarted.

Layer 2 of the defense-in-depth rule (ai-config#5051, issue #5053).

WHY A SECOND LAYER
------------------
`no-announced-start-without-starting.py` is a Stop hook, so it fires after the
message has been sent (ai-config#4830): the person has already read "Next I'm
opening the first workflow PR" when it blocks. This hook runs at send time, on
the `mcp__hearthbot__post_message` call itself, so an announcement of unstarted
work never reaches the person. It works with the Stop hook switched off, and
the Stop hook works with this one switched off.

WHAT IT DENIES
--------------
A post_message whose closing sentences unconditionally announce next work
(the same matchers as the Stop hook, imported from it so the two never drift)
while the thread's latest `update_progress_checklist` still has an unstarted
`○` step, or while every step on it is done (`✓`): then the announced work
is on no checklist line, and nothing tracks it once the turn ends (ai-config#6710).
A named blocker or wait in the sentence exempts it, exactly as in the Stop hook.

WHY IT NEEDS THE CHECKLIST
--------------------------
Mid-turn, "I'm opening the PR" is often true and followed by the tool call.
Without the checklist this hook cannot tell that from an empty promise, and a
deny that fires on true narration gets switched off. An unstarted step on the
checklist is the evidence that there is work the message is promising but the
turn has not begun, and a checklist with every step done is the evidence that
the announced work is tracked nowhere. The remedy is cheap: do the step and
report it in the past tense, or add the announced work to the checklist.

Fails open on any parse trouble.
"""
import json
import os
import sys

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")
try:
    from sibling import load_sibling
except ImportError as _exc:
    print(f"no-announced-work-in-post-message: cannot load scripts/lib/sibling.py "
          f"({_exc}); its sibling hook will not load", file=sys.stderr)
    load_sibling = None


def _load_stop_hook():
    """Import `no-announced-start-without-starting.py` (scripts/lib/sibling.py); raises if it cannot load."""
    if load_sibling is None:
        raise ImportError("scripts/lib/sibling.py is not importable")
    return load_sibling(__file__, "no-announced-start-without-starting.py", "announced_start", required=True)


def last_checklist(path):
    """Text of the latest update_progress_checklist call in the transcript, or None."""
    found = None
    try:
        for m in transcript_records(path):
            blocks = (m.get("message") or {}).get("content") or []
            if not isinstance(blocks, list):
                continue
            for b in blocks:
                if (
                    isinstance(b, dict)
                    and b.get("type") == "tool_use"
                    and str(b.get("name") or "").endswith("update_progress_checklist")
                ):
                    text = (b.get("input") or {}).get("text")
                    if isinstance(text, str):
                        found = text
    except Exception:
        return None
    return found


def has_unstarted_step(checklist):
    """True when a checklist line starts with the unstarted glyph.

    The glyphs are the format the update_progress_checklist tool documents
    for itself: a step line starts with a check mark (done), a six-spoked
    asterisk (in progress) or an open circle (not started). The tool's
    description is the source, so this hook does not rest on its own fixture.
    """
    return bool(checklist) and any(
        ln.lstrip().startswith("○") for ln in checklist.splitlines()
    )


def all_steps_done(checklist):
    """True when the checklist has step lines and every one is done (a check mark).

    Then any next work the message announces is on no checklist line at all,
    so nothing in the thread tracks it once the turn ends: the empty promise of
    ai-config#6710, where a wrap-up set every step to done and closed on
    "Next I'm picking up sds#710", then ended the turn with no wake.
    """
    if not checklist:
        return False
    steps = [ln.lstrip() for ln in checklist.splitlines()
             if ln.lstrip()[:1] in ("✓", "✱", "○")]
    return bool(steps) and all(ln.startswith("✓") for ln in steps)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        stop = _load_stop_hook()
        if not stop.REPLY_TOOL_RX.search(str(payload.get("tool_name") or "")):
            return 0
        text = (payload.get("tool_input") or {}).get("text")
        if not isinstance(text, str) or not text.strip():
            return 0
        found = stop.offending_sentence(stop.strip_code(text))
        if not found:
            return 0
        checklist = last_checklist(payload.get("transcript_path") or "")
        unstarted = has_unstarted_step(checklist)
        if not unstarted and not all_steps_done(checklist):
            return 0
    except Exception:
        return 0
    sentence, phrase = found
    why = (
        "Your checklist still has an unstarted step. " if unstarted else
        "Every checklist step is done, so this next work is tracked nowhere "
        "once the turn ends (ai-config#6710). "
    )
    reason = (
        f'This message announces work it has not begun: "{phrase}".\n\n'
        f"In: {sentence}\n\n"
        f"{why}Do that step first "
        "(make the tool call), then send the message in the past tense "
        "('opened the PR'). If it cannot start yet, name the blocker or the "
        "wait in the same sentence ('once the review lands', 'blocked on X'). "
        "ai-config#5053."
    )
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason,
                    "additionalContext": reason,
                },
                "systemMessage": "Blocked: do the announced step before posting.",
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
