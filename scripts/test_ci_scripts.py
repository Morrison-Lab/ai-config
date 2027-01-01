#!/usr/bin/env python3
"""Tests for scripts/lib/ci_scripts.py (ai-config#5981).

Run:  python3 scripts/test_ci_scripts.py
"""
import hashlib
import io
import os
import sys
import tarfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "lib"))
from ci_scripts import archive_blobs, ci_files, script_folders, workflow_entries  # noqa: E402


def hit(name, *lines, repo="o/r"):
    return ci_files([name], {".github/workflows/ci.yml": "\n".join(lines)}, repo) == [name]


class TestCiFiles(unittest.TestCase):
    def test_a_script_guards_its_folder(self):
        run = "      - run: python3 scripts/validate.py --all"
        for name in ("scripts/validate.py", "scripts/lib/x.py", "scripts/known.txt", "scripts/README.md"):
            self.assertTrue(hit(name, run), name)
        for name in ("src/app.py", "scripts2/x.py", "docs/scripts/x.py", "README.md"):
            self.assertFalse(hit(name, run), name)

    def test_spellings_of_the_same_folder(self):
        for run in ("run: bash ./tools/a.sh", "run: bash \"$GITHUB_WORKSPACE/tools/a.sh\"",
                    "run: Rscript ${ROOT}/tools/a.R", "run: for t in tools/test-*.sh; do bash $t; done",
                    "config: tools/settings.json"):
            self.assertTrue(hit("tools/lib/b.py", run), run)

    def test_a_folder_that_holds_a_pattern(self):
        self.assertTrue(hit("pkg-a/tests/x.py", "run: python3 pkg-*/tests/run.py"))
        self.assertFalse(hit("other/tests/x.py", "run: python3 pkg-*/tests/run.py"))

    def test_a_pattern_with_no_folder_guards_nothing_by_itself(self):
        self.assertFalse(hit("src/app.py", "globs: '*.py */*.py'"))

    def test_a_local_action_guards_its_folder(self):
        self.assertTrue(hit("check-links/action.yml", "      - uses: ./check-links"))
        self.assertFalse(hit("check-links-2/action.yml", "      - uses: ./check-links"))
        self.assertFalse(hit("checkout/x.py", "      - uses: actions/checkout@v4"))

    def test_a_file_named_by_itself(self):
        self.assertTrue(hit("lychee.toml", "args: --config lychee.toml"))
        self.assertTrue(hit("sub/run.sh", "working-directory: sub", "run: bash run.sh"))
        self.assertFalse(hit("notes.md", "paths: [notes.md]"))
        self.assertFalse(hit("a/toml", "args: --config lychee.toml"))

    def test_files_a_tool_reads(self):
        self.assertTrue(hit("Makefile", "run: make test"))
        self.assertTrue(hit("web/package.json", "run: npm ci"))
        self.assertTrue(hit("tests/conftest.py", "run: python3 -m pytest"))
        self.assertFalse(hit("Makefile", "run: echo done"))

    def test_a_comment_runs_nothing(self):
        self.assertFalse(hit("scripts/x.py", "  # see scripts/validate.py"))

    def test_folders_reached_through_another_script(self):
        self.assertTrue(hit("hooks/test-x.py", "run: true", repo="Morrison-Lab/ai-config"))
        self.assertFalse(hit("hooks/test-x.py", "run: true"))

    def test_no_workflows(self):
        self.assertEqual(ci_files(["a.py"], {}), [])

    def test_a_long_line_is_read_quickly(self):
        self.assertEqual(script_folders("a/" * 20000), set())
        self.assertEqual(script_folders("a" * 40000), set())


class TestWorkflowEntries(unittest.TestCase):
    def test_only_top_level_workflow_files(self):
        paths = [".github/workflows/a.yml", ".github/workflows/b.yaml", ".github/workflows/scripts/c.yml", "d.yml"]
        tree = {"tree": [{"type": "blob", "path": p} for p in paths] + [{"type": "tree", "path": ".github/workflows/x.yml"}]}
        self.assertEqual([e["path"] for e in workflow_entries(tree)], paths[:2])

    def test_a_cut_list_is_refused(self):
        for tree in ({"tree": [], "truncated": True}, {}):
            with self.assertRaises(ValueError):
                workflow_entries(tree)


def entry(path, content):
    return {"path": path, "sha": hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()}


def tarball(files):
    """A gzipped archive laid out as GitHub's: every path under one top folder."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for path, content in files.items():
            member = tarfile.TarInfo(f"o-r-abc/{path}")
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
    return out.getvalue()


class TestArchiveBlobs(unittest.TestCase):
    A, B = ".github/workflows/a.yml", ".github/workflows/b.yml"

    def read(self, files, entries, seconds=30):
        return archive_blobs(tarball(files), entries, time.monotonic() + seconds)

    def test_reads_the_listed_files_only(self):
        files = {self.A: b"a\xff\n", "src/x.py": b"x"}
        self.assertEqual(self.read(files, [entry(self.A, b"a\xff\n")]), {self.A: b"a\xff\n"})

    def test_leaves_out_a_rewritten_or_missing_file(self):
        found = self.read({self.A: b"a\r\n"}, [entry(self.A, b"a\n"), entry(self.B, b"b\n")])
        self.assertEqual(found, {})

    def test_stops_at_the_deadline(self):
        with self.assertRaises(TimeoutError):
            self.read({self.A: b"a"}, [entry(self.A, b"a")], seconds=-1)

    def test_a_huge_file_is_skipped_within_the_deadline(self):
        big = tarball({"big.bin": bytes(200_000_000), self.A: b"a"})
        start = time.monotonic()
        with self.assertRaises(TimeoutError):
            archive_blobs(big, [entry(self.A, b"a")], start + 0.02)
        self.assertLess(time.monotonic() - start, 5)

    def test_a_cut_archive_is_an_error(self):
        whole = tarball({self.A: os.urandom(50_000)})
        with self.assertRaises((EOFError, tarfile.TarError)):
            archive_blobs(whole[:20_000], [entry(self.A, b"a")], time.monotonic() + 30)


if __name__ == "__main__":
    unittest.main()
