#!/usr/bin/env python3
"""UserPromptSubmit reminder: an admitted mistake owes a HOOK, not just a note.

Standing `cai` (2026-08-02): "every time you make a mistake, write a hook to
prevent that mistake from recurring". This file is that rule applied to
itself.

WHY A PROSE RULE IS NOT ENOUGH HERE
-----------------------------------
Every mistake this session had a prose rule already covering it, and the rule
is what failed:

  * "always request another review" existed; PRs #1038 and #1040 sat
    unreviewed anyway (fixed by hooks/no-unreviewed-pr.py, #1041).
  * "file issues without asking" existed; a defect was flagged as "worth its
    own issue" and left unfiled (fixed by hooks/no-unfiled-finding.py, #1044).

A rule is consulted at read time and broken at composition time, which is why
re-reading it does not help. A hook fires at the boundary where the mistake
actually happens, so it is the only mechanism that reaches it. That is the
argument `shared/principles/deterministic-tools.md` makes generally, and
`shared/workflow/algorithmatize-checks.md` makes for checks.

WHY THIS INJECTS ON PROMPT AND BLOCKS ONLY AT STOP
---------------------------------------------------
Identical to remind-ums-after-error.py, and for the same reason: an error
admission is RIGHT to send. Blocking it would suppress the honest correction,
delay it reaching the user, and remove the signal that surfaced the mistake.
Admitting stays free and immediate; only the FOLLOW-UP is owed.

Its UserPromptSubmit registration therefore only adds context. Its separate
Stop registration blocks only after the admission has already been delivered,
and only until the owed hook work follows; it never suppresses the admission.

RELATIONSHIP TO remind-ums-after-error.py
-----------------------------------------
Same trigger, different obligation, so they are complements rather than
duplicates:

  remind-ums-after-error  -- an admitted error owes a RECORDED LEARNING
  this hook               -- an admitted error owes a MECHANISM

Both can be owed at once, and a memory write does not discharge this one. The
admission regex is IMPORTED from that module rather than copied, so the two
cannot drift apart -- per the corpus's own DRY rule.

NOT EVERY MISTAKE IS HOOKABLE, AND SAYING SO IS A VALID DISCHARGE
-----------------------------------------------------------------
A hook needs a condition decidable from the transcript. A one-off factual
slip, a judgment call that went the wrong way, or a domain error has no such
condition, and inventing a hook for it produces a guard that misfires and gets
switched off -- taking the real cases with it (`algorithmatize-checks`, and
the draft carve-out in #1041). So stating plainly that a mistake is not
mechanizable, and why, discharges this too.

A MECHANISM BUILT OUT OF SIGHT IS CITED, NOT WRITTEN
----------------------------------------------------
Hook work done in another repository, or by a subagent in its own worktree,
leaves no `hooks/` path in this transcript. A line that starts with the label
"Mechanism:" and carries its issue or PR URL
("Mechanism: https://github.com/<owner>/<repo>/pull/N") discharges it
(ai-config#2389). The label is required because the bare word next to a URL
also appears in the opposite claim ("no mechanism exists, unlike <url>").
The guard cannot tell whether the cited item really is the mechanism.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))

_LIB = os.path.join(os.path.dirname(HERE), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

# The shared sibling loader (ai-config#2018). A broken install that lacks it
# loads no sibling, and the hook runs without it; say so on stderr.
try:
    from sibling import load_sibling
except ImportError as _exc:
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/sibling.py "
          f"({_exc}); running without its sibling hooks", file=sys.stderr)
    load_sibling = None
# An admission quoted back in double or curly quotes was already read where it
# was made, so a reply reporting the mechanism does not owe a second one (ai-config#3287).
try:
    from quoted_words import QUOTED_RX
except ImportError as _exc:
    print(f"no-mistake-without-a-hook: cannot load scripts/lib/quoted_words.py "
          f"({_exc}); a quoted admission will read as a new one", file=sys.stderr)
    QUOTED_RX = re.compile(r"(?!)")


def _sibling(name):
    """Import a hyphenated sibling module, or None if unavailable."""
    return load_sibling(__file__, name) if load_sibling else None


_ums = _sibling("remind-ums-after-error.py")

# Reuse the sibling's detection so the two hooks cannot drift. The fallback
# exists only so this hook degrades to silence rather than crashing if the
# sibling is missing -- it must never become a second, divergent copy.
ADMISSION = getattr(_ums, "ADMISSION", None)
visible_prose = getattr(_ums, "visible_prose", lambda t: t)
_sentinel_gate = getattr(_ums, "_sentinel_gate", None)
_reply_text = getattr(_ums, "reply_text", lambda name, inp: "")

# Writing or registering a hook. `hooks.json` counts because registration is
# the second half of the work, per README's activation gate.
HOOK_WORK = re.compile(
    r"hooks/[\w.-]+\.py|(?:hooks|run-all)\.json|install-hooks\.py|PreToolUse|"
    r"UserPromptSubmit|\bStop\s+hook\b",
    re.I,
)

# An explicit judgment that the mistake is not mechanizable. Discharges the
# obligation, because forcing a hook here is worse than none.
NOT_HOOKABLE = re.compile(
    r"\b(?:not|isn't|is not|can't be|cannot be)\s+(?:mechaniz|hookab|automat)|"
    r"no (?:decidable|mechanical) (?:condition|test)|"
    r"(?:cannot|can't) be (?:caught|detected) (?:by|with) a hook|not a hookable",
    re.I,
)

# A citation of a mechanism built somewhere this transcript cannot see: an
# issue or PR URL on a line labelled "Mechanism:". Hook work done in
# another repository, or by a delegated subagent in its own worktree, writes
# no `hooks/` path into this transcript, so without this the guard recommends
# the delegation that makes it undischargeable (ai-config#2389).
# Anchored on a "Mechanism:" LABEL at the start of a line, not on the word
# anywhere: "no mechanism exists, unlike <url>" names the word and a URL and
# is the opposite claim, so an unanchored match would silence a real
# obligation. Within the labelled line the URL may sit anywhere, so a
# Markdown link with a long title still counts.
MECHANISM_CITED = re.compile(
    r"^[ \t]*(?:[-*+][ \t]+)?(?:\*\*|__)?Mechanism(?:\*\*|__)?[ \t]*:"
    r"[^\n]*?https://github\.com/[\w.-]+/[\w.-]+/(?:issues|pull)/\d+",
    re.I | re.M,
)


def discharges(prose):
    """True when assistant prose itself discharges the obligation."""
    return bool(
        NOT_HOOKABLE.search(prose)
        or HOOK_WORK.search(prose)
        or MECHANISM_CITED.search(prose)
    )


# Recognizing redundant prose is evidence that the existing written rule did
# not prevent another written rule. It therefore warrants the same mechanism
# decision as an explicit error admission.
REDUNDANT_PROSE = re.compile(
    r"\b(?:redundant|duplicate|duplicated)\s+(?:prose|content|rule|guidance|instruction|text)\b",
    re.I,
)


def scan(path):
    """Return (admission_text, admitted_at, addressed_at)."""
    admit_txt, admit_at, done_at = None, -1, -1
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for i, line in enumerate(fh):
            try:
                m = json.loads(line)
            except Exception:
                continue
            role = m.get("type") or m.get("role")
            blocks = (m.get("message") or {}).get("content") or m.get("content") or []

            # Antigravity tool calls
            if m.get("type") in {"PLANNER_RESPONSE", "GENERIC"} or m.get("source") == "MODEL" or "tool_calls" in m:
                for tc in m.get("tool_calls") or []:
                    if isinstance(tc, dict):
                        blob = (tc.get("name") or "") + " " + json.dumps(tc.get("args") or tc.get("input") or {})
                        if HOOK_WORK.search(blob):
                            done_at = i

            # Antigravity text content
            if m.get("type") == "PLANNER_RESPONSE":
                raw_content = m.get("content")
                if isinstance(raw_content, str) and raw_content.strip():
                    prose = visible_prose(raw_content)
                    hit = ADMISSION.search(QUOTED_RX.sub(" ", prose)) if ADMISSION is not None else None
                    hit = hit or REDUNDANT_PROSE.search(prose)
                    if hit:
                        admit_txt, admit_at = hit.group(0), i
                    if discharges(prose):
                        done_at = i

            if isinstance(blocks, list):
                for b in blocks:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        blob = (b.get("name") or "") + " " + json.dumps(
                            b.get("input") or {})
                        if HOOK_WORK.search(blob):
                            done_at = i
                        # A project thread's reply is a tool input, not a
                        # text block (remind-ums-after-error.py, 2026-11-12):
                        # a post_message call is read here through _reply_text.
                        said = _reply_text(b.get("name"), b.get("input"))
                        if said.strip():
                            prose = visible_prose(said)
                            hit = ADMISSION.search(QUOTED_RX.sub(" ", prose)) if ADMISSION is not None else None
                            hit = hit or REDUNDANT_PROSE.search(prose)
                            if hit:
                                admit_txt, admit_at = hit.group(0), i
                            if discharges(prose):
                                done_at = i
                    elif b.get("type") == "text" and (role == "assistant" or m.get("type") == "assistant"):
                        txt = b.get("text") or ""
                        if not txt.strip():
                            continue
                        prose = visible_prose(txt)
                        hit = ADMISSION.search(QUOTED_RX.sub(" ", prose)) if ADMISSION is not None else None
                        hit = hit or REDUNDANT_PROSE.search(prose)
                        if hit:
                            admit_txt, admit_at = hit.group(0), i
                        if discharges(prose):
                            done_at = i
            elif isinstance(blocks, str) and role == "assistant" and blocks.strip():
                prose = visible_prose(blocks)
                hit = ADMISSION.search(QUOTED_RX.sub(" ", prose)) if ADMISSION is not None else None
                hit = hit or REDUNDANT_PROSE.search(prose)
                if hit:
                    admit_txt, admit_at = hit.group(0), i
                if discharges(prose):
                    done_at = i
    return admit_txt, admit_at, done_at


try:
    from session_pause import is_paused
except Exception as _exc:  # broken install: say so, and behave as unpaused
    print(f"no-mistake-without-a-hook: cannot load scripts/lib/session_pause.py ({_exc})",
          file=sys.stderr)

    def is_paused(payload):  # noqa: D103
        return False


def main() -> int:
    if ADMISSION is None:
        return 0  # sibling unavailable; degrade to silence
    try:
        payload = json.load(sys.stdin)
        path = payload.get("transcript_path") or ""
        if is_paused(payload):
            return 0  # a new hook is new work, which the pause stopped (ai-config#3911)
        admit_txt, admit_at, done_at = scan(path)
    except Exception:
        return 0  # fail open

    if admit_at < 0:
        return 0
    # `>=` rather than `>`: a single message can both admit the mistake and
    # do the work (or judge it unmechanizable), and that is the ideal case.
    # Hook work strictly BEFORE the admission still does not discharge it,
    # since that index is lower.
    if done_at >= admit_at:
        return 0

    # Once per distinct admission phrase, per registration, bounded by
    # transcript distance rather than session lifetime -- same reasoning and
    # same mechanism as the sibling hook (ai-config#2997 review finding: an
    # existence-only sentinel suppressed a genuinely later, unrelated
    # admission that happened to share a short common phrase with an earlier
    # one). `_sentinel_gate`/`LOOP_WINDOW` are reused from the sibling rather
    # than reimplemented, so the two cannot drift apart. The mode is in the
    # key because this hook is registered on both UserPromptSubmit and Stop,
    # and each registration owes its own firing.
    mode = os.getenv("AI_CONFIG_STOP") or ""
    key = hashlib.sha256(f"{path}:{admit_txt}:{mode}".encode()).hexdigest()[:16]
    sentinel = os.path.join(
        tempfile.gettempdir(), f".claude-no-mistake-without-a-hook-{key}")
    if _sentinel_gate is None or not _sentinel_gate(sentinel, admit_at):
        return 0

    message = (
        "[hook: no-mistake-without-a-hook] You recognized an error or redundant "
        f"prose earlier in this session (\"{admit_txt.strip()}\") and no hook work "
        "followed it.\n\n"
        "Standing rule: every mistake owes a MECHANISM, not just a note. "
        "Every mistake this session already had a prose rule covering it, and "
        "the rule is what failed -- a rule is consulted at read time and "
        "broken at composition time, so re-reading it does not reach the "
        "moment it breaks.\n\n"
        "Ask: is there a condition decidable from the transcript that would "
        "have caught this? For redundant prose, ask specifically whether the "
        "previous text failed to prevent a behavior that a hook or other "
        "algorithmic check can detect.\n\n"
        "  * If yes -- write the hook (model it on hooks/no-offer-to-file.py "
        "for a message that is wrong to send, or on "
        "hooks/remind-ums-after-error.py for an obligation that follows a "
        "message which is right to send), add tests, mutation-check them, and "
        "register it in hooks/run-all.json for PreToolUse, UserPromptSubmit "
        "or Stop, or hooks/hooks.json for another event. Do NOT activate it before its PR "
        "merges (README's activation gate). If the hook is built in another "
        "repository or by a subagent, cite it on a line of its own that "
        "starts \"Mechanism: <issue or PR URL>\"; that discharges this.\n"
        "  * If no -- say so explicitly, and say why. A hook for a one-off "
        "factual slip or a judgment call misfires and gets switched off, "
        "taking the real cases with it. Stating that it is not mechanizable "
        "discharges this.\n\n"
        "This is separate from the UMS pass the sibling hook asks for: that "
        "one records the learning, this one prevents the recurrence. Both can "
        "be owed at once.\n\n"
        "If this is a false positive -- you were correcting someone else's "
        "claim, quoting the rule, or writing a hypothetical -- disregard it "
        "and carry on. A phrase wrapped in backticks is not matched at all."
    )
    if os.getenv("AI_CONFIG_STOP") == "1":
        print(json.dumps({"decision": "block", "reason": message}))
    else:
        print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
