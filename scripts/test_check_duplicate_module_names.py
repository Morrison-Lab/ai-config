#!/usr/bin/env python3
"""Tests for scripts/check-duplicate-module-names.py (ai-config#6312)."""
import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "check_duplicate_module_names", Path(__file__).resolve().parent / "check-duplicate-module-names.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class Duplicates(unittest.TestCase):
    def test_a_constant_bound_twice(self):
        self.assertEqual(MODULE.duplicates("A = 1\nB = 2\nA = 3\n"), [("A", 1, 3)])

    def test_a_function_bound_twice(self):
        self.assertEqual(MODULE.duplicates("def f():\n    pass\n\ndef f():\n    pass\n"), [("f", 1, 4)])

    def test_a_constant_and_an_annotated_one(self):
        self.assertEqual(MODULE.duplicates("A = 1\nA: int = 2\n"), [("A", 1, 2)])

    def test_three_bindings_are_two_findings(self):
        self.assertEqual(len(MODULE.duplicates("A = 1\nA = 2\nA = 3\n")), 2)

    def test_a_binding_that_reads_the_first_passes(self):
        self.assertEqual(MODULE.duplicates("A = [2, 1]\nA = sorted(A)\n"), [])

    def test_a_name_rebound_in_a_tuple(self):
        self.assertEqual(MODULE.duplicates("A = 1\nA, B = 2, 3\n"), [("A", 1, 2)])

    def test_a_recursive_function_bound_twice(self):
        self.assertEqual(MODULE.duplicates("def f():\n    f()\ndef f():\n    f()\n"), [("f", 1, 3)])

    def test_a_fallback_passes(self):
        source = "try:\n    from x import f\nexcept ImportError:\n    def f():\n        pass\nA = f\n"
        self.assertEqual(MODULE.duplicates(source), [])

    def test_a_bare_annotation_and_a_local_name_pass(self):
        self.assertEqual(MODULE.duplicates("A: int\nA = 1\ndef f():\n    A = 2\n    return A\n"), [])

    def test_a_throwaway_name_passes(self):
        self.assertEqual(MODULE.duplicates("_, A = f()\n_, B = g()\n"), [])

    def test_the_repository_is_clean(self):
        paths = list(MODULE.files(MODULE.ROOT))
        self.assertGreater(len(paths), 100)
        found = {str(p): d for p in paths if (d := MODULE.duplicates(p.read_text(encoding="utf-8")))}
        self.assertEqual(found, {})


if __name__ == "__main__":
    unittest.main()
