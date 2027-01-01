#!/usr/bin/env python3
"""Tests for hooks/_run_all.py, which runs the hooks of one event (ai-config#2406, #7843)."""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
from hook_answers import FIELD_CAP, SEVERAL, SEVERAL_AT_STOP, UNDECIDED, UNDECIDED_ELSEWHERE  # noqa: E402
from hook_list import RUNNER  # noqa: E402

LINUX = sys.platform == "linux"
COPIED = ("hooks/_run_all.py", "hooks/_live.py", "scripts/lib/hook_answers.py",
          "scripts/lib/hook_matcher.py")
PLAIN = 'python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/_live.py" '


def says(**inner):
    """The code of a hook that prints this hookSpecificOutput."""
    return f"import json\nprint(json.dumps({{'hookSpecificOutput': {inner!r}}}))\n"


def denies(reason):
    return says(permissionDecision="deny", permissionDecisionReason=reason)


def running(pid):
    """Whether process PID runs a second from now, not counting one that only waits to be reaped."""
    time.sleep(1)
    try:
        return Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


class Fixture(unittest.TestCase):
    """A copy of the runner that starts the hooks a test lists."""

    EVENT = "PreToolUse"

    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        for name in COPIED + ("scripts/lib/session_pause.py", "scripts/lib/hook_log.py"):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.root / name)
        self.env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(self.root), AI_CONFIG_NO_LIVE_COPY="1",
                        GITHUB_ACTIONS="",  # the fixture has no scripts/lib/ci_run.py
                        AI_CONFIG_HOOK_LOG=str(self.root / "log.jsonl"))

    def list(self, *hooks, matcher=None):
        """List HOOKS, as (code, extra entry keys) or code, under names a.py, b.py, ..."""
        entries = []
        for letter, hook in zip("abcdefgh", hooks):
            code, extra = hook if isinstance(hook, tuple) else (hook, {})
            name = f"{letter}.py"
            (self.root / "hooks" / name).write_text(code, encoding="utf-8")
            entries.append({"type": "command", "command": PLAIN + name, "timeout": 20,
                            "script": name, **extra})
        if self.EVENT == "PreToolUse":
            matcher = matcher or "Bash"
        self.write([{"matcher": matcher, "hooks": entries} if matcher else {"hooks": entries}])

    def write(self, groups):
        (self.root / "hooks" / "run-all.json").write_text(
            json.dumps({"hooks": {self.EVENT: groups}}), encoding="utf-8")

    def command(self, source=None):
        return [sys.executable, "-X", "utf8", str(source or self.root / "hooks" / "_run_all.py"),
                self.EVENT]

    def run_all(self, tool="Bash", source=None, open_files=None, **call):
        """(answer, exit code, stderr) of one call, with at most OPEN_FILES open per process."""
        def limit():
            import resource
            resource.setrlimit(resource.RLIMIT_NOFILE, (open_files, open_files))

        payload = json.dumps({"hook_event_name": self.EVENT, "tool_name": tool,
                              "tool_input": {"command": "caf\u00e9"}, **call}, ensure_ascii=False)
        done = subprocess.run(self.command(source), input=payload, capture_output=True,
                              text=True, encoding="utf-8", env=self.env, timeout=90, cwd=self.root,
                              preexec_fn=limit if open_files else None)
        return json.loads(done.stdout or "{}"), done.returncode, done.stderr

    def inner(self, **call):
        return self.run_all(**call)[0].get("hookSpecificOutput", {})

    def in_process(self, change=None):
        """A copy of the runner, with one edit if CHANGE is given, whose path to give as SOURCE."""
        text = (self.root / "hooks" / "_run_all.py").read_text(encoding="utf-8")
        copy = self.root / "hooks" / "_edited.py"
        copy.write_text(text, encoding="utf-8")
        if change:
            self.edit(copy, *change)
        return copy

    def edit(self, path, old, new):
        """Replace OLD, which must be there once, by NEW in the file at PATH."""
        text = path.read_text(encoding="utf-8")
        self.assertEqual(text.count(old), 1, old)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def margin(self, source, seconds):
        self.edit(source, "OWN_MARGIN_S, ENTRY_MARGIN_S = 10, 20", f"OWN_MARGIN_S = {seconds}")

    def without_fork(self, at_once=None):
        """The runner as it works on macOS and Windows, starting AT_ONCE processes at a time."""
        if at_once:
            self.edit(self.root / "scripts" / "lib" / "hook_answers.py", "PROCESSES_AT_ONCE = 16",
                      f"PROCESSES_AT_ONCE = {at_once}")
        return self.in_process(('FORKS = sys.platform == "linux" and hasattr(os, "memfd_create")',
                                "FORKS = False"))


class Runner(Fixture):
    def test_silent_hooks_give_no_answer(self):
        self.list("", "import sys\nsys.exit(0)\n")
        self.assertEqual(self.run_all()[:2], ({}, 0))

    def test_only_hooks_whose_matcher_fits_run(self):
        self.list(denies("no"), matcher="^Bash$|mcp__github__.*")
        for tool, decision in (("Bash", "deny"), ("mcp__github__x", "deny"), ("BashOutput", None),
                               ("Read", None)):
            self.assertEqual(self.inner(tool=tool).get("permissionDecision"), decision, tool)
        entry = {"command": PLAIN + "a.py", "script": "a.py", "timeout": 20}
        self.write([{"hooks": [entry]}])
        self.assertEqual(self.inner(tool="Read")["permissionDecision"], "deny")

    def test_every_refusal_and_note_is_given_and_deny_beats_ask_and_allow(self):
        self.list(says(permissionDecision="allow", permissionDecisionReason="fine"),
                  says(additionalContext="a note"), denies("first"),
                  says(permissionDecision="ask", permissionDecisionReason="sure?"),
                  "import sys\nprint('second', file=sys.stderr)\nsys.exit(2)\n")
        inner = self.inner()
        self.assertEqual(inner["permissionDecision"], "deny")
        self.assertEqual(inner["permissionDecisionReason"], f"first\n\n{SEVERAL}\n\nsecond")
        self.assertEqual(inner["additionalContext"], "a note")

    def test_each_call_is_counted(self):
        """Started in either way (ai-config#5307)."""
        self.list(denies("no"), "import time\ntime.sleep(0.2)\n", says(additionalContext="a note"))
        for source in (None, self.without_fork()):
            self.run_all(source=source)
            *_, line = (self.root / "log.jsonl").read_text(encoding="utf-8").splitlines()
            line = json.loads(line)
            self.assertEqual(line["said"], {"a.py": "deny", "c.py": "note"})
            self.assertEqual(set(line["slow"]), {"a.py", "b.py", "c.py"})
            self.assertGreaterEqual(line["slow"]["b.py"], 200)
            self.assertGreaterEqual(line["ms"], line["slow"]["b.py"])

    def test_a_count_that_cannot_be_kept_changes_no_answer(self):
        self.list(denies("no"))
        self.env["AI_CONFIG_HOOK_LOG"] = str(self.root)
        answer, code, stderr = self.run_all()
        self.assertEqual((answer["hookSpecificOutput"]["permissionDecision"], code), ("deny", 0))
        self.assertIn("could not count this call", stderr)

    def test_an_allow_and_an_ask_reach_the_harness(self):
        allow = says(permissionDecision="allow", permissionDecisionReason="fine")
        self.list(allow, "")
        self.assertEqual(self.inner()["permissionDecision"], "allow")
        self.list(allow, says(permissionDecision="ask", permissionDecisionReason="sure?"))
        self.assertEqual(self.inner()["permissionDecision"], "ask")

    def test_a_hook_runs_as_if_started_directly(self):
        self.list("import json, os, sys\nfrom sibling import NAME\nseen = [NAME, __name__, "
                  "os.path.basename(__file__), sys.argv[1:], json.load(sys.stdin)['tool_input'], "
                  "os.read(0, 9).decode(), 'hook_matcher' in sys.modules, "
                  "any(p.endswith('lib') and 'scripts' in p for p in sys.path), "
                  "os.path.samefile(os.environ['CLAUDE_PLUGIN_ROOT'], os.getcwd())]\n"
                  "print(json.dumps({'hookSpecificOutput': {'additionalContext': json.dumps(seen)}}))\n")
        (self.root / "hooks" / "sibling.py").write_text("NAME = 'beside'\n", encoding="utf-8")
        self.assertEqual(json.loads(self.inner()["additionalContext"]),
                         ["beside", "__main__", "a.py", [], {"command": "caf\u00e9"}, "", False, False, True])

    def test_one_hook_cannot_reach_another(self):
        change = "import json, os, re\nos.environ['LEFT'] = '1'\nre.compile = json.loads = None\n"
        look = ("import json, os, re\nprint(json.dumps({'hookSpecificOutput': {'additionalContext': "
                "repr((os.environ.get('LEFT'), re.compile is None))}}))\n")
        self.list(change, look, change)
        self.assertEqual(self.inner()["additionalContext"], "(None, False)")

    def test_a_crash_decides_nothing_and_is_named(self):
        crashes = {"raise ValueError('odd')\n": "a.py exited 1: ValueError: odd",
                   "import sys\nsys.exit('why')\n": "a.py exited 1: why",
                   "import sys\nsys.exit(3)\n": "a.py exited 3: no message",
                   "print('{')\n": "a.py printed invalid JSON"}
        if LINUX:
            crashes["import os, signal\nos.kill(os.getpid(), signal.SIGSEGV)\n"] = "a.py exited -11"
        for code, said in crashes.items():
            self.list(code, denies("still"))
            answer, status, _ = self.run_all()
            inner = answer["hookSpecificOutput"]
            self.assertEqual((status, inner["permissionDecision"]), (0, "deny"), code)
            for text in (inner["additionalContext"], answer["systemMessage"]):
                self.assertIn(UNDECIDED, text)
                self.assertIn(said, text)

    def test_threads_and_exit_handlers_finish(self):
        self.list("import atexit, json, threading, time\n"
                  "threading.Thread(target=lambda: (time.sleep(.2), print('{\"hookSpecificOutput\": ', end=''))).start()\n"
                  "atexit.register(lambda: print('{\"additionalContext\": \"late\"}}'))\n")
        self.assertEqual(self.inner(), {"hookEventName": "PreToolUse", "additionalContext": "late"})

    def test_a_hung_hook_ends_at_its_own_timeout_with_what_it_started(self):
        mark = self.root / "alive"
        hang = ("import subprocess, sys\nsubprocess.run([sys.executable, '-c', "
                f"\"import time; time.sleep(5); open({str(mark)!r}, 'w')\"])\n")
        self.list((hang, {"timeout": 1}), denies("still"))
        began = time.monotonic()
        inner = self.inner()
        self.assertLess(time.monotonic() - began, 4.5)
        self.assertEqual(inner["permissionDecision"], "deny")
        self.assertIn("a.py", inner["additionalContext"])
        if LINUX:
            time.sleep(max(0, began + 6.5 - time.monotonic()))
            self.assertFalse(mark.exists())

    @unittest.skipUnless(LINUX, "elsewhere the output pipe stays open until the timeout, as with one entry each")
    def test_a_process_left_behind_does_not_hold_up_the_answer(self):
        self.list("import subprocess, sys\nsubprocess.Popen([sys.executable, '-c', 'import time; time.sleep(8)'])\n")
        began = time.monotonic()
        self.assertEqual(self.run_all()[0], {})
        self.assertLess(time.monotonic() - began, 6)

    def test_the_whole_run_ends_before_its_entry_times_out(self):
        self.list(("import time\ntime.sleep(30)\n", {"timeout": 20}), denies("still"))
        source = self.in_process()
        self.margin(source, -18)
        began = time.monotonic()
        inner = self.inner(source=source)
        self.assertLess(time.monotonic() - began, 10)
        self.assertEqual(inner["permissionDecision"], "deny")
        self.assertIn("still", inner["permissionDecisionReason"])
        self.assertIn("a.py", inner["permissionDecisionReason"])

    @unittest.skipUnless(LINUX, "only forked hooks wait for a place")
    def test_a_hook_that_got_no_time_refuses_the_call(self):
        hang = ("import time\ntime.sleep(30)\n", {"timeout": 2})
        self.list(hang, hang, ("", {"timeout": 2}))
        source = self.in_process(("AT_ONCE = 32", "AT_ONCE = 1"))
        self.margin(source, 1)
        # A copy forked for c.py would leave this file.
        self.edit(source, "        self.pid = os.fork()\n",
                  "        open(self.script + '.forked', 'w').close()\n        self.pid = os.fork()\n")
        inner = self.inner(source=source)
        self.assertEqual([path.name for path in sorted(self.root.glob("*.forked"))], ["a.py.forked", "b.py.forked"])
        self.assertEqual(inner["permissionDecision"], "deny")
        self.assertIn("b.py did not get its full time", inner["permissionDecisionReason"])
        self.assertIn("c.py did not get its full time", inner["permissionDecisionReason"])
        self.assertIn("a.py was still running after its 2 s", inner["additionalContext"])

    def test_a_refusal_with_its_output_closed_still_refuses(self):
        self.list("import sys\nprint('no', file=sys.stderr)\nsys.stdout.close()\nsys.exit(2)\n")
        self.assertEqual(self.inner()["permissionDecisionReason"], "no")

    def test_more_hooks_than_run_at_once_all_answer_in_order(self):
        self.list(*[says(additionalContext=f"note {n}") for n in range(8)])
        source = self.in_process(("AT_ONCE = 32", "AT_ONCE = 3"))
        self.assertEqual(self.inner(source=source)["additionalContext"],
                         "\n\n".join(f"note {n}" for n in range(8)))

    def test_without_fork_the_answers_are_the_same(self):
        self.list(denies("first"), says(additionalContext="a note"), denies("second"),
                  "raise ValueError('odd')\n", ("import time\ntime.sleep(9)\n", {"timeout": 1}))
        inner = self.inner(source=self.without_fork())
        self.assertEqual(inner["permissionDecisionReason"], f"first\n\n{SEVERAL}\n\nsecond")
        for text in ("a note", "d.py exited 1: ValueError: odd", "e.py did not finish"):
            self.assertIn(text, inner["additionalContext"])

    def test_a_list_that_cannot_be_run_refuses_the_call(self):
        self.list("")
        good = (self.root / "hooks" / "run-all.json").read_text(encoding="utf-8")
        for bad in ("{", "{}", '{"hooks": {}}', good.replace('"script"', '"scrpt"')):
            (self.root / "hooks" / "run-all.json").write_text(bad, encoding="utf-8")
            answer, code, said = self.run_all()
            self.assertEqual((answer, code), ({}, 2), bad)
            self.assertIn("refused", said)
        (self.root / "hooks" / "run-all.json").write_text(good, encoding="utf-8")
        self.assertEqual(self.run_all()[:2], ({}, 0))
        for name in COPIED[1:]:
            (self.root / name).rename(self.root / "away")
            _, code, said = self.run_all()
            self.assertEqual(code, 2, name)
            self.assertIn("refused", said)
            (self.root / "away").rename(self.root / name)

    def test_an_entry_with_a_condition_only_the_harness_reads_refuses_the_call(self):
        for key, value in (("if", "Bash(git commit *)"), ("async", True), ("once", True)):
            self.list("", ("", {key: value}))
            _, code, said = self.run_all()
            self.assertEqual(code, 2, key)
            self.assertIn("b.py", said)

    @unittest.skipUnless(LINUX, "sets a limit that Windows does not have")
    def test_many_hooks_without_fork_stay_under_the_open_file_limit(self):
        self.list("import time; time.sleep(1); " + says(additionalContext="a note"))
        entry = {"command": PLAIN + "a.py", "script": "a.py", "timeout": 60}
        self.write([{"hooks": [entry] * 70}])
        self.assertEqual(self.inner(source=self.without_fork(), open_files=160),
                         {"hookEventName": "PreToolUse", "additionalContext": "a note"})

    @unittest.skipUnless(LINUX, "sets a limit that Windows does not have")
    def test_many_timed_out_hooks_without_fork_stay_under_the_open_file_limit(self):
        self.list("import time; time.sleep(30)")
        entry = {"command": PLAIN + "a.py", "script": "a.py", "timeout": 1}
        self.write([{"hooks": [entry] * 110}])
        inner = self.inner(source=self.without_fork(), open_files=160)
        self.assertNotIn("permissionDecision", inner)
        self.assertIn("a.py did not finish in its 1 s", inner["additionalContext"])

    @unittest.skipUnless(LINUX, "sets a limit that Windows does not have")
    def test_without_fork_a_hook_that_cannot_start_refuses_the_call(self):
        self.list("import time; time.sleep(1); ")
        entry = {"command": PLAIN + "a.py", "script": "a.py", "timeout": 60}
        self.write([{"hooks": [entry] * 70}])
        inner = self.inner(source=self.without_fork(at_once=70), open_files=100)
        self.assertEqual(inner["permissionDecision"], "deny")
        self.assertIn("a.py could not be started", inner["permissionDecisionReason"])

    def test_without_fork_a_hook_that_got_no_time_refuses_the_call(self):
        mark = self.root / "alive"
        self.list(("import time\ntime.sleep(30)\n", {"timeout": 6}),
                  (f"import time\ntime.sleep(3)\nopen({str(mark)!r}, 'w')\n", {"timeout": 6}),
                  ("", {"timeout": 6}))
        source = self.without_fork(at_once=1)
        self.margin(source, 2)
        inner = self.inner(source=source)
        time.sleep(2)
        self.assertFalse(mark.exists(), "b.py still ran after the answer")
        self.assertEqual(inner["permissionDecision"], "deny")
        self.assertIn("b.py did not get its full time", inner["permissionDecisionReason"])
        self.assertIn("c.py did not get its full time", inner["permissionDecisionReason"])
        self.assertIn("a.py did not finish", inner["additionalContext"])

    @unittest.skipUnless(LINUX, "only Linux forks")
    def test_a_fork_that_fails_refuses_the_call(self):
        self.list("", "")
        source = self.in_process(("        self.pid = os.fork()\n",
                                  "        raise BlockingIOError('no more processes')\n"))
        _, code, said = self.run_all(source=source)
        self.assertEqual(code, 2)
        self.assertIn("no more processes", said)

    @unittest.skipUnless(LINUX, "only Linux forks")
    def test_a_forked_copy_that_cannot_become_its_hook_ends_no_other(self):
        self.list("import time\ntime.sleep(1)\n" + denies("still"), "")
        source = self.in_process(("    os.setpgid(0, 0)\n",
                                  "    os.setpgid(0, 0)\n    if hook['script'] == 'b.py':\n        raise OSError('odd')\n"))
        reason = self.inner(source=source)["permissionDecisionReason"]
        self.assertIn("still", reason)
        self.assertIn("b.py could not be started (OSError('odd'))", reason)

    @unittest.skipUnless(LINUX, "only Linux forks")
    def test_a_failure_while_reading_an_answer_ends_the_other_hooks(self):
        note = self.root / "pid"
        self.list("import time\ntime.sleep(2)\nprint('odd')\n",
                  f"import os, time\nopen({str(note)!r}, 'w').write(str(os.getpid()))\ntime.sleep(15)\n")
        self.edit(self.root / "scripts" / "lib" / "hook_answers.py", "    if not stdout.strip():\n",
                  "    if 'odd' in stdout:\n        raise BrokenPipeError('gone')\n    if not stdout.strip():\n")
        _, code, said = self.run_all()
        self.assertEqual(code, 2)
        self.assertIn("BrokenPipeError: gone", said)
        self.assertFalse(running(int(note.read_text(encoding="utf-8"))))

    def test_without_fork_a_failure_after_the_start_refuses_at_once(self):
        self.list("import time\ntime.sleep(15)\n")
        self.edit(self.root / "scripts" / "lib" / "hook_answers.py", "        done, _ = ",
                  "        time.sleep(1)\n        raise RuntimeError('odd')\n        done, _ = ")
        began = time.monotonic()
        _, code, said = self.run_all(source=self.without_fork())
        self.assertLess(time.monotonic() - began, 10)
        self.assertEqual(code, 2)
        self.assertIn("odd", said)

    @unittest.skipUnless(LINUX, "sends a signal that Windows does not have")
    def test_ending_the_runner_ends_its_hooks(self):
        for source in (None, self.without_fork()):
            with self.subTest(source=source):
                self.check_ending(source)

    def check_ending(self, source):
        note = self.root / "pid"
        note.unlink(missing_ok=True)
        self.list(f"import os, time\nopen({str(note)!r}, 'w').write(str(os.getpid()))\ntime.sleep(15)\n")
        runner = subprocess.Popen(self.command(source), stdin=subprocess.PIPE, env=self.env, cwd=self.root)
        runner.stdin.write(b'{"tool_name": "Bash"}')
        runner.stdin.close()
        until = time.monotonic() + 10
        while time.monotonic() < until and not (note.is_file() and note.read_text(encoding="utf-8")):
            time.sleep(0.05)
        runner.send_signal(signal.SIGTERM)
        self.assertEqual(runner.wait(timeout=10), 2)
        self.assertFalse(running(int(note.read_text(encoding="utf-8"))))

    def test_long_notes_stay_under_the_harness_cap(self):
        self.list(says(additionalContext="a" * 9000), says(additionalContext="short"),
                  says(additionalContext="c" * 9000))
        text = self.inner()["additionalContext"]
        self.assertLess(len(text), FIELD_CAP)
        self.assertGreater(len(text), FIELD_CAP - 500)
        self.assertIn("\n\nshort\n\n", text)
        self.assertEqual(text.count("[cut here]"), 2)


def blocks(reason):
    return f"import json\nprint(json.dumps({{'decision': 'block', 'reason': {reason!r}}}))\n"


class AtStop(Fixture):
    """A stop goes ahead when a hook could not judge it."""

    EVENT = "Stop"

    def run_all(self, **call):
        """As the parent's, for a payload with no tool in it."""
        payload = json.dumps({"hook_event_name": self.EVENT})
        done = subprocess.run(self.command(call.get("source")), input=payload, capture_output=True, text=True,
                              encoding="utf-8", env=self.env, timeout=90, cwd=self.root)
        return json.loads(done.stdout or "{}"), done.returncode, done.stderr

    def sources(self):
        return (None, self.without_fork())

    def test_every_block_is_given_in_the_form_a_stop_takes(self):
        self.list(blocks("first"), "", "import sys\nprint('second', file=sys.stderr)\nsys.exit(2)\n",
                  "print('{\"systemMessage\": \"for the user\"}')\n", says(additionalContext="a note"))
        for source in self.sources():
            answer, code, _ = self.run_all(source=source)
            self.assertEqual(code, 0)
            self.assertEqual(answer, {
                "decision": "block", "reason": f"first\n\n{SEVERAL_AT_STOP}\n\nsecond",
                "systemMessage": "for the user",
                "hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": "a note"}})

    def test_a_variable_that_an_entry_sets_reaches_only_its_hook(self):
        look = "import os\n" + says(additionalContext="VALUE").replace("'VALUE'", "'{} ' + os.environ.get('AI_X', 'none')")
        self.list((look.replace("{}", "a"), {"command": "AI_X=1 " + PLAIN + "a.py"}), look.replace("{}", "b"))
        for source in self.sources():
            self.assertEqual(self.inner(source=source)["additionalContext"], "a 1\n\nb none")

    def test_a_crash_or_hang_is_told_to_the_user_only(self):
        """A note for the model would keep the turn going, at every stop."""
        self.list("raise ValueError('odd')\n", ("import time\ntime.sleep(9)\n", {"timeout": 1}))
        for source in self.sources():
            answer, code, _ = self.run_all(source=source)
            self.assertEqual((list(answer), code), (["systemMessage"], 0))
            for text in (UNDECIDED_ELSEWHERE, "a.py exited 1: ValueError: odd", "b.py"):
                self.assertIn(text, answer["systemMessage"])

    def test_a_hook_that_got_no_time_does_not_block(self):
        self.list(("import time\ntime.sleep(30)\n", {"timeout": 20}), blocks("still"))
        for make in (self.in_process, self.without_fork):
            source = make()
            self.margin(source, -18)
            answer = self.run_all(source=source)[0]
            self.assertEqual(answer["reason"], "still")
            self.assertIn("a.py did not get its full time", answer["systemMessage"])

    @unittest.skipUnless(LINUX, "only Linux forks")
    def test_a_forked_copy_that_cannot_become_its_hook_does_not_block(self):
        self.list("")
        answer = self.run_all(source=self.in_process(("    os.setpgid(0, 0)\n", "    raise OSError('odd')\n")))[0]
        self.assertEqual(list(answer), ["systemMessage"])
        self.assertIn("a.py could not be started (OSError('odd'))", answer["systemMessage"])

    def test_a_list_that_cannot_be_run_lets_the_event_through(self):
        self.list("")
        listed = self.root / "hooks" / "run-all.json"
        good = listed.read_text(encoding="utf-8")
        listed.write_text("{", encoding="utf-8")
        answer, code, said = self.run_all()
        self.assertEqual((answer, code), ({}, 1))
        self.assertIn(f"{self.EVENT} went ahead without", said)
        listed.write_text(good, encoding="utf-8")
        for name in COPIED[1:]:
            (self.root / name).rename(self.root / "away")
            _, code, said = self.run_all()
            self.assertEqual(code, 1, name)
            self.assertIn(f"{self.EVENT} went ahead without", said)
            (self.root / "away").rename(self.root / name)

    @unittest.skipUnless(LINUX, "sends a signal that Windows does not have")
    def test_ending_the_runner_does_not_block(self):
        for source in self.sources():
            note = self.root / "pid"
            note.unlink(missing_ok=True)
            self.list(f"import time\nopen({str(note)!r}, 'w').close()\ntime.sleep(15)\n")
            runner = subprocess.Popen(self.command(source), stdin=subprocess.PIPE, env=self.env, cwd=self.root)
            runner.stdin.write(b"{}")
            runner.stdin.close()
            until = time.monotonic() + 10
            while time.monotonic() < until and not note.exists():
                time.sleep(0.05)
            runner.send_signal(signal.SIGTERM)
            self.assertEqual(runner.wait(timeout=10), 1)


class AtPrompt(AtStop):
    """A prompt reaches the model, with what the hooks print."""

    EVENT = "UserPromptSubmit"

    def test_every_block_is_given_in_the_form_a_stop_takes(self):
        self.list("print('plain text')\n", says(additionalContext="a note"), blocks("first"))
        for source in self.sources():
            self.assertEqual(self.run_all(source=source)[0], {
                "decision": "block", "reason": "first",
                "hookSpecificOutput": {"hookEventName": self.EVENT, "additionalContext": "plain text\n\na note"}})


class ThisRepository(unittest.TestCase):
    """The two files that say what starts here."""

    def setUp(self):
        self.loaded, self.together = (
            json.loads((ROOT / "hooks" / name).read_text(encoding="utf-8"))["hooks"]
            for name in ("hooks.json", "run-all.json"))

    def hooks(self, groups):
        return [hook for group in groups for hook in group["hooks"]]

    def test_the_runner_has_one_entry_that_outlasts_the_hooks_it_starts(self):
        margin = re.search(r"^OWN_MARGIN_S, ENTRY_MARGIN_S = 10, (\d+)$",
                           (ROOT / "hooks" / RUNNER).read_text(encoding="utf-8"), re.MULTILINE)
        self.assertEqual(set(self.together), {"PreToolUse", "UserPromptSubmit", "Stop"})
        for event, groups in self.together.items():
            with self.subTest(event):
                entry = {"hooks": [hook for hook in self.hooks(self.loaded[event]) if hook["script"] == RUNNER]}
                self.assertIn(entry, self.loaded[event])  # with no matcher
                self.assertEqual(len(entry["hooks"]), 1)
                self.assertEqual(entry["hooks"][0]["command"],
                                 f'python3 -X utf8 "${{CLAUDE_PLUGIN_ROOT}}/hooks/{RUNNER}" {event}')
                longest = max(hook["timeout"] for hook in self.hooks(groups))
                self.assertGreaterEqual(entry["hooks"][0]["timeout"], longest + int(margin[1]))

    def test_the_runner_can_start_every_hook_it_lists(self):
        """It starts a script by name, so it would drop anything else an entry asks for."""
        for hook in (hook for groups in self.together.values() for hook in self.hooks(groups)):
            self.assertRegex(hook["command"], r"^([A-Z_]+=\w+ )*" + re.escape(PLAIN + hook["script"]) + "$")
            self.assertEqual({"if", "async", "once"} & set(hook), set(), hook["script"])
            self.assertTrue((ROOT / "hooks" / hook["script"]).is_file(), hook["script"])

    def test_only_an_event_with_tools_has_matchers(self):
        """Claude Code ignores a matcher on the others, and the runner would not."""
        for event in set(self.together) - {"PreToolUse"}:
            self.assertEqual([group for group in self.together[event] if "matcher" in group], [], event)

    def test_a_hook_with_a_process_of_its_own_needs_it(self):
        for event in self.together:
            for hook in self.hooks(self.loaded[event]):
                self.assertTrue(hook["script"] == RUNNER or "if" in hook or hook["script"].endswith(".sh"),
                                f"{hook['script']}: list it in hooks/run-all.json (ai-config#2406)")

    def test_a_matcher_for_one_name_of_the_agent_tool_has_the_other(self):
        """Claude Code takes `Task` and `Agent` for one tool; hook_matcher does not."""
        for group in self.together["PreToolUse"]:
            names = set((group.get("matcher") or "").split("|"))
            self.assertIn(len(names & {"Agent", "Task"}), (0, 2), group.get("matcher"))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
