#!/usr/bin/env python3
"""PreToolUse guard: a project thread's post must pass the PR-status checks before it is sent.

Three Stop hooks judge what a reply says about a pull request:
`no-announce-unconfirmed-merge.py`, `no-incomplete-check-enumeration.py` and
`no-stale-pr-status.py`. In a project thread the reply goes out through
`mcp__hearthbot__post_message` before the turn ends, so they fire after the
user has read the claim, and the correction is a second message (ai-config#4830).

This hook runs the same three hooks on the text about to be posted. It adds no
matcher of its own, so the two layers cannot drift: it writes a transcript
that ends with the text as the reply, and calls each hook's own `main()`. The
earlier posting calls are left out of that transcript, because a post that
names `git push` or the checker is neither a push nor a check.

A hook that blocks denies the post, with that hook's reason. A hook that only
warns lets the post through and gives the agent the warning. A text is denied
once on a machine: the three hooks match by text and time, so a false alarm must
not stop the same post forever. Fails open on any trouble.
"""
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from sibling import load_sibling
    from tool_names import posted_text
except ImportError as _exc:
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/sibling.py or tool_names.py "
          f"({_exc}); posts are not checked", file=sys.stderr)
    load_sibling = posted_text = None

POSTING_TOOLS = frozenset(f"mcp__hearthbot__{t}" for t in
                          ("post_message", "edit_message", "reply", "update_message"))


def hooks_to_run(text):
    """The Stop hooks whose own matcher hits `text`: each reads the whole transcript, so run no other."""
    enumeration = load_sibling(__file__, "no-incomplete-check-enumeration.py")
    stale = load_sibling(__file__, "no-stale-pr-status.py")
    merge = load_sibling(__file__, "no-announce-unconfirmed-merge.py")
    return [hook for hook, hit in (
        (enumeration, enumeration and enumeration._find_all_claims(text)),
        (stale, stale and stale.find_unnegated_assert(stale.visible_prose(text))),
        (merge, merge and merge.find_announcement(merge.strip_code(text))),
    ) if hit]


def is_post(line):
    """True for a transcript line whose tool call is a posting call."""
    if '"tool_use"' not in line or "mcp__hearthbot__" not in line:
        return False
    try:
        record = json.loads(line)
        blocks = (record.get("message") or {}).get("content")
    except (ValueError, AttributeError):
        return False
    return isinstance(blocks, list) and any(
        posted_text(b) is not None or (isinstance(b, dict) and b.get("name") in POSTING_TOOLS)
        for b in blocks)


def write_trial(transcript, text, out):
    """Copy `transcript` to `out` without its posts, ending with `text` as the reply."""
    if transcript and os.path.isfile(transcript):
        with open(transcript, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                if not is_post(line):
                    out.write(line if line.endswith("\n") else line + "\n")
    out.write(json.dumps({"type": "assistant", "message": {
        "role": "assistant", "content": [{"type": "text", "text": text}]}}) + "\n")


def verdict_of(hook, payload):
    """The JSON a Stop hook's `main()` prints for `payload`, or {}."""
    printed = io.StringIO()
    stdin = sys.stdin
    sys.stdin = io.StringIO(json.dumps(payload))
    try:
        with contextlib.redirect_stdout(printed):
            hook.main()
        found = json.loads(printed.getvalue() or "{}")
    except Exception as exc:  # one broken hook must not silence the other two
        print(f"{os.path.basename(__file__)}: {hook.__name__} failed ({exc})", file=sys.stderr)
        return {}
    finally:
        sys.stdin = stdin
    return found if isinstance(found, dict) else {}


def already_denied(text):
    """True when this text was denied before; records it otherwise."""
    key = hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest()[:16]
    marker = os.path.join(tempfile.gettempdir(), f".claude-status-claim-in-post-{key}")
    if os.path.exists(marker):
        return True
    with contextlib.suppress(OSError):
        open(marker, "w", encoding="utf-8").close()
    return False


def judge(payload, text):
    """(blocking reasons, warnings) the three hooks give for `text` as the reply."""
    hooks = hooks_to_run(text)
    if not hooks:
        return [], []
    with tempfile.TemporaryDirectory() as tmp:
        trial = os.path.join(tmp, "transcript.jsonl")
        with open(trial, "w", encoding="utf-8") as out:
            write_trial(payload.get("transcript_path"), text, out)
        stop = {**payload, "hook_event_name": "Stop", "transcript_path": trial}
        found = [verdict_of(h, stop) for h in hooks]
    reasons = [f["reason"] for f in found if f.get("decision") == "block" and f.get("reason")]
    warnings = [f["systemMessage"] for f in found if f.get("systemMessage")]
    return reasons, warnings


def main() -> int:
    if load_sibling is None:
        return 0
    try:
        payload = json.load(sys.stdin)
        if payload.get("tool_name") not in POSTING_TOOLS:
            return 0
        text = (payload.get("tool_input") or {}).get("text")
        if not isinstance(text, str) or not text.strip():
            return 0
        reasons, warnings = judge(payload, text)
    except Exception as exc:
        print(f"{os.path.basename(__file__)}: {exc}; post not checked", file=sys.stderr)
        return 0
    output = {"hookEventName": "PreToolUse"}
    if reasons and not already_denied(text):
        output["permissionDecision"] = "deny"
        output["permissionDecisionReason"] = (
            "[hook: no-unchecked-status-claim-in-post] Not sent (ai-config#4830). "
            "Fix the message and post it again. If the match is a false alarm, "
            "post the same text again and it goes through.\n\n" + "\n\n---\n\n".join(reasons))
    elif warnings:
        output["additionalContext"] = "\n\n---\n\n".join(warnings)
    else:
        return 0
    print(json.dumps({"hookSpecificOutput": output}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
