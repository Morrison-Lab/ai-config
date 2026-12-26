#!/usr/bin/env python3
"""Tests for scripts/check-caught-raises.py (ai-config#2105)."""

import importlib.util
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "check-caught-raises.py"
spec = importlib.util.spec_from_file_location("check_caught_raises", SCRIPT)
checker = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = checker
spec.loader.exec_module(checker)

# The shape of ai-config#2086: `run` gains an explicit raise that `resolve` swallows.
SOURCE = """
class LocalError({base}): pass
def run(command):
    {body}
def resolve():
    try:
        return run("x")
    except {caught}:
        {handler}
"""


def source(body="return 1", caught="RuntimeError", handler="return None", base="ValueError"):
    return SOURCE.format(body=body, caught=caught, handler=handler, base=base)


def listed(raised="RuntimeError('x')", **options):
    """The findings when `run` changes from returning to raising."""
    return checker.findings(source(**options), source(body=f"raise {raised}", **options))


class Findings(unittest.TestCase):
    def test_motivating_case(self):
        (message,) = listed()
        self.assertIn("`run` now raises RuntimeError", message)
        self.assertIn("`resolve` calls it on line 7", message)
        self.assertIn("handler on line 8", message)
        self.assertIn("`return None`", message)

    def test_a_handler_that_catches_a_base_class_counts(self):
        for caught in ("Exception", "BaseException", "(OSError, RuntimeError)"):
            self.assertEqual(len(listed(caught=caught)), 1, caught)

    def test_a_bare_except_counts(self):
        before = source().replace("except RuntimeError:", "except:")
        after = before.replace("return 1", "raise KeyError('x')")
        self.assertEqual(len(checker.findings(before, after)), 1)

    def test_a_class_the_file_declares_is_followed_to_its_base(self):
        self.assertEqual(len(listed("LocalError", caught="ValueError")), 1)
        self.assertEqual(listed("LocalError", caught="KeyError"), [])

    def test_an_imported_type_matches_by_name_and_by_exception(self):
        raised = "subprocess.TimeoutExpired('x', 1)"
        self.assertEqual(len(listed(raised, caught="subprocess.TimeoutExpired")), 1)
        self.assertEqual(len(listed(raised, caught="Exception")), 1)
        self.assertEqual(listed(raised, caught="OSError"), [])

    def test_a_type_the_handler_does_not_catch_passes(self):
        self.assertEqual(listed("ValueError('x')"), [])
        self.assertEqual(listed("SystemExit(2)", caught="Exception"), [])

    def test_a_loud_handler_passes(self):
        for handler in ("raise", "sys.exit(2)", "die('x')", "return die('x')"):
            self.assertEqual(listed(handler=handler), [], handler)

    def test_a_nonzero_status_from_main_is_loud(self):
        for handler, count in (("return 2", 0), ("return 0", 1), ("return None", 1)):
            before = source(handler=handler).replace("resolve", "main")
            after = before.replace("return 1", "raise RuntimeError()")
            self.assertEqual(len(checker.findings(before, after)), count, handler)
        self.assertEqual(len(listed(handler="return 2")), 1)

    def test_a_raise_the_function_already_had_passes(self):
        text = source(body="raise RuntimeError('x')")
        self.assertEqual(checker.findings(text, text.replace("'x'", "'reworded'")), [])

    def test_a_handler_the_branch_adds_passes(self):
        after = source(body="raise RuntimeError('x')")
        self.assertEqual(checker.findings(source(caught="OSError"), after), [])

    def test_a_raise_its_own_function_catches_passes(self):
        body = "\n    ".join(
            ["try:", "    raise RuntimeError('x')", "except RuntimeError:", "    return 2"]
        )
        self.assertEqual(checker.findings(source(), source(body=body)), [])

    def test_a_reraised_variable_passes(self):
        self.assertEqual(listed("error"), [])

    def test_only_the_innermost_catching_try_decides(self):
        template = textwrap.dedent("""
            def run():
                {body}
            def resolve():
                try:
                    try:
                        run()
                    except RuntimeError:
                        raise
                except Exception:
                    return None
        """)
        before = template.format(body="return 1")
        self.assertEqual(checker.findings(before, template.format(body="raise RuntimeError()")), [])
        self.assertEqual(len(checker.findings(before, template.format(body="raise KeyError()"))), 1)

    def test_a_call_outside_the_try_body_passes(self):
        template = textwrap.dedent("""
            def run():
                {body}
            def resolve():
                try:
                    pass
                except RuntimeError:
                    run()
                else:
                    run()
                finally:
                    run()
        """)
        after = template.format(body="raise RuntimeError()")
        self.assertEqual(checker.findings(template.format(body="return 1"), after), [])

    def test_a_method_call_counts(self):
        template = textwrap.dedent("""
            class Client:
                def fetch(self):
                    {body}
                def get(self):
                    try:
                        return self.fetch()
                    except OSError:
                        pass
        """)
        after = template.format(body="raise TimeoutError()")
        self.assertEqual(len(checker.findings(template.format(body="return 1"), after)), 1)


class CommandLine(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.git("init", "-q", "-b", "main")
        self.write("tool.py", source())
        self.commit()
        self.git("switch", "-q", "-c", "topic")

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(["git", *identity, *args], cwd=self.root, check=True, capture_output=True)

    def write(self, name, text):
        (self.root / name).write_text(text, encoding="utf-8")

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")

    def run_script(self, base="main"):
        return subprocess.run(
            [sys.executable, str(SCRIPT), base],
            cwd=self.root, capture_output=True, text=True, encoding="utf-8", check=False,
        )

    def test_a_finding_is_advisory_and_names_the_file(self):
        self.write("tool.py", source(body="raise RuntimeError('x')"))
        self.commit()
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("tool.py:4: `run` now raises RuntimeError", result.stdout)
        self.assertIn("examined 1 changed .py file(s) against main: 1 finding(s)", result.stdout)

    def test_a_renamed_file_is_compared_with_its_old_path(self):
        self.git("mv", "tool.py", "renamed.py")
        self.write("renamed.py", source(body="raise RuntimeError('x')"))
        self.commit()
        self.assertIn("renamed.py:4: `run` now raises", self.run_script().stdout)

    def test_a_clean_branch_says_what_it_examined(self):
        self.write("new.py", source(body="raise RuntimeError('x')"))
        self.commit()
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("examined 0 changed .py file(s) against main: 0 finding(s)", result.stdout)

    def test_a_file_that_does_not_parse_fails_the_run(self):
        self.write("tool.py", "def run(:\n")
        self.commit()
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("tool.py: cannot parse", result.stdout)

    def test_an_unknown_base_fails_the_run(self):
        result = self.run_script("no-such-ref")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot diff against no-such-ref", result.stdout)


if __name__ == "__main__":
    unittest.main()
