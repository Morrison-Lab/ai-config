#!/usr/bin/env python3
"""PreToolUse deny: a merge list needs a cross-PR conflict check in the same turn.

Ezra, 2026-12-02: before listing a PR as ready for merge, check its conflicts
with the PRs merging ahead of it. shared/workflow/surface-merge-order.md
records the rule (ai-config#6324); this is its gate (ai-config#6330).

no-unfetched-pr-state-claim.py already refuses a "ready" claim with no read of
that PR's own mergeability. That read compares the PR with main only. Two PRs
can each be clean against main and still conflict with each other, and only a
comparison of the PRs with one another shows it (batch-merge-and-resolve.md).

The miss is decidable from the transcript:

    the message calls two or more distinct PRs ready or waiting on a merge,
        lists them under a "Merge order" line or a ready/mwc lead ending in a
        colon, or ties them together ("in that order", "both ready")
    AND no tool call since the last user turn compared PRs with each other:
        a `python3 scripts/pr-overlap.py` run whose -R flags name each repo
        the message names (the script requires -R), or a
        `git merge-tree --write-tree` of two heads

DENIES an mcp__hearthbot__ reply, post_message, update_message, edit_message,
message_coordinator or message_thread in that case. One PR alone is not a
list. A ref after "closes", "fixes", "see" and the like is a mention, not a
listed PR, and in a list item only the first ref is the listed PR. Saying the
cross-PR conflicts are unverified passes, as does a sentence calling the state
unverified, as in the sibling hook. Text in code spans, fences, quotes and
blockquotes is a quotation, not a claim. A call whose result is an error does
not count, except a pr-overlap.py --strict run that exited on collisions.

Limits, by design or not yet covered:
- Reading or mentioning pr-overlap.py does not count, and nor does a
  merge-tree run that names no two heads; a merge-tree run is not tied to
  the listed PRs, so the adversarial-reviewer section re-merges the pairs.
- A comparison a subagent ran is not in this transcript. Say the conflicts
  are unverified, or run the comparison here.
- Only the hearthbot tools are gated. A merge order posted in a PR body or
  comment is not.
- A list phrased in none of the shapes above passes; the audit catches it.

ALLOW_MERGE_LIST_WITHOUT_CONFLICT_CHECK=1 overrides. Fails open on parse
trouble or when the sibling module cannot load.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
_LIB = os.path.join(os.path.dirname(HERE), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

OVERRIDE = "ALLOW_MERGE_LIST_WITHOUT_CONFLICT_CHECK"
TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message"
    r"|message_coordinator|message_thread)$"
)
# A line that opens a merge list: a "Merge order" heading or lead-in, or a
# line about merging or readiness that ends in a colon before its list.
LIST_LEAD_RX = re.compile(
    r"^[ \t]*(?:#{1,6}[ \t]*)?\W*[ \t]*merge[ -](?:order|list|sequence)\b"
    r"|\b(?:ready|mwc|merge word|to merge|for merge|mergeable)\b[^\n]*:[ \t]*$",
    re.I | re.M,
)
LIST_ITEM_RX = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+\S")
# Wording that ties several PRs named anywhere in the message to merging.
GROUP_RX = re.compile(
    r"\bin (?:that|this) order\b|\bboth (?:are )?(?:ready|clean|mergeable)\b"
    r"|\bawait(?:s|ing)? (?:your|his|ezra's) merge word\b|\bcan (?:both )?merge now\b",
    re.I,
)
# A ref after one of these words is mentioned, not listed: "closes #3490".
SIDE_REF_RX = re.compile(
    r"\b(?:closes|closed|fixes|fixed|resolves|resolved|see|per|as|filed|from)\s+"
    r"(?:\[[^\]]*\]\([^)]*\)|(?:[\w.-]+/)?[\w.-]*#\d+|https://\S+)",
    re.I,
)
# Saying the comparison was not made passes, as in the sibling hook.
CONFLICTS_UNVERIFIED_RX = re.compile(
    r"\bconflicts?\b[^.\n]{0,40}\b(?:unverified|not (?:yet )?(?:checked|verified|compared))\b"
    r"|\bunverified\b[^.\n]{0,40}\bconflicts?\b",
    re.I,
)
# A pr-overlap.py run, not a read or a mention of the file.
OVERLAP_RX = re.compile(r"\bpython3?\s+(?:\S*/)?pr-overlap\.py\b([^|;&\n]*)")
# A pairwise comparison: merge-tree --write-tree with two operands.
MERGE_TREE_RX = re.compile(
    r"\bgit\b[^|;&\n]*\bmerge-tree\s+(?:--\S+\s+)*--write-tree\s+(?:--\S+\s+)*[^\s-]\S*\s+[^\s-]\S*"
)
REPO_FLAG_RX = re.compile(r"(?:-R|--repo)[ =]['\"]?[\w.-]+/([\w.-]+)")
MESSAGE = os.path.join(HERE, "messages", "no-merge-list-without-conflict-check.md")
FALLBACK = (
    "[hook: no-merge-list-without-conflict-check] This message lists {prs} for "
    "merge, and nothing this turn compared them with each other. Run "
    "`python3 scripts/pr-overlap.py -R <owner>/<repo>` or a pairwise "
    "`git merge-tree --write-tree` of their heads first. ai-config#6330."
)


def _sibling():
    from sibling import load_sibling
    return load_sibling(__file__, "no-unfetched-pr-state-claim.py",
                        "no_unfetched_pr_state_claim", required=True)


def _list_block(prose, start):
    """The lead line holding `start`, plus the list items that follow it."""
    lines = prose[start:].split("\n")
    head = prose[prose.rfind("\n", 0, start) + 1:start] + lines[0]
    items = []
    for line in lines[1:]:
        if LIST_ITEM_RX.match(line):
            items.append(line)
        elif line.strip() or items:
            break
    return head, items


def listed_prs(text, sib):
    """{(repo or None, number)} the message lists for merge."""
    prose = sib.QUOTED_RX.sub(" ", sib.strip_code(text))
    if CONFLICTS_UNVERIFIED_RX.search(prose):
        return set()
    prose = SIDE_REF_RX.sub(" ", prose)
    # A link's URL names its PR; the label would add a second ref to the same one.
    prose = re.sub(r"\[[^\]]*\]\((https://[^)\s]*)\)", r" \1 ", prose)
    refs = set()
    hits = list(sib.MERGE_READY_RX.finditer(prose)) + list(sib.READY_CONTEXT_RX.finditer(prose))
    for m in hits:
        if sib._negated(prose, m.start()):
            continue
        sentence = sib.sentence_around(prose, m.start(), m.end())
        if sib.UNVERIFIED_RX.search(sentence):
            continue
        refs |= sib.claim_refs(sentence)
    for m in LIST_LEAD_RX.finditer(prose):
        head, items = _list_block(prose, m.start())
        refs |= sib.claim_refs(head)
        for item in items:
            # An item names one PR; later refs on its line are notes about it.
            first = sib.REF_RX.search(item)
            if first:
                refs |= sib.claim_refs(item[first.start():first.end()])
    if GROUP_RX.search(prose):
        refs |= sib.claim_refs(prose)
    return refs


def _distinct(refs):
    """Collapse a bare #N into the repo-qualified ref with the same number."""
    named = {n for r, n in refs if r}
    return {(r, n) for r, n in refs if r or n not in named}


def turn_checks(path, sib):
    """(repos an overlap run covered, any_repo) since the last user turn."""
    calls, errored = {}, {}
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                try:
                    m = json.loads(line)
                except Exception:
                    continue
                if not isinstance(m, dict):
                    continue
                if sib._is_user_turn(m):
                    calls, errored = {}, {}
                for b in sib._blocks(m):
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                        cmd = inp.get("command")
                        if isinstance(cmd, str):
                            calls[b.get("id")] = cmd
                    elif b.get("type") == "tool_result" and b.get("is_error"):
                        errored[b.get("tool_use_id")] = _result_text(b.get("content"))
    except Exception:
        pass
    repos, any_repo = set(), False
    for cid, cmd in calls.items():
        if cid in errored and not _strict_found_collisions(cmd, errored[cid]):
            continue
        if MERGE_TREE_RX.search(cmd):
            any_repo = True
        for run in OVERLAP_RX.finditer(cmd):
            # pr-overlap.py requires -R and takes it more than once.
            repos.update(f.lower() for f in REPO_FLAG_RX.findall(run.group(1)))
    return repos, any_repo


def _result_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def _strict_found_collisions(cmd, result):
    """pr-overlap.py --strict exits 1 when it finds collisions: that run did
    compare the PRs. A usage error or a traceback did not."""
    return ("--strict" in cmd and OVERLAP_RX.search(cmd) is not None
            and not re.search(r"usage:|Traceback|error:", result))


def unchecked(refs, repos, any_repo):
    """The listed PRs whose repo no comparison covered."""
    if any_repo:
        return set()
    if not repos:
        return refs
    return {(r, n) for r, n in refs if r and r not in repos}


def reason_for(missing):
    prs = ", ".join(f"{r or ''}#{n}" for r, n in sorted(missing, key=lambda x: (x[0] or "", int(x[1]))))
    try:
        with open(MESSAGE, encoding="utf-8") as fh:
            template = fh.read().strip()
    except Exception:
        template = FALLBACK
    return template.replace("{prs}", prs)


def denial(payload):
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    if not TOOL_RX.match(str(payload.get("tool_name") or "")):
        return None
    inp = payload.get("tool_input")
    text = inp.get("text") if isinstance(inp, dict) else None
    if not isinstance(text, str) or not text.strip():
        return None
    sib = _sibling()
    refs = _distinct(listed_prs(text, sib))
    # A list is two or more PRs; _distinct already folded a bare #N into the
    # repo-qualified ref with its number, so lds#12 and mlg#12 count as two.
    if len(refs) < 2:
        return None
    repos, any_repo = turn_checks(payload.get("transcript_path") or "", sib)
    missing = unchecked(refs, repos, any_repo)
    return reason_for(missing) if missing else None


def main():
    try:
        payload = json.load(sys.stdin)
        reason = denial(payload)
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
