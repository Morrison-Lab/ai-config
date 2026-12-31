#!/usr/bin/env python3
"""Tests for scripts/lib/maintainer_feedback.py and its two consumers.

`check-pr-fully-clean.py` imports the library; the merge hook keeps its own
copy because a hook cannot import `scripts/lib`. The parity test feeds both
the same items so the copies cannot drift apart (ai-config#4611).
`TestConfiguredMaintainers` pins the maintainer-login reader across the
library, the merge hook and `remind-generalize-maintainer-pr-comment.py`.
"""
import importlib.util
import io
import os
import contextlib
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
import maintainer_feedback as lib  # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hook = load("gate_copy", ROOT / "hooks" / "enforce-mwc-review-gate.py")
checker = load("checker_copy", ROOT / "scripts" / "check-pr-fully-clean.py")

_ENV = patch.dict(os.environ)


def setUpModule():
    """Run as outside a cloud container, so no copy asks `gh` for the session's
    login; TestSessionLogin sets it back for that path (ai-config#6321)."""
    _ENV.start()
    os.environ.pop("CLAUDE_CODE_REMOTE", None)


def tearDownModule():
    _ENV.stop()


PUSHED = "2026-10-17T06:00:00Z"
LATER = "2026-10-17T06:30:00Z"
EARLIER = "2026-10-17T05:30:00Z"


def user(login):
    return {"login": login}


def pr_data(comments=(), reviews=(), review_comments=()):
    return {
        "commits": [{"committedDate": PUSHED}],
        "comments": list(comments),
        "reviews": list(reviews),
        "reviewComments": list(review_comments),
    }


def comment(body, login="d-morrison", when=LATER):
    return {"author": user(login), "body": body, "createdAt": when}


def review(body, login="d-morrison", when=LATER):
    return {"author": user(login), "body": body, "submittedAt": when}


class FakePR:
    def __init__(self, data, review_comments):
        self._data = data
        self.review_comments = review_comments


BODIES = [
    "Define this directly.",
    "Approved, but rename the helper.",
    "/mwc all",
    "merge it",
    "LGTM.",
    "",
    "   ",
    "_Posted by Claude Code (AI agent) --- not written by a human._",
    "Independent review of head bdb97ca (separate agent):\n\nVerdict: clean",
    "Verdict: clean\n\n<!-- review-data:\n{\"verdict\": \"CLEAN\"}\n-->",
    "Please add an independent review of head bdb97ca.",
    "<!-- review-claim: id=1f2e3d4c head=" + "a" * 40 + " -->\nA review is running.",
    "<!-- review-claim-done: id=1f2e3d4c -->\nThe review has ended.",
]

# An agent's reply under the maintainer's login, which answers the earlier
# "Why?" that it quotes (ai-config#5577, #5587).
REPLY = "> Why?\n\nDone in abc1234.\n\n---\n_Posted by Claude Code (AI agent) --- not written by a human._"


FOOTER = "\n\n_Posted by Claude Code (AI agent) --- not written by a human._"


def asked(when, line="Why?", login="d-morrison"):
    return f'comment by {login} at {when}, opening "> {line}"'


class TestLibrary(unittest.TestCase):
    def test_comment_after_push_is_reported(self):
        out = lib.unread_maintainer_feedback(pr_data([comment("Nit.")]))
        self.assertEqual(out, [asked(LATER, "Nit.")])

    def test_a_review_claim_does_not_answer(self):
        # ai-config#4850: a claim carries the agent footer, and answers nothing.
        footer = "\n\n_Posted by Claude Code (AI agent) --- not written by a human._"
        for marker in ("<!-- review-claim: id=1f2e3d4c head=" + "a" * 40 + " -->",
                       "<!-- review-claim-done: id=1f2e3d4c -->"):
            for copy in (lib, hook):
                with self.subTest(marker=marker, copy=copy.__name__):
                    self.assertEqual(
                        copy.unread_maintainer_feedback(pr_data(
                            [comment("Why?", when=EARLIER), comment(marker + footer)])),
                        [asked(EARLIER)])

    def test_a_push_alone_does_not_answer(self):
        # ai-config#5577: a merge of main is a push too, and answers nothing.
        for when in (EARLIER, PUSHED):
            with self.subTest(when=when):
                self.assertEqual(
                    lib.unread_maintainer_feedback(pr_data([comment("Why?", when=when)])),
                    [asked(when)])

    def test_a_later_agent_reply_answers(self):
        for kind in ("comment", "review", "inline comment"):
            with self.subTest(kind=kind):
                question = comment("Why?", when=EARLIER)
                answer = {"author": user("d-morrison"), "body": REPLY,
                          "createdAt": PUSHED, "submittedAt": PUSHED}
                data = pr_data([question])
                key = {"comment": "comments", "review": "reviews",
                       "inline comment": "reviewComments"}[kind]
                data[key].append(answer)
                self.assertEqual(lib.unread_maintainer_feedback(data), [])

    def test_only_a_reply_that_quotes_the_item_answers(self):
        # ai-config#5587: "Ack.", or a note about CI, answered everything.
        item = "Two points.\r\n\r\n- Define  the estimand first, then the estimator.\r\n> the old text"
        cases = [
            ("Ack.", False),
            ("Annotation dispositions for head abc1234: all benign.", False),
            ("Define the estimand first, then the estimator: done.", False),
            ("> Some other comment\n\nDone.", False),
            ("> the\n\nDone.", False),
            (">\n\nDone.", False),
            ("> Two points.\n\nBoth done.", True),
            ("> - Define the estimand first\n\nDone.", True),
            ("> > the old text\n\nDone.", False),
        ]
        for body, answers in cases:
            data = pr_data([comment(item, when=EARLIER), comment(body + FOOTER)])
            for copy in (lib, hook):
                with self.subTest(body=body, copy=copy.__name__):
                    self.assertEqual(copy.unread_maintainer_feedback(data),
                                     [] if answers else [asked(EARLIER, "Two points.")])

    def test_which_lines_of_an_item_can_be_quoted(self):
        long_line = "Rename the helper so that its name says which of the two estimators it computes."
        cases = [
            # (item, reply, answered, opening offered)
            ("```suggestion\ntheta <- 1\n```", "> ```suggestion", False, "theta <- 1"),
            ("```suggestion\ntheta <- 1\n```", "> theta <- 1", True, ""),
            ("~~~python\ntheta = 1\n~~~", "> ~~~python", False, "theta = 1"),
            ("_Why_ this?", "> Why this?", True, ""),
            ("Un**safe** now", "> Unsafe now", True, ""),
            # A quote shown as code still names the item it answers.
            ("Rename the helper.", "```\n> Rename the helper.\n```", True, ""),
            ("First.\n\n---\n\nSecond.", "> ---", False, "First."),
            ("> I used the plug-in estimator.\n\nWhy not the MLE?",
             "> I used the plug-in estimator.", False, "Why not the MLE?"),
            ("> I used the plug-in estimator.\n\nWhy not the MLE?", "> Why not the MLE?", True, ""),
            ("Why not the MLE?", "> why not the mle?", True, ""),
            ("> only a quotation", "> only a quotation", True, ""),
            ("- fix typo", "> fix typo", True, ""),
            ("**Why** this?", "> Why this?", True, ""),
            (long_line, "> Rename the helper so that...", True, ""),
            ("abcdefghijklmn", "> abcdefghijk", False, "abcdefghijklmn"),
            ("abcdefghijklmn", "> abcdefghijkl", True, ""),
            (long_line, "Done.", False, long_line[:80]),
            (long_line, "> " + long_line[:80], True, ""),
            ("??", "Explained above.", True, ""),
        ]
        for item, body, answered, opening in cases:
            data = pr_data([comment(item, when=EARLIER), comment(body + FOOTER)])
            for copy in (lib, hook):
                with self.subTest(item=item, body=body, copy=copy.__name__):
                    self.assertEqual(copy.unread_maintainer_feedback(data),
                                     [] if answered else [asked(EARLIER, opening)])

    def test_each_item_needs_its_own_quote(self):
        data = pr_data([comment("Why?", when=EARLIER), comment("Nit.", when=PUSHED),
                        comment(REPLY)])
        for copy in (lib, hook):
            with self.subTest(copy=copy.__name__):
                self.assertEqual(copy.unread_maintainer_feedback(data), [asked(PUSHED, "Nit.")])

    def test_a_reply_with_only_the_harness_footer_answers(self):
        # The cloud harness footer marks an agent reply too (ai-config#4785).
        for footer in ("_Generated by [Claude Code](https://claude.ai/code)_",
                       "_Generated with [Claude Code](https://claude.com/claude-code)_"):
            with self.subTest(footer=footer):
                body = "> Why?\n\nThe grant covers it.\n\n---\n" + footer
                data = pr_data([comment("Why?", when=EARLIER), comment(body, when=LATER)])
                self.assertEqual(lib.unread_maintainer_feedback(data), [])

    def test_a_status_note_with_only_the_harness_footer_is_not_feedback(self):
        body = "Waiver note.\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_"
        self.assertEqual(lib.unread_maintainer_feedback(pr_data([comment(body)])), [])

    def test_naming_claude_code_without_the_footer_is_still_feedback(self):
        body = "Was this generated by Claude Code? Please explain."
        self.assertEqual(lib.unread_maintainer_feedback(pr_data([comment(body)])),
                         [asked(LATER, body)])

    def test_an_earlier_reply_does_not_answer_a_later_question(self):
        data = pr_data([comment(REPLY, when=EARLIER), comment("Why?", when=LATER)])
        self.assertEqual(lib.unread_maintainer_feedback(data),
                         [asked(LATER)])

    def test_a_reply_at_the_same_second_does_not_answer(self):
        # Order within one second is unknown, so the item stays unread.
        data = pr_data([comment("Why?", when=LATER), comment(REPLY, when=LATER)])
        self.assertEqual(lib.unread_maintainer_feedback(data),
                         [asked(LATER)])

    def test_automated_output_and_head_reviews_do_not_answer(self):
        # The robot emoji and "Claude finished" mark CI review output, and a
        # head review evaluates the code; neither answers the maintainer.
        for body in ("\U0001f916 Generated review", "**Claude finished** the review",
                     "Independent review of head bdb97ca:\n\n" + REPLY):
            with self.subTest(body=body[:30]):
                data = pr_data([comment("Why?", when=EARLIER), comment(body, when=LATER)])
                self.assertEqual(len(lib.unread_maintainer_feedback(data)), 1)

    def test_a_reply_from_another_login_does_not_answer(self):
        data = pr_data([comment("Why?", when=EARLIER), comment(REPLY, login="someone")])
        self.assertEqual(len(lib.unread_maintainer_feedback(data)), 1)

    def test_each_kind_is_reported_with_its_label(self):
        data = pr_data(
            [comment("a")], [review("b")],
            [{"author": user("d-morrison"), "body": "c", "createdAt": LATER}])
        kinds = [x.split(" by ")[0] for x in lib.unread_maintainer_feedback(data)]
        self.assertEqual(kinds, ["comment", "review", "inline comment"])

    def test_other_author_is_not_reported(self):
        self.assertEqual(
            lib.unread_maintainer_feedback(pr_data([comment("Nit.", login="someone")])), [])

    def test_agent_review_under_the_maintainer_login_is_not_feedback(self):
        # epi202#4, 2026-11-02: the review of the current head was itself
        # "feedback newer than the push" and blocked the PR it cleared.
        bodies = [
            "Independent review of head bdb97ca (separate agent):\n\nVerdict: clean",
            "Independent review of head `bdb97ca1137358895e59f10cc88007b365fa6df7`:\n\nok",
            "Verdict: clean\n\n<!-- review-data:\n{\"verdict\": \"CLEAN\"}\n-->",
        ]
        for body in bodies:
            with self.subTest(body=body[:40]):
                self.assertEqual(
                    lib.unread_maintainer_feedback(pr_data([comment(body)])), [])

    def test_prose_that_only_mentions_a_review_is_still_feedback(self):
        for body in ("Please add an independent review of head bdb97ca.",
                     "Nit: the Independent review of head bdb97ca is stale."):
            with self.subTest(body=body[:40]):
                self.assertEqual(
                    len(lib.unread_maintainer_feedback(pr_data([comment(body)]))), 1)

    def test_missing_commits_reports_nothing(self):
        data = pr_data([comment("Nit.")])
        data["commits"] = []
        self.assertEqual(lib.unread_maintainer_feedback(data), [])


class TestParityWithTheHook(unittest.TestCase):
    def test_same_verdict_for_every_body_kind(self):
        for body in BODIES:
            data = pr_data(
                [comment(body)], [review(body)],
                [{"author": user("d-morrison"), "body": body, "createdAt": LATER}])
            with self.subTest(body=body):
                self.assertEqual(
                    lib.unread_maintainer_feedback(data),
                    hook.unread_maintainer_feedback(data))

    def test_same_grant_pattern_and_marker_pattern(self):
        self.assertEqual(lib.EXEMPT_RE.pattern, hook.MAINTAINER_FEEDBACK_EXEMPT_RE.pattern)
        self.assertEqual(lib.AGENT_AUTHORSHIP_RE.pattern, hook.AGENT_AUTHORSHIP_RE.pattern)
        self.assertEqual(lib.AGENT_REPLY_RE.pattern, hook.AGENT_REPLY_RE.pattern)
        self.assertEqual(lib.REVIEW_COMMENT_RE.pattern, hook.REVIEW_COMMENT_RE.pattern)


class TestCheckerGate(unittest.TestCase):
    def run_check(self, data, review_comments=()):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ok, issues = checker.check_maintainer_feedback(FakePR(data, list(review_comments)))
        return ok, issues, out.getvalue()

    def test_clean_when_every_item_is_answered(self):
        ok, issues, out = self.run_check(
            pr_data([comment("Why?", when=EARLIER), comment(REPLY)]))
        self.assertTrue(ok)
        self.assertEqual(issues, [])
        self.assertIn("No maintainer feedback", out)

    def test_comment_after_push_blocks(self):
        ok, issues, _ = self.run_check(pr_data([comment("Define this directly.")]))
        self.assertFalse(ok)
        self.assertEqual(len(issues), 1)
        self.assertIn("Maintainer feedback no agent reply has answered", issues[0])
        self.assertFalse(issues[0].startswith("NOTE: "))

    def test_inline_comment_comes_from_review_comments_property(self):
        rc = {"author": user("d-morrison"), "body": "Name the codomain.", "createdAt": LATER}
        ok, issues, _ = self.run_check(pr_data(), [rc])
        self.assertFalse(ok)
        self.assertIn("inline comment", issues[0])

    def test_bare_grant_does_not_block(self):
        ok, _, _ = self.run_check(pr_data([comment("/mwc all")]))
        self.assertTrue(ok)

    def test_payload_without_inline_comments_still_checks_the_rest(self):
        class NoInline:
            def __init__(self, data, _unused):
                self._data = data

            @property
            def review_comments(self):
                raise checker.PayloadError("payload has no 'review_comments'")

        data = pr_data([comment("Define this directly.")])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ok, issues = checker.check_maintainer_feedback(NoInline(data, []))
        self.assertFalse(ok)
        self.assertEqual(len(issues), 1)
        clean = io.StringIO()
        with contextlib.redirect_stdout(clean):
            ok, _ = checker.check_maintainer_feedback(NoInline(pr_data(), []))
        self.assertTrue(ok)
        self.assertIn("not checked", clean.getvalue())

    def run_main(self, data):
        """main() with every other check passing, so only this one decides."""
        args = SimpleNamespace(from_json="", pr_number="1", repo="o/r", quorum=1)
        fake = FakePR(data, [])
        fake.head_sha, fake.branch, fake.state = "a" * 40, "b", "OPEN"
        fake.commit_date, fake.review_decision = PUSHED, ""
        out = io.StringIO()
        # A cloud container sets CLAUDE_CODE_REMOTE, which makes main() make
        # network requests instead of using the patched PR.
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_REMOTE"}
        with patch.dict(os.environ, env, clear=True), \
                patch.object(checker, "parse_args", return_value=args), \
                patch.object(checker, "resolve_repo", return_value="o/r"), \
                patch.object(checker, "get_pr_info", return_value=fake), \
                patch.object(checker, "check_ci_runs", return_value=(True, [])), \
                patch.object(checker, "check_review_threads", return_value=(True, [])), \
                patch.object(checker, "check_review_comments", return_value=(True, [])), \
                patch.object(checker, "check_base_drift", return_value=(True, [])), \
                patch.object(checker, "check_required_checks", return_value=(True, [])), \
                patch.object(checker, "check_merge_blockers", return_value=(True, [])), \
                patch.object(checker, "same_issue_pr_notes", return_value=[]), \
                patch.object(checker, "check_preview_deployed", return_value=(True, [])), \
                patch.object(checker, "check_review_claims", return_value=[]), \
                contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as raised:
                checker.main()
        return raised.exception.code, out.getvalue()

    def test_main_exits_1_on_unread_feedback(self):
        code, text = self.run_main(pr_data([comment("Define this directly.")]))
        self.assertEqual(code, 1)
        self.assertIn("Maintainer feedback no agent reply has answered", text)

    def test_main_exits_0_when_feedback_is_answered(self):
        code, text = self.run_main(
            pr_data([comment("Why?", when=EARLIER), comment(REPLY)]))
        self.assertEqual(code, 0)
        self.assertIn("FULLY CLEAN", text)

    def test_checker_does_not_mutate_the_pr_data(self):
        data = pr_data([comment("Nit.")])
        self.run_check(data, [{"author": user("d-morrison"), "body": "x", "createdAt": LATER}])
        self.assertEqual(data["reviewComments"], [])


COPILOT = "copilot-pull-request-reviewer"
# The block shapes Copilot has used, on ai-config#1029, #660 and #3084.
BLOCK_SUMMARY = (
    "## Pull request overview\n\nCopilot reviewed 3 files and generated no new comments.\n\n"
    "<details>\n<summary>Suppressed comments (1)</summary>\n\n"
    "**a.py:3**\n* The loop never ends.\n\n</details>\n")
BLOCK_LOW_CONFIDENCE = BLOCK_SUMMARY.replace(
    "Suppressed comments (1)", "Comments suppressed due to low confidence (1)")
BLOCK_HEADING = (
    "## Pull request overview\n\nCopilot reviewed 3 files and generated no new comments.\n\n"
    "<details>\n<summary>Review details</summary>\n\n### Suppressed comments (1)\n\n"
    "**a.py:3**\n* The loop never ends.\n\n- **Files reviewed:** 1/1\n</details>\n")
# ai-config#1036 and #1038 use the word with no block.
NO_BLOCK = {
    "table row": BLOCK_SUMMARY.replace(
        "Suppressed comments (1)", "Show a summary per file").replace(
        "The loop never ends.", "Detects suppressed Copilot findings."),
    "sentence": "## Pull request overview\n\nAligns guidance on suppressed Copilot findings.\n",
    "zero count": BLOCK_SUMMARY.replace("(1)", "(0)"),
    "code fence": "```html\n" + BLOCK_SUMMARY + "```\n",
    "html comment": "<!--\n" + BLOCK_SUMMARY + "-->\n",
    "heading outside details": "### Suppressed comments (1)\n\nThe loop never ends.\n",
}
ANSWER = "Suppressed findings: fixed the loop in abc1234.\n\n" + REPLY
# ai-config#3084 holds a block under a heading that reads as not clean.
NOT_CLEAN_BLOCK = "### \U0001f7e1 Changes recommended\n\n" + BLOCK_HEADING


class TestCopilotSuppressed(unittest.TestCase):
    """A collapsed Copilot finding blocks until it is answered (ai-config#3170)."""

    def run_check(self, data):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ok, issues = checker.check_copilot_suppressed(FakePR(data, []))
        self.assertEqual(ok, not issues)
        return issues

    def test_each_block_shape_blocks(self):
        self.assertEqual(checker.classify_verdict(
            NOT_CLEAN_BLOCK, "COMMENTED", COPILOT), "not-clean")
        for body in (BLOCK_SUMMARY, BLOCK_LOW_CONFIDENCE, BLOCK_HEADING, NOT_CLEAN_BLOCK):
            with self.subTest(body=body):
                issues = self.run_check(pr_data(reviews=[review(body, COPILOT)]))
                self.assertEqual(len(issues), 1)
                self.assertIn("uppressed", issues[0])

    def test_no_live_block_passes(self):
        for name, body in NO_BLOCK.items():
            with self.subTest(name):
                self.assertEqual(self.run_check(pr_data(reviews=[review(body, COPILOT)])), [])

    def test_another_reviewer_is_not_read(self):
        self.assertEqual(
            self.run_check(pr_data(reviews=[review(BLOCK_SUMMARY, "claude")])), [])

    def test_a_later_reply_naming_the_suppressed_finding_answers(self):
        reviews = [review(BLOCK_SUMMARY, COPILOT, when=EARLIER)]
        self.assertEqual(self.run_check(pr_data([comment(ANSWER)], reviews)), [])
        self.assertEqual(
            self.run_check(pr_data(reviews=[*reviews, review(ANSWER)])), [])
        listed = "Suppressed findings:\n\n- **The loop.** Fixed in abc1234.\n\n" + REPLY
        self.assertEqual(self.run_check(pr_data([comment(listed)], reviews)), [])

    def test_other_comments_do_not_answer(self):
        cases = {
            "before the review": ([comment(ANSWER, when=EARLIER)], LATER),
            "does not name the block": ([comment(REPLY)], EARLIER),
            "only mentions the block": ([comment(
                "CI is green. I did not look at the suppressed findings: later.\n\n" + REPLY)], EARLIER),
            "quotes the form": ([comment(
                "To answer, post:\n\n```text\n" + ANSWER + "\n```\n\n" + REPLY)], EARLIER),
            "is itself a review": ([comment(
                "### Independent review of head abc1234\n\n" + ANSWER)], EARLIER),
            "empty answer line": ([comment("Suppressed findings:\n\n" + REPLY)], EARLIER),
            "no agent marker": ([comment("Suppressed findings: they are fine.")], EARLIER),
            "not a maintainer": ([comment(ANSWER, login="someone")], EARLIER),
        }
        for name, (comments, when) in cases.items():
            with self.subTest(name):
                self.assertEqual(len(self.run_check(pr_data(
                    comments, [review(BLOCK_SUMMARY, COPILOT, when=when)]))), 1)

    def test_a_later_clean_review_does_not_answer(self):
        reviews = [review(NOT_CLEAN_BLOCK, COPILOT, when=EARLIER),
                   review("### Verdict\n\nReady for merge.\n", COPILOT)]
        self.assertEqual(len(self.run_check(pr_data(reviews=reviews))), 1)

    def test_a_reply_answers_only_earlier_blocks(self):
        issues = self.run_check(pr_data([comment(ANSWER, when=PUSHED)], [
            review(BLOCK_SUMMARY, COPILOT, when=EARLIER),
            review(BLOCK_HEADING, COPILOT, when=LATER)]))
        self.assertEqual(len(issues), 1)
        self.assertIn(LATER, issues[0])

    def test_main_reports_it(self):
        data = pr_data([comment("Why?", when=EARLIER), comment(REPLY)],
                       [review(BLOCK_SUMMARY, COPILOT)])
        code, text = TestCheckerGate.run_main(self, data)
        self.assertEqual(code, 1)
        self.assertIn("collapsed findings block", text)
        code, _ = TestCheckerGate.run_main(self, pr_data(
            [comment(ANSWER)], [review(BLOCK_SUMMARY, COPILOT, when=EARLIER)]))
        self.assertEqual(code, 0)


CLAUDE = "**Claude finished review** \u2014 [View run](https://github.com/o/r/actions/runs/1)\n\n---\n\n"
VERDICT = "\n### Verdict\n\n**No blocking issues**\n"
# The label forms seen on ai-config#7613, ai-config#7614, psw#1049, psw#1053 and lds#4317.
SUGGESTIONS = {
    "bold, plural": "**Suggestions**\n\n- Rename `x`.\n",
    "bold, not blocking": "**Suggestions (not blocking)**\n\n- Rename `x`.\n",
    "heading": "### Suggestion (non-blocking)\n\nRename `x`.\n",
    "bold with a title": "**Suggestion: describe the test**\n- Say how it ran.\n",
    "list item": "- **Suggestion** \u2014 `a.yml:6`: the header is stale.\n",
    "plain line": "Suggestions (optional):\n\n- Rename `x`.\n",
}
NO_SUGGESTIONS = {
    "none, on the same line": "**Suggestions:** none.\n",
    "none, on the next line": "**Suggestions (not blocking)**\n\nNone.\n",
    "a sentence": "Suggestions are optional, and I have a suggestion for no file.\n",
    "an earlier round": "### Earlier findings\n\n- **Suggestion, rename `x`**: fixed by abc1234.\n",
    "code": "```text\n**Suggestions**\n- x\n```\n",
    "a quotation": "> **Suggestions**\n> - x\n",
    "a comment": "<!--\n**Suggestions**\n- x\n-->\n",
    "a collapsed block": "<details>\n**Suggestions**\n- x\n</details>\n",
}
SUGGESTIONS_ANSWER = "Suggestions answered: renamed `x` in abc1234.\n\n" + REPLY


class TestReviewSuggestions(unittest.TestCase):
    """A Claude review's suggestions block until they are answered (ai-config#7600)."""

    def run_check(self, comments):
        with contextlib.redirect_stdout(io.StringIO()):
            ok, issues = checker.check_review_suggestions(FakePR(pr_data(comments), []))
        self.assertEqual(ok, not issues)
        return issues

    @staticmethod
    def claude(text, when=EARLIER):
        return comment(CLAUDE + "### Findings\n\n" + text + VERDICT, login="github-actions", when=when)

    def test_each_label_form_blocks(self):
        for name, text in SUGGESTIONS.items():
            with self.subTest(name):
                self.assertEqual(len(self.run_check([self.claude(text)])), 1)

    def test_no_live_suggestion_passes(self):
        for name, text in NO_SUGGESTIONS.items():
            with self.subTest(name):
                self.assertEqual(self.run_check([self.claude(text)]), [])

    def test_the_section_after_earlier_findings_is_read(self):
        text = NO_SUGGESTIONS["an earlier round"] + "\n### New findings\n\n" + SUGGESTIONS["bold, plural"]
        self.assertEqual(len(self.run_check([self.claude(text)])), 1)

    def test_a_later_answer_clears_every_earlier_round(self):
        rounds = [self.claude(SUGGESTIONS["heading"]), self.claude(SUGGESTIONS["list item"])]
        self.assertEqual(len(self.run_check(rounds)), 2)
        self.assertEqual(self.run_check([*rounds, comment(SUGGESTIONS_ANSWER)]), [])
        for listed in ("Suggestions answered:\n\n- **Rename `x`.** Done.\n\n",
                       "Suggestions answered:\r\n\r\n* Done.\r\n\r\n",
                       "Suggestions answered:\n\n1. Done.\n\n",
                       "Suggestions answered:\n+ [x] `x` renamed.\n\n"):
            self.assertEqual(self.run_check([*rounds, comment(listed + REPLY)]), [])
        for empty in ("- - -", "* * *", "- [ ]", "- [ ] <!-- x -->", "- <!-- x -->", "-   <!-- x -->"):
            with self.subTest(empty):
                self.assertEqual(len(self.run_check(
                    [*rounds, comment(f"Suggestions answered:\n\n{empty}\n\n" + REPLY)])), 2)

    def test_other_comments_do_not_answer(self):
        cases = {
            "before the review": ([comment(SUGGESTIONS_ANSWER, when=EARLIER)], LATER),
            "a reply in other words": ([comment("Fixed the suggestions.\n\n" + REPLY)], EARLIER),
            "empty answer line": ([comment("Suggestions answered:\n\n" + REPLY)], EARLIER),
            "no agent marker": ([comment("Suggestions answered: all done.")], EARLIER),
            "not a maintainer": ([comment(SUGGESTIONS_ANSWER, login="someone")], EARLIER),
            "a later clean review": ([self.claude("No new findings.\n", when=LATER)], EARLIER),
        }
        for name, (comments, when) in cases.items():
            with self.subTest(name):
                self.assertEqual(len(self.run_check(
                    [self.claude(SUGGESTIONS["bold, plural"], when=when), *comments])), 1)

    def test_another_author_is_not_read(self):
        self.assertEqual(self.run_check([comment(SUGGESTIONS["bold, plural"])]), [])

    def test_main_reports_it(self):
        review_text = self.claude(SUGGESTIONS["bold, plural"])
        code, text = TestCheckerGate.run_main(self, pr_data([review_text]))
        self.assertEqual(code, 1)
        self.assertIn("lists suggestions", text)
        code, _ = TestCheckerGate.run_main(self, pr_data([review_text, comment(SUGGESTIONS_ANSWER)]))
        self.assertEqual(code, 0)


PREVIEW_ANSWER = "Preview reports answered: the slide holds one proof, so it stays long.\n\n" + REPLY
PREVIEW_REPORTS = {
    "too tall": "<!-- check-slide-overflow -->\n**Slide overflow:** 20 slide(s) run past the bottom",
    "too wide": "<!-- check-slide-overflow -->\n**Slide overflow:** 1 slide(s) newly run past the right edge",
    "margins": "<!-- check-pdf-margins -->\n**PDF margins:** 3 line(s) of the PDF handouts are cut off",
}
PREVIEW_CLEAR = {
    "slides": "<!-- check-slide-overflow -->\n**Slide overflow:** no slide newly runs past its bottom",
    "margins": "<!-- check-pdf-margins -->\n**PDF margins:** no handout cuts off text",
    "not compared": "<!-- check-slide-overflow -->\n\n**Not compared:** 2 deck(s) could not be measured",
    "accessibility": "<!-- check-accessibility -->\n**Accessibility:** axe-core found 34 violation(s)",
    "a quotation": "The report:\n\n" + PREVIEW_REPORTS["too tall"],
}


class TestPreviewReports(unittest.TestCase):
    """A preview check's report blocks until it clears or is answered (ai-config#7716)."""

    @staticmethod
    def report(text, login="github-actions[bot]", **times):
        return {**comment(text, login=login, when=EARLIER), "updatedAt": EARLIER, **times}

    def run_check(self, comments):
        with contextlib.redirect_stdout(io.StringIO()):
            ok, issues = checker.check_preview_reports(FakePR(pr_data(comments), []))
        self.assertEqual(ok, not issues)
        return issues

    def test_each_report_blocks(self):
        for name, text in PREVIEW_REPORTS.items():
            for login in ("github-actions[bot]", "github-actions"):
                with self.subTest(name, login=login):
                    self.assertEqual(len(self.run_check([self.report(text, login)])), 1)

    def test_no_report_passes(self):
        for name, text in PREVIEW_CLEAR.items():
            with self.subTest(name):
                self.assertEqual(self.run_check([self.report(text)]), [])
        self.assertEqual(self.run_check([self.report(PREVIEW_REPORTS["margins"], "someone")]), [])

    def test_an_answer_counts_only_after_the_last_edit(self):
        text, answer = PREVIEW_REPORTS["too tall"], comment(PREVIEW_ANSWER)
        self.assertEqual(self.run_check([self.report(text), answer]), [])
        edited = self.report(text, updatedAt="2026-10-17T07:00:00Z")
        self.assertEqual(len(self.run_check([edited, answer])), 1)
        self.assertEqual(len(self.run_check([self.report(text), comment(REPLY)])), 1)
        # Without an edit time, no answer can be shown to follow the last edit.
        self.assertEqual(len(self.run_check([self.report(text, updatedAt=""), answer])), 1)

    def test_a_live_run_reads_the_edit_time(self):
        report = self.report(PREVIEW_REPORTS["too tall"], updatedAt="",
                             url="https://github.com/o/r/pull/1#issuecomment-77")
        for edited, blocked in ((EARLIER, 0), ("2026-10-17T07:00:00Z", 1)):
            pr = FakePR(pr_data([report, comment(PREVIEW_ANSWER)]), [])
            pr.repo = "o/r"
            with self.subTest(edited), patch.object(
                    checker, "_gh_api_json", return_value={"updated_at": edited}) as read, \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(len(checker.check_preview_reports(pr)[1]), blocked)
                read.assert_called_once_with("repos/o/r/issues/comments/77")

    def test_main_reports_it(self):
        report = self.report(PREVIEW_REPORTS["too tall"])
        code, text = TestCheckerGate.run_main(self, pr_data([report]))
        self.assertEqual(code, 1)
        self.assertIn("The check-slide-overflow comment", text)
        code, _ = TestCheckerGate.run_main(self, pr_data([report, comment(PREVIEW_ANSWER)]))
        self.assertEqual(code, 0)


class TestConfiguredMaintainers(unittest.TestCase):
    """The three standalone copies resolve maintainers the same way."""

    reminder = load(
        "reminder_copy", ROOT / "hooks" / "remind-generalize-maintainer-pr-comment.py")

    def resolve(self, env, config=None):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "local.json"
            if config is not None:
                path.write_text(json.dumps(config), encoding="utf-8")
            full = {"AI_CONFIG_LOCAL": str(path), **env}
            with patch.dict(os.environ, full, clear=False):
                if "MAINTAINER_LOGINS" not in env:
                    os.environ.pop("MAINTAINER_LOGINS", None)
                return (lib.maintainer_logins(), hook.maintainer_logins(),
                        {x.lower() for x in self.reminder.logins()})

    def test_default_is_the_repo_owner(self):
        for got in self.resolve({}):
            self.assertEqual(got, {"d-morrison"})

    def test_config_file_names_the_maintainers(self):
        for got in self.resolve({}, {"maintainers": ["Alice", "bob"]}):
            self.assertEqual(got, {"alice", "bob"})

    def test_empty_env_means_no_maintainers(self):
        for got in self.resolve({"MAINTAINER_LOGINS": ""}, {"maintainers": ["alice"]}):
            self.assertEqual(got, set())

    def test_config_path_expands_a_tilde(self):
        import tempfile
        with tempfile.TemporaryDirectory() as home:
            (Path(home) / "ai.json").write_text(
                '{"maintainers": ["dana"]}', encoding="utf-8")
            # expanduser reads USERPROFILE, not HOME, on Windows.
            env = {"HOME": home, "USERPROFILE": home, "AI_CONFIG_LOCAL": "~/ai.json"}
            with patch.dict(os.environ, env):
                os.environ.pop("MAINTAINER_LOGINS", None)
                self.assertEqual(lib.maintainer_logins(), {"dana"})
                self.assertEqual(hook.maintainer_logins(), {"dana"})
                self.assertEqual(
                    {x.lower() for x in self.reminder.logins()}, {"dana"})

    def test_env_wins_over_the_config_file(self):
        for got in self.resolve({"MAINTAINER_LOGINS": "carol"}, {"maintainers": ["alice"]}):
            self.assertEqual(got, {"carol"})

    def resolve_text(self, text):
        """Resolve with a config file holding `text` (None: no file)."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "local.json"
            if text is not None:
                path.write_text(text, encoding="utf-8")
            err = io.StringIO()
            with patch.dict(os.environ, {"AI_CONFIG_LOCAL": str(path)}):
                os.environ.pop("MAINTAINER_LOGINS", None)
                with contextlib.redirect_stderr(err):
                    got = (lib.maintainer_logins(), hook.maintainer_logins(),
                           {x.lower() for x in self.reminder.logins()})
            return got, err.getvalue()

    def test_bad_config_warns_and_falls_back_to_the_default(self):
        bad = ["{not json", '["alice"]', '{"maintainers": "alice"}',
               '{"maintainers": ["alice", 7]}', '{"maintainers": [""]}',
               '{"maintainers": null}']
        for text in bad:
            got, err = self.resolve_text(text)
            for one in got:
                self.assertEqual(one, {"d-morrison"}, text)
            self.assertEqual(err.count("ignoring"), 3, text)

    def test_unconfigured_is_silent_and_uses_the_default(self):
        for text in (None, "{}", '{"maintainers": []}'):
            got, err = self.resolve_text(text)
            for one in got:
                self.assertEqual(one, {"d-morrison"}, text)
            self.assertEqual(err, "", text)


class FakeRun:
    """Stands in for `subprocess.run`, recording each call."""

    def __init__(self, stdout="", returncode=0, stderr="", raises=None):
        self.result = SimpleNamespace(stdout=stdout, returncode=returncode, stderr=stderr)
        self.raises = raises
        self.calls = []

    def __call__(self, cmd, **_kwargs):
        self.calls.append(cmd)
        if self.raises:
            raise self.raises
        return self.result


class TestSessionLogin(unittest.TestCase):
    """A cloud session adds its own GitHub login to the default (ai-config#6321)."""

    copies = (lib, hook, TestConfiguredMaintainers.reminder)

    def setUp(self):
        self.forget_login()
        self.addCleanup(self.forget_login)

    def forget_login(self):
        for module in self.copies:
            module._session_login.cache_clear()

    def test_the_login_is_asked_for_once_per_process(self):
        for run in (FakeRun(stdout="second-account\n"), FakeRun(raises=OSError("gh not found"))):
            self.resolve("true", run)
            self.resolve("true", run, forget=False)
            self.assertEqual(len(run.calls), len(self.copies))

    def resolve(self, remote, run, forget=True):
        """Each copy's logins with no env list and no config file."""
        import tempfile
        if forget:
            self.forget_login()
        got = []
        with tempfile.TemporaryDirectory() as tmp:
            env = {"AI_CONFIG_LOCAL": str(Path(tmp) / "absent.json")}
            if remote is not None:
                env["CLAUDE_CODE_REMOTE"] = remote
            with patch.dict(os.environ, env):
                os.environ.pop("MAINTAINER_LOGINS", None)
                if remote is None:
                    os.environ.pop("CLAUDE_CODE_REMOTE", None)
                err = io.StringIO()
                for module in self.copies:
                    with patch.object(module.subprocess, "run", run), \
                            contextlib.redirect_stderr(err):
                        got.append({x.strip().lower() for x in
                                    module._configured_maintainers().split(",")})
        return got, err.getvalue()

    def test_cloud_adds_the_session_login(self):
        run = FakeRun(stdout="Second-Account\n")
        got, err = self.resolve("true", run)
        for one in got:
            self.assertEqual(one, {"d-morrison", "second-account"})
        self.assertEqual(err, "")
        self.assertEqual(run.calls[0], ["gh", "api", "user", "--jq", ".login"])

    def test_outside_the_cloud_asks_nothing(self):
        for remote in (None, "", "false"):
            run = FakeRun(stdout="second-account\n")
            got, _ = self.resolve(remote, run)
            for one in got:
                self.assertEqual(one, {"d-morrison"}, remote)
            self.assertEqual(run.calls, [], remote)

    def test_gh_trouble_warns_and_keeps_the_default(self):
        cases = (FakeRun(returncode=1, stderr="HTTP 401"),
                 FakeRun(stdout="not a login\n"),
                 FakeRun(stdout=""),
                 FakeRun(raises=OSError("gh not found")))
        for run in cases:
            got, err = self.resolve("true", run)
            for one in got:
                self.assertEqual(one, {"d-morrison"})
            self.assertEqual(err.count("could not read the session's GitHub login"), 3)

    def test_session_login_feedback_blocks_and_agent_reply_answers(self):
        run = FakeRun(stdout="second-account\n")
        with patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true"}):
            os.environ.pop("MAINTAINER_LOGINS", None)
            with patch.object(lib.subprocess, "run", run):
                unread = lib.unread_maintainer_feedback(pr_data(
                    [comment("should we use pi here?", login="second-account")]))
                answered = lib.unread_maintainer_feedback(pr_data([
                    comment("should we use pi here?", login="second-account", when=EARLIER),
                    comment("> should we use pi here?\n\n" + REPLY, login="second-account")]))
        self.assertEqual(unread, [asked(LATER, "should we use pi here?", "second-account")])
        self.assertEqual(answered, [])


class TestReminderSkipsAgentPosts(unittest.TestCase):
    """The reminder ignores an agent's own post under the maintainer's login."""

    reminder = TestConfiguredMaintainers.reminder

    def event(self, body):
        return ('<event source="github" kind="issue_comment.created">'
                '{"user": {"login": "carol"}, "body": "' + body + '"}</event>')

    def test_user_comment_fires_and_agent_comment_does_not(self):
        with patch.dict(os.environ, {"MAINTAINER_LOGINS": "carol"}):
            self.assertEqual(self.reminder.maintainer_event(self.event("Use pi.")), "carol")
            agent = self.event("Done in abc123.\\n\\n---\\n"
                               "_Generated by [Claude Code](https://claude.ai/code)_")
            self.assertIsNone(self.reminder.maintainer_event(agent))

    def test_marker_pattern_matches_the_library(self):
        self.assertEqual(self.reminder.AGENT_AUTHORSHIP_RE.pattern,
                         lib.AGENT_AUTHORSHIP_RE.pattern)


if __name__ == "__main__":
    unittest.main(verbosity=2)
