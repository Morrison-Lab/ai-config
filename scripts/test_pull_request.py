import json
import unittest
from unittest.mock import patch, MagicMock
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.lib.pull_request import PullRequest, Review, IssueComment, CheckRun, ReviewThread

class TestFetchedFieldPlumbing(unittest.TestCase):
    """Every property reading `_data` must have its key REQUESTED from `gh`.

    `gh pr view --json a,b` returns only `a` and `b`, so a property reading an
    unrequested key gets `None` forever and its consumer silently takes the
    wrong branch. That is how `is_draft` shipped inert: the property existed,
    `isDraft` was not in the field list, and the unit test for the consumer
    injected `_data` directly and so never exercised this path at all
    (ai-config#3651 review).

    The fetcher below mimics `gh`'s filtering rather than returning a fixed
    dict, so a property whose key is not requested fails here instead of
    passing on a mock that is more generous than the real command.
    """

    SERVER_SIDE = {
        "headRefOid": "abc", "headRefName": "b", "state": "OPEN",
        "commits": [], "reviewDecision": "", "reviews": [], "comments": [],
        "reviewRequests": [], "isDraft": True, "author": {"login": "dependabot[bot]"},
    }

    def _filtering_fetcher(self, requested):
        def fetch(cmd):
            self.assertIn("--json", cmd, "the fetch must go through --json")
            names = cmd[cmd.index("--json") + 1].split(",")
            requested.extend(names)
            return json.dumps({k: v for k, v in self.SERVER_SIDE.items()
                               if k in names})
        return fetch

    def test_is_draft_survives_the_gh_field_filter(self):
        requested = []
        pr = PullRequest("1", "o/r", fetcher=self._filtering_fetcher(requested))
        self.assertIn("isDraft", requested,
                      "isDraft must be in the --json field list, or is_draft "
                      "reads None for every real PR")
        self.assertTrue(pr.is_draft,
                        "a draft PR must read as a draft after a real fetch")

    def test_author_survives_the_gh_field_filter(self):
        requested = []
        pr = PullRequest("1", "o/r", fetcher=self._filtering_fetcher(requested))
        self.assertIn("author", requested,
                      "author must be in the --json field list, or author "
                      "reads empty for every real PR")
        self.assertEqual(pr.author, "dependabot[bot]",
                         "author must read the login after a real fetch")

    def test_a_ready_pr_reads_as_ready(self):
        self.SERVER_SIDE = dict(self.SERVER_SIDE, isDraft=False)
        pr = PullRequest("1", "o/r", fetcher=self._filtering_fetcher([]))
        self.assertFalse(pr.is_draft)


class TestPullRequest(unittest.TestCase):
    def setUp(self):
        self.mock_data = {
            "headRefOid": "abcd123",
            "headRefName": "feat/test-branch",
            "state": "OPEN",
            "author": {"login": "octocat"},
            "commits": [{"committedDate": "2023-10-01T12:00:00Z"}],
            "reviewDecision": "CHANGES_REQUESTED",
            "reviews": [
                {"state": "CHANGES_REQUESTED", "author": {"login": "octocat"}, "submittedAt": "2023-10-02T12:00:00Z"}
            ],
            "comments": [
                {"body": "Looks good", "author": {"login": "friend"}, "createdAt": "2023-10-03T12:00:00Z"}
            ],
            "reviewRequests": [
                {"login": "copilot-pull-request-reviewer"}
            ]
        }
        self.mock_check_runs_data = {
            "check_runs": [
                {"name": "test", "status": "completed", "conclusion": "success", "html_url": "http://example.com/test"}
            ]
        }

    @patch('subprocess.run')
    def test_pull_request_initialization(self, mock_run):
        mock_run.return_value.stdout = '{"headRefOid": "abcd123"}'
        pr = PullRequest("123", "owner/repo")
        self.assertEqual(pr.head_sha, "abcd123")
        mock_run.assert_called_once()

    @patch.object(PullRequest, '_fetch_pr_data')
    def test_properties(self, mock_fetch):
        mock_fetch.return_value = self.mock_data
        pr = PullRequest("123", "owner/repo")
        
        self.assertEqual(pr.head_sha, "abcd123")
        self.assertEqual(pr.branch, "feat/test-branch")
        self.assertEqual(pr.state, "OPEN")
        self.assertEqual(pr.review_decision, "CHANGES_REQUESTED")
        self.assertEqual(pr.commit_date, "2023-10-01T12:00:00Z")
        self.assertEqual(pr.review_requests, [{"login": "copilot-pull-request-reviewer"}])
        self.assertEqual(pr.pending_review_requests, ["copilot-pull-request-reviewer"])
        
        reviews = pr.get_reviews()
        self.assertEqual(len(reviews), 1)
        self.assertEqual(reviews[0].state, "CHANGES_REQUESTED")
        self.assertEqual(reviews[0].author_login, "octocat")
        
        comments = pr.get_comments()
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0].body, "Looks good")
        
    @patch('subprocess.run')
    @patch.object(PullRequest, '_fetch_pr_data')
    def test_get_check_runs(self, mock_fetch, mock_run):
        mock_fetch.return_value = self.mock_data
        mock_run.return_value.stdout = '{"check_runs": [{"name": "test", "status": "completed", "conclusion": "success"}]}'
        
        pr = PullRequest("123", "owner/repo")
        runs = pr.get_check_runs()
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0].name, "test")
        self.assertEqual(runs[0].status, "completed")
        self.assertEqual(runs[0].conclusion, "success")
        # Once for the latest check runs, and once for those of older attempts.
        self.assertEqual(mock_run.call_count, 2)

    @patch('subprocess.run')
    @patch.object(PullRequest, '_fetch_pr_data')
    def test_get_review_threads(self, mock_fetch, mock_run):
        mock_fetch.return_value = self.mock_data
        graphql_resp = json.dumps({
            "data": {
                "repository": {
                    "pullRequest": {
                        "reviewThreads": {
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                            "nodes": [
                                {
                                    "id": "thread_1",
                                    "isResolved": False,
                                    "isOutdated": False,
                                    "path": "src/main.py",
                                    "line": 42
                                },
                                {
                                    "id": "thread_2",
                                    "isResolved": True,
                                    "isOutdated": True,
                                    "path": "src/utils.py",
                                    "line": None
                                }
                            ]
                        }
                    }
                }
            }
        })
        mock_run.return_value.stdout = graphql_resp

        pr = PullRequest("123", "owner/repo")
        threads = pr.get_review_threads()
        self.assertEqual(len(threads), 2)
        self.assertEqual(threads[0].id, "thread_1")
        self.assertFalse(threads[0].is_resolved)
        self.assertFalse(threads[0].is_outdated)
        self.assertEqual(threads[0].path, "src/main.py")
        self.assertEqual(threads[0].line, 42)

        self.assertEqual(threads[1].id, "thread_2")
        self.assertTrue(threads[1].is_resolved)
        self.assertTrue(threads[1].is_outdated)
        self.assertEqual(threads[1].path, "src/utils.py")
        self.assertIsNone(threads[1].line)

    @patch('subprocess.run')
    @patch.object(PullRequest, '_fetch_pr_data')
    def test_get_review_threads_pagination(self, mock_fetch, mock_run):
        mock_fetch.return_value = self.mock_data
        page1 = json.dumps({
            "data": {
                "repository": {
                    "pullRequest": {
                        "reviewThreads": {
                            "pageInfo": {"hasNextPage": True, "endCursor": "cur1"},
                            "nodes": [{"id": "t1", "isResolved": True, "isOutdated": False, "path": "a.py", "line": 1}]
                        }
                    }
                }
            }
        })
        page2 = json.dumps({
            "data": {
                "repository": {
                    "pullRequest": {
                        "reviewThreads": {
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                            "nodes": [{"id": "t2", "isResolved": False, "isOutdated": True, "path": "b.py", "line": 2}]
                        }
                    }
                }
            }
        })
        mock_run.side_effect = [MagicMock(stdout=page1), MagicMock(stdout=page2)]

        pr = PullRequest("123", "owner/repo")
        threads = pr.get_review_threads()
        self.assertEqual(len(threads), 2)
        self.assertEqual(threads[0].id, "t1")
        self.assertEqual(threads[1].id, "t2")
        self.assertEqual(mock_run.call_count, 2)
        # Verify second call included cursor
        second_cmd = mock_run.call_args_list[1][0][0]
        self.assertIn("-F", second_cmd)
        self.assertIn("cursor=cur1", second_cmd)

    @patch('subprocess.run')
    @patch.object(PullRequest, '_fetch_pr_data')
    def test_get_review_comments(self, mock_fetch, mock_run):
        mock_fetch.return_value = self.mock_data
        comments_json = json.dumps([
            {
                "author": {"login": "copilot-pull-request-reviewer"},
                "commit_id": "abcd123",
                "original_commit_id": "abcd123"
            }
        ])
        mock_run.return_value = MagicMock(stdout=comments_json)

        pr = PullRequest("123", "owner/repo")
        comments = pr.get_review_comments()
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0]["author"]["login"], "copilot-pull-request-reviewer")
        self.assertEqual(comments[0]["commit_id"], "abcd123")

        # Caching check
        comments_again = pr.get_review_comments()
        self.assertIs(comments, comments_again)
        mock_run.assert_called_once()

    @patch.object(PullRequest, '_fetch_pr_data')
    def test_get_review_comments_fetch_failure_propagates(self, mock_fetch):
        mock_fetch.return_value = self.mock_data
        def failing_fetcher(cmd):
            raise RuntimeError("API rate limit exceeded")

        pr = PullRequest("123", "owner/repo", fetcher=failing_fetcher)
        with self.assertRaises(RuntimeError) as ctx:
            pr.get_review_comments()
        self.assertIn("API rate limit exceeded", str(ctx.exception))


class TestCheckRunPagination(unittest.TestCase):
    """A head with more than 100 check runs is read across pages (ai-config#4916).

    gha#1410 head 76cf6f92 had 148 runs; the failing `one-function-per-file`
    run was on page 2, and a single `per_page=100` read printed FULLY CLEAN.
    """

    @staticmethod
    def _runs(first, last, failing=None):
        return [
            {"id": i, "name": f"job-{i}", "status": "completed",
             "conclusion": "failure" if i == failing else "success"}
            for i in range(first, last + 1)
        ]

    def _pr(self, fetcher):
        with patch.object(PullRequest, "_fetch_pr_data", return_value={"headRefOid": "abc"}):
            return PullRequest("1", "o/r", fetcher=fetcher)

    def test_a_failing_run_on_page_two_is_read(self):
        pages = {1: self._runs(1, 100), 2: self._runs(101, 148, failing=148)}
        calls = []

        def fetcher(cmd):
            calls.append(cmd[-1])
            page = int(cmd[-1].rsplit("page=", 1)[1])
            return json.dumps({"total_count": 148, "check_runs": pages.get(page, [])})

        runs = self._pr(fetcher).get_check_runs()
        self.assertEqual(len(runs), 148)
        self.assertEqual([r.name for r in runs if r.conclusion == "failure"], ["job-148"])
        self.assertEqual(len(calls), 4)  # two pages for each of the two listings

    def test_a_fetcher_that_ignores_the_page_does_not_loop(self):
        everything = self._runs(1, 148, failing=148)
        calls = []

        def fetcher(cmd):
            calls.append(cmd[-1])
            return json.dumps({"check_runs": everything})

        runs = self._pr(fetcher).get_check_runs()
        self.assertEqual(len(runs), 148)
        self.assertEqual(len(calls), 4)  # two pages for each of the two listings

    def test_a_single_short_page_makes_one_call_per_listing(self):
        calls = []

        def fetcher(cmd):
            calls.append(cmd[-1])
            return json.dumps({"total_count": 3, "check_runs": self._runs(1, 3)})

        self.assertEqual(len(self._pr(fetcher).get_check_runs()), 3)
        self.assertEqual(["filter=all" in c for c in calls], [False, True])

    def test_a_job_that_a_rerun_copied_keeps_its_annotations(self):
        url = "https://github.com/o/r/actions/runs/5/job/1"
        old = {"id": 1, "name": "a", "started_at": "T1", "html_url": url, "output": {"annotations_count": 2}}
        copy = {**old, "id": 9, "output": {"annotations_count": 0}}

        def fetcher(cmd):
            return json.dumps({"check_runs": [old, copy] if "filter=all" in cmd[-1] else [copy]})

        self.assertEqual([(r.id, r.annotations_count) for r in self._pr(fetcher).get_check_runs()], [(1, 2)])


if __name__ == '__main__':
    unittest.main()
