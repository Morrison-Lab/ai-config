#!/usr/bin/env python3
"""PreToolUse DENY: do not call a head "final" without reading its check runs and merge state this turn.

ai-config#5198. Coordinator, 2026-11-09: owners keep calling a head "final" while
CI is still running (rme#1450 had `build` running; ai-config#5186 was reported
before its CI was read; the coordinator made the same miss on ai-config#5176).
`shared/workflow/fully-clean.md` already says to wait for every in-flight check
run, so the prose is read past and the gap is a mechanism.

The condition is decidable from the transcript:

    the message calls a head final ("final head", "is final", "now final") and
    cites a pull request  AND  no check-runs read, or no merge-state read, ran
    since the last real user turn

A check-runs read that returned without error is a GitHub `pull_request_read` with `method: get_check_runs`,
a `get_check_run` call, or a Bash command that names `check-runs` or runs
`check-pr-fully-clean`. A merge-state read (ai-config#5252: ai-config#5246 was
called final while it conflicted with `main`) is a `pull_request_read` with
`method: get`, a Bash command that runs `check-pr-fully-clean`, or a `pulls/<n>`,
`gh pr view` or `gh api graphql` command that shows `mergeable`,
`mergeable_state` or `mergeStateStatus`, in the command itself or in its result. The hook does not read the state's value.
Neither read is tied to one PR: matching the cited number
to a read made through a shell variable would deny honest reports, and a guard
that denies honest reports gets switched off. The denial says what the read must
show (every run completed, none failed, the Claude review Clean on that sha).

Denies a user-visible tool call (post_message, message_coordinator,
message_thread, edit_message). A sentence that negates the claim ("not final",
"isn't final yet") is left alone. A deny rather than a reminder because the
failing shape is lexical and reminders are read past (ai-config#4741).
ALLOW_FINAL_HEAD=1 overrides. Fails open on any parse trouble.
"""
import json
import os
import re
import sys

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"
)
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from tool_names import standard_lines  # ai-config#7004
except ImportError as _exc:  # broken install: miss a renamed server's calls only
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)
    standard_lines = iter
try:
    from shellcmd import commands_run
except Exception as _exc:  # broken install: say so; naming the checker then counts as a run
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/shellcmd.py ({_exc})", file=sys.stderr)
    commands_run = None

REPORT_TOOL = re.compile(
    r"^mcp__hearthbot__(?:post_message|message_coordinator|message_thread|edit_message)$"
)
CHECK_RUNS_TOOL = re.compile(r"^mcp__github__get_check_run$")
PR_READ_TOOL = re.compile(r"^mcp__github__pull_request_read$")
# Words that may stand before the program a command runs.
LEADERS = {"if", "while", "until", "then", "do", "else", "!", "time", "env", "uv", "run"}
ASSIGNMENT = re.compile(r"\w+=")
PYTHON = re.compile(r"python[\d.]*$")
PYTHON_FLAG = re.compile(r"-[IuBE]+$")
PR_COMMAND = re.compile(r"\bpulls/|\bgh\s+(?:pr\s+view|api\s+graphql)\b")
MERGE_STATE = re.compile(r"\bmergeable(?:_state)?\b|\bmergeStateStatus\b")

FINAL = re.compile(r"\bfinal\s+heads?\b|\b(?:is|are|now|as)\s+final\b", re.I)
NEGATED = re.compile(r"\bnot\b|n't\b|\bnever\b|\bneither\b|\bnor\b|\bno longer\b|\buntil\b|\bonce\b|\bif\b", re.I)
PR_REF = re.compile(r"/pull/\d+|\b[\w.-]*#\d{2,}\b", re.I)

REASON = (
    "[hook: no-final-head-unread-checks] This message calls a head final "
    '("{phrase}") and nothing since the last user turn read {missing}. '
    "A head is final only when the Claude review is Clean on that sha, the PR's mergeable_state "
    "is not dirty (`gh api repos/<r>/pulls/<n> --jq .mergeable_state`, ai-config#5252), and "
    "every check run on it has completed with none failed, read live in this turn: get_check_runs (or "
    "`gh api repos/<r>/commits/<sha>/check-runs?per_page=100`), counted against total_count. "
    "Do not call a head final from a review verdict, a check-suite wake or an earlier read "
    "(rme#1450, ai-config#5186 and #5176 were reported early). Read what is missing, then resend. "
    "ai-config#5198."
)


def _is_user_turn(entry):
    try:
        from transcript_meta import is_real_user_turn

        return is_real_user_turn(entry)
    except Exception:
        return entry.get("type") == "user" and not entry.get("isMeta")


def _program(words):
    """The program WORDS runs, past shell keywords, `timeout` and the Python running it."""
    while words:
        word = words.pop(0).lstrip("{")
        if not word or word in LEADERS or ASSIGNMENT.match(word):
            continue
        if word == "timeout":
            while words and words[0].startswith("-"):
                del words[:2 if words[0] in ("-k", "-s") else 1]
            del words[:1]  # the duration
            continue
        name = os.path.basename(word)
        if not PYTHON.match(name):
            return name
        while words and (PYTHON_FLAG.match(words[0]) or words[0] in ("-W", "-X")):
            del words[:2 if words[0] in ("-W", "-X") else 1]
        return os.path.basename(words[0]) if words else name
    return ""


def _runs_checker(command):
    """True when COMMAND runs the checker, not when it only names the file."""
    if commands_run is None:
        return "check-pr-fully-clean" in command
    return any(_program(words) in ("check-pr-fully-clean.py", "check-pr-fully-clean")
               for words in commands_run(command))


def _is_check_runs_read(block):
    name = str(block.get("name") or "")
    tool_input = block.get("input")
    if not isinstance(tool_input, dict):
        tool_input = {}
    if CHECK_RUNS_TOOL.match(name):
        return True
    if PR_READ_TOOL.match(name):
        return str(tool_input.get("method") or "") == "get_check_runs"
    if name == "Bash":
        command = str(tool_input.get("command") or "")
        return "check-runs" in command or _runs_checker(command)
    return False


def _merge_state_read(block):
    """True or False when the call alone decides it; None when its result must show the state."""
    name = str(block.get("name") or "")
    tool_input = block.get("input")
    if not isinstance(tool_input, dict):
        return False
    if PR_READ_TOOL.match(name):
        return str(tool_input.get("method") or "") == "get"
    command = str(tool_input.get("command") or "") if name == "Bash" else ""
    if _runs_checker(command):
        return True
    if not PR_COMMAND.search(command):
        return False
    return True if MERGE_STATE.search(command) else None


# The first words of a result, or gh's own error, which follows the response body on one line. Any other "failed" or "error"
# further in is ordinary content: a check-runs read lists runs that failed.
FAILED_RESULT = re.compile(
    r"\A\s*(?:exit code [1-9]|error\b|failed\b|http [45]\d\d)|\bgh: [^\n]{0,200}?\(HTTP [45]\d\d\)", re.I)


def _result_text(block):
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            str(c.get("text") or "") for c in content if isinstance(c, dict)
        )
    return ""


def reads_this_turn(path):
    """(check runs read, merge state read) without error since the last real user turn.

    A read counts once its paired tool_result arrives and reports no error, so a
    403 or a failed `gh` call does not discharge the claim.
    """
    pending = {}
    checks = merge = False
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in standard_lines(fh):
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry, dict):
                continue
            if _is_user_turn(entry):
                checks = merge = False
                pending = {}
                continue
            blocks = (entry.get("message") or {}).get("content") or entry.get("content")
            for block in blocks if isinstance(blocks, list) else []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use":
                    reads = (_is_check_runs_read(block), _merge_state_read(block))
                    if reads != (False, False):
                        pending[block.get("id")] = reads
                elif block.get("type") == "tool_result" and block.get("tool_use_id") in pending:
                    is_checks, is_merge = pending.pop(block.get("tool_use_id"))
                    result = _result_text(block)
                    if block.get("is_error") or FAILED_RESULT.search(result):
                        continue
                    if is_merge is None:
                        is_merge = bool(MERGE_STATE.search(result))
                    checks = checks or is_checks
                    merge = merge or is_merge
    return checks, merge


def find_claim(text):
    """The first un-negated sentence calling a head final, when a PR is cited; else None."""
    if not PR_REF.search(text):
        return None
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        hit = FINAL.search(sentence)
        if hit and not NEGATED.search(sentence):
            return " ".join(sentence.split())[:120]
    return None


def main() -> int:
    if os.environ.get("ALLOW_FINAL_HEAD") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict):
        return 0
    if not REPORT_TOOL.match(str(payload.get("tool_name") or "")):
        return 0
    tool_input = payload.get("tool_input")
    text = tool_input.get("text") if isinstance(tool_input, dict) else None
    if not isinstance(text, str):
        return 0
    phrase = find_claim(text)
    if not phrase:
        return 0
    path = payload.get("transcript_path")
    if not isinstance(path, str):
        return 0
    try:
        checks, merge = reads_this_turn(path)
    except OSError:
        return 0
    missing = " or ".join(
        what for what, seen in (("that head's check runs", checks),
                                ("the PR's merge state", merge)) if not seen
    )
    if not missing:
        return 0
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON.format(phrase=phrase, missing=missing),
        }
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
