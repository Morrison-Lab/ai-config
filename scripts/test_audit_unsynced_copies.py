"""Tests for scripts/audit-unsynced-copies.py on fixture API responses."""

import contextlib
import importlib.util
import io
import json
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
        _, out = run({"mds": ({"x.lua": A}, ["x.lua"]), "pds": ({"x.lua": A}, [])}, "mds", "pds")
        self.assertIn("0 path(s)", out)

    def test_the_home_is_named_and_not_counted(self):
        sites = {"qwt": ({"x.lua": A}, []), "mds": ({"x.lua": A}, ["x.lua"]),
                 "pds": ({"x.lua": A}, []), "sds": ({"x.lua": B}, [])}
        _, out = run(sites, *sites)
        self.assertIn("2 repos, 2 version(s): x.lua (home: qwt): pds sds", out)
        del sites["sds"]
        _, out = run(sites, *sites)
        self.assertIn("0 path(s)", out)

    def test_skipped_files_are_not_listed(self):
        files = {"x.lua": ("a", 100), "x.qmd": A, "_extensions/e/x.lua": A, ".github/workflows/x.sh": A}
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

    def test_the_default_list_is_the_macros_consumers(self):
        sites = {"mds": ({"x.lua": A}, []), "pds": ({"x.lua": A}, [])}
        code, out = run(sites, consumers="Morrison-Lab/mds,\nMorrison-Lab/pds,\n")
        self.assertEqual(code, 0)
        self.assertIn("mds pds", out)


if __name__ == "__main__":
    unittest.main()
