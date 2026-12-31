#!/usr/bin/env python3
"""Tests for scripts/lib/merge_blockers.py and the gate that reads it.

ai-config#6398: the fully-clean checker read no merge-order dependency, so a
PR could pass while its prerequisite was still open. The cases that matter
most are the negative ones, because this gate fails in the quiet direction: a
reference it misses, or a read it swallows, reads as "no prerequisite".
So each read failure asserts an error, not an empty list.
"""
import importlib.util
import io
import contextlib
import sys
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "lib"))
import merge_blockers as mb  # noqa: E402
from payload_fetcher import PayloadError, PayloadFetcher  # noqa: E402


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load("checker_mb", "check-pr-fully-clean.py")
builder = _load("builder_mb", "build-pr-payload.py")

REPO = "Morrison-Lab/lds"
passes = 0
failures = 0


def check(name, cond):
    global passes, failures
    if cond:
        passes += 1
        print(f"PASS: {name}")
    else:
        failures += 1
        print(f"FAIL: {name}")


def raises(exc_type, fn, *args):
    try:
        fn(*args)
    except exc_type:
        return True
    return False


def pr_item(number, state, merged=False, repo=REPO):
    return {"state": state,
            "html_url": f"https://github.com/{repo}/pull/{number}",
            "pull_request": {"merged_at": "2026-12-01T00:00:00Z" if merged else None}}


def issue_item(number, state, repo=REPO):
    return {"state": state, "html_url": f"https://github.com/{repo}/issues/{number}"}


def routes_getter(routes):
    """A get_json that answers *routes* and raises on any other path."""
    def get_json(path):
        key = path.split("?", 1)[0]
        if key not in routes:
            raise RuntimeError(f"unexpected read {path}")
        value = routes[key]
        if isinstance(value, Exception):
            raise value
        return value
    return get_json


def blocked_path(repo, number):
    return f"repos/{repo}/issues/{number}/dependencies/blocked_by"


# --- reference parsing ---
refs = mb.refs_in("see #12, Morrison-Lab/pds#565 and "
                  "[#3](https://github.com/Morrison-Lab/mds/pull/3); #12 again", REPO)
check("refs_in: bare, full and URL refs in order, without repeats",
      refs == [(REPO, 12), ("Morrison-Lab/pds", 565), ("Morrison-Lab/mds", 3)])
check("refs_in: an HTML entity &#39; is not a ref", mb.refs_in("it&#39;s", REPO) == [])
check("refs_in: a path segment a/b#4 inside a URL fragment is not doubled",
      mb.refs_in("https://github.com/o/r/issues/4", REPO) == [("o/r", 4)])

# --- alerts ---
body = "\n".join([
    "Intro.",
    "> [!IMPORTANT]",
    "> Merge #12 first.",
    "",
    "> [!IMPORTANT]",
    "> This renames every id.",
    "",
    "> [!NOTE]",
    "> Merge #13 first.",
    "",
    "```",
    "> [!IMPORTANT]",
    "> Merge #14 first.",
    "```",
    "> [!IMPORTANT]",
    "> Lands after Morrison-Lab/pds#565.",
])
alerts = mb.merge_first_alerts(body)
check("alerts: a merge-order IMPORTANT alert is read", "Merge #12 first." in alerts)
check("alerts: an IMPORTANT alert with no merge order is skipped",
      not any("renames" in a for a in alerts))
check("alerts: a NOTE alert is skipped", not any("#13" in a for a in alerts))
check("alerts: an alert inside a code fence is skipped", not any("#14" in a for a in alerts))
check("alerts: 'lands after' wording counts", any("pds#565" in a for a in alerts))
check("alerts: exactly the two merge-order alerts", len(alerts) == 2)

# --- closing keywords ---
check("closing_refs: Closes, fixes: and a URL",
      mb.closing_refs("Closes #6398. fixes: Morrison-Lab/gha#2293\n"
                      "Resolves https://github.com/o/r/issues/9", REPO)
      == [(REPO, 6398), ("Morrison-Lab/gha", 2293), ("o/r", 9)])
check("closing_refs: a closing keyword inside a fence is skipped",
      mb.closing_refs("```\nCloses #5\n```", REPO) == [])
check("closing_refs: 'see #5' is not a closing reference",
      mb.closing_refs("see #5", REPO) == [])

check("closing_refs: a linked ref after a closing keyword counts",
      mb.closing_refs("closes [#3](https://github.com/o/r/issues/3)", REPO) == [("o/r", 3)])


# --- which refs an alert makes prerequisites (the adversarial probes) ---
def prereqs(*lines):
    """The prerequisites the alerts in a body built from *lines* name."""
    return [r for a in mb._alert_texts("\n".join(lines)) for r in mb.alert_prerequisites(a, REPO)]


PDS = "https://github.com/Morrison-Lab/pds/pull/565"
check("alert: a linked ref, whose URL holds dots, is a prerequisite",
      prereqs("> [!IMPORTANT]", f"> Merge [#565]({PDS}) first.") == [("Morrison-Lab/pds", 565)])
check("alert: a bare URL is a prerequisite",
      prereqs("> [!IMPORTANT]", "> Merge https://github.com/a/b/pull/5 first.") == [("a/b", 5)])
check("alert: a repo name with a dot is a prerequisite",
      prereqs("> [!IMPORTANT]", "> Merge o/r.js#5 first.") == [("o/r.js", 5)])
check("alert: a lazy continuation line is read",
      prereqs("> [!IMPORTANT]", "> Merge this only after", "o/x#5 merges.") == [("o/x", 5)])
check("alert: a nested quote is read",
      prereqs("> > [!IMPORTANT]", "> > Merge #5 first.") == [(REPO, 5)])
check("alert: an alert inside a list item is read",
      prereqs("- > [!IMPORTANT]", "  > Merge #5 first.") == [(REPO, 5)])
for wording in ("Requires #5 to be merged.", "Needs #5 merged.",
                "Wait for #5 to merge.", "Prerequisite: #5"):
    check(f"alert: {wording!r} names #5", prereqs("> [!IMPORTANT]", f"> {wording}") == [(REPO, 5)])
check("alert: a ref this PR supersedes is not a prerequisite",
      prereqs("> [!IMPORTANT]", "> Merge this first; it supersedes #5.") == [])
check("alert: a ref to close after merging is not a prerequisite",
      prereqs("> [!IMPORTANT]", "> After this merges, close #5.") == [])
check("alert: a dependent after 'before' is not a prerequisite",
      prereqs("> [!IMPORTANT]", "> Merge this before #7, which is stacked on it.") == [])
check("alert: a ref before 'before' is a prerequisite",
      prereqs("> [!IMPORTANT]", "> Merge #5 before this PR.") == [(REPO, 5)])
for neg in ("Do not merge", "Don't merge", "Never merge", "Do not land this"):
    check(f"alert: a ref after a negated 'before' is a prerequisite ({neg})",
          prereqs("> [!IMPORTANT]", f"> {neg} before #5.") == [(REPO, 5)])
check("alert: a negation after 'before' does not flip it",
      prereqs("> [!IMPORTANT]", "> Merge this before #7, not after it.") == [])
for lead in ("Do not close #3, but merge", "Never mind #3, but merge",
             "Do not close #3 yet merge", "Do not close #3, although merge"):
    check(f"alert: a negation in another sub-clause does not flip 'before' ({lead})",
          (REPO, 7) not in prereqs("> [!IMPORTANT]", f"> {lead} this before #7."))
check("alert: a comma inside the negated sub-clause keeps the flip",
      prereqs("> [!IMPORTANT]",
              "> Do not, under any circumstances, merge before #5.") == [(REPO, 5)])
for interrupted in ("Do not, however, merge before #5.",
                    "Do not, while CI runs, merge before #5.",
                    "Do not merge, yet, before #5."):
    check(f"alert: an interrupter inside the negated sub-clause keeps the flip ({interrupted})",
          prereqs("> [!IMPORTANT]", f"> {interrupted}") == [(REPO, 5)])
check("alert: a ref cited in another sentence is not a prerequisite",
      prereqs("> [!IMPORTANT]", "> Merge this first. See #9 for context.") == [])
check("alert: an alert inside an HTML comment is skipped",
      prereqs("<!--", "> [!IMPORTANT]", "> Merge #5 first.", "-->") == [])
check("alert: an alert in an indented code block is skipped",
      prereqs("Text.", "", "    > [!IMPORTANT]", "    > Merge #5 first.") == [])
check("alert: an indented alert inside a list item is still read",
      prereqs("1. Step", "", "    > [!IMPORTANT]", "    > Merge #5 first.") == [(REPO, 5)])
check("alert: a shorter fence does not close a longer one",
      prereqs("````", "```", "> [!IMPORTANT]", "> Merge #5 first.", "````") == [])
check("alert: an alert after a long fence closes is read",
      prereqs("````", "```", "````", "> [!IMPORTANT]", "> Merge #5 first.") == [(REPO, 5)])
check("alert: a fence line with trailing text does not close",
      prereqs("```", "``` x", "> [!IMPORTANT]", "> Merge #5 first.", "```") == [])
check("alert: a heading after an alert does not continue it",
      prereqs("> [!IMPORTANT]", "> This renames ids.", "## Merge #9 first") == [])

# --- blocking_reason ---
check("blocking_reason: open blocks", mb.blocking_reason(issue_item(1, "open")) == "is open")
check("blocking_reason: a merged PR clears",
      mb.blocking_reason(pr_item(1, "closed", merged=True)) is None)
check("blocking_reason: a PR closed unmerged blocks",
      "never landed" in (mb.blocking_reason(pr_item(1, "closed")) or ""))
check("blocking_reason: a closed issue clears", mb.blocking_reason(issue_item(1, "closed")) is None)
check("blocking_reason: no state raises",
      raises(mb.MergeBlockersError, mb.blocking_reason, {"html_url": "x"}))

# --- find_open_blockers ---
pr_body = "\n".join([
    "Closes #9.",
    "",
    "> [!IMPORTANT]",
    "> Merge #5 and Morrison-Lab/pds#7 first; this PR is #100.",
])
routes = {
    f"repos/{REPO}/pulls/100": {"body": pr_body},
    blocked_path(REPO, 100): [issue_item(9, "open")],
    blocked_path(REPO, 9): [issue_item(10, "open"), pr_item(11, "closed", merged=True)],
    f"repos/{REPO}/issues/5": pr_item(5, "open"),
    "repos/Morrison-Lab/pds/issues/7": pr_item(7, "closed", merged=True, repo="Morrison-Lab/pds"),
}
found = mb.find_open_blockers(REPO, 100, routes_getter(routes))
check("find: an open PR named in the alert blocks", any("#5 " in m and "is open" in m for m in found))
check("find: a merged PR named in the alert clears", not any("pds#7" in m for m in found))
check("find: the PR's own number in its alert is skipped", not any("#100 " in m for m in found))
check("find: a blocked-by issue this PR closes is skipped", not any(f"{REPO}#9 " in m for m in found))
check("find: an open blocker of a closed issue blocks",
      any(f"{REPO}#10 " in m and "which this PR closes" in m for m in found))
check("find: exactly the two open prerequisites", len(found) == 2)
check("find: a message says how to clear it", all("merge it first" in m for m in found))

clean_routes = {f"repos/{REPO}/pulls/1": {"body": None}, blocked_path(REPO, 1): []}
check("find: a PR with no body and no relationships is clear",
      mb.find_open_blockers(REPO, 1, routes_getter(clean_routes)) == [])



def labelled(*names):
    pull = {"body": None, "labels": [{"name": n} for n in names]}
    return mb.find_open_blockers(REPO, 1, routes_getter({**clean_routes, f"repos/{REPO}/pulls/1": pull}))


for name in ("hold", "Hold", "on hold", "do-not-merge", "Do Not Merge", "dont-merge", "don't merge",
             "blocked", "WIP"):
    found = labelled("P2", name)
    check(f"hold: the label '{name}' blocks", len(found) == 1 and f"'{name}'" in found[0])
check("hold: other labels, and gha's hold-slide, do not block",
      labelled("hold-slide", "P2", "work in progress", "household") == [])
both = mb.find_open_blockers(REPO, 100, routes_getter(
    {**routes, f"repos/{REPO}/pulls/100": {**routes[f"repos/{REPO}/pulls/100"], "labels": [{"name": "hold"}]}}))
check("hold: a hold label and two open prerequisites are all reported",
      len(both) == 3 and sum("'hold'" in m for m in both) == 1)
check("hold: labels that are not a list of names raise",
      raises(mb.MergeBlockersError, mb.find_open_blockers, REPO, 1,
             routes_getter({**clean_routes, f"repos/{REPO}/pulls/1": {"body": None, "labels": ["hold"]}})))

failing = dict(clean_routes)
failing[blocked_path(REPO, 1)] = RuntimeError("HTTP 404")
check("find: a failed blocked-by read raises, not passes",
      raises(mb.MergeBlockersError, mb.find_open_blockers, REPO, 1, routes_getter(failing)))
bad_shape = dict(clean_routes)
bad_shape[blocked_path(REPO, 1)] = {"message": "Not Found"}
check("find: a blocked-by read that is not a list raises",
      raises(mb.MergeBlockersError, mb.find_open_blockers, REPO, 1, routes_getter(bad_shape)))
no_url = dict(clean_routes)
no_url[blocked_path(REPO, 1)] = [{"state": "open"}]
check("find: a blocked-by entry with no html_url raises",
      raises(mb.MergeBlockersError, mb.find_open_blockers, REPO, 1, routes_getter(no_url)))
alert_fail = {f"repos/{REPO}/pulls/2": {"body": "> [!IMPORTANT]\n> Merge #3 first."},
              blocked_path(REPO, 2): [],
              f"repos/{REPO}/issues/3": RuntimeError("HTTP 500")}
check("find: a failed read of an alert's ref raises",
      raises(mb.MergeBlockersError, mb.find_open_blockers, REPO, 2, routes_getter(alert_fail)))


# --- the checker's gate ---
class FakePR:
    repo = REPO
    pr_num = "100"


def gate(payload=None, live=None):
    checker._FETCHER = PayloadFetcher(payload) if payload is not None else None
    try:
        with patch.object(checker, "_gh_api_json", side_effect=live or routes_getter(routes)), \
                contextlib.redirect_stdout(io.StringIO()):
            return checker.check_merge_blockers(FakePR())
    finally:
        checker._FETCHER = None


ok, issues = gate()
check("gate: live reads find the open prerequisites and block", not ok and len(issues) == 2)
with contextlib.redirect_stderr(io.StringIO()) as err:
    exited = raises(SystemExit, gate, None, routes_getter(failing))
check("gate: a failed live read exits 2 like a payload failure, not 1",
      exited and "unchecked" in err.getvalue())
ok, issues = gate(payload={"merge_blockers": []})
check("gate: an empty payload list is clear", ok and issues == [])
ok, issues = gate(payload={"merge_blockers": ["Prerequisite PR x is open"]})
check("gate: a payload message blocks", not ok and issues == ["Prerequisite PR x is open"])
check("gate: a payload recording a failed read is refused (exit 2 path)",
      raises(PayloadError, gate, {"merge_blockers": {"error": "HTTP 403"}}))
check("gate: a malformed payload value is refused",
      raises(PayloadError, gate, {"merge_blockers": "none"}))
check("gate: a payload built before the check is refused, not read live",
      raises(PayloadError, gate, {"pr": {}}))
with patch.object(checker, "run_cmd", side_effect=['[[{"a": 1}], [{"a": 2}]]']) as run:
    pages = checker._gh_api_json("repos/o/r/issues/1/dependencies/blocked_by?per_page=100")
check("gate: a list read is paginated and its pages flattened",
      pages == [{"a": 1}, {"a": 2}] and "--paginate" in run.call_args[0][0])


# --- other open PRs on the same issue (ai-config#7863) ---
def pull(number, title="t", body=""):
    return {"number": number, "title": title, "body": body}


def notes(*others, body="Closes #5", payload=None, live=None):
    pulls = [pull(100, body=body), *others]
    checker._FETCHER = PayloadFetcher(payload) if payload is not None else None
    getter = live or routes_getter({f"repos/{REPO}/pulls": pulls})
    try:
        with patch.object(checker, "_gh_api_json", side_effect=getter):
            return checker.same_issue_pr_notes(FakePR())
    finally:
        checker._FETCHER = None


found = notes(pull(7, body="Refs #5"), pull(8, title="Part 2 of #5"), pull(9, body="Refs #6"))
check("same issue: another open PR naming the closed issue is noted, by body or title",
      len(found) == 2 and f"{REPO}#7 " in found[0] and f"{REPO}#8 " in found[1])
check("same issue: every message is a note, so none blocks",
      all(note.startswith("NOTE: ") for note in found))
check("same issue: the PR itself is not listed, and one that closes nothing has none",
      notes() == [] and notes(pull(7, body="Refs #5"), body="Refs #5") == [])
check("same issue: the same number in another repository is a different issue",
      notes(pull(7, body="Refs other/repo#5")) == [])
check("same issue: a PR with an empty body is read as naming nothing",
      notes(pull(7, body=None)) == [])
check("same issue: a number inside a code block is not a mention",
      notes(pull(7, body="```\n#5\n```")) == [])
check("same issue: a payload's notes are passed on, and an empty list is clear",
      notes(payload={"same_issue_prs": ["NOTE: x"]}) == ["NOTE: x"]
      and notes(payload={"same_issue_prs": []}) == [])
check("same issue: a payload message can never block",
      notes(payload={"same_issue_prs": ["x"]}) == ["NOTE: x"])
for case, unread in (
        ("a payload built before the check says it did not look", notes(payload={})),
        ("a malformed payload value says it did not look", notes(payload={"same_issue_prs": [5]})),
        ("a failed read is a note, not a pass", notes(live=routes_getter({}))),
        ("a list without this PR is a note, not a pass",
         notes(live=routes_getter({f"repos/{REPO}/pulls": []})))):
    check(f"same issue: {case}", len(unread) == 1 and "were not looked for" in unread[0])


# --- build-pr-payload ---
def fake_rest_get(path, token, envelope=None):
    # rest_get appends per_page itself, so the builder must strip the query.
    if "?" in path:
        raise AssertionError(f"query string passed to rest_get: {path}")
    return routes_getter({"/" + k: v for k, v in routes.items()})(path)


with patch.object(builder, "rest_get", side_effect=fake_rest_get):
    recorded = builder.fetch_merge_blockers(REPO, 100, "t")
check("builder: records the open prerequisites, with the query string stripped",
      isinstance(recorded, list) and len(recorded) == 2)
with patch.object(builder, "rest_get", side_effect=RuntimeError("HTTP 502")):
    recorded = builder.fetch_merge_blockers(REPO, 100, "t")
check("builder: a failed read is recorded as an error, not as no prerequisites",
      isinstance(recorded, dict) and "HTTP 502" in recorded.get("error", ""))


def built_notes(open_pulls):
    """The same-issue notes fetch_payload records for PR 7, given the open-PR read."""
    def rest_get(path, token, envelope=None):
        if path == f"/repos/{REPO}/pulls/7":
            return {"number": 7, "state": "open", "changed_files": 0, "commits": 0,
                    "head": {"sha": "a" * 40, "ref": "h"}, "base": {"sha": "b" * 40, "ref": "main"}}
        if path == f"/repos/{REPO}/pulls":  # exact, so an unstripped query finds no pull request
            return open_pulls()
        return [] if envelope or not path.startswith(f"/repos/{REPO}/compare/") else {}

    with patch.object(builder, "rest_get", side_effect=rest_get), \
            patch.object(builder, "fetch_actions_runs", return_value={}), \
            patch.object(builder, "fetch_review_threads", return_value=[]):
        return builder.fetch_payload(REPO, 7, "t")["same_issue_prs"]


def failed_read():
    raise RuntimeError("HTTP 502")


recorded = built_notes(lambda: [{"number": 7, "title": "", "body": "Closes #5"},
                                {"number": 8, "title": "Part of #5", "body": ""}])
check("builder: the payload records another open PR on the same issue",
      len(recorded) == 1 and f"{REPO}#8" in recorded[0])
recorded = built_notes(failed_read)
check("builder: a failed read of the open PRs is recorded as a note",
      len(recorded) == 1 and "were not looked for" in recorded[0] and "HTTP 502" in recorded[0])

print(f"\n{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
