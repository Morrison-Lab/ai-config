"""Tests for scripts/audit-repeated-mistakes.py on small local repositories."""

import importlib.util
import subprocess
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timezone
from pathlib import Path

SCRIPT = Path(__file__).with_name("audit-repeated-mistakes.py")
SPEC = importlib.util.spec_from_file_location("audit_repeated_mistakes", SCRIPT)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)

# Stands in for gha's runner: reports each file of the diff whose text holds "bad".
RUNNER = '''import subprocess, sys
base = sys.argv[sys.argv.index("--base-ref") + 1]
print("content-checks: 1 check(s) to run")
names = subprocess.run(["git", "diff", "--name-only", base, "HEAD"], capture_output=True, text=True).stdout
hits = [n for n in names.split() if "bad" in open(n).read()]
for n in hits:
    print(f"::error title=check-bad,file={n},line=1::Bad.")
if hits:
    print("::error title=content-checks::1 check(s) failed: check-bad")
sys.exit(bool(hits))
'''
LONG_AGO = 10_000  # days; git on macOS reads a date before 1970 as no limit
NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
CALLER = "on:\n  pull_request:\njobs:\n  c:\n    uses: Morrison-Lab/gha/.github/workflows/content-checks.yml@v3\n"
REVIEW = CALLER.replace("content-checks.yml", "claude-code-review.yml")


def git(where, *args, date="2026-01-01T00:00:00Z"):
    """Runs git in `where` as a made-up author."""
    env = {"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date, "PATH": "/usr/bin:/bin:/usr/local/bin"}
    done = subprocess.run(
        ["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        capture_output=True, encoding="utf-8", errors="replace", check=True, env=env,
    )
    return done.stdout.strip()


class AuditTest(unittest.TestCase):
    """One source repository, `site`, whose second commit holds a mistake."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.site = self.root / "source" / "site"
        self.site.mkdir(parents=True)
        self.gha = self.root / "gha"
        (self.gha / "content-checks").mkdir(parents=True)
        self.runner = self.gha / "content-checks" / "run-content-checks.py"
        self.runner.write_text(RUNNER, encoding="utf-8")
        git(self.site, "init", "-q", "-b", "main")
        git(self.site, "config", "uploadpack.allowAnySHA1InWant", "true")
        self.base = self.commit("page.qmd", "good")
        self.mistake = self.commit("page.qmd", "bad")

    def commit(self, name, text, date="2026-01-01T00:00:00Z"):
        """Commits one file and returns the commit."""
        path = self.site / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        git(self.site, "add", "-A")
        git(self.site, "commit", "-q", "-m", name, date=date)
        return git(self.site, "rev-parse", "HEAD")

    def audit(self, file="page.qmd", says="Bad", commit=None):
        """Runs the audit over the one repository; returns (report text, exit status, unread)."""
        row = {
            "mistake": "A bad page", "repo": "site", "base": self.base,
            "commit": commit or self.mistake, "check": "check-bad", "file": file, "says": says,
        }
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        report, unread, status = audit.audit(
            self.gha, [row], ["site"], 8, work.name, str(self.root / "source")
        )
        return "\n".join(report), status, unread

    def test_a_caught_mistake_is_not_reported(self):
        self.commit(".github/workflows/content-checks.yml", CALLER)
        report, status, unread = self.audit()
        self.assertEqual((status, unread), (0, []), report)

    def test_a_guard_that_went_quiet_is_reported(self):
        self.runner.write_text(RUNNER.replace('"bad" in', '"worse" in'), encoding="utf-8")
        report, status, _ = self.audit()
        self.assertEqual(status, 3)
        self.assertIn("no longer reports site@" + self.mistake[:8], report)

    def test_a_finding_elsewhere_does_not_count_as_caught(self):
        self.assertIn("no longer reports", self.audit(file="other.qmd")[0])
        self.assertIn("no longer reports", self.audit(says="Worse")[0])

    def test_a_check_that_crashes_is_never_a_pass(self):
        crash = 'print("content-checks: 1 check(s) to run")\n' \
            'print("::error title=content-checks::1 check(s) failed: check-bad")\nraise SystemExit(1)\n'
        self.runner.write_text(crash, encoding="utf-8")
        self.assertIn("check-bad failed with no finding", "".join(self.audit()[2]))

    def test_a_check_that_could_not_look_is_never_a_finding(self):
        skip = 'print("content-checks: 1 check(s) to run")\nprint("::warning::Could not diff. Skipping.")\n'
        self.runner.write_text(skip, encoding="utf-8")
        report, status, unread = self.audit()
        self.assertEqual(status, 2)
        self.assertIn("could not look", "".join(unread))
        self.assertNotIn("no longer reports", report)

    def test_a_check_that_crashes_after_a_finding_is_never_a_pass(self):
        self.runner.write_text(RUNNER.replace("sys.exit(", "raise ValueError("), encoding="utf-8")
        self.assertIn("check-bad crashed", "".join(self.audit()[2]))

    def test_one_unread_check_keeps_the_others(self):
        only = 'import sys\nif "check-gone" in sys.argv:\n    sys.exit(2)\n'
        self.runner.write_text(only + RUNNER, encoding="utf-8")
        found, unread, _, _, _ = audit.last_week(
            self.gha, "site", ["check-gone", "check-bad"], LONG_AGO, self.root / "young", str(self.root / "source")
        )
        self.assertEqual((len(found), len(unread)), (1, 1))

    def test_every_way_to_name_the_trigger(self):
        for text, expected in {
            "on:\n  pull_request:\n": True, "on: [push, pull_request]\n": True,
            "on:\n  - pull_request\n": True, "on: pull_request\n": True,
            "on:  # pull_request later\n  push:\n": False, "on:\n  pull_request_target:\n": False,
        }.items():
            self.assertEqual(bool(audit.PULL_REQUEST_RX.search(text)), expected, text)

    def test_a_check_the_settings_turn_off_still_runs(self):
        off = 'import sys\nif "--config" not in sys.argv:\n' \
            '    print("content-checks: 0 check(s) to run")\n' \
            '    print("::notice title=content-checks::turned off by the config: check-bad")\n    sys.exit()\n'
        self.runner.write_text(off + RUNNER, encoding="utf-8")
        self.commit("new.qmd", "bad", date=NOW)
        self.assertIn("at `new.qmd:1`", self.audit()[0])

    def test_a_young_repository_is_read_from_its_first_commit(self):
        where = audit.clone("site", self.root / "young", str(self.root / "source"))
        found, _, _, _, _ = audit.last_week(self.gha, "site", ["check-bad"], LONG_AGO, self.root / "young", "")
        self.assertTrue(where.exists() and found)

    def test_a_repository_with_a_single_commit_is_listed(self):
        new = self.root / "source" / "new"
        subprocess.run(["git", "init", "-q", "-b", "main", str(new)], check=True)
        (new / "page.qmd").write_text("bad", encoding="utf-8")
        git(new, "add", "-A")
        git(new, "commit", "-q", "-m", "first", date=NOW)
        with tempfile.TemporaryDirectory() as folder:
            report, unread, status = audit.audit(self.gha, [], ["new"], 8, folder, str(self.root / "source"))
        self.assertEqual((status, unread), (1, []))
        self.assertIn("single commit, whose files no check here has read\n\n- new", "\n".join(report))

    def test_a_replay_reads_a_commit_on_no_branch(self):
        git(self.site, "checkout", "-q", "-b", "side", self.base)
        side = self.commit("side.qmd", "bad")
        git(self.site, "checkout", "-q", "main")
        git(self.site, "branch", "-q", "-D", "side")
        report, _, unread = self.audit(file="side.qmd", commit=side)
        self.assertFalse(unread, report)
        self.assertNotIn("no longer reports", report)

    def test_what_reached_the_default_branch_this_week_is_reported(self):
        self.commit("new.qmd", "bad", date=NOW)
        report, status, _ = self.audit()
        self.assertEqual(status, 1)
        self.assertIn("site: 1 from `check-bad`, at `new.qmd:1`", report)

    def test_a_repository_that_runs_no_checks_is_listed(self):
        listed = "calls content-checks\n\n- site"
        self.assertIn(listed, self.audit()[0])
        for text in (CALLER.replace("    uses", "    # uses"), CALLER.replace("pull_request", "workflow_dispatch")):
            self.commit(".github/workflows/content-checks.yml", text)
            self.assertIn(listed, self.audit()[0])

    def test_a_review_that_misses_new_pull_requests_is_listed(self):
        self.commit(".github/workflows/content-checks.yml", CALLER)
        self.commit(".github/workflows/review.yml", REVIEW.replace("pull_request", "workflow_dispatch"))
        report, status, _ = self.audit()
        self.assertEqual(status, 1)
        self.assertIn("when a pull request opens\n\n- site", report)
        self.commit(".github/workflows/review.yml", REVIEW)
        self.assertEqual(self.audit()[1], 0)

    def test_which_triggers_review_a_new_pull_request(self):
        def typed(types):
            return REVIEW.replace("pull_request:\n", f"pull_request:\n    # why\n    types:{types}\n")

        for texts, expected in (
            ([], False), ([CALLER], False), ([REVIEW], False),
            ([typed(" [opened, synchronize]")], False), ([typed(" [synchronize, reopened]")], True),
            ([typed("\n      - opened\n      - reopened")], False), ([typed("\n      - labeled")], True),
            ([REVIEW.replace("pull_request", "issue_comment")], True),
            ([REVIEW.replace("pull_request", "issue_comment"), REVIEW], False),
            ([REVIEW.replace("pull_request:", "pull_request:\n    branches: [main]\n    types: [labeled]")], True),
            ([REVIEW.replace("pull_request:", "pull_request: {types: [labeled]}")], True),
            ([REVIEW.replace("pull_request:", "pull_request:\n    branches: [main]")], False),
            ([REVIEW.replace("on:\n  pull_request:", "on: [push, pull_request]")], False),
            ([REVIEW.replace("on:\n  pull_request:", "on: pull_request_target")], True),
            ([typed(" [labeled]").replace("jobs:", "  issue_comment:\n    types: [opened]\njobs:")], True),
        ):
            with self.subTest(texts=texts):
                self.assertEqual(audit.misses_new_prs(texts), expected)

    def test_a_review_workflow_that_is_not_yaml_is_never_a_pass(self):
        self.commit(".github/workflows/review.yml", REVIEW + "a: [\n")
        self.assertIn("not readable YAML", "".join(self.audit()[2]))

    def test_a_workflow_with_the_wrong_shape_is_an_audit_error(self):
        for text, why in (
            ("", "mapping"),
            ("# only a comment\n", "mapping"),
            ("- a\n", "mapping"),
            ("on:\n  pull_request: opened\n", "mapping"),
            ("name: No trigger\n", "has None where"),
            ("on: 5\n", "has 5 where"),
            ("on: [pull_request, 1]\n", "where a list of names"),
            ("on:\n  pull_request: 0\n", "mapping"),
            ("on:\n  pull_request:\n    types: 5\n", "has 5 where"),
            ("on:\n  pull_request:\n    types: [opened, 1]\n", "where a list of names"),
        ):
            with self.subTest(text=text), self.assertRaisesRegex(audit.AuditError, why):
                audit.starts_on_new_prs(text)

    def test_a_runner_that_dies_is_never_a_pass(self):
        self.runner.write_text("import sys; sys.exit(1)", encoding="utf-8")
        report, _, unread = self.audit()
        self.assertTrue(unread)
        self.assertIn("## Not read", report)

    def test_a_missing_repository_is_never_a_pass(self):
        _, why = audit.attempt(lambda: audit.clone("gone", self.root, str(self.root / "source")))
        self.assertIn("failed", why)

    def test_an_unread_part_outranks_a_missed_replay(self):
        quiet = RUNNER.replace('"bad" in', '"worse" in')
        self.runner.write_text(quiet, encoding="utf-8")
        with unittest.mock.patch.object(audit, "last_week", side_effect=audit.AuditError("gone")):
            report, status, _ = self.audit()
        self.assertEqual(status, 2)
        self.assertIn("no longer reports", report)

    def test_long_lists_name_the_first_places(self):
        lines = [f"::error title=check-bad,file=p{i}.qmd,line=2::Bad." for i in range(5)]
        self.assertEqual(
            audit.grouped("site", lines),
            ["site: 5 from `check-bad`, at `p0.qmd:2`, `p1.qmd:2`, `p2.qmd:2`, ..."],
        )

    def add_macros(self):
        """Commits a macros submodule at `shared` to the site, and lets git fetch it."""
        macros = self.root / "source" / "macros"
        macros.mkdir()
        git(macros, "init", "-q", "-b", "main")
        (macros / "macros.qmd").write_text("macros", encoding="utf-8")
        git(macros, "add", "-A")
        git(macros, "commit", "-q", "-m", "macros")
        head = git(macros, "rev-parse", "HEAD")
        (self.site / "shared").mkdir()
        git(self.site, "update-index", "--add", "--cacheinfo", f"160000,{head},shared")
        self.commit(".gitmodules", f'[submodule "shared"]\npath = shared\nurl = {macros}\n')
        # git refuses a submodule from a local folder unless told otherwise
        allowed = unittest.mock.patch.dict("os.environ", {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "protocol.file.allow",
            "GIT_CONFIG_VALUE_0": "always",
        })
        allowed.start()
        self.addCleanup(allowed.stop)

    def test_a_check_of_the_shared_macros_gets_them(self):
        self.add_macros()
        work = self.root / "work"
        git(self.root, "clone", "-q", str(self.site), str(work))
        self.assertTrue(audit.checkout_macros(work))
        self.assertTrue((work / "shared" / "macros.qmd").exists())
        self.assertTrue((work / "latex-macros" / "macros.qmd").exists())

    def test_a_replay_reads_the_shared_macros(self):
        self.commit(".github/workflows/content-checks.yml", CALLER)
        self.add_macros()
        self.base = self.commit("page.qmd", "good")
        self.mistake = self.commit("page.qmd", "bad")
        needs = 'open("latex-macros/macros.qmd").close()\n'
        self.runner.write_text(needs + RUNNER, encoding="utf-8")
        with unittest.mock.patch.object(audit, "NEEDS_MACROS", {"check-bad"}):
            report, status, unread = self.audit()
        self.assertEqual((status, unread), (0, []), report)
        self.assertEqual(self.audit()[1], 2)

    def test_a_settings_file_with_no_submodule_names_no_macros(self):
        (self.site / ".gitmodules").write_text("", encoding="utf-8")
        self.assertFalse(audit.checkout_macros(self.site))

    def test_a_check_of_the_shared_macros_skips_a_site_without_them(self):
        with unittest.mock.patch.object(audit, "NEEDS_MACROS", {"check-bad"}):
            report, status, unread = self.audit()
        self.assertEqual(unread, [])
        self.assertEqual(status, 3)
        self.assertIn("no longer reports", report)

    def test_the_registry_is_well_formed(self):
        for row in audit.read_mistakes(audit.MISTAKES):
            self.assertRegex(row["base"], r"^[0-9a-f]{40}$")
            self.assertRegex(row["commit"], r"^[0-9a-f]{40}$")
            self.assertRegex(row["check"], r"^check-[a-z-]+$")
            self.assertTrue(row["file"] and row["says"] and row["mistake"] and row["repo"])

    def test_a_malformed_row_is_refused(self):
        path = self.root / "mistakes.csv"
        row = "2026-01-01,A bad page,site,a,b,check-bad,page.qmd"
        for end, why in (
            ("", "line 2 has no says"),
            (", ", "line 2 has no says"),
            (',"Bad', "not a readable CSV file"),
            (",Bad, and more", "line 2 has too many cells"),
            ("," + "x" * 200_000, "not a readable CSV file"),
        ):
            with self.subTest(end=end[:20]):
                path.write_text(f"{','.join(audit.COLUMNS)}\n{row}{end}\n", encoding="utf-8")
                with self.assertRaisesRegex(audit.AuditError, why):
                    audit.read_mistakes(path)


if __name__ == "__main__":
    unittest.main()
