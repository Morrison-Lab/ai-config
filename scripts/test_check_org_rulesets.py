"""Tests for scripts/check-org-rulesets.py on fixture API responses."""

import contextlib
import importlib.util
import io
import os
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


PROTECTING = ("deletion", "non_fast_forward")


def repo(name, *rules, **changes):
    """Builds a public repository on `main`, with any field replaced.

    `rules` are the types in force on its default branch.
    """
    default = {
        "name": name,
        "private": False,
        "archived": False,
        "fork": False,
        "default_branch": "main",
        "rules": [{"type": rule} for rule in rules],
    }
    return {**default, **changes}


def fake_api(pages, org="Morrison-Lab", **changes):
    """Builds a stand-in for `gh_json` that serves fixture pages."""
    repos = [record for page in pages for record in page if record]
    n_public = sum(not record["private"] for record in repos)
    organization = {"public_repos": n_public, **changes}
    rules = {
        f"repos/{org}/{record['name']}/rules/branches/main?per_page=100":
            record["rules"]
        for record in repos
    }

    def api(_what, *args):
        if args == (f"orgs/{org}",):
            return organization
        paginate, slurp, endpoint = args
        assert (paginate, slurp) == ("--paginate", "--slurp")
        if endpoint == f"orgs/{org}/repos?per_page=100":
            return pages
        return [rules[endpoint]]

    return api


def run_main(args, api):
    """Runs the check; returns (status, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = audit.main(args, api=api)
    return status, out.getvalue(), err.getvalue()


def run(pages, *args, **changes):
    """Runs the check on fixture pages; `changes` go to `fake_api`."""
    api = fake_api(pages, **changes)
    return run_main(args, api)


class AuditTest(unittest.TestCase):
    def test_all_protected_across_pages(self):
        pages = [[repo("a", *PROTECTING)], [repo("b", *PROTECTING, "update")]]
        status, out, _ = run(pages)
        self.assertEqual(status, 0)
        self.assertIn("Examined 2 repositories (2 public, 0 private); 0", out)

    def test_repository_without_both_rules_fails(self):
        fix = "apply-all.sh --org Morrison-Lab --apply <name>`"
        for rules in ([], ["deletion", "pull_request"], ["non_fast_forward"]):
            with self.subTest(rules):
                pages = [[repo("a", *PROTECTING)], [repo("bare", *rules)]]
                status, out, _ = run(pages)
                self.assertEqual(status, 1)
                self.assertIn("- bare\n", out)
                self.assertIn("\n\nFix: `", out)
                self.assertIn(fix, out)

    def test_another_organization(self):
        status, out, _ = run([[repo("bare")]], "--org", "other", org="other")
        self.assertEqual(status, 1)
        self.assertIn("apply-all.sh --org other --apply <name>`", out)

    def test_rules_on_a_later_page_count(self):
        pages = [[{"type": "deletion"}], [{"type": "non_fast_forward"}]]
        record = repo("a")
        self.assertTrue(audit.is_protected("org", record, lambda *_: pages))

    def test_branch_name_is_escaped(self):
        api = mock.Mock(return_value=[[]])
        audit.is_protected("org", repo("a", default_branch="release/1#x"), api)
        endpoint = api.call_args.args[-1]
        expected = "repos/org/a/rules/branches/release%2F1%23x?per_page=100"
        self.assertEqual(endpoint, expected)

    def test_archived_and_forked_repositories_are_out_of_scope(self):
        archived = repo("old", archived=True)
        fork = repo("fork", fork=True)
        status, out, _ = run([[repo("a", *PROTECTING), archived, fork]])
        self.assertEqual(status, 0)
        self.assertIn("Examined 1 repositories", out)

    def test_private_name_is_withheld_unless_asked_for(self):
        pages = [[repo("secret-name", private=True), repo("open-name")]]
        status, out, err = run(pages)
        self.assertEqual(status, 1)
        self.assertNotIn("secret-name", out + err)
        self.assertIn("- 1 private (names withheld", out)
        self.assertIn("- open-name", out)
        _, shown, _ = run(pages, "--show-private")
        self.assertIn("- secret-name", shown)

    def test_incomplete_read_gives_no_verdict(self):
        protected = repo("a", *PROTECTING)
        private = repo("hidden", *PROTECTING, private=True)
        archived = repo("old", private=True, archived=True)
        fork = repo("fork", private=True, fork=True)
        results = {
            "misses public": run([[protected]], public_repos=2),
            "sees more than exist": run([[protected]], public_repos=0),
            "lists one twice": run([[protected], [protected]]),
            "nothing visible": run([[]]),
            "no pages": run([]),
            "unreadable repository": run([[protected, None]]),
            "unknown public count": run([[protected]], public_repos=None),
            "misses private": run(
                [[private, protected, archived, fork]], "--min-private", "2"
            ),
        }
        for case, (status, out, err) in results.items():
            with self.subTest(case):
                self.assertEqual((status, out), (2, ""))
                self.assertIn("no verdict", err)
                self.assertNotIn("hidden", err)

    def test_enough_private_repositories_pass(self):
        pages = [[repo("p", *PROTECTING, private=True)]]
        for flags in ([], ["--min-private", "1"]):
            with self.subTest(flags):
                status, out, _ = run(pages, *flags)
                self.assertEqual(status, 0)
                self.assertIn("(0 public, 1 private)", out)

    def test_unreadable_field_gives_no_verdict(self):
        broken = [
            repo("hidden", private=None),
            repo("hidden", archived=None),
            repo("hidden", fork=None),
            repo("hidden", default_branch=None),
            repo("hidden", *PROTECTING, None),
            repo("hidden", rules=[None]),
        ]
        for record in broken:
            with self.subTest(record):
                status, out, err = run([[record]])
                self.assertEqual((status, out), (2, ""))
                self.assertNotIn("hidden", err)

    def test_answer_that_is_not_a_list_gives_no_verdict(self):
        for answer in (None, {}, [], [None], [{}], [[], None]):
            with self.subTest(answer), self.assertRaises(audit.AuditError):
                audit.is_protected("org", repo("a"), lambda *_, a=answer: a)

    def test_unreadable_repository_is_named_only_when_asked_for(self):
        pages = [[repo("hidden", rules=[None], private=True)]]
        for flags, is_shown in (([], False), (["--show-private"], True)):
            with self.subTest(flags):
                status, _, err = run(pages, *flags)
                self.assertEqual(status, 2)
                self.assertEqual("hidden" in err, is_shown)

    def test_refused_rules_read_names_the_repository_only_when_asked_for(self):
        pages = [[repo("hidden", private=True)]]
        serve = fake_api(pages)
        error = "gh: no access to hidden (HTTP 403)"
        refused = subprocess.CompletedProcess([], 1, "", error)

        def api(what, *args):
            read = audit.gh_json if "/rules/" in args[-1] else serve
            return read(what, *args)

        with mock.patch.object(audit.subprocess, "run", return_value=refused):
            status, out, err = run_main([], api)
            shown_status, _, shown = run_main(["--show-private"], api)
        self.assertEqual((status, shown_status), (2, 2))
        self.assertIn("cannot read a default branch's rules (HTTP 403)", err)
        self.assertNotIn("hidden", out + err)
        self.assertIn("Repository: hidden\n" + error, shown)

    def test_read_rejects_a_missing_field_or_a_record_of_another_type(self):
        for record in ({}, [], None, "text"):
            with self.subTest(record), self.assertRaises(audit.AuditError):
                audit.read(record, "public_repos")

    def test_gh_error_shows_its_status_but_not_its_text(self):
        cases = [
            ("gh: no access to secret-name (HTTP 403)", "list (HTTP 403)"),
            ("secret-name: connection reset", "list (gh exit status 1)"),
        ]
        for error, expected in cases:
            failed = subprocess.CompletedProcess([], 1, "", error)
            fail = mock.patch.object(
                audit.subprocess, "run", return_value=failed
            )
            for flags, is_shown in (([], False), (["--show-private"], True)):
                err = io.StringIO()
                with (
                    self.subTest(error, flags=flags),
                    fail,
                    contextlib.redirect_stderr(err),
                ):
                    self.assertEqual(audit.main(flags), 2)
                    self.assertIn(expected, err.getvalue())
                    self.assertEqual("secret-name" in err.getvalue(), is_shown)

    def test_output_that_is_not_json_gives_no_verdict(self):
        for output in ("", "<html>secret-name</html>"):
            done = subprocess.CompletedProcess([], 0, output, "")
            with (
                self.subTest(output),
                mock.patch.object(audit.subprocess, "run", return_value=done),
            ):
                status, out, err = run_main([], audit.gh_json)
                self.assertEqual((status, out), (2, ""))
                self.assertIn("no JSON for the repository list", err)
                self.assertNotIn("secret-name", err)

    def test_no_verdict_reaches_the_process_exit_status(self):
        done = subprocess.run(
            [sys.executable, str(SCRIPT)],
            env={**os.environ, "PATH": ""},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("no verdict: cannot run gh", done.stderr)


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
