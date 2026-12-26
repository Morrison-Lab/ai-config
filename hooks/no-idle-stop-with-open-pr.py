#!/usr/bin/env python3
"""Stop: block ending a turn while an owned PR is open, idle and not FINAL, with no wake armed.

ai-config#6506. Ezra, 2026-12-04 11:04 AM PST, after two PRs stalled that
day: "prevent stalls?".

- The thread "Define algorithmic bias mathematically" reported at 10:26 AM that
  every check on lds#3710 passed except the review-verdict gate, set every
  checklist line to done, and ended its turn with its own next steps (re-run
  the review, cross-model review, the fully-clean checker) undone.
  No check was running, so its PR subscription had no event to deliver, and it
  had armed no scheduled wake. The coordinator's hourly pass found it 37
  minutes later.
- macros#477 sat about 85 minutes with green CI and no review started
  (macros#480 adds the missing review trigger). The same state: an open PR, a
  head with nothing running, no FINAL report, and nothing to wake the thread.

Why the existing guards missed both:

- `no-resolve-with-open-pr.py` and `no-open-work-in-resolved-thread.py` fire
  only on a resolve, and neither thread resolved.
- `no-unmonitored-pr.py` demands a wake only when the reply says it waits on
  CI, review or merge, and it counts `subscribe_pr_activity` as a wake. A
  subscription delivers only external events, so it never wakes a thread
  whose next step is its own.
- `no-owner-silence-while-pr-waits.py` fires after an hour of silence.

Why Stop and not a PreToolUse deny: the defect is ending the turn, and the
turn's last call (a post_message) looks the same as any mid-turn report, so
only the Stop event can tell. The block is a deny of the stop: the agent must
continue. `stop_notice` blocks at most once per turn and never while
`stop_hook_active` is set, so a state the agent cannot change cannot wedge it.

Rule. The owned PRs are those this session subscribed to with
`subscribe_pr_activity` (and did not unsubscribe), plus any whose URL a
successful `create_pull_request` result carries. For each, a live read
(`gh api`) decides:

  1. ALLOW when the PR is closed or merged.
  2. ALLOW when a check run on its head is queued or in progress: its
     completion is an event the subscription delivers.
  3. ALLOW when a scheduled wake is still pending: a successful `send_later`
     whose fire time is in the future, or a `create_trigger`,
     `update_trigger`, `ScheduleWakeup` or `CronCreate` this turn.
  4. ALLOW when a decision card (`request_decision`) was posted this turn:
     the thread waits on the person, who is told what to choose.
  5. ALLOW when the session's latest post_message naming the PR says FINAL
     and no push followed it: the PR waits on the person's merge line.
  6. Otherwise BLOCK, naming the PR and the three ways out.

Fails open on a malformed payload, a missing transcript, a missing `gh`, or a
failed or slow read: a Stop block that cannot be cleared would wedge a session,
and the hourly backlog pass remains the backstop.

Tests: hooks/test-no-idle-stop-with-open-pr.py. `NO_IDLE_PR_STATE` names a
JSON file mapping `owner/repo#N` to `{"state": ..., "running": n}` in place of
the live read, and `NO_IDLE_PR_NOW` fixes the clock.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

try:
    from tool_names import standard_lines  # ai-config#7004
except ImportError as _exc:  # broken install: miss a renamed server's calls only
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)
    standard_lines = iter

try:
    from agent_notice import stop_notice
    from pr_create import pushes
except Exception:
    sys.exit(0)

HOOK = "no-idle-stop-with-open-pr"
SUBSCRIBE = "mcp__claude-code-remote__subscribe_pr_activity"
UNSUBSCRIBE = "mcp__claude-code-remote__unsubscribe_pr_activity"
CREATE = re.compile(r"^mcp__github__create_pull_request")
SEND_LATER = "mcp__claude-code-remote__send_later"
TURN_WAKES = {"mcp__claude-code-remote__create_trigger", "mcp__claude-code-remote__update_trigger",
              "ScheduleWakeup", "CronCreate"}
DECISION = "mcp__hearthbot__request_decision"
POST = "mcp__hearthbot__post_message"
PR_URL = re.compile(r"github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)")
FINAL = re.compile(r"\bFINAL\b")
READ_TIMEOUT_S = 8

MESSAGE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages", f"{HOOK}.md")
DRAFT_MESSAGE = MESSAGE.replace(".md", "-draft.md")


def now():
    override = os.environ.get("NO_IDLE_PR_NOW")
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


def scan(path):
    """Owned PRs, per-PR FINAL state, and whether a wake or card covers this turn."""
    entries = []
    for line in standard_lines(open(path, encoding="utf-8")):
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue
    turn_start = max((i for i, e in enumerate(entries) if is_prompt(e)), default=0)
    uses = {}      # tool_use id -> (index, name, input, timestamp)
    results = {}   # tool_use id -> (is_error, text)
    for i, e in enumerate(entries):
        blocks = (e.get("message") or {}).get("content")
        for b in blocks if isinstance(blocks, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                uses[b.get("id")] = (i, b.get("name") or "", b.get("input") or {}, e.get("timestamp"))
            elif b.get("type") == "tool_result":
                content = b.get("content")
                text = content if isinstance(content, str) else json.dumps(content)
                results[b.get("tool_use_id")] = (bool(b.get("is_error")), text)

    owned = {}          # "o/r#N" -> (owner, repo, number)
    final_at = {}       # key -> index of the latest FINAL post naming it
    named_at = {}       # key -> index of the latest post naming it
    last_push = -1
    covered = False
    clock = now()
    for ident, (i, name, inp, ts) in sorted(uses.items(), key=lambda kv: kv[1][0]):
        err, text = results.get(ident, (True, ""))
        if name == SUBSCRIBE and not err:
            key = f"{inp.get('owner')}/{inp.get('repo')}#{inp.get('pullNumber')}"
            owned[key.lower()] = (inp.get("owner"), inp.get("repo"), inp.get("pullNumber"))
        elif name == UNSUBSCRIBE and not err:
            key = f"{inp.get('owner')}/{inp.get('repo')}#{inp.get('pullNumber')}"
            owned.pop(key.lower(), None)
        elif CREATE.match(name) and not err:
            for o, r, n in PR_URL.findall(text):
                owned[f"{o}/{r}#{n}".lower()] = (o, r, n)
        elif name == SEND_LATER and not err:
            try:
                when = fire_time(inp, ts)
            except Exception:
                when = None
            if when is not None and when > clock:
                covered = True
        elif name in TURN_WAKES and not err and i >= turn_start:
            covered = True
        elif name == DECISION and not err and i >= turn_start:
            covered = True
        elif name == POST:
            body = str(inp.get("text") or "")
            for key, (_o, r, n) in owned.items():
                if re.search(rf"\b{re.escape(str(r))}#{n}\b|/pull/{n}\b", body, re.I):
                    named_at[key] = i
                    if FINAL.search(body):
                        final_at[key] = i
        else:
            try:
                if pushes(name, inp):
                    last_push = i
            except Exception:
                pass
    finals = {k for k, i in final_at.items() if i == named_at.get(k) and i > last_push}
    return owned, finals, covered


def live_state(owner, repo, number):
    """(state, running check count, is a draft) by a live read, or None when unknown."""
    fake = os.environ.get("NO_IDLE_PR_STATE")
    if fake:
        with open(fake, encoding="utf-8") as f:
            row = json.load(f).get(f"{owner}/{repo}#{number}".lower())
        return (row["state"], row["running"], row.get("draft", False)) if row else None
    if not shutil.which("gh"):
        return None
    pr = subprocess.run(
        ["gh", "api", f"repos/{owner}/{repo}/pulls/{number}", "--jq", "[.state, .head.sha, .draft] | @tsv"],
        capture_output=True, encoding="utf-8", errors="replace", timeout=READ_TIMEOUT_S)
    if pr.returncode != 0:
        return None
    state, sha, draft = pr.stdout.strip().split("\t")
    if state != "open":
        return state, 0, False
    runs = subprocess.run(
        ["gh", "api", f"repos/{owner}/{repo}/commits/{sha}/check-runs?per_page=100",
         "--jq", '[.check_runs[] | select(.status != "completed")] | length'],
        capture_output=True, encoding="utf-8", errors="replace", timeout=READ_TIMEOUT_S)
    if runs.returncode != 0:
        return None
    return state, int(runs.stdout.strip() or 0), draft == "true"


def main():
    try:
        payload = json.load(sys.stdin)
        path = payload.get("transcript_path")
        if payload.get("stop_hook_active") or not path or not os.path.isfile(path):
            return 0
        owned, finals, covered = scan(path)
        if covered or not owned:
            return 0
        idle, drafts = [], []
        for key, (o, r, n) in sorted(owned.items()):
            if key in finals:
                continue
            state = live_state(o, r, n)
            if state is None:
                return 0  # unknown: fail open
            if state[0] == "open" and state[1] == 0:
                idle.append(f"{r}#{n}")
                if state[2]:
                    drafts.append(f"{r}#{n}")
        if not idle:
            return 0
        prs = ", ".join(idle) + (" is" if len(idle) == 1 else " are")
        with open(MESSAGE, encoding="utf-8") as f:
            reason = f.read().strip().format(prs=prs)
        if drafts:
            with open(DRAFT_MESSAGE, encoding="utf-8") as f:
                reason += "\n" + f.read().strip().format(prs=", ".join(drafts))
        print(stop_notice(payload, reason, HOOK))
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
