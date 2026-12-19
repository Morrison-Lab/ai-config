#!/usr/bin/env python3
"""PreToolUse deny: run a refused GitHub settings step on Ezra's computer.

Ezra, 2026-12-17 (Infra project, ai-config#5408): a thread's ruleset PUT got
403 from the cloud, and it asked him to add a required check in Settings. He
replied "do it for me, using local if needed", then "remember this option".
The rule is in shared/workflow/lab-operating-rules.md#remote-control: when
GitHub refuses a step from the cloud, or the step needs his credentials, the
agent starts Remote Control on one of his computers and runs it there.

WHY A DENY
----------
The failure is visible in the outgoing text: a message that names a refusal
(403, forbidden, refused, not permitted) and hands the person a settings step,
without saying Remote Control was tried. A reminder would arrive after the
post had reached him, which is the moment the rule is broken.

WHAT IT DENIES
--------------
An mcp__hearthbot__ text tool call (post_message, reply, update_message,
edit_message, message_coordinator; a relay to the coordinator counts because
the coordinator passes it on) whose text has all three of:

  * a refusal word: 403, forbidden, refused, not permitted, permission denied;
  * the word "settings";
  * an ask aimed at the person ("please", "could you", "can you",
    "you need to", "you'll need to", "you can") followed within the sentence
    by add, enable, set, change, turn on, update or configure.

It passes when the text mentions Remote Control, which is how a message says
the route was tried or is running, and names the fallback that rule allows.

RELEASE
-------
None beyond the Remote Control mention: the rule's own fallback (every
computer tried, or the approval card declined) is reported by naming Remote
Control.

Fails OPEN on any parse trouble.
"""
import json
import os
import re
import sys

TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message"
    r"|message_coordinator)$"
)
REFUSAL_RX = re.compile(
    r"\b403\b|\bforbidden\b|\brefused\b|\bnot permitted\b"
    r"|\bpermission denied\b", re.I)
SETTINGS_RX = re.compile(r"\bsettings\b", re.I)
_APOS = "['" + chr(0x2019) + "]"
ASK_RX = re.compile(
    r"\b(?:please|could you|can you|you need to|you" + _APOS
    + r"ll need to|you can)\b[^.!?\n]{0,120}?"
    r"\b(?:add|enable|set|change|turn on|update|configure)\b", re.I)
RC_RX = re.compile(r"\bremote[ -]control\b", re.I)

ROOT = os.path.dirname(os.path.realpath(__file__))
MESSAGE = os.path.join(ROOT, "messages", "no-settings-handoff-after-403.md")
FALLBACK = (
    "[hook: no-settings-handoff-after-403] This message hands the person a "
    "settings step that GitHub refused from the cloud. Run it on his computer "
    "instead: start Remote Control yourself with the exact call and the "
    "read-back to report (lab-operating-rules.md#remote-control, Ezra "
    "2026-12-17). Hand him the step only after every computer was tried or he "
    "declined the approval card, and name Remote Control when you say so.")


def handoff(text):
    """True when the text pairs a refusal with a settings ask and no RC."""
    if RC_RX.search(text):
        return False
    return bool(REFUSAL_RX.search(text) and SETTINGS_RX.search(text)
                and ASK_RX.search(text))


def reason():
    try:
        with open(MESSAGE, encoding="utf-8") as fh:
            return " ".join(fh.read().split())
    except OSError:
        return FALLBACK


def decide(payload):
    if not isinstance(payload, dict):
        return None
    if not TOOL_RX.match(str(payload.get("tool_name") or "")):
        return None
    inp = payload.get("tool_input")
    text = inp.get("text") if isinstance(inp, dict) else None
    if not isinstance(text, str) or not handoff(text):
        return None
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason(),
    }}


def main() -> int:
    try:
        out = decide(json.load(sys.stdin))
    except Exception:
        return 0
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
