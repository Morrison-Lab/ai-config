import json
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import copied_check_runs  # noqa: E402

def default_fetcher(cmd: List[str]) -> str:
    result = subprocess.run(cmd, capture_output=True, encoding="utf-8", check=True)
    return result.stdout

class Review:
    def __init__(self, data: Dict[str, Any]):
        self.state: str = (data.get("state") or "").upper()
        self.submitted_at: str = (data.get("submittedAt") or "")
        self.body: str = (data.get("body") or "")
        self.commit_oid: str = (data.get("commit") or {}).get("oid") or ""
        self.author_login: str = (data.get("author") or {}).get("login") or ""
        self.author_association: str = (data.get("authorAssociation") or "")

class IssueComment:
    def __init__(self, data: Dict[str, Any]):
        self.body: str = (data.get("body") or "")
        self.author_login: str = (data.get("author") or {}).get("login") or ""
        self.created_at: str = (data.get("createdAt") or "")
        self.author_association: str = (data.get("authorAssociation") or "")

class CheckRun:
    def __init__(self, data: Dict[str, Any]):
        self.name: str = (data.get("name") or "")
        self.status: str = (data.get("status") or "")
        self.conclusion: Optional[str] = data.get("conclusion")
        self.html_url: str = (data.get("html_url") or "")
        self.completed_at: str = (data.get("completed_at") or "")
        self.id: Optional[int] = data.get("id")
        # `output.annotations_count` counts warnings and notices too; a
        # `success` conclusion hides them (ai-config#4892).
        self.annotations_count: int = ((data.get("output") or {}).get("annotations_count") or 0)

class ReviewThread:
    def __init__(self, data: Dict[str, Any]):
        self.id: str = data.get("id") or ""
        self.is_resolved: bool = bool(data.get("isResolved", False))
        self.is_outdated: bool = bool(data.get("isOutdated", False))
        self.path: str = data.get("path") or ""
        self.line: Optional[int] = data.get("line")

def extract_request_names(review_requests: Any) -> List[str]:
    """Extract reviewer logins or team slugs from reviewRequests."""
    names = []
    if not review_requests:
        return names
    for r in review_requests:
        if isinstance(r, dict):
            name = r.get("login") or r.get("name") or r.get("slug") or ""
        else:
            name = str(r).strip()
        if name:
            names.append(name)
    return names


class PullRequest:
    def __init__(self, pr_num: str, repo: str, fetcher: Callable[[List[str]], str] = default_fetcher):
        self.pr_num = str(pr_num)
        self.repo = repo
        self._fetcher = fetcher
        self._data = self._fetch_pr_data()
        self._check_runs = None
        self._review_threads = None
        
    def _fetch_pr_data(self) -> Dict[str, Any]:
        # `gh pr view --json` returns ONLY the fields named here, so a
        # property reading an unrequested key gets `None` forever and its
        # consumer silently takes the wrong branch. `isDraft` was added as a
        # property without being added here, which made the draft-detection
        # branch in `check-pr-fully-clean.py` dead code against every real PR
        # while its unit test passed, because the test injected `_data`
        # directly and never went through this call (ai-config#3651 review).
        fields = [
            "headRefOid", "headRefName", "state", "commits",
            "reviewDecision", "reviews", "comments", "reviewRequests",
            "isDraft", "baseRefName", "author", "body",
        ]
        cmd = ["gh", "pr", "view", self.pr_num, "--repo", self.repo, "--json", ",".join(fields)]
        stdout = self._fetcher(cmd)
        return json.loads(stdout)

    @property
    def author(self) -> str:
        author_data = self._data.get("author")
        if isinstance(author_data, dict):
            return author_data.get("login") or ""
        if isinstance(author_data, str):
            return author_data
        return ""

    @property
    def review_requests(self) -> List[Dict[str, Any]]:
        return list(self._data.get("reviewRequests") or [])

    @property
    def pending_review_requests(self) -> List[str]:
        return extract_request_names(self.review_requests)

    @property
    def head_sha(self) -> str:
        return (self._data.get("headRefOid") or "")

    @property
    def branch(self) -> str:
        return (self._data.get("headRefName") or "")

    @property
    def state(self) -> str:
        return (self._data.get("state") or "")

    @property
    def review_decision(self) -> str:
        return self._data.get("reviewDecision") or ""

    @property
    def is_draft(self) -> bool:
        """True when the PR is still a draft.

        Load-bearing for the review check rather than cosmetic: a draft does
        not trigger the `@claude` review workflow, so "no automated review
        found" on a draft is a permanent state rather than a pending one
        (ai-config#3651).
        """
        return bool(self._data.get("isDraft"))

    @property
    def base_ref(self) -> str:
        return (self._data.get("baseRefName") or "")

    @property
    def commit_date(self) -> str:
        commits = (self._data.get("commits") or [])
        if commits:
            return (commits[-1].get("committedDate") or "")
        return ""

    def get_reviews(self) -> List[Review]:
        return [Review(r) for r in (self._data.get("reviews") or [])]

    def get_comments(self) -> List[IssueComment]:
        return [IssueComment(c) for c in (self._data.get("comments") or [])]

    @property
    def review_comments(self) -> List[Dict[str, Any]]:
        if "reviewComments" in self._data:
            return self._data.get("reviewComments") or []
        return self.get_review_comments()

    def get_review_comments(self) -> List[Dict[str, Any]]:
        if not hasattr(self, "_review_comments_data") or self._review_comments_data is None:
            cmd = [
                "gh", "api", f"repos/{self.repo}/pulls/{self.pr_num}/comments",
                "--paginate", "--jq",
                "[.[] | {author: {login: (.user.login // \"\")}, commit_id: (.commit_id // \"\"), original_commit_id: (.original_commit_id // \"\"), createdAt: (.created_at // \"\"), body: (.body // \"\")}]"
            ]
            stdout = self._fetcher(cmd)
            data = []
            for chunk in stdout.strip().split("\n"):
                if chunk.strip():
                    parsed = json.loads(chunk)
                    if isinstance(parsed, list):
                        data.extend(parsed)
                    elif isinstance(parsed, dict):
                        if "comments" in parsed and isinstance(parsed["comments"], list):
                            data.extend(parsed["comments"])
                        else:
                            data.append(parsed)
            self._review_comments_data = data
        return self._review_comments_data

    def get_check_runs(self) -> List[CheckRun]:
        if self._check_runs is None:
            self._check_runs = [CheckRun(cr) for cr in self._all_check_run_data()]
        return self._check_runs

    def _all_check_run_data(self) -> List[Dict[str, Any]]:
        """The head's latest check runs; one a re-run copied keeps its annotations (gha#3126)."""
        return copied_check_runs.restore(
            self._check_run_pages(), self._check_run_pages("filter=all&"))

    def _check_run_pages(self, query: str = "") -> List[Dict[str, Any]]:
        """Every check run on the head, across pages (ai-config#4916).

        One `per_page=100` read drops everything past the first page: gha#1410
        had 148 runs, and the failing one sat on page 2, so the checker printed
        FULLY CLEAN over a red check. Stops on a short page, once `total_count`
        runs are held, or when a page adds nothing new (a fetcher that ignores
        `page=` returns the same list again).
        """
        runs: List[Dict[str, Any]] = []
        seen = set()
        page = 1
        while True:
            path = f"repos/{self.repo}/commits/{self.head_sha}/check-runs?{query}per_page=100&page={page}"
            data = json.loads(self._fetcher(["gh", "api", path]))
            chunk = data.get("check_runs") or []
            new = [cr for cr in chunk if (cr.get("id") or json.dumps(cr, sort_keys=True)) not in seen]
            seen.update(cr.get("id") or json.dumps(cr, sort_keys=True) for cr in new)
            runs.extend(new)
            total = data.get("total_count")
            if not new or len(chunk) < 100 or (isinstance(total, int) and len(runs) >= total):
                return runs
            page += 1

    def get_review_threads(self) -> List[ReviewThread]:
        if self._review_threads is None:
            owner, name = self.repo.split("/", 1)
            query = (
                "query($owner:String!,$name:String!,$n:Int!,$cursor:String){"
                "repository(owner:$owner,name:$name){"
                "pullRequest(number:$n){"
                "reviewThreads(first:100,after:$cursor){"
                "pageInfo{hasNextPage endCursor}"
                "nodes{id isResolved isOutdated path line}"
                "}}}}"
            )
            nodes = []
            cursor = None
            while True:
                cmd = [
                    "gh", "api", "graphql",
                    "-f", f"query={query}",
                    "-F", f"owner={owner}",
                    "-F", f"name={name}",
                    "-F", f"n={self.pr_num}",
                ]
                if cursor:
                    cmd.extend(["-F", f"cursor={cursor}"])
                stdout = self._fetcher(cmd)
                data = json.loads(stdout)
                threads_data = (
                    data.get("data", {})
                    .get("repository", {})
                    .get("pullRequest", {})
                    .get("reviewThreads", {})
                )
                nodes.extend(threads_data.get("nodes") or [])
                page_info = threads_data.get("pageInfo") or {}
                if not page_info.get("hasNextPage"):
                    break
                cursor = page_info.get("endCursor")
                if not cursor:
                    break
            self._review_threads = [ReviewThread(node) for node in nodes]
        return self._review_threads
