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
        colon, or ties them together ("in that order", "both ready"), or says
        their order is free ("disjoint", "in any order", "do not conflict")
    AND no tool call since the last user turn compared PRs with each other:
        a `scripts/pr-overlap.py` run, through python or by path, whose -R
        flags name each repo the message names (the script requires -R; a
        bare #N needs a run over exactly one repo), or a
        `git merge-tree --write-tree` of two heads

DENIES an mcp__hearthbot__ reply, post_message, update_message, edit_message,
message_coordinator or message_thread in that case. One PR alone is not a
list, and nor is one PR in each of several repositories: two PRs of different
repositories cannot conflict (ai-config#6649). A ref after "closes", "fixes", "see", "stacked on" and the like is a
mention, not a listed PR, and in a list item (a bullet, a number or a table
row) only the first ref is the listed PR. Saying the cross-PR conflicts are
unverified passes for the sentence, list or group it is said of, as does a
sentence calling the state unverified, as in the sibling hook. Text in code
spans, fences, quotes and blockquotes is a quotation, not a claim. A call
whose result is an error does not count, except exit 1 from
pr-overlap.py --strict or git merge-tree --write-tree, which is how each
reports the conflicts it found.

Limits, by design or not yet covered:
- Reading or mentioning pr-overlap.py does not count, and nor does a
  merge-tree run that names no two heads; a merge-tree run is not tied to
  the listed PRs, so the adversarial-reviewer section re-merges the pairs.
- A comparison a subagent ran is not in this transcript. Say the conflicts
  are unverified, or run the comparison here.
- Only the hearthbot tools are gated. A merge order posted in a PR body or
  comment is not.
- A list phrased in none of the shapes above passes; the audit catches it.
- FREE_ORDER_RX and NO_CONFLICT_RX are a fixed list of phrases, not a reading
  of English. Another wording for a free order passes, and so does one whose
  clause names tests, which also run in any order. Add a phrase only after a
  real post used it.

In a claude.ai project thread, which keeps no transcript on disk, when
`transcript_path` names no readable file (transcript_meta.transcript_readable;
elsewhere a missing transcript is still judged strictly), the hook reads the
calls that record-project-calls.py wrote down (ai-config#6772). With no such
record either, a list passes with a notice naming the check the hook could not
see (ai-config#6755).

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
LIST_ITEM_RX = re.compile(r"^[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+\S|\|)")
# Wording that ties several PRs named anywhere in the message to merging.
GROUP_RX = re.compile(
    r"\bin (?:that|this) order\b|\bboth (?:are )?(?:ready|clean|mergeable)\b"
    r"|\bawait(?:s|ing)? (?:your|his|ezra's) merge word\b|\bcan (?:both )?merge now\b",
    re.I,
)
# A claim that the order is free, or that the PRs share nothing (ai-config#1533).
# "Disjoint" counts unless it describes a noun other than files or PRs, since
# course text also has disjoint events, or is said of `main`, and "in any order" counts after a word
# for merging in the same sentence.
FREE_ORDER_RX = re.compile(
    r"\b(?:merge[ds]?|land(?:s|ed)?|go(?:es)?)\b(?:(?![.!?]\s)[^\n]){0,400}?\bin (?:any|either) order\b"
    r"|\b(?:any|either) order (?:is|works|will)\b"
    r"|\bno (?:merge[- ]order|ordering) constraints?\b"
    r"|\border (?:does not|doesn't) matter\b"
    r"|\bdisjoint\b(?!\s+(?!(?:files?|PRs?|pull|changes|so|and|in|at|from (?:each |one an)other)\b)\w)"
    r"|\btouch (?:different|separate) files\b",
    re.I | re.M,
)
# The same claim as "do not conflict". "Do not conflict with `main`" compares
# each PR with main, so a "with" counts only when a PR ref or "each other"
# follows it closely in the same sentence.
NO_CONFLICT_RX = re.compile(
    r"\b(?:do not|don't|does not|doesn't|cannot|can't) conflict\b"
    r"(?!\s+with\b(?!(?:(?![.!?]\s)[^\n]){0,80}?"
    r"(?:\beach other|\bone another|\bthe other\b|#\d|/pull/\d)))",
    re.I,
)
# Words earlier in the same clause that deny the claim, ask about it, or make it
# about tests.
NOT_CLAIMED_RX = re.compile(
    r"\b(?:not|never|cannot|hardly|whether|if|until|check|checking|verify|tests?)\b|n't\b", re.I
)
# A ref after one of these words is mentioned, not listed: "closes #3490".
SIDE_REF_RX = re.compile(
    r"\b(?:closes|closed|fixes|fixed|resolves|resolved|see|per|(?<!well )as|filed|from"
    r"|stacked on|on top of|based on)\s+"
    r"(?:\[[^\]]*\]\([^)]*\)|(?:[\w.-]+/)?[\w.-]*#\d+|https://\S+)",
    re.I,
)
# Saying the comparison was not made passes, as in the sibling hook.
CONFLICTS_UNVERIFIED_RX = re.compile(
    r"\bconflicts?\b[^.\n]{0,40}\b(?:unverified|not (?:yet )?(?:checked|verified|compared))\b"
    r"|\bunverified\b[^.\n]{0,40}\bconflicts?\b",
    re.I,
)
# A pr-overlap.py run, not a read or a mention of the file: through python
# (with any flags, such as -I), or executed by path at the start of a command.
OVERLAP_RX = re.compile(
    r"(?:\bpython(?:3(?:\.\d+)?)?(?:\s+-\w+)*\s+(?:\S*/)?"
    r"|(?:^|[;&|(]\s*)\S*/)pr-overlap\.py\b([^|;&\n]*)",
    re.M,
)
# Claude Code starts a failed Bash result with its exit status.
EXIT_RX = re.compile(r"^\s*Exit code (\d+)")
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


try:
    from call_ledger import evidence_path
    from transcript_meta import missing_transcript_context
except Exception as _exc:  # broken install: judge as before
    print(f"no-merge-list-without-conflict-check: cannot load scripts/lib ({_exc})",
          file=sys.stderr)
    missing_transcript_context = None

    def evidence_path(payload):  # noqa: D103 -- assume readable, as before ai-config#6755
        return payload.get("transcript_path") or ""


class BlindNotice:
    """denial()'s answer when no transcript is readable: let the call through with a notice."""

    def __init__(self, path):
        self.path = path


def _sibling():
    from sibling import load_sibling
    return load_sibling(__file__, "no-unfetched-pr-state-claim.py",
                        "no_unfetched_pr_state_claim", required=True)


def _list_block(prose, start):
    """The lead line holding `start`, plus the list items that follow it.

    Blank lines between items (a loose list) and a second lead line before
    the first item ("### MERGE ORDER" then "In order:") stay in the block."""
    lines = prose[start:].split("\n")
    head = prose[prose.rfind("\n", 0, start) + 1:start] + lines[0]
    items = []
    for line in lines[1:]:
        if LIST_ITEM_RX.match(line):
            items.append(line)
        elif not line.strip():
            continue
        elif not items and line.rstrip().endswith(":"):
            head += "\n" + line
        else:
            break
    return head, items


def _window(prose, start, end):
    """The sentence around a match plus the two sentences before it, so that
    "Both await your merge word" reaches the PRs named just before it, while
    a PR named after it ("Earlier today #12 merged") stays out. A dot inside a
    URL ends no sentence."""
    sentences = [m.span() for m in re.finditer(r"[^\n]+?(?:[.!?]+(?=\s|$)|\n|$)", prose)]
    idx = next((i for i, (a, b) in enumerate(sentences) if a <= start < b), None)
    if idx is None:
        return prose[start:end]
    first = sentences[max(idx - 2, 0)][0]
    return prose[first:sentences[idx][1]]


def listed_prs(text, sib):
    """{(repo or None, number)} the message lists for merge."""
    prose = sib.QUOTED_RX.sub(" ", sib.strip_code(text))
    prose = SIDE_REF_RX.sub(" ", prose).replace("\u2019", "'")
    # A link's URL names its PR; the label would add a second ref to the same one.
    prose = re.sub(r"\[[^\]]*\]\((https://[^)\s]*)\)", r" \1 ", prose)
    refs = set()
    hits = list(sib.MERGE_READY_RX.finditer(prose)) + list(sib.READY_CONTEXT_RX.finditer(prose))
    for m in hits:
        if sib._negated(prose, m.start()):
            continue
        sentence = sib.sentence_around(prose, m.start(), m.end())
        if sib.UNVERIFIED_RX.search(sentence) or CONFLICTS_UNVERIFIED_RX.search(sentence):
            continue
        refs |= sib.claim_refs(sentence)
    for m in LIST_LEAD_RX.finditer(prose):
        head, items = _list_block(prose, m.start())
        if not _says_unverified(prose, m, head, items):
            refs |= sib.claim_refs(head) | _item_refs(items, sib)
    free = [m for rx in (FREE_ORDER_RX, NO_CONFLICT_RX) for m in rx.finditer(prose)
            if _claims_free_order(prose, m)]
    for m in free:  # "Merge these in any order", then the list
        head, items = _list_block(prose, m.start())
        if not _says_unverified(prose, m, head, items):
            refs |= _item_refs(items, sib)
    for m in [*GROUP_RX.finditer(prose), *free]:
        if sib._negated(prose, m.start()):
            continue
        window = _window(prose, m.start(), m.end())
        head, items = _list_block(prose, m.start())
        if not (CONFLICTS_UNVERIFIED_RX.search(window)
                or _says_unverified(prose, m, head, items)):
            refs |= sib.claim_refs(window)
    return refs


def _claims_free_order(prose, match):
    """Whether the sentence is no question, and the clause up to `match` neither
    denies the claim nor asks about it. A dot inside a URL ends no clause."""
    clause = re.split(r"[.!?,;:](?=\s)|\n", prose[:match.start()])[-1]
    asks = re.match(r"[^\n.!?]*\?(?=\s|$)", prose[match.end():])
    return not asks and not NOT_CLAIMED_RX.search(clause)


def _item_refs(items, sib):
    """The PR each list item names; later refs on its line are notes about it."""
    firsts = [m for m in map(sib.REF_RX.search, items) if m]
    return set().union(*(sib.claim_refs(m.group()) for m in firsts))


def _says_unverified(prose, match, head, items):
    """Whether the list block, or the paragraph right after it, says the cross-PR
    conflicts are unverified. That covers this list only, not another one."""
    start = prose.find(items[-1], match.start()) if items else match.end()
    end = prose.find("\n", start) if "\n" in prose[start:] else len(prose)
    after = prose[end:].lstrip("\n").split("\n\n", 1)[0]
    if re.search(r"#\d|/pull/\d", after):
        after = ""  # a paragraph that names PRs speaks of those PRs
    return bool(CONFLICTS_UNVERIFIED_RX.search("\n".join([head, *items, after])))


def _distinct(refs):
    """Collapse a bare #N into the repo-qualified ref with the same number."""
    named = {n for r, n in refs if r}
    return {(r, n) for r, n in refs if r or n not in named}


def _comparable(refs):
    """The refs that share a repo with another ref; every ref when one names no repo."""
    repos = [r for r, _ in refs]
    if None in repos:
        return refs
    return {(r, n) for r, n in refs if repos.count(r) > 1}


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
        if cid in errored and not _found_conflicts(cmd, errored[cid]):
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


def _found_conflicts(cmd, result):
    """An errored call that still compared the PRs: exit 1 is how both
    `pr-overlap.py --strict` (collisions) and `git merge-tree --write-tree`
    (a conflicted merge) report what they found. Any other exit code, such as
    pr-overlap.py's 2 for a repo it could not examine, compared nothing."""
    m = EXIT_RX.search(result)
    if not m or m.group(1) != "1":
        return False
    strict_overlap = "--strict" in cmd and OVERLAP_RX.search(cmd) is not None
    return strict_overlap or MERGE_TREE_RX.search(cmd) is not None


def unchecked(refs, repos, any_repo):
    """The listed PRs whose repo no comparison covered."""
    if any_repo:
        return set()
    if not repos:
        return refs
    # A bare #N names no repo, so only a run over exactly one repo can cover it.
    bare_covered = len(repos) == 1
    return {(r, n) for r, n in refs if (r and r not in repos) or (not r and not bare_covered)}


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
    refs = _comparable(_distinct(listed_prs(text, sib)))
    # A list is two or more PRs; _distinct already folded a bare #N into the
    # repo-qualified ref with its number, so lds#12 and mlg#12 count as two.
    if len(refs) < 2:
        return None
    path = evidence_path(payload)
    if path is None:
        # No transcript, no evidence either way (ai-config#6755): say so and let it through.
        return BlindNotice(payload.get("transcript_path") or "")
    repos, any_repo = turn_checks(path, sib)
    missing = unchecked(refs, repos, any_repo)
    return reason_for(missing) if missing else None


def main():
    try:
        payload = json.load(sys.stdin)
        reason = denial(payload)
    except Exception:
        return 0
    if isinstance(reason, BlindNotice):
        print(missing_transcript_context(
            "no-merge-list-without-conflict-check",
            "a cross-PR conflict check (scripts/pr-overlap.py or git merge-tree --write-tree)",
            "compare the listed PRs with each other before listing them for merge, "
            "or say their cross-PR conflicts are unverified.", reason.path))
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
