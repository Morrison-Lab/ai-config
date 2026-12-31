#!/usr/bin/env python3
"""Tests for find-text-fragment.py (ai-config#6104). No test uses the network."""
import contextlib
import http.client
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).with_name("find-text-fragment.py")
spec = importlib.util.spec_from_file_location("find_text_fragment", SCRIPT)
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)

# Two examples print LDA beside logistic, as on the page in ai-config#6104.
PAGE = """\
<html><head><title>Notes &mdash; Lasso</title><style>.x { content: "LDA logistic"; }</style>
<script>var words = "LDA logistic 0.0046";</script></head><body>
<p>Mathematical notes on the classifier.</p>
<section id="first"><h2>Printed <em>out</em>put</h2><div id="cb1-2">code</div>
<pre>   LDA logistic
0.0322 -0.0545</pre></section>
<section id="second"><p>Bayes&#8217; rule, a &amp; b</p>
<table id="tbl"><caption id="tabset-10-2"></caption><tr><td>LDA</td><td>logistic</td></tr>
<tr><td>0.0046</td><td>0.0055</td></tr></table></section>
<p>The end of the classifier, <em>un</em>supervised; concat dog, dogma. x1 1 1</p>
</body></html>
"""
LINK = "https://site.org/page.html#top:~:"


class Finding(unittest.TestCase):
    def run_main(self, directive, page=PAGE):
        with tempfile.TemporaryDirectory() as folder:
            saved = Path(folder, "page.html")
            saved.write_text(page, encoding="utf-8")
            out = io.StringIO()
            with patch.object(sys, "argv", ["x", LINK + directive, "--page", str(saved)]), \
                    contextlib.redirect_stdout(out):
                return subject.main(), out.getvalue()

    def expect(self, directive, code, *words):
        got, out = self.run_main(directive)
        with self.subTest(directive=directive, out=out):
            self.assertEqual(code, got)
            for word in words:
                self.assertIn(word, out)
        return out

    def test_the_linked_output_and_not_its_neighbour(self):
        self.expect("text=LDA%20logistic%20%0A%20%200.0046%20%20%200.0055", 0,
                    "found: LDA logistic 0.0046 0.0055", "after the id: tbl")

    def test_repeated_words_report_the_first_place(self):
        out = self.expect("text=lda%20LOGISTIC", 0, "after the id: first", "holds it 2 times")
        self.assertNotIn("cb1-2", out)

    def test_words_around_the_text_choose_the_place(self):
        self.expect("text=rule%2C%20a%20%26%20b-,LDA", 0, "after the id: tbl")
        self.expect("text=logistic,-0.0046", 0, "after the id: tbl")
        self.expect("text=code-,LDA,0.0322,-%2D0.0545", 0, "found: LDA logistic 0.0322",
                    "after the id: first")

    def test_a_range_runs_from_the_first_words_to_the_last(self):
        self.expect("text=The%20end,classifier", 0, "found: The end of the classifier")
        self.expect("text=The%20end,absent", 1, "not found")
        self.expect("text=second-,LDA,0.0322", 1, "not found")
        self.expect("text=code-,LDA,logistic,-0.0046", 0, "0.0322 -0.0545", "LDA logistic\n")

    def test_a_match_cuts_no_word(self):
        self.expect("text=thematical", 1, "not found")
        self.expect("text=0.004", 1, "not found")
        self.expect("text=supervised", 1, "not found")
        self.expect("text=unsupervised", 0, "found: unsupervised")
        self.expect("text=cat-,dog", 1, "not found")
        self.expect("text=concat-,dog", 0, "found: dog")
        self.expect("text=concat,-do", 1, "not found")

    def test_a_match_that_overlaps_a_cut_word(self):
        self.expect("text=1%201", 0, "found: 1 1")

    def test_the_heading_and_id_are_ones_the_source_holds(self):
        self.expect("text=0.0322", 0, "under the heading: Printed output")
        self.expect("text=0.0046", 0, "after the id: tbl\n")
        self.expect("text=mathematical", 0, "under the heading: (none)", "after the id: (none)")
        for made_up in ("cb3-1", "tabset-10-2-tab", "toc-the-model",
                        "tbl-a-caption-0ceaefa1-69ba-4598-a22c-09a6ac19f8ca"):
            self.assertTrue(subject.MADE_UP_ID.fullmatch(made_up), made_up)
        self.assertFalse(subject.MADE_UP_ID.fullmatch("tbl-lda-logistic"))

    def test_every_part_must_be_found(self):
        self.expect("text=0.0046&text=absent", 1, "found: 0.0046", "not found on the page: absent")
        self.expect("text=absent&text=0.0046", 1, "found: 0.0046", "not found on the page: absent")

    def test_text_that_the_page_does_not_show(self):
        self.expect("text=content", 1)
        self.expect("text=var%20words", 1)
        self.expect("text=Lasso", 1)

    def test_a_link_with_no_text_part(self):
        for directive in ("", "text=", "selector=x"):
            self.expect(directive, 2, "no `:~:text=` part")

    def test_a_page_that_cannot_be_read(self):
        for error in (OSError("down"), http.client.IncompleteRead(b"")):
            out = io.StringIO()
            with patch.object(sys, "argv", ["x", LINK + "text=a"]), \
                    patch.object(subject.urllib.request, "urlopen", side_effect=error) as get, \
                    contextlib.redirect_stdout(out):
                self.assertEqual(2, subject.main())
            self.assertIn(f"cannot read the page: {error}", out.getvalue())
            self.assertEqual("https://site.org/page.html", get.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
