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
claim ("never say ..."), pass too. A session whose transcript already shows a
`start_remote_control` call passes, so a thread that did try a computer can
report that it failed there too (adopted from ai-config#6513). So does a
session that requested access to a policy-blocked host (request_access or
update_environment, per no-blocked-host-without-access-request.py), which may
report that the request was declined or that the site's own server refused.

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

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: nothing to judge by, so nothing is refused
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)
    transcript_records = None

OVERRIDE = "ALLOW_CLOUD_UNREACHABLE"

RELAY = re.compile(r"^mcp__(?:claude-code-remote|Claude_Code_Remote)__(?:send_message|create_session)$")

# A blockquote ends at its own line: DOTALL is scoped to the fenced block alone.
QUOTED = re.compile(
    r"(?s:```.*?```)|^>[^\n]*|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d|`[^`\n]*`", re.M)
SENTENCE_BREAK = re.compile(r"(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bvs\.)(?<=[.!?])\s+|\n+", re.I)

# Where the cloud is the place: "from the cloud", "in this sandbox".
PLACE = (r"(?:the cloud|(?:this |the |a )?cloud (?:session|sandbox|container|environment|runner|"
         r"proxy|egress|network|thread)s?|(?:this|the) (?:sandbox|container|environment)|"
         r"egress (?:proxy|policy)|(?:the )?network policy)")
# Where the cloud is the subject: a bare "the container" is left out, so a local
# Docker or bubblewrap error ("the container failed to read /etc/x") passes.
SUBJECT = (r"(?:the cloud|(?:this |the |a )?cloud (?:session|sandbox|container|environment|runner|"
           r"proxy|egress|network|thread)s?|(?:the )?egress (?:proxy|policy)|(?:the )?network policy)")
GATEKEEPER = r"(?:(?:the )?egress (?:proxy|policy)|(?:the )?network policy|(?:the )?cloud (?:proxy|egress|network))"
CANT = (r"(?:can'?t|cannot|couldn'?t|could not|unable to|(?:was |were |am |is )?not able to|"
        r"wasn'?t able to|failed to|no way to)"
        r"\s+(?:\w+\s+){0,2}?(?:open|reach|fetch|access|load|read|download|view|curl)")
BLOCKS = r"(?:(?:is |are |was )?(?:block(?:s|ed|ing)?|refus(?:es|ed|ing)|den(?:ies|ied|ying)|reject(?:s|ed|ing)?))"
# Sentences are already split, so a dot inside a domain or file name stays in the window.
WINDOW = r"[^\n]{0,80}?"
SHORT = r"[^\n]{0,30}?"

CLAIM = re.compile(
    # "I could not open it from the cloud", "unable to reach acm.org from this sandbox"
    r"\b" + CANT + r"\b" + WINDOW + r"\b(?:from|in|inside|within|through|via|on)\s+" + PLACE + r"\b"
    # "the cloud can't open acm.org", "the cloud session couldn't fetch it"
    r"|\b" + SUBJECT + r"\b" + SHORT + r"\b" + CANT + r"\b"
    # "acm.org blocks the cloud", "acm.org is blocking cloud sessions"
    r"|\b" + BLOCKS + r"\b" + SHORT + r"\b" + SUBJECT + r"\b"
    # "the egress proxy blocked bloomberg.com"; a "cloud runner is blocked on CI" is not a gatekeeper
    r"|\b" + GATEKEEPER + r"\b" + SHORT + r"\b" + BLOCKS + r"\b"
    # "unreachable from the cloud", "isn't reachable from this container", "no internet access in the sandbox"
    r"|\b(?:unreachable|inaccessible|(?:not|isn'?t|wasn'?t) reachable|blocked|not allowlisted|"
    r"no (?:internet|outbound|network) access)\s+(?:from|in|inside|on)\s+" + PLACE + r"\b",
    re.I)

# The sentence, or the next one, names the computer or archive that was used instead.
ROUTE_USED = re.compile(
    r"\b(?:read|opened|open(?:ed)? it|fetched|got|used|ran|run|via|through|using|on|from)\b[^\n]{0,30}?"
    r"(?-i:\b(?:MacBook|Mac)\b)|"
    r"\b(?:read|opened|open(?:ed)? it|fetched|got|used|ran|run|via|through|using|on|from)\b[^\n]{0,30}?"
    r"\b(?:cf463-0\d|XPS(?:8950)?|Remote Control|one of (?:your|Ezra's|his) computers|"
    r"(?:the )?Wayback(?: Machine)?|web\.archive\.org)\b", re.I)
# Handing the step to the user is not a route used ("can you check on your Mac?"),
# and neither is a route that failed ("the Wayback Machine didn't have it").
ASK = re.compile(r"\b(?:can you|could you|would you|please|without)\b"
                 r"|\b(?:didn'?t|did not|has no|had no|doesn'?t) have\b", re.I)
NEGATION = re.compile(r"\b(?:never|don't|do not|not to|no longer|stop)\b[^\n]{0,40}$", re.I)

# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
REASON_FILE = Path(__file__).resolve().parent / "messages" / "no-cloud-unreachable-excuse.md"
REASON_FALLBACK = ("[hook: no-cloud-unreachable-excuse] \"{sentence}\" says something could not be opened "
                   "from the cloud; request access or open it on one of Ezra's computers. "
                   "shared/workflow/lab-operating-rules.md.")


def reason_template() -> str:
    """The deny text, read from REASON_FILE; REASON_FALLBACK if it cannot be read."""
    try:
        return REASON_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return REASON_FALLBACK


def load(name, alias):
    path = Path(__file__).resolve().parent / name
    spec = importlib.util.spec_from_file_location(alias, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def excuse(text: str):
    """The first sentence that claims the cloud could not open something, or None."""
    text = QUOTED.sub(" ", text)
    sentences = [s for s in SENTENCE_BREAK.split(text) if s.strip()]
    for i, sentence in enumerate(sentences):
        match = CLAIM.search(sentence)
        if not match or NEGATION.search(sentence[:match.start()]):
            continue
        if any(ROUTE_USED.search(s) and not ASK.search(s) for s in sentences[i:i + 2]):
            continue
        return sentence.strip()
    return None


def post_text(tool, tool_input):
    """The user-visible text of the call, or None when the tool is not a post."""
    if RELAY.search(tool):
        return "\n".join(str(tool_input.get(k) or "") for k in ("message", "prompt", "brief", "title"))
    blob = load("no-notes-blob-link.py", "_ncue_blob_link")
    if tool == "Bash":
        command = str(tool_input.get("command") or "")
        if re.match(r"\s*" + OVERRIDE + r"=1\b", command):
            return None
        return blob.bash_text(command)
    if blob.TOOL.search(tool):
        return "\n".join(blob.strings(tool_input))
    return None


def tried_a_computer(transcript_path) -> bool:
    """True when this session already called start_remote_control, so a report that it failed may stand."""
    if transcript_records is None:
        return True  # the calls cannot be read, so nothing is refused
    if not transcript_path:
        return False
    try:
        for record in transcript_records(transcript_path):
            content = (record.get("message") or {}).get("content")
            if isinstance(content, list) and any(
                    isinstance(block, dict) and block.get("type") == "tool_use"
                    and str(block.get("name", "")).endswith("start_remote_control")
                    for block in content):
                return True
    except OSError:
        return False
    return False


def denial(payload):
    if os.environ.get(OVERRIDE) == "1" or not isinstance(payload, dict):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    text = post_text(str(payload.get("tool_name") or ""), tool_input)
    if not text or not text.strip():
        return None
    hit = excuse(text)
    transcript_path = payload.get("transcript_path")
    if not hit or tried_a_computer(transcript_path):
        return None
    access = load("no-blocked-host-without-access-request.py", "_ncue_access")
    if access.NAMES_REQUEST.search(hit) or access.requested_access(transcript_path):
        return None
    return reason_template().replace("{sentence}", hit[:200])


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
