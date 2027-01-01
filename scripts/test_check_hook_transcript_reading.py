#!/usr/bin/env python3
"""Tests for scripts/check-hook-transcript-reading.py (ai-config#5307).

The baseline handling is tested in test_check_hook_shell_parsing.py.
"""
import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("check_hook_transcript_reading",
                                              ROOT / "scripts" / "check-hook-transcript-reading.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class OwnLoops(unittest.TestCase):
    def test_each_kind_of_loop_counts(self):
        for loop in ("for line in fh:\n        rec = json.loads(line)\n",
                     "for i, line in enumerate(fh):\n        if line:\n            x(json.loads(line.strip()))\n",
                     "for line in standard_lines(fh):\n        x(json.loads(line))\n",
                     "for line in fh:\n        x(loads(line))\n",
                     "x = [json.loads(line) for line in fh]\n",
                     "x = list(json.loads(l) for l in fh if l.strip())\n",
                     "x = {i: json.loads(l) for i, l in enumerate(fh)}\n",
                     "x = [l for l in fh if json.loads(l)]\n"):
            self.assertEqual(check.own_loops("with open(path) as fh:\n    " + loop), [2], loop)
        for source in ("lines = text.splitlines()\nfor line in lines:\n    json.loads(line)\n",
                       "fh = open(path)\nfor line in fh:\n    json.loads(line)\n",
                       "\nfor line in path.read_text().splitlines():\n    json.loads(line)\n"):
            self.assertEqual(check.own_loops(source), [2], source)

    def test_other_code_does_not_count(self):
        for source in ("for rec in transcript_records(path):\n    x(rec)\n",
                       "with open(path) as fh:\n    for line in fh:\n        x(json.loads(text))\n",
                       "for key in fields:\n    x(json.loads(args[key]))\n",
                       "json.loads(line)\n",
                       "# for line in open(path): json.loads(line)\n"):
            self.assertEqual(check.own_loops(source), [], source)

    def test_a_new_loop_fails_and_names_the_reader(self):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out):
            for folder in ("hooks", "scripts"):
                Path(tmp, folder).mkdir()
            Path(tmp, check.BASELINE).write_text("{}", encoding="utf-8")
            Path(tmp, "hooks", "a.py").write_text("x = [json.loads(l) for l in open(p)]\n", encoding="utf-8")
            self.assertEqual(check.main([], Path(tmp)), 1)
        self.assertIn("transcript_records from scripts/lib/transcript.py instead (lines [1])", out.getvalue())


if __name__ == "__main__":
    unittest.main()
