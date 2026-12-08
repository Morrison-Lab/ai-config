#!/usr/bin/env python3
"""PreToolUse deny: run the plugin update yourself; never hand Ezra the command.

Ezra, 2026-12-08 (CSCI 201 project, ai-config#6565): a thread reported
"plugin is updated on one of your two computers" and gave him the
`claude plugin update` command to run on the other. He replied "always do
that instead of asking me to". The rule is in
shared/workflow/lab-operating-rules.md#remote-control: after an ai-config
change merges, the agent updates the plugin on each of his reachable machines
through Remote Control, and when no machine can be reached it reports which
ones it tried, under the existing "try another computer" rule.

WHY A DENY
----------
The failure is decidable from the outgoing text: a message that hands the
person a plugin CLI command to run. A reminder would arrive after the post had
reached him, which is the moment the rule is broken.

WHAT IT DENIES
--------------
An mcp__hearthbot__ text tool call (post_message, reply, update_message,
edit_message, message_thread, message_coordinator; a relay counts because the
coordinator passes it on) whose paragraph holds a `claude plugin update`,
`claude plugin install` or `claude plugin marketplace update` command AND
either

  * shows that command in a fenced code block (a block to paste), or
  * addresses the reader with it: "you'll / you can / you need to / please /
    run this / paste / in your terminal / when you get a chance", or a line
    that starts with "Run".

A past-tense report ("Updated the plugin on cf463-02 with `claude plugin
update ai-config@Morrison-Lab`") passes: it names the command as what ran.

RELEASE
-------
The person's own latest prompt asking for the command ("what's the command
to update the plugin?") releases the deny for that turn, since then the
command is the answer. Only a user-role text block counts, never a relay.

Not covered: a plain chat reply in a CLI session, which is assistant text and
reaches no PreToolUse hook. A CLI session runs on the person's machine and can
run the command in its own shell, so the rule text covers it.

Fails OPEN on any parse trouble.
"""
import json
import os
import re
import sys

TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message"
    r"|message_thread|message_coordinator)$"
)
CMD_RX = re.compile(
    r"\bclaude\s+plugins?\s+(?:marketplace\s+update|update|install)\b", re.I)
FENCE_RX = re.compile(r"```.*?```|~~~.*?~~~", re.S)
# The typographic apostrophe is built with chr() so this file stays ASCII
# (shared/coding/ascii-punctuation-in-source.md).
_APOS = "['" + chr(0x2019) + "]"
CUE_RX = re.compile(
    r"\byou(?:" + _APOS + r"ll| will| can| could| should| need to| may want to"
    r"| have to| might| just)\b"
    r"|\bplease\b|\bpaste\b|\brun (?:this|these|the following|it)\b"
    r"|\bin (?:a|your) terminal\b|\bwhen you get a (?:chance|moment)\b"
    r"|^[ \t]*(?:[-*]\s+|\d+\.\s+)?run\b",
    re.I | re.M,
)
ASK_RX = re.compile(
    r"\b(?:command|how (?:do|can|would) i|what do i (?:type|run))\b", re.I)
PLUGIN_RX = re.compile(r"\bplugin\b", re.I)

ROOT = os.path.dirname(os.path.realpath(__file__))
MESSAGE = os.path.join(ROOT, "messages", "no-plugin-update-handoff.md")
FALLBACK = (
    "[hook: no-plugin-update-handoff] This message hands the person a plugin "
    "CLI command to run. Run it yourself on each of his reachable machines "
    "through Remote Control (start_remote_control), and report which machines "
    "you updated. If none can be reached, say which ones you tried and what "
    "each returned (lab-operating-rules.md#remote-control, ai-config#6565).")


def handoff(text):
    """The first paragraph that hands over a plugin command, or None."""
    for paragraph in re.split(r"\n\s*\n", text):
        if not CMD_RX.search(paragraph):
            continue
        if any(CMD_RX.search(f) for f in FENCE_RX.findall(paragraph)):
            return paragraph.strip()
        if CUE_RX.search(FENCE_RX.sub(" ", paragraph)):
            return paragraph.strip()
    # A fence that spans blank lines is split above; check whole fences too.
    for fence in FENCE_RX.findall(text):
        if CMD_RX.search(fence):
            return fence.strip()
    return None


def _user_text(rec):
    """Typed user text of a transcript record, or None for anything else."""
    if not isinstance(rec, dict) or rec.get("isSidechain") or rec.get("isMeta"):
        return None
    msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
    if (rec.get("type") or msg.get("role")) != "user":
        return None
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return None
    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return None
    return " ".join(b.get("text") or "" for b in content
                    if isinstance(b, dict) and b.get("type") == "text")


def user_asked(path):
    """True when the latest typed user prompt asks for the plugin command."""
    if not path or not os.path.isfile(path):
        return False
    last = None
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                text = _user_text(json.loads(line))
            except Exception:
                continue
            if text is not None:
                last = text
    if not last:
        return False
    # A relayed note or a cited message from someone else is not the ask.
    last = re.sub(r"<note>.*?</note>|<system-reminder>.*?</system-reminder>",
                  " ", last, flags=re.S)
    return bool(ASK_RX.search(last) and PLUGIN_RX.search(last))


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
    if user_asked(payload.get("transcript_path") or ""):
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
