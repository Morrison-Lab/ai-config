#!/usr/bin/env python3
"""Stop: block once when a turn ends on a question while launched work is still running.

Issue: ai-config#1774.

What it catches. Twice on 2026-08-19/20 a session driving a deadline ended a
turn with an offer ("I'll keep digging unless you'd rather...") while a SLURM
array it had launched was still running. Nothing woke the session, and the
user had to send `status?` both times: 2.5 hours and 2 hours were lost.

A rule existed and did not fire, because from the inside the turn looked
complete. The condition is decidable, so this hook checks it at Stop.

Rule. Block the stop, once per turn, when all three hold:

  1. The session launched external work that the harness does not track
     (`sbatch`, `condor_submit`, `nohup`, or `codex exec` sent to the
     background) and no later call shows it finished: a `scancel`, or a status
     query (`sacct`, `squeue`) whose output lists a terminal state or no job.
  2. Nothing after the launch will wake the session: no `Monitor`,
     `ScheduleWakeup`, `CronCreate` or trigger call, no `send_later` still in
     the future, no background `Bash` or `Agent` call.
  3. The turn's last message ends in a question or an offer.

Condition 3 alone would be too broad, since ending on a question is often
right. The conjunction is what makes the hook specific: the session is
waiting on something it cannot be woken for and has handed the next move to
a person who may not be watching.

Any background `Bash`, `Agent` or `Task` call counts as a wake, even one
unrelated to the launch (such as `sleep 5`); narrowing that adds complexity,
so it is an accepted trade-off.

It blocks but not for good: `stop_notice` blocks at most once per
turn and never while `stop_hook_active` is set. A false positive costs one
line; a false negative costs hours, which justifies the hook.

Fails open on a malformed payload or a missing transcript.

Tests: hooks/test-no-stall-with-work-in-flight.py. `NO_IDLE_STEP_NOW` fixes
the clock, as in the sibling `no-idle-stop-with-open-step.py`.
"""
import datetime
import importlib.util
import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.realpath(__file__))
_LIB = os.path.join(os.path.dirname(_HERE), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

try:
    from tool_names import standard_lines  # ai-config#7004, #4390
except ImportError as _exc:  # broken install: a repeated line counts twice
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)
    standard_lines = iter

try:
    from agent_notice import stop_notice
    from fences import strip_code
except Exception:
    sys.exit(0)

# transcript-shapes-skip: antigravity -- sbatch and nohup launches are Claude Code Bash tool calls; an Antigravity transcript has none to read.
# structured-output: none: LAUNCH_RX only recognizes a command in a transcript; no model is called.
HOOK = "no-stall-with-work-in-flight"
MESSAGE = os.path.join(_HERE, "messages", f"{HOOK}.md")
SIBLING = os.path.join(_HERE, "no-idle-stop-with-open-step.py")

# A launch sits at a command position, so `grep sbatch notes.md` is no launch.
COMMAND_START = r"(?:^|[;&|(]\s*|\n\s*)(?:\w+=\S+\s+)*"
LAUNCH_RX = re.compile(
    COMMAND_START + r"(?:sbatch|condor_submit|nohup)\b"
    r"|\bcodex\s+exec\b[^\n]*&\s*(?:$|\n)")
CANCEL_RX = re.compile(COMMAND_START + r"(?:scancel|condor_rm)\b")
STATUS_RX = re.compile(COMMAND_START + r"(?:sacct|squeue|condor_q)\b")
TERMINAL_RX = re.compile(r"\b(?:COMPLETED|FAILED|CANCELLED|TIMEOUT|OUT_OF_MEMORY)\b")
LIVE_RX = re.compile(r"\b(?:RUNNING|PENDING|COMPLETING|CONFIGURING)\b")
JOB_ROW_RX = re.compile(r"^\s*\d+", re.M)
WAKE_TOOLS = {
    "Monitor", "ScheduleWakeup", "CronCreate",
    "mcp__claude-code-remote__create_trigger",
    "mcp__claude-code-remote__update_trigger",
}
SEND_LATER = "mcp__claude-code-remote__send_later"
BACKGROUND_TOOLS = {"Bash", "Agent", "Task"}
POST = re.compile(r"(^|__)(post_message|reply|update_message)$")
OFFER_RX = re.compile(
    r"unless you(?:'d| would) rather|want me to|shall I|should I|let me know|"
    r"would you like|say the word|if you(?:'d| would) like", re.I)
QUESTION_END_RX = re.compile(r"\?[\s)*_\"']*$")
URL_RX = re.compile(r"https?://[^\s)>\]]+|\]\(#[^)]*\)")
STOPPING_POINT_RX = re.compile(r"^\W*\*\*Stopping Point\*\*.*$", re.M)


def load_sibling():
    """The send_later clock helpers of the sibling hook, or None."""
    spec = importlib.util.spec_from_file_location("idle_step", SIBLING)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_entries(path):
    entries = []
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in standard_lines(fh):
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue
    return entries


def result_text(block):
    content = block.get("content")
    if isinstance(content, list):
        return " ".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return str(content or "")


def collect(entries):
    """Tool uses in order, their results by id, and the last assistant text."""
    uses, results, last_text = [], {}, None
    for i, e in enumerate(entries):
        blocks = (e.get("message") or {}).get("content")
        if not isinstance(blocks, list):
            continue
        for b in blocks:
            if not isinstance(b, dict):
                continue
            kind = b.get("type")
            if kind == "tool_use":
                uses.append((i, b.get("id"), str(b.get("name") or ""),
                             b.get("input") or {}, e.get("timestamp")))
            elif kind == "tool_result":
                results[b.get("tool_use_id")] = (bool(b.get("is_error")), result_text(b))
            elif kind == "text" and e.get("type") == "assistant":
                last_text = str(b.get("text") or "")
    return uses, results, last_text


def is_wake(name, inp, ts, clock, sibling):
    """True when this call will bring the session back."""
    if name in WAKE_TOOLS:
        return True
    if name in BACKGROUND_TOOLS and inp.get("run_in_background"):
        return True
    if name == SEND_LATER:
        try:
            when = sibling.fire_time(inp, ts)
        except Exception:
            return False
        return when is not None and when > clock
    return False


def finished(command, output):
    """True when a call shows launched work reaching a terminal state."""
    if CANCEL_RX.search(command):
        return True
    if not STATUS_RX.search(command):
        return False
    if LIVE_RX.search(output):
        return False
    if TERMINAL_RX.search(output):
        return True
    # "No job" must be a real answer, not a failed query such as
    # "squeue: error: Unable to contact slurm controller".
    if re.search(r"\b(?:error|unable|fatal|failed|refused)\b", output, re.I):
        return False
    return not JOB_ROW_RX.search(output)


def in_flight(uses, results, clock, sibling):
    """The launch commands still running with no wake armed after them."""
    open_launches = []
    for n, (_, ident, name, inp, ts) in enumerate(uses):
        err, out = results.get(ident, (False, ""))
        if err:
            continue
        command = str(inp.get("command") or "") if name == "Bash" else ""
        if command and not inp.get("run_in_background") and LAUNCH_RX.search(command):
            open_launches.append([n, command.strip().splitlines()[0][:100], False])
        elif command and open_launches and finished(command, out):
            open_launches = [item for item in open_launches if item[0] > n]
        elif is_wake(name, inp, ts, clock, sibling):
            for item in open_launches:
                item[2] = True
    return [item[1] for item in open_launches if not item[2]]


def closing_message(uses, last_text):
    """The turn's last visible message: the last post, else the last assistant text."""
    posts = [str(inp.get("text")) for _, _, name, inp, _ in uses
             if POST.search(name) and isinstance(inp.get("text"), str) and inp["text"].strip()]
    return posts[-1] if posts else last_text


def ends_on_question(text):
    plain = URL_RX.sub(" ", strip_code(STOPPING_POINT_RX.sub("", str(text or "")))).strip()
    tail = plain[-400:]
    return bool(QUESTION_END_RX.search(tail) or OFFER_RX.search(tail))


def main():
    try:
        payload = json.load(sys.stdin)
        path = payload.get("transcript_path")
        if payload.get("stop_hook_active") or not path or not os.path.isfile(path):
            return 0
        sibling = load_sibling()
        override = os.environ.get("NO_IDLE_STEP_NOW")
        clock = sibling.parse_ts(override) if override else datetime.datetime.now(datetime.timezone.utc)
        uses, results, last_text = collect(read_entries(path))
        launches = in_flight(uses, results, clock, sibling)
        if not launches or not ends_on_question(closing_message(uses, last_text)):
            return 0
        with open(MESSAGE, encoding="utf-8") as f:
            reason = f.read().strip().format(launches="\n".join(f"  {c}" for c in launches))
        print(stop_notice(payload, reason, HOOK))
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
