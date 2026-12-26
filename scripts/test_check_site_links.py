#!/usr/bin/env python3
"""Tests for scripts/check-site-links.py (ai-config#7477). No network."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import urllib.error

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()
spec = importlib.util.spec_from_file_location("csl", os.path.join(HERE, "check-site-links.py"))
csl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(csl)

SITE = csl.BASE + "/demo/"
INDEX = {
    "ids": {"def-a": "chapters/new.html", "def-b": "chapters/old.html"},
    "pages": {"chapters/new.html": "New", "chapters/old.html": "Old",
              "chapters/stub.html": "Redirect", "index.html": "Home"},
}
PAGES = {"chapters/old.html": '<p id="def-both">x</p>'}
failures = []


def check(name, got, want):
    if got != want:
        failures.append(name)
        print(f"FAIL {name}: got {got!r}, want {want!r}")


def kinds(text, whole=()):
    """The kinds reported for a one-file repository that holds TEXT."""
    return [found[2] for found in csl.scan([("a.md", text)], "demo", INDEX, PAGES.get, whole)]


OLD = SITE + "chapters/old.html"
check("a moved id", csl.scan([("a.md", f"x\n[a]({OLD}#def-a)")], "demo", INDEX, PAGES.get),
      [("a.md", 2, "moved", "chapters/old.html#def-a", "now chapters/new.html#def-a")])
check("an id still there", kinds(f"[b]({OLD}#def-b)"), [])
check("an id that several pages hold, this one included", kinds(f"[b]({OLD}#def-both)"), [])
check("an id that is nowhere", kinds(f"[b]({OLD}#def-gone)"), ["gone"])
check("a moved id on a page that is gone", kinds(f"[a]({SITE}chapters/lost.html#def-a)"), ["moved"])
check("a page that is gone", kinds(f"[a]({SITE}chapters/lost.html)"), ["no page"])
check("a page kept as a redirect", kinds(f"[a]({SITE}chapters/stub.html#def-x)"), ["no page"])
check("no id, not asked about", kinds(f"[a]({OLD})"), [])
check("no id, asked about", kinds(f"[a]({OLD})", ["chapters/old.html"]), ["whole"])
check("the site's root", kinds(f"[a]({SITE}) and {csl.BASE}/demo."), [])
check("a folder is not a page", kinds(f"pages under `{SITE}chapters/`"), [])
check("slides, a preview, and another site",
      kinds(f"{SITE}chapters/old-slides.html#def-a {SITE}pr-preview/pr-1/chapters/old.html#def-a "
            f"{csl.BASE}/other/chapters/old.html#def-a"), [])
check("a page at the end of a sentence", kinds(f"See {OLD}.", ["chapters/old.html"]), ["whole"])
check("an id at the end of a sentence", kinds(f"See {OLD}#def-b."), [])
check("two links on one line", kinds(f"[a]({OLD}#def-a), [b]({OLD}#def-gone)"), ["moved", "gone"])


def run(replies, *args):
    """`(exit code, stdout)` of main() with the site's answers taken from REPLIES."""
    def fetch(url):
        reply = replies.get(url[len(SITE):])
        if isinstance(reply, Exception):
            raise reply
        return reply
    real, csl.fetch = csl.fetch, fetch
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            return csl.main(["--site", "Demo", *args]), out.getvalue()
    finally:
        csl.fetch = real


with tempfile.TemporaryDirectory() as root:
    subprocess.run(["git", "init", "-q", "-b", "main", root], check=True)
    for name, text in (("a.md", f"[a]({OLD}#def-a)\n"), ("untracked.md", f"[a]({OLD}#def-a)\n"),
                       ("plain.md", "no link\n")):
        with open(os.path.join(root, name), "w", encoding="utf-8") as handle:
            handle.write(text)
    subprocess.run(["git", "-C", root, "add", "a.md", "plain.md"], check=True)
    index = {"anchor-index.json": json.dumps(INDEX)}
    code, out = run(index, "--root", root)
    check("a finding exits 1", code, 1)
    check("only the tracked file is read", out.splitlines(),
          ["a.md:1: moved: chapters/old.html#def-a (now chapters/new.html#def-a)",
           "Examined 1 link(s) to demo in 1 file(s): 1 moved."])
    with open(os.path.join(root, "a.md"), "w", encoding="utf-8") as handle:
        handle.write(f"[b]({OLD}#def-b)\n")
    check("a current repository exits 0", run(index, "--root", root)[0], 0)
    with open(os.path.join(root, "a.md"), "w", encoding="utf-8") as handle:
        handle.write(f"See {OLD}.\n")
    check("--page reaches the scan",
          (run(index, "--root", root)[0], run(index, "--root", root, "--page", "chapters/old.html")[0]), (0, 1))
    check("a site with no index exits 2", run({}, "--root", root)[0], 2)
    check("an index with no ids exits 2", run({"anchor-index.json": "{}"}, "--root", root)[0], 2)
    check("an index whose ids are a list exits 2",
          run({"anchor-index.json": json.dumps({**INDEX, "ids": ["def-a"]})}, "--root", root)[0], 2)
    check("a network failure exits 2",
          run({"anchor-index.json": urllib.error.URLError("down")}, "--root", root)[0], 2)
    check("a folder that is no repository exits 2", run(index, "--root", root + "/none")[0], 2)


def run_added(replies, root, base):
    """`(exit code, stdout lines)` of `--base`, with answers by full address."""
    def fetch(url):
        reply = replies.get(url[len(csl.BASE) + 1:])
        if isinstance(reply, Exception):
            raise reply
        return reply
    real, csl.fetch = csl.fetch, fetch
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            return csl.main(["--base", base, "--root", root]), out.getvalue().splitlines()
    finally:
        csl.fetch = real


with tempfile.TemporaryDirectory() as root:
    def commit(**files):
        for name, text in files.items():
            with open(os.path.join(root, name + ".md"), "w", encoding="utf-8") as handle:
                handle.write(text)
        subprocess.run(["git", "-C", root, "add", "-A"], check=True)
        subprocess.run(["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t",
                        "commit", "-qm", "x"], check=True)

    subprocess.run(["git", "init", "-q", "-b", "main", root], check=True)
    commit(a=f"[a]({OLD}#def-a)\n")
    subprocess.run(["git", "-C", root, "checkout", "-qb", "work"], check=True)
    replies = {"demo/anchor-index.json": json.dumps(INDEX),
               "bare/page.html": '<h2 id="here">x</h2>'}
    check("--base with no added link passes", run_added(replies, root, "main"),
          (0, ["Examined 0 added link(s) to 0 lab site(s): none to fix."]))
    bare = csl.BASE + "/bare/"
    commit(a=f"[a]({OLD}#def-a)\n[s]({SITE}chapters/old/part.html#def-b)\n",
           b=f"[x]({bare}page.html#here) [y]({bare}page.html#away) [z]({bare}lost.html)\n",
           test_c=f"[a]({SITE}made/up.html)\n")
    check("--base reads only added lines, of every site, outside test files",
          run_added(replies, root, "main"),
          (1, ["b.md:1: gone: bare/page.html#away (the page does not hold this id)",
               "b.md:1: no page: bare/lost.html (the site has no such page)",
               "a.md:2: moved: demo/chapters/old/part.html#def-b (now chapters/old.html#def-b)",
               "Examined 4 added link(s) to 2 lab site(s): 3 to fix."]))
    down = dict.fromkeys(("demo/anchor-index.json", "bare/anchor-index.json"),
                         urllib.error.URLError("down"))
    check("--base names a site it cannot reach and passes", run_added(down, root, "main"),
          (0, ["Not examined: links to bare (<urlopen error down>).",
               "Not examined: links to demo (<urlopen error down>).",
               "Examined 0 added link(s) to 2 lab site(s): none to fix."]))
    check("--base with an unknown ref exits 2", run_added(replies, root, "nowhere")[0], 2)

if failures:
    sys.exit(f"{len(failures)} test(s) failed")
print("check-site-links: all tests passed")
