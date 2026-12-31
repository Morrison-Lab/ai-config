#!/usr/bin/env python3
"""PreToolUse warning: an 11th PR on one ask with no sweep ask (ai-config#4829, #5773).

WARNS (never denies) on a PR create once LIMIT (default 10) PRs succeeded
since the user's latest message, unless a clause the user wrote asks to sweep (not a question, no
negation before the word) or they typed gia, gii, gip or gmd; the grant lasts until
the next user message. Only the user's
words count (user_bodies() in remind-plain-english-merge-word.py: a principal
wake message, a relay's cited user entries, never a `<note>`); a relay citing an
old message again does not reset the count. A verified decision-card tap whose
option, question or consequence mentions PRs or a sweep is the user's word too
(scripts/lib/card_answer.py, ai-config#5839). Not seen:
creates in subagent transcripts; a slow sweep across many user messages. Fails
open on a missing transcript or helper. A claude.ai project thread keeps no
transcript, so there it counts from the thread's record of its own calls
(scripts/lib/call_ledger.py, ai-config#7768).

Why a warning, not a deny (ai-config#6072, #6148): opening a PR never needs the
user's approval (Ezra, 2026-11-20 09:16 PST: "i shouldn't need to approve opening
PRs"; 2026-11-29 12:53 PST: "make the 10-PR cap in no-unrequested-sweep-pr a
warning instead of a deny"). The warning still names the sweep rule, so an
unrequested pass over existing content is caught at the moment it would ship.
"""
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
import card_answer  # noqa: E402
from call_ledger import evidence_path  # noqa: E402

try:
    from tool_names import standard_lines  # ai-config#7004, #4390
except ImportError as _exc:  # broken install: a repeated line counts twice
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)
    standard_lines = iter

DEFAULT_LIMIT = 10
# "sweep", or a typed backlog-run skill that opens many PRs by design.
SWEEP = re.compile(r"\bsweep(?:s|ing)?\b|(?:^|\s)/?(?:gia|gii|gip|gmd|giardia)\b", re.I)
NEGATED = re.compile(r"\b(?:don'?t|do\s+not|never|no|not|stop|without|isn'?t)\b", re.I)
SENTENCE = re.compile(r"[^.!?\n]+[.!?]*")
CLAUSE = re.compile(r"[,;:]")
# A card tap grants when the act it chose is about PRs (ai-config#5839).
CARD_PRS = re.compile(r"\bPRs?\b|\bpull\s+requests?\b|\bsweep", re.I)
GH_CREATE = re.compile(r"\bgh\s+pr\s+create\b")

REASON = (
    "[hook: no-unrequested-sweep-pr] This would be PR number {n} since the user's latest "
    "message, and no message the user wrote in this session asks for a sweep (ai-config#4829, "
    "#5773). If it fixes existing content nobody asked you to fix, do not open it: "
    "fix it when someone next edits that passage, or file one issue listing it. If the ask "
    "really needs more PRs (a stack or a split), open it without asking: opening a PR never "
    "needs the user's approval (ai-config#6072). See "
    "shared/workflow/no-sweeps-by-default.md."
)


def load_user_bodies():
    path = Path(__file__).resolve().parent / "remind-plain-english-merge-word.py"
    spec = importlib.util.spec_from_file_location("_nusp_merge_word", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.user_bodies, module.typed


def is_pr_create(name, inp):
    if name == "Bash":
        return bool(GH_CREATE.search((inp or {}).get("command") or ""))
    return name.endswith("create_pull_request")


def asks_for_sweep(text, typed):
    """A non-question clause with an ask word (SWEEP) and no negation before it."""
    for sentence in SENTENCE.findall(typed(text)):
        if sentence.rstrip().endswith("?"):
            continue
        for clause in CLAUSE.split(sentence):
            hit = SWEEP.search(clause)
            if hit and not NEGATED.search(clause[:hit.start()]):
                return True
    return False


def prompt_text(content):
    """A user record's prompt text, or None for a tool-result record."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return None
    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return None
    return "\n".join(b.get("text", "") for b in content
                     if isinstance(b, dict) and b.get("type") == "text")


def scan(transcript_path, user_bodies, typed):
    """(PRs opened since the user's latest message, whether the user asked to sweep)."""
    pending, cards_pending, cards = [], {}, {}
    count, granted, seen = 0, False, set()
    with open(transcript_path, encoding="utf-8", errors="replace") as fh:
        for line in standard_lines(fh):
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            msg = rec.get("message")
            content = msg.get("content") if isinstance(msg, dict) else None
            if not rec.get("isSidechain"):
                card_answer.track_cards(rec, cards_pending, cards)
            if rec.get("type") == "assistant" and isinstance(content, list):
                for b in content:
                    if isinstance(b, dict) and b.get("type") == "tool_use" \
                            and is_pr_create(b.get("name") or "", b.get("input")):
                        pending.append(b.get("id"))
                continue
            queued = card_answer.queued_human_prompt(rec)  # sent while a turn was running
            if rec.get("type") != "user" and not queued:
                continue
            if isinstance(content, list):
                for b in content:
                    if isinstance(b, dict) and b.get("type") == "tool_result" \
                            and b.get("tool_use_id") in pending:
                        pending.remove(b.get("tool_use_id"))
                        if not b.get("is_error"):
                            count += 1
            if rec.get("isMeta") or rec.get("isSidechain") or rec.get("isCompactSummary"):
                continue
            text = queued or prompt_text(content)
            if not text:
                continue
            relayed = "<coordinator-relay" in text  # a relay may cite an old message again
            bodies = [b for b in user_bodies(text) if b.strip() and not (relayed and b.strip() in seen)]
            if not bodies:
                continue
            seen.update(b.strip() for b in bodies)
            count = 0
            granted = any(asks_for_sweep(b, typed) for b in bodies)  # lasts until the next message
            granted = granted or any(CARD_PRS.search(t) for t in card_answer.answers_in_record(rec, cards))
    return count, granted


def decide(payload):
    name = payload.get("tool_name") or ""
    if not is_pr_create(name, payload.get("tool_input")):
        return None
    path = evidence_path({**payload, "transcript_path": payload.get("transcript_path") or payload.get("transcriptPath")})
    if not isinstance(path, str) or not os.path.isfile(path):
        return None
    try:
        limit = int(os.environ.get("AI_CONFIG_SWEEP_PR_LIMIT") or DEFAULT_LIMIT)
    except ValueError:
        limit = DEFAULT_LIMIT
    user_bodies, typed = load_user_bodies()
    count, granted = scan(path, user_bodies, typed)
    if granted or count < limit:
        return None
    return REASON.format(n=count + 1)


def main():
    try:
        payload = json.load(sys.stdin)
        reason = decide(payload) if isinstance(payload, dict) else None
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
