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
infrastructure: every PR in a repository of no-unauthorized-merge.py's
STANDING_MERGE_GRANT_REPOS (gha, macros, ai-config, the templates, the Quarto
extensions and the rest), or any Morrison-Lab PR
whose changed paths all match no-unauthorized-merge.py's INFRA_PATH_PATTERNS
(the single source of truth for "infra path"). A message that says the PR merges
under the infra grant is allowed. Fails open on any parse or lookup trouble.

After the auto-mode classifier refuses a merge, one ask about that PR passes, as a
card or a message to the user, whatever its wording (`refused_merge_ask`, ai-config#7077). A
standing grant does not clear a classifier denial, so asking is the only way
forward, and four earlier fixes that each passed one card wording let the
deadlock come back (ai-config#6263, #6760, #6950, #6960). The ask must be about
that one PR: a second PR, a group of PRs, an `mwc`, or a request that the
coordinator merge it, is judged as usual. The
refusal is known in one of two ways:

  * a readable transcript shows it, with no release since
    (block-redo-denied-write-via-other-tool.py's `live_merge_denials`);
  * in a claude.ai project thread, which keeps no transcript on disk
    (transcript_meta.transcript_readable; elsewhere a missing transcript is
    still judged strictly), the ask itself says that auto mode refused the merge.
    It then passes with a notice, since the hook cannot check the statement.

The fixed-form card ("Can I merge PR?", "Merge it" with "I merge PR", and a
declining option; that hook's `card_ref`) also passes in both, without the
statement (ai-config#6263, #6760, #6755). It is the one card whose tap releases
the retry guard where a transcript is readable. None of this lets a merge run.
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
# A report that names this hook asks for nothing (ai-config#7077).
MWC = re.compile(r"\bmwc\b(?!-ask-for-infra-pr)", re.I)
GRANT_STATED = re.compile(
    r"infra(?:structure)?[- ](?:pr )?grant|standing (?:infra|mwc|merge)|\bno mwc\b|"
    r"without (?:an? )?(?:fresh )?mwc|merg(?:e|es|ed|ing) under",
    re.I,
)
OWNER = "morrison-lab"
URL_REF = re.compile(r"github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)", re.I)
FULL_REF = re.compile(r"(?<![\w/.-])([\w.-]+)/([\w.-]+)#(\d+)\b")
SHORT_REF = re.compile(r"(?<![\w/.#-])([A-Za-z][\w.-]*)#(\d+)\b")
# The rest of a Markdown link after its text, when the URL is an issue's; issues
# carry no merge grant (ai-config#7003).
ISSUE_LINK_TAIL = re.compile(
    r"\]\(https?://github\.com/[\w.-]+/([\w.-]+)/issues/(\d+)\b", re.I)
# Searched with an end position, which \Z matches: the text right before a reference.
MERGE_OBJECT = re.compile(r"\bmerg(?:e|es|ing)\s+(?:the\s+)?(?:PR\s+)?\**\[\Z", re.I)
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
# "Auto mode refused my merge", "my merge was blocked by the classifier" (ai-config#7077).
_REFUSER = r"\b(?:auto[- ]mode|classifier)\b"
_REFUSED = r"\b(?:refused|denied|blocked|rejected|declined|stopped)\b"
MERGE_REFUSED = re.compile(
    rf"{_REFUSER}[^.?!\n]{{0,40}}{_REFUSED}|{_REFUSED}\s+by\s+(?:the\s+)?{_REFUSER}", re.I)
NOT_ASSERTED = re.compile(
    r"\b(?:if|unless|whether|in\s+case|not|never|no|nothing|might|may|could|would)\b|n't\b", re.I)
# "No checks fail, but auto mode refused": the negation belongs to the first part.
CONTRAST = re.compile(r";|\bbut\b", re.I)
# An ask that reaches past one PR, in a sentence that speaks of merging.
PLURAL_PRS = re.compile(r"\b(?:PRs|pull\s+requests)\b", re.I)
MERGE_GROUP = re.compile(
    r"\bmerg(?:e|ing)\s+(?:(?:the|and|of)\s+)?"
    r"(?:all|every\w*|any\w*|each|both|others?|rest|remaining|them|(?:these|those)(?!\s+changes?\b))\b"
    r"|\b(?:and|or|plus|with|then)\s+(?:all\s+)?(?:the\s+)?(?:all|every\w*|any\w*|others?|rest|remaining)\b", re.I)
MERGING = re.compile(r"\bmerging\b", re.I)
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


def load_redo_hook():
    """Import the classifier-denial guard once; None when it cannot load."""
    global _REDO_HOOK
    if _REDO_HOOK is None and load_sibling is not None:
        _REDO_HOOK = load_sibling(__file__, "block-redo-denied-write-via-other-tool.py",
                                  "_sib_redo")
    return _REDO_HOOK


def is_denied_merge_card(card, path):
    """True when *card* is the fixed-form ask about a refused merge (ai-config#6263)."""
    redo = load_redo_hook() if path else None
    return bool(redo and redo.is_denied_merge_card(card, path))


def blind_fixed_card(card, path):
    """True when *card* is the fixed-form merge card and no transcript is readable,
    so the classifier denial that licenses it cannot be seen (ai-config#6760)."""
    if not transcript_is_blind(path):
        return False
    redo = load_redo_hook()
    return bool(redo and redo.card_ref(card))


def notify(text):
    """Let the call through with *text* shown to the agent."""
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "additionalContext": text}}))


def blind_notice(path):
    """Print the notice for an ask that passes although its refusal cannot be seen."""
    from transcript_meta import missing_transcript_context
    print(missing_transcript_context(
        "no-mwc-ask-for-infra-pr", "the auto-mode classifier refused this merge",
        "ask only about an infra merge the classifier refused; otherwise merge it "
        "yourself under the infra grant once the fully-clean checker exits 0.", path))


def asked_refs(sentences):
    """{(owner, repo, number)} of the PRs these sentences ask to merge."""
    asked = set()
    for sentence in sentences:
        found = refs(sentence)
        if not (MERGE_ASK.search(sentence) or MERGING.search(sentence)):
            spans = [line.span(1) for line in MERGE_LINE.finditer(sentence)]
            found = [f for f in found if any(a <= f[0] < b for a, b in spans)]
        asked.update(ref for _, ref in found)
    return asked


def says_merge_refused(sentences, ref):
    """True when a sentence asserts that auto mode refused to merge *ref*.

    A sentence that names other PRs and not *ref* is about another merge.
    """
    for sentence in sentences:
        m = MERGE_REFUSED.search(sentence)
        if not m or not MERGE_WORD.search(sentence):
            continue
        if NOT_ASSERTED.search(CONTRAST.split(sentence[:m.end()])[-1]):
            continue
        named = {r for _, r in refs(sentence)}
        if not named or ref in named:
            return True
    return False


def refused_merge_ask(tool_input, is_card, path):
    """True when this is an ask about exactly one PR whose merge auto mode refused.

    Prints the notice that goes with the pass. See the module docstring.
    """
    text = user_text(tool_input)
    extra = "\n".join(str(tool_input.get(k) or "") for k in ("context", "see_more", "reason"))
    ask, rest = SENTENCE_SPLIT.split(text), SENTENCE_SPLIT.split(extra)
    everything = ask + rest
    if MWC.search(text) or MWC.search(extra):
        return False
    if any(MERGE_WORD.search(s) and (PLURAL_PRS.search(s) or MERGE_GROUP.search(s))
           for s in everything):
        return False
    asked = asked_refs(everything)
    if is_card:  # a merge question on a card is the ask, whatever its verb form
        asked |= {ref for _, ref in refs(text)}
    if len(asked) != 1:
        return False
    owner, repo, number = ref = asked.pop()
    if transcript_is_blind(path):
        if not says_merge_refused(everything, ref):
            return False
        blind_notice(path)
        return True
    redo = load_redo_hook()
    if redo is None:
        return False
    live = redo.live_merge_denials(path)
    if (f"{owner}/{repo}", number) not in live and (None, number) not in live:
        return False
    if is_card:
        notify(FIXED_CARD_NOTE)
    return True


def links_an_issue(sentence, m, repo, number):
    """True when reference *m* is the text of a link to that same number's issue page.

    The direct object of "merge" still counts, since GitHub sends a pull
    request's /issues/ address on to the pull request.
    """
    tail = ISSUE_LINK_TAIL.match(sentence, m.end())
    return bool(tail and (tail.group(1).lower(), tail.group(2)) == (repo.lower(), number)
                and not MERGE_OBJECT.search(sentence, max(0, m.start() - 20), m.start()))


def refs(sentence):
    """Return (position, (owner, repo, number)) for each PR reference, in order."""
    found = {}
    for m in URL_REF.finditer(sentence):
        found.setdefault(m.start(), (m.group(1).lower(), m.group(2).lower(), int(m.group(3))))
    for m in FULL_REF.finditer(sentence):
        if links_an_issue(sentence, m, m.group(2), m.group(3)):
            continue
        found.setdefault(m.start(), (m.group(1).lower(), m.group(2).lower(), int(m.group(3))))
    for m in SHORT_REF.finditer(sentence):
        if links_an_issue(sentence, m, m.group(1), m.group(2)):
            continue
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
    mod = load_merge_hook()
    # One repository list with the merge hook (ai-config#6623).
    if f"{owner}/{repo}" in mod.STANDING_MERGE_GRANT_REPOS:
        return f"every PR in {owner}/{repo} is infrastructure"
    if owner != OWNER:
        return None
    if os.environ.get("NO_MWC_INFRA_HOOK_DISABLE_FETCH"):
        return None
    remaining = deadline - time.monotonic()
    if remaining < 1.0:
        return None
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


def first_infra_ref(found, deadline):
    """(ref, why) for the first provably infra PR among `found`, else None."""
    for checked, (_, (owner, repo, number)) in enumerate(found, 1):
        if checked > MAX_REFS:
            continue
        why = classify(owner, repo, number, deadline)
        if why:
            return f"{repo}#{number}", why
    return None


_TRANSCRIPT = ""
_TEXT = ""

BLIND_NOTE = (
    " If the auto-mode classifier refused this merge, do not retry it: ask. This session keeps "
    "no transcript to show the refusal, so say it in the ask. A message to the user, or a card with this in "
    "its context, passes here when it says \"Auto mode refused my merge of PR.\" and asks about "
    "that one PR only, where PR is the pull URL. A card in exactly this form passes too: "
    "question \"Can I merge PR?\", option \"Merge it\" with the consequence \"I merge PR\", and "
    "option \"Not now\" with the consequence \"It stays open\". ai-config#6770, #7077."
)
FIXED_CARD_NOTE = (
    "[hook: no-mwc-ask-for-infra-pr] This card passes because the classifier refused this merge, "
    "but the retry guard reads a tap only on the fixed card (question \"Can I merge PR?\", "
    "\"Merge it\" with \"I merge PR\"). After a tap on any other card, the retry still needs a "
    "typed line that names the PR. ai-config#6263, #7077."
)


def transcript_is_blind(path):
    """True in a project thread whose transcript shows no turn."""
    try:
        from transcript_meta import transcript_readable
    except ImportError:
        return False
    return not transcript_readable(path)


def deny(reason):
    if _TRANSCRIPT:
        redo = load_redo_hook()
        if redo is not None:
            # While a merge denial is live, point at the fixed card rather than
            # "merge it yourself", which the retry guard refuses (ai-config#6263).
            reason += redo.denied_merge_note(_TRANSCRIPT, _TEXT)
    if transcript_is_blind(_TRANSCRIPT):
        reason += BLIND_NOTE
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
        global _TRANSCRIPT, _TEXT
        _TRANSCRIPT, _TEXT = path, text
        # An ask about a PR whose merge the classifier refused is the only way
        # forward (ai-config#6263, #7077).
        if is_card and is_denied_merge_card(tool_input, path):
            return 0
        if is_card and blind_fixed_card(tool_input, path):
            blind_notice(path)
            return 0
        # The coordinator cannot answer for the user, so handing it the merge is no ask.
        to_user = not payload["tool_name"].endswith("message_coordinator")
        if to_user and refused_merge_ask(tool_input, is_card, path):
            return 0

        if is_card and MERGE_WORD.search(text):
            # A merge question on a card is the ask; judge the whole card.
            found = refs(text)
            if INFRA_WORD.search(text) and not GRANT_STATED.search(text):
                deny(REASON.format(ref="these PRs", why="the card calls them infrastructure"))
                return 0
            why_ref = first_infra_ref(found, time.monotonic() + TOTAL_BUDGET_S)
            if why_ref:
                deny(REASON.format(ref=why_ref[0], why=why_ref[1]))
            return 0
        for sentence in SENTENCE_SPLIT.split(text):
            if MERGE_ASK.search(sentence) and INFRA_WORD.search(sentence) and not GRANT_STATED.search(sentence):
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
            exempt = exempt_refs(sentence, found)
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
