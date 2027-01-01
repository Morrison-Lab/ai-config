#!/usr/bin/env python3
"""Tests for scripts/lib/hook_log.py and scripts/report-hook-activity.py (ai-config#5307)."""
import datetime
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
import hook_log  # noqa: E402
from hook_answers import cut_short  # noqa: E402

SCRIPT = ROOT / "scripts" / "report-hook-activity.py"
spec = importlib.util.spec_from_file_location("report_hook_activity", SCRIPT)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)

DENY = {"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": "secret reason"}}


def bash(command):
    return {"tool_name": "Bash", "tool_input": {"command": command}}


class Log(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "new" / "log.jsonl"
        patch = mock.patch.dict(os.environ, AI_CONFIG_HOOK_LOG=str(self.path))
        patch.start()
        self.addCleanup(patch.stop)

    def add(self, call, *answers, ms=12.4):
        hook_log.add("PreToolUse", call, [{"script": f"{letter}.py"} for letter in "abcdefgh"], answers, ms)

    def lines(self):
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()]

    def test_each_kind_of_answer(self):
        for answer, kind in (
                (DENY, "deny"), ({"decision": "block", "reason": "no"}, "deny"),
                ({"hookSpecificOutput": {"permissionDecision": "ask"}}, "ask"),
                ({"hookSpecificOutput": {"permissionDecision": "allow"}}, "allow"),
                (cut_short("a.py"), "not run"), (cut_short("a.py", "Stop"), "not run"),
                ({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}, ""),
                ({"decision": "anything else"}, ""), ({"continue": False}, "note"),
                ({"hookSpecificOutput": {"updatedInput": {"command": "ls"}}}, "note"),
                ({"failed": "crashed"}, "failed"), ({"systemMessage": "look"}, "note"),
                ({"hookSpecificOutput": {"additionalContext": "look"}}, "note"),
                ({}, ""), ({"took_ms": 3}, "")):
            self.assertEqual(hook_log.kind(answer), kind, answer)

    def test_a_line_names_who_spoke_and_who_was_slow(self):
        self.add(bash("ls"), *({"took_ms": ms} for ms in (1, 9, 3, 4, 5, 6)), {**DENY, "took_ms": 7})
        line, = self.lines()
        self.assertEqual(line["said"], {"g.py": "deny"})
        self.assertEqual(list(line["slow"].items()),
                         [("b.py", 9), ("g.py", 7), ("f.py", 6), ("e.py", 5), ("d.py", 4)])
        self.assertEqual((line["event"], line["tool"], line["ms"]), ("PreToolUse", "Bash", 12))

    def test_overrides_are_named_and_nothing_else_is_kept(self):
        self.add(bash("M='a ALLOW_E=1 b' ls"), {})
        self.assertEqual(self.lines()[0]["overrides"], [])
        self.path.unlink()
        self.add(bash("ALLOW_B=1 X=2 ALLOW_A_2=hidden git push private-place 'ALLOW_C=1'; ALLOW_D=1 x"), DENY)
        text = self.path.read_text(encoding="utf-8")
        self.assertEqual(self.lines()[0]["overrides"], ["ALLOW_A_2", "ALLOW_B"])
        for private in ("hidden", "private-place", "secret reason"):
            self.assertNotIn(private, text)

    def test_a_call_without_a_command(self):
        for call in ({}, {"tool_input": "text"}, {"tool_input": {"command": ["ls"]}}):
            self.add(call, {})
        self.assertEqual([line["overrides"] for line in self.lines()], [[], [], []])

    def test_a_full_file_becomes_the_old_one(self):
        with mock.patch.object(hook_log, "MAX_BYTES", 10):
            self.add(bash("ls"), {})
        self.add(bash("pwd"), {}, ms=40)
        records, bad = report.read_lines(self.path, datetime.datetime.min.replace(tzinfo=datetime.timezone.utc))
        self.assertEqual((len(records), len(self.lines()), bad), (2, 1, 0))
        self.assertLess(records[0]["ms"], records[1]["ms"])
        if os.name != "nt":
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_only_the_line_that_crosses_the_limit_moves_the_file(self):
        """A rename by a later call could put a new, short file over the full one."""
        for size, moved in ((9_990, True), (10_010, False)):
            self.path.parent.mkdir(exist_ok=True)
            self.path.write_text("x" * size, encoding="utf-8")
            with mock.patch.object(hook_log, "MAX_BYTES", 10_000):
                self.add(bash("ls"), {})
            self.assertEqual(self.path.exists(), not moved, size)


def record(tool, said=(), days=0, **more):
    at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    return {"at": at.isoformat(), "event": "PreToolUse", "tool": tool, "ms": 5, "said": dict(said),
            "slow": {"a.py": 3}, "overrides": [], **more}


class Report(unittest.TestCase):
    LISTED = [("PreToolUse", "Bash", "a.py"), ("PreToolUse", "Write", "a.py"), ("PreToolUse", ".*", "b.py"),
              ("Stop", "", "b.py")]

    def test_calls_are_counted_by_matcher_and_event(self):
        rows = report.rows_for([record("Bash", {"a.py": "deny"}), record("Write"), record("Read")], self.LISTED)
        self.assertEqual([(row["event"], row["script"], row["calls"], row["deny"]) for row in rows],
                         [("PreToolUse", "a.py", 2, 1), ("PreToolUse", "b.py", 3, 0), ("Stop", "b.py", 0, 0)])

    def test_a_silent_hook_is_named_only_if_it_ran(self):
        records = [record("Bash", {"a.py": "deny", "b.py": "not run"}, overrides=["ALLOW_A"])]
        text = report.report(records, report.rows_for(records, self.LISTED))
        self.assertIn("never said anything (1):\n1\tb.py (PreToolUse), not run 1", text)
        self.assertNotIn("(Stop)", text)
        self.assertIn("1\tALLOW_A", text)

    def test_every_kind_has_a_column_and_the_waits_are_summed_up(self):
        said = [{"a.py": kind} for kind in ("deny", "ask", "allow", "note", "failed", "not run")]
        records = [record("Bash", one, ms=ms, slow={"b.py": 9, "a.py": 1})
                   for one, ms in zip(said, (1, 2, 3, 5, 8, 90))]
        listed = [*self.LISTED, ("PreToolUse", "", "c.py")]
        records.append(record("Bash", {"c.py": "deny"}, ms=4))
        records.append(record("Bash", {"c.py": "deny"}, ms=4))
        text = report.report(records, report.rows_for(records, listed))
        self.assertIn("calls\tdeny\task\tallow\tnote\tfailed\tnot run\thook\n"
                      "8\t2\t0\t0\t0\t0\t0\tc.py (PreToolUse)\n"
                      "8\t1\t1\t1\t1\t1\t1\ta.py (PreToolUse)\n", text)
        self.assertIn("PreToolUse: 8 calls, median wait 4 ms, longest 90 ms", text)
        self.assertIn("and how often:\n6\tb.py\n2\ta.py\n", text)

    def run_script(self, log, *args):
        return subprocess.run([sys.executable, str(SCRIPT), "--log", str(log), *args],
                              capture_output=True, text=True, encoding="utf-8", check=False)

    def test_the_script_reads_a_period_and_reports_a_broken_line(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder, "log.jsonl")
            log.write_text("\n".join([json.dumps(record("Bash", days=9)), json.dumps(record("Bash")), '{"at"']),
                           encoding="utf-8")
            whole, week = self.run_script(log), self.run_script(log, "--days", "7")
            self.assertEqual((whole.returncode, week.returncode), (0, 0), whole.stderr)
            self.assertTrue(whole.stdout.startswith("2 calls"), whole.stdout)
            self.assertTrue(week.stdout.startswith("1 calls"), week.stdout)
            self.assertIn("1 lines", week.stderr)
            self.assertEqual(self.run_script(Path(folder, "none")).returncode, 1)


if __name__ == "__main__":
    unittest.main()
