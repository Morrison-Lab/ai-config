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


def count2(text: str) -> tuple[list[tuple[int, str, int]], int]:
    """count_operators without the unclosed-fence field, for files that close every fence."""
    hits, divs, unclosed = cdd.count_operators(text, OPS)
    assert unclosed is None, f"unexpected unclosed fence at line {unclosed}"
    return hits, divs


TWO_OPS = ("$$ a := 1 $$", "$$ b := 2 $$")


class TestOperators(unittest.TestCase):
    def test_two_operators_reported(self) -> None:
        text = qmd(
            "::: {#def-cv-choice}",
            f"$$ R(l) {BS}eqdef {BS}frac1n {BS}sum_i L_i $$",
            f"where $ {BS}hat l {BS}eqdef {BS}argmin_l R(l) $.",
            ":::",
        )
        hits, divs = count2(text)
        self.assertEqual(divs, 1)
        self.assertEqual(hits, [(1, "def-cv-choice", 2)])

    def test_one_operator_passes(self) -> None:
        text = qmd("::: {#def-a}", f"$$ a {BS}eqdef 1 $$", ":::")
        self.assertEqual(count2(text), ([], 1))

    def test_nested_callout_skipped(self) -> None:
        text = qmd(
            "::: {#def-a}",
            "$$ a := 1 $$",
            "::: {.callout-note collapse=true title=Source}",
            "Adapted from b := 2 in the source.",
            ":::",
            ":::",
        )
        self.assertEqual(count2(text), ([], 1))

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
        hits, divs = count2(text)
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
        self.assertEqual(count2(text), ([], 1))

    def test_long_fence_holds_shorter_inner_fence(self) -> None:
        # The inner three-backtick lines must not close the four-backtick
        # fence, or the second ":=" and the div closer get misread.
        text = qmd("::: {#def-a}", "$$ a := 1 $$", "````", "```", "x := 2", "```", "````", ":::")
        self.assertEqual(count2(text), ([], 1))

    def test_tilde_fence_skipped(self) -> None:
        text = qmd("::: {#def-a}", "$$ a := 1 $$", "~~~", "x := 2", "~~~", ":::")
        self.assertEqual(count2(text), ([], 1))

    def test_other_fence_character_does_not_close(self) -> None:
        # A backtick line inside a tilde fence is code, not a closer.
        text = qmd("::: {#def-a}", "$$ a := 1 $$", "~~~", "```", "x := 2", "~~~", ":::")
        self.assertEqual(count2(text), ([], 1))

    def test_line_with_info_string_does_not_close(self) -> None:
        # Inside a fence, a line such as ```r is code; only a bare run closes it.
        # If it closed, the real closer would reopen a fence and swallow the div.
        text = qmd("```", "```r", "y := 3", "```", "::: {#def-a}", *TWO_OPS, ":::")
        self.assertEqual(count2(text), ([(5, "def-a", 2)], 1))

    def test_code_span_line_is_not_an_opener(self) -> None:
        # A line starting with a ```code``` span is prose, so the div after it is still read.
        text = qmd("```x``` is a code span.", "::: {#def-a}", *TWO_OPS, ":::")
        self.assertEqual(count2(text), ([(2, "def-a", 2)], 1))

    def test_unclosed_fence_reported(self) -> None:
        text = qmd("::: {#def-a}", *TWO_OPS, ":::", "```", "no closer")
        hits, divs, unclosed = cdd.count_operators(text, OPS)
        self.assertEqual((hits, divs, unclosed), ([(1, "def-a", 2)], 1, 5))

    def test_unclosed_fence_does_not_hide_later_divs(self) -> None:
        text = qmd("```", "::: {#def-b}", *TWO_OPS, ":::")
        hits, divs, unclosed = cdd.count_operators(text, OPS)
        self.assertEqual((hits, divs, unclosed), ([(2, "def-b", 2)], 1, 1))

    def test_non_definition_div_ignored(self) -> None:
        text = qmd("::: {#thm-a}", "$$ a := 1 $$", "$$ b := 2 $$", ":::")
        self.assertEqual(count2(text), ([], 0))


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


class TestPredicate(unittest.TestCase):
    """Shape 6: a definition says what the term is, not what it does (mcs#458)."""

    def test_action_before_copula_reported(self) -> None:
        # The mcs#454 wording of def-function, which Ezra flagged.
        text = qmd(
            ":::{#def-function}",
            "#### Function",
            "",
            "A **[function](https://en.wiktionary.org/wiki/function)** $f$ from a set $A$ to a set $B$,",
            "[@wikipedia_function_mathematics]",
            "written $f : A \\to B$,",
            "[assigns](#rem-function-as-set-of-pairs) to each element $a \\in A$",
            "exactly one element $f(a) \\in B$.",
            "",
            ":::",
        )
        self.assertEqual(cdd.action_predicates(text), ([(1, "def-function", "assigns", 10)], 1))

    def test_copula_first_passes(self) -> None:
        text = qmd(
            ":::{#def-function}",
            "A **function** $f : A \\to B$ is a subset of $A \\times B$",
            "that contains exactly one pair per element, and maps each $a$ to $f(a)$.",
            ":::",
        )
        self.assertEqual(cdd.action_predicates(text), ([], 1))

    def test_only_first_sentence_counts(self) -> None:
        # A later sentence may say what the term does.
        text = qmd(
            ":::{#def-range}",
            "The **range** of $f$ has two meanings:",
            "- the set to which $f$ maps $A$;",
            ":::",
        )
        self.assertEqual(cdd.action_predicates(text), ([], 1))

    def test_verb_or_adjective_definiendum_skipped(self) -> None:
        # Defining a verb ("computes") or a property ("closed under") is not a noun definition.
        text = qmd(
            ":::{#def-computes}",
            "An [algorithm](#def-algorithm) **computes** $f$ when it returns $f(x)$.",
            ":::",
            ":::{#def-closed-under}",
            "A set $A$ is **closed under** an operation if applying it gives an element of $A$.",
            ":::",
        )
        self.assertEqual(cdd.action_predicates(text), ([], 2))

    def test_math_and_citations_stripped(self) -> None:
        # "is" inside math or a citation is not the copula.
        text = qmd(
            ":::{#def-q}",
            "A **quantifier** [@is_cited] $x \\text{ is } y$ turns a predicate into a proposition.",
            ":::",
        )
        self.assertEqual(cdd.action_predicates(text), ([(1, "def-q", "turns", 3)], 1))

    def test_display_math_and_heading_ignored(self) -> None:
        text = qmd(
            ":::{#def-a}",
            "#### A maps B",
            "$$",
            "a \\eqdef b",
            "$$",
            ":::",
        )
        self.assertEqual(cdd.action_predicates(text), ([], 1))

    def test_main_reports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "d.qmd")
            path.write_text(qmd(":::{#def-a}", "A **map** assigns values.", ":::"), encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = cdd.main(["predicate", str(path)])
            self.assertEqual(code, 1)
            self.assertIn("def-a: defines by what it does ('assigns' before 'is')", out.getvalue())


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

    def test_byte_order_mark_does_not_hide_first_div(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "bom.qmd")
            path.write_text("﻿" + qmd("::: {#def-a}", *TWO_OPS, ":::"), encoding="utf-8")
            code, out, _ = self.run_main(["operators", str(path)])
            self.assertEqual(code, 1)
            self.assertIn(f"{path}:1: def-a: 2 definitions", out)

    def test_unclosed_fence_warns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "open.qmd")
            path.write_text(qmd("::: {#def-a}", "a := 1", ":::", "```"), encoding="utf-8")
            code, _, err = self.run_main(["operators", str(path)])
            self.assertEqual(code, 0)
            self.assertIn(f"warning: {path}:4: unclosed code fence", err)

    def test_missing_file_is_error(self) -> None:
        code, _, err = self.run_main(["repeated-displays", "/nonexistent/page.html"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err)


if __name__ == "__main__":
    unittest.main()
