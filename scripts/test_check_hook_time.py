#!/usr/bin/env python3
"""Tests for scripts/check-hook-time.py (ai-config#5307)."""
import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("check_hook_time", ROOT / "scripts" / "check-hook-time.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

LOG = """
import json, os
with open(os.environ["AI_CONFIG_HOOK_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps({"slow": {"heavy.py": 500}, "said": {}}) + "\\n")
"""
# The child's time must count too, since each hook is a child of the runner.
BUSY = """
import subprocess, sys
subprocess.run([sys.executable, "-c", "import time\\nwhile time.process_time() < 0.4: pass"])
"""


class Elsewhere(unittest.TestCase):
    def test_it_loads_and_skips(self):
        # Windows has no `resource` module.
        for platform, missing in (("win32", {"resource": None}), ("darwin", {})):
            with mock.patch.dict(sys.modules, missing), mock.patch.object(sys, "platform", platform), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                spec.loader.exec_module(check)
                self.assertEqual(check.main(), 0)
            self.assertIn("skipped", out.getvalue())


@unittest.skipUnless(sys.platform == "linux", "the check skips elsewhere")
class HookTime(unittest.TestCase):
    def run_check(self, runner, budget=10):
        """(exit code, output) of the check on a repository whose hook runner is RUNNER."""
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "hooks").mkdir()
            (Path(root) / "hooks" / "_run_all.py").write_text(runner, encoding="utf-8")
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                    mock.patch.object(check, "RUNS", 1):
                try:
                    code = check.main(Path(root), (("Stop", {}, budget),))
                except SystemExit as exc:
                    code = exc.code
        return code, out.getvalue()

    def test_a_quick_runner_passes(self):
        code, out = self.run_check(LOG)
        self.assertEqual(code, 0, out)
        self.assertIn("OK Stop", out)

    def test_time_spent_in_a_child_counts_and_the_slowest_hook_is_named(self):
        code, out = self.run_check(LOG + BUSY)
        self.assertEqual(code, 1, out)
        self.assertIn("::error::", out)
        self.assertIn("heavy.py 500 ms", out)

    def test_a_runner_that_fails_is_no_pass(self):
        code, out = self.run_check("import sys\nsys.exit('broken')\n")
        self.assertEqual(code, 2, out)
        self.assertIn("broken", out)

    def test_a_broken_hook_is_no_pass(self):
        for did in ("failed", "not run", "deny"):
            code, out = self.run_check(LOG.replace('"said": {}', f'"said": {{"broken.py": "{did}"}}'))
            self.assertEqual(code, 2, out)
            self.assertIn("broken.py", out)

    def test_the_unit_is_one_start_of_a_bare_python(self):
        with tempfile.TemporaryDirectory() as home:
            log = Path(home) / "log.jsonl"
            # A session's first call is one that a hook may refuse by design.
            log.write_text('{"said": {"first.py": "deny"}}\n{"slow": {}, "said": {}}\n', encoding="utf-8")
            env = {"HOME": home, "AI_CONFIG_HOOK_LOG": str(log)}
            # One quick and one slow start in each set, which a median leaves out.
            times = [1, 2, 9, 2, 2] + [0.5 * check.AT_ONCE * n for n in (0.5, 1, 9, 1, 1)]
            with mock.patch.object(check, "processor_time", side_effect=times):
                self.assertEqual(check.cost(ROOT, "Stop", {}, env), (4, {}))

    def test_bare_pythons_run_together_where_the_hooks_run(self):
        did = []

        class Program:
            def __init__(self, _argv, env, cwd):
                did.append(("start", env["HOME"], cwd))

            def wait(self):
                did.append("wait")
                return len(did) == failing

        for failing in (0, 2 * check.AT_ONCE):
            did.clear()
            with mock.patch.object(check.subprocess, "Popen", Program), \
                    (self.assertRaises(SystemExit) if failing else contextlib.nullcontext()):
                check.start_bare_pythons({"HOME": "/h"})
            self.assertEqual(did, [("start", "/h", "/h")] * check.AT_ONCE + ["wait"] * check.AT_ONCE)

    def test_as_many_bare_starts_at_once_as_hooks(self):
        runner = (ROOT / "hooks" / "_run_all.py").read_text(encoding="utf-8")
        self.assertIn(f"\nAT_ONCE = {check.AT_ONCE}\n", runner)

    def test_both_kinds_of_call_have_a_budget(self):
        self.assertEqual([event for event, _, _ in check.BUDGETS], ["PreToolUse", "Stop"])
        self.assertEqual(check.BUDGETS[0][1]["tool_name"], "Bash")


if __name__ == "__main__":
    unittest.main()
