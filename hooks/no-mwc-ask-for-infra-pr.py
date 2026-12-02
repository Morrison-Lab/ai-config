#!/usr/bin/env python3
"""PreToolUse: do not tell the user an infrastructure PR waits on his `mwc`.

ai-config#5097. Ezra, 2026-11-07, about Morrison-Lab/lds#2009 (a workflow-only PR):
"lds 2009 is infra and shouldn't need my word. why didn't you realize that"

strict-merge-policy.md already gives a fully clean infrastructure PR a standing
merge grant, yet agents kept reporting such PRs as waiting on a merge word,
because nothing made them classify the diff first.

Denies a user-visible reply tool call (post_message, reply, update_message,
edit_message) whose text mentions `mwc`, or asks for a typed merge line such as
`merge gha 2152 d6004d3` (ai-config#6021), and names a PR that is provably
infrastructure: every PR in gha, macros or ai-config, or any Morrison-Lab PR
whose changed paths all match no-unauthorized-merge.py's INFRA_PATH_PATTERNS
(the single source of truth for "infra path"). A message that says the PR merges
under the infra grant is allowed. Fails open on any parse or lookup trouble.

A PR whose merge the auto-mode classifier refused in this session, with no
release since, is exempt (ai-config#6263). A standing grant does not clear a
classifier denial, and block-redo-denied-write-via-other-tool.py then refuses
the retry until the user names the PR, so the ask this hook would otherwise
deny is the only way forward. Denials are read through that hook's
`live_merge_denials`, so both hooks agree on what is live.
"""
import json
import os
import re
import sys
import time

REPLY_TOOL = re.compile(
    r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message|"
    r"request_decision|message_coordinator)$")
CARD_TOOL = re.compile(r"request_decision$")
MWC = re.compile(r"\bmwc\b", re.I)
GRANT_STATED = re.compile(
    r"infra(?:structure)?[- ](?:pr )?grant|standing (?:infra|mwc|merge)|\bno mwc\b|"
    r"without (?:an? )?(?:fresh )?mwc|merg(?:e|es|ed|ing) under",
    re.I,
)
OWNER = "morrison-lab"
INFRA_REPOS = frozenset({"gha", "macros", "ai-config"})
URL_REF = re.compile(r"github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)", re.I)
FULL_REF = re.compile(r"(?<![\w/.-])([\w.-]+)/([\w.-]+)#(\d+)\b")
SHORT_REF = re.compile(r"(?<![\w/.#-])([A-Za-z][\w.-]*)#(\d+)\b")
# A typed merge line, "merge gha 2152 d6004d3, ai-config 6008", names PRs as
# "<repo> <N>" and never says mwc, so it gets its own trigger (ai-config#6021).
MERGE_ITEM = r"(?:[\w.-]+/)?[A-Za-z][\w.-]*(?:\s+#?|\s*#)\d+(?:\s+[0-9a-f]{7,40})?"
MERGE_LINE = re.compile(rf"\bmerge\s+({MERGE_ITEM}(?:\s*(?:,\s*(?:and\b)?|\band\b)\s*{MERGE_ITEM})*)", re.I)
MERGE_REF = re.compile(r"(?:([\w.-]+)/)?([A-Za-z][\w.-]*)(?:\s+#?|\s*#)(\d+)")
# A merge ask that says neither `mwc` nor a typed merge line (ai-config#6054):
# "Merge the six caller PRs?" on a decision card, "lds#3058 needs your go-ahead
# to merge". A decision card that names a merge is an ask by construction.
MERGE_WORD = re.compile(r"\bmerg(?:e|es|ed|ing)\b", re.I)
MERGE_ASK = re.compile(
    r"\b(?:shall|should|can|may)\s+I\s+merge\b|\bwant\s+me\s+to\s+merge\b"
    r"|\b(?:ok|okay)\s+to\s+merge\b|\bmerge\s+(?:it|them|these|those|all)\s*\?"
    r"|\byour\s+(?:merge\s+)?(?:word|go[- ]ahead|ok|okay|approval|permission|sign[- ]off)\b[^.?!\n]{0,40}\bmerg"
    r"|\bmerg\w*[^.?!\n]{0,40}\b(?:needs?|awaits?|awaiting|waits?\s+(?:on|for))\s+(?:your|you|ezra|the\s+user)\b"
    r"|\b(?:needs?|awaits?|awaiting|waits?\s+(?:on|for))\s+(?:your|you|ezra|the\s+user)\b[^.?!\n]{0,40}\bmerg",
    re.I)
# Words that call the PRs infrastructure, so no lookup is needed to know.
INFRA_WORD = re.compile(
    r"\binfra(?:structure)?\b|\b(?:caller|workflow|ci|tooling|hook|config(?:uration)?)\s+(?:pr|prs|pull\s+requests?)\b"
    r"|\.github/",
    re.I)
NOT_A_REPO = frozenset({"pr", "prs", "main", "master", "the", "it", "this", "that", "all", "and"})

REASON = (
    "[hook: no-mwc-ask-for-infra-pr] This message asks for a merge word (an `mwc` grant, a "
    "typed merge line, or a merge question or card) and names {ref}, which is an "
    "infrastructure PR ({why}). Infra PRs carry a standing merge grant once fully clean "
    "(strict-merge-policy.md; Ezra, 2026-11-07 about lds#2009: \"it's infra and shouldn't need "
    "my word\"; 2026-11-21: \"infra has permanent mwc in all repos\"). Do not ask for or wait on his word. Merge it yourself once "
    "the fully-clean checker exits 0, in a project thread too: a project may have no runner "
    "thread, and Ezra's rule is that the thread that finishes an infra PR merges it "
    "(2026-11-20: \"always handle infra PRs yourself\"; ai-config#6231). Say it merges under "
    "the infra grant, and drop it from the mwc list. ai-config#5097, #5111."
)


# One shared budget for every live lookup, well under the 10s hooks.json timeout.
TOTAL_BUDGET_S = 7.0
MAX_REFS = 8
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n")


_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from sibling import load_sibling
except ImportError as _exc:
    print(f"no-mwc-ask-for-infra-pr: cannot load scripts/lib/sibling.py "
          f"({_exc}); its sibling hook will not load", file=sys.stderr)
    load_sibling = None


_MERGE_HOOK = None


def load_merge_hook():
    """Import `no-unauthorized-merge.py` once (scripts/lib/sibling.py); raises if it cannot load."""
    global _MERGE_HOOK
    if _MERGE_HOOK is None:
        if load_sibling is None:
            raise ImportError("scripts/lib/sibling.py is not importable")
        _MERGE_HOOK = load_sibling(__file__, "no-unauthorized-merge.py",
                                   "no_unauthorized_merge", required=True)
    return _MERGE_HOOK


_REDO_HOOK = None


def denied_merges(path):
    """{(repo or None, number)} with a live classifier merge denial in *path*."""
    global _REDO_HOOK
    if not path or load_sibling is None:
        return set()
    if _REDO_HOOK is None:
        _REDO_HOOK = load_sibling(__file__, "block-redo-denied-write-via-other-tool.py",
                                  "_sib_redo")
    if _REDO_HOOK is None:
        return set()
    return _REDO_HOOK.live_merge_denials(path)


def is_denied(owner, repo, number, denied):
    """True when (owner/repo, number) matches a live denial.

    A denial with no repository (`gh pr merge N` with no -R) matches nothing
    here, since every reference this hook reads names a repository.
    """
    full = f"{owner}/{repo}"
    return any(n == number and r == full for r, n in denied)


def refs(sentence):
    """Return (position, (owner, repo, number)) for each PR reference, in order."""
    found = {}
    for m in URL_REF.finditer(sentence):
        found.setdefault(m.start(), (m.group(1).lower(), m.group(2).lower(), int(m.group(3))))
    for m in FULL_REF.finditer(sentence):
        found.setdefault(m.start(), (m.group(1).lower(), m.group(2).lower(), int(m.group(3))))
    for m in SHORT_REF.finditer(sentence):
        found.setdefault(m.start(), (OWNER, m.group(1).lower(), int(m.group(2))))
    for line in MERGE_LINE.finditer(sentence):
        for m in MERGE_REF.finditer(line.group(1)):
            if m.group(2).lower() in NOT_A_REPO:
                continue
            found.setdefault(line.start(1) + m.start(), (
                (m.group(1) or OWNER).lower(), m.group(2).lower(), int(m.group(3))))
    return sorted(found.items())


LIST_GAP = re.compile(r"[\s,]*(?:and|or|&)?[\s,]*", re.I)
REF_TOKEN = re.compile(r"^[^\s,;]+")


def _same_list(sentence, left, right):
    """True when only list connectors (commas, and, or, &) separate two references."""
    gap = sentence[left:right]
    return bool(LIST_GAP.fullmatch(REF_TOKEN.sub("", gap, count=1)))


def exempt_refs(sentence, found):
    """Positions of the refs a grant statement in this sentence is about.

    Each grant phrase belongs to the nearest PR reference and to the references
    listed with it ("a#1 and b#2 merge under the grant"), not to another one
    named across other words in the same sentence.
    """
    exempt = set()
    if not found:
        return exempt
    positions = [item[0] for item in found]
    for g in GRANT_STATED.finditer(sentence):
        i = min(range(len(positions)), key=lambda k: abs(positions[k] - g.start()))
        exempt.add(positions[i])
        j = i
        while j > 0 and _same_list(sentence, positions[j - 1], positions[j]):
            j -= 1
            exempt.add(positions[j])
        j = i
        while j + 1 < len(positions) and _same_list(sentence, positions[j], positions[j + 1]):
            j += 1
            exempt.add(positions[j])
    return exempt


def classify(owner, repo, number, deadline):
    """Return a reason string when the PR is provably infra, else None."""
    if (owner, repo) == ("d-morrison", "macros"):
        return "every PR in d-morrison/macros is infrastructure"
    if owner != OWNER:
        return None
    if repo in INFRA_REPOS:
        return f"every PR in Morrison-Lab/{repo} is infrastructure"
    if os.environ.get("NO_MWC_INFRA_HOOK_DISABLE_FETCH"):
        return None
    remaining = deadline - time.monotonic()
    if remaining < 1.0:
        return None
    mod = load_merge_hook()
    mod.INFRA_FETCH_BUDGET_S = remaining
    res = mod.fetch_pr_changed_paths(f"{owner}/{repo}", number)
    if not res:
        return None
    paths = res[0] if isinstance(res, tuple) else res
    if paths and all(mod.is_infra_path(p) for p in paths):
        return f"all {len(paths)} changed paths are CI, tooling or agent configuration"
    return None


def user_text(tool_input):
    """The user-visible text of a message, or of a decision card's question and options."""
    if not isinstance(tool_input, dict):
        return ""
    parts = [tool_input.get("text"), tool_input.get("question")]
    for opt in tool_input.get("options") or []:
        if isinstance(opt, dict):
            parts += [opt.get("label"), opt.get("consequence")]
    return "\n".join(p for p in parts if isinstance(p, str))


def first_infra_ref(found, exempt, deadline):
    """(ref, why) for the first provably infra PR among `found`, else None."""
    for checked, (position, (owner, repo, number)) in enumerate(found, 1):
        if position in exempt or checked > MAX_REFS:
            continue
        why = classify(owner, repo, number, deadline)
        if why:
            return f"{repo}#{number}", why
    return None


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            return 0
        if not REPLY_TOOL.search(str(payload.get("tool_name") or "")):
            return 0
        tool_input = payload.get("tool_input")
        text = user_text(tool_input)
        is_card = bool(CARD_TOOL.search(payload["tool_name"]))
        if not text:
            return 0
        path = str(payload.get("transcript_path") or "")
        cache = []

        def denied_positions(found):
            """Positions in `found` whose PR has a live classifier merge denial."""
            if not found:
                return set()
            if not cache:
                cache.append(denied_merges(path))
            return {pos for pos, (o, r, n) in found if is_denied(o, r, n, cache[0])}

        def all_denied(found):
            return bool(found) and denied_positions(found) == {pos for pos, _ in found}

        if is_card and MERGE_WORD.search(text):
            # A merge question on a card is the ask; judge the whole card.
            found = refs(text)
            if all_denied(found):
                return 0  # the ask the classifier-denial guard requires (ai-config#6263)
            if INFRA_WORD.search(text) and not GRANT_STATED.search(text):
                deny(REASON.format(ref="these PRs", why="the card calls them infrastructure"))
                return 0
            why_ref = first_infra_ref(found, denied_positions(found),
                                      time.monotonic() + TOTAL_BUDGET_S)
            if why_ref:
                deny(REASON.format(ref=why_ref[0], why=why_ref[1]))
            return 0
        for sentence in SENTENCE_SPLIT.split(text):
            if MERGE_ASK.search(sentence) and INFRA_WORD.search(sentence) and not GRANT_STATED.search(sentence):
                if all_denied(refs(sentence)):
                    continue
                deny(REASON.format(ref="the PRs it names", why="the message calls them infrastructure"))
                return 0
        if not (MWC.search(text) or MERGE_LINE.search(text) or MERGE_ASK.search(text)):
            return 0
        deadline = time.monotonic() + TOTAL_BUDGET_S
        checked = 0
        # A grant statement exempts only the PR reference nearest to it.
        said_mwc = bool(MWC.search(text))
        for sentence in SENTENCE_SPLIT.split(text):
            found = refs(sentence)
            if not said_mwc and MERGE_ASK.search(sentence):
                pass  # every PR a merge ask names is asked about
            elif not said_mwc:
                # Only the PRs a merge line names are asked about.
                spans = [line.span(1) for line in MERGE_LINE.finditer(sentence)]
                found = [f for f in found if any(a <= f[0] < b for a, b in spans)]
            exempt = exempt_refs(sentence, found) | denied_positions(found)
            for position, (owner, repo, number) in found:
                if position in exempt:
                    continue
                checked += 1
                if checked > MAX_REFS:
                    return 0
                why = classify(owner, repo, number, deadline)
                if why:
                    deny(REASON.format(ref=f"{repo}#{number}", why=why))
                    return 0
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
