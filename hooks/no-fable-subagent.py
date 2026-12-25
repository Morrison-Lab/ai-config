#!/usr/bin/env python3
"""PreToolUse guard: no subagent runs on Fable unless the launch says why.

User directive, 2026-12-25 (Ezra): "use fable without my approval when
appropriate; just explain your reasoning". It replaced the directive of
2026-09-01 (ai-config#2927): "don't ever [spawn subagents using Fable] without
my explicit specific permission." A Fable launch no longer needs his yes, but
it still needs a reason written for this task, in a `Fable-fit:` line of the
prompt, so that every Fable launch is a choice someone made and can read.

The launch that violated the old rule never named Fable. An `Agent` call with no
`model` inherits the conductor's model, so in a Fable session the cheapest
thing to type -- omit the parameter -- is the most expensive thing to run,
and nothing reports the substitution. Measured in the session that received
the directive: 10 `Agent` launches, 8 of them inherited `claude-fable-5-1`
this way (six adversarial reviews, two sidecars), and the account then hit
its usage limit. The two launches that set `model: sonnet` were the only
ones that did not.

## What it decides

For an `Agent` launch (also reported as `Task`, `invoke_subagent`, Codex's
`spawn_agent`, or any other name `scripts/lib/tool_names.py` lists):

  - `model` names Fable (`fable` anywhere in the value, case-insensitive)
    -> DENY, unless the prompt has a line `Fable-fit: <why Fable fits this
    task>` whose reason has at least MIN_REASON_WORDS words.
  - `model` is absent and the session's own model is Fable -> DENY, always:
    an inherited Fable launch is one nobody chose, and no reason line can
    make it a choice. Pass `model` instead.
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

## The reason is the record

The `Fable-fit:` line is what the user reads when he asks why a launch ran
on Fable, so it names something about this task (its depth, its risk, what
a cheaper tier would miss), not the model's general strengths. The old
`FABLE_SUBAGENT_OK=1` override recorded a yes that is no longer asked for,
and it is no longer read.

Run with `--dry-run '<payload json>'` to see the verdict without acting.
"""
import json
import os
import re
import sys
from pathlib import Path

MIN_REASON_WORDS = 4
FABLE_FIT = re.compile(r"^[ \t]*Fable-fit:[ \t]*(.*?)[ \t]*$", re.M | re.I)
# The subagent-launch tool has a different name in each harness, and the
# adapters forward the payload's own `tool_name` unchanged, so a Codex
# `spawn_agent` reaches this hook as `spawn_agent`. The names live in one place,
# scripts/lib/tool_names.py (ai-config#3740): a hard-coded set here omitted
# `spawn_agent`, and the prohibition was silently off in Codex sessions.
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


def fable_reason(inp):
    """The `Fable-fit:` reason in the prompt when it is long enough, else None."""
    prompt = inp.get("prompt")
    if not isinstance(prompt, str):
        return None
    for m in FABLE_FIT.finditer(prompt):
        reason = m.group(1)
        if "<" not in reason and len(re.findall(r"[A-Za-z0-9']+", reason)) >= MIN_REASON_WORDS:
            return reason
    return None


def decide(payload):
    """(decision, text): decision in {"deny", "warn", None}."""
    tool = payload.get("tool_name") or ""
    inp = payload.get("tool_input")
    inp = inp if isinstance(inp, dict) else {}
    if is_subagent_tool(tool):
        model = inp.get("model")
        if isinstance(model, str) and model.strip():
            if not is_fable(model):
                return None, ""
            if fable_reason(inp):
                return None, ""
            return "deny", (
                "no-fable-subagent: this launch names Fable "
                f"(`model: {model}`) but its prompt says no reason. Ezra lets an "
                "agent pick Fable without asking when it fits, as long as it "
                "explains why (2026-12-25). Add a line to the prompt:\n\n"
                "    Fable-fit: <why this task needs Fable, in at least "
                f"{MIN_REASON_WORDS} words>\n\n"
                "and say the same reason in your reply. If no reason about this "
                "task comes to mind, pass `model: \"sonnet\"` (or `haiku` for "
                "bounded work, `opus` for hard reasoning) instead.")
        else:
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
                "no-fable-subagent: no `model` is set, so this launch inherits "
                f"the session model `{sess}`, a Fable launch nobody chose "
                "(ai-config#2927). Pass `model` explicitly: `sonnet` or `haiku` "
                "for bounded work, `opus` for hard reasoning, or `fable` with a "
                "`Fable-fit: <why this task needs Fable>` line in the prompt.")
    if tool == "Workflow":
        sess = session_model(payload)
        if is_fable(sess):
            return "warn", (
                f"no-fable-subagent: this session runs on `{sess}`, so every "
                "`agent()` call in the workflow script that omits `model` will "
                "run on Fable without anyone choosing it. Set `model` on each "
                "`agent()` call; a call that picks Fable should say why in its "
                "prompt, as a `Fable-fit:` line.")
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
