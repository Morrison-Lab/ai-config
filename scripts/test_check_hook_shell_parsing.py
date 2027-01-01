#!/usr/bin/env python3
"""Tests for scripts/check-hook-shell-parsing.py (ai-config#5307)."""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("check_hook_shell_parsing",
                                              ROOT / "scripts" / "check-hook-shell-parsing.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

ONE = "import shlex\nshlex.split(x)\n"


class OwnSplits(unittest.TestCase):
    def test_each_way_to_name_a_splitter_counts(self):
        for source in (ONE, "import shlex\nshlex.shlex(x, posix=True)\n", "import shlex as s\ns.split(x)\n",
                       "from shlex import split\nsplit(x)\n", "from shlex import shlex as lexer\nlexer(x)\n"):
            self.assertEqual(check.own_splits(source), [2], source)

    def test_other_code_does_not_count(self):
        for source in ("import shlex\nshlex.quote(x)\n", "x.split()\n", "# shlex.split(x)\ny = 'shlex.split(x)'\n",
                       "from shlex import quote\nquote(x)\n", "from shellcmd import simple_commands\nsimple_commands(x)\n"):
            self.assertEqual(check.own_splits(source), [], source)


class Baseline(unittest.TestCase):
    def run_check(self, hooks, baseline, *argv):
        """(exit code, output, baseline afterwards) for HOOKS, a dict of file name to source."""
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "hooks").mkdir()
            (root / "scripts").mkdir()
            (root / check.BASELINE).write_text(json.dumps(baseline), encoding="utf-8")
            for name, source in hooks.items():
                (root / "hooks" / name).write_text(source, encoding="utf-8")
            with contextlib.redirect_stdout(out):
                code = check.main(list(argv), root)
            return code, out.getvalue(), json.loads((root / check.BASELINE).read_text(encoding="utf-8"))

    def test_a_counted_call_passes_and_tests_are_not_read(self):
        code, out, _ = self.run_check({"a.py": ONE, "test-a.py": ONE}, {"a.py": 1})
        self.assertEqual(code, 0, out)

    def test_a_new_call_fails_and_names_its_line(self):
        code, out, _ = self.run_check({"a.py": ONE}, {})
        self.assertEqual(code, 1)
        self.assertIn("file=hooks/a.py", out)
        self.assertIn("shellcmd.py instead (shlex is called on lines [2])", out)

    def test_a_removed_call_or_hook_makes_the_baseline_stale(self):
        for hooks in ({"a.py": "pass\n"}, {}):
            code, out, _ = self.run_check(hooks, {"a.py": 1})
            self.assertEqual(code, 1)
            self.assertIn("--update-baseline", out)

    def test_update_writes_the_counts(self):
        code, _, after = self.run_check({"a.py": ONE, "b.py": "pass\n"}, {}, "--update-baseline")
        self.assertEqual((code, after), (0, {"a.py": 1}))


if __name__ == "__main__":
    unittest.main()
