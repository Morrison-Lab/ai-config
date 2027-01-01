#!/usr/bin/env python3
"""PreToolUse deny: a reply to feedback that links a PR preview says which items are in scope.

Ezra, 2026-12-01 10:50 PM PST, in the Machine Learning course project, while
reviewing the preview of lds#3507: "I'm passing you links from the 3507 preview
since that's what I'm reviewing, but some of these issues are unrelated to
3507; are you considering that?" and "haven't I told you to distinguish
relevant from separate issues when I provide feedback based on previews?".
Every linked item had gone into lds#3507, and a dozen came back out as separate
issues (lds#3524 to lds#3529). Rule: shared/workflow/post-feedback-to-pr.md,
"Triage feedback given through a preview".

Whether an item is in scope is a judgment no regex can make, so the hook does
not judge it. It denies the reply that skips the judgment, which is decidable:
DENIES an mcp__hearthbot__post_message when
- the user's latest message links a PR preview (a `pr-preview/pr-<N>/` path);
- no post_message since that message stated the triage;
- this reply does not state it either.
A reply states the triage when its typed text says in scope / out of scope,
separate issue / thread / PR, unrelated to, or has a `Triage:` line.
Quoted, fenced and code-span text does not count (typed_text strips it), and
a link quoted in the user's message does not count either.
ALLOW_PREVIEW_FEEDBACK_WITHOUT_TRIAGE=1 overrides.
Fails open on parse trouble or a missing helper.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
_LIB = os.path.join(os.path.dirname(HERE), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

OVERRIDE = "ALLOW_PREVIEW_FEEDBACK_WITHOUT_TRIAGE"
POST = "mcp__hearthbot__post_message"
PREVIEW = re.compile(r"\bpr-preview/pr-\d+/", re.I)
TRIAGED = re.compile(
    r"\b(?:in|out\s+of)[\s-]scope\b"
    r"|\bseparate\s+(?:issues?|threads?|PRs?|pull\s+requests?)\b"
    r"|\bunrelated\s+to\b"
    r"|^\s*Triage:", re.I | re.M)

REASON = (
    "[hook: no-preview-feedback-without-triage] The user's latest message links a PR preview, "
    "and no reply since then says which items belong to that PR. Ezra, 2026-12-01: \"haven't I "
    "told you to distinguish relevant from separate issues when I provide feedback based on "
    "previews?\" A preview link names a page, not the scope. For each item, say whether it is "
    "in scope for the PR (the PR changed that content) or a separate issue, and route each "
    "separate issue to its own issue, thread and PR. See shared/workflow/post-feedback-to-pr.md."
)


def _load(name):
    from sibling import load_sibling
    return load_sibling(__file__, name, required=True)


def post_text(block):
    if block.get("type") != "tool_use" or block.get("name") != POST:
        return None
    return str((block.get("input") or {}).get("text") or "")


def owed(path, human_text, typed_text):
    """True when the latest human message links a preview and no post since stated the triage."""
    pending = False
    for m in transcript_records(path):
        if m.get("isSidechain"):
            continue
        role = m.get("type") or m.get("role")
        if role == "user":
            text = human_text(m)
            if text is not None and text.strip():
                pending = bool(PREVIEW.search(typed_text(text)))
        elif role == "assistant" and pending:
            blocks = (m.get("message") or {}).get("content") or []
            for b in blocks if isinstance(blocks, list) else []:
                text = post_text(b) if isinstance(b, dict) else None
                if text is not None and TRIAGED.search(typed_text(text)):
                    pending = False
    return pending


def denial(payload):
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    if payload.get("tool_name") != POST:
        return None
    text = str((payload.get("tool_input") or {}).get("text") or "")
    path = payload.get("transcript_path") or ""
    if not path or not os.path.isfile(path):
        return None
    corr = _load("remind-encode-user-correction.py")
    if TRIAGED.search(corr.typed_text(text)):
        return None
    mech = _load("no-user-correction-without-mechanism.py")
    return REASON if owed(path, mech.human_text, corr.typed_text) else None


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
