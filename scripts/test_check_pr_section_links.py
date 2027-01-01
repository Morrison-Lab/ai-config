#!/usr/bin/env python3
"""Tests for scripts/check-pr-section-links.py and scripts/lib/section_links.py.

Each test builds a small Quarto project in a temporary directory, so the
anchors it expects are the ones a reader of that source can see. The real
measurement behind the anchor rules (every derived anchor of lds and mds main
found in the published HTML) is in the PR that added this file
(ai-config#6291).
"""
from __future__ import annotations

import importlib.util
import io
import json
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
import section_links as sl  # noqa: E402


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cli = _load("check_pr_section_links", HERE / "check-pr-section-links.py")
fully_clean = _load("check_pr_fully_clean", HERE / "check-pr-fully-clean.py")

class RenderGlobs(unittest.TestCase):
    def test_a_folder_of_included_subfiles_is_not_rendered(self):
        """psc's render list: a chapter's subfiles sit in a folder of its name (ai-config#6617)."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("index.qmd", "README.md", "chapters/style.qmd", "chapters/style/clean.qmd",
                         "chapters/style/deep/x.qmd", "appendix/a.qmd"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text("x\n", encoding="utf-8")

            def pages(*render):
                (root / "_quarto.yml").write_text(json.dumps({"project": {"render": list(render)}}),
                                                   encoding="utf-8")
                return sorted(sl.rendered_pages(root))
            self.assertEqual(pages("*.qmd", "chapters/*.qmd", "!chapters/*/"),
                             ["appendix/a.qmd", "chapters/style.qmd", "index.qmd"])
            self.assertEqual(pages("chapters/*.qmd"), ["chapters/style.qmd"])
            self.assertEqual(pages("chapters/**"),
                             ["chapters/style.qmd", "chapters/style/clean.qmd", "chapters/style/deep/x.qmd"])
            self.assertEqual(pages("/*.qmd"), ["index.qmd"])
            self.assertEqual(pages("*.qmd", "!chapters"), ["appendix/a.qmd", "index.qmd"])
            self.assertEqual(pages("a.qmd", "index.qmd"), ["index.qmd"])  # a plain name is read from the root
            self.assertEqual(pages("chapters/*"), pages("chapters/**"))  # a matched folder is walked
            self.assertEqual(pages("inde[wxy].qmd"), ["index.qmd"])


QUARTO_YML = """project:
  type: website
  render:
    - index.qmd
    - chapters/*.qmd
website:
  site-url: https://stale.example.org/notes/
"""

SITE = "https://org.github.io/notes/"

PAGE = """---
title: "Bias and Variance"
---

Intro before any heading.

{{< include _subfiles/bv/_defs.qmd >}}

# Fitting a model

Plain text in the fitting section.

::: {.panel-tabset}
## R

r code words

## Python

python code words
:::

# Fitting a model

Second section with the same title.

::: {.callout-note}
# Source

Credit text.
:::
"""

SUBFILE = """---
filters: [x]
---
# Student--teacher training...

::: {#def-bias}
## Bias

Bias text.
:::

After the definition.
"""


def make_project(root: Path, extra: dict = None) -> None:
    files = {
        "_quarto.yml": QUARTO_YML,
        "index.qmd": "---\ntitle: Home\n---\n\nHome text.\n",
        "chapters/bias-variance.qmd": PAGE,
        "chapters/_subfiles/bv/_defs.qmd": SUBFILE,
        "chapters/draft.qmd": "---\ntitle: Draft\n---\n\nDraft.\n",
    }
    files.update(extra or {})
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def line_of(text: str, needle: str) -> int:
    for i, line in enumerate(text.splitlines(), start=1):
        if needle in line:
            return i
    raise AssertionError(f"{needle!r} not in text")


class DiffParsing(unittest.TestCase):
    def test_added_lines_are_counted_in_new_file_numbers(self):
        patch = "@@ -1,3 +1,4 @@\n a\n+b\n c\n-d\n+e\n"
        # The removed `d` also names line 3, the line it followed.
        self.assertEqual(sl.changed_new_lines(patch), {2, 3, 4})

    def test_pure_deletion_names_the_line_it_follows(self):
        self.assertEqual(sl.changed_new_lines("@@ -5,2 +4,0 @@\n-x\n-y\n"), {4})

    def test_deleting_the_end_of_a_file_names_its_last_line(self):
        self.assertEqual(sl.changed_new_lines("@@ -10,3 +10,2 @@\n a\n b\n-c"), {11})

    def test_removed_rule_and_added_double_plus_are_content(self):
        self.assertEqual(sl.changed_new_lines("@@ -3,3 +3,2 @@\n a\n----\n b"), {3})
        self.assertEqual(sl.changed_new_lines("@@ -1,1 +1,3 @@\n a\n+++ x\n+y"), {2, 3})

    def test_only_newline_breaks_lines(self):
        sep = chr(0x2028)
        self.assertEqual(sl.changed_new_lines(f"@@ -1,2 +1,4 @@\n a\n+x{sep}y\n c\n+d"), {2, 4})

    def test_split_git_diff_keeps_plus_plus_content(self):
        diff = ("diff --git a/x.qmd b/x.qmd\n--- a/x.qmd\n+++ b/x.qmd\n@@ -1 +1,2 @@\n a\n+++ y\n")
        self.assertEqual(sl.split_git_diff(diff), {"x.qmd": "@@ -1 +1,2 @@\n a\n+++ y"})

    def test_split_git_diff_drops_deleted_files(self):
        diff = ("diff --git a/x.qmd b/x.qmd\n--- a/x.qmd\n+++ b/x.qmd\n@@ -1 +1 @@\n-a\n+b\n"
                "diff --git a/y.qmd b/y.qmd\n--- a/y.qmd\n+++ /dev/null\n@@ -1 +0,0 @@\n-a\n")
        self.assertEqual(list(sl.split_git_diff(diff)), ["x.qmd"])


class AutoId(unittest.TestCase):
    def test_pandoc_rule(self):
        cases = {
            "Fitting a model": "fitting-a-model",
            "Student--teacher training": "studentteacher-training",
            "Bias --- variance": "bias-variance",
            "To check your understanding, you should be able to...": "to-check-your-understanding-you-should-be-able-to",
            "The [lasso](x.qmd) and *ridge*": "the-lasso-and-ridge",
            "2.1 Overview": "overview",
            "???": "section",
        }
        for heading, want in cases.items():
            with self.subTest(heading=heading):
                self.assertEqual(sl.auto_id(heading), want)


class Requirements(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        make_project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def reqs(self, path: str, needle: str):
        text = (self.root / path).read_text(encoding="utf-8")
        reqs, notes = sl.requirements(self.root, {path: {line_of(text, needle)}})
        return reqs, notes

    def test_subfile_change_in_a_div_maps_to_the_including_page(self):
        reqs, _ = self.reqs("chapters/_subfiles/bv/_defs.qmd", "Bias text.")
        self.assertEqual(len(reqs), 1)
        self.assertEqual(reqs[0].page_html, "chapters/bias-variance.html")
        self.assertEqual(reqs[0].suggested.anchor, "def-bias")
        self.assertEqual(set(reqs[0].allowed), {"studentteacher-training", "def-bias"})

    def test_div_title_heading_starts_no_section(self):
        reqs, _ = self.reqs("chapters/_subfiles/bv/_defs.qmd", "After the definition.")
        self.assertEqual(reqs[0].allowed, ("studentteacher-training",))

    def test_change_before_any_heading_links_the_page(self):
        reqs, _ = self.reqs("chapters/bias-variance.qmd", "Intro before")
        self.assertEqual(reqs[0].allowed, ("",))
        self.assertIn("top of page", sl.markdown_list(reqs, "https://e/", "7"))

    def test_tab_heading_is_not_a_section(self):
        reqs, _ = self.reqs("chapters/bias-variance.qmd", "python code words")
        self.assertEqual(reqs[0].allowed, ("fitting-a-model",))

    def test_repeated_heading_gets_a_numbered_id(self):
        reqs, _ = self.reqs("chapters/bias-variance.qmd", "Second section")
        self.assertEqual(reqs[0].allowed, ("fitting-a-model-1",))

    def test_callout_title_does_not_move_the_section(self):
        reqs, _ = self.reqs("chapters/bias-variance.qmd", "Credit text.")
        self.assertEqual(reqs[0].allowed, ("fitting-a-model-1",))

    def test_page_outside_the_render_list_owes_nothing(self):
        reqs, notes = sl.requirements(self.root, {"_quarto.yml": {1}, "notes/x.qmd": {1}})
        self.assertEqual(reqs, [])
        reqs, notes = self.reqs("chapters/draft.qmd", "Draft.")
        self.assertEqual(len(reqs), 1)  # chapters/*.qmd lists it
        make_project(self.root, {"_quarto.yml": QUARTO_YML.replace("chapters/*.qmd", "chapters/bias-variance.qmd")})
        reqs, notes = self.reqs("chapters/draft.qmd", "Draft.")
        self.assertEqual(reqs, [])
        self.assertTrue(notes and "no rendered page" in notes[0])

    def test_output_file_names_the_html(self):
        make_project(self.root, {"index.qmd": "---\ntitle: Home\nformat:\n  html:\n    output-file: home.html\n---\n\nHome text.\n"})
        reqs, _ = self.reqs("index.qmd", "Home text.")
        self.assertEqual(reqs[0].page_html, "home.html")

    def test_expr_tag_does_not_drop_the_front_matter(self):
        make_project(self.root, {"index.qmd": "---\ntitle: Home\nparams:\n  n: !expr 1 + 1\nformat:\n  html:\n    output-file: home.html\n---\n\nHome text.\n"})
        reqs, _ = self.reqs("index.qmd", "Home text.")
        self.assertEqual(reqs[0].page_html, "home.html")

    def test_site_is_the_repos_own_pages_not_the_configured_site_url(self):
        self.assertEqual(sl.site_url("Org/notes"), "https://org.github.io/notes/")
        self.assertEqual(sl.site_url("Morrison-Lab/lds"), "https://morrison-lab.github.io/lds/")

    def test_include_through_a_symlinked_root_maps_to_the_real_file(self):
        # mds: `mds -> .`, and includes read `mds/_subfiles/...`.
        (self.root / "chapters/notes").symlink_to(".")
        page = self.root / "chapters/bias-variance.qmd"
        text = page.read_text(encoding="utf-8")
        page.write_text(text.replace("_subfiles/bv/_defs.qmd", "notes/_subfiles/bv/_defs.qmd"),
                        encoding="utf-8")
        reqs, _ = self.reqs("chapters/_subfiles/bv/_defs.qmd", "Bias text.")
        self.assertEqual([r.suggested.anchor for r in reqs], ["def-bias"])

    def test_added_files_owe_one_link_per_page(self):
        sub = "chapters/_subfiles/bv/_defs.qmd"
        page = "chapters/bias-variance.qmd"
        changed = {p: set(range(1, 40)) for p in (sub, page)}
        reqs, _ = sl.requirements(self.root, changed, added={sub, page})
        self.assertEqual(len(reqs), 2)
        by_target = {r.suggested.anchor: r for r in reqs}
        self.assertIn("", by_target)  # the new page links its top
        self.assertIn("fitting-a-model-1", by_target[""].allowed)
        sub_req = next(r for r in reqs if r.suggested.anchor)
        self.assertEqual(set(sub_req.allowed), {"studentteacher-training", "def-bias"})
        # Without `added`, the same lines owe a link per section.
        self.assertGreater(len(sl.requirements(self.root, changed)[0]), 2)

    def test_subfile_front_matter_change_owes_the_including_section(self):
        reqs, notes = self.reqs("chapters/_subfiles/bv/_defs.qmd", "filters: [x]")
        self.assertEqual([r.page_html for r in reqs], ["chapters/bias-variance.html"])
        self.assertEqual(notes, [])

    def test_auto_id_skips_an_id_already_used(self):
        make_project(self.root, {"chapters/bias-variance.qmd": "---\ntitle: B\n---\n\n::: {#variance}\nx\n:::\n\n# Variance\n\nBody.\n"})
        reqs, _ = self.reqs("chapters/bias-variance.qmd", "Body.")
        self.assertEqual(reqs[0].allowed, ("variance-1",))


class BodyCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        make_project(self.root)
        text = (self.root / "chapters/_subfiles/bv/_defs.qmd").read_text(encoding="utf-8")
        self.reqs, _ = sl.requirements(
            self.root, {"chapters/_subfiles/bv/_defs.qmd": {line_of(text, "Bias text.")}})

    def tearDown(self):
        self.tmp.cleanup()

    def test_negative_control_an_empty_body_misses_the_link(self):
        self.assertEqual(len(sl.missing(self.reqs, "", "12", SITE)), 1)

    def test_div_link_covers(self):
        body = "See https://Org.github.io/notes/pr-preview/pr-12/chapters/bias-variance.html#def-bias."
        self.assertEqual(sl.missing(self.reqs, body, "12", SITE), [])

    def test_section_link_covers_in_markdown(self):
        body = "[here](https://org.github.io/notes/pr-preview/pr-12/chapters/bias-variance.html#studentteacher-training)"
        self.assertEqual(sl.missing(self.reqs, body, "12", SITE), [])

    def test_link_to_another_pr_or_the_live_site_does_not_cover(self):
        for body in ("https://org.github.io/notes/pr-preview/pr-123/chapters/bias-variance.html#def-bias",
                     "https://org.github.io/notes/chapters/bias-variance.html#def-bias"):
            with self.subTest(body=body):
                self.assertEqual(len(sl.missing(self.reqs, body, "12", SITE)), 1)

    def test_another_sites_preview_or_a_comment_or_fence_does_not_cover(self):
        url = "https://org.github.io/notes/pr-preview/pr-12/chapters/bias-variance.html#def-bias"
        for body in (url.replace("/notes/", "/other/"), f"<!-- {url} -->", f"```\n{url}\n```\n"):
            with self.subTest(body=body):
                self.assertEqual(len(sl.missing(self.reqs, body, "12", SITE)), 1)

    def test_id_ending_in_a_period_can_be_linked(self):
        req = sl.Requirement("p.html", "P", sl.Target("p.html", "version-1.", "V"), ("version-1.",))
        body = f"[v]({SITE}pr-preview/pr-12/p.html#version-1.)"
        self.assertEqual(sl.missing([req], body, "12", SITE), [])

    def test_exempt_line(self):
        self.assertTrue(sl.is_exempt("x\nsection-links: exempt - preview cannot show a filter change\n"))
        self.assertFalse(sl.is_exempt("section-links: exempt"))


def _tarball(root: Path) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        tar.add(root, arcname="Org-notes-abc123")
    return buf.getvalue()


class FetchPr(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "src"
        make_project(self.root)
        text = (self.root / "chapters/_subfiles/bv/_defs.qmd").read_text(encoding="utf-8")
        n = line_of(text, "Bias text.")
        self.files = [
            {"filename": "chapters/_subfiles/bv/_defs.qmd", "status": "modified",
             "patch": f"@@ -{n},1 +{n},1 @@\n-Old.\n+Bias text.\n"},
            {"filename": "tools/x.py", "status": "modified", "patch": "@@ -1 +1 @@\n-a\n+b\n"},
        ]
        self.body = ""
        self.created_at = "2026-12-03T00:00:00Z"

    def tearDown(self):
        self.tmp.cleanup()

    def fetch(self, path: str) -> bytes:
        if path == "repos/Org/notes/pulls/12":
            return json.dumps({"body": self.body, "head": {"sha": "abc123"},
                               "created_at": self.created_at}).encode()
        if path.startswith("repos/Org/notes/pulls/12/files"):
            return json.dumps(self.files if path.endswith("page=1") else []).encode()
        if path == "repos/Org/notes/tarball/abc123":
            return _tarball(self.root)
        raise AssertionError(path)

    def test_missing_then_linked(self):
        reqs, gaps, notes, site, exempt = sl.check_pr("Org/notes", "12", fetch=self.fetch)
        self.assertEqual((len(reqs), len(gaps), exempt), (1, 1, ""))
        self.assertEqual(site, "https://org.github.io/notes/")
        self.body = sl.markdown_list(reqs, site, "12")
        _, gaps, _, _, _ = sl.check_pr("Org/notes", "12", fetch=self.fetch)
        self.assertEqual(gaps, [])

    def test_renamed_repo_links_its_new_pages_path(self):
        # A session scoped to the old name reaches the repo under it, but the
        # previews live under the new name, which the PR's base reports (ai-config#7217).
        real = self.fetch

        def renamed(path: str) -> bytes:
            out = real(path)
            if path == "repos/Org/notes/pulls/12":
                data = json.loads(out)
                data["base"] = {"repo": {"full_name": "Org/newnotes"}}
                return json.dumps(data).encode()
            return out

        _, _, _, site, _ = sl.check_pr("Org/notes", "12", fetch=renamed)
        self.assertEqual(site, "https://org.github.io/newnotes/")

    def test_canonical_repo_falls_back_to_the_name_given(self):
        self.assertEqual(sl.canonical_repo({}, "Org/notes"), "Org/notes")
        self.assertEqual(sl.canonical_repo({"base": {"repo": {}}}, "Org/notes"), "Org/notes")
        self.assertEqual(sl.canonical_repo({"base": None}, "Org/notes"), "Org/notes")

    def test_pr_opened_before_the_rule_is_reported_not_blocked(self):
        self.created_at = "2026-12-01T12:00:00Z"
        _, gaps, _, _, exempt = sl.check_pr("Org/notes", "12", fetch=self.fetch)
        self.assertEqual(len(gaps), 1)
        self.assertIn("before the rule", exempt)

    def test_pr_opened_after_the_rule_owes_links(self):
        self.created_at = sl.RULE_START
        _, _, _, _, exempt = sl.check_pr("Org/notes", "12", fetch=self.fetch)
        self.assertEqual(exempt, "")

    def test_large_diff_without_patch_counts_the_whole_file(self):
        self.files[0].pop("patch")
        self.files[0]["changes"] = 5000
        reqs, _, _, _, _ = sl.check_pr("Org/notes", "12", fetch=self.fetch)
        anchors = {r.suggested.anchor for r in reqs}
        self.assertEqual(anchors, {"studentteacher-training", "def-bias"})

    def test_large_diff_missing_from_the_tarball_fails_closed(self):
        self.files[0] = {"filename": "chapters/_subfiles/bv/_gone.qmd", "status": "modified", "changes": 5000}
        with self.assertRaises(sl.SectionLinksError):
            sl.check_pr("Org/notes", "12", fetch=self.fetch)

    def test_python_without_the_data_filter_refuses_to_extract(self):
        old_tarfile = SimpleNamespace(open=tarfile.open, TarError=tarfile.TarError)
        with mock.patch.object(sl, "tarfile", old_tarfile), tempfile.TemporaryDirectory() as out:
            with self.assertRaises(sl.SectionLinksError):
                sl.extract_tarball(_tarball(self.root), Path(out))
            self.assertEqual(list(Path(out).iterdir()), [])

    def test_no_member_is_written_through_a_symlink(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            for name in ("top", "top/sub"):
                info = tarfile.TarInfo(name)
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            link = tarfile.TarInfo("top/link")
            link.type, link.linkname = tarfile.SYMTYPE, "sub"
            tar.addfile(link)
            data = b"through the link"
            evil = tarfile.TarInfo("top/link/evil.txt")
            evil.size = len(data)
            tar.addfile(evil, io.BytesIO(data))
        with tempfile.TemporaryDirectory() as out:
            try:
                sl.extract_tarball(buf.getvalue(), Path(out))
            except sl.SectionLinksError:
                pass
            self.assertFalse((Path(out) / "top/sub/evil.txt").exists())

    def test_pure_rename_owes_nothing(self):
        self.files[0] = {"filename": "chapters/_subfiles/bv/_defs.qmd", "status": "renamed", "changes": 0}
        reqs, _, _, _, _ = sl.check_pr("Org/notes", "12", fetch=self.fetch)
        self.assertEqual(reqs, [])

    def test_unreadable_tarball_raises_the_module_error(self):
        def bad(path):
            return b"not a tarball" if "tarball" in path else self.fetch(path)
        with self.assertRaises(sl.SectionLinksError):
            sl.check_pr("Org/notes", "12", fetch=bad)

    def test_fetch_failure_raises(self):
        def broken(path):
            raise sl.SectionLinksError("HTTP 403")
        with self.assertRaises(sl.SectionLinksError):
            sl.check_pr("Org/notes", "12", fetch=broken)


class Cli(unittest.TestCase):
    def test_non_notes_repo_passes(self):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["5", "-R", "Morrison-Lab/gha"]), 0)
        self.assertIn("not a notes repo", out.getvalue())

    def test_missing_arguments_is_usage_error(self):
        with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(cli.main([]), 2)

    def test_gaps_exit_1_and_list_the_links(self):
        req = sl.Requirement("a.html", "A", sl.Target("a.html", "sec-x", "X"), ("sec-x",))
        with mock.patch.object(sl, "check_pr", return_value=([req], [req], [], "https://s/", "")):
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main(["9", "-R", "Morrison-Lab/lds"]), 1)
        self.assertIn("https://s/pr-preview/pr-9/a.html#sec-x", out.getvalue())


class FullyCleanGate(unittest.TestCase):
    def pr(self, repo):
        return SimpleNamespace(repo=repo, pr_num="9")

    def test_other_repo_is_not_checked(self):
        with mock.patch.object(fully_clean.section_links, "check_pr") as called:
            self.assertEqual(fully_clean.check_section_links(self.pr("Morrison-Lab/gha")), (True, []))
        called.assert_not_called()

    def test_notes_repo_with_gaps_blocks(self):
        req = sl.Requirement("a.html", "A", sl.Target("a.html", "sec-x", "X"), ("sec-x",))
        with mock.patch.object(fully_clean.section_links, "check_pr",
                               return_value=([req], [req], [], "https://s/", "")):
            ok, issues = fully_clean.check_section_links(self.pr("Morrison-Lab/lds"))
        self.assertFalse(ok)
        self.assertIn("https://s/pr-preview/pr-9/a.html#sec-x", issues[0])

    def test_notes_repo_exempt_or_linked_passes(self):
        req = sl.Requirement("a.html", "A", sl.Target("a.html", "sec-x", "X"), ("sec-x",))
        for result in (([req], [req], [], "https://s/", "it has a `section-links: exempt` line"), ([req], [], [], "https://s/", "")):
            with self.subTest(result=result), redirect_stdout(io.StringIO()):
                with mock.patch.object(fully_clean.section_links, "check_pr", return_value=result):
                    self.assertEqual(fully_clean.check_section_links(self.pr("Morrison-Lab/mds")), (True, []))

    def test_fetch_failure_exits_2(self):
        err = io.StringIO()
        with mock.patch.object(fully_clean.section_links, "check_pr",
                               side_effect=sl.SectionLinksError("HTTP 403")), \
                redirect_stderr(err), self.assertRaises(SystemExit) as stop:
            fully_clean.check_section_links(self.pr("Morrison-Lab/lds"))
        self.assertEqual(stop.exception.code, 2)
        self.assertIn("could not be derived", err.getvalue())


if __name__ == "__main__":
    unittest.main()
