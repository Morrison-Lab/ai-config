#!/usr/bin/env python3
"""PreToolUse check, inside a spawned thread: is it running on the model its launch chose?

Ezra, 2026-12-02: "what can ensure you actually choose explicitly and
consciously each time?" and "are you practicing defense in depth?"
(ai-config#6328). `require-model-choice.py` guards the launch, in the
coordinator. This hook is the detection layer, in the thread, and works
without that one: if the launch hook was disabled, stale, or fooled, the
thread still notices that its launch note is missing, incomplete, or names a
model other than the one it is running on, and is told to flag it.

At the first tool call of a session that has an assistant turn, it reads the
transcript once:

  - the opening user records (before the first assistant record): a thread
    spawn carries `reason="spawn"` and the coordinator's note;
  - the model of the latest assistant record, which is the model actually
    serving the thread.

Not a spawned thread -> silent. Otherwise it adds context (never blocks) when:

  - the note has no `Model-fit:` line;
  - the line's model is not the running model;
  - the line names no `Alternative: <model> -- <why>`;
  - the thread runs on Fable and the line's `Fable:` field does not read
    `best fit because <why>` (skipped under `AI_CONFIG_FABLE_ASK_FIRST=1`,
    where the launch hook checks for the user's yes).

It runs once per session (a marker under `AI_CONFIG_THREAD_MODEL_STATE`, else
`~/.cache/ai-config/thread-launch-model/`), so later tool calls cost one stat.
Run with `--dry-run '<payload json>'` to see the output without the marker.
"""
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

SPAWN_MARK = 'reason="spawn"'
HERE = Path(__file__).resolve().parent


def _load_launch_hook():
    spec = importlib.util.spec_from_file_location("require_model_choice", HERE / "require-model-choice.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _payload():
    args = sys.argv[1:]
    dry = "--dry-run" in args
    pos = [a for a in args if not a.startswith("-")]
    raw = pos[0] if dry and pos else sys.stdin.read()
    try:
        p = json.loads(raw)
    except ValueError:
        return {}, dry
    return (p if isinstance(p, dict) else {}), dry


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict))
    return ""


def read_transcript(path):
    """(opening user text, latest assistant model or None)."""
    opening, model, seen_assistant = [], None, False
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, dict):
                    continue
                kind = rec.get("type")
                msg = rec.get("message")
                msg = msg if isinstance(msg, dict) else {}
                if kind == "assistant":
                    seen_assistant = True
                    if isinstance(msg.get("model"), str) and msg["model"]:
                        model = msg["model"]
                elif kind == "user" and not seen_assistant:
                    opening.append(_text(msg.get("content")))
    except OSError:
        return "", None
    return "\n".join(opening), model


def marker_path(session_id):
    base = os.environ.get("AI_CONFIG_THREAD_MODEL_STATE")
    root = Path(base) if base else Path.home() / ".cache" / "ai-config" / "thread-launch-model"
    # A hash, so no session id (absolute, or holding "..") can name a path outside root.
    return root / hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:32]


def problems_for(opening, running, launch):
    fields = launch.parse_model_fit(opening)
    if fields is None:
        return ["the launch note has no `Model-fit:` line, so nothing records why this "
                f"thread runs on `{running}`"]
    out = []
    if not fields["model"]:
        out.append("the `Model-fit:` line names no model")
    elif not launch.same_model(fields["model"], running):
        out.append(f"the launch note chose `{fields['model']}`, but this thread is running "
                   f"on `{running}`")
    alt_model, _, alt_why = fields.get("alternative", "").partition("--")
    if not alt_model.strip() or not alt_why.strip():
        out.append("the launch note names no rejected alternative "
                   "(`Alternative: <model> -- <why>`)")
    on_fable = launch.model_key(running)[0] == "fable" and not launch.ask_first()
    if on_fable and launch.BROKEN_INSTALL:
        out.append(f"this thread runs on Fable and its reason cannot be checked: {launch.BROKEN_INSTALL}")
    elif on_fable and not launch.says_best_fit(fields.get("fable", "")):
        out.append("this thread runs on Fable and the launch note does not say why "
                   "(`Fable: best fit because <why>`)")
    return out


def decide(payload):
    """(checked, context): checked is False until the transcript shows an assistant turn."""
    tpath = payload.get("transcript_path") or ""
    if not tpath:
        return False, None
    opening, running = read_transcript(tpath)
    if running is None:
        return False, None
    if SPAWN_MARK not in opening:
        return True, None
    problems = problems_for(opening, running, _load_launch_hook())
    if not problems:
        return True, None
    return True, ("[hook: check-thread-launch-model] This thread's model choice is not on record "
            "as deliberate (Ezra, 2026-12-02: \"what can ensure you actually choose "
            "explicitly and consciously each time?\"):\n- " + "\n- ".join(problems)
            + "\n\nTell the coordinator in one `message_coordinator` call, naming the "
            "problem, so the launch side is fixed. Then "
            "carry on; if the work needs a different model, say so to the user too. "
            "See skills/select-model/SKILL.md.")


def main():
    payload, dry = _payload()
    session = str(payload.get("session_id") or "")
    if not payload or not session:
        return 0
    marker = marker_path(session)
    if not dry and marker.exists():
        return 0
    checked, context = decide(payload)
    if not checked:
        return 0  # no assistant turn yet: try again on the next call
    if not dry:
        try:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("checked\n", encoding="utf-8")
        except OSError as exc:
            print(f"check-thread-launch-model: no marker ({exc}); will check again", file=sys.stderr)
    if context:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "additionalContext": context}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
