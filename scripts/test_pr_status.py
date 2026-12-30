#!/usr/bin/env python3
"""Regression tests for pr-status.py (ai-config#6694).

Every test runs offline: `gather` takes its REST reader as an argument, so a
dict of canned answers stands in for `gh api`. The review reductions carry
the skill's own measured traps as fixtures: a COMMENTED round that must not
clear a CHANGES_REQUESTED, a DISMISSED round that must, a second reviewer's
LGTM that must not hide the first reviewer's review, and a review that
predates the head.
"""
import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

spec = importlib.util.spec_from_file_location("pr_status", Path(__file__).parent / "pr-status.py")
pr_status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pr_status)

passes = 0
failures = 0


def check(name, condition):
    global passes, failures
    if condition:
        print(f"PASS: {name}")
        passes += 1
    else:
        print(f"FAIL: {name}")
        failures += 1


HEAD = "abc1234def5678abc1234def5678abc1234def56"
OLD = "0123456789abcdef0123456789abcdef01234567"


def review(login, state, at, commit=HEAD, kind="User", body=""):
    return {"user": {"login": login, "type": kind}, "state": state, "submitted_at": at,
            "commit_id": commit, "body": body, "html_url": f"https://x/{login}/{at}"}


# --- blocking_reviewers -----------------------------------------------------

check("COMMENTED after CHANGES_REQUESTED still blocks",
      pr_status.blocking_reviewers([
          review("ann", "CHANGES_REQUESTED", "2026-01-01T00:00:00Z"),
          review("ann", "COMMENTED", "2026-01-02T00:00:00Z"),
      ]) == ["ann"])
check("DISMISSED after CHANGES_REQUESTED clears it",
      pr_status.blocking_reviewers([
          review("ann", "CHANGES_REQUESTED", "2026-01-01T00:00:00Z"),
          review("ann", "DISMISSED", "2026-01-02T00:00:00Z"),
      ]) == [])
check("APPROVED after CHANGES_REQUESTED clears it",
      pr_status.blocking_reviewers([
          review("ann", "CHANGES_REQUESTED", "2026-01-01T00:00:00Z"),
          review("ann", "APPROVED", "2026-01-02T00:00:00Z"),
      ]) == [])
check("another reviewer's APPROVED does not clear a CHANGES_REQUESTED",
      pr_status.blocking_reviewers([
          review("ann", "CHANGES_REQUESTED", "2026-01-01T00:00:00Z"),
          review("bob", "APPROVED", "2026-01-02T00:00:00Z"),
      ]) == ["ann"])

# --- human_reviews_at_head --------------------------------------------------

humans = pr_status.human_reviews_at_head([
    review("ann", "COMMENTED", "2026-01-01T00:00:00Z", body="\n\nFinding: x is wrong"),
    review("bob", "COMMENTED", "2026-01-02T00:00:00Z", body="LGTM"),
    review("cat", "COMMENTED", "2026-01-02T00:00:00Z", commit=OLD),
    review("dan", "DISMISSED", "2026-01-02T00:00:00Z"),
    review("copilot-pull-request-reviewer[bot]", "COMMENTED", "2026-01-03T00:00:00Z", kind="Bot"),
], HEAD)
check("one entry per human reviewer at the head; bots, old heads and dismissals dropped",
      [h["login"] for h in humans] == ["ann", "bob"])
check("a later LGTM from bob does not hide ann's review",
      humans[0]["first_line"] == "Finding: x is wrong")

# --- review_currency --------------------------------------------------------

bot = {"created_at": "2026-01-02T00:00:00Z", "body": "Reviewed commit `abc1234`."}
check("names a head prefix and postdates the commit: current",
      pr_status.review_currency(bot, HEAD, "2026-01-01T00:00:00Z") == "current")
check("posted before the head commit: stale",
      pr_status.review_currency(bot, HEAD, "2026-01-03T00:00:00Z") == "stale")
check("names only another SHA: unverified",
      pr_status.review_currency({"created_at": "2026-01-02T00:00:00Z", "body": "commit 0123456"},
                                HEAD, "2026-01-01T00:00:00Z") == "unverified")
check("an all-digit run id is not read as a SHA",
      pr_status.review_currency({"created_at": "2026-01-02T00:00:00Z", "body": "runs/1234567890"},
                                "1234567890" + HEAD[10:], "2026-01-01T00:00:00Z") == "unverified")
check("no review: none", pr_status.review_currency(None, HEAD, "") == "none")

# --- latest_bot_review --------------------------------------------------------

comments = [
    {"user": {"login": "github-actions[bot]"}, "created_at": "2026-01-01T00:00:00Z",
     "body": "**Claude finished review** round 1"},
    {"user": {"login": "github-actions[bot]"}, "created_at": "2026-01-03T00:00:00Z",
     "body": "Cost: $0.40"},
    {"user": {"login": "d-morrison"}, "created_at": "2026-01-04T00:00:00Z",
     "body": "**Claude finished review** quoted by a person"},
    {"user": {"login": "github-actions[bot]"}, "created_at": "2026-01-02T00:00:00Z",
     "body": "**Claude finished review** round 2"},
]
picked = pr_status.latest_bot_review(comments)
check("the newest bot comment carrying a review marker, not a cost note or a person's quote",
      picked is not None and picked["body"].endswith("round 2"))

# --- comment_reviews ----------------------------------------------------------

FOOTER = "\n\n_Posted by Claude Code (AI agent) --- not written by a human._"
CLAUDE = "**Claude finished review** of abc1234"


def comment(login, body, at="2026-01-02T00:00:00Z", kind="User"):
    return {"user": {"login": login, "type": kind}, "body": body, "created_at": at,
            "html_url": f"https://x/{login}/{at}"}


def report(opening, sha=HEAD):
    return f"{opening}\n\n### Findings\n\nNone.\n\n### Verdict: Ready for merge\n\nReviewed-Commit: {sha}{FOOTER}"


def reviewer_of(login, body):
    return pr_status.comment_reviewer(comment(login, body), HEAD)


check("comment_reviewer: a bot's review is named for its marker, not its shared login",
      reviewer_of("github-actions[bot]", CLAUDE) == "Claude")
check("comment_reviewer: a bot's cost note is no review",
      reviewer_of("github-actions[bot]", "Cost: $0.40") == "")
check("comment_reviewer: a self-review under a person's login names the separate reviewer",
      reviewer_of("ann", report("## Adversarial review at abc1234")) == "separate reviewer, via ann")
check("comment_reviewer: the payload can name the separate reviewer",
      reviewer_of("ann", report('## Review\n\n<!-- review-data:\n{"schema_version": "1.0", '
                                '"reviewer": "adversarial-reviewer", "verdict": "CLEAN", "findings": []}\n-->'))
      == "separate reviewer, via ann")
check("comment_reviewer: a report that names no reviewer says so",
      reviewer_of("ann", report("## Review")) == "posted by ann, reviewer not named")
check("comment_reviewer: a cross-harness heading names its harness and model",
      reviewer_of("ann", report(f"## Cross-harness review (OpenCode opencode-go/kimi-k3) of {HEAD}"))
      == "OpenCode opencode-go/kimi-k3, via ann")
check("comment_reviewer: a payload can name any reviewer, with table characters removed",
      reviewer_of("ann", report('## Review\n\n<!-- review-data:\n{"schema_version": "1.0", '
                                '"reviewer": "open|code [x](y)", "verdict": "CLEAN", "findings": []}\n-->'))
      == "open code x y, via ann")
check("comment_reviewer: a cross-harness heading below another heading is read, model in a code span",
      reviewer_of("ann", report(f"### Antigravity agent report\n\n### Cross-harness review (Gemini via `agy` 1.3) at {HEAD[:7]}"))
      == "Gemini via agy 1.3, via ann")
check("comment_reviewer: a cross-harness heading quoted in a fence names no one",
      reviewer_of("ann", report("## Review\n\n```\n## Cross-harness review (OpenCode x) of abc1234\n```"))
      == "posted by ann, reviewer not named")
check("comment_reviewer: a plain not-clean review counts, as it does for the merge check",
      reviewer_of("ann", "### Verdict\n\nNeeds more work: the parser drops the last row.")
      == "posted by ann, reviewer not named")
check("comment_reviewer: a plain clean review that names its commit counts",
      reviewer_of("ann", f"Independent review of head {HEAD}\n\nVerdict: clean")
      == "posted by ann, reviewer not named")
check("comment_reviewer: a plain clean remark that names no commit does not count",
      reviewer_of("ann", "Verdict: clean") == "")
REPLY = "Re the round-2 review:\n\n- **Blocking, `parse.py:21`** -- rebutted. The line already breaks after the comma."
FOOTER = "\n\n_Posted by Claude Code (AI agent) --- not written by a human._"
check("comment_reviewer: an agent's reply that quotes a blocking label is not a review",
      reviewer_of("ann", REPLY + FOOTER) == "")
check("comment_reviewer: the same text without the agent's footer counts, as in the merge check",
      reviewer_of("ann", REPLY) == "posted by ann, reviewer not named")
OPENED = "\n\n### Verdict\n\nNeeds more work: the parser drops the last row."
for kind, text in (
    ("a disposition summary", f"## {pr_status.CHECKER.ARD_DISPOSITION_PHRASE}" + OPENED),
    ("a rebuttal record", f"Rebuttals for model `kimi-k3` on head {HEAD[:7]}:\n\n- **Finding 1** -- rebutted." + OPENED + FOOTER),
    ("an answer to Copilot", f"Copilot findings answered on {HEAD[:7]}:\n\n- Row 1: kept." + OPENED + "\n" + FOOTER),
):
    check(f"comment_reviewer: {kind} that quotes a verdict is not a review", reviewer_of("ann", text) == "")
check("comment_reviewer: the quoted verdict alone would count",
      reviewer_of("ann", OPENED) == "posted by ann, reviewer not named")
two = pr_status.comment_reviews(
    [comment("ann", report(f"## Cross-harness review (OpenCode kimi-k3) of {HEAD}"), "2026-01-02T00:00:00Z"),
     comment("ann", report(f"## Cross-harness review (Antigravity agy CLI) of {HEAD}"), "2026-01-03T00:00:00Z")],
    HEAD, "2026-01-01T00:00:00Z")
check("comment_reviews: two named reviewers under one login keep a row each",
      [r["reviewer"] for r in two] == ["Antigravity agy CLI, via ann", "OpenCode kimi-k3, via ann"])
check("comment_reviewer: a relayed cross-model review keeps its model",
      reviewer_of("ann", report("Cross-model review by OpenCode Go, model `kimi-k3`, of head abc1234:"))
      == "relay:kimi-k3")
for body in ("I ran an adversarial review; nothing found.",
             "Quoting:\n\n```\n### Verdict: Ready for merge\n\nReviewed-Commit: abc1234\n```",
             CLAUDE):
    check(f"comment_reviewer: a person's {body[:24]!r} is no review", reviewer_of("ann", body) == "")

rows = pr_status.comment_reviews([
    comment("github-actions[bot]", "**Claude finished review** round 1", "2026-01-01T00:00:00Z", "Bot"),
    comment("github-actions[bot]", CLAUDE, "2026-01-03T00:00:00Z", "Bot"),
    comment("ann", report("## Adversarial review", OLD), "2026-01-04T00:00:00Z"),
    comment("ann", "Thanks.", "2026-01-05T00:00:00Z"),
], HEAD, "2026-01-02T00:00:00Z")
check("comment_reviews: one row per reviewer, its newest, newest first",
      [(r["reviewer"], r["created_at"][:10]) for r in rows]
      == [("separate reviewer, via ann", "2026-01-04"), ("Claude", "2026-01-03")])
check("comment_reviews: a review of another commit stays unverified beside a current one",
      [r["currency"] for r in rows] == ["unverified", "current"])

# --- ci_summary ---------------------------------------------------------------

ci = pr_status.ci_summary(
    [
        {"name": "validate", "status": "completed", "conclusion": "success"},
        {"name": "validate", "status": "completed", "conclusion": "cancelled"},
        {"name": "lint", "status": "completed", "conclusion": "cancelled"},
        {"name": "tests", "status": "completed", "conclusion": "failure"},
        {"name": "review / claude-review", "status": "in_progress", "conclusion": None},
        {"name": "docs", "status": "completed", "conclusion": "skipped"},
    ],
    [{"context": "preview", "state": "pending"}, {"context": "legacy", "state": "error"}],
)
check("a cancelled run superseded by a same-name success is not failing",
      "validate" not in ci["failing"])
check("a cancelled run with no success, a failure and an error status are failing",
      ci["failing"] == ["legacy", "lint", "tests"])
check("pending check runs and statuses are pending; skipped is neither",
      ci["pending"] == ["preview", "review / claude-review"])
check("a pending run named review is an in-flight review",
      ci["reviewing"] == ["review / claude-review"])

# --- thread_counts --------------------------------------------------------------


def raising(*_args):
    raise pr_status.StatusError("no route")


ccr = pr_status.thread_counts(
    lambda path: [{"resolved": False, "outdated": False}, {"resolved": False, "outdated": True},
                  {"resolved": True, "outdated": False}],
    raising, "o/r", 1)
check("CCR route: unresolved current and outdated threads counted apart",
      (ccr["open"], ccr["outdated"], ccr["error"]) == (1, 1, None))
gql = pr_status.thread_counts(
    raising,
    lambda repo, n: {"data": {"repository": {"pullRequest": {"reviewThreads": {
        "totalCount": 150, "nodes": [{"isResolved": True, "isOutdated": False}]}}}}},
    "o/r", 1)
check("GraphQL fallback: a full first page is reported as capped",
      gql["open"] == 0 and gql["capped"] is True)
none = pr_status.thread_counts(raising, raising, "o/r", 1)
check("both routes failing is an error, never zero open threads",
      none["open"] is None and none["error"])
check("the error keeps both routes' reasons",
      none["error"].count("no route") == 2)

# --- next_step ------------------------------------------------------------------


def base_status(**over):
    s = {
        "state": "OPEN", "draft": False, "blocking": [], "behind_by": 0, "number": 7, "repo": "o/r",
        "ci": {"failing": [], "pending": [], "reviewing": []},
        "threads": {"open": 0, "outdated": 0, "capped": False, "error": None},
        "ai_review": {"currency": "current"}, "human_reviews": [], "bot_reviews": [],
        "review_requested_at": "", "in_scope": True,
    }
    s.update(over)
    return s


check("merged routes to post-merge", pr_status.next_step(base_status(state="MERGED")).startswith("Merged"))
check("draft outranks a human block",
      pr_status.next_step(base_status(draft=True, blocking=["ann"])).startswith("Draft"))
check("a human block outranks failing CI",
      pr_status.next_step(base_status(blocking=["ann"], ci={"failing": ["t"], "pending": [], "reviewing": []}))
      == "Blocked on human changes (ann)")
check("behind base outranks failing CI",
      pr_status.next_step(base_status(behind_by=3, ci={"failing": ["t"], "pending": [], "reviewing": []}))
      .startswith("Resolve conflicts / Sync main (3"))
check("failing CI outranks open threads",
      pr_status.next_step(base_status(ci={"failing": ["t"], "pending": [], "reviewing": []},
                                      threads={"open": 2, "outdated": 0, "capped": False, "error": None}))
      == "Fix CI (t)")
check("open threads named with their count",
      pr_status.next_step(base_status(threads={"open": 2, "outdated": 0, "capped": False, "error": None}))
      == "Resolve inline threads (2 open)")
check("unreadable threads never fall through to ready",
      pr_status.next_step(base_status(threads={"open": None, "outdated": None, "capped": False, "error": "x"}))
      .startswith("Confirm thread state"))
check("an in-flight review outranks plain pending CI",
      pr_status.next_step(base_status(ci={"failing": [], "pending": ["a", "review"], "reviewing": ["review"]}))
      .startswith("In-flight AI review"))
check("pending CI waits",
      pr_status.next_step(base_status(ci={"failing": [], "pending": ["a"], "reviewing": []})) == "Wait for CI (a)")
check("a review asked for after an unverified one reads as in flight",
      pr_status.next_step(base_status(
          ai_review={"currency": "unverified"},
          review_requested_at="T9")).startswith("In-flight AI review"))
check("no verified verdict at head asks to confirm the review",
      pr_status.next_step(base_status(ai_review={"currency": "unverified"})).startswith("Confirm review"))
check("nothing mechanical left hands off to the checker, never to ready",
      "check-pr-fully-clean.py" in pr_status.next_step(base_status())
      and "Ready" not in pr_status.next_step(base_status()))

NONE = {"currency": "none"}
PENDING = {"failing": [], "pending": ["validate"], "reviewing": []}
START = "Start the automated review (none at head)"
check("an unverified review is confirmed before waiting for CI",
      pr_status.next_step(base_status(ai_review={"currency": "unverified"}, ci=PENDING))
      .startswith("Confirm review"))
for name, blocker in [
        ("a person's block", {"blocking": ["ann"]}),
        ("a branch behind main", {"behind_by": 3}),
        ("an open thread", {"threads": {"open": 1, "outdated": 0, "capped": False, "error": None}})]:
    check(f"{name} comes before starting a review",
          pr_status.next_step(base_status(ai_review=NONE, **blocker)) != START)
check("no review at head: start one", pr_status.next_step(base_status(ai_review=NONE)) == START)
check("a person's review does not stand in for the automated one",
      pr_status.next_step(base_status(ai_review=NONE, human_reviews=[{"login": "ann"}])) == START)
check("a stale review is no review of the head",
      pr_status.next_step(base_status(ai_review={"currency": "stale"})) == START)
check("a missing review does not wait for CI",
      pr_status.next_step(base_status(ai_review=NONE, ci=PENDING)) == START)
check("a draft starts no review",
      pr_status.next_step(base_status(ai_review=NONE, draft=True)).startswith("Draft"))
check("a review run on the head is in flight, so none is started",
      pr_status.next_step(base_status(ai_review=NONE, ci={
          "failing": [], "pending": ["review / review"], "reviewing": ["review / review"]}))
      .startswith("In-flight AI review"))
check("a review asked for by comment is in flight too",
      pr_status.next_step(base_status(ai_review=NONE, review_requested_at="T1"))
      == "In-flight AI review (asked for by comment at T1)")
check("a newer request outranks a review already at the head",
      pr_status.next_step(base_status(review_requested_at="T1"))
      == "In-flight AI review (asked for by comment at T1)")
check("out of scope: report, start nothing",
      "out of scope" in pr_status.next_step(base_status(ai_review=NONE, in_scope=False)))
check("scope unknown: start nothing",
      "scope unknown" in pr_status.next_step(base_status(ai_review=NONE, in_scope=None)))
check("a bot's formal review at head is an automated review",
      "check-pr-fully-clean.py" in pr_status.next_step(base_status(ai_review=NONE, bot_reviews=["copilot"])))

check("in_scope: the author", pr_status.in_scope("ann", [], ["ann"]) is True)
check("in_scope: an assignee", pr_status.in_scope("bob", ["cat", "ann"], ["ann"]) is True)
check("in_scope: the Actions app, whoever asks", pr_status.in_scope("github-actions[bot]", [], []) is True)
check("in_scope: someone else's PR", pr_status.in_scope("bob", ["cat"], ["ann"]) is False)
check("in_scope: unknown user is unknown, not in scope", pr_status.in_scope("bob", [], []) is None)

check("bot_reviews_at_head: only a bot's live review of the head", pr_status.bot_reviews_at_head([
    review("copilot[bot]", "COMMENTED", "T", kind="Bot"),
    review("old[bot]", "COMMENTED", "T", kind="Bot", commit=OLD),
    review("gone[bot]", "DISMISSED", "T", kind="Bot"),
    review("ann", "COMMENTED", "T"),
], HEAD) == ["copilot[bot]"])


out_of_quota = dict(review("copilot[bot]", "COMMENTED", "T", kind="Bot"),
                    body="Copilot was unable to review this pull request because the user who "
                         "requested the review has reached their quota limit.")
check("bot_reviews_at_head: an out-of-quota notice is no review",
      pr_status.bot_reviews_at_head([out_of_quota], HEAD) == [])


def asked(at, body="/review", association="MEMBER", login="ann"):
    return {"created_at": at, "body": body, "author_association": association, "user": {"login": login}}


check("review_requested_at: the newest request after the head",
      pr_status.review_requested_at([asked("T2"), asked("T3", "@claude review again")], "T1", None) == "T3")
check("review_requested_at: a request before the head is spent",
      pr_status.review_requested_at([asked("T1")], "T2", None) == "")
check("review_requested_at: a request the review answered is spent",
      pr_status.review_requested_at([asked("T2")], "T1", {"created_at": "T3"}) == "")
check("review_requested_at: prose that mentions /review asks for nothing",
      pr_status.review_requested_at([asked("T2", "I posted /review"), asked("T2", "/reviewers")], "T1", None) == "")
check("review_requested_at: forms the /review workflow ignores ask for nothing",
      pr_status.review_requested_at(
          [asked("T2", "/review, please"), asked("T2", "/review-again"), asked("T2", " /review")],
          "T1", None) == "")
check("review_requested_at: /review with text after it asks",
      pr_status.review_requested_at([asked("T2", "/review the new hook")], "T1", None) == "T2")
for body in ("@Claude, please re-review.", "@claude re-review", "Fixed both.\n\n@claude review this again, thanks"):
    check(f"review_requested_at: {body!r} asks",
          pr_status.review_requested_at([asked("T2", body)], "T1", None) == "T2")
for body in ("@claude review the parser and fix the test", "Please @claude review this", "Done.\n/review"):
    check(f"review_requested_at: {body!r} is no review request",
          pr_status.review_requested_at([asked("T2", body)], "T1", None) == "")
for shape, body in [("a code span", "Post `@claude review`"),
                    ("a code fence", "Post this:\n```\n@claude review\n```"),
                    ("a quoted line", "> @claude review\n\nWhy twice?")]:
    check(f"review_requested_at: `@claude review` in {shape} asks for nothing",
          pr_status.review_requested_at([asked("T2", body)], "T1", None) == "")
for body in ("/review", "@claude review"):
    check(f"review_requested_at: {body} from a passer-by starts nothing",
          pr_status.review_requested_at([asked("T2", body, association="NONE")], "T1", None) == "")
check("review_requested_at: /review from claude[bot] asks",
      pr_status.review_requested_at([asked("T2", association="NONE", login="claude[bot]")], "T1", None) == "T2")
check("review_requested_at: @claude review from claude[bot] starts nothing",
      pr_status.review_requested_at(
          [asked("T2", "@claude review", association="NONE", login="claude[bot]")], "T1", None) == "")
check("in_scope: a PR the user named, whoever wrote it",
      pr_status.in_scope("bob", [], ["ann"], asked=True) is True)
check("in_scope: a PR the user excluded, even their own",
      pr_status.in_scope("ann", [], ["ann"], asked=False) is False)
check("in_scope: logins compare without case",
      pr_status.in_scope("Ann", [], ["ann"]) is True)
check("in_scope: any of several --me logins counts",
      pr_status.in_scope("bob", ["ann2"], ["ann", "ann2"]) is True)

clean = {"requested_reviewers": [], "ai_review": {"currency": "current"}, "bot_reviews": []}
check("self-authored PR is self-merged once clean",
      pr_status.if_clean(dict(clean, author="ann"), ["ann"]) == "Ready for self-merge")
check("external PR with no reviewer requested asks for one",
      pr_status.if_clean(dict(clean, author="bob"), ["ann"]) == "Request human review")

# --- gather, end to end over canned REST answers ----------------------------------

answers = {
    "repos/o/r/pulls/7": {"html_url": "u", "title": "t", "state": "open", "merged_at": None,
                          "draft": False, "user": {"login": "bob"},
                          "head": {"sha": HEAD, "ref": "feat"}, "base": {"ref": "main"},
                          "assignees": [{"login": "cat"}],
                          "requested_reviewers": [{"login": "ann"}], "requested_teams": []},
    f"repos/o/r/commits/{HEAD}": {"commit": {"committer": {"date": "2026-01-01T00:00:00Z"}}},
    "repos/o/r/issues/7/comments?per_page=100&page=1": [
        {"user": {"login": "github-actions[bot]"}, "created_at": "2026-01-02T00:00:00Z",
         "html_url": "c", "body": "**Claude finished review** of abc1234"}],
    "repos/o/r/pulls/7/reviews?per_page=100&page=1": [],
    f"repos/o/r/commits/{HEAD}/check-runs?per_page=100&page=1": {"check_runs": [
        {"name": "validate", "status": "completed", "conclusion": "success"}]},
    f"repos/o/r/commits/{HEAD}/status": {"statuses": []},
    "repos/o/r/pulls/7/ccr/review_threads": [],
    f"repos/o/r/compare/main...{HEAD}": {"behind_by": 0},
}
calls = []


def fake_api(path):
    calls.append(path)
    if path not in answers:
        raise pr_status.StatusError(f"unexpected read {path}")
    return answers[path]


status = pr_status.gather(fake_api, raising, "o/r", 7)
status["next_step"] = pr_status.next_step(status)
check("gather: current bot review, green CI, no threads -> hand off to the checker",
      status["ai_review"]["currency"] == "current"
      and status["next_step"].startswith("Read every listed review body"))
check("gather: scope read from the assignees",
      pr_status.gather(fake_api, raising, "o/r", 7, ["cat"])["in_scope"] is True
      and pr_status.gather(fake_api, raising, "o/r", 7, ["zed"])["in_scope"] is False)
page = "repos/o/r/issues/7/comments?per_page=100&page=1"
with_self_review = dict(answers, **{page: answers[page] + [
    comment("ann", report("## Adversarial review"), "2026-01-03T00:00:00Z")]})
seen = pr_status.gather(lambda p: with_self_review[p], raising, "o/r", 7)
seen["next_step"] = pr_status.next_step(seen)
seen["if_clean"] = pr_status.if_clean(seen, [])
shown = pr_status.render(seen)
check("render: the verdict cell and the reading list both name every reviewer",
      "Claude: [Current (SHA matches head)](c)" in shown
      and "separate reviewer, via ann: [Current (SHA matches head)]" in shown
      and "  - Claude 2026" in shown and "  - separate reviewer, via ann 2026" in shown)
only_self = dict(answers, **{page: [comment("ann", report("## Adversarial review"))]})
check("gather: a self-review does not stand in for the automated review",
      pr_status.next_step(pr_status.gather(lambda p: only_self[p], raising, "o/r", 7, ["cat"])) == START)
check("gather: requested reviewers carried through", status["requested_reviewers"] == ["ann"])
check("gather: every read is a REST route, none is graphql",
      all(not c.startswith("graphql") for c in calls))

merged = dict(answers["repos/o/r/pulls/7"], merged_at="2026-01-05T00:00:00Z", state="closed")
calls.clear()
status = pr_status.gather(lambda p: merged if p == "repos/o/r/pulls/7" else fake_api(p), raising, "o/r", 7)
check("gather: a merged PR stops after the PR read", status["state"] == "MERGED" and calls == [])

print(f"\n{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
