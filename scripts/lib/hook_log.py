# check-one-function-per-file: allow-multiple
"""A local count of what each hook does, one JSON line per call (ai-config#5307).

hooks/_run_all.py adds a line here for every event it answers, and
scripts/report-hook-activity.py reads them. A line holds the event, the tool's
name, the time taken, the hooks that said something, the slowest hooks, and the
names of any `ALLOW_...=` overrides that the command starts with. It holds no
other part of the command, and no prompt or hook message.
"""
import datetime
import json
import os
import re

from hook_answers import answer_parts

# Past this size, which is some 10,000 calls, the file becomes the `.old` one.
MAX_BYTES = 4_000_000
# The slowest hooks of a call, kept to show what a call waited for.
SLOWEST = 5
# A hook that was "not run" decided nothing, though the call was refused for it.
KINDS = ("deny", "ask", "allow", "note", "failed", "not run")
# The `NAME=value` words that a command starts with, up to the first quote. One
# further in is not counted, since it can stand in a quoted text or a heredoc.
LEADING_RX = re.compile(r"""\s*((?:\w+=[^\s"']*\s+)*)""")
OVERRIDE_RX = re.compile(r"(?:^|\s)(ALLOW_[A-Z0-9_]+)=")


def log_path():
    """The file of this computer's account, or the one that AI_CONFIG_HOOK_LOG names."""
    return os.environ.get("AI_CONFIG_HOOK_LOG") or os.path.expanduser("~/.claude/ai-config-hook-log.jsonl")


def kind(answer):
    """What a hook's ANSWER did, as one of KINDS, or "" for nothing."""
    inner, decision = answer_parts(answer)
    if answer.get("not_run"):
        return "not run"
    if decision:
        return decision
    if answer.get("failed"):
        return "failed"
    spoke = inner.get("additionalContext") or inner.get("updatedInput") or answer.get("systemMessage")
    return "note" if spoke or answer.get("continue") is False else ""


def line_for(event, call, hooks, answers, took_ms):
    """The record of one CALL, for which HOOKS gave ANSWERS in the same order."""
    pairs = [(hook["script"], answer) for hook, answer in zip(hooks, answers)]
    slow = sorted(((answer.get("took_ms", 0), script) for script, answer in pairs), reverse=True)[:SLOWEST]
    given = call.get("tool_input")
    command = given.get("command") if isinstance(given, dict) else ""
    leading = LEADING_RX.match(command).group(1) if isinstance(command, str) else ""
    return {
        "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "event": event,
        "tool": call.get("tool_name", ""),
        "ms": round(took_ms),
        "said": {script: kind(answer) for script, answer in pairs if kind(answer)},
        "slow": {script: round(took) for took, script in slow},
        "overrides": sorted(set(OVERRIDE_RX.findall(leading))),
    }


def add(event, call, hooks, answers, took_ms):
    """Write the record of one call."""
    path = log_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    line = (json.dumps(line_for(event, call, hooks, answers, took_ms)) + "\n").encode()
    # One write in append mode, so that calls at the same time do not mix their lines.
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, line)
        end = os.lseek(fd, 0, os.SEEK_CUR)
    finally:
        os.close(fd)
    # Only the call whose own line crossed the limit, so that two never rename at once.
    if end // MAX_BYTES > (end - len(line)) // MAX_BYTES:
        os.replace(path, path + ".old")
