#!/usr/bin/env python3
"""PreToolUse guard: a subagent runs on Fable only when somebody chose it and said why.

User directive, 2026-12-24 (ai-config#7415): "use fable without my approval
when appropriate; just explain your reasoning". It replaces the directive of
2026-09-01 (ai-config#2927) that each Fable launch needed the user's yes.

What still goes wrong is a launch that never names Fable. An `Agent` call with
no `model` inherits the conductor's model, so in a Fable session the shortest
call to type runs on Fable, and nothing records a choice or a reason.
Measured on 2026-09-01: 10 `Agent` launches in one session, 8 of them
inherited `claude-fable-5-1` this way (six adversarial reviews, two sidecars),
and the account then hit its usage limit.

## What it decides

For an `Agent` launch (also reported as `Task`, `invoke_subagent`, Codex's
`spawn_agent`, or any other name `scripts/lib/tool_names.py` lists):

  - `model` names Fable (`fable` anywhere in the value, case-insensitive)
    -> DENY, unless the prompt carries
    `Model-fit: fable -- <why>; Alternative: <model> -- <why not>` with real
    reasons. The line is read by `require-model-choice.py`'s own parser, so
    threads and subagents share one format. When that hook cannot be loaded
    the reasons cannot be read, and the launch is denied.
  - `model` is absent and the session's own model is Fable -> DENY: nobody
    chose Fable. A reason in the prompt does not help; pass `model`.
  - `model` names any other tier -> silent.
  - `model` is absent and the session model cannot be read -> silent, with
    an `additionalContext` note saying the check could not run. Failing
    open here is deliberate: a hook that blocks every launch whenever a
    transcript is unreadable would stop work on a guess.

Whether a reason is a good one is a judgment no hook can make; the
adversarial reviewer reads for it. Reasons repeated across subagents are
allowed, since a fan-out gives the same task to several of them.

For a `Workflow` launch in a Fable session: WARN only. Its `agent()` calls
inherit the same way, but they live inside a script this hook cannot
inspect, so it says so and leaves the decision visible rather than blocking
a run that may set `model` on every call.

The session model comes from the transcript the harness names in the
payload (`transcript_path`), read from the tail: the latest `assistant`
record that carries `message.model` decides. No other hook reads that
field; `no-unmeasured-clock-claim.py` reads the same file for its clock
text, and that is the precedent for reading the transcript at all.

Run with `--dry-run '<payload json>'` to see the verdict without acting.
"""
import importlib.util
import json
import os
import sys
from pathlib import Path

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


def reason_problems(inp, model):
    """What is missing from the written reasons for a launch that names Fable."""
    try:
        path = Path(__file__).resolve().parent / "require-model-choice.py"
        spec = importlib.util.spec_from_file_location("require_model_choice", path)
        fit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fit)
    except Exception as exc:  # broken install: say so in the denial
        return [f"the reasons could not be read, because {path.name} did not load ({exc})"]
    # The prompt is `prompt` for Agent and `message` for Codex's spawn_agent.
    fields = fit.parse_model_fit("\n".join(
        inp[k] for k in ("prompt", "message") if isinstance(inp.get(k), str)))
    if fields is None:
        return ["the prompt has no `Model-fit:` line"]
    out = []
    if not fields["model"] or not fields["why"]:
        out.append("the Model-fit line needs `<model> -- <why>`")
    elif not fit.same_model(fields["model"], model):
        out.append(f"the Model-fit line names `{fields['model']}`, not `{model}`")
    if fields.get("fable"):  # optional here, but it must not argue against the pick
        out += fit.check_fable(fields, model)
    return out + fit.check_alternative(fields, model) + fit.reason_problems(fields, {}, "")


def decide(payload):
    """(decision, text): decision in {"deny", "warn", "note", None}."""
    tool = payload.get("tool_name") or ""
    inp = payload.get("tool_input")
    inp = inp if isinstance(inp, dict) else {}
    if is_subagent_tool(tool):
        model = inp.get("model")
        if isinstance(model, str) and model.strip():
            if not is_fable(model):
                return None, ""
            problems = reason_problems(inp, model.strip())
            if not problems:
                return None, ""
            return "deny", (
                "This subagent launch names Fable without explaining why. Fable needs no "
                "approval when it is the best fit, but the reasoning has to be written down "
                "(Ezra, 2026-12-24, ai-config#7415).\n\nPut this line in the prompt, with "
                "reasons about this task:\n\n`Model-fit: fable -- <why it fits this task>; "
                "Alternative: <another model> -- <why it was rejected for this task>`\n\n"
                "Problems:\n- " + "\n- ".join(problems) + "\n\nFor mechanical or bounded "
                "work pass `model: \"sonnet\"` (or `haiku`) instead. "
                "Tell the user too, in your next message. "
            "See shared/workflow/no-fable-subagents.md.")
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
            f"No `model` is set, so this launch inherits the session model `{sess}`: a "
            "Fable launch nobody chose (ai-config#2927).\n\n"
            "Pass `model: \"sonnet\"` (or `haiku`) for mechanical or bounded work. If Fable "
            "is the best fit, no approval is needed: pass `model: \"fable\"` and put "
            "`Model-fit: fable -- <why it fits this task>; Alternative: <another model> -- "
            "<why it was rejected for this task>` in the prompt. "
            "Tell the user too, in your next message. "
            "See shared/workflow/no-fable-subagents.md.")
    if tool == "Workflow":
        sess = session_model(payload)
        if is_fable(sess):
            return "warn", (
                f"no-fable-subagent: this session runs on `{sess}`, so every "
                "`agent()` call in the workflow script that omits `model` will "
                "run on Fable without anyone choosing it (ai-config#2927). Set "
                "`model` on each `agent()` call, and explain each one that "
                "names Fable in a comment beside it.")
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
