#!/usr/bin/env python3
"""Tests for find-definition.py (ai-config#7906). No network: each site is made up."""
import contextlib
import http.client
import importlib.util
import io
import json
import sys
import urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("fd", HERE / "find-definition.py")
fd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fd)

FAILURES = []
TITLES = {"def-bootstrap-se": "Bootstrap standard error", "def-SE": "Standard error", "def-mle": "Largest-likelihood value",
          "def-nb": "Naive Bayes classifier", "def-in-degree": "In-degree", "def-hyp": "Hypothesis", "def-class": "Class",
          "def-est": "Biased estimator of a mean", "def-pe": "Point estimator"}
PAGES = dict.fromkeys(TITLES, "a.html") | {"key-standard-error": "x.html", "def-two-homes": ["b.html", "c.html"]}
FILES = {
    "sds/anchor-index.json": json.dumps({"ids": PAGES, "xrefs": {k: {"title": v} for k, v in TITLES.items()}}),
    "rme/anchor-index.json": json.dumps({"ids": {"def-ate": "causal.html", "def-bare": "causal.html"}}),
    "rme/causal.html": '<div id="def-ate" class="theorem definition">\n<p><span class="theorem-title"><strong>'
                       "Definition 1.6 (Average <em>Treatment</em> Effect &amp; use (ATE))</strong></span> The</p>",
    "psw/anchor-index.json": "[1, 2",
    "lds/anchor-index.json": http.client.IncompleteRead(b""),
    "mds/anchor-index.json": urllib.error.HTTPError("", 503, "", None, None),
}


def fetch(url):
    """The made-up file at URL; a site with none answers 404."""
    file = FILES.get(url.removeprefix(fd.BASE + "/"), urllib.error.HTTPError(url, 404, "", None, None))
    if isinstance(file, Exception):
        raise file
    return file


def run(*argv):
    """main()'s (exit code, output) on the made-up sites."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = fd.main(list(argv), fetch=fetch)
    return code, out.getvalue()


def expect(name, got, want):
    if got != want:
        FAILURES.append(f"{name}: got {got!r}, want {want!r}")


code, output = run("standard errors")
expect("a plural finds its singular", code, 0)
expect("the closest title comes first", output.index("  Standard error:") < output.index("  Bootstrap standard"), True)
expect("the link names page and id", "https://morrison-lab.github.io/sds/a.html#def-SE" in output, True)
expect("an id that is no definition is left out", "x.html" in output, False)
expect("a site with no index is named", "win (no index)" in output, True)
expect("a malformed index is named", "psw (JSONDecodeError" in output, True)
expect("a cut-off download is named", "lds (IncompleteRead" in output, True)
expect("another HTTP error keeps its status", "mds (HTTP 503)" in output, True)

def meets(one, other):
    """Whether two words match."""
    return bool(fd.forms(one) & fd.forms(other))


for plural, one in (("probabilities", "probability"), ("ties", "tie"), ("hypotheses", "hypothesis"), ("bases", "basis"),
                    ("bases", "base"), ("biases", "bias"), ("losses", "loss"), ("classes", "class"), ("boxes", "box"),
                    ("estimates", "estimate"), ("alphas", "alpha"), ("focuses", "focus")):
    expect(f"{plural} meets {one}", meets(plural, one), True)
for one, other in (("class", "clas"), ("bias", "basis"), ("base", "basis"), ("noise", "no"), ("note", "not"),
                   ("state", "statistic")):
    expect(f"{one} is not {other}", meets(one, other), False)
expect("accents make no difference", run("naïve Bayes")[0], 0)
expect("the id counts beside the title", run("MLE")[0], 0)

code, output = run("plug-in estimator")
expect("an undefined term exits 1", code, 1)
expect("the closest partial match comes first", output.index("Point estimator") < output.index("Biased estimator"), True)
expect("a short word brings in no partial match", "In-degree" in output, False)

expect("a title comes from the page when the index has none", "rme/causal.html#def-ate" in run("average treatment effect")[1], True)
expect("a page title is plain text", "Effect & use (ATE):" in run("average treatment effect")[1], True)
expect("a four-letter word brings in partial matches", "Biased" in run("mean optimism")[1], True)
expect("a definition with no title is found by its id", run("bare")[0], 0)
expect("an id on two pages gives both", run("two homes")[1].count("#def-two-homes"), 2)
expect("one site only", run("--site", "rme", "standard error")[0], 1)
expect("no readable site exits 2", run("--site", "win", "standard error")[0], 2)
del FILES["rme/causal.html"]
code, output = run("--site", "rme", "bare")
expect("a missing page costs only its titles", (code, "rme/causal.html: HTTP Error 404" in output), (0, True))
for error, named in ((TimeoutError(), "TimeoutError"), (http.client.IncompleteRead(b""), "IncompleteRead"),
                     (UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte"), "'utf-8' codec")):
    FILES["rme/causal.html"] = error
    code, output = run("--site", "rme", "bare")
    expect(f"{named} on a page costs only its titles", (code, f"rme/causal.html: {named}" in output), (0, True))
FILES["rme/causal.html"] = "<p>No titles here</p>"
code, output = run("--site", "rme", "bare")
expect("a page with no titles is named", (code, "rme/causal.html: no titles found" in output), (0, True))

if FAILURES:
    print("\n".join(FAILURES))
    sys.exit(1)
print("All find-definition tests passed.")
