#!/usr/bin/env python3
"""Run every hook listed for one event on this call, from one process (ai-config#2406).

    python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/_run_all.py" PreToolUse

Claude Code starts one process per entry in hooks/hooks.json. A Bash call matched
about 152 of them, and starting Python 152 times took most of the 2.4 s each
command waited. This file is one entry in their place. It reads their list in
hooks/run-all.json, picks the hooks whose matcher fits the call, and runs each
in a copy of this process (`os.fork`), so Python starts once. A forked hook is a
process of its own: its crash, exit or changed global reaches no other.
It goes through hooks/_live.py, as a hook with an entry of its own does.

The answers are joined as Claude Code joins them: any deny denies, then any ask
asks, then an allow allows, and the notes are put together. All refusals are
given at once.

A hook that crashes, or runs past its own `timeout`, decides nothing, as when
the harness starts it, and the answer names it. One that this file stops before
its `timeout`, or never starts, since others took too long, refuses the call.
When this file cannot run the list at all, it refuses the call (exit 2), since
no guard would have seen it.
It ends before the timeout of its own entry in hooks.json (ENTRY_MARGIN_S past
the longest one in the list), because the harness lets a call through when a
hook times out.

Only Linux forks. macOS libraries can crash in a forked copy, and Windows has no
fork, so there each hook is still started on its own, as before.
"""
import os
import sys
import time

START = time.monotonic()
HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(HERE)
LIB = os.path.join(ROOT, "scripts", "lib")
FORKS = sys.platform == "linux" and hasattr(os, "memfd_create")
# Forked hooks that run at the same time. More than the processors, since some wait for
# the network.
AT_ONCE = 32
# The time past the longest hook's timeout that this process allows itself, and
# that its hooks.json entry gives it.
OWN_MARGIN_S, ENTRY_MARGIN_S = 10, 20
PAUSE_S = 0.002
# Entry keys that only Claude Code acts on. A hook with one needs its own entry in hooks.json.
HARNESS_KEYS = {"if", "async", "once"}
# What many hooks import. Each forked copy already has them, which saved about a
# fifth of the processor time of a Bash call (2026-12-30).
COMMON = ("datetime", "hashlib", "importlib.util", "pathlib", "shlex", "subprocess", "tempfile",
          "urllib.parse")


class InHook(Exception):
    """Raised in a forked copy, to unwind to `main`, where it becomes the hook."""


class Running:
    """One forked hook, whose output goes to files in memory.

    Not to pipes, which a background process the hook leaves behind would hold
    open.
    """

    def __init__(self, hook, payload):
        self.hook, self.script = hook, hook["script"]
        self.out, self.err = os.memfd_create("out"), os.memfd_create("err")
        self.ends = time.monotonic() + hook.get("timeout", 60)
        self.pid = os.fork()
        if self.pid == 0:
            try:
                become(self.script, payload, self.out, self.err)
            except BaseException as exc:  # must not reach the parent's cleanup, which ends the other hooks
                os.write(self.err, f"{self.script} could not be started ({exc!r}). Try the call again.".encode())
                os._exit(2)
            raise InHook

    def answer(self, deadline):
        """The hook's answer as a dict, or None while it runs."""
        pid, status = os.waitpid(self.pid, os.WNOHANG)
        if pid:
            self.pid = None
            code = os.waitstatus_to_exitcode(status)
            return read_answer(self.script, code, self.text(self.out), self.text(self.err))
        if time.monotonic() < min(self.ends, deadline):
            return None
        early = time.monotonic() < self.ends
        self.stop()
        if early:
            return cut_short(self.script)
        return {"failed": f"{self.script} was still running after its {self.hook.get('timeout', 60)} s"}

    def stop(self):
        """End the hook and everything it started, unless it has ended."""
        import signal
        if self.pid is None:
            return
        for kill in (os.killpg, os.kill):  # the group exists once the copy has made it
            try:
                kill(self.pid, signal.SIGKILL)
            except ProcessLookupError:
                continue
        os.waitpid(self.pid, 0)
        self.pid = None
        os.close(self.out)
        os.close(self.err)

    @staticmethod
    def text(fd):
        data = os.pread(fd, os.fstat(fd).st_size, 0)
        os.close(fd)
        return data.decode("utf-8", "replace")


def become(script, payload, out, err):
    """Make this forked copy look like a process started for SCRIPT."""
    import io
    import signal
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    os.setpgid(0, 0)
    # The hook may come from a newer copy, with its own versions of these.
    for name, module in list(sys.modules.items()):
        if name != "__main__" and (getattr(module, "__file__", None) or "").startswith(ROOT + os.sep):
            del sys.modules[name]
    sys.path.remove(LIB)
    os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
    os.dup2(out, 1)
    os.dup2(err, 2)
    sys.stdin = io.TextIOWrapper(io.BytesIO(payload), encoding="utf-8", errors="surrogateescape")
    sys.argv = [os.path.join(HERE, "_live.py"), script]


def fork_hooks(hooks, payload, deadline):
    """The answers of HOOKS, in order. In each forked copy, raises InHook instead."""
    import importlib
    import signal
    for name in COMMON:
        importlib.import_module(name)
    told_to_end = []  # only noted by the handler, so that it interrupts no cleanup halfway
    signal.signal(signal.SIGTERM, lambda *_: told_to_end.append(True))
    waiting, running, answers = list(enumerate(hooks))[::-1], {}, {}
    try:
        while waiting or running:
            if told_to_end:
                sys.exit(2)  # `finally` ends the hooks, and the call is refused
            while waiting and len(running) < AT_ONCE:
                place, hook = waiting.pop()
                if time.monotonic() < deadline:
                    running[place] = Running(hook, payload)
                else:
                    answers[place] = cut_short(hook["script"])
            for place, hook in list(running.items()):
                answer = hook.answer(deadline)
                if answer is not None:
                    answers[place] = answer
                    del running[place]
            time.sleep(PAUSE_S)
    except InHook:
        running.clear()
        raise
    finally:
        for hook in running.values():
            hook.stop()
    return [answers[place] for place in sorted(answers)]


def answer_for(event, payload):
    """The joined answer of every hook listed for EVENT on this call."""
    call = json.loads(payload)
    # No nested runs: every refusal is joined here (hooks/_live.py).
    os.environ["AI_CONFIG_JOINING_REFUSALS"] = "1"
    with open(os.path.join(HERE, "run-all.json"), encoding="utf-8") as f:
        groups = json.load(f)["hooks"][event]
    listed = [(group.get("matcher") or "", hook) for group in groups for hook in group["hooks"]]
    for _, hook in listed:
        if HARNESS_KEYS & set(hook):
            raise ValueError(f"{hook['script']} is in run-all.json with a key only Claude Code reads")
    deadline = START + max(hook.get("timeout", 60) for _, hook in listed) + OWN_MARGIN_S
    hooks = [hook for matcher, hook in listed if matcher_matches(call["tool_name"], matcher, event)]
    if not hooks:
        return {}
    if FORKS:
        answers = fork_hooks(hooks, payload, deadline)
    else:
        answers = run_hooks(hooks, ROOT, payload.decode("utf-8", "surrogateescape"), None, deadline)
    return combine(event, answers, allow=True)


def finish_as_hook():
    """Run the hook in this forked copy, then leave without tearing Python down.

    The teardown took more than half of the processor time of a Bash call
    (2026-12-30). Done here, in Python's own order, are the exit code, the
    traceback, the hook's threads, and its exit handlers. A file that a hook
    writes to must be closed by the hook: Python would have flushed it, and
    this does not.
    """
    import atexit
    import threading
    code = 0
    try:
        _live.main()
    except SystemExit as exc:
        code = exc.code
        if code is not None and not isinstance(code, int):
            print(code, file=sys.stderr)
            code = 1
    except BaseException:
        sys.excepthook(*sys.exc_info())
        code = 1
    threading._shutdown()
    atexit._run_exitfuncs()
    for stream in (sys.stdout, sys.stderr):
        if not stream.closed:
            stream.flush()
    os._exit((code or 0) & 0xFF)


def main():
    try:
        answer = answer_for(sys.argv[1], sys.stdin.buffer.read())
    except InHook:
        answer = None
    except Exception as exc:
        print(f"ai-config could not run its checks on this call, so it is refused "
              f"({type(exc).__name__}: {exc}). Try the call once more. If it is refused again, "
              f"the plugin copy at {ROOT} is broken: tell the user, who can update or disable "
              "the ai-config plugin and start a new session.", file=sys.stderr, flush=True)
        os._exit(2)  # sys.exit would wait for the threads of run_hooks
    if answer is None:
        finish_as_hook()
    if answer:
        print(json.dumps(answer))
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)  # on macOS and Windows a thread of run_hooks can still be waiting


if __name__ == "__main__":
    sys.path.insert(0, LIB)
    # Not caught, a failed import would exit 1, which lets the call through.
    try:
        import json

        import _live
        from hook_answers import combine, cut_short, read_answer, run_hooks
        from hook_matcher import matcher_matches
    except Exception as problem:
        print(f"ai-config could not load its hook runner, so this call is refused "
              f"({type(problem).__name__}: {problem}). Tell the user that the plugin copy at "
              f"{ROOT} is broken.", file=sys.stderr)
        sys.exit(2)
    main()
