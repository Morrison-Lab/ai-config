#!/usr/bin/env python3
"""Tests for scripts/lib/review_claims.py, scripts/review-claim.py and the gate that reads them.

ai-config#4850. The gate fails in the quiet direction, so the cases that hold
a merge come with the cases that must not hold it: an old head, a done or
expired claim, a passer-by, a quoted marker.
"""
import contextlib
import importlib.util
import io
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "lib"))
import review_claims as rc  # noqa: E402


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load("checker_rc", "check-pr-fully-clean.py")
cli = _load("review_claim_cli", "review-claim.py")

HEAD, OLD = "a" * 40, "b" * 40
NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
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


def comment(body, at="2026-12-30T11:30:00Z", login="ann", association="OWNER"):
    return rc.Comment(at, body, login, association)


def held(*comments, head=HEAD):
    return [claim.claim_id for claim in rc.open_claims(list(comments), head, NOW)]


ID = "1f2e3d4c"
START = cli.start_body(ID, HEAD, "GLM 5.3 via OpenCode")
DONE = cli.done_body(ID)

check("a claim on the head holds", held(comment(START)) == [ID])
check("a done comment ends it", held(comment(START), comment(DONE)) == [])
check("a review that carries the done marker ends it",
      held(comment(START), comment(f"### Verdict\nClean\n\n{rc.done_marker(ID)}\n")) == [])
check("another claim's done marker does not",
      held(comment(START), comment(rc.done_marker("0" * 8))) == [ID])
check("a claim on an older head does not hold", held(comment(START), head=OLD) == [])
check("a claim two hours old has expired", held(comment(START, at="2026-12-30T10:00:00Z")) == [])
check("a claim one second younger holds", held(comment(START, at="2026-12-30T10:00:01Z")) == [ID])
# REST adds "[bot]" to an app's login, and `gh pr view` (GraphQL) does not.
for app in ("claude[bot]", "claude", "github-actions", "copilot-pull-request-reviewer"):
    check(f"a claim by the app {app} holds",
          held(comment(START, login=app, association="NONE")) == [ID])
    check(f"a done marker by the app {app} ends a claim",
          held(comment(START), comment(DONE, login=app, association="CONTRIBUTOR")) == [])
check("a passer-by cannot hold a merge", held(comment(START, association="NONE")) == [])
check("a passer-by cannot end a claim",
      held(comment(START), comment(DONE, association="CONTRIBUTOR")) == [ID])
check("a quoted marker claims nothing", held(comment("> " + rc.claim_marker(ID, HEAD))) == [])
check("a marker inside a sentence claims nothing",
      held(comment(f"Post `{rc.claim_marker(ID, HEAD)}` first.")) == [])
check("a marker in a code fence claims nothing",
      held(comment(f"```\n{rc.claim_marker(ID, HEAD)}\n```\n")) == [])
check("a done marker in a code fence ends nothing",
      held(comment(START), comment(f"```\n{rc.done_marker(ID)}\n```\n")) == [ID])
check("nor does one in a fence that never closes",
      held(comment(START), comment(f"```text\n{rc.done_marker(ID)}\n")) == [ID])
check("CRLF line ends are read",
      held(comment(START.replace("\n", "\r\n"))) == [ID])
check("two claims both hold, oldest first",
      held(comment(rc.claim_marker("2" * 8, HEAD), at="2026-12-30T11:45:00Z"), comment(START))
      == [ID, "2" * 8])
try:
    held(comment(START, at="soon"))
    check("an unreadable time raises", False)
except ValueError:
    check("an unreadable time raises", True)


# --- the gate ----------------------------------------------------------------------

def gate(*comments, reviews=()):
    listed = [SimpleNamespace(created_at=c.created_at, body=c.body, author_login=c.login,
                              author_association=c.association) for c in comments]
    formal = [SimpleNamespace(submitted_at=c.created_at, body=c.body, author_login=c.login,
                              author_association=c.association) for c in reviews]
    return checker.check_review_claims(SimpleNamespace(
        head_sha=HEAD, get_comments=lambda: listed, get_reviews=lambda: formal))


now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
issues = gate(comment(START, at=now))
check("gate: a live claim blocks and is named",
      len(issues) == 1 and ID in issues[0] and not issues[0].startswith("NOTE: "))
check("gate: a formal review with the done marker ends the claim",
      gate(comment(START, at=now), reviews=[comment("Clean.\n\n" + rc.done_marker(ID), at=now)]) == [])
check("gate: no claim, no issue", gate(comment("Looks good.", at=now)) == [])
check("gate: an unreadable time blocks", len(gate(comment(START, at="soon"))) == 1)
for name, body in (("start", START), ("done", DONE)):
    check(f"gate: the {name} comment reads as no verdict",
          checker.classify_verdict(body, author="ann") == checker.classify_verdict("Hello.", author="ann"))

# --- the command ---------------------------------------------------------------------

posts = []


def fake_api(path, payload=None):
    if "/comments?" in path:
        return [{"body": body} for _, body in posts]
    if payload is None:
        return {"head": {"sha": HEAD}}
    posts.append((path, payload["body"]))
    return {"html_url": "https://example.test/c"}


out = io.StringIO()
with patch.object(cli, "gh_api", fake_api), contextlib.redirect_stdout(out):
    cli.main(["start", "7", "-R", "o/r", "--by", "GLM"])
claim_id = out.getvalue().split("id: ")[1].split("\n")[0]
check("start posts a claim on the live head that the gate reads",
      posts[0][0] == "repos/o/r/issues/7/comments" and held(comment(posts[0][1])) == [claim_id])
with patch.object(cli, "gh_api", fake_api), contextlib.redirect_stdout(io.StringIO()):
    cli.main(["done", "7", "-R", "o/r", "--id", claim_id])
check("done ends it", held(comment(posts[0][1]), comment(posts[1][1])) == [])
with patch.object(cli, "gh_api", fake_api):
    try:
        cli.main(["done", "7", "-R", "o/r", "--id", "0" * 8])
        check("done on an id nobody claimed is refused", False)
    except SystemExit as exc:
        check("done on an id nobody claimed is refused", "no claim" in str(exc.code) and len(posts) == 2)
with patch.dict("os.environ", {"AGENT_NAME": "Codex"}):
    check("the footer names the agent that posts", "Posted by Codex (AI agent)" in cli.done_body(ID))
for argv in (["start", "7", "-R", "o/r"], ["done", "7", "-R", "o/r"], ["done", "7", "-R", "o/r", "--id", "x"]):
    with patch.object(cli, "gh_api", fake_api), contextlib.redirect_stderr(io.StringIO()):
        try:
            cli.main(argv)
            check(f"{argv} is refused", False)
        except SystemExit as exc:
            check(f"{argv} is refused", exc.code == 2 and len(posts) == 2)

print(f"\n{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
