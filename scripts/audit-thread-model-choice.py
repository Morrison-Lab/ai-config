#!/usr/bin/env python3
"""Audit the thread starts in Claude Code transcripts for a deliberate model choice.

The review layer of ai-config#6328 (Ezra, 2026-12-02: "what can ensure you
actually choose explicitly and consciously each time?" and "are you practicing
defense in depth?"). `hooks/require-model-choice.py` refuses a bad launch as it
happens; this reads launches after the fact, so a launch that got past a
disabled, stale or edited hook still shows up.

For every `mcp__hearthbot__start_thread` and `create_session` call in the
given transcripts it reports:

  - the hook's own launch problems (no `model`, no matching `Model-fit:` line,
    no `Alternative:`, no `Default-fit:` for a default pick, no `Fable:`);
  - any reason that two or more launches share word for word.

It prints one line per launch examined and a summary, and exits 1 when any
launch has a problem, 0 when all are clean, and 2 when it examined no launch
(an audit that read nothing has not passed).

Usage:
  python3 scripts/audit-thread-model-choice.py [TRANSCRIPT.jsonl ...]

With no arguments it reads every `~/.claude/projects/*/*.jsonl`.
"""
import glob
import importlib.util
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "hooks" / "require-model-choice.py"


def load_hook():
    spec = importlib.util.spec_from_file_location("require_model_choice", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def launches(path, hook):
    """Yield (tool name, tool input) for each thread or session start in one transcript."""
    try:
        fh = open(path, encoding="utf-8")
    except OSError as exc:
        print(f"SKIP {path}: {exc}", file=sys.stderr)
        return
    with fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            msg = rec.get("message")
            content = msg.get("content") if isinstance(msg, dict) else None
            if rec.get("type") != "assistant" or not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict) or block.get("type") != "tool_use":
                    continue
                name = block.get("name") or ""
                if name.endswith(hook.THREAD_SUFFIX) or name.endswith(hook.SESSION_SUFFIX):
                    yield name, block.get("input") if isinstance(block.get("input"), dict) else {}


def audit(paths):
    """(report lines, number examined, number with problems)."""
    hook = load_hook()
    found = []
    seen = set()
    for path in paths:
        for name, inp in launches(path, hook):
            # An identical retry of a refused or failed call is one launch, as in the hook.
            key = json.dumps([name, inp], sort_keys=True)
            if key not in seen:
                seen.add(key)
                found.append((path, name, inp))
    by_reason = defaultdict(list)
    results = []
    for i, (path, name, inp) in enumerate(found):
        text = "\n".join(hook._strings(inp))
        problems = hook.check_launch(inp, text, need_model=name.endswith(hook.THREAD_SUFFIX), record=False)
        fields = hook.parse_model_fit(text) or {}
        for reason in hook.launch_reasons(fields):
            if reason.strip():
                by_reason[hook._norm(reason)].append(i)
        results.append([path, inp.get("model") or "(none)", problems])
    for reason, idx in by_reason.items():
        if len(set(idx)) > 1:
            for i in set(idx):
                results[i][2] = results[i][2] + [f"reason shared with {len(set(idx)) - 1} other launch(es): `{reason}`"]
    lines = []
    bad = 0
    for path, model, problems in results:
        bad += bool(problems)
        status = "PROBLEM" if problems else "OK"
        lines.append(f"{status} {os.path.basename(path)} model={model}" + "".join(f"\n  - {p}" for p in problems))
    return lines, len(results), bad


def main(argv):
    paths = argv or sorted(glob.glob(os.path.expanduser("~/.claude/projects/*/*.jsonl")))
    # The hook's history file must not be read: an audit judges each launch on its own text.
    os.environ["AI_CONFIG_MODEL_FIT_HISTORY"] = os.devnull
    lines, examined, bad = audit(paths)
    for line in lines:
        print(line)
    print(f"examined {examined} thread/session start(s) in {len(paths)} transcript(s); {bad} with problems")
    if examined == 0:
        return 2
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
