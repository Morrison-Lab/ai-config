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

    the message calls two or more distinct PRs ready, waiting on a merge, or
        lists them under a merge order or merge list
    AND no tool call since the last user turn compared PRs with each other:
        a `scripts/pr-overlap.py` run (its -R repo naming each repo the
        message names, or no -R), or a `git merge-tree` run

DENIES an mcp__hearthbot__ reply, post_message, update_message, edit_message,
message_coordinator or message_thread in that case. One PR alone is not a
list, and a sentence that calls the state unverified passes, as in the
sibling hook. Text in code spans, fences, quotes and blockquotes is a
quotation, not a claim. A call whose result is an error does not count.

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
LIST_RX = re.compile(r"\bmerge[ -](order|list|queue|sequence)\b", re.I)
OVERLAP_RX = re.compile(r"\bpr-overlap\.py\b([^|;&\n]*)")
MERGE_TREE_RX = re.compile(r"\bgit\b[^|;&\n]*\bmerge-tree\b")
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


def listed_prs(text, sib):
    """{(repo or None, number)} the message lists for merge."""
    prose = sib.QUOTED_RX.sub(" ", sib.strip_code(text))
    refs = set()
    hits = list(sib.MERGE_READY_RX.finditer(prose)) + list(sib.READY_CONTEXT_RX.finditer(prose))
    for m in hits:
        if sib._negated(prose, m.start()):
            continue
        sentence = sib.sentence_around(prose, m.start(), m.end())
        if sib.UNVERIFIED_RX.search(sentence):
            continue
        refs |= sib.claim_refs(sentence)
    if LIST_RX.search(prose):
        refs |= sib.claim_refs(prose)
    return refs


def _distinct(refs):
    """Collapse a bare #N into the repo-qualified ref with the same number."""
    named = {n for r, n in refs if r}
    return {(r, n) for r, n in refs if r or n not in named}


def turn_checks(path, sib):
    """(repos an overlap run covered, any_repo) since the last user turn."""
    calls, errored = {}, set()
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
                    calls, errored = {}, set()
                for b in sib._blocks(m):
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                        cmd = inp.get("command")
                        if isinstance(cmd, str):
                            calls[b.get("id")] = cmd
                    elif b.get("type") == "tool_result" and b.get("is_error"):
                        errored.add(b.get("tool_use_id"))
    except Exception:
        pass
    repos, any_repo = set(), False
    for cid, cmd in calls.items():
        if cid in errored:
            continue
        if MERGE_TREE_RX.search(cmd):
            any_repo = True
        for run in OVERLAP_RX.finditer(cmd):
            flag = REPO_FLAG_RX.search(run.group(1))
            if flag:
                repos.add(flag.group(1).lower())
            else:
                any_repo = True
    return repos, any_repo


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
    # A list is two or more PR numbers; a link whose URL names the repo
    # differently from its text is still one PR.
    if len({n for _, n in refs}) < 2:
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
