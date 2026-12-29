"""Tests for scripts/audit-unsynced-copies.py on fixture API responses."""

import contextlib
import importlib.util
import io
import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).with_name("audit-unsynced-copies.py")
SPEC = importlib.util.spec_from_file_location("audit_unsynced_copies", SCRIPT)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def api(sites, consumers=""):
    """Builds a stand-in for `fetch`.

    `sites` maps a repository to its files, `{path: (blob sha, size)}`, and the
    paths its manifest names. A repository that is not there cannot be read.
    """
    answers = {audit.CONSUMERS: "repository,note\n" + consumers}
    for name, (files, received) in sites.items():
        tree = [{"path": p, "type": "blob", "sha": sha, "size": size} for p, (sha, size) in files.items()]
        if received:
            tree.append({"path": audit.MANIFEST, "type": "blob", "sha": "m", "size": 900})
            records = [{"path": p, "source_repo": "Morrison-Lab/qwt"} for p in received]
            answers[f"repos/Morrison-Lab/{name}/contents/{audit.MANIFEST}"] = json.dumps({"files": records})
        answers[f"repos/Morrison-Lab/{name}/git/trees/HEAD?recursive=1"] = json.dumps(
            {"truncated": False, "tree": tree})
    return answers.get


def run(sites, *argv, consumers=""):
    out = io.StringIO()
    with mock.patch.object(audit, "fetch", api(sites, consumers)), contextlib.redirect_stdout(out):
        code = audit.main(list(argv))
    return code, out.getvalue()


A, B = ("a", 900), ("b", 900)


class UnsyncedCopies(unittest.TestCase):
    def test_a_file_that_two_repositories_hold_is_listed(self):
        code, out = run({"mds": ({"x.lua": A}, []), "pds": ({"x.lua": A}, [])}, "mds", "pds")
        self.assertEqual(code, 0)
        self.assertIn("2 repos, 1 version(s): x.lua: mds pds", out)

    def test_drifted_copies_count_as_versions(self):
        _, out = run({"mds": ({"x.lua": A}, []), "pds": ({"x.lua": B}, [])}, "mds", "pds")
        self.assertIn("2 repos, 2 version(s): x.lua", out)

    def test_a_synced_copy_is_not_listed(self):
        _, out = run({"qwt": ({"x.lua": A}, []), "mds": ({"x.lua": A}, ["x.lua"])}, "qwt", "mds")
        self.assertIn("0 path(s)", out)

    def test_one_copy_without_a_route_is_listed_beside_a_synced_one(self):
        # The home itself is not among the repositories read.
        _, out = run({"mds": ({"x.lua": A}, ["x.lua"]), "pds": ({"x.lua": B}, [])}, "mds", "pds")
        self.assertIn("1 repos, 1 version(s): x.lua (home: qwt): pds", out)

    def test_the_home_is_named_and_not_counted(self):
        sites = {"qwt": ({"x.lua": A}, []), "mds": ({"x.lua": A}, ["x.lua"]),
                 "pds": ({"x.lua": A}, []), "sds": ({"x.lua": B}, [])}
        _, out = run(sites, *sites)
        self.assertIn("2 repos, 2 version(s): x.lua (home: qwt): pds sds", out)
        del sites["sds"]
        _, out = run(sites, *sites)
        self.assertIn("1 repos, 1 version(s): x.lua (home: qwt): pds", out)

    def test_every_home_that_manifests_name_is_left_out(self):
        homes = {"mds": ({"x.lua": "a"}, {"x.lua": "qwt"}), "pds": ({"x.lua": "a"}, {"x.lua": "rme"}),
                 "qwt": ({"x.lua": "a"}, {}), "rme": ({"x.lua": "b"}, {}), "sds": ({"x.lua": "c"}, {})}
        self.assertEqual(audit.unsynced(homes), [("x.lua", ["qwt", "rme"], {"sds": "c"})])

    def test_skipped_files_are_not_listed(self):
        files = {"x.lua": ("a", 100), "x.qmd": A, "_extensions/e/x.lua": A, "altdoc/_extensions/e/x.lua": A, ".github/workflows/x.sh": A,
                 "web/vendor/x.js": A, "node_modules/x.js": A, "shared/vendored/x.R": A}
        _, out = run({"mds": (files, []), "pds": (files, [])}, "mds", "pds")
        self.assertIn("0 path(s)", out)

    def test_an_unread_repository_is_named_and_exits_2(self):
        code, out = run({"mds": ({"x.lua": A}, [])}, "mds", "gone")
        self.assertEqual(code, 2)
        self.assertIn("Not read: gone", out)

    def test_an_unread_manifest_counts_as_an_unread_repository(self):
        answers = api({"mds": ({"x.lua": A}, ["x.lua"])})
        with mock.patch.object(audit, "fetch", lambda path: None if "contents" in path else answers(path)):
            self.assertIsNone(audit.read_repo("mds"))

    def test_a_malformed_answer_counts_as_an_unread_repository(self):
        answers = api({"mds": ({"x.lua": A}, ["x.lua"])})
        for manifest in ("{}", '{"files": null}', "not JSON", '{"files": [1]}'):
            with self.subTest(manifest), contextlib.redirect_stderr(io.StringIO()), mock.patch.object(
                    audit, "fetch", lambda path: manifest if "contents" in path else answers(path)):
                self.assertIsNone(audit.read_repo("mds"))

    def test_a_malformed_or_truncated_tree_counts_as_an_unread_repository(self):
        for tree in ("not JSON", "[]", "{}", '{"truncated": false}', '{"truncated": true, "tree": []}'):
            with self.subTest(tree), contextlib.redirect_stderr(io.StringIO()), \
                    mock.patch.object(audit, "fetch", lambda path: tree):
                self.assertIsNone(audit.read_repo("mds"))

    def test_a_missing_gh_counts_as_unread(self):
        with mock.patch.object(audit.subprocess, "run", side_effect=FileNotFoundError("gh")), \
                contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(audit.main(["mds"]), 2)
            self.assertEqual(audit.main([]), 2)

    def test_a_request_that_never_answers_counts_as_unread(self):
        hung = subprocess.TimeoutExpired("gh", 60)
        with mock.patch.object(audit.subprocess, "run", side_effect=hung):
            self.assertIsNone(audit.fetch("repos/x"))
            self.assertIsNone(audit.read_repo("a"))

    def test_a_consumer_list_that_is_not_text_reads_no_repository(self):
        bad = UnicodeDecodeError("utf-8", b"x", 0, 1, "bad byte")
        with mock.patch.object(audit, "fetch", side_effect=bad):
            self.assertEqual(audit.default_repos(), [])

    def test_a_manifest_with_no_source_repository_comes_from_qwt(self):
        self.assertEqual(audit.home_of({"path": "x.lua", "source_repo": None}), "qwt")
        self.assertEqual(audit.home_of({"path": "x.lua", "source_repo": "Morrison-Lab/rme"}), "rme")

    def test_no_repository_to_read_exits_2(self):
        for answer in (None, "repository,note\n", "name\nmds\n"):
            with self.subTest(answer), mock.patch.object(audit, "fetch", lambda path: answer), \
                    contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(audit.main([]), 2)

    def test_a_repository_named_twice_counts_once(self):
        _, out = run({"mds": ({"x.lua": A}, [])}, "mds", "mds")
        self.assertIn("in 1 repositories read", out)

    def test_the_default_list_is_the_macros_consumers(self):
        sites = {"mds": ({"x.lua": A}, []), "pds": ({"x.lua": A}, [])}
        code, out = run(sites, consumers="Morrison-Lab/mds,\nMorrison-Lab/pds,\n")
        self.assertEqual(code, 0)
        self.assertIn("mds pds", out)


if __name__ == "__main__":
    unittest.main()
