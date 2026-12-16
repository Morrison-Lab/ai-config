#!/usr/bin/env python3
"""Tests for check-definition-divs.py (ai-config#894).

Each check gets a positive control (a planted defect it must report) and a
negative control (a clean input it must pass), so a detector that never
fires cannot look like a clean corpus.
"""
from __future__ import annotations

import importlib.util
import io
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "check_definition_divs", SCRIPTS_DIR / "check-definition-divs.py"
)
assert spec is not None and spec.loader is not None
cdd = importlib.util.module_from_spec(spec)
sys.modules["check_definition_divs"] = cdd
spec.loader.exec_module(cdd)

OPS = re.compile(cdd.DEFAULT_OPS)
BS = chr(92)


def qmd(*lines: str) -> str:
    return "\n".join(lines) + "\n"


class TestOperators(unittest.TestCase):
    def test_two_operators_reported(self) -> None:
        text = qmd(
            "::: {#def-cv-choice}",
            f"$$ R(l) {BS}eqdef {BS}frac1n {BS}sum_i L_i $$",
            f"where $ {BS}hat l {BS}eqdef {BS}argmin_l R(l) $.",
            ":::",
        )
        hits, divs = cdd.count_operators(text, OPS)
        self.assertEqual(divs, 1)
        self.assertEqual(hits, [(1, "def-cv-choice", 2)])

    def test_one_operator_passes(self) -> None:
        text = qmd("::: {#def-a}", f"$$ a {BS}eqdef 1 $$", ":::")
        self.assertEqual(cdd.count_operators(text, OPS), ([], 1))

    def test_nested_callout_skipped(self) -> None:
        text = qmd(
            "::: {#def-a}",
            "$$ a := 1 $$",
            "::: {.callout-note collapse=true title=Source}",
            "Adapted from b := 2 in the source.",
            ":::",
            ":::",
        )
        self.assertEqual(cdd.count_operators(text, OPS), ([], 1))

    def test_nested_definition_counted_on_its_own(self) -> None:
        text = qmd(
            ":::: {#def-outer}",
            "$$ o := 1 $$",
            "::: {#def-inner}",
            "$$ i := 1 $$",
            "$$ j := 2 $$",
            ":::",
            "::::",
        )
        hits, divs = cdd.count_operators(text, OPS)
        self.assertEqual(divs, 2)
        self.assertEqual(hits, [(3, "def-inner", 2)])

    def test_code_chunk_skipped(self) -> None:
        text = qmd(
            "::: {#def-a}",
            "$$ a := 1 $$",
            "```{r}",
            "x := 2",
            "```",
            ":::",
        )
        self.assertEqual(cdd.count_operators(text, OPS), ([], 1))

    def test_non_definition_div_ignored(self) -> None:
        text = qmd("::: {#thm-a}", "$$ a := 1 $$", "$$ b := 2 $$", ":::")
        self.assertEqual(cdd.count_operators(text, OPS), ([], 0))


class TestRepeatedDisplays(unittest.TestCase):
    def span(self, body: str) -> str:
        return f'<span class="math display">{body}</span>'

    def test_repeat_reported_ignoring_tags(self) -> None:
        page = self.span(f"a = b {BS}tag{{1}}") + self.span("a  =  b" + f" {BS}tag{{2}}")
        repeats, displays = cdd.repeated_displays(page)
        self.assertEqual(displays, 2)
        self.assertEqual(repeats, [(2, "a=b")])

    def test_distinct_displays_pass(self) -> None:
        page = self.span("a = b") + self.span("c = d")
        self.assertEqual(cdd.repeated_displays(page), ([], 2))

    def test_html_entities_unescaped(self) -> None:
        page = self.span("a &lt; b") + self.span("a < b")
        repeats, _ = cdd.repeated_displays(page)
        self.assertEqual(repeats, [(2, "a<b")])


class TestMain(unittest.TestCase):
    def run_main(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cdd.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_exit_codes_and_examined_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp, "bad.qmd")
            bad.write_text(qmd("::: {#def-a}", "a := 1, b := 2", ":::"), encoding="utf-8")
            good = Path(tmp, "good.qmd")
            good.write_text(qmd("::: {#def-a}", "a := 1", ":::"), encoding="utf-8")
            code, out, err = self.run_main(["operators", str(bad)])
            self.assertEqual(code, 1)
            self.assertIn("def-a: 2 definitions", out)
            self.assertIn("examined 1 definition div(s) in 1 file(s); 1 reported", err)
            code, out, err = self.run_main(["operators", str(good)])
            self.assertEqual((code, out), (0, ""))
            self.assertIn("examined 1 definition div(s)", err)

    def test_missing_file_is_error(self) -> None:
        code, _, err = self.run_main(["repeated-displays", "/nonexistent/page.html"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err)


if __name__ == "__main__":
    unittest.main()
