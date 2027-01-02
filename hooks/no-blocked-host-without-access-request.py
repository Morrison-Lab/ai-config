#!/usr/bin/env python3
"""PreToolUse deny: a post reports a policy-blocked host with no access request.

Ezra, 2026-12-10, CSCI 201 project: "cai: always request domain access". A
thread had replied "This session's network settings block `stanford.edu`" and
"If you allow `stanford.edu` in the environment's network settings, I'll read
both", when the built-in browser's request_access (and an update_environment
card) could ask for the host in one call. Both routes then worked that night.

DENIES a user-visible post (the hearthbot reply tools, the claude-code-remote
send_message relay, a forge comment, issue or PR body, or a `gh issue|pr`
--body/--title in Bash) where one sentence either says the session's network
settings, network policy, allowlist, allowed domains or agent proxy block a
host, or asks the reader to allow or allowlist a host in those settings, while
this session's transcript shows no access request: no tool call whose name ends
in `request_access` or `update_environment`. Quoted text, fenced blocks and a
negation before the claim ("never ask Ezra to allow ...") pass.

The post-text extraction, quoting and sentence splitting are reused from
no-cloud-unreachable-excuse.py, the sibling rule for a host that cannot be
opened from the cloud at all. ALLOW_BLOCKED_HOST_REPORT=1 overrides, for
quoting someone else's words. Fails open on parse trouble or a missing helper.
"""
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: nothing to judge by, so nothing is refused
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)
    transcript_records = None

OVERRIDE = "ALLOW_BLOCKED_HOST_REPORT"

SETTINGS = (r"(?:(?:the |this |its |your )?(?:session'?s |environment'?s |cloud )?"
            r"(?:network (?:settings|policy|access(?: settings)?)|egress (?:proxy|policy)|"
            r"allow-?list|allowed domains|agent proxy|proxy)s?)")
BLOCKS = r"(?:block(?:s|ed|ing)?|den(?:ies|ied|ying)|refus(?:es|ed|ing)|reject(?:s|ed|ing)?|disallow(?:s|ed)?)"
WINDOW = r"[^\n]{0,60}?"
# A domain name (a dotted word with a letters-only last label) or a word naming one, then the rest of the window.
HOST_OBJECT = (r"[^\n]{0,40}?(?:\b[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}\b|\b(?:host|domain|site)s?\b)"
               r"[^\n]{0,40}?")

CLAIM = re.compile(
    # "This session's network settings block stanford.edu", "the proxy refused stanford.edu"
    r"\b" + SETTINGS + r"\b" + WINDOW + r"\b" + BLOCKS + r"\b"
    # "stanford.edu is blocked by the network policy"
    r"|\b(?:is|are|was|were|got|gets)\s+" + BLOCKS + r"\s+(?:by|in|under)\s+" + SETTINGS + r"\b"
    # "stanford.edu is not on the allowlist", "isn't in the allowed domains"
    r"|\b(?:not|isn'?t|aren'?t|wasn'?t)\s+(?:on|in)\s+" + SETTINGS + r"\b"
    # "If you allow stanford.edu in the environment's network settings", "add the host to the allowed domains";
    # the object must look like a host, so "add the script to the allowlist in the repo" passes
    r"|\b(?:allow|allowlist|whitelist|add|unblock|enable)\b" + HOST_OBJECT + r"\b(?:in|to|under|on)\s+" + SETTINGS + r"\b"
    # "paste these lines into the session's settings"
    r"|\bpaste\b" + WINDOW + r"\binto\s+(?:the |this |your )?(?:session'?s |environment'?s )?settings\b",
    re.I)


def load(name, alias):
    path = Path(__file__).resolve().parent / name
    spec = importlib.util.spec_from_file_location(alias, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# The sentence names the access request itself: a report of the route taken, or the rule being stated.
NAMES_REQUEST = re.compile(r"\brequest(?:s|ed|ing)?\b[^\n]{0,40}?\b(?:access|it|the host|the domain)\b"
                           r"|request_access|update_environment", re.I)


def blocked_host_report(text: str, sibling):
    """The first sentence that reports a policy block or asks for a settings change, or None."""
    text = sibling.QUOTED.sub(" ", text)
    for sentence in (s for s in sibling.SENTENCE_BREAK.split(text) if s.strip()):
        match = CLAIM.search(sentence)
        if (match and not sibling.NEGATION.search(sentence[:match.start()])
                and not NAMES_REQUEST.search(sentence)):
            return sentence.strip()
    return None


def requested_access(transcript_path) -> bool:
    """True when this session called a request_access or update_environment tool."""
    if transcript_records is None:
        return True  # the calls cannot be read, so nothing is refused
    if not transcript_path:
        return False
    try:
        for record in transcript_records(transcript_path):
            content = (record.get("message") or {}).get("content")
            if isinstance(content, list) and any(
                    isinstance(block, dict) and block.get("type") == "tool_use"
                    and str(block.get("name", "")).endswith(("request_access", "update_environment"))
                    for block in content):
                return True
    except OSError:
        return False
    return False


REASON = (
    "[hook: no-blocked-host-without-access-request] \"{sentence}\" reports a host that the session's "
    "network settings block, or asks for one to be allowed, but this session has made no access request. "
    "Ezra, 2026-12-10: \"always request domain access\". Request it yourself now: the built-in browser's "
    "request_access (the site's URL, scope once or site), or update_environment adding the host so he "
    "approves it on a card. Then retry the fetch and report the request and its result. "
    "shared/workflow/standing-habits-from-ezra.md#request-access-to-a-blocked-host. "
    "A shell command that only quotes someone else's words can take the prefix ALLOW_BLOCKED_HOST_REPORT=1."
)


def denial(payload):
    if os.environ.get(OVERRIDE) == "1" or not isinstance(payload, dict):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    tool = str(payload.get("tool_name") or "")
    if tool == "Bash" and re.match(r"\s*" + OVERRIDE + r"=1\b", str(tool_input.get("command") or "")):
        return None
    sibling = load("no-cloud-unreachable-excuse.py", "_nbh_cloud")
    text = sibling.post_text(tool, tool_input)
    if not text or not text.strip():
        return None
    hit = blocked_host_report(text, sibling)
    if not hit or requested_access(payload.get("transcript_path")):
        return None
    return REASON.format(sentence=hit[:200])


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
