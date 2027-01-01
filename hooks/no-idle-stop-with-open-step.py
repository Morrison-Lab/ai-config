#!/usr/bin/env python3
"""Stop: block ending a turn while the checklist has an open step and no wake is armed.

Issue: ai-config#6899.

What it catches. On 2026-12-17 a project thread posted "Next is the rest of
lds#3843, and then the remaining per-site issues.", ended its turn, and sat
idle for about an hour until Ezra asked whether it was working. Its checklist
still had the unstarted step for that work. The announcement hooks
(`no-announced-start-without-starting.py`, `no-announced-work-in-post-message.py`)
match wordings, and "Next is X" has none of theirs. Wordings are an open class;
the state is not. This hook keys on the state: a checklist step that is still
open when the turn ends is owed work, since a checklist lists only the
agent's own steps, whatever the closing sentence says.

Rule. Read the latest `update_progress_checklist` call in the transcript.
When it has a step that is unstarted (open circle) or in progress (six-spoked
asterisk), BLOCK the stop once per turn unless something will wake the
thread or the thread is waiting on someone else:

  1. a successful `send_later` whose fire time is still in the future;
  2. a `create_trigger`, `update_trigger`, `ScheduleWakeup` or `CronCreate`
     this turn;
  3. a PR subscription (`subscribe_pr_activity`) not since unsubscribed:
     its events wake the thread (`no-idle-stop-with-open-pr.py` covers a
     subscribed PR with nothing running on its head). A subscription to a PR
     that has since merged or closed still counts: reading live PR state
     here would add a network read to every stop, and the hook fails open;
  4. a background task started this turn (a Bash or Agent call with
     `run_in_background`), whose completion notice wakes the thread;
  5. a decision card (`request_decision`) or a message to the coordinator
     or another thread this turn: the answer comes back as a wake;
  6. the turn's last user-visible message names a blocker or a wait
     ("blocked on", "waiting for", "once", "until", "pending") or asks a
     question, so the person knows the thread is waiting on them.

Why Stop and not a PreToolUse deny on `post_message`: a turn can end after a
plain post, a `post_message` with `last_message: true`, or `no_reply_needed`,
and only the Stop event sees all three. The block asks the agent to continue;
`stop_notice` blocks at most once per turn and never while
`stop_hook_active` is set, so a state the agent cannot change cannot wedge it.

The phrase hooks stay as the fallback for a turn that posted no checklist.

Fails open on a malformed payload or a missing transcript.

Tests: hooks/test-no-idle-stop-with-open-step.py. `NO_IDLE_STEP_NOW` fixes
the clock.
"""
import datetime
import json
import os
import re
import sys

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

try:
    from agent_notice import stop_notice
    from fences import strip_code
except Exception:
    sys.exit(0)

HOOK = "no-idle-stop-with-open-step"
CHECKLIST = re.compile(r"(^|__)update_progress_checklist$")
SUBSCRIBE = "mcp__claude-code-remote__subscribe_pr_activity"
UNSUBSCRIBE = "mcp__claude-code-remote__unsubscribe_pr_activity"
SEND_LATER = "mcp__claude-code-remote__send_later"
TURN_WAKES = {
    "mcp__claude-code-remote__create_trigger",
    "mcp__claude-code-remote__update_trigger",
    "ScheduleWakeup",
    "CronCreate",
    "mcp__hearthbot__request_decision",
    "mcp__hearthbot__message_coordinator",
    "mcp__hearthbot__message_thread",
}
BACKGROUND_TOOLS = {"Bash", "Agent", "Task"}
POST = re.compile(r"(^|__)(post_message|reply|update_message)$")
OPEN_STEP = ("○", "✱")
# Narrower than the phrase hooks' CONDITIONAL_RX: "when", "if" and "after"
# appear in most reports, so they would exempt nearly every message.
WAITING_RX = re.compile(
    r"\b(?:blocked|blocker|blocking|waiting|waits? (?:on|for)|awaiting|"
    r"pending|until|once)\b|\?(?=[\s)*_\"']|$)",
    re.I,
)
# A link's query string ("?thread=cmsg_...") is no question, so URLs go first.
URL_RX = re.compile(r"https?://[^\s)>\]]+|\]\(#[^)]*\)")

MESSAGE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages", f"{HOOK}.md")


def now():
    override = os.environ.get("NO_IDLE_STEP_NOW")
    if override:
        return parse_ts(override)
    return datetime.datetime.now(datetime.timezone.utc)


def parse_ts(text):
    return datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00"))


def fire_time(inp, ts):
    """The UTC fire time of a send_later call, or None if it cannot be read."""
    if inp.get("delay_minutes") is not None:
        return parse_ts(ts) + datetime.timedelta(minutes=float(inp["delay_minutes"]))
    at = str(inp.get("at") or "")
    m = re.match(r"^(.*?)\[([^\]]+)\]$", at)
    if m:
        from zones import zone_or_latest
        return datetime.datetime.fromisoformat(m.group(1)).replace(tzinfo=zone_or_latest(m.group(2)))
    return parse_ts(at) if at else None


def is_prompt(entry):
    """A user entry that starts a turn: anything but a tool_result."""
    if entry.get("type") != "user":
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, list):
        return not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)
    return True


def open_steps(checklist):
    """The step lines of a checklist that are unstarted or in progress."""
    return [ln.strip() for ln in str(checklist or "").splitlines()
            if ln.lstrip().startswith(OPEN_STEP)]


def scan(path):
    """(open steps of the latest checklist, whether a wake or a wait covers the stop)."""
    entries = list(transcript_records(path))
    turn_start = max((i for i, e in enumerate(entries) if is_prompt(e)), default=0)
    uses = []      # (index, id, name, input, timestamp)
    errors = {}    # tool_use id -> is_error
    for i, e in enumerate(entries):
        blocks = (e.get("message") or {}).get("content")
        for b in blocks if isinstance(blocks, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                uses.append((i, b.get("id"), str(b.get("name") or ""),
                             b.get("input") or {}, e.get("timestamp")))
            elif b.get("type") == "tool_result":
                errors[b.get("tool_use_id")] = bool(b.get("is_error"))

    checklist = None
    subscribed = set()
    covered = False
    last_post = None
    clock = now()
    for i, ident, name, inp, ts in uses:
        # A call with no result yet (this turn's last post) counts as sent.
        err = errors.get(ident, False)
        this_turn = i >= turn_start
        if CHECKLIST.search(name) and not err:
            text = inp.get("text")
            if isinstance(text, str):
                checklist = text
        elif name == SUBSCRIBE and not err:
            subscribed.add(f"{inp.get('owner')}/{inp.get('repo')}#{inp.get('pullNumber')}".lower())
        elif name == UNSUBSCRIBE and not err:
            subscribed.discard(f"{inp.get('owner')}/{inp.get('repo')}#{inp.get('pullNumber')}".lower())
        elif name == SEND_LATER and not err:
            try:
                when = fire_time(inp, ts)
            except Exception:
                when = None
            if when is not None and when > clock:
                covered = True
        elif name in TURN_WAKES and not err and this_turn:
            covered = True
        elif name in BACKGROUND_TOOLS and not err and this_turn and inp.get("run_in_background"):
            covered = True
        elif POST.search(name) and this_turn:
            text = inp.get("text")
            if isinstance(text, str) and text.strip():
                last_post = text
    if subscribed:
        covered = True
    if last_post is not None and WAITING_RX.search(URL_RX.sub(" ", strip_code(last_post))):
        covered = True
    return open_steps(checklist), covered


def main():
    try:
        payload = json.load(sys.stdin)
        path = payload.get("transcript_path")
        if payload.get("stop_hook_active") or not path or not os.path.isfile(path):
            return 0
        steps, covered = scan(path)
        if covered or not steps:
            return 0
        with open(MESSAGE, encoding="utf-8") as f:
            reason = f.read().strip().format(steps="\n".join(f"  {s}" for s in steps))
        print(stop_notice(payload, reason, HOOK))
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
