#!/usr/bin/env python3
"""Stop-hook guard: a Stopping Point line tells the truth about the UMS pass.

It must not say that the pass was not run, nor that it was when no pass is in
the transcript.

THE MEASURED CASE (2026-11-08, Morrison-Lab project thread; ai-config#5133)
---------------------------------------------------------------------------
The gha owner thread ended several pauses with a line such as
`**Stopping Point**: Not clean; UMS not yet run`. `run-ums-proactively.md`
says to run the pass at the first pause, that a merge or clean verdict is a
trigger, and (2nd occurrence, 2026-10-29) that writing "a pass is owed" in a
stopping-point line is not a deferral. Prose failed twice; Ezra wrote
"wtf ums". `require-stopping-point.py` only checks that a declaration exists.

WHAT IT CHECKS
--------------
Any user-visible output of the current turn (reply-tool payload or assistant
text since the person last wrote), outside code fences, has a line that opens
with `Stopping Point`, and the last such line that names UMS says UMS was not run: "UMS not (yet) run /
executed / done / completed", "UMS pending / owed / skipped / deferred",
"UMS still to run", "will run UMS later", "no UMS". The remedy is to run the
`ums` skill now and restate the line in the past tense ("UMS executed").

Only the last line that names UMS counts, because it supersedes the earlier ones.
A later line that does not name UMS supersedes nothing. The turn can hold
an older one: a message that reaches a session in a form the turn boundary does
not know keeps the earlier replies in the turn, and the hook then quoted the
first reply's line at every later stop (ai-config#6957, #6897, #6879).

THE FALSE CLAIM (ai-config#4670)
--------------------------------
On 2026-10-22 a session twice ended a turn with "Clean stopping point reached
--- session done; UMS executed" when it had run no pass. So a last line that
says "UMS executed" is refused when the whole transcript holds no UMS tool
call, as `require-ums-before-resolve.py` counts one: a UMS skill, a subagent or
a shell command that names it, or a write to the shared rules. Neither a
write to project memory nor a `post-merge` skill call is a pass by itself: the
last step of `post-merge` is to run `ums`.

Limits: a pass from an earlier turn satisfies the check, because a short reply
after a finished pass rightly repeats the line. Other wordings ("ran UMS") are
not checked.

Why a deny and not a reminder: no state can tell the hook the pass is not
owed, because the rule has no exemption -- every pause runs it first. Blocks
once per turn through agent_notice.stop_notice, so a session that truly
cannot run the pass (no tools) is not trapped. Fails open on any parse
trouble.
"""
import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.realpath(__file__))
_LIB = os.path.join(os.path.dirname(_HERE), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

try:
    from sibling import load_sibling
except ImportError as _exc:
    print(f"no-ums-deferral-in-stopping-point: cannot load scripts/lib/sibling.py "
          f"({_exc}); not checking", file=sys.stderr)
    load_sibling = None

try:
    from agent_notice import stop_notice
except Exception:  # pragma: no cover - library missing in an odd install
    def stop_notice(payload, message, hook):  # noqa: D103
        if payload.get("stop_hook_active"):
            return json.dumps({"systemMessage": message})
        return json.dumps({"decision": "block", "reason": message, "systemMessage": message})

try:
    from fences import strip_fences
except Exception:  # pragma: no cover
    def strip_fences(text):  # noqa: D103
        return re.sub(r"```.*?```|~~~.*?~~~", " ", text, flags=re.S)

HOOK = "no-ums-deferral-in-stopping-point"

RX_LINE = re.compile(
    r"^[ \t]*(?:[-*][ \t]+|\d+\.[ \t]+|#{1,6}[ \t]+)?(?:\*\*)?Stopping Point\b[^\n]*",
    re.I | re.M,
)
_UMS = r"(?:UMS|update[- ]memories(?:[- ]and[- ]skills)?|memory pass|lessons[- ]learned pass)"
RX_UMS = re.compile(r"\b" + _UMS + r"\b", re.I)
_NOT = (
    r"(?:not|never|(?:has|have|had|did|do|does|was|is|are|were|wo|would|should|could|ca)n[^\w\s]t|"
    r"yet to|still to|still need(?:s|ed)? to|"
    r"pending|owed|outstanding|skipped|deferred|postponed|next|later|queued|todo)"
)
RX_DEFER = re.compile(
    r"\b" + _UMS + r"\b[^;.,\n]{0,40}?\b" + _NOT + r"\b"          # UMS not yet run
    r"|\b" + _NOT + r"\b[^;.,\n]{0,25}?\b" + _UMS + r"\b"          # not run UMS / pending UMS
    r"|\b(?:will|to|going to|should)\s+(?:be\s+)?(?:run|ran|do|done)\b[^;.\n]{0,20}\b" + _UMS + r"\b"
    r"|\bno\s+" + _UMS + r"\b",
    re.I,
)
RX_CLAIM = re.compile(r"\bUMS executed\b", re.I)


# `turn_outputs` comes from no-park-on-tracked-blocker.py; without it the
# hook does not check (scripts/lib/sibling.py).
_PARK = _RESOLVE = None
if load_sibling is not None:
    _PARK = load_sibling(__file__, "no-park-on-tracked-blocker.py", "no_park_turn")
    _RESOLVE = load_sibling(__file__, "require-ums-before-resolve.py", "ums_resolve")


def ums_line(text):
    """The last Stopping Point line naming UMS, or ""."""
    lines = [line for line in RX_LINE.findall(strip_fences(text)) if RX_UMS.search(line)]
    return lines[-1].strip() if lines else ""


def no_pass_in(path):
    """True when the transcript can be read and holds no UMS tool call."""
    if getattr(_RESOLVE, "tool_names", None) is None:
        return False
    try:
        return not _RESOLVE.ums_anywhere(path)
    except Exception as exc:  # the word list or the transcript cannot be read
        print(f"no-ums-deferral-in-stopping-point: cannot look for a UMS pass "
              f"({exc}); not checking the claim", file=sys.stderr)
        return False


MESSAGE = (
    "Your Stopping Point line says the UMS pass was not run: \"{hit}\".\n\n"
    "Standing rule (shared/workflow/run-ums-proactively.md; Ezra, 2026-11-08: "
    "\"wtf ums\"): run UMS before the pause, never list it as owed. Run the "
    "`ums` skill now: record this turn's learnings in their global home, then "
    "restate the Stopping Point line in the past tense (\"UMS executed\")."
)

FALSE_CLAIM = (
    "Your Stopping Point line says UMS was executed, and this transcript holds no "
    "UMS pass: \"{hit}\".\n\n"
    "Run the `ums` skill now, then write the line again. When nothing was learned, "
    "run it anyway, because the run is what makes the line true (ai-config#4670)."
)


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    path = payload.get("transcript_path")
    turn_outputs = getattr(_PARK, "turn_outputs", None)
    if not isinstance(path, str) or turn_outputs is None:
        return 0
    text = "\n\n".join(turn_outputs(path))
    hit = ums_line(text) if text else ""
    if RX_DEFER.search(hit):
        message = MESSAGE
    elif RX_CLAIM.search(hit) and no_pass_in(path):
        message = FALSE_CLAIM
    else:
        return 0
    print(stop_notice(payload, message.format(hit=hit[:200]), HOOK))
    return 0


if __name__ == "__main__":
    sys.exit(main())
