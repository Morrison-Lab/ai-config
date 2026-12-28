#!/usr/bin/env python3
"""Guard: a claim that a PR awaits merge, or that work is still to do, needs a live read.

ai-config#4834. On 2026-10-29 a project coordinator told the user that
mcsg#52 was "waiting on your merge". It had the claim from a stale handoff
summary, and the PR had already merged; the user had to answer "look again".
The same session proposed drafting Homework 2-6 as the next step from a stale
memory note, and those had merged too (mcsg#18, #43-#46).

A recalled state is a reading from some earlier moment. A claim that a PR is
open, or that work is not done, is a claim about NOW, and the forge answers it
in one call. The condition is decidable from the transcript:

    the reply asserts pending PR state or pending work
    AND no tool call since the last user turn read that state live

Two kinds of claim, with different evidence:

  1. PR state -- "waiting on your merge", "awaiting review", "ready for you to
     merge", "PR #52 is still open", "hasn't been merged". Merge wording counts
     on its own; review, approval and open-state wording count only when the
     sentence names a PR. Needs a fetch of that PR: GitHub MCP
     `pull_request_read` (method get) or `issue_read`, a PR list or search,
     hearthbot `list_prs`, `gh pr view/list/status`, `gh api .../pulls[/N]`,
     `gh issue view`, `gh api .../issues/N` (an issue's state, or a PR's:
     GitHub serves both there),
     `glab mr view/list`, or `check-pr-fully-clean.py`. When the sentence names
     numbers, a single-PR fetch must name the same number, and the same repo
     when both name one; a list or search covers any number. A loop over
     literal words (`for n in 931 932; do gh api .../pulls/$n; done`) reads
     each of them (scripts/lib/shell_loops.py).
  2. Pending work -- "Homework 3 still needs drafting", "issue #40 hasn't been
     done", "drafting Homework 2-6 is next". Counts only when the sentence
     names a forge item or a course deliverable, so "next, write the tests"
     passes. Needs any live forge or remote read: a PR fetch as above, a
     GitHub MCP issue, commit, branch, file or code read, a read-only `gh
     issue`/`gh search`/`gh api` call, or `git fetch`/`pull`/`ls-remote`. A
     forge write, a local checkout, a remote-tracking ref read without a fetch,
     and a memory note do not count; those are where a stale claim comes from.

  3. Merge readiness -- "#52 is ready to merge", "ready for your review",
     "waiting on your merge", "mergeable". Needs a read of that PR's
     MERGEABILITY, not just its state (ai-config#6157). On 2026-11-26 lds#3251
     sat on the user's merge list with merge conflicts; the user answered
     "3251 has merge conflicts; always check". A list, a search, hearthbot
     `list_prs`, or `gh pr view N --json state` says the PR is open and
     nothing about conflicts. What counts: GitHub MCP `pull_request_read`
     method get (it returns `mergeable_state`), `gh api repos/O/R/pulls/N`
     (with no `--jq`, or a `--jq` naming `mergeable`), `gh pr view N` asking
     for `mergeable` or `mergeStateStatus`, `build-pr-payload.py`, or
     `check-pr-fully-clean.py`. A sentence that calls the state "unverified"
     passes, so the reply can say plainly what it could not check. A read
     whose result SHOWS conflicts (`"mergeable": false`, `CONFLICTING`,
     `dirty`) does not cover the claim. This kind also runs on
     `message_coordinator` and `message_thread`, which carry a thread's
     "ready" to the coordinator, and at PreToolUse it is not capped, so
     resending the same "ready" never gets it through.
     A "Ready for merge" under a review's `### Verdict` heading, or inside its
     `<!-- review-data: ... -->` block, is a code-review verdict on the diff,
     not a merge-readiness claim, and passes (`scripts/lib/review_verdict.py`).
     gha's review job forbids reading mergeability, so this hook's "say the
     state is unverified" escape had every review verdict ending
     with an unverified-mergeability sentence (Morrison-Lab/mcs#278,
     2026-12-09).

Text in code spans, in double or curly quotes, and on blockquote lines is a
quotation rather than a claim, and is skipped.

Runs on two events, because a project thread posts its reply through a tool
call before the turn ends (ai-config#4830):

  PreToolUse on a hearthbot reply tool -- denies the call, so the claim never
      reaches the user. The two relays and `send_message` get only the
      merge-readiness check.
  Stop -- blocks the final message in a session that replies in plain text.
      It yields when a reply tool call since the last user turn went through,
      since the PreToolUse run already judged that text.

Fires at most once per distinct text and at most twice per user turn, per
transcript, so a claim the forge cannot settle (the forge is down, or the
claim is not about forge work) cannot wedge the session however it is
reworded. Fails OPEN on any parse trouble, including when the sibling module
it reuses cannot load.

In a claude.ai project thread, which keeps no transcript on disk, when
`transcript_path` names no readable file (transcript_meta.transcript_readable;
elsewhere a missing transcript is still judged strictly), the calls that
record-project-calls.py wrote down are read instead (ai-config#6772). With no
such record either, no read can be seen, so a claim passes with a notice
naming the read the hook could not see, instead of a refusal that no read
could lift (ai-config#6755).
"""
import hashlib
import json
import os
import re
import sys
import tempfile

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"
)
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

try:
    from tool_names import standard_lines  # ai-config#7004
except ImportError as _exc:  # broken install: miss a renamed server's calls only
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)
    standard_lines = iter

try:
    from shell_loops import expand_loops  # ai-config#6264
    from transcript_meta import is_real_user_turn as _is_user_turn  # ai-config#4983
    from transcript_meta import missing_transcript_context, transcript_readable  # ai-config#6755
    from call_ledger import evidence_path  # ai-config#6772
    from review_verdict import is_review_verdict
    from sibling import load_sibling

    _offer = load_sibling(__file__, "no-offer-to-file.py", "no_offer_to_file", required=True)
    last_assistant_text = _offer.last_assistant_text
    sentence_around = _offer.sentence_around
    strip_code = _offer.strip_code
except Exception:
    sys.exit(0)

REPLY_TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message)$"
)
MAX_FIRES_PER_TURN = 2
# The merge-readiness check also runs on the relays that carry a thread's
# "ready" to the coordinator (ai-config#6157), and on `send_message`, by which a
# Remote Control session on the user's device reports (ai-config#6130); the
# other checks do not.
READY_TOOL_RX = re.compile(
    r"^mcp__(?:hearthbot__(?:reply|post_message|update_message|edit_message"
    r"|message_coordinator|message_thread)|claude[-_]code[-_]remote__send_message)$", re.I
)
# A result showing the PR cannot merge cleanly (ai-config#6157), or the
# checker's line for a user comment no agent reply has answered: a PR the user
# has commented on is off the merge list until the owner thread answers it
# and reports a new clean head (Ezra, 2026-12-01, ai-config#6321).
CONFLICT_RX = re.compile(
    r"[\"']?mergeable[\"']?\s*[:=]\s*[\"']?(false|CONFLICTING)\b"
    r"|mergeable_?state[\"']?\s*[:=]\s*[\"']?dirty\b"
    r"|merge_?state_?status[\"']?\s*[:=]\s*[\"']?dirty\b"
    r"|Maintainer feedback no agent reply has answered",
    re.I,
)

_WHO = r"(your|ezra'?s|the user'?s|the|a|an|human|their|his|her)"
_PR_ACT = r"(merge|merging|mwc|review|approval|sign-?off|go-?ahead|merge words?)"
_WAIT = r"(waiting|waits?|awaiting|blocked|stuck|held|sitting)"

PR_STRONG_RX = re.compile(
    r"\b" + _WAIT + r" (on|for) (" + _WHO + r" )?" + _PR_ACT + r"\b"
    r"|\b(awaits?|awaiting) (" + _WHO + r" )?" + _PR_ACT + r"\b"
    r"|\bready (for (you|ezra|the user) )?to (be )?merged?\b"
    r"|\bready for (" + _WHO + r" )?(merge|review|mwc)\b"
    r"|\bup for (" + _WHO + r" )?(merge|review)\b"
    r"|\bfor (you|ezra|the user) to (merge|review)\b"
    r"|\bneeds? (" + _WHO + r" )?(merge|review|approval|mwc)\b"
    r"|\b(hasn'?t|has not|haven'?t|have not|isn'?t|is not|aren'?t|are not) (yet )?(been )?(merged|reviewed)\b"
    r"|\bnot (yet )?merged\b|\byet to (be )?merged?\b"
    r"|\bpending (merge|review)\b",
    re.I,
)
# Merge wording is about a PR by itself; review or approval wording is not.
MERGE_WORD_RX = re.compile(r"merg|mwc", re.I)

# A claim that the PR can merge now, or is the user's to merge (ai-config#6157).
# The first alternatives carry merge wording and count on their own; the last
# (ready, mergeable, ready for review) counts only beside a PR reference.
_MERGE_ACT = r"(merge|merging|mwc|merge words?|merge go-?ahead)"
MERGE_READY_RX = re.compile(
    r"\b" + _WAIT + r" (on|for) (" + _WHO + r" )?" + _MERGE_ACT + r"\b"
    r"|\b(awaits?|awaiting) (" + _WHO + r" )?" + _MERGE_ACT + r"\b"
    r"|\bready (for (you|ezra|the user) )?to (be )?merged?\b"
    r"|\bready for (" + _WHO + r" )?(merge|mwc)\b"
    r"|\bup for (" + _WHO + r" )?merge\b"
    r"|\bfor (you|ezra|the user) to merge\b"
    r"|\bneeds? (" + _WHO + r" )?(merge|mwc)\b"
    r"|\bpending merge\b",
    re.I,
)
READY_CONTEXT_RX = re.compile(
    r"\b(is|are|now|looks?|reads?)( now)? ((all )?(green|clean),? and )?(ready|mergeable|merge-?ready)\b"
    r"|\bready for (" + _WHO + r" )?review\b",
    re.I,
)
UNVERIFIED_RX = re.compile(r"\bunverified\b|\bnot (yet )?(re-?)?(checked|verified)\b", re.I)

PR_WEAK_RX = re.compile(
    r"\b(is|are|still|remains?|stays?|sitting|sits)( still)? (open|in review|under review|unmerged)\b",
    re.I,
)
PR_CONTEXT_RX = re.compile(
    r"\b(PRs?|pull requests?|MRs?|merge requests?)\b|#\d+|/pull/\d+|(?<![\w&])!\d+\b",
    re.I,
)

_WORK_PART = (
    r"(drafted|written|done|implemented|started|finished|shipped|landed|ported"
    r"|built|merged|made|created|added|opened)"
)
WORK_RX = re.compile(
    r"\b(still|yet) (needs?|has|have|to be|remains? to be)\b[^.!?\n]{0,20}?"
    r"\b(draft|writ|implement|port|done|finish|ship|land|build|built|start|add|creat)\w*"
    r"|\b(hasn'?t|has not|haven'?t|have not|isn'?t|is not|aren'?t|are not) (yet )?(been )?"
    + _WORK_PART + r"\b"
    r"|\bnot yet " + _WORK_PART + r"\b"
    r"|\byet to be \w+ed\b"
    r"|\b(draft|writ|port|implement|build)\w*\b[^.!?\n]{0,60}?\b(is|are|comes?) next\b"
    r"|\bnext( up| step| steps)?( is| are| would be|:|,)\s+(to )?"
    r"(draft|write|port|implement|build)\w*\b",
    re.I,
)
# Pending work is about forge state only when it names a forge item or a
# course deliverable.
WORK_CONTEXT_RX = re.compile(
    PR_CONTEXT_RX.pattern
    + r"|\b(issues?|homeworks?|hw ?\d|labs?|worksheets?|handouts?|exams?|midterms?"
    r"|quiz(zes)?|chapters?|assignments?|lectures?|syllabus)\b",
    re.I,
)

# A negation just before the match reports that nothing is pending. The gap
# stops at clause punctuation, so a stray "no," does not negate what follows.
NEGATED_BEFORE_RX = re.compile(
    r"\b(no longer|nothing|none|not|isn'?t|aren'?t|wasn'?t|no)\b[^.!?,;:\n]{0,12}$", re.I
)

# Quoted words are a report of someone's claim, not this message's claim.
QUOTED_RX = re.compile(r'"[^"\n]*"|\u201c[^\u201d\n]*\u201d|^[ \t]*>.*$', re.M)

REF_RX = re.compile(
    r"(?:\b([\w.-]+)/)?([\w.-]+)?#(\d+)\b|/([\w.-]+)/pull/(\d+)\b"
    r"|\b(?:PR|MR|pull request) (\d+)\b|(?<![\w&])!(\d+)\b",
    re.I,
)


# A reference the sentence itself calls an issue: "closes lds#3250", "issue #40",
# or a link to `/issues/40` (ai-config#5674). An issue is never merged or reviewed.
ISSUE_BEFORE_RX = re.compile(
    r"\b(?:clos(?:e|es|ed|ing)|fix(?:es|ed)?|resolv(?:e|es|ed)|issues?)\s+\[?\Z", re.I)
ISSUE_LINK_AFTER_RX = re.compile(r"\]\(https://github\.com/[\w.-]+/[\w.-]+/issues/\d")


def claim_refs(sentence, drop_issues=False):
    """{(repo or None, number)} named in `sentence`.

    With `drop_issues`, for a claim about merging or review, a reference the
    sentence calls an issue is left out while another reference remains.
    """
    matches = list(REF_RX.finditer(sentence))
    if drop_issues:
        kept = [m for m in matches
                if not ISSUE_BEFORE_RX.search(sentence, 0, m.start())
                and not ISSUE_LINK_AFTER_RX.match(sentence, m.end())]
        matches = kept or matches
    out = set()
    for m in matches:
        if m.group(3):
            out.add(((m.group(2) or "").lower() or None, m.group(3)))
        elif m.group(5):
            out.add((m.group(4).lower(), m.group(5)))
        else:
            out.add((None, m.group(6) or m.group(7)))
    return out


# --- live reads ---------------------------------------------------------
PR_LIST_TOOL_RX = re.compile(
    r"^mcp__(github__(list_pull_requests|search_pull_requests)|hearthbot__list_prs)$"
)
PR_ONE_TOOL_RX = re.compile(r"^mcp__github__(pull_request_read|issue_read)$")
WORK_TOOL_RX = re.compile(
    r"^mcp__github__(issue_read|list_issues|search_issues|list_commits|get_commit"
    r"|get_file_contents|search_code|list_branches|list_pull_requests"
    r"|search_pull_requests|pull_request_read)$"
)
# A command reads the forge only through a forge client.
FORGE_CLIENT_RX = re.compile(
    r"(^|[\s;&|(])(gh|glab|curl|wget)\s|\b(check-pr-fully-clean|build-pr-payload)\.py\b"
)
WRITE_CMD_RX = re.compile(
    r"\s(-X|--method)\s*['\"]?(POST|PUT|PATCH|DELETE)\b|\s(-f|-F|--field|--raw-field|--input)\s"
    r"|\bgh (pr|issue) (merge|create|close|edit|comment|reopen|ready|review)\b"
    r"|\bglab (mr|issue) (merge|create|close|update|note|approve)\b",
    re.I,
)
GH_VIEW_RX = re.compile(r"\b(gh pr view|gh issue view|glab mr view)\b([^|;&\n]*)")
VIEW_ARG_RX = re.compile(r"/(?:pull|issues)/(\d+)\b|/merge_requests/(\d+)\b|(?<![\w/=-])#?(\d+)\b")
API_ONE_RX = re.compile(
    r"repos/[\w.-]+/([\w.-]+)/pulls/(\d+)(?![\w/])|/merge_requests/(\d+)(?![\w/])"
)
# GitHub serves a PR under issues/N too, with its state but not its
# mergeability (ai-config#6244, ai-config#6307).
API_ISSUE_RX = re.compile(r"repos/[\w.-]+/([\w.-]+)/issues/(\d+)(?![\w/])")
SCRIPT_RX = re.compile(r"\b(?:check-pr-fully-clean|build-pr-payload)\.py\b([^|;&\n]*)")
# The checker's options that take a value, with that value: a waived run id or a
# number in the waiver words is not the PR number (ai-config#5566). The closing
# quote is optional because SCRIPT_RX stops at a `;` inside quoted words. The
# test compares the list with check-pr-fully-clean.py's own options.
SCRIPT_VALUE_OPT_RX = re.compile(
    r"\s--(?:waive-check-run|waive-reviewer|waiver-words|quorum|from-json"
    r"|annotations-read|annotations-base|reviewer-out-of-quota)"
    r"""(?:=|\s+)(?:"[^"]*"?|'[^']*'?|\S+)"""
)
REPO_FLAG_RX = re.compile(r"(?:-R|--repo)[ =]['\"]?[\w.-]+/([\w.-]+)")
PR_LIST_CMD_RX = re.compile(
    r"\bgh pr (list|status)\b|\bglab mr list\b|\bgh search prs\b"
    r"|/pulls(?:\?|['\"\s]|$)|/merge_requests(?:\?|['\"\s]|$)"
)
WORK_CMD_RX = re.compile(
    r"\bgit (fetch|pull|ls-remote)\b"
    r"|\bgh (issue (view|list)|pr (view|list|status|diff)|search|api|release (view|list))\b"
    r"|\bglab (issue (view|list)|mr (view|list)|api)\b|api\.github\.com"
)
MERGEABLE_FIELD_RX = re.compile(r"\bmergeable|\bmergeStateStatus\b|\bmerge_status\b", re.I)
JQ_FLAG_RX = re.compile(r"\s(--jq|-q)\b")
FORGE_CALL_RX = re.compile(r"\b(?:gh|glab|curl)\s")
# The address GitHub itself gives a PR it returned. After a repository rename the
# read goes out under the old name and this carries the new one (ai-config#7003).
RESULT_URL_RX = re.compile(
    r"\"(?:html_)?url\"\s*:\s*\"https://github\.com/[\w.-]+/([\w.-]+)/pull/(\d+)\"")


def _blocks(m):
    blocks = (m.get("message") or {}).get("content") or m.get("content")
    return blocks if isinstance(blocks, list) else []


def classify_call(block):
    """(prs, pr_list, work) for one tool_use block.

    prs     -- {(repo or None, number)} whose live state the call read; the
               number "*" stands for the current branch's PR
    pr_list -- True when it read a list or search of PRs (covers any number)
    work    -- True when it read live forge or remote state of any kind
    merge   -- {(repo or None, number)} whose MERGEABILITY the call read
               (ai-config#6157); always a subset of prs
    """
    name = str(block.get("name") or "")
    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
    prs, pr_list, work, merge = set(), False, False, set()
    if PR_LIST_TOOL_RX.match(name):
        pr_list = work = True
    if PR_ONE_TOOL_RX.match(name) and str(inp.get("method") or "get") == "get":
        num = inp.get("pullNumber", inp.get("issue_number"))
        if num is not None:
            ref = ((str(inp.get("repo") or "").lower() or None), str(num).lstrip("#"))
            prs.add(ref)
            # pull_request_read get returns mergeable_state; issue_read does not.
            if name == "mcp__github__pull_request_read" and "pullNumber" in inp:
                merge.add(ref)
    if WORK_TOOL_RX.match(name):
        work = True
    cmd = inp.get("command")
    if isinstance(cmd, str):
        cmd = expand_loops(cmd)
    if isinstance(cmd, str) and FORGE_CLIENT_RX.search(cmd) and not WRITE_CMD_RX.search(cmd):
        flag = REPO_FLAG_RX.search(cmd)
        repo = flag.group(1).lower() if flag else None

        def own_repo(args):
            # Each command in a chain names its own repo (ai-config#5694:
            # `gh pr view 57 -R o/dds; gh pr view 27 -R o/dlg` read dlg#27,
            # not dds#27); the first flag in the command is only a fallback.
            own = REPO_FLAG_RX.search(args)
            return own.group(1).lower() if own else repo

        for v in GH_VIEW_RX.finditer(cmd):
            args = REPO_FLAG_RX.sub(" ", v.group(2))
            nums = [next(g for g in a.groups() if g) for a in VIEW_ARG_RX.finditer(args)]
            refs = {(own_repo(v.group(2)), n) for n in (nums[:1] or ["*"])}
            prs.update(refs)
            if MERGEABLE_FIELD_RX.search(v.group(2)):
                merge.update(refs)
        for a in API_ONE_RX.finditer(cmd):
            ref = ((a.group(1) or "").lower() or None, a.group(2) or a.group(3))
            prs.add(ref)
            # The whole object carries mergeable_state; a --jq filter keeps
            # only what it names.
            if not JQ_FLAG_RX.search(cmd) or MERGEABLE_FIELD_RX.search(cmd):
                merge.add(ref)
        prs.update((a.group(1).lower(), a.group(2)) for a in API_ISSUE_RX.finditer(cmd))
        for s in SCRIPT_RX.finditer(cmd):
            args = SCRIPT_VALUE_OPT_RX.sub(" ", s.group(1))
            n = re.search(r"\s#?(\d+)\b", REPO_FLAG_RX.sub(" ", args))
            if n:
                ref = (own_repo(s.group(1)), n.group(1))
                prs.add(ref)
                merge.add(ref)
        if PR_LIST_CMD_RX.search(cmd):
            pr_list = True
    if isinstance(cmd, str) and not WRITE_CMD_RX.search(cmd) and WORK_CMD_RX.search(cmd):
        work = True
    if prs or pr_list:
        work = True
    return prs, pr_list, work, merge


def _result_text(block):
    """The text of a tool_result block, whether a string or a list of parts."""
    content = block.get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(
        c.get("text") for c in content
        if isinstance(c, dict) and isinstance(c.get("text"), str)
    )


def renamed_ref(prs, pr_list, command, text):
    """The one PR a call read, under the repository name its result gives, or None.

    A renamed repository answers to its old name and reports its new one. The
    result counts only when nothing else could have printed it: one PR read, no
    list, one forge command, and one repository named for that number. Otherwise
    another repository's PR with the same number would pass as read.
    """
    if len(prs) != 1 or pr_list or len(FORGE_CALL_RX.findall(command)) > 1:
        return None
    ((_, number),) = prs
    repos = {repo.lower() for repo, num in RESULT_URL_RX.findall(text) if num == number}
    return (repos.pop(), number) if len(repos) == 1 else None


def turn_reads(path):
    """Live reads since the last user turn, whether a reply went through, and the turn's id."""
    calls, errored, replies, conflicted = {}, set(), set(), set()
    commands = {}
    turn = 0
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for idx, line in enumerate(standard_lines(fh)):
                try:
                    m = json.loads(line)
                except Exception:
                    continue
                if not isinstance(m, dict):
                    continue
                if _is_user_turn(m):
                    calls, errored, replies = {}, set(), set()
                    turn = m.get("uuid") or idx
                    conflicted = set()
                for b in _blocks(m):
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        if REPLY_TOOL_RX.match(str(b.get("name") or "")):
                            replies.add(b.get("id"))
                        else:
                            calls[b.get("id")] = classify_call(b)
                            inp = b.get("input")
                            commands[b.get("id")] = str(
                                inp.get("command") if isinstance(inp, dict) else "")
                    elif b.get("type") == "tool_result":
                        if b.get("is_error"):
                            errored.add(b.get("tool_use_id"))
                        # A read that SHOWS conflicts is evidence against
                        # "ready", not for it (ai-config#6157).
                        text = _result_text(b)
                        if CONFLICT_RX.search(text):
                            conflicted.add(b.get("tool_use_id"))
                        read = calls.get(b.get("tool_use_id"))
                        ref = read and renamed_ref(
                            read[0], read[1], commands.get(b.get("tool_use_id"), ""), text)
                        if ref:
                            if read[3]:
                                read[3].add(ref)
                            read[0].add(ref)
    except Exception:
        pass
    prs, pr_list, work, merge = set(), False, False, set()
    for cid, (p, lst, w, mg) in calls.items():
        if cid in errored:
            continue
        prs |= p
        if cid not in conflicted:
            merge |= mg
        pr_list = pr_list or lst
        work = work or w
    replied = any(r not in errored for r in replies)
    return prs, pr_list, work, merge, replied, turn


def _covered(ref, prs):
    repo, num = ref
    return any(n == num and (repo is None or r is None or r == repo) for r, n in prs)


def _negated(prose, start):
    return bool(NEGATED_BEFORE_RX.search(prose[max(0, start - 30):start]))


# "Tell me when PR #5 is green and mergeable" asks an agent to look; it claims nothing.
# One exact form: the condition word, the PR right after it, then the claim's words.
# Anything between them ("until CI finished and PR #5 is ready") may be a claim.
ASKS_ABOUT_RX = re.compile(
    r"\b(?:when|whether|if|once|until) (?:the )?(?:(?:PR|pull request) )?"
    r"(?:\[[^\]\n]*\]\([^)\s]*\)|https://\S+|[\w./-]*#\d+|it|this|that|they)(?: (?:is|are))?\s*\Z", re.I)


def find_merge_claim(prose, merge, relay=False):
    """(kind, phrase, missing_refs) for a merge-readiness claim with no mergeability read.

    In a relay, which briefs another agent, "when PR #5 is mergeable" is not a claim.
    """
    hits = [(m, True) for m in MERGE_READY_RX.finditer(prose)]
    hits += [(m, False) for m in READY_CONTEXT_RX.finditer(prose)]
    for m, merge_word in sorted(hits, key=lambda h: h[0].start()):
        if _negated(prose, m.start()):
            continue
        if relay and ASKS_ABOUT_RX.search(prose[max(0, m.start() - 300):m.start()]):
            continue
        if is_review_verdict(prose, m.start(), m.end()):
            continue
        sentence = sentence_around(prose, m.start(), m.end())
        if not merge_word and not PR_CONTEXT_RX.search(sentence):
            continue
        if UNVERIFIED_RX.search(sentence):
            continue
        named = claim_refs(sentence, drop_issues=True)
        missing = sorted((r for r in named if not _covered(r, merge)), key=lambda r: int(r[1]))
        if named and not missing:
            continue
        if not named and merge:
            continue
        return "mergeable", m.group(0), missing
    return None


def find_claim(prose, prs, pr_list, work, merge=frozenset()):
    """(kind, phrase, missing_refs) for the first unsupported claim, or None."""
    hit = find_merge_claim(prose, merge)
    if hit:
        return hit
    for rx, strong in ((PR_STRONG_RX, True), (PR_WEAK_RX, False)):
        for m in rx.finditer(prose):
            if _negated(prose, m.start()):
                continue
            if is_review_verdict(prose, m.start(), m.end()):
                continue
            sentence = sentence_around(prose, m.start(), m.end())
            merge_word = strong and MERGE_WORD_RX.search(m.group(0))
            if not merge_word and not PR_CONTEXT_RX.search(sentence):
                continue
            if pr_list:
                continue
            # "is still open" can be about an issue; merge and review wording cannot.
            named = claim_refs(sentence, drop_issues=strong)
            missing = sorted((r for r in named if not _covered(r, prs)), key=lambda r: int(r[1]))
            if named and not missing:
                continue
            if not named and prs:
                continue
            return "pr", m.group(0), missing
    if work:
        return None
    for m in WORK_RX.finditer(prose):
        if _negated(prose, m.start()):
            continue
        if not WORK_CONTEXT_RX.search(sentence_around(prose, m.start(), m.end())):
            continue
        return "work", m.group(0), []
    return None


# realpath, not abspath: the plugin registers hooks through a symlinked path
# (scripts/check-hook-file-resolution.py).
READY_MESSAGE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                             "messages", "no-unfetched-pr-state-claim-ready.md")
READY_FALLBACK = ("[hook: no-unfetched-pr-state-claim] This message calls a PR ready "
                  "(\"{phrase}\") and nothing this turn read {which}'s mergeability. "
                  "ai-config#6157, ai-config#4834.")


def reason_for(kind, phrase, missing):
    if kind == "mergeable":
        which = (
            "PR " + ", ".join(f"{r or ''}#{n}" for r, n in missing)
            if missing else "the PR it names"
        )
        try:
            with open(READY_MESSAGE, encoding="utf-8") as fh:
                template = fh.read().strip()
        except Exception:
            template = READY_FALLBACK
        return template.replace("{which}", which).replace("{phrase}", phrase.strip())
    if kind == "pr":
        which = (
            "PR " + ", ".join(f"{r or ''}#{n}" for r, n in missing)
            if missing else "the PR it names"
        )
        return (
            "[hook: no-unfetched-pr-state-claim] This message says a PR is still "
            f"pending (\"{phrase.strip()}\"), and nothing since the last user turn "
            f"read {which} live. A handoff summary, a memory note or an earlier "
            "turn is a reading from the past; on 2026-10-29 one said mcsg#52 was "
            "waiting on the user's merge after it had merged.\n\n"
            "Fetch the PR now (GitHub MCP pull_request_read method get, `gh pr "
            "view N -R O/R`, `gh api repos/O/R/pulls/N`, or hearthbot list_prs), "
            "then state what the reading says. If the forge cannot be reached, "
            "say the state is unverified. ai-config#4834."
        )
    return (
        "[hook: no-unfetched-pr-state-claim] This message says work is still to "
        f"do (\"{phrase.strip()}\"), and nothing since the last user turn read "
        "the forge or the remote. A memory note or handoff is a reading from "
        "the past; on 2026-10-29 one proposed drafting Homework 2-6 after it had "
        "merged.\n\n"
        "Check live state first (list or search the repo's PRs and issues, read "
        "the file on the default branch, or `git fetch` then `git log "
        "origin/main`), then restate. If the claim is not about forge work, "
        "send it again unchanged; this fires once per message. ai-config#4834."
    )


def _may_fire(text, path, turn):
    """Record this firing; False when this text already fired or the turn's cap is spent."""
    scope = hashlib.sha256(f"{path}\0{turn}".encode()).hexdigest()[:16]
    key = hashlib.sha256(text.encode()).hexdigest()[:16]
    ledger = os.path.join(tempfile.gettempdir(), f".claude-pr-state-claim-guard-{scope}")
    try:
        with open(ledger, encoding="utf-8") as fh:
            seen = fh.read().split()
    except Exception:
        seen = []
    if key in seen or len(seen) >= MAX_FIRES_PER_TURN:
        return False
    try:
        with open(ledger, "a", encoding="utf-8") as fh:
            fh.write(key + "\n")
    except Exception:
        pass
    return True


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    path = payload.get("transcript_path") or ""
    tool_name = payload.get("tool_name")
    # The recorded calls hold no reply text, so Stop still needs the transcript.
    evidence = evidence_path(payload) if tool_name is not None else None
    if not transcript_readable(path) and evidence is None:
        # No transcript, so no read this turn can be seen (ai-config#6755). At
        # Stop there is no message to judge either; at PreToolUse a claim
        # passes with a notice, rather than a refusal no read could lift.
        if tool_name is None or not READY_TOOL_RX.match(str(tool_name)):
            return 0
        inp = payload.get("tool_input")
        text = (inp.get("text") or inp.get("message")) if isinstance(inp, dict) else None
        if not isinstance(text, str) or not text.strip():
            return 0
        prose = QUOTED_RX.sub(" ", strip_code(text))
        relay_only = not REPLY_TOOL_RX.match(str(tool_name))
        hit = (find_merge_claim(prose, set(), relay=True) if relay_only
               else find_claim(prose, set(), False, False, set()))
        if hit and missing_transcript_context is not None:
            print(missing_transcript_context(
                "no-unfetched-pr-state-claim", "a live read of the PR or work it describes",
                "read the PR (gh api repos/O/R/pulls/N, or hearthbot list_prs) before stating its "
                "state or calling it ready, or say the state is unverified.", path))
        return 0

    relay_only = False
    if tool_name is not None:
        if not READY_TOOL_RX.match(str(tool_name)):
            return 0
        relay_only = not REPLY_TOOL_RX.match(str(tool_name))
        inp = payload.get("tool_input")
        text = (inp.get("text") or inp.get("message")) if isinstance(inp, dict) else None
        if not isinstance(text, str) or not text.strip():
            return 0
        path = evidence
        prs, pr_list, work, merge, _, turn = turn_reads(path)
    else:
        text = last_assistant_text(path)
        if not text:
            return 0
        prs, pr_list, work, merge, replied, turn = turn_reads(path)
        if replied:
            return 0

    prose = QUOTED_RX.sub(" ", strip_code(text))
    if relay_only:
        hit = find_merge_claim(prose, merge, relay=True)
    else:
        hit = find_claim(prose, prs, pr_list, work, merge)
    if not hit:
        return 0
    # A merge-readiness denial at PreToolUse is not capped: resending the same
    # "ready" must not get it through (ai-config#6157). A read, or saying the
    # state is unverified, is the way past. Stop keeps the cap, so a session
    # that cannot reach the forge is never wedged.
    uncapped = hit[0] == "mergeable" and tool_name is not None
    if not uncapped and not _may_fire(text, path, turn):
        return 0
    reason = reason_for(*hit)
    if tool_name is not None:
        out = {"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}
    else:
        out = {"decision": "block", "reason": reason}
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
