#!/usr/bin/env python3
"""PreToolUse guard: a Fable subagent launch says why, and nothing inherits Fable.

User directive, 2026-12-24: "use fable without my approval when appropriate;
just explain your reasoning". It replaces the 2026-09-01 directive
(ai-config#2927) that every Fable launch needed explicit, specific permission.

What the older directive caught still matters. An `Agent` call with no `model`
inherits the conductor's model, so in a Fable session the cheapest thing to
type is the most expensive thing to run, and nothing reports the substitution
(measured: 8 of 10 launches in one session, then the account's usage limit).
Nobody chose that launch, so it has no reasoning to explain.

## What it decides

For an `Agent` launch (also reported as `Task`, `invoke_subagent`, Codex's
`spawn_agent`, or any other name `scripts/lib/tool_names.py` lists):

  - `model` names Fable (`fable` anywhere in the value, case-insensitive) and
    the launch has a `Fable-reason: <why>` line of four words or more -> silent.
  - `model` names Fable with no such line -> DENY.
  - `model` is absent and the session's own model is Fable -> DENY: name a
    model, and a `Fable-reason:` line if it is Fable.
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

## Opting back into ask-first

`AI_CONFIG_FABLE_ASK_FIRST=1` restores the older rule: a Fable launch, named
or inherited, is denied unless `FABLE_SUBAGENT_OK=1` records the user's yes
for that one command.

Run with `--dry-run '<payload json>'` to see the verdict without acting.
"""
import json
import os
import re
import sys
from pathlib import Path

OVERRIDE_ENV = "FABLE_SUBAGENT_OK"
# The subagent-launch tool has a different name in each harness, and the
# adapters forward the payload's own `tool_name` unchanged, so a Codex
# `spawn_agent` reaches this hook as `spawn_agent`. The names live in one place,
# scripts/lib/tool_names.py (ai-config#3740): a hard-coded set here omitted
# `spawn_agent`, and the prohibition was silently off in Codex sessions.
_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from fable_choice import ask_first, is_reason  # noqa: E402
    BROKEN_INSTALL = ""
except Exception as exc:  # broken install: fail closed, so no reason is accepted
    print(f"no-fable-subagent: scripts/lib/fable_choice.py is missing ({exc}); "
          "every Fable launch is denied until the install is repaired", file=sys.stderr)
    BROKEN_INSTALL = ("BROKEN INSTALL: scripts/lib/fable_choice.py is missing, so no "
                      "reason can be accepted. Repair the ai-config install, or pass "
                      "`sonnet` / `haiku` meanwhile.\n\n")

    def ask_first():  # noqa: D103
        return os.environ.get("AI_CONFIG_FABLE_ASK_FIRST") == "1"

    def is_reason(text):  # noqa: D103
        return False
try:
    from tool_names import is_subagent_tool
except Exception:  # broken install: the launch tools named in ai-config#3740
    def is_subagent_tool(name):  # noqa: D103
        return str(name or "").lower() in {
            "agent", "task", "invoke_subagent", "spawn_agent", "collaboration.spawn_agent"}
TAIL_BYTES = 400_000
REASON_LINE = re.compile(r"^[ \t]*Fable-reason:(.*)$", re.M | re.I)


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


def states_reason(value):
    """True when any string in the launch holds a `Fable-reason: <why>` line."""
    if isinstance(value, str):
        return any(is_reason(m.group(1)) for m in REASON_LINE.finditer(value))
    if isinstance(value, dict):
        value = list(value.values())
    return isinstance(value, list) and any(states_reason(v) for v in value)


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
            what = f"`model: {model}` names Fable"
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
            what = f"no `model` is set, so the launch inherits the session model `{sess}`"
        if ask_first():
            if os.environ.get(OVERRIDE_ENV) == "1":
                return None, ""
            return "deny", (
                "MECHANISTIC PROHIBITION: ask-first is on, so no subagent runs on "
                "Fable without the user's explicit, specific permission.\n\n"
                f"    This launch: {what}.\n\n"
                "Pass `model: \"sonnet\"` (or `haiku`) for mechanical or bounded "
                "work. If Fable would be the best fit, ask on a decision card "
                "(request_decision); if the user has said yes to running THIS launch "
                f"on Fable, re-run it with {OVERRIDE_ENV}=1 set for that one command. "
                "Do not export the override for the session.")
        named = isinstance(model, str) and bool(model.strip())
        if named and states_reason(inp):
            return None, ""
        return "deny", (
            BROKEN_INSTALL + "MECHANISTIC REQUIREMENT: a subagent runs on Fable only when the launch "
            "names it and says why (Ezra, 2026-12-24).\n\n"
            f"    This launch: {what}.\n\n"
            "Pass `model: \"sonnet\"` (or `haiku`) for mechanical or bounded work. "
            "If Fable is the best fit, pass `model: \"fable\"`, put a line "
            "`Fable-reason: <why Fable fits this task>` (four words or more) in the "
            "prompt, and tell the user the reason. No permission is needed.")
    if tool == "Workflow":
        sess = session_model(payload)
        if is_fable(sess):
            return "warn", (
                f"no-fable-subagent: this session runs on `{sess}`, so every "
                "`agent()` call in the workflow script that omits `model` will "
                "run on Fable without anyone choosing it. Set `model` on each "
                "`agent()` call, and tell the user why for any that use Fable."
                + (" Ask-first is on: get the user's yes before running."
                   if ask_first() else ""))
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
