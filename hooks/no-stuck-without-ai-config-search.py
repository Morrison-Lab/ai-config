#!/usr/bin/env python3
"""PreToolUse: search ai-config before telling Ezra you are stuck.

ai-config#6542. On 2026-12-07 a cloud thread told Ezra it could not tag
equation-anchors v1.1.0 and listed "every route I tried from here", all found
by trial in the session. It had not searched ai-config, whose slide-tag skill
already documents the cloud route (a repository workflow that tags, as gha's
slide-major-tag.yml does). Ezra: "have you checked ai-config for alternative
routes?" and then "cai: always check ai-config before saying you're stuck".
research-before-asking.md already covered it; it did not fire because the
hand-off read as a report, not a question.

Denies a user-visible hearthbot message (post_message, reply, update_message,
edit_message, request_decision, message_coordinator, message_thread) that says
the session is stuck or hands a step back to the user ("I couldn't", "from
here", "every route I tried", "please run", "do it yourself", "I'm stuck",
"blocked"), or that says the session lacks an access it may have ("there's no
Canvas token on this machine", "I don't have access to", "isn't visible to me";
ai-config#6411, #5526), unless the transcript shows a search of ai-config since the user's
last message: a Grep or Glob whose path names ai-config or the plugin cache, a
Bash command that searches file contents there (grep, rg, git grep), or a gh
api search over Morrison-Lab/ai-config. Listing a folder or reading one file,
with any tool, is no search (ai-config#6548). Text that the harness injects does
not count as the user's message.

Denies in the same way a message that says an API or a feature does not exist
("I know of no REST call for it", "there is no API for that"; ai-config#4917),
unless the transcript shows a look outside since the user's last message: a
WebSearch, a WebFetch, a curl, or a command's --help. A gh api call does not
count, since nearly every session makes one for another reason.
"Not supported" and "cannot be done" are left to the reviewer: they are too
common in ordinary reports to deny.

Writer instruction: before saying you are stuck, or that a token, a login or a
view is missing, search ai-config's skills, shared/ and memories/ for it and try
what they document. Before saying that an API or a feature does not exist, search
online for it and say what you searched.
Reviewer instruction: flag a nonexistence claim with no search behind it, and a hand-off, a "blocked" report or a missing-access
claim with no ai-config search behind it.

ALLOW_STUCK_WITHOUT_AICONFIG_SEARCH=1 overrides, but only from the environment the
session starts with, since a message tool's call takes no variable. A session
with no checkout can still pass, with the gh api search. Fails open on any
trouble.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                                "scripts", "lib"))
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

OVERRIDE = "ALLOW_STUCK_WITHOUT_AICONFIG_SEARCH"
TOOL = re.compile(
    r"^mcp__(?:hearthbot__(?:reply|post_message|update_message|edit_message|request_decision"
    r"|message_coordinator|message_thread))$")

# One noun list for both "there's no ..." and "I don't have ...", so they agree.
SECRET = r"(?:tokens?|credentials?|passwords?|api\s+keys?|logins?)"
STUCK_PATTERNS = [
    r"I(?:'m| am)\s+stuck",
    r"I\s+(?:couldn't|could\s+not|can't|cannot)\s+(?:create|push|merge|tag)\b",
    # Broad verbs ("I could not get the logs") count only with a hand-off cue.
    r"I\s+(?:couldn't|could\s+not|can't|cannot)\s+(?:run|reach|do|finish|get)\b[^.\n]*\bfrom\s+here",
    r"every\s+route\s+I\s+tried",
    r"(?:no|none\s+of\s+the)\s+routes?\s+(?:from\s+here\s+)?(?:works?|worked|left)",
    r"(?:please|could\s+you|can\s+you)\s+(?:run|create|push|tag|do)\s+(?:it|this|that)?\s*(?:yourself|by\s+hand)",
    r"(?:do|create|tag|run)\s+it\s+yourself",
    r"needs?\s+(?:you|your\s+hands?)\s+to\s+(?:run|create|push|tag)",
    r"(?:is|am|was)\s+blocked\s+(?:on|by)\s+(?:the\s+)?(?:proxy|classifier|permissions?)",
    # A missing access, stated as a fact about the machine or the session. Both
    # measured claims were false: the Canvas token was in the keyring that the
    # repo's CANVAS.md names, and get_session did return each thread's model.
    r"there(?:['\u2019]s|\s+is)\s+no\s+(?:\w+\s+){0,2}" + SECRET +
    r"\s+(?:on|in|for)\s+(?:this|the|my)\b",
    r"I\s+(?:don['\u2019]t|do\s+not)\s+have\s+(?:any\s+)?"
    r"(?:access\s+to(?!\s+(?:(?:a|the|any)\s+)?tokens?\s+(?:counts?|budgets?|limits?|usage)\b)"
    r"|(?:(?:an?|the|any)\s+(?:\w+\s+)?)?" + SECRET +
    # "a token count" is no access; "a Canvas token for this" and "a login." are.
    r"(?=\s*(?:[.,;:!?]|$)|\s+(?:for|on|in|to|here|that|from)\b))\b",
    r"(?:isn['\u2019]t|is\s+not|aren['\u2019]t|are\s+not)\s+visible\s+to\s+me",
    r"I\s+(?:can['\u2019]t|cannot|can\s+not)\s+see\b[^.\n]*\bfrom\s+here",
]
STUCK = re.compile(r"\b(?:" + "|".join(STUCK_PATTERNS) + ")", re.I)
# A claim that an API or a feature does not exist, or that none is known. On
# 2026-11-03 "I know of no REST call for it" was wrong, and one search showed it.
FEATURE = (r"(?:APIs?(?!\s+(?:keys?|tokens?|calls?|errors?)\b)|endpoints?|REST\s+(?:calls?|routes?)"
           r"|(?:GraphQL\s+)?mutations?|webhooks?|(?:CLI\s+)?flags?)")
ABSENT_PATTERNS = [
    r"I\s+know\s+of\s+no",
    r"I\s+(?:don['\u2019]t|do\s+not)\s+know\s+of\s+(?:an?|any)",
    r"there(?:['\u2019]s|\s+is|\s+are)\s+no\s+(?:such\s+)?(?:[\w-]+\s+){0,2}?" + FEATURE +
    r"\s+(?:for|to|that|which)",
    r"(?:doesn['\u2019]t|does\s+not)\s+(?:have|offer|provide|expose)\s+(?:an?|any)\s+"
    r"(?:[\w-]+\s+){0,2}?" + FEATURE + r"\s+(?:for|to|that|which)",
]
ABSENT = re.compile(r"\b(?:" + "|".join(ABSENT_PATTERNS) + r")\b", re.I)
OUTSIDE_CMD = re.compile(r"\bcurl\s|\s--help\b")
CODE = re.compile(r"```.*?```|~~~.*?~~~|`[^`\n]*`", re.S)
AICONFIG = re.compile(r"ai-config|plugins/cache|plugins/marketplaces", re.I)
SEARCH_CMD = re.compile(r"\b(?:grep|rg|search/code)\b")


def user_text(tool_input: dict) -> str:
    parts = [tool_input.get(k) for k in ("text", "question", "body", "message")]
    for opt in tool_input.get("options") or []:
        if isinstance(opt, dict):
            parts += [opt.get("label"), opt.get("consequence")]
    return "\n".join(p for p in parts if isinstance(p, str))


def phrase(pattern: re.Pattern, text: str):
    match = pattern.search(CODE.sub(" ", text))
    return match.group(0) if match else None


def is_aiconfig_search(block: dict) -> bool:
    if block.get("type") != "tool_use":
        return False
    name = str(block.get("name") or "")
    args = block.get("input") or {}
    if not isinstance(args, dict):
        return False
    if name in ("Grep", "Glob"):
        return bool(AICONFIG.search(str(args.get("path") or "")))
    if name == "Bash":
        cmd = str(args.get("command") or "")
        return bool(AICONFIG.search(cmd) and SEARCH_CMD.search(cmd))
    return False


def is_outside_search(block: dict) -> bool:
    if block.get("type") != "tool_use":
        return False
    name = str(block.get("name") or "")
    args = block.get("input") or {}
    if name in ("WebSearch", "WebFetch"):
        return True
    return (name == "Bash" and isinstance(args, dict)
            and bool(OUTSIDE_CMD.search(str(args.get("command") or ""))))


def searched_since_last_user(transcript_path: str, is_search) -> bool:
    from transcript_meta import is_real_user_turn

    entries = list(transcript_records(transcript_path))
    last_user = max((i for i, e in enumerate(entries) if is_real_user_turn(e)), default=-1)
    for entry in entries[last_user + 1:]:
        content = (entry.get("message") or {}).get("content")
        if isinstance(content, list) and any(
                isinstance(b, dict) and is_search(b) for b in content):
            return True
    return False


# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
MESSAGES = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages")
# (what the message says, the search that backs it, the deny text without it)
CLAIMS = [
    (STUCK, is_aiconfig_search, "no-stuck-without-ai-config-search.md"),
    (ABSENT, is_outside_search, "no-absent-feature-without-search.md"),
]


def reason(quote: str, message: str) -> str:
    with open(os.path.join(MESSAGES, message), encoding="utf-8") as handle:
        text = " ".join(handle.read().split())
    return text.replace("{quote!r}", repr(quote))


def denial(payload: dict):
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    if not TOOL.search(str(payload.get("tool_name") or "")):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    transcript = payload.get("transcript_path")
    if not transcript or not os.path.isfile(transcript):
        return None
    text = user_text(tool_input)
    for pattern, is_search, message in CLAIMS:
        quote = phrase(pattern, text)
        if quote is not None and not searched_since_last_user(transcript, is_search):
            return reason(quote, message)
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        reason = denial(payload)
    except Exception:
        return 0
    if reason:
        json.dump({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
