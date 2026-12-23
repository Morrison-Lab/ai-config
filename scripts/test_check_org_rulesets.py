"""Tests for scripts/check-org-rulesets.py on fixture API responses."""

import contextlib
import importlib.util
import io
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from findbash import native_bash  # noqa: E402

SCRIPT = Path(__file__).with_name("check-org-rulesets.py")
APPLY_ALL = SCRIPT.parent.parent / "examples/branch-rulesets/apply-all.sh"
SPEC = importlib.util.spec_from_file_location("check_org_rulesets", SCRIPT)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def ruleset(
    include=("~DEFAULT_BRANCH",),
    exclude=(),
    rules=("DELETION", "NON_FAST_FORWARD"),
    **changes,
):
    """Builds an active branch ruleset, with any field replaced."""
    ref_name = {"include": include, "exclude": exclude}
    rule_nodes = [{"type": rule} for rule in rules]
    default = {
        "target": "BRANCH",
        "enforcement": "ACTIVE",
        "conditions": {"refName": ref_name},
        "rules": {"nodes": rule_nodes},
    }
    return {**default, **changes}


def repo(name, *rulesets, **changes):
    """Builds a public repository on `main`, with any field replaced."""
    default = {
        "name": name,
        "isPrivate": False,
        "isArchived": False,
        "isFork": False,
        "isEmpty": False,
        "defaultBranchRef": {"name": "main"},
        "rulesets": {"nodes": rulesets},
    }
    return {**default, **changes}


def run(pages, *args, total=None, private_total=0):
    """Runs the check on fixture pages; returns (status, stdout, stderr)."""
    n_nodes = sum(len(page) for page in pages)
    count = n_nodes if total is None else total
    connections = [{"totalCount": count, "nodes": page} for page in pages]
    response = [
        {"data": {"organization": {"repositories": connection}}}
        for connection in connections
    ]

    def api(call):
        if call[0] == "graphql":
            return response
        return {"total_private_repos": private_total}

    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = audit.main(args, api=api)
    return status, out.getvalue(), err.getvalue()


class IsProtectedTest(unittest.TestCase):
    def test_rulesets_that_cover_the_default_branch(self):
        covering = [
            ruleset(),
            ruleset(include=["~ALL"]),
            ruleset(include=["refs/heads/main"]),
            ruleset(include=["refs/heads/m*"]),
        ]
        for rules in covering:
            with self.subTest(rules):
                self.assertTrue(audit.is_protected(repo("x", rules)))

    def test_rulesets_that_do_not(self):
        useless = [
            ruleset(target="TAG"),
            ruleset(enforcement="DISABLED"),
            ruleset(enforcement="EVALUATE"),
            ruleset(include=["refs/heads/release"]),
            ruleset(include=[]),
            ruleset(include=["~ALL"], exclude=["refs/heads/main"]),
            ruleset(rules=[]),
            ruleset(rules=["DELETION", "PULL_REQUEST"]),
        ]
        for rules in useless:
            with self.subTest(rules):
                self.assertFalse(audit.is_protected(repo("x", rules)))

    def test_rules_split_over_two_rulesets_add_up(self):
        deletion = ruleset(rules=["DELETION"])
        force_push = ruleset(rules=["NON_FAST_FORWARD"])
        self.assertTrue(audit.is_protected(repo("x", deletion, force_push)))

    def test_single_star_stops_at_a_slash(self):
        nested = {"defaultBranchRef": {"name": "release/1"}}
        one_star = ruleset(include=["refs/heads/*"])
        two_stars = ruleset(include=["refs/heads/**/*"])
        self.assertFalse(audit.is_protected(repo("x", one_star, **nested)))
        self.assertTrue(audit.is_protected(repo("x", two_stars, **nested)))

    def test_double_star(self):
        cases = [
            ("refs/heads/**/*", "refs/heads/main", True),
            ("refs/heads/**/main", "refs/heads/main", True),
            ("refs/heads/**/main", "refs/heads/a/b/main", True),
            ("refs/**/main", "refs/heads/other", False),
            ("refs/heads/**", "refs/heads/main", True),
            ("refs/heads/**", "refs/heads/release/1", False),
        ]
        for pattern, ref, expected in cases:
            with self.subTest(pattern=pattern, ref=ref):
                self.assertEqual(audit.matches_ref(pattern, ref), expected)

    def test_character_sets_are_read(self):
        cases = [("refs/heads/[lm]ain", True), ("refs/heads/v[0-9]*", False)]
        for pattern, expected in cases:
            with self.subTest(pattern):
                matched = audit.matches_ref(pattern, "refs/heads/main")
                self.assertEqual(matched, expected)

    def test_syntax_github_does_not_support_gives_no_verdict(self):
        for pattern in ("refs/heads/[^r]*", "refs/heads/\\main"):
            with self.subTest(pattern), self.assertRaises(audit.AuditError):
                audit.matches_ref(pattern, "refs/heads/main")

    def test_empty_repository_is_still_checked(self):
        empty = {"isEmpty": True, "defaultBranchRef": None}
        bare = repo("x", **empty)
        covered = repo("x", ruleset(), **empty)
        self.assertFalse(audit.is_protected(bare))
        self.assertTrue(audit.is_protected(covered))


class AuditTest(unittest.TestCase):
    def test_all_protected_across_pages(self):
        pages = [[repo("a", ruleset())], [repo("b", ruleset())]]
        status, out, _ = run(pages)
        self.assertEqual(status, 0)
        self.assertIn("Examined 2 repositories (2 public, 0 private); 0", out)

    def test_unprotected_repository_on_the_last_page_fails(self):
        pages = [[repo("a", ruleset())], [repo("bare")]]
        status, out, _ = run(pages, "--org", "other")
        self.assertEqual(status, 1)
        self.assertIn("- bare\n", out)
        self.assertIn("\n\nFix: `", out)
        self.assertIn("apply-all.sh --org other --apply <name>`", out)

    def test_archived_and_forked_repositories_are_out_of_scope(self):
        archived = repo("old", isArchived=True)
        fork = repo("fork", isFork=True)
        status, out, _ = run([[repo("a", ruleset()), archived, fork]])
        self.assertEqual(status, 0)
        self.assertIn("Examined 1 repositories", out)

    def test_private_name_is_withheld_unless_asked_for(self):
        pages = [[repo("secret-name", isPrivate=True), repo("open-name")]]
        status, out, err = run(pages)
        self.assertEqual(status, 1)
        self.assertNotIn("secret-name", out + err)
        self.assertIn("- 1 private (names withheld", out)
        self.assertIn("- open-name", out)
        _, shown, _ = run(pages, "--show-private")
        self.assertIn("- secret-name", shown)

    def test_incomplete_read_gives_no_verdict(self):
        protected = repo("a", ruleset())
        private = repo("hidden", ruleset(), isPrivate=True)
        require = "--require-private"
        results = {
            "short read": run([[protected]], total=2),
            "nothing visible": run([[]]),
            "no pages": run([]),
            "unreadable repository": run([[protected, None]]),
            "misses private": run([[private]], require, private_total=2),
            "unknown count": run([[private]], require, private_total=None),
        }
        for case, (status, out, err) in results.items():
            with self.subTest(case):
                self.assertEqual((status, out), (2, ""))
                self.assertIn("no verdict", err)
                self.assertNotIn("hidden", err)

    def test_unreadable_field_gives_no_verdict(self):
        no_refs = {"include": None, "exclude": []}
        no_excludes = {"include": ["~ALL"]}
        broken = [
            repo("hidden", isPrivate=None),
            repo("hidden", isArchived=None),
            repo("hidden", isFork=None),
            repo("hidden", isEmpty=None),
            repo("hidden", ruleset(), defaultBranchRef=None),
            repo("hidden", ruleset(), defaultBranchRef={}),
            repo("hidden", rulesets=None),
            repo("hidden", None),
            repo("hidden", ruleset(target=None)),
            repo("hidden", ruleset(enforcement=None)),
            repo("hidden", ruleset(conditions=None)),
            repo("hidden", ruleset(conditions={"refName": None})),
            repo("hidden", ruleset(conditions={"refName": no_refs})),
            repo("hidden", ruleset(conditions={"refName": no_excludes})),
            repo("hidden", ruleset() | {"rules": None}),
            repo("hidden", ruleset(rules=[None])),
        ]
        for record in broken:
            with self.subTest(record):
                status, out, err = run([[record]])
                self.assertEqual((status, out), (2, ""))
                self.assertNotIn("hidden", err)

    def test_unreadable_repository_is_named_only_when_asked_for(self):
        broken = ruleset(conditions=None)
        pages = [[repo("hidden", ruleset(), broken, isPrivate=True)]]
        for flags, is_shown in (([], False), (["--show-private"], True)):
            with self.subTest(flags):
                status, _, err = run(pages, *flags)
                self.assertEqual(status, 2)
                self.assertEqual("hidden" in err, is_shown)

    def test_read_rejects_a_missing_field_or_a_record_of_another_type(self):
        for record in ({}, [], None, "text"):
            with self.subTest(record), self.assertRaises(audit.AuditError):
                audit.read(record, "total_private_repos")

    def test_gh_error_text_is_withheld_unless_asked_for(self):
        error = "no access: secret-name"
        failed = subprocess.CompletedProcess([], 1, "", error)
        for flags, is_shown in (([], False), (["--show-private"], True)):
            err = io.StringIO()
            with (
                self.subTest(flags),
                mock.patch.object(audit.subprocess, "run", return_value=failed),
                contextlib.redirect_stderr(err),
            ):
                self.assertEqual(audit.main(flags), 2)
                self.assertEqual("secret-name" in err.getvalue(), is_shown)

    def test_require_private_passes_when_all_are_seen(self):
        pages = [[repo("p", ruleset(), isPrivate=True)]]
        status, _, _ = run(pages, "--require-private", private_total=1)
        self.assertEqual(status, 0)


class ApplyAllTest(unittest.TestCase):
    def test_unreadable_repositories_are_all_reported_and_fail(self):
        # On an error, gh prints the response body to stdout and exits 1.
        script = """
            gh() { echo '{"message":"Not Found"}'; return 1; }
            export -f gh
            bash "$0" gone lost
        """
        done = subprocess.run(
            [native_bash(), "-c", script, APPLY_ALL.as_posix()],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(done.stdout.count("unreadable"), 2)
        self.assertNotIn("Not Found", done.stdout)

    def run_listing(self, gh_body):
        """Runs apply-all.sh with no names, on a fake `gh` with this body."""
        script = f"gh() {{ {gh_body}; }}; export -f gh; bash \"$0\""
        return subprocess.run(
            [native_bash(), "-c", script, APPLY_ALL.as_posix()],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_failed_listing_stops_the_script(self):
        done = self.run_listing("echo 'could not resolve owner' >&2; return 1")
        self.assertEqual(done.returncode, 1)
        self.assertIn("could not resolve owner", done.stderr)
        self.assertEqual(done.stdout, "")

    def test_empty_listing_fails(self):
        done = self.run_listing("return 0")
        self.assertEqual(done.returncode, 1)
        self.assertIn("no repositories found in Morrison-Lab", done.stderr)

    def test_listed_repositories_are_checked(self):
        gh_body = 'if [ "$1" = repo ]; then printf "one\\ntwo\\n"; else echo main; fi'
        done = self.run_listing(gh_body)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.count("has: main"), 2)

    def test_a_named_template_is_used_and_an_unnamed_run_lists_the_repositories(self):
        script = """
            gh() {
              case "$*" in
                "repo list"*) printf '%s\\n' one two ;;
              esac
            }
            export -f gh
            bash "$0" mcs=qwt && bash "$0"
        """
        done = subprocess.run(
            [native_bash(), "-c", script, APPLY_ALL.as_posix()],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        rows = [line.split()[:3] for line in done.stdout.splitlines()]
        self.assertIn(["mcs", "qwt", "MISSING"], rows)
        self.assertIn(["one", "-", "MISSING"], rows)
        self.assertIn(["two", "-", "MISSING"], rows)


if __name__ == "__main__":
    unittest.main()
