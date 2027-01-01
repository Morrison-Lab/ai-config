"""Run several hooks on one call and join their answers into one.

Shared by hooks/_run_all.py, which starts the hooks of an event (ai-config#2406),
and hooks/forward-renamed-github-mcp.py, which runs the GitHub guards for a
server under another name (ai-config#6986).
"""
import concurrent.futures
import json
import os
import re
import signal
import subprocess
import sys
import time

# An "allow" skips the harness's permission prompt, so it is passed on only
# where the caller asks for it, and never over an ask or a deny.
RANK = {"deny": 3, "ask": 2, "allow": 1}
# Claude Code cuts a longer `additionalContext` or `systemMessage` to a preview.
FIELD_CAP = 10_000
# Processes that run_hooks keeps at the same time. Starting one takes up to 8 file
# descriptors, and macOS gives a process 256.
PROCESSES_AT_ONCE = 16
# How long run_hooks waits past its deadline for hooks that it ended to be gone.
LAST_WAIT_S = 2
SEVERAL = "Other checks refuse this call too. Fix every finding, here and above, before you retry."
SEVERAL_AT_STOP = "Other checks found more. Act on every finding, here and above, before you stop again."
UNDECIDED = "These ai-config checks did not finish, so they decided nothing about this call:"
UNDECIDED_ELSEWHERE = "These ai-config checks did not finish, so they decided nothing:"
# Where Claude Code gives the model what a hook prints as plain text.
PLAIN_TEXT_EVENTS = {"UserPromptSubmit", "SessionStart"}


def guards(event):
    """Whether an EVENT that some hook never saw must be refused.

    A tool call must be: a guard could have refused it. Elsewhere a refusal costs
    more than a missed check. It would discard the user's prompt, or keep a
    session from ending.
    """
    return event == "PreToolUse"


def read_answer(script, code, stdout, stderr, event="PreToolUse"):
    """What hook SCRIPT said, as a dict: {} for nothing, {"failed": why} for a crash."""
    if code == 2:
        return {"decision": "block", "reason": stderr.strip() or f"{script} refused this call."}
    if stderr.strip():
        print(stderr.strip(), file=sys.stderr)
    if code != 0:
        last = (stderr.strip().splitlines() or ["no message"])[-1][:300]
        return {"failed": f"{script} exited {code}: {last}"}
    if not stdout.strip():
        return {}
    if event in PLAIN_TEXT_EVENTS and not stdout.lstrip().startswith("{"):
        return {"hookSpecificOutput": {"additionalContext": stdout.strip()}}
    try:
        answer = json.loads(stdout)
    except ValueError as exc:
        return {"failed": f"{script} printed invalid JSON: {exc}"}
    return answer if isinstance(answer, dict) else {}


def not_run(event, why):
    """The answer in place of one from a hook that did not get to run, for the reason WHY."""
    if guards(event):
        return {"decision": "block", "reason": f"{why}. Try the call again.", "not_run": True}
    return {"failed": why, "not_run": True}


def cut_short(script, event="PreToolUse"):
    """The answer in place of SCRIPT's, when it was stopped before its own timeout."""
    return not_run(event, f"{script} did not get its full time, since other ai-config hooks took too long")


def variables(hook):
    """The variables that HOOK's entry sets for it, as in `NAME=value python3 ...`."""
    return dict(word.split("=", 1) for word in re.match(r"(?:\w+=\S* )*", hook.get("command", "")).group().split())


def run_hook(hook, root, text, cwd, deadline, started, event="PreToolUse"):
    """The answer of one HOOK entry of the copy at ROOT, run as its own process.

    The process joins the list STARTED, and is ended at the DEADLINE.
    """
    script, limit, left = hook["script"], hook.get("timeout", 60), deadline - time.monotonic()
    if left <= 0:
        return cut_short(script, event)
    argv = [sys.executable, "-X", "utf8", os.path.join(root, "hooks", "_live.py"), script]
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=root, **variables(hook))
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                errors="replace", cwd=cwd, env=env)
    except OSError as exc:
        return not_run(event, f"{script} could not be started ({exc})")
    started.append(proc)
    try:
        stdout, stderr = proc.communicate(text, timeout=min(limit, left))
    except subprocess.TimeoutExpired:
        # Its output is not read: a process that the hook left behind can hold the pipes open.
        proc.kill()
        proc.wait()
        started.remove(proc)  # the last lasting reference, so its pipes close now
        return cut_short(script, event) if left < limit else {"failed": f"{script} did not finish in its {limit} s"}
    return read_answer(script, proc.returncode, stdout, stderr, event)


def timed(run, *args):
    """The answer of RUN(*ARGS), with the time it took."""
    began = time.monotonic()
    return {**run(*args), "took_ms": (time.monotonic() - began) * 1000}


def run_hooks(hooks, root, text, cwd, deadline, event="PreToolUse"):
    """The answers of HOOKS, in order, by the time.monotonic() DEADLINE.

    No hook's process outlives this function, but a thread can, so the caller
    must leave with os._exit. Call it from the main thread: it handles SIGTERM.
    """
    started = []

    def end_all():
        for proc in list(started):
            proc.kill()  # does nothing to one that has ended

    def end(*_):
        end_all()
        os._exit(2 if guards(event) else 1)

    signal.signal(signal.SIGTERM, end)
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=min(len(hooks), PROCESSES_AT_ONCE))
    try:
        runs = [pool.submit(timed, run_hook, hook, root, text, cwd, deadline, started, event) for hook in hooks]
        done, _ = concurrent.futures.wait(runs, timeout=max(0, deadline - time.monotonic()) + LAST_WAIT_S)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
        end_all()
    return [run.result() if run in done else cut_short(hook["script"], event) for run, hook in zip(runs, hooks)]


def fit(notes):
    """NOTES as one text under FIELD_CAP, by cutting the longest ones."""
    notes = list(dict.fromkeys(notes))
    whole = "\n\n".join(notes)
    if len(whole) < FIELD_CAP:
        return whole
    room, share = FIELD_CAP - 100, 0
    for left, size in zip(range(len(notes), 0, -1), sorted(len(note) + 20 for note in notes)):
        share = room // left
        if size > share:
            break
        room -= size
    share -= 20
    return "\n\n".join(note if len(note) <= share else note[:share] + " [cut here]"
                       for note in notes)[:FIELD_CAP - 1]


def answer_parts(answer):
    """(the inner part, the decision) of a hook's ANSWER. Another decision than RANK's is None."""
    inner = answer.get("hookSpecificOutput")
    inner = inner if isinstance(inner, dict) else {}
    said = inner.get("permissionDecision") or answer.get("decision")
    said = "deny" if said == "block" else said
    return inner, said if isinstance(said, str) and said in RANK else None


def combine(event, answers, allow=False):
    """One hook answer from many: the strictest decision, with every note joined."""
    decision, reasons, notes, messages, failed = None, {}, [], [], []
    merged = {}
    for answer in answers:
        inner, said = answer_parts(answer)
        if said and (allow or said != "allow"):
            reason = inner.get("permissionDecisionReason") or answer.get("reason")
            if reason:
                reasons.setdefault(said, []).append(str(reason))
            if RANK[said] > RANK.get(decision, 0):
                decision = said
        if inner.get("additionalContext"):
            notes.append(str(inner["additionalContext"]))
        if answer.get("systemMessage"):
            messages.append(str(answer["systemMessage"]))
        if answer.get("failed"):
            failed.append(answer["failed"])
        if isinstance(inner.get("updatedInput"), dict):
            merged["updatedInput"] = inner["updatedInput"]
        if answer.get("continue") is False:
            merged["stop"] = str(answer.get("stopReason") or "")
    if failed:
        report = "\n- ".join([UNDECIDED if guards(event) else UNDECIDED_ELSEWHERE, *failed])
        if guards(event):  # at a Stop, a note for the model keeps the turn going
            notes.append(report)
        messages.append(report)
    out = {}
    inner = {"hookEventName": event}
    first, *others = dict.fromkeys(reasons.get(decision, [])) or [""]
    several = SEVERAL_AT_STOP if event == "Stop" else SEVERAL
    reason = "\n\n".join([first, several, *others] if others and decision == "deny" else [first, *others])
    if decision and event == "PreToolUse":
        inner["permissionDecision"] = decision
        inner["permissionDecisionReason"] = reason
    elif decision == "deny":
        out["decision"] = "block"
        out["reason"] = reason
    if "updatedInput" in merged and decision != "deny":
        inner["updatedInput"] = merged["updatedInput"]
    if notes:
        inner["additionalContext"] = fit(notes)
    if len(inner) > 1:
        out["hookSpecificOutput"] = inner
    if messages:
        out["systemMessage"] = fit(messages)
    if "stop" in merged:
        out["continue"] = False
        out["stopReason"] = merged["stop"]
    return out
