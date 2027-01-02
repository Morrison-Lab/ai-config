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
edit_message, message_coordinator; a relay to the coordinator counts because
the coordinator passes it on to the person) that carries a `claude plugin update`, `install`,
`marketplace update` or `marketplace add` command, or `/plugin update` or
`install`, outside a report or a discussion of it.

The test runs per SENTENCE (split at `.`, `!`, `?`, `;` and line breaks), so
a cue elsewhere in the paragraph ("You can now start a new session") does not
turn a report into a hand-off. A sentence holding the command passes only when
a word BEFORE the command in that sentence

  * reports what ran: a past-tense action verb (ran, updated, installed,
    executed, upgraded, refreshed), or
  * discusses or quotes the command: hook, rule, deny/denies, issue, PR,
    asked, said, wrote.

The word must come first so that "Run `...` on the Mac, I updated the XPS"
is still a hand-off (review of ai-config#6570).

`message_thread` is left out on purpose: a brief to another thread is
delegation, and that thread runs the command through Remote Control itself.

Every other sentence with the command is a hand-off, whatever its wording:
"The Mac still needs `...`", "Try `...` there", a bare command line. A whitelist
of imperative cues missed most real wordings in review, so the default is deny.
A fenced block holding the command is a block to paste and is denied unless
the line just before it reports what ran ("Ran:").

RELEASE
-------
The person's own latest prompt asking for the command ("what's the command
to update the plugin?", "how do I update the plugin?") releases the deny for
that turn, since then the command is the answer. A complaint that mentions a
command ("why did you give me a command?") does not. Only a user-role text
block counts, never a relay.

Not covered: a plain chat reply in a CLI session, which is assistant text and
reaches no PreToolUse hook. A CLI session runs on the person's machine and can
run the command in its own shell, so the rule text covers it.

Fails OPEN on any parse trouble.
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

TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message"
    r"|message_coordinator)$"
)
CMD_RX = re.compile(
    r"(?:\bclaude\s+|(?<![\w/])/)plugins?\s+"
    r"(?:marketplace\s+(?:update|add)|update|install)\b", re.I)
FENCE_RX = re.compile(r"```.*?```|~~~.*?~~~", re.S)
# A sentence ends at . ! ? ; or a line break. A period inside a word
# (`ai-config@Morrison-Lab`, `lab-operating-rules.md`) is not an end.
SENTENCE_SPLIT_RX = re.compile(r"[.!?;](?=\s|$)|\n")
REPORT_RX = re.compile(
    r"\b(?:ran|updated|installed|executed|upgraded|refreshed|reran|re-ran)\b",
    re.I)
DISCUSS_RX = re.compile(
    r"\b(?:hooks?|rules?|deny|denies|denied|issues?|PRs?|asked|said|wrote)\b",
    re.I)
# The typographic apostrophe is built with chr() so this file stays ASCII
# (shared/coding/ascii-punctuation-in-source.md).
_APOS = "['" + chr(0x2019) + "]"
ASK_RX = re.compile(
    r"\bwhat(?:" + _APOS + r"s| is| are)\s+the\s+commands?\b"
    r"|\b(?:give|send|show|tell)\s+me\s+the\s+commands?\b"
    r"|\bhow\s+(?:do|can|would|should)\s+i\s+(?:update|install|refresh)\b"
    r"|\bwhat\s+do\s+i\s+(?:type|run)\b",
    re.I)
PLUGIN_RX = re.compile(r"\bplugin\b", re.I)

ROOT = os.path.dirname(os.path.realpath(__file__))
MESSAGE = os.path.join(ROOT, "messages", "no-plugin-update-handoff.md")
FALLBACK = (
    "[hook: no-plugin-update-handoff] This message hands the person a plugin "
    "CLI command to run. Run it yourself on each of his reachable machines "
    "through Remote Control (start_remote_control), and report which machines "
    "you updated. If none can be reached, say which ones you tried and what "
    "each returned (lab-operating-rules.md#remote-control, ai-config#6565).")


def _reported_or_discussed(sentence):
    """True when a report or discussion word comes before the command."""
    lead = sentence[:CMD_RX.search(sentence).start()]
    return bool(REPORT_RX.search(lead) or DISCUSS_RX.search(lead))


def handoff(text):
    """The first fence or sentence that hands over a plugin command, or None."""
    for fence in FENCE_RX.finditer(text):
        if not CMD_RX.search(fence.group(0)):
            continue
        before = text[:fence.start()].rstrip().rsplit("\n", 1)[-1]
        if not REPORT_RX.search(before):
            return fence.group(0).strip()
    prose = FENCE_RX.sub("\n", text)
    for sentence in SENTENCE_SPLIT_RX.split(prose):
        if CMD_RX.search(sentence) and not _reported_or_discussed(sentence):
            return sentence.strip()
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
    for record in transcript_records(path):
        try:
            text = _user_text(record)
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
