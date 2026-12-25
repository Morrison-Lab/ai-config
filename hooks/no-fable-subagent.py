#!/usr/bin/env python3
"""PreToolUse guard: a subagent runs on Fable only with a stated reason.

User directive, 2026-12-24: "you can use fable without my approval; just be
judicious and explain yourself". It replaces the 2026-09-01 directive
(ai-config#2927) that every Fable launch needed the user's explicit yes. The
file keeps its old name because installed hook registrations point at it, and a
registration whose script is missing denies every call its matcher names.

A launch can reach Fable without naming it. An `Agent` call with no `model`
inherits the conductor's model, so in a Fable session the cheapest thing to
type -- omit the parameter -- is the most expensive thing to run, and nothing
reports the substitution (8 of 10 launches in one session, ai-config#2927).
Nobody chose Fable there, so nobody can explain it.

## What it decides

For an `Agent` launch (also reported as `Task`, `invoke_subagent`, Codex's
`spawn_agent`, or any other name `scripts/lib/tool_names.py` lists):

  - `model` names Fable (`fable` anywhere in the value, case-insensitive) and
    a `Fable: <why this task needs it>` line is in the call -> silent.
  - `model` names Fable and there is no such line, or its reason is shorter
    than MIN_REASON_WORDS words, is an unfilled `<...>` slot, or argues
    against Fable -> DENY.
  - `model` is absent and the session's own model is Fable -> DENY, because an
    inherited model is not a choice.
  - `model` names any other tier -> silent.
  - `model` is absent and the session model cannot be read -> silent, with
    an `additionalContext` note saying the check could not run. Failing
    open here is deliberate: a hook that blocks every launch whenever a
    transcript is unreadable would stop work on a guess.

For a `Workflow` launch in a Fable session: WARN only. Its `agent()` calls
inherit the same way, but they live inside a script this hook cannot
inspect, so it says so and leaves the decision visible rather than blocking
a run that may set `model` on every call.

The session model comes from the transcript the harness names in the
payload (`transcript_path`), read from the tail: the latest `assistant`
record that carries `message.model` decides. No other hook reads that
field; `no-unmeasured-clock-claim.py` reads the same file for its clock
text, and that is the precedent for reading the transcript at all.

The hook checks that a reason is written, not that it is a good one, and it
cannot check that the user was told. Both are the writer's and the reviewer's
job (shared/workflow/fable-subagents.md).

Run with `--dry-run '<payload json>'` to see the verdict without acting.
"""
import json
import os
import re
import sys
from pathlib import Path

REASON_LINE = re.compile(r"^[ \t]*Fable:(.*)$", re.M | re.I)
AGAINST = re.compile(r"^\W*not\s+((the\s+best|a)\s+fit|needed|worth)\b", re.I)
MIN_REASON_WORDS = 4
# The subagent-launch tool has a different name in each harness, and the
# adapters forward the payload's own `tool_name` unchanged, so a Codex
# `spawn_agent` reaches this hook as `spawn_agent`. The names live in one place,
# scripts/lib/tool_names.py (ai-config#3740): a hard-coded set here omitted
# `spawn_agent`, and the check was silently off in Codex sessions.
_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from tool_names import is_subagent_tool
except Exception:  # broken install: the launch tools named in ai-config#3740
    def is_subagent_tool(name):  # noqa: D103
        return str(name or "").lower() in {
            "agent", "task", "invoke_subagent", "spawn_agent", "collaboration.spawn_agent"}
TAIL_BYTES = 400_000


def _read_payload():
    args = sys.argv[1:]
    dry = "--dry-run" in args or "--simulate" in args
    if dry:
        positional = [a for a in args if not a.startswith("-")]
        if positional:
            raw = positional[0].strip()
            if raw.startswith("{"):
                try:
                    return json.loads(raw), True
                except Exception:
                    pass
            return {"tool_name": "Agent", "tool_input": {"prompt": raw}}, True
    try:
        payload = json.load(sys.stdin)
        return (payload if isinstance(payload, dict) else {}), dry
    except Exception as exc:
        print(f"no-fable-subagent: unreadable hook input ({exc})", file=sys.stderr)
        return {}, dry


def session_model(payload):
    """The model of the latest assistant record in the session transcript, or None."""
    tpath = payload.get("transcript_path") or payload.get("transcriptPath")
    if not isinstance(tpath, str) or not tpath.strip():
        return None
    path = Path(tpath.strip())
    try:
        size = path.stat().st_size
        with path.open("rb") as fh:
            fh.seek(max(0, size - TAIL_BYTES))
            chunk = fh.read().decode("utf-8", "replace")
    except OSError:
        return None
    for line in reversed(chunk.splitlines()):
        if '"assistant"' not in line:
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue
        if rec.get("type") != "assistant":
            continue
        model = (rec.get("message") or {}).get("model")
        if isinstance(model, str) and model:
            return model
    return None


def is_fable(model):
    return isinstance(model, str) and "fable" in model.lower()


def has_reason(inp):
    """True when a `Fable:` line in the call's text says why this task needs Fable."""
    text = "\n".join(v for v in inp.values() if isinstance(v, str))
    for m in REASON_LINE.finditer(text):
        reason = m.group(1).strip()
        words = re.findall(r"[A-Za-z0-9]+", re.sub(r"<[^<>]*>", " ", reason))
        if len(words) >= MIN_REASON_WORDS and not AGAINST.search(reason):
            return True
    return False


def decide(payload):
    """(decision, text): decision in {"deny", "warn", "note", None}."""
    tool = payload.get("tool_name") or ""
    inp = payload.get("tool_input")
    inp = inp if isinstance(inp, dict) else {}
    if is_subagent_tool(tool):
        model = inp.get("model")
        if isinstance(model, str) and model.strip():
            if not is_fable(model) or has_reason(inp):
                return None, ""
            return "deny", (
                f"no-fable-subagent: `model: {model}` names Fable and the launch "
                "gives no reason. Fable needs no permission, but use it judiciously "
                "and explain the choice: add a line `Fable: <why this task needs "
                f"it>` (at least {MIN_REASON_WORDS} words, not opening with 'not "
                "needed' or 'not the best fit') to the prompt, and tell "
                "the user in your reply that you launched on Fable and why. For "
                "bounded or mechanical work pass `model: \"sonnet\"` (or `haiku`).")
        sess = session_model(payload)
        if sess is None:
            return "note", (
                "no-fable-subagent: this Agent launch sets no `model`, so it "
                "inherits the session model, and the transcript could not be "
                "read to tell whether that is Fable. Pass `model` explicitly "
                "(`sonnet` or `haiku` for bounded work).")
        if not is_fable(sess):
            return None, ""
        return "deny", (
            "no-fable-subagent: no `model` is set, so the launch inherits the "
            f"session model `{sess}` without anyone choosing it. Pass `model`: "
            "`sonnet` or `haiku` for bounded work, or name Fable and add a line "
            "`Fable: <why this task needs it>`.")
    if tool == "Workflow":
        sess = session_model(payload)
        if is_fable(sess):
            return "warn", (
                f"no-fable-subagent: this session runs on `{sess}`, so every "
                "`agent()` call in the workflow script that omits `model` will "
                "run on Fable. Set `model` on each `agent()` call, and say why "
                "for each one that uses Fable.")
    return None, ""


def main():
    payload, dry = _read_payload()
    if not payload:
        return 0
    decision, text = decide(payload)
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse"}}
    if decision == "deny":
        out["hookSpecificOutput"]["permissionDecision"] = "deny"
        out["hookSpecificOutput"]["permissionDecisionReason"] = text
        print(json.dumps(out))
        return 0
    if decision in ("warn", "note"):
        out["hookSpecificOutput"]["additionalContext"] = text
        out["systemMessage"] = text.split("\n")[0]
        print(json.dumps(out))
        return 0
    if dry:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
