#!/usr/bin/env python3
"""Stop-hook guard: catch asserting a finding is worth an issue, unfiled.

`no-offer-to-file.py` catches the OFFER -- "worth an issue?", "want me to
file this?". Every pattern there carries an offer verb or a trailing `?`.
The declarative form asks nothing and slips straight past it:

    FLAG -- a mechanism bug worth its own issue.

That form is worse than the offer, not milder. An offer at least hands the
user a decision. A declarative flag hands them nothing, and naming the defect
*feels* like the diligent act, so the finding reads as handled while nothing
durable exists. `report-mistakes-proactively` makes the same point about
offers; this is that trade with the request removed.

The existing guard contributes to the blind spot: the shape it catches is the
one you get warned about, so the shape it misses is the one that ships.

Decidable from the transcript, which is why this is a hook and not a rule:

    message asserts something is worth an issue
    AND no issue-create or issue-comment call follows it

Both discharges count, because `report-mistakes-proactively` step 2 routes a
duplicate finding to a COMMENT on the existing issue rather than a new one.

Fails OPEN on any parse trouble, and fires at most once per distinct message.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

# Declarative filing-intent. Deliberately keyed on the ASSERTION, not on the
# FLAG marker: most flags are legitimately not issue-shaped (a merge-order
# note, a status heads-up), and a guard that fires on those gets switched off
# and takes the real case with it.
ASSERT = [
    r"worth (its own |a |an )?(issue|filing|tracking|a tracking issue)",
    r"worth (tracking|filing) (this |that |it )?separately",
    r"(needs|deserves|warrants) (its own |a |an )?(issue|tracking issue|follow-?up)",
    r"should be (filed|tracked)\b",
    r"(this|that) (is|reads as) a (separate |real )?(bug|defect)[^.]{0,40}\b(file|track)",
    r"\bfile (this|that|it) (as )?(a |an )?(separate |follow-?up )?issue\b",
]
RX_ASSERT = re.compile("|".join(ASSERT), re.I)

# A removed code region is a BOUNDARY, not a gap.
BLOCK = re.compile(r"```.*?```|^[ \t]*>[^\n]*$", re.S | re.M)
TICK = re.compile(r"`[^`\n]*`")


def visible_prose(text):
    """Drop code regions before matching, substituting a sentence terminator.

    Why strip at all: a message ABOUT this guard cites its own patterns by
    name, and every such citation is an assertion in form and a quotation in
    fact. Measured repeatedly -- a recap explaining a fix to one alternative
    was blocked by that alternative, because the name sat in a code span.

    WHY THIS IS NOT `remind-ums-after-error.py`'s visible_prose
    ----------------------------------------------------------
    The sibling has a function of the same name doing what looks like the same
    job, and importing it rather than writing this was the obvious move. It is
    wrong here, and quietly so.

    The sibling substitutes a SPACE. This file has a pattern with a bounded
    gap (`[^.]{0,40}`), and that class excludes `.` precisely so a match
    cannot reach across a sentence. Collapse a fence to a space and every `.`
    inside it vanishes, bringing two mentions that were four hundred
    characters apart into the same window -- so the sibling's stripping would
    CREATE matches here, the exact inverse of its purpose. It is safe in the
    sibling only because that file has no bounded pattern for it to bridge.

    Measured on this file's own patterns: a `defect` mention and a `file`
    mention separated by a 400-character fence do not match raw, DO match
    under space-substitution, and do not match under the terminator.

    So the shared name marks a shared shape rather than a shared purpose, and
    the duplication here is deliberate. See
    shared/workflow/check-purpose-before-reusing.md.

    Inline code becomes a space rather than a terminator, deliberately: a code
    span sits inside a sentence, so ending the sentence there would split a
    clause a bounded pattern is entitled to read across.
    """
    text = BLOCK.sub(" . ", text)
    return TICK.sub(" ", text)


# Already-filed talk. A message reporting an issue that exists is the
# CORRECT behaviour and must never be blocked.
# `#12`, `repo#12` and `owner/repo#12`, bare or as the link text of `[...](...)`,
# the form CLAUDE.md asks for (ai-config#1949).
_REF = r"\[?(?:(?:[\w.-]+/)?[\w.-]+)?#\d+"
RX_ALREADY = re.compile(
    r"\b(?:filed (?:as |it |them |it as |them as )?|tracked (?:in|by) |opened |commented on )(?:\d+|" + _REF + r")|"
    r"\bsee " + _REF + r"|\((?:#\d+|\[(?:[\w.-]+/)?[\w.-]*#\d+\]\([^)\s]*\))\)",
    re.I,
)

# Discharge: creating an issue, or commenting a finding onto an existing one.
RX_FILE = re.compile(
    r"create_issue|gh\s+issue\s+create|gh\s+issue\s+comment|"
    r"issues/\d+/comments|mcp__github__create_issue|"
    r"add_issue_comment",
    re.I,
)


def scan(path):
    """Return (last_file_idx, last_assistant_idx, last_assistant_text)."""
    last_file = -1
    last_say = -1
    text = ""
    for i, m in enumerate(transcript_records(path), 1):
        role = m.get("type") or m.get("role")
        blocks = (m.get("message") or {}).get("content") or m.get("content") or []
        
        # Antigravity tool calls
        if m.get("type") in {"PLANNER_RESPONSE", "GENERIC"} or m.get("source") == "MODEL" or "tool_calls" in m:
            for tc in m.get("tool_calls") or []:
                if isinstance(tc, dict):
                    blob = (tc.get("name") or "") + " " + json.dumps(tc.get("args") or tc.get("input") or {})
                    if RX_FILE.search(blob):
                        last_file = i

        # Antigravity text content
        if m.get("type") == "PLANNER_RESPONSE":
            raw_content = m.get("content")
            if isinstance(raw_content, str) and raw_content.strip():
                text = raw_content
                last_say = i

        if isinstance(blocks, list):
            for b in blocks:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    blob = (b.get("name") or "") + " " + json.dumps(b.get("input") or {})
                    if RX_FILE.search(blob):
                        last_file = i
                    # A Projects thread replies through post_message, not a
                    # text block (ai-config#5050, #5075).
                    posted = (b.get("input") or {}).get("text")
                    if (re.search(r"(^|__)(reply|post_message|update_message)$", str(b.get("name") or ""), re.I)
                            and isinstance(posted, str) and posted.strip()):
                        text = posted
                        last_say = i
                elif b.get("type") == "text" and role == "assistant":
                    if b.get("text", "").strip():
                        text = b["text"]
                        last_say = i
        elif isinstance(blocks, str) and role == "assistant" and blocks.strip():
            text = blocks
            last_say = i
    return last_file, last_say, text


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        last_file, last_say, text = scan(payload.get("transcript_path") or "")
    except Exception:
        return 0  # fail open

    if not text:
        return 0
    hit = RX_ASSERT.search(visible_prose(text))
    if not hit:
        return 0
    # The message cites an issue, so the finding is already recorded.
    if RX_ALREADY.search(text):
        return 0
    # Something was filed at or after this message was composed.
    if last_file > last_say:
        return 0

    key = hashlib.sha256(text.encode()).hexdigest()[:16]
    sentinel = os.path.join(tempfile.gettempdir(), f".claude-unfiled-{key}")
    if os.path.exists(sentinel):
        return 0
    try:
        open(sentinel, "w", encoding="utf-8").close()
    except Exception:
        pass

    print(json.dumps({
        "decision": "block",
        "reason": (
            f"Your message asserts a finding is worth tracking -- "
            f"\"{hit.group(0).strip()}\" -- and no issue was filed or "
            "commented on in this transcript afterwards.\n\n"
            "This is the DECLARATIVE form of the offer-to-file anti-pattern, "
            "and it is the worse one. An offer at least hands the reader a "
            "decision; naming the defect and moving on hands them nothing, "
            "while feeling like the diligent act. The finding then reads as "
            "handled and nothing durable exists.\n\n"
            "Do it now, in this same message:\n\n"
            "  1. Dupe-check:  gh issue list --state all --search '<terms>'\n"
            "  2. File it, or comment the new evidence onto the existing "
            "issue if one covers it\n"
            "  3. Cite the identifier the API actually returned -- never one "
            "you predicted\n\n"
            "If this finding genuinely is not issue-shaped -- a merge-order "
            "note, a status heads-up, a risk with no defect behind it -- say "
            "what it is instead of calling it worth an issue."
        ),
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
