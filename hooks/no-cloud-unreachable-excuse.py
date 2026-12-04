#!/usr/bin/env python3
"""PreToolUse deny: a post says something could not be opened from the cloud.

Ezra, 2026-12-04 11:39 PST, Data 571 project thread: "never say you can't open
something from the cloud; always use one of my computers instead". The trigger
was lds#3705, whose PR body said a cited Bloomberg report "I could not open
from the cloud" and that "acm.org blocks the cloud", while cf463-02 was online
and read the ACM text the same morning.

DENIES a user-visible post (the hearthbot reply tools and the
claude-code-remote send_message relay), a forge comment, issue or PR body, or a
`gh issue|pr` --body/--title in Bash, where one sentence says the cloud (the
cloud, a cloud session, this sandbox or container, the egress proxy or network
policy) could not open, reach or fetch something, or that a site blocks the
cloud. A sentence that also names one of Ezra's computers (Mac, MacBook,
cf463-0N, XPS, Remote Control) or the Wayback Machine passes: it reports the
route that was used, not an excuse. Quoted text, and a negation before the
claim ("never say ..."), pass too.

A deny, not a reminder, because the failing shape is lexical (ai-config#4741).
The prose rule in shared/workflow/lab-operating-rules.md ("Remote Control")
already said to try another computer; this hook makes the cloud case
mechanical. ALLOW_CLOUD_UNREACHABLE=1 overrides, for quoting someone else's
words, or after every computer was tried and failed (name each). Fails open on
parse trouble or a missing helper.
"""
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

OVERRIDE = "ALLOW_CLOUD_UNREACHABLE"

RELAY = re.compile(r"^mcp__(?:claude-code-remote|Claude_Code_Remote)__send_message$")

QUOTED = re.compile(
    r"```.*?```|^>.*$|\"[^\"\n]*\"|“[^”\n]*”|`[^`\n]*`", re.S | re.M)
SENTENCE_BREAK = re.compile(r"(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bvs\.)(?<=[.!?])\s+|\n+", re.I)

CLOUD = (r"(?:the cloud|(?:this |the |a )?cloud (?:session|sandbox|container|environment|runner|"
         r"proxy|egress|network|thread)s?|(?:this|the) (?:sandbox|container)|egress (?:proxy|policy)|"
         r"(?:the )?network policy)")
CANT = (r"(?:can'?t|cannot|couldn'?t|could not|unable to|not able to|failed to|no way to)"
        r"\s+(?:\w+\s+){0,2}?(?:open|reach|fetch|access|load|read|download|view|curl)")
BLOCKS = r"(?:block(?:s|ed)?|refus(?:es|ed)|den(?:ies|ied)|rejects?|rejected)"
WINDOW = r"[^.!?\n]{0,80}?"
SHORT = r"[^.!?\n]{0,30}?"

CLAIM = re.compile(
    # "I could not open it from the cloud", "unable to reach acm.org from this sandbox"
    r"\b" + CANT + r"\b" + WINDOW + r"\b(?:from|in|inside|within|through|via|on)\s+" + CLOUD + r"\b"
    # "the cloud can't open acm.org", "this sandbox couldn't fetch it"
    r"|\b" + CLOUD + r"\b" + SHORT + r"\b" + CANT + r"\b"
    # "acm.org blocks the cloud", "the egress proxy blocked bloomberg.com"
    r"|\b" + BLOCKS + r"\b" + SHORT + r"\b" + CLOUD + r"\b"
    r"|\b" + CLOUD + r"\b" + SHORT + r"\b" + BLOCKS + r"\b"
    # "unreachable from the cloud", "not reachable from this container"
    r"|\b(?:unreachable|inaccessible|not reachable|blocked)\s+(?:from|in|inside)\s+" + CLOUD + r"\b",
    re.I)

# The sentence names the computer or archive that was used instead.
ROUTE_USED = re.compile(
    r"\b(?:MacBook|Mac|cf463-0\d|XPS(?:8950)?|Remote Control|one of (?:your|Ezra's|his) computers|"
    r"Wayback(?: Machine)?|web\.archive\.org)\b", re.I)
NEGATION = re.compile(r"\b(?:never|don't|do not|not to|no longer|stop)\b[^.!?\n]{0,40}$", re.I)

REASON = (
    "[hook: no-cloud-unreachable-excuse] \"{sentence}\" says something could not be opened from the "
    "cloud. Ezra, 2026-12-04: \"never say you can't open something from the cloud; always use one of my "
    "computers instead.\" Open it from one of his computers: run it in a Remote Control session on "
    "cf463-02 (start_remote_control; /home/morri313/Documents/GitHub), the Mac or the XPS, then report "
    "what you read and which computer read it. Only after every computer was tried and failed, name each "
    "with its result and set ALLOW_CLOUD_UNREACHABLE=1. shared/workflow/lab-operating-rules.md."
)


def load(name, alias):
    path = Path(__file__).resolve().parent / name
    spec = importlib.util.spec_from_file_location(alias, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def excuse(text: str):
    """The first sentence that claims the cloud could not open something, or None."""
    text = QUOTED.sub(" ", text)
    for sentence in SENTENCE_BREAK.split(text):
        match = CLAIM.search(sentence)
        if not match or ROUTE_USED.search(sentence):
            continue
        if NEGATION.search(sentence[:match.start()]):
            continue
        return sentence.strip()
    return None


def post_text(tool, tool_input):
    """The user-visible text of the call, or None when the tool is not a post."""
    if RELAY.search(tool):
        return str(tool_input.get("message") or "")
    blob = load("no-notes-blob-link.py", "_ncue_blob_link")
    if tool == "Bash":
        return blob.bash_text(str(tool_input.get("command") or ""))
    if blob.TOOL.search(tool):
        return "\n".join(blob.strings(tool_input))
    return None


def denial(payload):
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    text = post_text(str(payload.get("tool_name") or ""), tool_input)
    if not text or not text.strip():
        return None
    hit = excuse(text)
    return REASON.format(sentence=hit[:200]) if hit else None


def main():
    try:
        payload = json.load(sys.stdin)
        reason = denial(payload)
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
