#!/usr/bin/env python3
"""Test suite for plugins/ai-config/enforce-mwc-review-gate.py.

Exercises the pure `evaluate()` decision function with synthetic PR states,
plus the command-matching and fetch paths in `main()` via stdin/stdout
capture with a mocked `gh`. Includes a regression case reproducing the
state of Lacaedemon/sparta#1427 at merge time (Morrison-Lab/ai-config#2676):
zero formal reviews, a "Needs more work" verdict comment, and a later
demo-diff bot comment that the old gate mistook for the review.
"""
import collections
import importlib.util
import inspect
import io
import json
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

# Stay offline: no amwr marker read (ai-config#3946, step 3). The off
# switch only takes an amwr grant away; the amwr tests patch repo_amwr.
os.environ["AI_CONFIG_AMWR_OFF"] = "1"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE_SCRIPT = os.path.join(ROOT, "plugins", "ai-config", "enforce-mwc-review-gate.py")


def load_gate():
    spec = importlib.util.spec_from_file_location("enforce_mwc_review_gate", GATE_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gate = load_gate()

HEAD = "8d7864c66c90ce495ae53deeaa8f1e86f3cf18b7"


def comment(body, login="github-actions", createdAt=None):
    c = {"author": {"login": login}, "body": body}
    if createdAt is not None:
        c["createdAt"] = createdAt
    return c


def review(login, state, body="", commit=HEAD, assoc="MEMBER", submittedAt=None):
    """A review record in `gh pr view --json reviews`' own shape.

    `commit.oid` and `authorAssociation` default to admissible values so a
    case exercising some other bound is not silently denied by these two;
    the cases that exercise them pass explicit values.
    """
    r = {"author": {"login": login}, "state": state, "body": body,
         "authorAssociation": assoc}
    if commit is not None:
        r["commit"] = {"oid": commit}
    if submittedAt is not None:
        r["submittedAt"] = submittedAt
    return r


def inline_comment(login, commit_id=HEAD, original_commit_id=None):
    """An inline review comment record in the REST `pulls/{n}/comments`
    shape `fetch_pr_data` reduces each entry to.

    `original_commit_id` defaults to `commit_id` (GitHub's own REST API does
    the same for a comment that has never gone stale relative to a later
    push); pass it explicitly to model a comment whose displayed commit has
    moved on from the one it was originally posted against.
    """
    return {
        "author": {"login": login},
        "commit_id": commit_id or "",
        "original_commit_id": (original_commit_id if original_commit_id is not None
                                else commit_id) or "",
    }


def pr(reviews=(), comments=(), checks=(), head=HEAD,
       url="https://github.com/Lacaedemon/sparta/pull/1427",
       author="pr-opener", review_requests=(), review_comments=()):
    return {
        "reviews": list(reviews),
        "comments": list(comments),
        "statusCheckRollup": list(checks),
        "headRefOid": head,
        "url": url,
        "reviewComments": list(review_comments),
        "author": {"login": author},
        "reviewRequests": list(review_requests),
    }


NEEDS_WORK_VERDICT = comment(
    "**Claude finished review**\n\n### Verdict\n**Needs more work** --- "
    "max_frames is out of sync with the extended expect window.\n\n"
    f"Reviewed commit: {HEAD}"
)
CLEAN_VERDICT = comment(
    "**Claude finished review**\n\n### Verdict\n**Ready for merge** --- all "
    f"prior findings addressed.\n\nReviewed commit: {HEAD}"
)
DEMO_DIFF = comment(
    "<!-- sparta-website-demo-diff -->\n\n### Demo snapshot diff\n"
    "Per-tick sim state transcripts for every website demo clip."
)
MERGE_CMD = "gh pr merge 1427 -R Lacaedemon/sparta --squash"


class TestEvaluate(unittest.TestCase):
    def test_ci_failure_denies(self):
        """A PR with a failing CI check cannot merge."""
        state = pr(
            comments=[CLEAN_VERDICT],
            checks=[{"name": "validate", "conclusion": "FAILURE", "status": "COMPLETED"}],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("Cannot merge with failing or incomplete CI checks: validate", decision["reason"])

    def test_ci_pending_denies(self):
        """A PR with an in-progress CI check cannot merge."""
        state = pr(
            comments=[CLEAN_VERDICT],
            checks=[{"name": "validate", "conclusion": None, "status": "IN_PROGRESS"}],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("Cannot merge with incomplete CI checks: validate", decision["reason"])

    def test_ci_pending_with_typed_override_allows(self):
        """The user's typed override lets a merge through pending checks."""
        state = pr(
            comments=[CLEAN_VERDICT],
            checks=[{"name": "validate", "conclusion": None, "status": "IN_PROGRESS"}],
        )
        decision = gate.evaluate(MERGE_CMD, state, override=True)
        self.assertEqual(decision["decision"], "allow")

    def test_ci_failing_with_typed_override_denies(self):
        """The typed override does not let a merge through a failing check."""
        state = pr(
            comments=[CLEAN_VERDICT],
            checks=[{"name": "validate", "conclusion": "FAILURE", "status": "COMPLETED"}],
        )
        decision = gate.evaluate(MERGE_CMD, state, override=True)
        self.assertEqual(decision["decision"], "deny")

    def test_ci_cancelled_alone_denies(self):
        """A PR with a cancelled CI check and no success cannot merge."""
        state = pr(
            comments=[CLEAN_VERDICT],
            checks=[{"name": "validate", "conclusion": "CANCELLED", "status": "COMPLETED"}],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("Cannot merge with failing or incomplete CI checks: validate", decision["reason"])

    def test_ci_cancelled_superseded_by_success_allows(self):
        """A cancelled CI check superseded by a successful run with the same name allows (ai-config#3800)."""
        state = pr(
            comments=[CLEAN_VERDICT],
            checks=[
                {"name": "validate", "workflowName": "CI", "conclusion": "CANCELLED", "status": "COMPLETED", "completedAt": "2026-09-19T10:00:00Z"},
                {"name": "validate", "workflowName": "CI", "conclusion": "SUCCESS", "status": "COMPLETED", "completedAt": "2026-09-19T10:05:00Z"},
            ],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "allow")

    def test_ci_cancelled_after_earlier_success_denies(self):
        """A cancelled CI check that ran after an earlier success denies merge."""
        state = pr(
            comments=[CLEAN_VERDICT],
            checks=[
                {"name": "validate", "workflowName": "CI", "conclusion": "SUCCESS", "status": "COMPLETED", "completedAt": "2026-09-19T10:00:00Z"},
                {"name": "validate", "workflowName": "CI", "conclusion": "CANCELLED", "status": "COMPLETED", "completedAt": "2026-09-19T10:05:00Z"},
            ],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("Cannot merge with failing or incomplete CI checks: validate", decision["reason"])

    def test_ci_cancelled_in_different_workflow_denies(self):
        """A cancelled CI check is not superseded by a success in a different workflow."""
        state = pr(
            comments=[CLEAN_VERDICT],
            checks=[
                {"name": "test", "workflowName": "Lint", "conclusion": "SUCCESS", "status": "COMPLETED", "completedAt": "2026-09-19T10:05:00Z"},
                {"name": "test", "workflowName": "Unit Tests", "conclusion": "CANCELLED", "status": "COMPLETED", "completedAt": "2026-09-19T10:00:00Z"},
            ],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("Cannot merge with failing or incomplete CI checks: test", decision["reason"])

    def test_ci_failure_beside_success_still_denies(self):
        """A genuine failure beside a success still denies."""
        state = pr(
            comments=[CLEAN_VERDICT],
            checks=[
                {"name": "validate", "conclusion": "FAILURE", "status": "COMPLETED"},
                {"name": "validate", "conclusion": "SUCCESS", "status": "COMPLETED"},
            ],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("Cannot merge with failing or incomplete CI checks: validate", decision["reason"])

    def test_pending_review_requests_denied(self):
        """A PR with pending review requests cannot merge while reviews are in flight (ai-config#3570)."""
        state = pr(
            comments=[CLEAN_VERDICT],
            review_requests=[{"login": "copilot-pull-request-reviewer"}],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("pending review request", decision["reason"])
        self.assertIn("copilot-pull-request-reviewer", decision["reason"])

    def test_copilot_changes_recommended_denies_beside_clean_verdict(self):
        """A Copilot review recommending changes blocks merge even if another review is clean (ai-config#3570, #3469)."""
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body="### 🟡 Changes recommended\n\nUnresolved parser correctness issues.",
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])
        self.assertIn("copilot-pull-request-reviewer", decision["reason"])

    def test_copilot_older_findings_need_an_answer(self):
        """Copilot reviews a PR once, so its older NOT_CLEAN clears on the author's answer (ai-config#3033)."""
        old = "1111111aaaa"

        def decide(answer=None, commit=old, state="COMMENTED", assoc="MEMBER",
                   when="2026-11-07T06:00:00Z", clean=True):
            comments = [CLEAN_VERDICT] if clean else []
            if answer is not None:
                comments.append(dict(comment(answer, "d-morrison", when), authorAssociation=assoc))
            return gate.evaluate(MERGE_CMD, pr(
                reviews=[review("copilot-pull-request-reviewer", state,
                                body="### Changes recommended\n\nUnresolved bug.",
                                commit=commit, submittedAt="2026-11-07T05:00:00Z")],
                comments=comments))["decision"]

        footer = "\n\n_Posted by Claude Code (AI agent) --- not written by a human._"
        good = "Copilot findings answered on 1111111:\n\n- Bug: fixed." + footer
        self.assertEqual(decide(good), "allow")
        self.assertEqual(decide(), "deny")
        self.assertEqual(decide(good.replace("1111111", "2222222")), "deny")
        self.assertEqual(decide(good.replace("- Bug", "Bug")), "deny")
        self.assertEqual(decide(good, when="2026-11-07T05:00:00Z"), "deny")
        self.assertEqual(decide(good, assoc="CONTRIBUTOR"), "deny")
        self.assertEqual(decide(good, clean=False), "deny")
        self.assertEqual(decide(good, commit=None), "deny")
        self.assertEqual(decide(good, state="CHANGES_REQUESTED"), "deny")
        on_head = good.replace("1111111", HEAD)
        self.assertEqual(decide(on_head, commit=HEAD), "deny")

    def test_copilot_release_needs_every_answer_and_a_clean_on_the_head(self):
        """The release copies the checker's conditions (ai-config#3033)."""
        def copilot(commit, hour, state="COMMENTED", body="### Changes recommended\n\nBug."):
            return review("copilot-pull-request-reviewer", state, body=body, commit=commit,
                          submittedAt=f"2026-11-07T0{hour}:00:00Z")

        def answer(sha):
            return dict(comment(
                f"Copilot findings answered on {sha}:\n\n- Bug: fixed.\n\n"
                "_Posted by Claude Code (AI agent) --- not written by a human._",
                "d-morrison", "2026-11-07T08:00:00Z"), authorAssociation="MEMBER")

        def decide(reviews, comments):
            return gate.evaluate(MERGE_CMD, pr(reviews=reviews, comments=comments))["decision"]

        first, second = copilot("1111111aaaa", 4), copilot("2222222bbbb", 5)
        both = [answer("1111111"), answer("2222222")]
        self.assertEqual(decide([first, second], [CLEAN_VERDICT] + both), "allow")
        self.assertEqual(decide([first, second], [CLEAN_VERDICT] + both[1:]), "deny")
        self.assertEqual(decide([first, second], [CLEAN_VERDICT] + both[:1]), "deny")

        for state in ("DISMISSED", "APPROVED"):
            between = copilot("3333333cccc", 4, state=state, body="")
            older = copilot("1111111aaaa", 3)
            self.assertEqual(
                decide([older, between, second], [CLEAN_VERDICT] + both[1:]), "deny")

        formal = copilot("1111111aaaa", 4, state="CHANGES_REQUESTED")
        self.assertEqual(decide([formal, second], [CLEAN_VERDICT] + both), "deny")
        stale_body = copilot("1111111aaaa", 4, body=(
            f"### Changes recommended\n\nBug.\n\nReviewed commit: {HEAD}"))
        self.assertEqual(decide([stale_body], [CLEAN_VERDICT] + both), "deny")

        no_commit = comment("### Verdict\n**Ready for merge**")
        self.assertEqual(decide([first], [CLEAN_VERDICT] + both), "allow")
        self.assertEqual(decide([first], [no_commit] + both), "deny")
        for commit in ("1111111aaaa", HEAD):
            approved = review("other-human", "APPROVED", commit=commit)
            self.assertEqual(decide([first, approved], both), "deny")

    def test_copilot_approval_recommended_allows(self):
        """A Copilot review recommending approval allows when consensus clean exists."""
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body="### 🟢 Approval recommended\n\nLooks good.",
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_pending_review_requests_teams_and_strings(self):
        """Pending review requests with team slugs or string representations block merge."""
        state = pr(
            comments=[CLEAN_VERDICT],
            review_requests=[{"slug": "frontend-team"}, "external-reviewer"],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("frontend-team", decision["reason"])
        self.assertIn("external-reviewer", decision["reason"])

    def test_copilot_needs_a_closer_look_denies(self):
        """Copilot 'Needs a closer look' header blocks merge."""
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body="## Needs a closer look\n\nPotential performance bottleneck.",
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_suppressed_comments_denies(self):
        """Copilot approval with suppressed comments blocks merge."""
        for suppressed_block in (
            "### Suppressed comments (2)\n\n- nit 1\n- nit 2",
            "<summary>Comments suppressed due to low confidence (1)</summary>",
        ):
            state = pr(
                reviews=[review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body=f"### Approval recommended\n\n{suppressed_block}",
                    commit=HEAD,
                )],
                comments=[CLEAN_VERDICT],
            )
            decision = gate.evaluate(MERGE_CMD, state)
            self.assertEqual(decision["decision"], "deny", suppressed_block)
            self.assertIn("not clean", decision["reason"])

    # ai-config#4004: an EMPTY Balanced Copilot review under the 'Needs a
    # closer look' heading is Copilot flagging a large/ambiguous diff for
    # human judgment with no finding of its own, and must not block a
    # merge -- mirroring the identical carve-out in
    # `scripts/check-pr-fully-clean.py`'s `copilot_verdict()`. Fixture
    # provenance, per fixtures-are-not-evidence.md: the exact, verbatim
    # body of the review the issue links (Lacaedemon/sparta#1638, review
    # 5316721676, state COMMENTED, at commit b36fe3bb), re-fetched and
    # re-confirmed byte-for-byte identical for `copilot_is_empty_balanced_
    # closer_look`'s whole-body template design via:
    #   gh api repos/Lacaedemon/sparta/pulls/1638/reviews/5316721676 \
    #     --jq .body
    # This is the ONE fixture the template MUST match -- see that
    # function's own docstring for why a template, rather than another
    # heuristic refinement, is what the carve-out settled on.
    COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f535 Needs a closer look\n\n"
        "The broad routing, formation-geometry, and link-lifecycle changes "
        "warrant final human review despite strong regression coverage.\n\n"
        "**Review effort:** Balanced  \n**Findings:** None"
    )

    def test_copilot_empty_balanced_closer_look_allows(self):
        """An empty Balanced 'Needs a closer look' review states no verdict
        -- it neither blocks nor counts as clean on its own, so the merge
        proceeds on the standing human clean verdict (ai-config#4004)."""
        body = self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY
        self.assertTrue(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"]
        )
        self.assertNotIn("copilot-pull-request-reviewer", bot_states)
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_copilot_empty_balanced_with_live_inline_comment_still_denies(self):
        """The overview body's own 'Findings: None' is Copilot's summary of
        its OWN overview, not proof that no inline comment/thread from that
        same round is still live on the current head -- a live inline
        comment from the SAME bot login, tied to the current head via
        `commit_id`, must block the carve-out even though the body itself
        is the identical empty-Balanced shape ([ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008) review finding:
        `fetch_pr_data()` used to retrieve formal reviews and issue comments
        only, never review comments/threads, so this branch could discard
        Copilot's formal negative state while a real inline finding was
        still live)."""
        body = self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY
        for inline_login in ("copilot-pull-request-reviewer", "Copilot"):
            state = pr(
                reviews=[review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body=body,
                    commit=HEAD,
                )],
                comments=[CLEAN_VERDICT],
                review_comments=[inline_comment(inline_login, commit_id=HEAD)],
            )
            bot_states = gate.latest_bot_review_states(
                state["reviews"], state["headRefOid"], state["reviewComments"]
            )
            self.assertEqual(bot_states.get("copilot-pull-request-reviewer"), "NOT_CLEAN", inline_login)
            decision = gate.evaluate(MERGE_CMD, state)
            self.assertEqual(decision["decision"], "deny", inline_login)
            self.assertIn("not clean", decision["reason"], inline_login)

    def test_copilot_empty_balanced_with_stale_inline_comment_still_allows(self):
        """A stale inline comment from an EARLIER commit (neither its
        `commit_id` nor `original_commit_id` matches the current head) must
        not block the carve-out -- only a CURRENT-head item counts
        ([ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008) review finding)."""
        body = self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
            review_comments=[inline_comment(
                "copilot-pull-request-reviewer", commit_id="priorsha0",
                original_commit_id="priorsha0",
            )],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"]
        )
        self.assertNotIn("copilot-pull-request-reviewer", bot_states)
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_copilot_empty_balanced_closer_look_crlf_still_allows(self):
        """The identical #1638 fixture, with every line ending converted to
        CRLF, still matches the template -- GitHub's own API normalizes
        review bodies to LF, but nothing guarantees every future source of
        a review body will (ai-config#4004)."""
        body = self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY.replace("\n", "\r\n")
        self.assertTrue(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    # ai-config#6275: Copilot's newer marker-first body. Verbatim body of
    # Morrison-Lab/ai-config#6277's review 6139885637 (COMMENTED, commit
    # 5730e105), fetched 2026-12-01 with:
    #   gh api repos/Morrison-Lab/ai-config/pulls/6277/reviews --jq '.[].body'
    COPILOT_MARKER_FIRST_EMPTY_BALANCED_BODY = (
        "<!-- ccr-overview-v2 -->\n\n"
        "### \U0001f535 Needs a closer look\n\n"
        "Human assessment is needed to judge the significance of the hook "
        "and test structure diverging from the repository\u2019s "
        "one-function-per-file rule.\n\n"
        "**No open issues** \U0001f389\n\n"
        "<sub>Review effort: Balanced</sub>"
    )

    def test_copilot_marker_first_empty_balanced_allows(self):
        """The marker-first empty Balanced shape states no verdict, as the
        older shape does (ai-config#6275)."""
        body = self.COPILOT_MARKER_FIRST_EMPTY_BALANCED_BODY
        self.assertTrue(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"]
        )
        self.assertNotIn("copilot-pull-request-reviewer", bot_states)
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_copilot_marker_first_variants_still_deny(self):
        """Every deviation from the marker-first template still blocks: Lite
        effort, an open-issue count, a previously-missed section, a trailing
        details block, a second prose paragraph, or a suppressed-comments
        mention in the prose (ai-config#6275, ai-config#6282)."""
        base = self.COPILOT_MARKER_FIRST_EMPTY_BALANCED_BODY
        variants = {
            "lite": base.replace("Balanced</sub>", "Lite</sub>"),
            "one open issue": base.replace(
                "**No open issues** \U0001f389",
                "<details open>\n<summary><strong>1 open issue</strong>"
                "</summary>\n\n- x\n</details>",
            ),
            "previously missed": base.replace(
                "\n\n<sub>",
                "\n\n<details>\n<summary><strong>1 previously missed issue"
                "</strong></summary>\n\nx\n</details>\n\n<sub>",
            ),
            "trailing details": base + "\n\n<details>\n<summary>x</summary>\ny\n</details>",
            "second paragraph": base.replace(
                "\n\n**No open issues**", "\n\nAnother paragraph.\n\n**No open issues**"
            ),
            "words after the emoji": base.replace(
                "\U0001f389", "\U0001f389 but see below"
            ),
            "suppressed comments in the prose": base.replace(
                "Human assessment is needed",
                "Suppressed comments: one finding remains. Human assessment is needed",
            ),
            "comments generated count in the prose": base.replace(
                "Human assessment is needed",
                "Comments generated: 2\nHuman assessment is needed",
            ),
        }
        for label, body in variants.items():
            self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body), label)
            state = pr(
                reviews=[review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body=body,
                    commit=HEAD,
                )],
                comments=[CLEAN_VERDICT],
            )
            self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny", label)

    def test_copilot_empty_lite_closer_look_still_denies(self):
        """The identical empty review at Lite effort still blocks -- an
        empty Lite review still needs a Balanced re-request before it says
        anything about the diff's content (ai-config#4004)."""
        body = self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY.replace(
            "**Review effort:** Balanced", "**Review effort:** Lite"
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_balanced_previously_missed_in_trailing_details_denies(self):
        """A Balanced 'Needs a closer look' review carrying a 'Previously
        missed' item in a TRAILING <details> block is a real finding the
        overview's own Findings count does not capture, and still blocks.
        This covers trailing content specifically -- it denies for that
        reason alone (the template permits nothing after the Findings
        line) even before the dedicated `COPILOT_PREVIOUSLY_MISSED` guard
        is consulted; see `test_copilot_previously_missed_in_prose_denies`
        below for the guard actually being exercised, with the phrase
        placed INSIDE the one permitted prose paragraph instead
        (ai-config#4004)."""
        body = (
            self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY
            + "\n\n<details>\n<summary>Review details</summary>\n\n"
            "### Suppressed comments (1)\n\n"
            "**Previously missed (1)** in code that hasn't changed since "
            "the last review.\n\n"
            "**scripts/lib/copilot_overview.py:1**\n"
            "* Some prior finding.\n\n"
            "</details>"
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_changes_recommended_still_denies_regardless_of_effort(self):
        """'Changes recommended' stays unconditionally blocking, even at
        Balanced effort with 'Findings: None' -- only 'Needs a closer
        look' gets the carve-out (ai-config#4004)."""
        body = self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY.replace(
            "Needs a closer look", "Changes recommended"
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_empty_balanced_only_inside_details_still_denies(self):
        """The empty-Balanced shape stated ONLY inside a collapsed
        <details> section -- a re-review echoing a prior round's own
        overview -- is not the CURRENT round's live state, and must fail
        closed to not-clean rather than being carved out. Under the
        whole-body template design this simply fails because the body
        does not start with the marker as its first non-blank content
        (ai-config#4004)."""
        body = (
            "<details>\n<summary>Older round</summary>\n\n"
            + self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY
            + "\n</details>"
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_empty_balanced_only_inside_html_comment_still_denies(self):
        """The identical shape stated ONLY inside an HTML comment must
        fail closed the same way (ai-config#4004). The leading
        `ccr-overview-v2` marker is itself a complete, self-closing HTML
        comment, so it is dropped here before wrapping the rest in one
        outer comment -- real HTML comments do not nest, and including it
        would close the outer comment at the marker's own `-->` instead of
        at the end of this fixture, which would make the wrapped text live
        in real rendering too rather than testing the hidden case. Under
        the whole-body template design this fails because the body does
        not start with the marker as its first non-blank content either."""
        text_without_marker = self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY.replace(
            "<!-- ccr-overview-v2 -->\n\n", ""
        )
        body = "<!--\n" + text_without_marker + "\n-->"
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_marker_and_block_must_be_the_same_overview(self):
        """A live 'Needs a closer look' heading elsewhere in the body must
        not combine with an unrelated Balanced/None block sitting after the
        v2 marker -- the two have to belong to the SAME overview
        (ai-config#4004, the reviewer's own reproduction: a live
        closer-look heading before the marker, plain prose under it, then
        a genuine but heading-less Balanced/None block after the marker).
        Under the whole-body template design this fails a different way:
        the body has no '## Copilot review overview' line at all, and its
        prose paragraph precedes the marker rather than following the
        required section order."""
        body = (
            "### Needs a closer look\n\n"
            "Some prose here, no effort/findings lines directly under this "
            "heading.\n\n"
            "<!-- ccr-overview-v2 -->\n"
            "## Copilot review overview\n\n"
            "**Review effort:** Balanced\n**Findings:** None\n"
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_two_v2_markers_still_denies(self):
        """Two v2 overview markers in one body -- an earlier round's
        overview quoted alongside the current one -- fails closed. Under
        the whole-body template design this is simply a second marker line
        the template does not expect anywhere after the first one's own
        trailing blank lines (ai-config#4004)."""
        body = (
            self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY
            + "\n\n"
            + self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    # ai-config#4004, round 5: the block-scoped design from ed885eaa (round
    # 4) was itself defeated by four fresh adversarial probes, which is
    # exactly why the design changed to a whole-body template instead of a
    # fourth heuristic refinement -- see `copilot_is_empty_balanced_closer_
    # look`'s own docstring. Each probe test below is a genuine regression
    # test against ed885eaa specifically: confirmed by hand-tracing that
    # commit's own logic (never reading `## Copilot review overview` at
    # all; a marker-liveness check that only knew about HTML comments and
    # `<details>`, not code fences or inline code spans) before writing the
    # fix, and each one is noted where it diverges.

    def test_copilot_bare_marker_no_overview_heading_denies(self):
        """A bare marker followed by prose, then the closer-look heading,
        then the Balanced/None trio, with NO '## Copilot review overview'
        line anywhere -- under CRLF endings. ed885eaa never checked for
        that heading at all, so it read this as the carve-out (WRONGLY
        allowed); the template requires the literal line and denies."""
        body = (
            "<!-- ccr-overview-v2 -->\r\n\r\n"
            "Some prose here before the heading, with no overview heading "
            "line anywhere in this body.\r\n\r\n"
            "### Needs a closer look\r\n\r\n"
            "**Review effort:** Balanced\r\n**Findings:** None\r\n"
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_marker_inside_code_fence_denies(self):
        """The v2 marker sitting inside a fenced code block, with a real
        overview heading, closer-look heading, prose, and Balanced/None
        trio following it. ed885eaa's marker-liveness check only knew
        about HTML comments and `<details>` regions, never code fences, so
        it read the fenced marker as live (WRONGLY allowed); the template
        requires the marker to be the very first non-blank content and
        denies."""
        body = (
            "```\n<!-- ccr-overview-v2 -->\n```\n\n"
            "## Copilot review overview\n\n"
            "### Needs a closer look\n\n"
            "Some prose paragraph here.\n\n"
            "**Review effort:** Balanced\n**Findings:** None"
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_marker_inside_inline_code_span_denies(self):
        """The identical shape with the marker wrapped in a single-line
        inline code span instead of a fence -- the same ed885eaa gap, a
        different Markdown construct (ai-config#4004)."""
        body = (
            "`<!-- ccr-overview-v2 -->`\n\n"
            "## Copilot review overview\n\n"
            "### Needs a closer look\n\n"
            "Some prose paragraph here.\n\n"
            "**Review effort:** Balanced\n**Findings:** None"
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_effort_and_findings_inside_code_fence_denies(self):
        """A genuine marker and overview heading and closer-look heading
        and prose, but the '**Review effort:**'/'**Findings:**' trio
        itself sits inside a fenced code block. ed885eaa's live-block
        stripping only removed HTML comments and `<details>` regions, so
        the fenced trio still read as live text and the effort/findings
        checks still passed (WRONGLY allowed); a prose line may not start
        with a backtick in the template, so a fence there denies."""
        body = (
            "<!-- ccr-overview-v2 -->\n\n"
            "## Copilot review overview\n\n"
            "### Needs a closer look\n\n"
            "Some prose paragraph here.\n\n"
            "```\n**Review effort:** Balanced\n**Findings:** None\n```"
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_indented_fence_in_prose_denies(self):
        """[ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008) review finding: `_COPILOT_TEMPLATE_PROSE_LINE`'s
        lookahead only inspected the line's own FIRST character, so a line
        indented by leading spaces -- `   ``` ` -- passed the lookahead at
        that leading space and then matched the rest of the line (backticks
        included) as ordinary prose, letting an indented fenced block ride
        through the fullmatch as part of the one permitted paragraph. Real
        Markdown renders a 0-3-space-indented fence as a real fence, so this
        must deny exactly like the un-indented fence in
        `test_copilot_effort_and_findings_inside_code_fence_denies` above."""
        body = (
            "<!-- ccr-overview-v2 -->\n\n"
            "## Copilot review overview\n\n"
            "### Needs a closer look\n\n"
            "Some ordinary prose about the diff.\n"
            "   ```\n"
            "a fenced line hiding inside the 'prose' paragraph\n"
            "   ```\n\n"
            "**Review effort:** Balanced  \n**Findings:** None"
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_indented_heading_in_prose_denies(self):
        """The identical leading-indentation bypass, with an indented `###`
        heading line instead of a fence ([ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008) review finding)."""
        body = (
            "<!-- ccr-overview-v2 -->\n\n"
            "## Copilot review overview\n\n"
            "### Needs a closer look\n\n"
            "Some ordinary prose about the diff.\n"
            "   ### Blocking concern\n\n"
            "**Review effort:** Balanced  \n**Findings:** None"
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_trailing_resolved_since_last_review_denies(self):
        """The real #1638 fixture with a HARMLESS trailing 'Resolved since
        last review' details block appended -- no live finding in it at
        all. ed885eaa's `_strip_non_live_regions` silently removed this
        block from the live text and neither the Previously-missed nor the
        Open-items guard matches its wording, so it read as the identical
        empty-Balanced shape (WRONGLY allowed); the template requires
        NOTHING after the Findings line and denies. This is the documented
        conservatism: a real empty-Balanced review that also lists
        resolved items stays not-clean in this gate even though
        `scripts/check-pr-fully-clean.py`'s own, more sophisticated parser
        would correctly read it as no verdict (ai-config#4004)."""
        body = (
            self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY
            + "\n\n<details>\n<summary><strong>Resolved since last review "
            "(1)</strong></summary>\n\n"
            "- [Some already-fixed nit](#discussion_r1)\n</details>"
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_balanced_open_items_in_trailing_details_denies(self):
        """A Balanced 'Needs a closer look' review carrying a genuine
        'Open (N)' listing in a TRAILING <details> block -- an unresolved
        item from a re-review -- still blocks, the same way a 'Previously
        missed' item does. This covers trailing content specifically -- it
        denies for that reason alone (the template permits nothing after
        the Findings line) even before the dedicated `COPILOT_OPEN_COUNT`
        guard is consulted; see `test_copilot_open_count_in_prose_denies`
        below for the guard actually being exercised, with the phrase
        placed INSIDE the one permitted prose paragraph instead
        (ai-config#4004)."""
        body = (
            self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY
            + "\n\n<details open>\n<summary><strong>Open (1)</strong>"
            "</summary>\n\n"
            "- [Some open finding](#discussion_r1) · New\n</details>"
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    # ai-config#4004, round 6: f7faca5b's whole-body template only rejected
    # a prose line whose FIRST character was #/*/</backtick/~, so a real
    # finding stated in ordinary prose -- with none of those characters
    # anywhere near it -- matched the template outright. Each test below
    # is a genuine regression test against f7faca5b specifically: confirmed
    # by running it against that commit's own code (not merely asserted)
    # before writing the fix, and each one denied under the fix and was
    # WRONGLY allowed (matched True) under f7faca5b.

    def test_copilot_previously_missed_in_prose_denies(self):
        """'Previously missed' stated in plain prose, inside the one
        paragraph the template otherwise permits -- no heading, no tag, no
        fence, nothing the prose-line pattern forbade on its own.
        f7faca5b's fullmatch alone read this as the empty-Balanced shape
        (WRONGLY allowed); `COPILOT_PREVIOUSLY_MISSED` now catches it
        regardless of where in the body the phrase sits (ai-config#4004)."""
        body = self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY.replace(
            "The broad routing, formation-geometry, and link-lifecycle "
            "changes warrant final human review despite strong regression "
            "coverage.",
            "Previously missed items were checked and none remain "
            "outstanding.",
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_open_count_in_prose_denies(self):
        """'Open (1)' stated in plain prose, no markup at all. f7faca5b's
        fullmatch alone read this as the empty-Balanced shape (WRONGLY
        allowed); `COPILOT_OPEN_COUNT` now catches the bare phrase with no
        `<strong>` wrapping required (ai-config#4004)."""
        body = self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY.replace(
            "The broad routing, formation-geometry, and link-lifecycle "
            "changes warrant final human review despite strong regression "
            "coverage.",
            "See the Open (1) section for details.",
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_open_count_with_inner_spaces_denies(self):
        """'Open ( 1 )' with spaces inside the parentheses is still an Open
        count; COPILOT_OPEN_COUNT tolerates whitespace inside the parens, not
        only between 'Open' and '(' (ai-config#4004 review finding)."""
        body = self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY.replace(
            "The broad routing, formation-geometry, and link-lifecycle "
            "changes warrant final human review despite strong regression "
            "coverage.",
            "See the Open ( 1 ) section for details.",
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))

    def test_copilot_emphasis_mid_prose_denies(self):
        """Bold emphasis partway through the prose paragraph falls outside the
        template: `*` is excluded from the whole prose line, the same way `<`
        is, so emphasis cannot hide a field-shaped fragment mid-sentence
        (ai-config#4004 review finding)."""
        body = self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY.replace(
            "The broad routing, formation-geometry, and link-lifecycle "
            "changes warrant final human review despite strong regression "
            "coverage.",
            "The broad routing has **critical** issues despite strong "
            "regression coverage.",
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))

    def test_copilot_strong_open_mid_sentence_denies(self):
        """'<strong>Open (1)</strong>' sitting mid-sentence, inside the
        prose paragraph -- not as the line's own first character, which
        f7faca5b's prose-line pattern already forbade, but partway through
        an otherwise ordinary-looking line. f7faca5b's fullmatch read this
        as the empty-Balanced shape (WRONGLY allowed, since only the
        FIRST character of the line was checked); the prose-line pattern
        now forbids a `<` anywhere in the line, and `COPILOT_OPEN_COUNT`
        catches the phrase itself too (ai-config#4004)."""
        body = self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY.replace(
            "The broad routing, formation-geometry, and link-lifecycle "
            "changes warrant final human review despite strong regression "
            "coverage.",
            "See the <strong>Open (1)</strong> section for details.",
        )
        self.assertFalse(gate.copilot_is_empty_balanced_closer_look(body))
        state = pr(
            reviews=[review(
                "copilot-pull-request-reviewer",
                "COMMENTED",
                body=body,
                commit=HEAD,
            )],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_bot_changes_requested_superseded_by_approved(self):
        """A bot CHANGES_REQUESTED review superseded by APPROVED allows merge."""
        state = pr(
            reviews=[
                review("coderabbitai[bot]", "CHANGES_REQUESTED", commit=HEAD),
                review("coderabbitai[bot]", "APPROVED", commit=HEAD),
            ],
            comments=[CLEAN_VERDICT],
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_bot_dismissed_review_allows(self):
        """A bot CHANGES_REQUESTED review dismissed by maintainer allows merge."""
        state = pr(
            reviews=[
                review("coderabbitai[bot]", "CHANGES_REQUESTED", commit=HEAD),
                review("coderabbitai[bot]", "DISMISSED", commit=HEAD),
            ],
            comments=[CLEAN_VERDICT],
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_standing_bot_not_clean_on_older_commit_blocks_new_head(self):
        """A bot not-clean review on an older commit stands across commits until cleared."""
        older_sha = "1111111111111111111111111111111111111111"
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="### Changes recommended\n\nFound a race condition.",
                    commit=older_sha,
                ),
            ],
            comments=[CLEAN_VERDICT],  # comments says clean for HEAD, but Copilot hasn't cleared older_sha
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("copilot-pull-request-reviewer", decision["reason"])

    def test_copilot_empty_balanced_on_head_clears_older_not_clean(self):
        """A bot review on HEAD matching the empty Balanced carve-out clears an
        older not-clean verdict when there are no live inline comments on HEAD (ai-config#4318)."""
        older_sha = "1111111111111111111111111111111111111111"
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="### Changes recommended\n\nFound a race condition.",
                    commit=older_sha,
                ),
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body=self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY,
                    commit=HEAD,
                ),
            ],
            comments=[CLEAN_VERDICT],
            review_comments=[inline_comment(
                "copilot-pull-request-reviewer",
                commit_id=older_sha,
                original_commit_id=older_sha,
            )],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"]
        )
        self.assertNotIn("copilot-pull-request-reviewer", bot_states)
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "allow")

    def test_copilot_empty_balanced_on_older_commit_does_not_clear_standing_not_clean(self):
        """An empty Balanced review on an older commit (not matching HEAD) does
        NOT clear standing not-clean state on HEAD (ai-config#4318)."""
        older_sha1 = "1111111111111111111111111111111111111111"
        older_sha2 = "2222222222222222222222222222222222222222"
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="### Changes recommended\n\nFound a race condition.",
                    commit=older_sha1,
                ),
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body=self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY,
                    commit=older_sha2,
                ),
            ],
            comments=[CLEAN_VERDICT],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"]
        )
        self.assertEqual(bot_states.get("copilot-pull-request-reviewer"), "NOT_CLEAN")
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("copilot-pull-request-reviewer", decision["reason"])

    def test_copilot_empty_balanced_on_head_with_live_inline_item_does_not_clear(self):
        """An empty Balanced review on HEAD does not clear an older not-clean
        verdict if an inline review comment from the bot is still live on HEAD (ai-config#4318)."""
        older_sha = "1111111111111111111111111111111111111111"
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="### Changes recommended\n\nFound a race condition.",
                    commit=older_sha,
                ),
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body=self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY,
                    commit=HEAD,
                ),
            ],
            comments=[CLEAN_VERDICT],
            review_comments=[inline_comment(
                "copilot-pull-request-reviewer",
                commit_id=HEAD,
                original_commit_id=HEAD,
            )],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"]
        )
        self.assertEqual(bot_states.get("copilot-pull-request-reviewer"), "NOT_CLEAN")
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("copilot-pull-request-reviewer", decision["reason"])

    def test_copilot_empty_balanced_on_head_clears_despite_drifted_old_comment(self):
        """REST moves an earlier round's comment's `commit_id` forward to HEAD
        while its line still exists; `original_commit_id` keeps the commit it
        was made on. Such a comment is not live on HEAD, so the empty Balanced
        clear still applies (ai-config#6283, measured on ai-config#6282)."""
        older_sha = "1111111111111111111111111111111111111111"
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="### Changes recommended\n\nFound a race condition.",
                    commit=older_sha,
                ),
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body=self.COPILOT_EMPTY_BALANCED_CLOSER_LOOK_BODY,
                    commit=HEAD,
                ),
            ],
            comments=[CLEAN_VERDICT],
            review_comments=[inline_comment(
                "copilot-pull-request-reviewer",
                commit_id=HEAD,
                original_commit_id=older_sha,
            )],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"]
        )
        self.assertNotIn("copilot-pull-request-reviewer", bot_states)
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "allow")

    def test_live_inline_item_falls_back_to_commit_id(self):
        """With no `original_commit_id` (absent or empty), liveness falls back
        to `commit_id`, so a comment on HEAD still counts (ai-config#6283)."""
        login = "copilot-pull-request-reviewer"
        absent = {"author": {"login": login}, "commit_id": HEAD}
        empty = {"author": {"login": login}, "commit_id": HEAD,
                 "original_commit_id": ""}
        older = {"author": {"login": login},
                 "commit_id": "1111111111111111111111111111111111111111"}
        self.assertTrue(gate._has_live_inline_bot_item([absent], login, HEAD))
        self.assertTrue(gate._has_live_inline_bot_item([empty], login, HEAD))
        self.assertFalse(gate._has_live_inline_bot_item([older], login, HEAD))

    def test_copilot_unavailable_notice_clears_older_not_clean(self):
        """An unavailable/quota-exhausted review notice from Copilot clears an
        older not-clean verdict when there are no live inline comments on HEAD (ai-config#4329)."""
        older_sha = "1111111111111111111111111111111111111111"
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="### Changes recommended\n\nFound a race condition.",
                    commit=older_sha,
                    submittedAt="2026-10-06T10:00:00Z",
                ),
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.",
                    commit=HEAD,
                    submittedAt="2026-10-06T11:00:00Z",
                ),
            ],
            comments=[CLEAN_VERDICT],
            review_comments=[inline_comment(
                "copilot-pull-request-reviewer",
                commit_id=older_sha,
                original_commit_id=older_sha,
            )],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"], state["comments"]
        )
        self.assertNotIn("copilot-pull-request-reviewer", bot_states)
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "allow")

    def test_copilot_unavailable_comment_clears_older_not_clean(self):
        """An unavailable/quota-exhausted issue comment clears an older not-clean
        verdict when dated after that verdict and there are no live inline comments on HEAD (ai-config#4329)."""
        older_sha = "1111111111111111111111111111111111111111"
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="### Changes recommended\n\nFound a race condition.",
                    commit=older_sha,
                    submittedAt="2026-10-06T10:00:00Z",
                ),
            ],
            comments=[
                CLEAN_VERDICT,
                comment(
                    "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.",
                    login="Copilot",
                    createdAt="2026-10-06T11:00:00Z",
                ),
            ],
            review_comments=[],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"], state["comments"]
        )
        self.assertNotIn("copilot-pull-request-reviewer", bot_states)
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "allow")

    def test_copilot_unavailable_notice_with_live_inline_item_does_not_clear(self):
        """An unavailable notice does NOT clear an older not-clean verdict if an
        inline review comment is still live on HEAD (ai-config#4329)."""
        older_sha = "1111111111111111111111111111111111111111"
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="### Changes recommended\n\nFound a race condition.",
                    commit=older_sha,
                    submittedAt="2026-10-06T10:00:00Z",
                ),
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.",
                    commit=HEAD,
                    submittedAt="2026-10-06T11:00:00Z",
                ),
            ],
            comments=[CLEAN_VERDICT],
            review_comments=[inline_comment(
                "copilot-pull-request-reviewer",
                commit_id=HEAD,
                original_commit_id=HEAD,
            )],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"], state["comments"]
        )
        self.assertEqual(bot_states.get("copilot-pull-request-reviewer"), "NOT_CLEAN")
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("copilot-pull-request-reviewer", decision["reason"])

    def test_copilot_unavailable_before_negative_review_does_not_clear(self):
        """An unavailable notice dated before a negative review does NOT clear the negative review (ai-config#4329)."""
        older_sha = "1111111111111111111111111111111111111111"
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.",
                    commit=older_sha,
                    submittedAt="2026-10-06T10:00:00Z",
                ),
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="### Changes recommended\n\nFound a race condition.",
                    commit=HEAD,
                    submittedAt="2026-10-06T11:00:00Z",
                ),
            ],
            comments=[CLEAN_VERDICT],
            review_comments=[],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"], state["comments"]
        )
        self.assertEqual(bot_states.get("copilot-pull-request-reviewer"), "NOT_CLEAN")
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")

    def test_copilot_unavailable_does_not_clear_changes_requested(self):
        """An unavailable notice never clears a formal CHANGES_REQUESTED review (ai-config#4329)."""
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "CHANGES_REQUESTED",
                    commit=HEAD,
                    submittedAt="2026-10-06T10:00:00Z",
                ),
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.",
                    commit=HEAD,
                    submittedAt="2026-10-06T11:00:00Z",
                ),
            ],
            comments=[CLEAN_VERDICT],
            review_comments=[],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"], state["comments"]
        )
        self.assertEqual(bot_states.get("copilot-pull-request-reviewer"), "CHANGES_REQUESTED")
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")

    def test_copilot_unavailable_comment_with_empty_created_at_does_not_clear_timestamped_review(self):
        """An outage comment with missing/empty createdAt timestamp fails closed and
        does NOT clear a timestamped negative review (ai-config#4329)."""
        older_sha = "1111111111111111111111111111111111111111"
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="### Changes recommended\n\nFound a race condition.",
                    commit=older_sha,
                    submittedAt="2026-10-06T10:00:00Z",
                ),
            ],
            comments=[
                CLEAN_VERDICT,
                comment(
                    "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.",
                    login="Copilot",
                    createdAt="",  # empty timestamp fails closed
                ),
            ],
            review_comments=[],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"], state["comments"]
        )
        self.assertEqual(bot_states.get("copilot-pull-request-reviewer"), "NOT_CLEAN")
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")

    def test_copilot_unavailable_comment_with_same_timestamp_does_not_clear(self):
        """An outage comment with identical timestamp to a negative review does NOT
        clear the review; parity with check-pr-fully-clean.py requires strict > (ai-config#4329)."""
        older_sha = "1111111111111111111111111111111111111111"
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="### Changes recommended\n\nFound a race condition.",
                    commit=older_sha,
                    submittedAt="2026-10-06T11:00:00Z",
                ),
            ],
            comments=[
                CLEAN_VERDICT,
                comment(
                    "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.",
                    login="Copilot",
                    createdAt="2026-10-06T11:00:00Z",  # identical timestamp does NOT clear
                ),
            ],
            review_comments=[],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"], state["comments"]
        )
        self.assertEqual(bot_states.get("copilot-pull-request-reviewer"), "NOT_CLEAN")
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_copilot_review_quoting_outage_with_negative_header_does_not_clear(self):
        """A review body quoting the outage notice in its opening text while containing
        a negative header is not misclassified as an outage notice (ai-config#1862)."""
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body=(
                        "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.\n\n"
                        "### Changes recommended\n\nFound a race condition."
                    ),
                    commit=HEAD,
                    submittedAt="2026-10-06T11:00:00Z",
                ),
            ],
            comments=[CLEAN_VERDICT],
            review_comments=[],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"], state["comments"]
        )
        self.assertEqual(bot_states.get("copilot-pull-request-reviewer"), "NOT_CLEAN")
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")

    def test_copilot_review_with_changes_requested_and_outage_body_does_not_clear(self):
        """A formal CHANGES_REQUESTED review whose body contains the outage notice is
        recorded as CHANGES_REQUESTED and never cleared by the notice (ai-config#4329)."""
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "CHANGES_REQUESTED",
                    body="Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.",
                    commit=HEAD,
                    submittedAt="2026-10-06T11:00:00Z",
                ),
            ],
            comments=[CLEAN_VERDICT],
            review_comments=[],
        )
        bot_states = gate.latest_bot_review_states(
            state["reviews"], state["headRefOid"], state["reviewComments"], state["comments"]
        )
        self.assertEqual(bot_states.get("copilot-pull-request-reviewer"), "CHANGES_REQUESTED")
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")

    def test_self_review_quoting_outage_with_agent_disclosure_does_not_clear(self):
        """A self-review status comment quoting the outage notice with an agent disclosure
        marker is not misclassified as an outage notice and does not clear older not-clean (ai-config#4329)."""
        older_sha = "1111111111111111111111111111111111111111"
        for disclosure in (
            "_Posted by Codex (AI agent) --- not written by a human._",
            "_Posted by OpenCode (AI agent) --- not written by a human._",
            "verdict: not-clean",
            '<!-- review-data: {"verdict": "NOT_CLEAN"} -->',
        ):
            state = pr(
                reviews=[
                    review(
                        "copilot-pull-request-reviewer",
                        "COMMENTED",
                        body="### Changes recommended\n\nFound a race condition.",
                        commit=older_sha,
                        submittedAt="2026-10-06T10:00:00Z",
                    ),
                ],
                comments=[
                    comment(
                        f"Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.\n\n{disclosure}",
                        login="github-actions",
                        createdAt="2026-10-06T11:00:00Z",
                    ),
                ],
                review_comments=[],
            )
            bot_states = gate.latest_bot_review_states(
                state["reviews"], state["headRefOid"], state["reviewComments"], state["comments"]
            )
            self.assertEqual(bot_states.get("copilot-pull-request-reviewer"), "NOT_CLEAN", disclosure)

    def test_is_bot_login_case_insensitive(self):
        """is_bot_login is case-insensitive so authentic REST logins like 'Copilot' are recognized (ai-config#4329)."""
        for login in (
            "Copilot", "Copilot[bot]", "copilot", "copilot[bot]",
            "copilot-pull-request-reviewer", "copilot-pull-request-reviewer[bot]",
            "Claude", "Claude[bot]", "github-actions", "github-actions[bot]",
        ):
            self.assertTrue(gate.is_bot_login(login), f"Expected True for {login}")
        for login in ("human-user", "octocat", "", None):
            self.assertFalse(gate.is_bot_login(login), f"Expected False for {login}")

    def test_bot_short_oid_does_not_clear_or_match_head(self):
        """A 1-character commit oid in a bot review is not head-bound."""
        short_sha = HEAD[0]
        state = pr(
            reviews=[
                review(
                    "copilot-pull-request-reviewer",
                    "COMMENTED",
                    body="### Approval recommended\n\nAll good.",
                    commit=short_sha,
                ),
            ],
            comments=[NEEDS_WORK_VERDICT],
        )
        # Should not approve or allow
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")

    def test_sparta_1427_regression_denied(self):
        """Zero reviews + Needs-more-work verdict + later demo-diff comment."""
        state = pr(comments=[NEEDS_WORK_VERDICT, DEMO_DIFF])
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_formal_review_presence_does_not_satisfy(self):
        """A Copilot COMMENTED review must not neutralize a dirty verdict."""
        state = pr(
            reviews=[review("copilot-pull-request-reviewer[bot]", "COMMENTED")],
            comments=[NEEDS_WORK_VERDICT, DEMO_DIFF],
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_clean_verdict_allows(self):
        state = pr(comments=[NEEDS_WORK_VERDICT, CLEAN_VERDICT])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_verdict_heading_levels_allow(self):
        """Review comments using ## Verdict or #### Verdict must be recognized."""
        for level in ("## Verdict", "### Verdict", "#### Verdict"):
            c = comment(f"**Claude finished review**\n\n{level}\n**Ready for merge**\n\nReviewed commit: {HEAD}")
            state = pr(comments=[NEEDS_WORK_VERDICT, c])
            self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow", f"Failed on {level}")


    def test_verdict_order_latest_wins(self):
        state = pr(comments=[CLEAN_VERDICT, NEEDS_WORK_VERDICT])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_claude_finished_task_comment_does_not_shadow_verdict(self):
        """A later non-review `**Claude finished` comment (no ### Verdict
        heading) must not shadow the real verdict or classify at all."""
        task = comment(
            "**Claude finished @user's task** --- that helper is approved "
            "usage; no findings there."
        )
        state = pr(comments=[NEEDS_WORK_VERDICT, task])
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_claude_finished_task_comment_alone_is_no_verdict(self):
        task = comment("**Claude finished @user's task** --- approved usage.")
        decision = gate.evaluate(MERGE_CMD, pr(comments=[task]))
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("no review verdict", decision["reason"])

    def test_negated_approvals_deny(self):
        for phrase in ("Cannot approve yet; blocking issues remain.",
                       "I don't approve this change.",
                       "This PR is not approved.",
                       "Unapproved pending fixes.",
                       "I disapprove of this approach."):
            body = comment(f"**Claude finished review**\n\n### Verdict\n{phrase}")
            decision = gate.evaluate(MERGE_CMD, pr(comments=[body]))
            self.assertEqual(decision["decision"], "deny", phrase)

    def test_stale_clean_verdict_denied(self):
        stale = comment(
            "**Claude finished review**\n\n### Verdict\n**Ready for merge**\n\n"
            "Reviewed commit: 0123456789abcdef0123456789abcdef01234567"
        )
        state = pr(comments=[stale])
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not the current PR head", decision["reason"])

    def test_last_reviewed_commit_line_governs(self):
        """Prose quoting an earlier round's commit must not mark the verdict
        stale when the footer names the head."""
        body = comment(
            "**Claude finished review**\n\n### Verdict\n**Ready for merge** "
            "--- round 1 (Reviewed commit: 0123456789abcdef0123456789abcdef01234567) "
            f"is superseded.\n\nReviewed commit: {HEAD}"
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, pr(comments=[body]))["decision"], "allow")

    def test_clean_verdict_without_sha_line_allows(self):
        no_sha = comment("**Claude finished review**\n\n### Verdict\n**Ready for merge**")
        state = pr(comments=[no_sha])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_no_reviews_no_verdict_denied(self):
        decision = gate.evaluate(MERGE_CMD, pr(comments=[DEMO_DIFF]))
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("no review verdict", decision["reason"])

    def test_ambiguous_verdict_fails_closed(self):
        vague = comment("**Claude finished review**\n\n### Verdict\nInteresting change.")
        self.assertEqual(gate.evaluate(MERGE_CMD, pr(comments=[vague]))["decision"], "deny")

    def test_human_approval_allows(self):
        state = pr(reviews=[review("d-morrison", "APPROVED")])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_human_changes_requested_denies_despite_clean_verdict(self):
        state = pr(
            reviews=[review("d-morrison", "CHANGES_REQUESTED")],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("CHANGES_REQUESTED", decision["reason"])

    def test_human_commented_review_does_not_approve(self):
        state = pr(reviews=[review("d-morrison", "COMMENTED")])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_human_commented_review_with_approving_body_allows(self):
        """ai-config#3062: reviewers here submit COMMENTED, never APPROVED,
        so approval has to be readable from the body's substance too --
        otherwise the human-approval allow-path can never fire. The
        reachable shape is the approval and nothing else: bare, emphasized,
        terminated, or under a `### Verdict` heading."""
        for body in ("Ready for merge.",
                     "Approved",
                     "**Ready for merge**.",
                     "### Verdict\n\n**Ready for merge**"):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "allow", body)

    def test_human_commented_body_negated_approval_denies(self):
        for body in ("Cannot approve yet; the migration is missing.",
                     "This isn't ready for merge.",
                     "Ready for merge? No -- changes requested."):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_incidental_approval_word_in_review_body_does_not_approve(self):
        """The whole body must reduce to one non-empty line, so prose
        mentioning an approved helper cannot launder itself into an
        approval."""
        body = ("Two notes on the parser.\n\n"
                "It reuses the approved validation helper, which is fine.")
        state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_blocker_above_verdict_heading_still_vetoes(self):
        """The not-clean sweep covers the whole body, not just the section
        under `### Verdict`, so a blocker stated above the heading holds."""
        body = "The migration is not ready.\n\n### Verdict\nReady for merge."
        state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_quoted_approval_in_review_body_does_not_approve(self):
        body = "Quoting the earlier round:\n> Ready for merge\n\nStill checking."
        state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_body_approval_does_not_clear_standing_changes_requested(self):
        """An inferred approval is weaker than the formal state it would
        override: only APPROVED or a dismissal clears CHANGES_REQUESTED."""
        state = pr(
            reviews=[review("d-morrison", "CHANGES_REQUESTED"),
                     review("d-morrison", "COMMENTED", "Ready for merge.")],
            comments=[CLEAN_VERDICT],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("CHANGES_REQUESTED", decision["reason"])

    def test_bot_commented_review_with_approving_body_does_not_approve(self):
        state = pr(
            reviews=[review("copilot-pull-request-reviewer[bot]", "COMMENTED",
                            "Ready for merge.")],
            comments=[NEEDS_WORK_VERDICT],
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_body_approval_does_not_override_not_clean_verdict(self):
        state = pr(
            reviews=[review("d-morrison", "COMMENTED", "Ready for merge.")],
            comments=[NEEDS_WORK_VERDICT],
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_pending_review_with_approving_body_does_not_approve(self):
        state = pr(reviews=[review("d-morrison", "PENDING", "Ready for merge.")])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_pr_authors_own_body_approval_does_not_authorize_merge(self):
        """The self-approval property must hold across the reviews channel
        too: `gh pr review --comment` is an agent surface, so an approving
        review from the PR's own author cannot authorize its merge."""
        state = pr(
            reviews=[review("d-morrison", "COMMENTED",
                            "### Verdict\n\n**Ready for merge**")],
            author="d-morrison",
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("its own work", decision["reason"])

    def test_body_approval_from_another_human_still_allows(self):
        """The self-approval guard is keyed on the PR author, so it must not
        re-kill the allow-path ai-config#3062 exists to revive."""
        state = pr(reviews=[review("d-morrison", "COMMENTED", "Ready for merge.")],
                   author="someone-else")
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_agent_disclosed_review_body_does_not_approve(self):
        """A body declaring itself agent-written is not human approval,
        whichever login submitted the review."""
        body = ("### Verdict\n**Ready for merge** --- no findings.\n\n"
                f"Reviewed commit: {HEAD}\n\n"
                "_Posted by Claude Code (AI agent) --- not written by a human._")
        state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_body_approval_naming_a_non_head_commit_is_stale(self):
        """GitHub never dismisses a COMMENTED review, so an approval written
        before ten further pushes must not stand. The review's own
        `commit.oid` is what head-binds it; a `Reviewed commit:` footer is
        one more line, so the emptiness bar refuses this body regardless."""
        body = ("### Verdict\n**Ready for merge**\n\n"
                "Reviewed commit: bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb")
        state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_conditional_approval_headline_does_not_approve(self):
        """A human review body has no `### Verdict` structure, so its first
        line is arbitrary prose: a substring hit cannot distinguish an
        approval from a sentence explicitly withholding one."""
        for body in ("Two questions before I approve.",
                     "Who approved this design?",
                     "I'd approve if the tests covered the empty case.",
                     "Ready for merge once you rebase.",
                     "Ready to merge after the NEWS bullet lands.",
                     "Ready for merge but please fix the typo in the docstring.",
                     "Approved, though the docstring drifts from the code.",
                     "Approved except for the missing NEWS bullet."):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_approving_headline_over_findings_does_not_approve(self):
        """Findings under an approving line leave more than one non-empty
        line, so the body cannot reduce to the approval itself."""
        for body in ("Ready for merge.\n\n### Minor findings\n"
                     "- consider renaming `x`\n- the docstring drifts",
                     "No findings.\n\n- Findings: the migration is missing "
                     "a down-step.",
                     "Approved.\n\nOpen items:\n- rework the parser"):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_findings_above_the_verdict_heading_do_not_approve(self):
        """This corpus's own review layout puts `### Findings` *above*
        `### Verdict` (shared/workflow/self-review-fallback.md), so a veto
        scoped to the post-heading text would be defeated by section order
        rather than by substance. The lead-in is held to the same
        emptiness bar, so prose withholding approval above the heading
        vetoes the heading's own headline."""
        for body in ("### Findings\n\n- the migration lacks a down-step\n"
                     "- the parser drops tokens\n\n### Verdict\n\n"
                     "**Ready for merge**",
                     "Open items:\n\n### Verdict\n\nReady for merge.",
                     "I'd want tests first.\n\n### Verdict\nReady for merge."):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_withholding_prose_below_the_headline_does_not_approve(self):
        """The withholding half of a qualified approval survives a line
        break, so anchoring any test on the headline alone let the same
        sentence families through one newline lower."""
        for body in ("Ready for merge.\nBut please fix the typo in the "
                     "docstring.",
                     "Approved.\n\nThough the docstring drifts from the "
                     "code.",
                     "Approved.\n\nTwo questions before you land it.",
                     "Approved.\n\nI'd want tests for the empty case first.",
                     "Ready for merge.\n\nWhy did you drop the test?"):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_withholding_prose_below_the_verdict_heading_does_not_approve(self):
        """The mirror of the lead-in case: the same words that veto above a
        `### Verdict` heading must veto below it, or section order decides
        the merge rather than substance."""
        body = "### Verdict\nReady for merge.\n\nI'd want tests first."
        state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_findings_table_under_an_approving_headline_does_not_approve(self):
        """A table is an ordinary way to list findings, so a structural veto
        seeing bullets, numbered items, and headings only readmitted the
        sparta#1427 shape it exists to close."""
        body = ("Ready for merge.\n\n| file | issue |\n| --- | --- |\n"
                "| a.py | drops tokens |")
        state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_prose_after_the_approval_sentence_does_not_approve(self):
        """The withholding sentence carries no vetoed word, so a lexical
        veto could not see it: "Please fix the typo." and "The parser drops
        tokens." are open requests under an approving headline, and the
        second names no request verb at all. The bar after the approval
        sentence is therefore emptiness, not vocabulary."""
        for body in ("Ready for merge.\n\nPlease fix the typo in the "
                     "docstring.",
                     "Ready for merge.\n\nThe parser drops tokens.",
                     "Ready for merge.\n\nI want tests for the empty case.",
                     "Ready for merge. Please fix the typo."):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_clause_joined_request_after_the_approval_does_not_approve(self):
        """A sentence-punctuation split reads only `.`, `!`, and `?`, so
        every other clause joiner kept the open request inside the approval
        sentence and merged over it. The bar is the whole line matched end
        to end, so the joiner cannot decide the merge."""
        for body in ("Ready for merge; please fix the typo in the docstring.",
                     "Ready for merge, please fix the typo in the docstring.",
                     "Ready for merge: the parser drops tokens.",
                     "Ready for merge -- please fix the typo in the "
                     "docstring.",
                     "Ready for merge --- please fix the typo in the "
                     "docstring.",
                     "Approved --- nothing further from me."):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_quoted_or_fenced_remainder_after_the_approval_denies(self):
        """Blanking is sound in the approval direction and unsound in the
        veto direction: it would delete the region before the emptiness
        test ever saw it, so a reviewer quoting the line they want changed,
        or pasting the offending snippet in a fence, would merge over an
        open request. Nothing is blanked here, so both add lines."""
        for body in ("Ready for merge.\n\n> Please fix the typo in the "
                     "docstring.",
                     "Ready for merge.\n\n```\nPlease fix the typo.\n```"):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_lone_quoted_approval_does_not_approve(self):
        """The other half of not blanking: with the blockquote markers left
        in place, a one-line body quoting someone else's approval would
        otherwise be trimmed down to that approval."""
        for body in ("> Ready for merge.", ">> Approved"):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_praise_after_the_approval_sentence_also_does_not_approve(self):
        """The deliberate boundary of the case above: no lexical rule
        separates "The fix is exactly what I would have written." from
        "The parser drops tokens.", so both deny. Enumerating in the allow
        direction fails closed; enumerating in the veto direction
        authorizes a merge over whatever the list omits."""
        for body in ("Approved. Nice work, this is much cleaner than before.",
                     "Ready for merge. The fix is exactly what I would have "
                     "written.",
                     "Ready for merge. I checked the docs after reading the "
                     "diff."):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_pipeless_findings_table_above_the_heading_does_not_approve(self):
        """GitHub Flavored Markdown renders a table with no leading pipe
        identically, so a structural veto keyed on the leading pipe saw
        only half of them. No cell here carries findings vocabulary either,
        so nothing but the emptiness bar can deny it."""
        body = ("file | note\n--- | ---\na.py | drops tokens\n\n"
                "### Verdict\n\nReady for merge.")
        state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_mid_line_colon_nit_above_the_heading_does_not_approve(self):
        """A nit stated above the heading is a line, so the emptiness bar
        denies it wherever the colon sits. An end-anchored colon test never
        fired on "Minor: consider renaming x" at all."""
        for body in ("Minor: consider renaming x.\n\n### Verdict\n\n"
                     "Ready for merge.",
                     "One nit: rename x.\n\n### Verdict\n\n"
                     "Ready for merge."):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_body_approval_on_a_pr_opened_by_someone_else_allows(self):
        """The self-approval bound is keyed on the PR author, so it does not
        fire on a chore PR someone else opened: what stands between an
        agent's own review and an allow there is the disclosure marker
        hooks/require-agent-disclosure.py obliges it to carry. Keying the
        veto on the merging account instead would deny the human reviews
        this repo actually gets, since reviewer and merging agent share one
        login here."""
        state = pr(reviews=[review("d-morrison", "COMMENTED", "Ready for merge.",
                                   assoc="OWNER")],
                   author="dependabot[bot]")
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")
        disclosed = pr(
            reviews=[review("d-morrison", "COMMENTED",
                            "Ready for merge.\n\n_Posted by Claude Code "
                            "(AI agent) --- not written by a human._",
                            assoc="OWNER")],
            author="dependabot[bot]",
        )
        self.assertEqual(
            gate.evaluate(MERGE_CMD, disclosed)["decision"], "deny")

    def test_lead_in_above_the_verdict_heading_does_not_approve(self):
        """One bar governs both zones. Exempting the lead-in from the
        emptiness test only relocated the findings: this corpus's own
        review layout puts them above the heading, so a lexical bar there
        let "Please fix the typo." authorize the merge it denied one line
        lower. Innocuous narration denies with them, which is the
        deliberate cost -- no lexical rule separates "I read the whole
        diff." from "The parser drops tokens."""
        for body in ("I read the whole diff.\n\n### Verdict\n\n"
                     "Ready for merge.",
                     "Please fix the typo in the docstring.\n\n"
                     "### Verdict\n\nReady for merge.",
                     "The parser drops tokens.\n\n### Verdict\n\n"
                     "Ready for merge.",
                     "I want tests for the empty case.\n\n### Verdict\n\n"
                     "Ready for merge."):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_agent_disclosure_in_a_quoted_or_fenced_region_still_denies(self):
        """The marker test reads the raw body: blanking exists to stop a
        quoted *approval* counting, so running it first would let one `>`
        character delete an agent's own disclosure."""
        marker = "_Posted by Claude Code (AI agent) --- not written by a human._"
        for body in (f"Ready for merge.\n\n> {marker}",
                     f"Ready for merge.\n\n```\n{marker}\n```"):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_body_approval_on_a_non_head_review_commit_denies(self):
        """A human body carries no `Reviewed commit:` footer, so the review's
        own commit.oid is what head-binds a body-derived approval."""
        stale = review("d-morrison", "COMMENTED", "Ready for merge.",
                       commit="b" * 40)
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(reviews=[stale]))["decision"], "deny")

    def test_body_approval_without_a_review_commit_denies(self):
        """Fail closed: a payload that cannot show the review was submitted
        against the head cannot show the approval is current."""
        unbound = review("d-morrison", "COMMENTED", "Ready for merge.",
                         commit=None)
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(reviews=[unbound]))["decision"], "deny")

    def test_non_repository_reviewer_body_approval_denies(self):
        """Anyone with read access can submit a COMMENTED review, so the
        allow-path is bounded by authorAssociation; a formal APPROVED review
        is a distinct authorizing act and keeps its own fast path."""
        for assoc in ("NONE", "CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", ""):
            state = pr(reviews=[review("random-passerby", "COMMENTED",
                                       "Ready for merge.", assoc=assoc)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", assoc)
        allowed = pr(reviews=[review("random-passerby", "COMMENTED",
                                     "Ready for merge.", assoc="COLLABORATOR")])
        self.assertEqual(gate.evaluate(MERGE_CMD, allowed)["decision"], "allow")

    def test_unlabelled_follow_on_bullets_do_not_approve(self):
        """The bar is emptiness, not vocabulary: a findings list whose
        wording dodges the findings vocabulary still leaves extra lines."""
        for body in ("Ready for merge.\n\n## Notes\n\n"
                     "- the parser drops tokens\n- rename x",
                     "Approved.\n\n1. the migration lacks a down-step",
                     "No findings.\n\n### Notes\n\nJust one thought."):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)

    def test_later_non_approving_review_retracts_body_approval(self):
        """A body-derived approval is the latest word, not a sticky one: no
        DISMISSED state ever arrives for a COMMENTED review, and
        `evaluate_verdict` reads issue comments only, so nothing else sees
        the retraction."""
        state = pr(reviews=[
            review("d-morrison", "COMMENTED", "Ready for merge."),
            review("d-morrison", "COMMENTED", "Needs more work: found a blocker."),
        ])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_another_humans_not_clean_review_body_vetoes_an_approval(self):
        """The reviews channel is read in both directions: one human's
        stated blocker denies beside another human's body approval,
        whichever order the two reviews arrive in."""
        blocker = review("bob", "COMMENTED",
                         "Needs more work: the parser drops tokens.")
        approval = review("alice", "COMMENTED", "Ready for merge.")
        for reviews in ([approval, blocker], [blocker, approval]):
            decision = gate.evaluate(MERGE_CMD, pr(reviews=list(reviews)))
            self.assertEqual(decision["decision"], "deny")
            self.assertIn("not clean", decision["reason"])

    def test_not_clean_body_denies_beside_another_humans_approval(self):
        """A blocker from the human who approved earlier denies even with a
        second human's approving review standing."""
        state = pr(reviews=[
            review("alice", "COMMENTED", "Ready for merge."),
            review("bob", "COMMENTED", "Approved."),
            review("alice", "COMMENTED", "Needs more work."),
        ])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_list_marked_approval_does_not_approve(self):
        """A list marker is not emphasis, so a bulleted or numbered line
        must not trim back to the bare approval phrase."""
        for body in ("* Ready for merge.", "- Ready for merge.",
                     "1. Approved."):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)
            self.assertFalse(gate.human_review_body_approves(body), body)

    def test_struck_through_approval_does_not_approve(self):
        """Strikethrough is a retraction, not emphasis, so `~~` must not be
        trimmed back to the bare approval phrase."""
        for body in ("~~Ready for merge~~", "~~Approved~~"):
            state = pr(reviews=[review("d-morrison", "COMMENTED", body)])
            self.assertEqual(
                gate.evaluate(MERGE_CMD, state)["decision"], "deny", body)
            self.assertFalse(gate.human_review_body_approves(body), body)

    def test_body_approval_without_a_named_pr_author_denies(self):
        """The self-approval bound fails closed like every other bound here:
        a payload that cannot name the author cannot show the reviewer is
        someone else."""
        for author in (None, "absent"):
            state = pr(reviews=[review("d-morrison", "COMMENTED",
                                       "Ready for merge.")])
            if author is None:
                state["author"] = None
            else:
                del state["author"]
            decision = gate.evaluate(MERGE_CMD, state)
            self.assertEqual(decision["decision"], "deny", author)
            self.assertIn("its own work", decision["reason"])

    def test_one_character_review_commit_is_not_head_bound(self):
        short = review("d-morrison", "COMMENTED", "Ready for merge.",
                       commit=HEAD[0])
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(reviews=[short]))["decision"], "deny")

    def test_chatty_follow_up_does_not_retract_formal_approval(self):
        """Only the approval a body *established* is retractable, so
        follow-up prose cannot clobber a formal APPROVED state.

        The second sequence is the one with teeth: an approving COMMENTED
        review *between* the two makes the retraction branch reachable for
        a login whose standing is formal, so without the guard the chatty
        third review pops the APPROVED and the gate denies a merge GitHub
        itself records as approved. The first sequence passes either way."""
        state = pr(reviews=[
            review("d-morrison", "APPROVED"),
            review("d-morrison", "COMMENTED", "Thanks for the quick turnaround."),
        ])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")
        restated = pr(reviews=[
            review("d-morrison", "APPROVED"),
            review("d-morrison", "COMMENTED", "Ready for merge."),
            review("d-morrison", "COMMENTED", "Thanks for the quick turnaround."),
        ])
        self.assertEqual(
            gate.evaluate(MERGE_CMD, restated)["decision"], "allow")

    def test_bot_suffix_login_ignored_but_botlike_human_counts(self):
        """`talbot` is a human: their CHANGES_REQUESTED must deny even with a
        clean bot verdict present."""
        state = pr(
            reviews=[review("talbot", "CHANGES_REQUESTED")],
            comments=[CLEAN_VERDICT],
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")
        state2 = pr(reviews=[review("talbot", "APPROVED")])
        self.assertEqual(gate.evaluate(MERGE_CMD, state2)["decision"], "allow")

    def test_dismissed_in_place_clears(self):
        """GitHub mutates a dismissed review's state to DISMISSED in place."""
        state = pr(
            reviews=[review("d-morrison", "DISMISSED")],
            comments=[CLEAN_VERDICT],
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_dismissed_trailing_entry_also_clears(self):
        state = pr(
            reviews=[review("d-morrison", "CHANGES_REQUESTED"),
                     review("d-morrison", "DISMISSED")],
            comments=[CLEAN_VERDICT],
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_later_approval_supersedes_changes_requested(self):
        state = pr(reviews=[review("d-morrison", "CHANGES_REQUESTED"),
                            review("d-morrison", "APPROVED")])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_red_ci_denies_even_with_approval(self):
        state = pr(
            reviews=[review("d-morrison", "APPROVED")],
            checks=[{"name": "Validate & test", "conclusion": "FAILURE"}],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("Validate & test", decision["reason"])

    def test_pending_ci_denies(self):
        state = pr(comments=[CLEAN_VERDICT],
                   checks=[{"name": "demo", "status": "IN_PROGRESS"}])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_admin_flag_denied_outright(self):
        decision = gate.evaluate(
            "gh pr merge 1427 -R Lacaedemon/sparta --squash --admin",
            pr(reviews=[review("d-morrison", "APPROVED")]),
        )
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("--admin", decision["reason"])

    def test_blockquoted_verdict_does_not_shadow(self):
        """An ARD reply quoting the review's verdict section (blockquoted)
        must not become the governing verdict."""
        ard_reply = comment(
            "**Claude finished @user's task** --- replying to the review:\n"
            "> ### Verdict\n> **Ready for merge**\n\nAddressed inline."
        )
        state = pr(comments=[NEEDS_WORK_VERDICT, ard_reply])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_human_authored_verdict_comment_ignored(self):
        """Only reviewer logins can author the governing verdict; a comment
        under the user's own login cannot self-approve."""
        fake = comment("### Verdict\n**Ready for merge**", login="dem-extra1")
        decision = gate.evaluate(MERGE_CMD, pr(comments=[fake]))
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("non-reviewer login", decision["reason"])

    def test_suffixed_bot_login_verdict_counts(self):
        clean = comment("### Verdict\n**Ready for merge**", login="claude[bot]")
        self.assertEqual(gate.evaluate(MERGE_CMD, pr(comments=[clean]))["decision"], "allow")

    def test_reviewer_bot_approval_is_not_human_approval(self):
        """GraphQL reports bot logins bare (no [bot] suffix); a coderabbitai
        APPROVED review must not read as a human approval over a
        Needs-more-work verdict."""
        state = pr(
            reviews=[review("coderabbitai", "APPROVED")],
            comments=[NEEDS_WORK_VERDICT],
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_contraction_negations_deny(self):
        for phrase in ("This isn't ready for merge.",
                       "This isn't approved.",
                       "This shouldn't be approved.",
                       "I wouldn't approve this.",
                       "This cannot yet be approved."):
            body = comment(f"**Claude finished review**\n\n### Verdict\n{phrase}")
            decision = gate.evaluate(MERGE_CMD, pr(comments=[body]))
            self.assertEqual(decision["decision"], "deny", phrase)

    def test_sha_above_heading_still_checked_for_staleness(self):
        body = comment(
            "**Claude finished review**\n\n"
            "Reviewed commit: 0123456789abcdef0123456789abcdef01234567\n\n"
            "### Verdict\n**Ready for merge**"
        )
        decision = gate.evaluate(MERGE_CMD, pr(comments=[body]))
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not the current PR head", decision["reason"])

    def test_fenced_verdict_does_not_shadow(self):
        """A trusted-login comment quoting the verdict format in a code fence
        must not supersede a real not-clean verdict."""
        fenced = comment(
            "Addressed all items. The reviewer's format is:\n"
            "```\n### Verdict\n**Ready for merge**\n```"
        )
        state = pr(comments=[NEEDS_WORK_VERDICT, fenced])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_human_not_clean_verdict_denies(self):
        """A human self-review verdict counts in the deny direction: it
        supersedes an older clean bot verdict."""
        human = comment("### Verdict\n**Needs more work** --- regression found.",
                        login="d-morrison")
        state = pr(comments=[CLEAN_VERDICT, human])
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not clean", decision["reason"])

    def test_human_approval_does_not_override_not_clean_verdict(self):
        """Disagreement among reviews is not fully clean (ai-config#2274):
        a standing Needs-more-work verdict vetoes even a human APPROVED."""
        state = pr(
            reviews=[review("d-morrison", "APPROVED")],
            comments=[NEEDS_WORK_VERDICT],
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_human_approval_allows_when_verdict_absent_or_ambiguous(self):
        state = pr(reviews=[review("d-morrison", "APPROVED")],
                   comments=[DEMO_DIFF])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_status_context_state_field_gates_ci(self):
        """Classic commit statuses carry `state`, not conclusion/status."""
        for state_val in ("FAILURE", "ERROR", "PENDING"):
            state = pr(comments=[CLEAN_VERDICT],
                       checks=[{"context": "ci/legacy", "state": state_val}])
            self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"],
                             "deny", state_val)
        ok = pr(comments=[CLEAN_VERDICT],
                checks=[{"context": "ci/legacy", "state": "SUCCESS"}])
        self.assertEqual(gate.evaluate(MERGE_CMD, ok)["decision"], "allow")

    def test_hyphenated_reviewed_commit_checked_for_staleness(self):
        body = comment(
            "**Claude finished review**\n\n### Verdict\n**Ready for merge**\n\n"
            "Reviewed-Commit: 0123456789abcdef0123456789abcdef01234567"
        )
        decision = gate.evaluate(MERGE_CMD, pr(comments=[body]))
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("not the current PR head", decision["reason"])

    def test_headline_outranks_later_prose(self):
        """'Ready for merge' headline with prose mentioning a resolved
        wasn't-ready concern must classify clean."""
        body = comment(
            "**Claude finished review**\n\n### Verdict\n"
            "**Ready for merge**\n"
            "The concern that this wasn't ready is resolved.\n\n"
            f"Reviewed commit: {HEAD}"
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, pr(comments=[body]))["decision"], "allow")

    def test_graphql_merge_mutation_denied(self):
        decision = gate.evaluate(
            "gh api graphql -f query='mutation { mergePullRequest(input: {}) }'",
            pr(comments=[CLEAN_VERDICT]),
        )
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("GraphQL", decision["reason"])

    def test_untrusted_verdict_cannot_launder_standing_veto(self):
        """A later non-reviewer comment with a bare ### Verdict heading must
        not supersede a trusted Needs-more-work verdict -- with or without a
        human approval on file (round-4 veto-laundering case)."""
        stray = comment("### Verdict\n**Ready for merge**", login="dem-extra1")
        vague = comment("### Verdict\nSee discussion above.", login="dem-extra1")
        for later in (stray, vague):
            state = pr(
                reviews=[review("d-morrison", "APPROVED")],
                comments=[NEEDS_WORK_VERDICT, later],
            )
            self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"],
                             "deny", later["body"])

    def test_untrusted_clean_does_not_shadow_trusted_clean(self):
        """A later ARD summary with a ### Verdict heading must not flip a
        legitimately clean trusted verdict into a deny."""
        stray = comment("### Verdict\n**Ready for merge**", login="dem-extra1")
        state = pr(comments=[CLEAN_VERDICT, stray])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_stale_untrusted_verdict_superseded_by_same_login(self):
        """ai-config#5698: a fallback verdict on an earlier head stops denying
        once the same login posts a verdict naming the current head; another
        login's re-review, or none, leaves it denying."""
        old = "9e89282a" + "0" * 32
        stale = comment(f"### Verdict\n**Ready for merge**\n\nReviewed commit: {old}",
                        login="d-morrison")
        fresh = comment(f"### Verdict\n**Ready for merge**\n\nReviewed commit: {HEAD}",
                        login="d-morrison")
        other = comment(f"### Verdict\n**Ready for merge**\n\nReviewed commit: {HEAD}",
                        login="dem-extra1")
        blocking = comment(f"### Verdict\n**Needs more work**\n\nReviewed commit: {HEAD}",
                           login="d-morrison")
        stale_veto = comment(f"### Verdict\n**Needs more work**\n\nReviewed commit: {old}",
                             login="d-morrison")
        no_commit = comment("### Verdict\n**Ready for merge**", login="d-morrison")
        vague = comment("Addressed it.\n\n### Verdict\nsee above", login="d-morrison")
        stale_vague = comment(f"### Verdict\nsee above\n\nReviewed commit: {old}",
                              login="d-morrison")
        cases = [
            ([CLEAN_VERDICT, stale, fresh], "allow"),
            ([CLEAN_VERDICT, stale], "deny"),
            ([CLEAN_VERDICT, stale, other], "deny"),
            ([CLEAN_VERDICT, fresh, stale], "deny"),
            ([CLEAN_VERDICT, stale, blocking], "deny"),
            # A stale veto keeps binding, even after a same-login clean.
            ([CLEAN_VERDICT, stale_veto, fresh], "deny"),
            # So does a stale verdict that reads ambiguous on its own commit.
            ([CLEAN_VERDICT, stale_vague, fresh], "deny"),
            # A re-review that names no commit, or is ambiguous, supersedes
            # nothing.
            ([CLEAN_VERDICT, stale, no_commit], "deny"),
            ([CLEAN_VERDICT, stale, vague], "deny"),
            ([CLEAN_VERDICT, stale_veto, vague], "deny"),
        ]
        for comments, want in cases:
            got = gate.evaluate(MERGE_CMD, pr(comments=comments))["decision"]
            self.assertEqual(got, want, [c["body"][:40] for c in comments])

    def test_unclosed_fence_in_trusted_verdict_fails_ambiguous(self):
        """An unpaired fence swallowing the reviewer's own not-clean verdict
        must not read as verdict-free (which could resurrect an older clean
        verdict); it classifies ambiguous and denies."""
        swallowed = comment(
            "**Claude finished review**\n\n```\n### Verdict\n"
            "**Needs more work**\n\nno closing fence follows\n```extra\n"
        )
        state = pr(comments=[CLEAN_VERDICT, swallowed])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "deny")

    def test_inline_code_span_mention_does_not_reclassify(self):
        """A trusted follow-up merely mentioning the `### Verdict` marker in
        prose must not demote a standing clean verdict to ambiguous."""
        mention = comment(
            "Formatting note: reviews end with a `### Verdict` section."
        )
        state = pr(comments=[CLEAN_VERDICT, mention])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_verdict_section_isolated_from_findings_prose(self):
        """A 'needs more work' mention in findings prose above the verdict
        heading must not flip a clean verdict."""
        body = comment(
            "**Claude finished review**\n\nRound 1 said this needs more work; "
            "that is now addressed.\n\n### Verdict\n**Ready for merge**\n\n"
            f"Reviewed commit: {HEAD}"
        )
        self.assertEqual(gate.evaluate(MERGE_CMD, pr(comments=[body]))["decision"], "allow")


def gh_result(rc=0, stdout="", stderr=""):
    return MagicMock(returncode=rc, stdout=stdout, stderr=stderr)


def run_origin(workflow, event="pull_request"):
    """The `gh` result for one Actions run's workflow file and event."""
    return gh_result(stdout=f".github/workflows/{workflow}.yml\t{event}\n")


class TestMain(unittest.TestCase):
    def run_main(self, payload, view=None, comments=None, side_effect=None):
        """Run main() with `gh` mocked: first call is `gh pr view`, second is
        the paginated comments fetch, third is the paginated inline review
        comments fetch, fourth is the paginated check-runs fetch, fifth is the review threads."""
        stdout = io.StringIO()
        if side_effect is None:
            state = view if view is not None else pr()
            view_payload = {k: state[k] for k in
                            ("url", "author", "reviews",
                             "statusCheckRollup", "headRefOid", "reviewRequests") if k in state}
            side_effect = [
                gh_result(stdout=json.dumps(view_payload)),
                gh_result(stdout=json.dumps(comments if comments is not None
                                            else state["comments"])),
                gh_result(stdout=json.dumps(state.get("reviewComments", []))),
                gh_result(stdout=json.dumps([])),
                gh_result(stdout=json.dumps(state.get("reviewThreads", []))),
            ]
        else:
            # The review-threads fetch is the last call; an explicit list
            # describes the earlier ones, so it gets an empty thread list.
            side_effect = list(side_effect) + [gh_result(stdout=json.dumps([]))]
        with patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), \
             patch.object(sys, "stdout", stdout), \
             patch.object(gate.subprocess, "run", side_effect=side_effect) as run_mock:
            gate.main()
        return json.loads(stdout.getvalue()), run_mock

    def payload(self, cmd, name="run_command"):
        return {"toolCall": {"name": name, "args": {"CommandLine": cmd, "Cwd": "."}}}

    def test_non_run_command_allowed(self):
        decision, run_mock = self.run_main(self.payload("x", name="send_message"))
        self.assertEqual(decision["decision"], "allow")
        run_mock.assert_not_called()

    def test_non_merge_command_allowed(self):
        decision, run_mock = self.run_main(self.payload("git status"))
        self.assertEqual(decision["decision"], "allow")
        run_mock.assert_not_called()

    def test_git_merge_origin_main_not_gated(self):
        """Syncing main INTO the branch is the mandated direction; the gate
        must not block it (it cannot merge into main)."""
        decision, run_mock = self.run_main(self.payload("git merge origin/main"))
        self.assertEqual(decision["decision"], "allow")
        run_mock.assert_not_called()

    def test_chained_merge_denied(self):
        base = "gh pr merge 5 -R o/r"
        for cmd in (f"gh pr create; {base}", f"true && {base}",
                    f"{base} || true", f"echo hi | {base}",
                    f"true & {base}", f"{base} --subject $(cat t)",
                    f"{base}\ngit push"):
            decision, _ = self.run_main(self.payload(cmd), side_effect=[])
            self.assertEqual(decision["decision"], "deny", cmd)

    def test_quoted_parentheses_and_semicolons_in_non_merge_command_not_gated(self):
        """gh commands with parentheses or semicolons in titles/bodies are not misidentified as chained merges (ai-config#4326)."""
        for cmd in (
            'gh issue create -R owner/repo --title "fix merge (notes)"',
            'gh issue create -R owner/repo --title "fix: merge; notes"',
            'gh pr comment 123 --body "Merge (rebase) will happen next"',
        ):
            decision, run_mock = self.run_main(self.payload(cmd))
            self.assertEqual(decision["decision"], "allow", cmd)
            run_mock.assert_not_called()

    def test_quoted_parentheses_in_merge_subject_not_denied_as_chained(self):
        """Parentheses in quoted --subject or --body do not trigger chained merge denial (ai-config#4326)."""
        cmd = 'gh pr merge 1427 -R Lacaedemon/sparta --squash --subject "fix(hooks): test (#4308)" --body "Closes #4308"'
        decision, run_mock = self.run_main(
            self.payload(cmd),
            view=pr(comments=[CLEAN_VERDICT]),
        )
        self.assertEqual(decision["decision"], "allow")

    def test_quoted_escaped_backticks_and_dollars_in_merge_subject_not_denied_as_chained(self):
        """Escaped backticks or dollars in quoted --subject or --body do not trigger chained merge denial (ai-config#4326)."""
        for cmd in (
            r'gh pr merge 1427 -R Lacaedemon/sparta --squash --subject "fix: handle \`foo\` case" --body "Closes #1"',
            r'gh pr merge 1427 -R Lacaedemon/sparta --squash --subject "fix: cost \$100 case" --body "Closes #1"',
        ):
            decision, run_mock = self.run_main(
                self.payload(cmd),
                view=pr(comments=[CLEAN_VERDICT]),
            )
            self.assertEqual(decision["decision"], "allow", cmd)

    def test_mask_shell_literals_unit(self):
        """Unit tests for mask_shell_literals covering escaped characters and substitutions (ai-config#4326)."""
        # Escaped backticks/dollars in double quotes are masked
        self.assertEqual(
            gate.mask_shell_literals(r'--subject "fix: handle \`foo\` case \$100"'),
            '--subject "' + ('_' * 30) + '"',
        )
        # Single-quoted literals are masked
        self.assertEqual(
            gate.mask_shell_literals("--subject 'fix: `foo` $100'"),
            "--subject '" + ("_" * 15) + "'",
        )
        # Unescaped command substitutions in double quotes are preserved
        self.assertEqual(
            gate.mask_shell_literals('echo "prefix $(whoami) suffix"'),
            'echo "_______$(whoami)_______"',
        )
        self.assertEqual(
            gate.mask_shell_literals('echo "prefix `whoami` suffix"'),
            'echo "_______`whoami`_______"',
        )

    def test_gh_api_merge_resolves_pr_from_url(self):
        """The API route must gate the PR named in the URL, not the
        checked-out branch's PR."""
        decision, run_mock = self.run_main(
            self.payload("gh api repos/Lacaedemon/sparta/pulls/1427/merge -X PUT"),
            view=pr(comments=[NEEDS_WORK_VERDICT]),
        )
        self.assertEqual(decision["decision"], "deny")
        view_cmd = run_mock.call_args_list[0][0][0]
        self.assertIn("1427", view_cmd)
        self.assertIn("--repo", view_cmd)
        self.assertIn("Lacaedemon/sparta", view_cmd)

    def test_flags_before_number_resolves_target(self):
        """`gh pr merge --squash 1427 -R o/r` must gate #1427, not the
        checked-out branch's PR."""
        decision, run_mock = self.run_main(
            self.payload("gh pr merge --squash 1427 -R Lacaedemon/sparta"),
            view=pr(comments=[NEEDS_WORK_VERDICT]),
        )
        self.assertEqual(decision["decision"], "deny")
        view_cmd = run_mock.call_args_list[0][0][0]
        self.assertIn("1427", view_cmd)

    def test_null_toolcall_fields_do_not_crash(self):
        for payload in ({"toolCall": None},
                        {"toolCall": {"name": "run_command", "args": None}},
                        {"toolCall": {"name": "run_command",
                                      "args": {"CommandLine": None}}}):
            stdout = io.StringIO()
            with patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), \
                 patch.object(sys, "stdout", stdout):
                gate.main()
            decision = json.loads(stdout.getvalue())
            self.assertEqual(decision["decision"], "allow", payload)

    def test_malformed_stdin_fails_closed(self):
        stdout = io.StringIO()
        with patch.object(sys, "stdin", io.StringIO("not json")), \
             patch.object(sys, "stdout", stdout), \
             patch.object(sys, "stderr", io.StringIO()) as stderr, \
             self.assertRaises(SystemExit) as stop:
            gate.main()
        # Exit 2 with stderr blocks in Claude Code; Antigravity reads stdout.
        self.assertEqual(stop.exception.code, 2)
        self.assertIn("could not parse", stderr.getvalue())
        out = json.loads(stdout.getvalue())
        self.assertEqual(out["decision"], "deny")
        self.assertNotIn("hookSpecificOutput", out)

    def test_graphql_merge_denied_via_main_without_gh_call(self):
        """The GraphQL denial must be reachable from main()'s trigger, and
        must not depend on fetching any PR state."""
        for mutation in ("mergePullRequest", "enablePullRequestAutoMerge"):
            cmd = ("gh api graphql -f query='mutation {{ "
                   "{}(input: {{}}) }}'").format(mutation)
            decision, run_mock = self.run_main(self.payload(cmd), side_effect=[])
            self.assertEqual(decision["decision"], "deny", mutation)
            run_mock.assert_not_called()

    def test_placeholder_api_merge_gated_via_cwd(self):
        """gh api repos/{owner}/{repo}/pulls/N/merge must be gated, resolving
        the PR from Cwd (no --repo flag) exactly as gh itself would."""
        decision, run_mock = self.run_main(
            self.payload("gh api repos/{owner}/{repo}/pulls/1427/merge -X PUT"),
            view=pr(comments=[NEEDS_WORK_VERDICT]),
        )
        self.assertEqual(decision["decision"], "deny")
        view_cmd = run_mock.call_args_list[0][0][0]
        self.assertIn("1427", view_cmd)
        self.assertNotIn("--repo", view_cmd)

    def test_inherited_flag_between_group_and_subcommand_gated(self):
        """gh accepts -R between the command group and the subcommand."""
        for cmd in ("gh pr -R Lacaedemon/sparta merge 1427 --squash",
                    "gh pr --repo Lacaedemon/sparta merge 1427"):
            decision, run_mock = self.run_main(
                self.payload(cmd), view=pr(comments=[NEEDS_WORK_VERDICT]))
            self.assertEqual(decision["decision"], "deny", cmd)
            view_cmd = run_mock.call_args_list[0][0][0]
            self.assertIn("1427", view_cmd)
            run_mock.reset_mock()

    def test_merge_word_as_search_term_not_gated(self):
        """A non-merge gh pr subcommand mentioning 'merge' as data must not
        trigger the gate."""
        for cmd in ("gh pr list -R o/r --search merge",
                    "gh pr view 5 -R o/r --json mergeable"):
            decision, run_mock = self.run_main(self.payload(cmd))
            self.assertEqual(decision["decision"], "allow", cmd)
            run_mock.assert_not_called()

    def test_substitution_wrapped_merge_denied(self):
        """A merge wrapped in command substitution or a subshell must still
        register and be denied by the chain check."""
        base = "gh pr merge 5 -R o/r"
        backtick = chr(96)
        # side_effect=[] makes any gh call fail loudly: these four must be
        # denied by the chain check alone, before any state fetch.
        for cmd in (f"VAR=$({base})", f'VAR="$({base})"',
                    f"VAR={backtick}{base}{backtick}", f'VAR="{backtick}{base}{backtick}"',
                    f"echo $({base})", f'echo "$({base})"',
                    f'echo "{backtick}{base}{backtick}"',
                    f"({base})", f'({base} --subject "fix(hooks): test")'):
            decision, _ = self.run_main(self.payload(cmd), side_effect=[])
            self.assertEqual(decision["decision"], "deny", cmd)
            self.assertIn("chained", decision["reason"], cmd)
        # An absolute-path gh is a plain merge: it resolves and gates PR 5.
        decision, run_mock = self.run_main(
            self.payload(f"/opt/homebrew/bin/{base} --squash"),
            view=pr(comments=[NEEDS_WORK_VERDICT]),
        )
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("5", run_mock.call_args_list[0][0][0])

    def test_gh_stack_merge_gated(self):
        decision, _ = self.run_main(
            self.payload("gh stack merge 7 -R o/r"),
            view=pr(comments=[NEEDS_WORK_VERDICT]),
        )
        self.assertEqual(decision["decision"], "deny")

    def test_gh_view_failure_denies(self):
        decision, _ = self.run_main(self.payload(MERGE_CMD),
                                    side_effect=[gh_result(rc=1, stderr="boom")])
        self.assertEqual(decision["decision"], "deny")

    def test_comments_fetch_failure_denies(self):
        state = pr(comments=[CLEAN_VERDICT])
        view_payload = {k: state[k] for k in
                        ("url", "author", "reviews", "statusCheckRollup",
                         "headRefOid")}
        decision, _ = self.run_main(
            self.payload(MERGE_CMD),
            side_effect=[gh_result(stdout=json.dumps(view_payload)),
                         gh_result(rc=1, stderr="rate limited")],
        )
        self.assertEqual(decision["decision"], "deny")

    def test_comments_fetched_via_paginated_rest(self):
        _, run_mock = self.run_main(
            self.payload(MERGE_CMD), view=pr(comments=[CLEAN_VERDICT]))
        api_cmd = run_mock.call_args_list[1][0][0]
        self.assertIn("api", api_cmd)
        self.assertIn("--paginate", api_cmd)
        self.assertIn("repos/Lacaedemon/sparta/issues/1427/comments", api_cmd)

    def test_multi_page_comments_merged_latest_governs(self):
        """--paginate emits one JSON array per page; the last page's verdict
        must govern."""
        state = pr()
        view_payload = {k: state[k] for k in
                        ("url", "author", "reviews", "statusCheckRollup",
                         "headRefOid")}
        pages = (json.dumps([NEEDS_WORK_VERDICT]) + "\n"
                 + json.dumps([CLEAN_VERDICT]))
        decision, _ = self.run_main(
            self.payload(MERGE_CMD),
            side_effect=[gh_result(stdout=json.dumps(view_payload)),
                         gh_result(stdout=pages),
                         gh_result(stdout=json.dumps([])),
                         gh_result(stdout=json.dumps([]))],
        )
        self.assertEqual(decision["decision"], "allow")

    def test_review_comments_fetched_via_paginated_rest(self):
        """`fetch_pr_data` must fetch the PR's INLINE review comments (a
        different REST endpoint from the issue-comments fetch above) so
        `latest_bot_review_states`'s carve-out can confirm no current-head
        inline item exists before skipping a negative-header round
        ([ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008))."""
        _, run_mock = self.run_main(
            self.payload(MERGE_CMD), view=pr(comments=[CLEAN_VERDICT]))
        api_cmd = run_mock.call_args_list[2][0][0]
        self.assertIn("api", api_cmd)
        self.assertIn("--paginate", api_cmd)
        self.assertIn("repos/Lacaedemon/sparta/pulls/1427/comments", api_cmd)

    def test_review_comments_fetch_failure_denies(self):
        state = pr(comments=[CLEAN_VERDICT])
        view_payload = {k: state[k] for k in
                        ("url", "author", "reviews", "statusCheckRollup",
                         "headRefOid", "reviewRequests") if k in state}
        decision, _ = self.run_main(
            self.payload(MERGE_CMD),
            side_effect=[gh_result(stdout=json.dumps(view_payload)),
                         gh_result(stdout=json.dumps(state["comments"])),
                         gh_result(rc=1, stderr="rate limited")],
        )
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("inline review comments", decision["reason"])

    def test_check_runs_fetched_via_rest(self):
        _, run_mock = self.run_main(
            self.payload(MERGE_CMD), view=pr(comments=[CLEAN_VERDICT]))
        api_cmd = run_mock.call_args_list[3][0][0]
        self.assertIn("api", api_cmd)
        self.assertIn("--paginate", api_cmd)
        self.assertIn(f"repos/Lacaedemon/sparta/commits/{HEAD}/check-runs", api_cmd)

    def test_check_runs_fetch_failure_denies(self):
        state = pr(comments=[CLEAN_VERDICT])
        view_payload = {k: state[k] for k in
                        ("url", "author", "reviews", "statusCheckRollup",
                         "headRefOid", "reviewRequests") if k in state}
        decision, _ = self.run_main(
            self.payload(MERGE_CMD),
            side_effect=[gh_result(stdout=json.dumps(view_payload)),
                         gh_result(stdout=json.dumps(state["comments"])),
                         gh_result(stdout=json.dumps([])),
                         gh_result(rc=1, stderr="check-runs fetch failed")],
        )
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("commit check-runs", decision["reason"])

    def test_in_flight_copilot_check_run_denies(self):
        state = pr(comments=[CLEAN_VERDICT])
        view_payload = {k: state[k] for k in
                        ("url", "author", "reviews", "statusCheckRollup",
                         "headRefOid", "reviewRequests") if k in state}
        check_runs = [{"name": "copilot-pull-request-reviewer", "status": "in_progress", "conclusion": ""}]
        decision, _ = self.run_main(
            self.payload(MERGE_CMD),
            side_effect=[gh_result(stdout=json.dumps(view_payload)),
                         gh_result(stdout=json.dumps(state["comments"])),
                         gh_result(stdout=json.dumps([])),
                         gh_result(stdout=json.dumps(check_runs))],
        )
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("copilot-pull-request-reviewer", decision["reason"])

    def test_check_runs_from_rest_deduplicates_against_existing_rollup(self):
        existing_run = {
            "name": "validate",
            "status": "COMPLETED",
            "conclusion": "SUCCESS",
            "workflowName": "validate",
            "detailsUrl": "https://github.com/Lacaedemon/sparta/runs/101",
            "completedAt": "2026-09-29T08:00:00Z",
        }
        state = pr(comments=[CLEAN_VERDICT], checks=[existing_run])
        view_payload = {k: state[k] for k in
                        ("url", "author", "reviews", "statusCheckRollup",
                         "headRefOid", "reviewRequests") if k in state}
        # REST returns a copy of the same run by details_url but marked cancelled.
        # Without deduplication, this duplicate appends and denies merge.
        # With deduplication by detailsUrl, it is skipped and merge allows.
        rest_check_runs = [{
            "name": "validate",
            "status": "completed",
            "conclusion": "cancelled",
            "details_url": "https://github.com/Lacaedemon/sparta/runs/101",
            "completed_at": "2026-09-29T08:00:00Z",
        }]
        decision, _ = self.run_main(
            self.payload(MERGE_CMD),
            side_effect=[gh_result(stdout=json.dumps(view_payload)),
                         gh_result(stdout=json.dumps(state["comments"])),
                         gh_result(stdout=json.dumps([])),
                         gh_result(stdout=json.dumps(rest_check_runs))],
        )
        self.assertEqual(decision["decision"], "allow")

    def test_check_runs_from_rest_superseded_cancelled_run_with_timestamp_allows(self):
        state = pr(comments=[CLEAN_VERDICT], checks=[])
        view_payload = {k: state[k] for k in
                        ("url", "author", "reviews", "statusCheckRollup",
                         "headRefOid", "reviewRequests") if k in state}
        # REST returns the newer successful run FIRST and older cancelled run SECOND.
        # Without timestamps, index ordering (0 vs 1) fails the superseded check.
        # With timestamps extracted, 08:10 > 08:00 clears the cancelled run.
        rest_check_runs = [
            {
                "name": "custom-ci",
                "status": "completed",
                "conclusion": "success",
                "completed_at": "2026-09-29T08:10:00Z",
            },
            {
                "name": "custom-ci",
                "status": "completed",
                "conclusion": "cancelled",
                "completed_at": "2026-09-29T08:00:00Z",
            },
        ]
        decision, _ = self.run_main(
            self.payload(MERGE_CMD),
            side_effect=[gh_result(stdout=json.dumps(view_payload)),
                         gh_result(stdout=json.dumps(state["comments"])),
                         gh_result(stdout=json.dumps([])),
                         gh_result(stdout=json.dumps(rest_check_runs))],
        )
        self.assertEqual(decision["decision"], "allow")

    def test_check_runs_from_rest_concurrency_cancelled_run_superseded_by_workflow(self):
        """A cancelled check-run from an earlier superseded run is cleared when the workflow later succeeded."""
        state = pr(
            comments=[CLEAN_VERDICT],
            checks=[
                {
                    "name": "review / preempt-previous",
                    "workflowName": "Claude Code Review",
                    "conclusion": "SUCCESS",
                    "status": "COMPLETED",
                    "completedAt": "2026-10-07T08:00:37Z",
                    "detailsUrl": "https://github.com/o/r/actions/runs/2/job/1",
                },
                {
                    "name": "review / require-clean-verdict",
                    "workflowName": "Claude Code Review",
                    "conclusion": "SUCCESS",
                    "status": "COMPLETED",
                    "completedAt": "2026-10-07T08:04:20Z",
                    "detailsUrl": "https://github.com/o/r/actions/runs/2/job/2",
                },
            ],
        )
        view_payload = {k: state[k] for k in
                        ("url", "author", "reviews", "statusCheckRollup",
                         "headRefOid", "reviewRequests") if k in state}
        rest_check_runs = [
            {
                "name": "review / preempt-previous",
                "status": "completed",
                "conclusion": "cancelled",
                "completed_at": "2026-10-07T08:00:50Z",
                "details_url": "https://github.com/o/r/actions/runs/1/job/1",
            },
        ]
        decision, _ = self.run_main(
            self.payload(MERGE_CMD),
            side_effect=[gh_result(stdout=json.dumps(view_payload)),
                         gh_result(stdout=json.dumps(state["comments"])),
                         gh_result(stdout=json.dumps([])),
                         gh_result(stdout=json.dumps(rest_check_runs)),
                         run_origin("claude-review"), run_origin("claude-review")],
        )
        self.assertEqual(decision["decision"], "allow")

    def test_cancelled_check_with_later_succeeding_unrelated_sibling_job_denies(self):
        """A cancelled check must NOT be cleared by a later-succeeding unrelated job in the same workflow."""
        state = pr(
            comments=[CLEAN_VERDICT],
            checks=[
                {
                    "name": "build",
                    "workflowName": "CI",
                    "conclusion": "CANCELLED",
                    "status": "COMPLETED",
                    "completedAt": "2026-10-07T08:00:00Z",
                    "detailsUrl": "https://github.com/o/r/actions/runs/1/job/1",
                },
                {
                    "name": "lint",
                    "workflowName": "CI",
                    "conclusion": "SUCCESS",
                    "status": "COMPLETED",
                    "completedAt": "2026-10-07T08:05:00Z",
                    "detailsUrl": "https://github.com/o/r/actions/runs/1/job/2",
                },
            ],
        )
        decision = gate.evaluate(MERGE_CMD, state)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("build", decision["reason"])

    def rest_cancelled_after_success(self, *run_lookups, rollup=None):
        """Decide a merge whose REST rows show run 1 succeeding, then run 2 cancelled."""
        state = pr(comments=[CLEAN_VERDICT], checks=[])
        if rollup:
            state["statusCheckRollup"] = rollup
        view_payload = {k: state[k] for k in
                        ("url", "author", "reviews", "statusCheckRollup",
                         "headRefOid", "reviewRequests") if k in state}
        rows = [
            {"name": "validate", "status": "completed", "conclusion": conclusion,
             "completed_at": f"2026-12-22T08:0{run}:00Z",
             "details_url": f"https://github.com/o/r/actions/runs/{run}/job/1"}
            for run, conclusion in ((1, "success"), (2, "cancelled"))
        ]
        return self.run_main(
            self.payload(MERGE_CMD),
            side_effect=[gh_result(stdout=json.dumps(view_payload)),
                         gh_result(stdout=json.dumps(state["comments"])),
                         gh_result(stdout=json.dumps([])),
                         gh_result(stdout=json.dumps(rows)), *run_lookups],
        )[0]

    def test_rest_cancelled_run_beside_success_of_its_workflow_allows(self):
        """The cancelled run came last, and both runs are of one workflow (ai-config#7129)."""
        self.assertEqual(
            self.rest_cancelled_after_success(run_origin("validate"), run_origin("validate"))["decision"],
            "allow")

    def test_rest_cancelled_pr_run_beside_dispatched_success_allows(self):
        """A dispatched run and a pull_request run both evaluate the PR."""
        self.assertEqual(
            self.rest_cancelled_after_success(
                run_origin("validate"), run_origin("validate", "workflow_dispatch"))["decision"],
            "allow")

    def test_rest_cancelled_run_beside_other_success_denies(self):
        """Another workflow, a push run, or a run that cannot be read excuses nothing."""
        failed = gh_result(rc=1, stderr="HTTP 403")
        lookups = {
            "another workflow": (run_origin("lint"), run_origin("validate")),
            "push success": (run_origin("validate"), run_origin("validate", "push")),
            "cancelled run unreadable": (failed,),
            "success unreadable": (run_origin("validate"), failed),
            "lookup timed out": (gate.subprocess.TimeoutExpired("gh", 2),),
        }
        for label, results in lookups.items():
            with self.subTest(label):
                self.assertEqual(self.rest_cancelled_after_success(*results)["decision"], "deny")

    def test_cancelled_run_beside_same_named_workflow_denies(self):
        """The rollup shows a display name, which another workflow file may share."""
        rollup = [{"name": "validate", "workflowName": "CI", "status": "COMPLETED",
                   "conclusion": "SUCCESS", "completedAt": "2026-12-22T08:01:00Z",
                   "detailsUrl": "https://github.com/o/r/actions/runs/1/job/1"}]
        self.assertEqual(
            self.rest_cancelled_after_success(
                run_origin("lint"), run_origin("validate"), rollup=rollup)["decision"],
            "deny")

    def test_run_lookups_are_bounded(self):
        rollup = [{"name": "validate", "conclusion": conclusion,
                   "detailsUrl": f"https://github.com/o/r/actions/runs/{run}/job/1"}
                  for run, conclusion in enumerate(["CANCELLED"] + ["SUCCESS"] * 40)]
        answers = [run_origin("validate")] + [run_origin("lint")] * 40
        with patch.object(gate.subprocess, "run", side_effect=answers) as lookup:
            gate.mark_cancelled_after_pass(rollup, "o/r", None)
        self.assertEqual(lookup.call_count, gate.MAX_RUN_LOOKUPS)
        self.assertFalse(rollup[0]["sameJobPassed"])

    def test_check_runs_from_rest_unresolved_cancelled_run_denies(self):
        state = pr(comments=[CLEAN_VERDICT], checks=[])
        view_payload = {k: state[k] for k in
                        ("url", "author", "reviews", "statusCheckRollup",
                         "headRefOid", "reviewRequests") if k in state}
        # REST returns an older successful run followed by a newer cancelled run
        rest_check_runs = [
            {
                "name": "custom-ci",
                "status": "completed",
                "conclusion": "success",
                "completed_at": "2026-09-29T08:00:00Z",
            },
            {
                "name": "custom-ci",
                "status": "completed",
                "conclusion": "cancelled",
                "completed_at": "2026-09-29T08:10:00Z",
            },
        ]
        decision, _ = self.run_main(
            self.payload(MERGE_CMD),
            side_effect=[gh_result(stdout=json.dumps(view_payload)),
                         gh_result(stdout=json.dumps(state["comments"])),
                         gh_result(stdout=json.dumps([])),
                         gh_result(stdout=json.dumps(rest_check_runs))],
        )
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("custom-ci", decision["reason"])

    def test_repo_flag_forwarded(self):
        _, run_mock = self.run_main(
            self.payload("gh pr merge 9 -R Morrison-Lab/ai-config --squash"),
            view=pr(comments=[CLEAN_VERDICT],
                    url="https://github.com/Morrison-Lab/ai-config/pull/9"),
        )
        view_cmd = run_mock.call_args_list[0][0][0]
        self.assertIn("--repo", view_cmd)
        self.assertIn("Morrison-Lab/ai-config", view_cmd)
        self.assertIn("9", view_cmd)

    def test_clean_verdict_end_to_end_allows(self):
        decision, _ = self.run_main(
            self.payload(MERGE_CMD), view=pr(comments=[CLEAN_VERDICT]))
        self.assertEqual(decision["decision"], "allow")


def verdict_comment(prose, payload_json=None, commit=HEAD, login="github-actions"):
    """A reviewer comment carrying a `### Verdict` heading.

    `payload_json` is appended verbatim as the structured `review-data`
    trailer, flush left, the way the reviewer prompt renders it.
    """
    body = "**Claude finished review**\n\n### Verdict\n" + prose
    if commit:
        body += "\n\nReviewed commit: " + commit
    if payload_json is not None:
        body += "\n\n<!-- review-data: " + payload_json + " -->"
    return comment(body, login=login)


def payload(verdict="CLEAN", findings=(), schema="1.0"):
    """Serialize a `review-data` payload body.

    `findings` and `schema` accept the sentinel `None` to OMIT the key, which
    is the case both `payload_is_clean` and the `schema_version` fast path
    turn on -- an omitted required key is a commoner model failure than a
    wrong-typed one.
    """
    data = {}
    if schema is not None:
        data["schema_version"] = schema
    if verdict is not None:
        data["verdict"] = verdict
    if findings is not None:
        data["findings"] = list(findings) if isinstance(findings, tuple) else findings
    return json.dumps(data)


class StructuredReviewDataTests(unittest.TestCase):
    """`review-data` parity with scripts/lib/review_payload.py (#3628).

    The gate is deliberately import-free (see `extract_request_names`), so it
    carries its own copy of the payload reader. These cases pin the copy's
    behaviour, and `ReviewPayloadParityTests` below pins it against the shared
    module so the duplication cannot drift silently.
    """

    def classify(self, c):
        return gate.classify_verdict_body(c["body"], HEAD)

    def test_clean_payload_beside_unrecognized_prose_is_clean(self):
        """The reported symptom: prose the phrase scan cannot read, plus a
        payload that says CLEAN. Was `ambiguous`, is now `clean`."""
        c = verdict_comment("**Content review: no defects found**",
                            payload("CLEAN", []))
        self.assertEqual(self.classify(c), "clean")

    def test_clean_payload_end_to_end_allows(self):
        state = pr(comments=[verdict_comment(
            "**Content review: no defects found**", payload("CLEAN", []))])
        self.assertEqual(gate.evaluate(MERGE_CMD, state)["decision"], "allow")

    def test_not_clean_payload_outranks_clean_prose(self):
        c = verdict_comment("**Ready for merge** --- nothing left.",
                            payload("NOT_CLEAN", []))
        self.assertEqual(self.classify(c), "not-clean")

    def test_payload_with_neither_verdict_withholds_clean_prose(self):
        c = verdict_comment("**Ready for merge**", payload("SKIPPED", []))
        self.assertEqual(self.classify(c), "ambiguous")

    def test_findings_block_despite_clean_verdict(self):
        c = verdict_comment("**Ready for merge**",
                            payload("CLEAN", [{"title": "boom"}]))
        self.assertEqual(self.classify(c), "not-clean")

    def test_malformed_findings_block(self):
        c = verdict_comment("**Ready for merge**",
                            payload("CLEAN", "3 defects listed above"))
        self.assertEqual(self.classify(c), "not-clean")

    def test_clean_payload_without_findings_key_does_not_clear(self):
        """No `findings` key means the payload cannot clear on its own, so the
        prose scan decides and unreadable prose stays ambiguous."""
        c = verdict_comment("**Content review: no defects found**",
                            payload("CLEAN", None))
        self.assertEqual(self.classify(c), "ambiguous")

    def test_payload_without_schema_version_does_not_clear(self):
        r"""A payload missing the contract's version marker may block, never
        clear -- for EVERY accepted spelling of a clean verdict, not just the
        one whose letters happen to miss `CLEAN_VERDICT_RE`.

        The single-spelling version of this test passed on `"CLEAN"` alone,
        and only because the quote character sits between `verdict` and the
        word, so `verdict[:*\s]+...clean` failed to match. `"approved"` has no
        such luck: it matches `approved?` outright, and the test named for the
        never-clear invariant sat green while the invariant was false.
        """
        for spelling in ("CLEAN", "clean", "approved", "approve",
                         "READY_FOR_MERGE", "Ready For Merge", "ready to merge"):
            with self.subTest(spelling=spelling):
                c = verdict_comment(
                    "**Content review: inconclusive, needs a human look**",
                    payload(spelling, [], schema=None))
                self.assertEqual(self.classify(c), "ambiguous")
                self.assertEqual(
                    gate.evaluate(MERGE_CMD, pr(comments=[c]))["decision"],
                    "deny")

    def test_payload_json_is_not_prose_for_the_phrase_scan(self):
        """The payload's raw JSON is text. Left in the body it votes twice --
        once as structured data, once as prose -- so a malformed payload the
        structured path correctly declines to trust could still clear through
        `CLEAN_VERDICT_RE`.

        Asserted with prose that carries no clean phrase of its own, so the
        only possible source of a clean reading is the payload's own JSON.
        """
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Content review: inconclusive, needs a human look**\n\n"
                "Reviewed commit: " + HEAD + "\n\n"
                "<!-- review-data: "
                + payload("approved", [], schema=None) + " -->")
        self.assertEqual(gate.classify_verdict_body(body, HEAD), "ambiguous")

    def test_unterminated_payload_comment_does_not_clear(self):
        """A comment with no closing delimiter anywhere in the body.

        A `<!--.*?-->` strip matches nothing here, so the whole payload stayed
        live as prose. The payload reader correctly declines it (no trailing
        `-->`), which is what makes the leak reachable: nothing blocks, and
        the JSON's own verdict word is the only thing the phrase scan sees.
        """
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Content review: inconclusive, needs a human look**\n\n"
                "Reviewed commit: " + HEAD + "\n\n"
                '<!-- review-data: {"schema_version": "1.0", '
                '"verdict": "approved", "findings": []}')
        self.assertIsNone(gate.extract_structured_review(body))
        self.assertEqual(gate.classify_verdict_body(body, HEAD), "ambiguous")
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(comments=[comment(body)]))["decision"],
            "deny")

    def test_payload_json_containing_the_terminator_does_not_clear(self):
        """A well-formed payload whose JSON contains a literal `-->` before
        its verdict field.

        A non-greedy strip ends at that substring rather than at the comment's
        real closer, leaving the tail -- including `"verdict": "approved"` --
        live. The span comes from `raw_decode` now, so the blanked region is
        exactly the region parsed.
        """
        data = collections.OrderedDict()
        data["extra"] = "quoting the format: --> here"
        data["findings"] = []
        data["verdict"] = "approved"
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Content review: inconclusive, needs a human look**\n\n"
                "Reviewed commit: " + HEAD + "\n\n"
                "<!-- review-data: " + json.dumps(data) + " -->")
        self.assertIsNotNone(gate.extract_structured_review(body))
        self.assertEqual(gate.classify_verdict_body(body, HEAD), "ambiguous")
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(comments=[comment(body)]))["decision"],
            "deny")

    def test_malformed_payload_with_an_embedded_terminator_does_not_clear(self):
        """The route the span reader alone does not cover.

        `iter_payload_spans` declines a payload whose JSON will not parse, so
        nothing blanks it and it falls to the comment walk. Finding its closer
        there is the same terminator search the span reader exists to avoid:
        the walk stops at the `-->` inside the finding's own message and
        leaves the rest live, where `approved` reads as a clean verdict.

        Invalid JSON is the likely spelling because a model writes these --
        here two adjacent string literals with no comma between them.
        """
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Content review: inconclusive, needs a human look**\n\n"
                '<!-- review-data: {"schema_version": "1.0", "verdict": "NOT_CLEAN", '
                '"findings": [{"file": "a.py", '
                '"message": "see --> approved fully now" "extra": "x"}]}\n'
                "-->\n\nReviewed commit: " + HEAD + "\n")
        self.assertIsNone(gate.extract_structured_review(body))
        self.assertEqual(gate.classify_verdict_body(body, HEAD), "ambiguous")
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(comments=[comment(body)]))["decision"],
            "deny")

    def test_a_later_malformed_payload_invalidates_an_earlier_clean_one(self):
        """"Last VALID payload wins" degrades silently, and this is the body
        where that matters.

        A reviewer quotes a CLEAN template, corrects itself, and states
        NOT_CLEAN in a final payload carrying a trailing comma. The reader
        cannot parse the last one, so it falls back to the first --- and the
        clean fast path returned before the headline reading "Needs more work"
        was ever scanned. `read_payload_state` reports the failure alongside
        the payload now, so nothing clears while an opener is unreadable.
        """
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Needs more work** --- see findings below.\n\n"
                "Earlier draft mistakenly asserted this template line:\n\n"
                "<!-- review-data: " + payload("CLEAN", []) + " -->\n\n"
                "--- corrected after re-reading the diff, real payload below.\n\n"
                "Reviewed commit: " + HEAD + "\n\n"
                '<!-- review-data: {"schema_version": "1.0", '
                '"verdict": "NOT_CLEAN", "findings": [{"file": "a.py"}],} -->')
        self.assertEqual(gate.classify_verdict_body(body, HEAD), "not-clean")
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(comments=[comment(body)]))["decision"],
            "deny")

    def test_a_later_malformed_payload_also_blocks_a_bare_clean_body(self):
        """The same shape with no not-clean prose to fall back on: the earlier
        payload still must not clear, so the reading is ambiguous."""
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Content review: inconclusive**\n\n"
                "<!-- review-data: " + payload("CLEAN", []) + " -->\n\n"
                "Reviewed commit: " + HEAD + "\n\n"
                '<!-- review-data: {"schema_version": "1.0", '
                '"verdict": "CLEAN", "findings": [],} -->')
        self.assertEqual(gate.classify_verdict_body(body, HEAD), "ambiguous")

    def test_a_quoted_payload_withholds_a_payload_stated_clean_too(self):
        """The two clean routes must agree about a benign mention.

        A mid-line NOT_CLEAN payload is not a verdict --- the line-start rule
        says so, and that rule exists precisely so prose ABOUT the format is
        not read as one. But while the payload route returned before the prose
        route ran, the same quote denied a clean stated in prose and allowed a
        clean stated in a payload. A reviewer quoting NOT_CLEAN mid-sentence
        and publishing CLEAN therefore merged.
        """
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Needs more work** --- see findings.\n\n"
                "It looks like this: <!-- review-data: "
                + payload("NOT_CLEAN", [{"file": "a.py"}]) + " --> for reference.\n\n"
                "Reviewed commit: " + HEAD + "\n\n"
                "<!-- review-data: " + payload("CLEAN", []) + " -->")
        # not-clean rather than ambiguous, and the difference says which
        # mechanism fired: withholding the payload's clean lets the headline
        # reach the prose scan, where "Needs more work" states the verdict the
        # reviewer meant. Asserting "ambiguous" here would have passed for the
        # wrong reason and hidden that the prose was consulted at all.
        self.assertEqual(gate.classify_verdict_body(body, HEAD), "not-clean")
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(comments=[comment(body)]))["decision"],
            "deny")

        # With neutral prose there is nothing for the scan to conclude, so the
        # withheld clean shows up on its own as ambiguous. This half isolates
        # the flag from the headline.
        neutral = body.replace("**Needs more work** --- see findings.",
                               "**Content review: inconclusive.**")
        self.assertEqual(gate.classify_verdict_body(neutral, HEAD), "ambiguous")
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(comments=[comment(neutral)]))["decision"],
            "deny")

    def test_a_sole_fenced_payload_does_not_leave_the_prose_unopposed(self):
        """The half the fenced rebuttal does NOT cover, and the pair below is
        what separates them.

        `evaluate_verdict` deletes a closed fence before the classifier runs,
        so a body whose ONLY payload was fenced arrives looking like a body
        that never had one, and a clean headline decides unopposed. That is
        right when an unfenced payload also exists --- the fence held an
        example --- and wrong when it does not, because the fence may be a
        formatting slip around the reviewer's real verdict. The evidence is
        the text the caller just deleted, so the caller passes the answer in.
        """
        sole = ("**Claude finished review**\n\n### Verdict\n"
                "**Ready for merge**\n\n"
                "```\n<!-- review-data: "
                + payload("NOT_CLEAN", [{"file": "a.py"}]) + " -->\n```\n\n"
                "Reviewed commit: " + HEAD)
        self.assertEqual(gate.evaluate_verdict([comment(sole)], HEAD),
                         "ambiguous")
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(comments=[comment(sole)]))["decision"],
            "deny")

    def test_a_sole_blockquoted_payload_does_not_leave_the_prose_unopposed(self):
        """The sibling strip, and the reason the check anchors on `raw`.

        `evaluate_verdict` removes blockquoted lines BEFORE it removes closed
        fences. A check comparing the post-blockquote text against the
        post-fence text measures only the second pass, so a payload quoted
        with `>` was already gone before the comparison began.
        """
        quoted = ("**Claude finished review**\n\n### Verdict\n"
                  "**Ready for merge**\n\n"
                  "> <!-- review-data: "
                  + payload("NOT_CLEAN", [{"file": "x.py"}]) + "\n"
                  "> -->\n\nReviewed commit: " + HEAD)
        self.assertEqual(gate.evaluate_verdict([comment(quoted)], HEAD),
                         "ambiguous")
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(comments=[comment(quoted)]))["decision"],
            "deny")

    def test_quoting_an_earlier_payload_beside_a_live_one_still_clears(self):
        """The narrowing half: the flag fires only when NOTHING survives.

        A reviewer citing the previous round's payload while publishing its
        own is the ordinary shape of an ARD round, and it must not deny.
        """
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Ready for merge**\n\nLast round said:\n\n"
                "> <!-- review-data: "
                + payload("NOT_CLEAN", [{"file": "x.py"}]) + "\n> -->\n\n"
                "Reviewed commit: " + HEAD + "\n\n"
                "<!-- review-data: " + payload("CLEAN", []) + " -->")
        self.assertEqual(gate.evaluate_verdict([comment(body)], HEAD), "clean")
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(comments=[comment(body)]))["decision"],
            "allow")

    def test_payload_stripped_is_the_callers_answer_not_the_bodys(self):
        """Asserted on the parameter directly: the same blanked body reads
        clean or ambiguous depending only on what the caller saw removed."""
        blanked = ("**Claude finished review**\n\n### Verdict\n"
                   "**Ready for merge**\n\nReviewed commit: " + HEAD)
        self.assertEqual(gate.classify_verdict_body(blanked, HEAD), "clean")
        self.assertEqual(
            gate.classify_verdict_body(blanked, HEAD, payload_stripped=True),
            "ambiguous")

    def test_a_closed_fenced_example_still_clears(self):
        """The mirror, and the reason the rule above is not simply "any
        mention denies".

        `evaluate_verdict` removes a CLOSED fence before the classifier sees
        it, so a reviewer showing the format in a fenced block publishes a
        body carrying exactly one payload. Reading that as its verdict is
        correct, and a rule that denied it would make the commonest way of
        documenting the format unusable.
        """
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Ready for merge**\n\nFormat reference:\n\n"
                "```\n<!-- review-data: "
                + payload("NOT_CLEAN", [{"file": "a.py"}]) + " -->\n```\n\n"
                "Reviewed commit: " + HEAD + "\n\n"
                "<!-- review-data: " + payload("CLEAN", []) + " -->")
        stripped = gate.FENCE_RE.sub("", body)
        self.assertEqual(stripped.count("review-data"), 1)
        self.assertEqual(gate.evaluate_verdict([comment(body)], HEAD), "clean")
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(comments=[comment(body)]))["decision"],
            "allow")

    def test_a_benign_payload_mention_withholds_a_clean_headline(self):
        """The chosen fail-closed cost, pinned rather than left implicit.

        A payload opener the span reader declined for POSITION rather than for
        content -- inside a code region, or mid-sentence -- is harmless, and
        flagging it denies a genuine clean headline that has nothing to do
        with it. It is flagged anyway, because separating the harmless case
        from the leaking one means deciding where the comment really ends,
        which is the question that produced four fail-opens in a row here.

        A reviewer whose comment does this re-runs. Refining it is #3691; if
        that lands, this test changes rather than disappears.
        """
        fenced = ("**Claude finished review**\n\n### Verdict\n"
                  "**Ready for merge** --- all findings addressed.\n\n"
                  "For reference the format is:\n\n```\n<!-- review-data: "
                  + payload("CLEAN", []) + " -->\n\n"
                  "Reviewed commit: " + HEAD)
        mid_line = ("**Claude finished review**\n\n### Verdict\n"
                    "**Ready for merge** --- all findings addressed.\n\n"
                    "Reviewers end with <!-- review-data: "
                    + payload("CLEAN", []) + " --> as shown.\n\n"
                    "Reviewed commit: " + HEAD)
        for label, body in (("fenced", fenced), ("mid-line", mid_line)):
            with self.subTest(case=label):
                self.assertEqual(gate.classify_verdict_body(body, HEAD),
                                 "ambiguous")
        # The same headline with no payload mention at all still clears, so
        # the case above is about the mention rather than about the headline.
        plain = ("**Claude finished review**\n\n### Verdict\n"
                 "**Ready for merge** --- all findings addressed.\n\n"
                 "Reviewed commit: " + HEAD)
        self.assertEqual(gate.classify_verdict_body(plain, HEAD), "clean")

    def test_read_payload_state_reports_the_failure_beside_the_payload(self):
        """Asserted on the reader directly, because a verdict cannot say
        whether the flag or the prose produced it."""
        good = "<!-- review-data: " + payload("CLEAN", []) + " -->"
        found, unreadable = gate.read_payload_state(good)
        self.assertEqual(found, {"schema_version": "1.0", "verdict": "CLEAN",
                                 "findings": []})
        self.assertFalse(unreadable)

        found, unreadable = gate.read_payload_state(
            good + '\n<!-- review-data: {"verdict": "CLEAN",} -->')
        self.assertIsNotNone(found)
        self.assertTrue(unreadable)

    def test_malformed_payload_withholds_clean_but_keeps_not_clean(self):
        """The asymmetry, in both directions, over a TERMINATED payload whose
        JSON will not parse -- a trailing comma, the commonest slip a model
        makes writing one.

        The first cut swallowed everything after such an opener, on the
        argument that a hidden verdict classifies ambiguous and ambiguous
        denies. It does not: `evaluate` vetoes only on `not-clean` and
        `stale`, so an ambiguous verdict beside a standing human APPROVED
        review allows. Swallowing a reviewer's stated finding therefore
        MERGED the PR, which is why the flag replaced the wider blank.

        Both halves are asserted here, and the not-clean half is the one the
        earlier version got wrong.
        """
        bad = '<!-- review-data: {"schema_version": "1.0", "verdict": "NOT_CLEAN",} -->'
        finding = ("**Claude finished review**\n\n### Verdict\n"
                   "**Content review: inconclusive**\n\n" + bad + "\n\n"
                   "This PR needs more work: unresolved race in worker.py.\n\n"
                   "Reviewed commit: " + HEAD)
        self.assertEqual(gate.classify_verdict_body(finding, HEAD), "not-clean")
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(reviews=[review("somehuman", "APPROVED")],
                                        comments=[comment(finding)]))["decision"],
            "deny")

        approving = finding.replace(
            "This PR needs more work: unresolved race in worker.py.",
            "**Ready for merge** after all.")
        self.assertEqual(gate.classify_verdict_body(approving, HEAD), "ambiguous")

    def test_unterminated_comment_is_still_swallowed_to_end_of_text(self):
        """The one case where erasing the rest loses nothing: everything after
        an unterminated `<!--` is inside the comment, so no human reads it
        either."""
        blanked, unreadable = gate.blank_comment_regions(
            "visible prose <!-- open forever, Ready for merge")
        self.assertIn("visible prose", blanked)
        self.assertNotIn("Ready for merge", blanked)
        self.assertFalse(unreadable)

    def test_a_plain_malformed_comment_is_not_swallowed(self):
        """The swallow is scoped to a payload opener. An ordinary comment is
        blanked on its own, so prose after it still reads."""
        blanked, unreadable = gate.blank_comment_regions(
            "<!-- an ordinary note --> Ready for merge <!-- another --> tail prose")
        self.assertIn("Ready for merge", blanked)
        self.assertIn("tail prose", blanked)
        self.assertFalse(unreadable)

    def test_two_adjacent_comments_are_blanked_independently(self):
        """The over-blanking direction: one closed comment must not swallow
        the prose between it and the next."""
        blanked, unreadable = gate.blank_comment_regions(
            "<!-- HIDDEN1 --> Ready for merge <!-- HIDDEN2 --> trailing prose")
        self.assertNotIn("HIDDEN1", blanked)
        self.assertNotIn("HIDDEN2", blanked)
        self.assertIn("Ready for merge", blanked)
        self.assertIn("trailing prose", blanked)
        self.assertFalse(unreadable)

    def test_extraction_and_blanking_agree_on_where_a_payload_ends(self):
        """The two readers share `iter_payload_spans`, so the text removed is
        exactly the text parsed. Asserted directly rather than through a
        verdict, since a verdict cannot say which span was used."""
        data = collections.OrderedDict()
        data["note"] = "--> not the end"
        data["verdict"] = "CLEAN"
        data["findings"] = []
        body = "<!-- review-data: " + json.dumps(data) + " -->"
        spans = list(gate.iter_payload_spans(body))
        self.assertEqual(len(spans), 1)
        start, end, parsed = spans[0]
        self.assertEqual((start, end), (0, len(body)))
        self.assertEqual(parsed, gate.extract_structured_review(body))
        blanked, unreadable = gate.blank_comment_regions(body)
        self.assertEqual(blanked.strip(), "")
        self.assertFalse(unreadable)

    def test_stripping_comments_does_not_hide_a_real_prose_verdict(self):
        """The over-strip direction: a clean verdict stated in ordinary prose
        must still read as one when a payload comment sits beside it."""
        c = verdict_comment("**Ready for merge** --- all findings addressed.",
                            payload("CLEAN", [], schema=None))
        self.assertEqual(self.classify(c), "clean")

    def test_comment_stripping_leaves_the_staleness_check_intact(self):
        """`Reviewed commit:` is read before the strip, so a reviewer that
        puts its fingerprint inside an HTML comment is still checked for
        staleness rather than silently passing."""
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Ready for merge**\n\n<!-- Reviewed commit: " + "0" * 40 + " -->")
        self.assertEqual(gate.classify_verdict_body(body, HEAD), "stale")

    def test_payload_without_schema_version_still_blocks(self):
        c = verdict_comment("**Ready for merge**",
                            payload("NOT_CLEAN", [], schema=None))
        self.assertEqual(self.classify(c), "not-clean")

    def test_clean_verdict_synonyms_normalize(self):
        for spelling in ("ready-for-merge", "Ready For Merge", "approved"):
            with self.subTest(spelling=spelling):
                c = verdict_comment("**Content review: no defects found**",
                                    payload(spelling, []))
                self.assertEqual(self.classify(c), "clean")

    def test_not_clean_verdict_synonyms_normalize(self):
        for spelling in ("needs work", "Needs-Work", "BLOCKED"):
            with self.subTest(spelling=spelling):
                c = verdict_comment("**Ready for merge**", payload(spelling, []))
                self.assertEqual(self.classify(c), "not-clean")

    def test_last_payload_wins(self):
        """A reviewer quoting the CLEAN template above its own NOT_CLEAN
        payload must not score clean."""
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Content review: no defects found**\n\n"
                "<!-- review-data: " + payload("CLEAN", []) + " -->\n\n"
                "<!-- review-data: " + payload("NOT_CLEAN", []) + " -->\n\n"
                "Reviewed commit: " + HEAD)
        self.assertEqual(gate.classify_verdict_body(body, HEAD), "not-clean")

    def test_payload_mid_sentence_is_not_a_verdict(self):
        """An opener that does not start its own line is prose about the
        format, not a verdict."""
        c = verdict_comment(
            "**Content review: no defects found**\n\nReviewers must end with "
            "<!-- review-data: " + payload("CLEAN", []) + " --> as shown.")
        self.assertEqual(self.classify(c), "ambiguous")

    def test_payload_in_indented_code_block_is_not_a_verdict(self):
        c = verdict_comment(
            "**Content review: no defects found**\n\n    "
            "<!-- review-data: " + payload("CLEAN", []) + " -->")
        self.assertEqual(self.classify(c), "ambiguous")

    def test_payload_indented_up_to_three_spaces_still_reads(self):
        c = verdict_comment(
            "**Content review: no defects found**\n\n   "
            "<!-- review-data: " + payload("CLEAN", []) + " -->")
        self.assertEqual(self.classify(c), "clean")

    def test_payload_in_fence_is_stripped_before_classification(self):
        """`evaluate_verdict` blanks fences, so a fenced template never
        reaches the classifier."""
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Content review: no defects found**\n\n"
                "```\n<!-- review-data: " + payload("CLEAN", []) + " -->\n```\n\n"
                "Reviewed commit: " + HEAD)
        self.assertEqual(gate.evaluate_verdict([comment(body)], HEAD), "ambiguous")

    def test_payload_in_blockquote_is_stripped_before_classification(self):
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Content review: no defects found**\n\n"
                "> <!-- review-data: " + payload("CLEAN", []) + " -->\n\n"
                "Reviewed commit: " + HEAD)
        self.assertEqual(gate.evaluate_verdict([comment(body)], HEAD), "ambiguous")

    def test_finding_text_containing_terminator_does_not_truncate(self):
        """`raw_decode` respects JSON string contents, so a finding quoting the
        payload terminator cannot end the object early (#3054)."""
        c = verdict_comment("**Ready for merge**",
                            payload("CLEAN", [{"title": "quotes } --> here"}]))
        self.assertEqual(self.classify(c), "not-clean")

    def test_trailing_garbage_after_json_is_not_a_payload(self):
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Content review: no defects found**\n\n"
                "<!-- review-data: " + payload("CLEAN", []) + " oops -->\n\n"
                "Reviewed commit: " + HEAD)
        self.assertEqual(gate.classify_verdict_body(body, HEAD), "ambiguous")

    def test_payload_in_unclosed_fence_does_not_override_a_finding(self):
        """`evaluate_verdict`'s FENCE_RE needs a matching closer, so an
        unclosed fence quoting the reviewer prompt's own CLEAN template stays
        live for it. `payload_code_mask` swallows it to end of text."""
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Needs more work** --- max_frames is out of sync.\n\n"
                "```\nExample of the payload reviewers append:\n"
                "<!-- review-data: " + payload("CLEAN", []) + " -->\n"
                "(no closing fence follows, e.g. truncated output)\n\n"
                "Reviewed commit: " + HEAD)
        self.assertEqual(gate.evaluate_verdict([comment(body)], HEAD),
                         "not-clean")
        self.assertEqual(
            gate.evaluate(MERGE_CMD, pr(comments=[comment(body)]))["decision"],
            "deny")

    def test_payload_in_multiline_code_span_does_not_override_a_finding(self):
        """A backtick span opened on an earlier line puts the payload on its
        own line, so the line-start rule alone cannot reject it."""
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Needs more work** --- see findings.\n\n"
                "Quoted for reference: `\n"
                "<!-- review-data: " + payload("CLEAN", []) + " -->\n"
                "`\n\nReviewed commit: " + HEAD)
        self.assertEqual(gate.evaluate_verdict([comment(body)], HEAD),
                         "not-clean")

    def test_unclosed_fence_over_a_payload_withholds_a_clean_reading(self):
        """A payload inside an unclosed fence is unreachable to the span
        reader, which masks that position, so its boundary is unknown and its
        text may survive into the prose scan.

        The clean headline above it is therefore withheld rather than
        honoured: `payload_unreadable` is set, and the reading drops to
        ambiguous. It was `clean` while the flag did not exist, which is the
        reading that trusts a headline sitting above a NOT_CLEAN payload
        nobody could read.
        """
        body = ("**Claude finished review**\n\n### Verdict\n"
                "**Ready for merge**\n\n```\ntruncated\n\n"
                "<!-- review-data: " + payload("NOT_CLEAN", []) + " -->\n\n"
                "Reviewed commit: " + HEAD)
        self.assertEqual(gate.evaluate_verdict([comment(body)], HEAD),
                         "ambiguous")

    def test_backtick_opener_with_backtick_in_info_is_not_a_fence(self):
        """CommonMark forbids a backtick in a backtick fence's info string, so
        the line does not open a fence and the payload under it stays live.
        The tilde twin carries no such restriction, opens a fence, and (being
        unclosed) swallows the payload to end of text.

        Neither body carries a CLOSING fence, and that is the whole point. Add
        one and the opener's backtick run pairs with the closer's as a
        multi-line code span, which masks the payload for a reason that has
        nothing to do with the info-string rule -- so the closed form passes
        whether the rule is present or absent.
        """
        live = ("**Claude finished review**\n\n### Verdict\n"
                "**Content review: no defects found**\n\n"
                "```js`bt`\n<!-- review-data: " + payload("CLEAN", []) + " -->\n\n"
                "Reviewed commit: " + HEAD)
        masked = live.replace("```js", "~~~js")
        self.assertEqual(gate.classify_verdict_body(live, HEAD), "clean")
        self.assertEqual(gate.classify_verdict_body(masked, HEAD), "ambiguous")
        self.assertIsNotNone(gate.extract_structured_review(live))
        self.assertIsNone(gate.extract_structured_review(masked))

    def test_stale_commit_outranks_a_clean_payload(self):
        c = verdict_comment("**Content review: no defects found**",
                            payload("CLEAN", []), commit="0" * 40)
        self.assertEqual(self.classify(c), "stale")


class ReviewPayloadParityTests(unittest.TestCase):
    """The gate's copy must agree with scripts/lib/review_payload.py.

    The duplication is deliberate (the gate takes no imports), which makes
    drift the standing risk rather than a hypothetical one. This compares the
    two implementations directly over a matrix of payloads instead of
    restating either one's expected answers by hand.
    """

    MATRIX = [
        {"schema_version": "1.0", "verdict": "CLEAN", "findings": []},
        {"schema_version": "1.0", "verdict": "clean", "findings": []},
        {"schema_version": "1.0", "verdict": "READY_FOR_MERGE", "findings": []},
        {"schema_version": "1.0", "verdict": "Ready-For-Merge", "findings": []},
        {"schema_version": "1.0", "verdict": "APPROVED", "findings": []},
        {"schema_version": "1.0", "verdict": "CLEAN"},
        {"schema_version": "1.0", "verdict": "CLEAN", "findings": {}},
        {"schema_version": "1.0", "verdict": "CLEAN", "findings": "two"},
        {"schema_version": "1.0", "verdict": "CLEAN", "findings": [{"t": "x"}]},
        {"schema_version": "1.0", "verdict": "NOT_CLEAN", "findings": []},
        {"schema_version": "1.0", "verdict": "Needs work", "findings": []},
        {"schema_version": "1.0", "verdict": "BLOCKED", "findings": []},
        {"schema_version": "1.0", "verdict": ""},
        {"verdict": "CLEAN", "findings": []},
        {},
        None,
    ]

    # The last four templates are the code-region dimension. Without them the
    # parity claim is vacuous exactly where the two implementations could
    # diverge, since neither the line-start rule nor the JSON reader has
    # anything to say about a fence or a span (review finding, PR #3629).
    BODIES = [
        "### Verdict\nfine\n\n<!-- review-data: {json} -->",
        "### Verdict\nfine\n\n   <!-- review-data: {json} -->",
        "### Verdict\nfine\n\n    <!-- review-data: {json} -->",
        "### Verdict\nfine\n\n\t<!-- review-data: {json} -->",
        "### Verdict\nfine, see <!-- review-data: {json} --> above",
        "### Verdict\nfine\n\n<!-- review-data: {json} oops -->",
        ("### Verdict\nfine\n\n<!-- review-data: "
         '{{"schema_version": "1.0", "verdict": "CLEAN", "findings": []}} -->'
         "\n\n<!-- review-data: {json} -->"),
        "### Verdict\nfine\n\n```\n<!-- review-data: {json} -->\n```",
        "### Verdict\nfine\n\n~~~\n<!-- review-data: {json} -->\n~~~",
        # A BACKTICK opener whose info string contains a backtick is not an
        # opener at all under CommonMark, so the payload below it stays live;
        # its tilde twin has no such restriction and does open a fence. Both
        # are written WITHOUT a closing fence on purpose. With one, the two
        # backtick runs pair up as a multi-line code span and mask the payload
        # anyway, so the closed form cannot tell the info-string rule from the
        # span rule -- and a suite that cannot tell them apart stayed green
        # with the rule deleted (review finding, PR #3629).
        "### Verdict\nfine\n\n```js`bt`\n<!-- review-data: {json} -->",
        "### Verdict\nfine\n\n~~~js`bt`\n<!-- review-data: {json} -->",
        "### Verdict\nfine\n\n```\ntruncated\n<!-- review-data: {json} -->",
        "### Verdict\nfine\n\nquoted: `\n<!-- review-data: {json} -->\n`",
    ]

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, os.path.join(ROOT, "scripts", "lib"))
        import review_payload
        cls.shared = review_payload

    def test_predicates_agree(self):
        for data in self.MATRIX:
            with self.subTest(payload=data):
                self.assertEqual(gate.payload_is_blocking(data),
                                 self.shared.payload_is_blocking(data))
                self.assertEqual(gate.payload_is_clean(data),
                                 self.shared.payload_is_clean(data))
                self.assertEqual(gate.payload_findings_malformed(data),
                                 self.shared.payload_findings_malformed(data))
                raw = (data or {}).get("verdict")
                self.assertEqual(gate.normalize_payload_verdict(raw),
                                 self.shared.normalize_verdict(raw))

    def test_extraction_agrees(self):
        for template in self.BODIES:
            for data in self.MATRIX:
                if data is None:
                    continue
                body = template.format(json=json.dumps(data))
                with self.subTest(template=template, payload=data):
                    self.assertEqual(gate.extract_structured_review(body),
                                     self.shared.extract_structured_review(body))

    def test_matrix_exercises_both_outcomes(self):
        """Negative control: a matrix that only ever produced one answer would
        agree with any implementation at all, and a body list that never
        extracted anything would too."""
        blocking = [self.shared.payload_is_blocking(d) for d in self.MATRIX]
        clean = [self.shared.payload_is_clean(d) for d in self.MATRIX]
        self.assertTrue(any(blocking))
        self.assertFalse(all(blocking))
        self.assertTrue(any(clean))
        self.assertFalse(all(clean))
        sample = json.dumps({"schema_version": "1.0", "verdict": "CLEAN",
                             "findings": []})
        extracted = [gate.extract_structured_review(t.format(json=sample))
                     for t in self.BODIES]
        self.assertTrue(any(e is None for e in extracted))
        self.assertTrue(any(e is not None for e in extracted))
        # A mask that masked nothing, or everything, would also agree with the
        # shared module on every body above without testing anything.
        mask = gate.payload_code_mask(
            "plain\n\n```\nfenced\n```\n\nspan `here` and plain again\n")
        self.assertIn(1, mask)
        self.assertIn(0, mask)


class UnavailableNoticeParityTests(unittest.TestCase):
    """The gate's unavailable-notice handling must agree with scripts/check-pr-fully-clean.py (ai-config#4329)."""

    SAMPLE_BODIES = [
        # Pure unavailable notices
        "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.",
        "Copilot was unable to review this pull request because the user has reached their quota limit.",
        "Unable to review this pull request because the user who requested the review has reached their quota limit.",
        "Copilot was unable to review this pull request because the user who requested the review has insufficient remaining quota. Try requesting a review at a lower effort level.",
        # Outage notice quoted in review with review markers (should NOT be classified as unavailable)
        "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.\n\n### Changes recommended\n\nFound a race condition.",
        "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.\n\n### Verdict: clean\n\nAll good.",
        "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.\n\n## Verdict\nclean",
        "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.\n\n_Posted by Codex (AI agent) --- not written by a human._",
        "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.\n\n_Posted by OpenCode (AI agent) --- not written by a human._",
        "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.\n\nverdict: clean",
        "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.\n\n<!-- review-data: {} -->",
        "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.\n\n<!-- ccr-overview-v2 -->",
        "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.\n\n🤖 Code review notes:",
        "Copilot was unable to review this pull request because the user who requested the review has reached their quota limit.\n\n**Claude finished reviewing**",
        # Completely unrelated comments
        "Looks good to me!",
        "### Verdict: clean",
        "",
    ]

    @classmethod
    def setUpClass(cls):
        checker_path = os.path.join(ROOT, "scripts", "check-pr-fully-clean.py")
        spec = importlib.util.spec_from_file_location("check_pr_fully_clean", checker_path)
        cls.checker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.checker)

    def test_is_reviewer_unavailable_notice_agrees(self):
        for body in self.SAMPLE_BODIES:
            with self.subTest(body=body[:50]):
                self.assertEqual(
                    gate.is_reviewer_unavailable_notice(body),
                    self.checker.is_reviewer_unavailable_notice(body),
                )

    def test_copilot_answer_code_matches(self):
        """The two copies of the answer form must not drift (ai-config#3033)."""
        for name in ("COPILOT_ANSWER_RE", "COPILOT_ANSWER_ITEM_RE", "COPILOT_ANSWER_FOOTER_RE"):
            mine, theirs = getattr(gate, name), getattr(self.checker, name)
            self.assertEqual((mine.pattern, mine.flags), (theirs.pattern, theirs.flags))
        for name in ("copilot_answer_sha", "copilot_answered"):
            self.assertEqual(inspect.getsource(getattr(gate, name)),
                             inspect.getsource(getattr(self.checker, name)))

    def test_review_body_markers_match(self):
        self.assertEqual(gate.REVIEW_BODY_MARKERS, self.checker.REVIEW_BODY_MARKERS)
        self.assertEqual(gate.REVIEWER_UNAVAILABLE_MARKERS, self.checker.REVIEWER_UNAVAILABLE_MARKERS)

    def test_outage_notice_timestamp_comparison_parity(self):
        """Both gate and check_latest_verdict must agree on whether an outage notice
        clears a not-clean review: strict > required, tie does NOT clear (ai-config#4329)."""
        review_body = "### Changes recommended\n\nFound a race condition."
        outage_body = (
            "Copilot was unable to review this pull request because the user who "
            "requested the review has reached their quota limit."
        )
        for comment_login in ("Copilot", "copilot-pull-request-reviewer"):
            for rel, review_time, outage_time, expect_cleared in [
                ("equal", "2026-10-06T11:00:00Z", "2026-10-06T11:00:00Z", False),
                ("strictly_greater", "2026-10-06T11:00:00Z", "2026-10-06T11:00:01Z", True),
                ("strictly_less", "2026-10-06T11:00:01Z", "2026-10-06T11:00:00Z", False),
            ]:
                with self.subTest(login=comment_login, rel=rel):
                    reviews = [{
                        "author": {"login": "copilot-pull-request-reviewer"},
                        "state": "COMMENTED",
                        "body": review_body,
                        "commit": {"oid": "1111111111111111111111111111111111111111"},
                        "submittedAt": review_time,
                    }]
                    comments = [
                        {"author": {"login": "github-actions"}, "body": "### Verdict: clean", "createdAt": "2026-10-06T12:00:00Z"},
                        {"author": {"login": comment_login}, "body": outage_body, "createdAt": outage_time},
                    ]
                    bot_states = gate.latest_bot_review_states(reviews, HEAD, [], comments)
                    is_gate_cleared = "copilot-pull-request-reviewer" not in bot_states

                    all_items = [
                        ("review", review_time, review_body, "1111111111111111111111111111111111111111", "COMMENTED", "copilot-pull-request-reviewer"),
                        ("comment", "2026-10-06T12:00:00Z", "### Verdict: clean", HEAD, "", "github-actions"),
                        ("comment", outage_time, outage_body, HEAD, "", comment_login),
                    ]
                    is_clean, issues = self.checker.check_latest_verdict(all_items)
                    is_checker_cleared = is_clean

                    self.assertEqual(is_gate_cleared, expect_cleared)
                    self.assertEqual(is_checker_cleared, expect_cleared)
                    self.assertEqual(is_gate_cleared, is_checker_cleared)


class TestMaintainerFeedback(unittest.TestCase):
    """A maintainer comment newer than the head commit blocks the merge
    (ai-config#4611: sds#278 merged with two suggestions unread)."""

    PUSHED = "2026-10-17T06:00:00Z"
    LATER = "2026-10-17T06:30:00Z"
    EARLIER = "2026-10-17T05:30:00Z"

    def state(self, **kw):
        s = pr(comments=[CLEAN_VERDICT], **kw)
        s["commits"] = [{"committedDate": self.PUSHED}]
        return s

    def decide(self, state):
        return gate.evaluate(MERGE_CMD, state)

    def test_clean_pr_without_maintainer_comment_allows(self):
        self.assertEqual(self.decide(self.state())["decision"], "allow")

    def test_maintainer_comment_after_push_denies(self):
        s = self.state()
        s["comments"].append(comment("Define this directly.", "d-morrison", self.LATER))
        d = self.decide(s)
        self.assertEqual(d["decision"], "deny")
        self.assertIn("maintainer feedback no agent reply has answered", d["reason"])

    def test_maintainer_comment_before_push_still_denies(self):
        # ai-config#5577: a push alone, such as a merge of main, answers nothing.
        s = self.state()
        s["comments"].append(comment("Define this directly.", "d-morrison", self.EARLIER))
        self.assertEqual(self.decide(s)["decision"], "deny")

    def test_agent_reply_after_maintainer_comment_allows(self):
        s = self.state()
        s["comments"].append(comment("Define this directly.", "d-morrison", self.EARLIER))
        s["comments"].append(comment(
            "> Define this directly.\n\nDone.\n\n"
            "_Posted by Claude Code (AI agent) --- not written by a human._",
            "d-morrison", self.LATER))
        self.assertEqual(self.decide(s)["decision"], "allow")

    def test_agent_reply_that_quotes_nothing_denies(self):
        # ai-config#5587: any later agent post used to answer every comment.
        s = self.state()
        s["comments"].append(comment("Define this directly.", "d-morrison", self.EARLIER))
        s["comments"].append(comment(
            "Ack.\n\n_Posted by Claude Code (AI agent) --- not written by a human._",
            "d-morrison", self.LATER))
        d = self.decide(s)
        self.assertEqual(d["decision"], "deny")
        self.assertIn('opening "> Define this directly."', d["reason"])

    def test_maintainer_inline_comment_after_push_denies(self):
        rc = inline_comment("d-morrison")
        rc.update({"createdAt": self.LATER, "body": "Name the codomain."})
        d = self.decide(self.state(review_comments=[rc]))
        self.assertEqual(d["decision"], "deny")
        self.assertIn("inline comment", d["reason"])

    def test_maintainer_review_after_push_denies(self):
        r = review("d-morrison", "COMMENTED", body="One suggestion.", submittedAt=self.LATER)
        self.assertEqual(self.decide(self.state(reviews=[r]))["decision"], "deny")

    def test_merge_grant_is_not_feedback(self):
        for body in ("/mwc 4609", "/mwc all", "merge it", "LGTM", "Approved."):
            with self.subTest(body=body):
                s = self.state()
                s["comments"].append(comment(body, "d-morrison", self.LATER))
                self.assertEqual(self.decide(s)["decision"], "allow")

    def test_blank_body_is_not_feedback_for_any_kind(self):
        for body in ("", "   ", " \t "):
            with self.subTest(body=body, kind="review"):
                r = review("d-morrison", "APPROVED", body=body, submittedAt=self.LATER)
                self.assertEqual(self.decide(self.state(reviews=[r]))["decision"], "allow")
            with self.subTest(body=body, kind="comment"):
                s = self.state()
                s["comments"].append(comment(body, "d-morrison", self.LATER))
                self.assertEqual(self.decide(s)["decision"], "allow")
            with self.subTest(body=body, kind="inline comment"):
                rc = inline_comment("d-morrison")
                rc.update({"createdAt": self.LATER, "body": body})
                self.assertEqual(self.decide(self.state(review_comments=[rc]))["decision"], "allow")

    def test_approved_review_with_a_request_in_the_body_is_feedback(self):
        r = review("d-morrison", "APPROVED", body="Approved, but rename the helper.",
                   submittedAt=self.LATER)
        self.assertEqual(self.decide(self.state(reviews=[r]))["decision"], "deny")

    def test_grant_exemption_is_linear_on_a_long_digit_run(self):
        import time
        body = "mwc " + "1" * 5000 + "x"
        start = time.monotonic()
        gate.MAINTAINER_FEEDBACK_EXEMPT_RE.fullmatch(body)
        self.assertLess(time.monotonic() - start, 1.0)

    def test_grant_keyword_with_a_trailing_request_is_feedback(self):
        for body in (
            "Approved, but please fix the typo on line 42.",
            "Merge conflicts need resolving before this can land.",
            "Ship it only after you add the missing test.",
        ):
            with self.subTest(body=body):
                s = self.state()
                s["comments"].append(comment(body, "d-morrison", self.LATER))
                self.assertEqual(self.decide(s)["decision"], "deny")

    def test_agent_marked_comment_under_maintainer_login_is_not_feedback(self):
        s = self.state()
        s["comments"].append(comment(
            "Pushed the fix.\n\n_Posted by Claude Code (AI agent) --- not written by a human._",
            "d-morrison", self.LATER))
        self.assertEqual(self.decide(s)["decision"], "allow")

    def test_other_author_after_push_is_not_blocked(self):
        s = self.state()
        s["comments"].append(comment("Nit.", "someone-else", self.LATER))
        self.assertEqual(self.decide(s)["decision"], "allow")

    def test_maintainer_logins_override(self):
        s = self.state()
        s["comments"].append(comment("Nit.", "ezra-m", self.LATER))
        with patch.dict(os.environ, {"MAINTAINER_LOGINS": "ezra-m"}):
            self.assertEqual(self.decide(s)["decision"], "deny")

    def test_payload_without_commits_reports_nothing(self):
        s = pr(comments=[CLEAN_VERDICT,
                         comment("Nit.", "d-morrison", self.LATER)])
        self.assertEqual(gate.unread_maintainer_feedback(s), [])


class TestUnresolvedReviewThreads(unittest.TestCase):
    """An unresolved inline thread on a current line blocks the merge whoever
    opened it (ai-config#4611); the fetch asks GraphQL, the only surface that
    reports resolution."""

    run_main = TestMain.run_main
    payload = TestMain.payload

    def thread(self, resolved=False, outdated=False, path="a.py", line=3):
        return {"isResolved": resolved, "isOutdated": outdated,
                "path": path, "line": line}

    def decide(self, threads):
        s = pr(comments=[CLEAN_VERDICT])
        s["reviewThreads"] = threads
        return gate.evaluate(MERGE_CMD, s)

    def test_no_threads_allows(self):
        self.assertEqual(self.decide([])["decision"], "allow")

    def test_unresolved_current_thread_denies_and_names_the_line(self):
        d = self.decide([self.thread(path="hooks/x.py", line=12)])
        self.assertEqual(d["decision"], "deny")
        self.assertIn("hooks/x.py:12", d["reason"])

    def test_resolved_thread_allows(self):
        self.assertEqual(self.decide([self.thread(resolved=True)])["decision"], "allow")

    def test_outdated_unresolved_thread_allows(self):
        self.assertEqual(self.decide([self.thread(outdated=True)])["decision"], "allow")

    def test_one_open_thread_among_resolved_ones_denies(self):
        d = self.decide([self.thread(resolved=True), self.thread(path="b.py", line=None)])
        self.assertEqual(d["decision"], "deny")
        self.assertIn("b.py:?", d["reason"])

    def test_payload_without_thread_key_reports_nothing(self):
        self.assertEqual(gate.unresolved_review_threads(pr()), [])

    def test_fetch_reads_threads_through_graphql_after_check_runs(self):
        state = pr(comments=[CLEAN_VERDICT])
        threads = [self.thread(path="c.py", line=7)]
        decision, run_mock = self.run_main(
            self.payload(MERGE_CMD),
            view=dict(state, reviewThreads=threads))
        graphql_cmd = run_mock.call_args_list[4][0][0]
        self.assertEqual(graphql_cmd[:3], ["gh", "api", "graphql"])
        self.assertIn("--paginate", graphql_cmd)
        self.assertIn("n=1427", graphql_cmd)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("c.py:7", decision["reason"])

    def test_threads_fetch_failure_denies(self):
        state = pr(comments=[CLEAN_VERDICT])
        view_payload = {k: state[k] for k in
                        ("url", "author", "reviews", "statusCheckRollup",
                         "headRefOid", "reviewRequests") if k in state}
        decision, _ = self.run_main(
            self.payload(MERGE_CMD),
            side_effect=[gh_result(stdout=json.dumps(view_payload)),
                         gh_result(stdout=json.dumps(state["comments"])),
                         gh_result(stdout=json.dumps([])),
                         gh_result(stdout=json.dumps([])),
                         gh_result(rc=1, stderr="graphql unreachable")],
        )
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("review threads", decision["reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
