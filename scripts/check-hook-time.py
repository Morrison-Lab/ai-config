#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Fail when the hooks of hooks/run-all.json use too much processor time (ai-config#5307).

Every tool call and every end of a turn waits for its hooks. This check runs
hooks/_run_all.py on a plain call of each kind in BUDGETS, and measures the
processor time of the runner and every hook it starts.

The unit is one start of a bare Python, measured in the same run and with as many
at once as the runner starts hooks, so that a slow or busy machine changes both
numbers and hardly the result. Two starts that share one processor core can each
use more processor time than one alone. On 2026-12-31, with Python 3.12 in a
cloud container, a Bash call used 205 to 214 starts and the end of a turn 86 to
95. Each budget is about 1.6 times that.

Not counted: time that a hook only waits (such as for the network), a process
that a hook leaves running, the hooks that hooks/hooks.json starts on their own,
and what a hook spends on a long transcript, since the Stop call has none.

- Do: when this fails, look at the slowest hooks that it names. Import less when
  a hook loads, leave early on a call that the hook does not judge, or retire a
  hook (scripts/report-hook-activity.py shows what each one does).
- Don't: raise a budget to make room for a slow hook.

Only Linux runs the hooks from one process, so elsewhere this check skips.

Exit 0 within budget, 1 over budget, 2 when the runner fails or a hook fails on
the last run, since a broken hook is quick.
"""
import json
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# AT_ONCE is the same number as in hooks/_run_all.py.
RUNS, AT_ONCE = 5, 32
# (event, the rest of the call, the most starts of a bare Python it may cost)
BUDGETS = (
    ("PreToolUse", {"tool_name": "Bash", "tool_input": {"command": "ls"}}, 350),
    ("Stop", {"last_assistant_message": "done"}, 150),
)


def processor_time(run):
    """The seconds of processor time used by the programs that RUN starts and waits for."""
    import resource  # Windows has no such module, and the check skips there.
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    run()
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    return after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime


def run_hooks(argv, text, env):
    done = subprocess.run(argv, input=text, capture_output=True, text=True, encoding="utf-8",
                          env=env, cwd=env["HOME"], check=False)
    if done.returncode:
        print(f"{' '.join(argv)} exited {done.returncode}: {done.stderr.strip()}", file=sys.stderr)
        sys.exit(2)


def start_bare_pythons(env):
    bare = [sys.executable, "-c", "pass"]
    started = [subprocess.Popen(bare, env=env, cwd=env["HOME"]) for _ in range(AT_ONCE)]
    if any([program.wait() for program in started]):
        sys.exit(2)


def cost(root, event, call, env):
    """(starts of a bare Python that the hooks of this call cost, its slowest hooks)."""
    text = json.dumps({"hook_event_name": event, "session_id": "hook-time", "cwd": env["HOME"], **call})
    runner = [sys.executable, "-X", "utf8", str(root / "hooks" / "_run_all.py"), event]
    used = statistics.median(processor_time(lambda: run_hooks(runner, text, env)) for _ in range(RUNS))
    bare = statistics.median(processor_time(lambda: start_bare_pythons(env)) for _ in range(RUNS)) / AT_ONCE
    # Only the last run is judged: read-agents-md-first.py refuses the first call of a session by design.
    last = json.loads(Path(env["AI_CONFIG_HOOK_LOG"]).read_text(encoding="utf-8").splitlines()[-1])
    broken = {script: did for script, did in last["said"].items() if did in ("failed", "not run", "deny")}
    if broken:
        print(f"{event}: hooks failed or refused a harmless call, so their time says nothing: {broken}", file=sys.stderr)
        sys.exit(2)
    return used / bare, last["slow"]


def main(root=ROOT, budgets=BUDGETS):
    if sys.platform != "linux":
        print("check-hook-time: skipped, since only Linux runs the hooks from one process")
        return 0
    over = 0
    with tempfile.TemporaryDirectory() as home:
        env = {**os.environ, "HOME": home, "CLAUDE_PLUGIN_ROOT": str(root), "AI_CONFIG_NO_LIVE_COPY": "1",
               "AI_CONFIG_HOOK_LOG": f"{home}/hook-log.jsonl", "AI_CONFIG_LEDGER_DIR": f"{home}/ledger"}
        for event, call, budget in budgets:
            starts, slow = cost(root, event, call, env)
            verdict = f"{event}: {starts:.0f} of {budget} starts of a bare Python"
            if starts <= budget:
                print(f"OK {verdict}")
                continue
            over = 1
            named = ", ".join(f"{script} {ms} ms" for script, ms in slow.items())
            print(f"::error::The hooks use too much processor time. {verdict}. Slowest: {named}. "
                  "See scripts/check-hook-time.py for what to do.")
    return over


if __name__ == "__main__":
    sys.exit(main())
