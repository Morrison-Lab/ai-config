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
whose changed paths all pass no-unauthorized-merge.py's is_infra_path_in
(the single source of truth for "infra path": INFRA_PATH_PATTERNS, and GitLab
CI files outside mlg), or that besides those changes only
filter lists in a root `_quarto*.yml` (its `quarto_filters_applies`) or only Python
docstrings (its `docstring_only_applies`) or only drops local `theme_bw()`
layers from R chunks (its `figure_theme_applies`). A message that says the PR merges
under the infra grant is allowed. Fails open on any parse or lookup trouble.

After the auto-mode classifier refuses a merge, one ask about that PR passes, as a
card or a message to the user (`refused_merge_ask`, ai-config#7077). A
standing grant does not clear a classifier denial, so asking is the only way
forward, and four earlier fixes that each passed one card wording let the
deadlock come back (ai-config#6263, #6760, #6950, #6960). The ask must name
that one PR alone: a second PR, a group of PRs, an `mwc`, or a request that the
coordinator merge it, is judged as usual. The
refusal is known in one of two ways:

  * a readable transcript shows it, with no release since
    (block-redo-denied-write-via-other-tool.py's `live_merge_denials`);
  * in a claude.ai project thread, which keeps no transcript on disk
    (transcript_meta.transcript_readable; elsewhere a missing transcript is
    still judged strictly), a sentence of the ask begins "Auto mode refused my
    merge of PR". No other wording counts,
    since reading more of them misread some (ai-config#7084); the refusal names
    the sentence. The ask then passes with a notice, since the hook cannot
    check the statement.

The fixed-form card ("Can I merge PR?", "Merge it" with "I merge PR", and a
declining option; that hook's `card_ref`) also passes in both, without the
statement (ai-config#6263, #6760, #6755). It is the one card whose tap releases
the retry guard where a transcript is readable. None of this lets a merge run.

Four things that are not asks pass, each decided by a fact or a fixed form
rather than by more wording patterns:

- A reference GitHub says is already merged, or is an issue rather than a pull
  request, since neither can wait on a merge word (ai-config#6110, #6134). The
  read happens only for a reference about to be denied, and a read that fails
  or runs out of time leaves the denial standing. A text that still asks once
  each sentence that only reports a finished merge (`MERGE_REPORT`) is taken
  out, or a merge card, must also name an open PR the ask can be about. Without one, the ask is
  about a PR it does not name ("the fix for ai-config#6063 needs your mwc").
  That other PR also counts as open when GitHub does not answer for it and it is
  in a notes repository. Many sessions cannot read those repositories, and their
  content PRs hold no standing grant.
- The whole clause "Nothing needs you" or "Nothing waits on your mwc". It must
  start the text or follow a stop, colon or semicolon, and end at one or at the
  end of the text (`NOTHING_NEEDED`, ai-config#6134).
- `mwc` inside a URL, a file name or a hook name (ai-config#5595, #5777, #6574).
- The "Waive the check" card of strict-merge-policy.md, recognized by
  block-merge-without-clean-checker.py's own matcher (ai-config#7033). Its
  question must ask to waive and say nothing of merging, no part may say `mwc`,
  and only the sentence that asks to waive may call the PR infrastructure. Any
  PR it names beyond the waived ones is judged as usual.

LIMIT: a sentence that calls its PRs infrastructure and asks to merge is denied
without a lookup, even when each PR it names is merged, because the ask can be
about the PRs it does not name ("gha#1 is merged; the other caller PRs need
your word to merge"). A report of a finished merge in a sentence that neither
`MERGE_REPORT` nor `GRANT_STATED` matches can be denied too, and the refusal
names a form that passes. The other way round, an ask that leans on a report
line without its own merge wording ("gha#1 merged on your mwc.", then "Same for
the next one?") passes, as does "Then the rest of them." after an ask about a
refused merge, and an unnamed infra PR passes when the
same text names an open PR to ask about ("lds#7 and the fix for ai-config#6063
need your mwc"): the ask is then taken to be about the open one. The same holds
for a notes PR that GitHub does not answer for, even one the text calls merged.
An exception in a later clause ("Nothing waits on your mwc. Except gha#2.")
passes too.
"""
import functools
import json
import os
import re
import subprocess
import sys
import time

REPLY_TOOL = re.compile(
    r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message|"
    r"request_decision|message_coordinator)$")
CARD_TOOL = re.compile(r"request_decision$")
MWC = re.compile(r"\bmwc\b", re.I)
# One word of a message, split at the punctuation that surrounds a name or a link.
TOKEN = re.compile(r"[^\s()<>\[\]{}`'\",;|=\u2013\u2014\u2018\u2019\u201c\u201d]+")
# A word that is a name holding "mwc", not the grant: a URL, a file name, the
# skill's own directory, or a hook name with "mwc" between hyphens.
NAME_WITH_MWC = re.compile(
    r"https?://\S*|[\w./-]*\.(?:py|md|qmd|sh|json|ya?ml|csv|txt)(?:[:#][\w-]*)?"
    r"|(?:[\w.-]*/)*skills/mwc/?|(?=\S*\w-mwc-\w)[\w./-]+",
    re.I)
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
    r"|\b(?:needs?|awaits?|awaiting|waits?\s+(?:on|for))\s+(?:your|you|ezra|the\s+user)\b[^.?!\n]{0,40}\bmerg"
    # "ready for you to review and merge" (ai-config#7898)
    r"|\b(?:(?:ready|clean)\s+for\s+(?:you|ezra|the\s+user)|yours)\s+to\s+(?:review\s+and\s+)?merge\b",
    re.I)
# A conditional offer is an ask too: 'If you say "merge", I'll merge the four
# ready ones' (2026-12-21, over dependency bumps).
MERGE_OFFER = re.compile(
    r"\b(?:if|once|when)\s+you\s+(?:say|reply)\s+[\"'`*\u201c]*merge\b"
    r"|\b(?:say|reply)\s+[\"'`*\u201c]*merge[\"'`*\u201d]*\s+and\s+I\b"
    r"|\b(?:say|give(?:\s+me)?)\s+the\s+word\b[^.?!\n]{0,40}\bmerg",
    re.I)
# An offer whose object points back to something named earlier in the message.
BACK_REF = re.compile(
    r"\bmerge\s+(?:them|these|those|all|both)\b|\bmerge\s+the\s+(?:\w+\s+){0,3}ones\b", re.I)
# Words that call the PRs infrastructure, so no lookup is needed to know.
INFRA_WORD = re.compile(
    r"\binfra(?:structure)?\b|\b(?:caller|workflow|ci|tooling|hook|config(?:uration)?)\s+(?:pr|prs|pull\s+requests?)\b"
    r"|\.github/",
    re.I)
BUMP_WORD = re.compile(
    r"\bdependabot\b|\b(?:dependency|submodule|lockfile|actions?)(?:[- ](?:version|pointer|pin))?"
    r"[- ](?:bumps?|updates?)\b",
    re.I)
# A bump that edits a manifest can add a dependency, so it is not on the infra list.
MANIFEST = re.compile(r"\bpackage\.json\b|\bDESCRIPTION\b|\brequirements\.txt\b|\bpyproject\.toml\b")


def names_infra(part, context, text):
    """True when `part` calls a PR infrastructure.

    `context` is what the offer can refer to; `text` is the whole message.
    A bump word alone settles it only when the context names no PR: a content PR
    can carry a bump, so a named PR is judged by its changed paths instead.
    """
    if INFRA_WORD.search(part):
        return True
    return bool(BUMP_WORD.search(part) and not MANIFEST.search(text) and not refs(context))


# The one statement of a refused merge that counts; the pull request follows it (ai-config#7084).
MERGE_REFUSED = re.compile(r"\s*(?:[-*]\s+)?auto mode refused my merge of\s", re.I)
# An ask that reaches past one PR, in a sentence that speaks of merging.
PLURAL_PRS = re.compile(r"\b(?:PRs|pull\s+requests)\b", re.I)
MERGE_GROUP = re.compile(
    r"\bmerg(?:e|ing)\s+(?:(?:the|and|of)\s+)?"
    r"(?:all|every\w*|any\w*|each|both|others?|rest|remaining|them|(?:these|those)(?!\s+changes?\b))\b"
    r"|\b(?:and|or|plus|with|then)\s+(?:all\s+)?(?:the\s+)?(?:all|every\w*|any\w*|others?|rest|remaining)\b", re.I)
# A whole sentence that only widens the ask before it: "And the rest?", "Then all others."
MORE_OF_THEM = re.compile(
    r"\s*(?:(?:and|or|also|plus)\s+)?(?:then\s+)?(?:for\s+)?(?:all\s+)?(?:the\s+)?(?:rest|others?|remaining)"
    r"(?:\s+(?:ones?|PRs?|pull\s+requests?))?(?:\s+(?:too|as\s+well))?\s*[.?!]*\s*", re.I)
MERGING = re.compile(r"\bmerging\b", re.I)
# One whole sentence that reports finished merges and nothing more: "gha#1 is
# merged as 7cca351, so it no longer needs you." or "gha#1 and gha#2 merged under
# the standing mwc." It is matched end to end on purpose. A looser pattern has to
# guess whether the words around it are an ask, and each guess left a way past.
_NAMED = (r"(?:\[[\w./-]*#\d+\]\(https?://[^\s()]+\)|https?://github\.com/[\w.-]+/[\w.-]+/pull/\d+"
          r"|[\w./-]+#\d+)")
MERGE_REPORT = re.compile(
    rf"\s*(?:[-*]\s+)?{_NAMED}(?:(?:,\s*and|,|\s+and)\s+{_NAMED})*"
    r"\s+(?:(?:is|are|was|were|has|have)\s+)?(?:already\s+)?merged"
    r"(?:\s+as\s+`?[0-9a-f]{7,40}`?)?"
    r"(?:,?\s+(?:under|on|with)\s+(?:(?:the|your|his|ezra['\u2019]s)\s+)?(?:(?:standing|infra)\s+)*`?mwc`?(?:\s+grant)?"
    r"|,?\s+so\s+(?:it\s+no\s+longer|they\s+no\s+longer|nothing)\s+needs?\s+(?:you|your\s+(?:`?mwc`?|word)))?"
    r"[.!]?\s*", re.I)
# A hyphenated name holding "merge" ("merge-ask hook", "no-merge-gate"), not a
# merge request (ai-config#7079). Blanked to same-length filler so positions hold.
# A token with a merge verb in it ("auto-merge it", "re-merge", "x-merge-and-delete
# it") is an ask, so it stays visible wherever the verb sits in the token.
MERGE_NAME = re.compile(r"(?<![\w-])(?=[\w-]*merg)\w+(?:-\w+)+", re.I)
MERGE_VERB_FORM = re.compile(r"(?:^|-)(?:auto|re)-merg|(?:^|-)merg\w*-(?:and|then|it|them)\b", re.I)


# A whole clause that says nothing is asked. "I cannot say that nothing waits on
# your mwc" and "nothing waits on your mwc except the follow-up" are not that.
NOTHING_NEEDED = re.compile(
    r"(\A|[.:;!?]\s+)(nothing\s+(?:needs|waits\s+(?:on|for))\s+(?:you|your\s+(?:`?mwc`?|word)))"
    r"(?=[.:;!]|\s*\Z)", re.I)


def blank_nothing_needed(text):
    """*text* with each `NOTHING_NEEDED` clause blanked to filler of the same length."""
    return NOTHING_NEEDED.sub(lambda m: m[1] + "x" * len(m[2]), text)


def blank_merge_names(text):
    """*text* with each hyphenated merge name blanked, and each merge-verb token kept."""
    return MERGE_NAME.sub(
        lambda m: m.group() if MERGE_VERB_FORM.search(m.group()) else "x" * len(m.group()), text)

WAIVES = re.compile(r"\bwaiv(?:e|er|ing)\b", re.I)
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
    "the infra grant, and drop it from the mwc list. Already merged? Write \"<repo>#<N> merged under the infra grant.\" ai-config#5097, #5111."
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
    """True when a sentence begins "Auto mode refused my merge of *ref*" and is no question."""
    for sentence in sentences:
        if MERGE_REFUSED.match(sentence) and not sentence.rstrip().endswith("?"):
            named = refs(sentence)
            if named and named[0][1] == ref:
                return True
    return False


def refused_merge_ask(tool_input, is_card, path):
    """True when this is an ask that names exactly one PR, whose merge auto mode refused.

    Prints the notice that goes with the pass. See the module docstring.
    """
    text = user_text(tool_input)
    extra = "\n".join(str(tool_input.get(k) or "") for k in ("context", "see_more", "reason"))
    ask, rest = SENTENCE_SPLIT.split(text), SENTENCE_SPLIT.split(extra)
    everything = ask + rest
    if says_mwc(text) or says_mwc(extra):
        return False
    if any(MERGE_WORD.search(s) and (PLURAL_PRS.search(s) or MERGE_GROUP.search(s))
           or MORE_OF_THEM.fullmatch(s) for s in everything):
        return False
    # Every PR the ask names counts, whatever the words around it ("Also macros#99.").
    # A card has room for background in its context; a message can leave it out.
    asked = asked_refs(rest) | {ref for _, ref in refs(text)}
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
        notify(TAP_NOTE)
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
    if paths and all(mod.is_infra_path_in(f"{owner}/{repo}", p) for p in paths):
        return f"all {len(paths)} changed paths are CI, tooling or agent configuration"
    # The merge hook refuses a page of the psw book without Ezra's word, so
    # asking for it is right whatever the diff holds (ai-config#7979).
    if mod.book_needs_word(f"{owner}/{repo}", paths):
        return None
    # The grant covers a filter-list PR (psw#1107) and a docstring-only PR
    # (ai-config#6630) too. Each check returns before any fetch when the paths
    # cannot match it.
    head_sha = res[1] if isinstance(res, tuple) else ""
    try:
        mod.QUARTO_FILTERS_FETCH_BUDGET_S = deadline - time.monotonic()
        if mod.quarto_filters_applies(f"{owner}/{repo}", number, set(paths), head_sha):
            return "besides infra files, it changes only filter lists in `_quarto*.yml`"
        mod.DOCSTRING_FETCH_BUDGET_S = deadline - time.monotonic()
        if mod.docstring_only_applies(f"{owner}/{repo}", number, set(paths), head_sha):
            return "it changes only Python docstrings"
        mod.FIGURE_THEME_FETCH_BUDGET_S = deadline - time.monotonic()
        if mod.figure_theme_applies(f"{owner}/{repo}", number, set(paths), head_sha):
            return "it only drops local `theme_bw()` layers from figure code"
    except Exception:
        return None
    return None


def says_mwc(text):
    """True when *text* uses `mwc` as a word, not inside a URL, file or hook name."""
    return any(MWC.search(token) and not NAME_WITH_MWC.fullmatch(token.strip(".:!?*_"))
               for token in TOKEN.findall(text))


_STATE = {}


def merge_state(owner, repo, number, deadline):
    """"settled" for a merged PR or an issue, "open" for any other PR, None when unknown.

    The issues endpoint answers for both, in one read: an issue has no
    `pull_request` field, and a merged PR has a `merged_at` in it. Any doubt
    (no `gh`, a failed read, no time left) is None. That keeps the denial of a PR
    about to be denied; `may_be_open` says what it means for another PR.
    """
    key = (owner, repo, number)
    if key not in _STATE:
        _STATE[key] = _read_state(owner, repo, number, deadline)
    return _STATE[key]


def _read_state(owner, repo, number, deadline):
    remaining = deadline - time.monotonic()
    if os.environ.get("NO_MWC_INFRA_HOOK_DISABLE_FETCH") or remaining < 0.5:
        return None
    try:
        done = subprocess.run(["gh", "api", f"repos/{owner}/{repo}/issues/{number}"],
                              capture_output=True, text=True, timeout=remaining,
                              stdin=subprocess.DEVNULL)
        data = json.loads(done.stdout) if done.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if not isinstance(data, dict) or data.get("number") != number:
        return None
    if "pull_request" not in data:
        return "settled"
    pull = data["pull_request"]
    if not isinstance(pull, dict):
        return None
    return "settled" if pull.get("merged_at") else "open"


@functools.lru_cache(maxsize=4)
def split_text(text):
    """(whether *text* asks anything beyond its merge reports, every reference in it)."""
    sentences = SENTENCE_SPLIT.split(text)
    rest = "\n".join(s for s in sentences if not MERGE_REPORT.fullmatch(s))
    asks = bool(says_mwc(rest) or MERGE_LINE.search(rest) or MERGE_ASK.search(rest)
                or MERGE_OFFER.search(rest))
    return asks, tuple(dict.fromkeys(key for s in sentences for _, key in refs(s)))


def needs_no_word(key, text, is_card, deadline):
    """True when reference *key* is settled and *text* asks nothing about it.

    Either the text names an open PR the ask can be about, or, in a message,
    nothing that reads as an ask is left once each `MERGE_REPORT` is taken out.
    Otherwise the ask is about a PR the text does not name ("the fix for
    ai-config#6063 needs your mwc"), and the denial stands.
    """
    if merge_state(*key, deadline) != "settled":
        return False
    asks, named = split_text(text)
    if not is_card and not asks:
        return True
    return any(may_be_open(k, deadline) for k in named)


def may_be_open(key, deadline):
    """True when GitHub says *key* is an open PR, or cannot say and it is in a notes repository."""
    from notes_repos import NOTES_REPOS
    owner, repo, _ = key
    state = merge_state(*key, deadline)
    return state == "open" or state is None and owner == OWNER and repo in NOTES_REPOS


def waiver_card_refs(card):
    """The (owner/repo, number) pairs a "Waive the check" card names, else an empty set."""
    if load_sibling is None:
        return set()
    question = str(card.get("question") or "") if isinstance(card, dict) else ""
    if not WAIVES.search(question) or MERGE_WORD.search(question) or says_mwc(user_text(card)):
        return set()
    checker = load_sibling(__file__, "block-merge-without-clean-checker.py", "_sib_checker")
    return checker.waiver_card_refs(card) if checker else set()


def user_text(tool_input):
    """The user-visible text of a message, or of a decision card's question and options."""
    if not isinstance(tool_input, dict):
        return ""
    parts = [tool_input.get("text"), tool_input.get("question")]
    for opt in tool_input.get("options") or []:
        if isinstance(opt, dict):
            parts += [opt.get("label"), opt.get("consequence")]
    return "\n".join(p for p in parts if isinstance(p, str))


def first_infra_ref(found, text, deadline):
    """(ref, why) for the first provably infra PR among `found`, else None."""
    checked = 0
    for _, (owner, repo, number) in found:
        if checked >= MAX_REFS:
            break
        why = classify(owner, repo, number, deadline)
        if why and needs_no_word((owner, repo, number), text, True, deadline):
            continue  # not counted, so settled references cannot use up the cap
        checked += 1
        if why:
            return f"{repo}#{number}", why
    return None


_TRANSCRIPT = ""
_TEXT = ""

BLIND_NOTE = (
    " If the auto-mode classifier refused this merge, do not retry it: ask. This session keeps "
    "no transcript to show the refusal, so say it in the ask. A message to the user, or a card with this in "
    "its context, passes here when a sentence of it begins \"Auto mode refused my merge of PR.\" and it "
    "asks about that one PR and names no other, where PR is a Markdown link to the pull URL. No other "
    "wording of the refusal counts. A card in exactly this form passes too, with PR as the bare pull URL: "
    "question \"Can I merge PR?\", option \"Merge it\" with the consequence \"I merge PR\", and "
    "option \"Not now\" with the consequence \"It stays open\". ai-config#6770, #7077, #7084."
)
TAP_NOTE = (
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
        if text:
            text = blank_nothing_needed(blank_merge_names(text))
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
            waived = waiver_card_refs(tool_input)
            # Only the PRs the card would waive are exempt; any other it names is judged.
            found = [f for f in refs(text)
                     if (f"{f[1][0]}/{f[1][1]}", f[1][2]) not in waived]
            judged = "\n".join(s for s in SENTENCE_SPLIT.split(text)
                               if not (waived and WAIVES.search(s)))
            if names_infra(judged, text, text) and not GRANT_STATED.search(judged):
                deny(REASON.format(ref="these PRs", why="the card calls them infrastructure"))
                return 0
            why_ref = first_infra_ref(found, text, time.monotonic() + TOTAL_BUDGET_S)
            if why_ref:
                deny(REASON.format(ref=why_ref[0], why=why_ref[1]))
            return 0
        sentences = SENTENCE_SPLIT.split(text)
        # A grant report ("merged under the infra grant") says nothing about an offer.
        before = []  # the sentences an offer can point back to
        for sentence in sentences:
            if GRANT_STATED.search(sentence):
                continue
            earlier = "\n".join(before)
            before.append(sentence)
            context = "\n".join(before)
            offer = MERGE_OFFER.search(sentence)
            if not (offer or MERGE_ASK.search(sentence)):
                continue
            # An offer that only points back takes its subject from the message.
            back = offer and BACK_REF.search(sentence) and not refs(sentence)
            named = refs(earlier) if back else []
            if names_infra(sentence, context, text) or (
                    back and not named and names_infra(earlier, context, text)):
                deny(REASON.format(ref="the PRs it names", why="the message calls them infrastructure"))
                return 0
            hit = first_infra_ref(named, text, time.monotonic() + TOTAL_BUDGET_S) if named else None
            if hit:
                deny(REASON.format(ref=hit[0], why=hit[1]))
                return 0
        said_mwc = says_mwc(text)
        if not (said_mwc or MERGE_LINE.search(text) or MERGE_ASK.search(text)
                or MERGE_OFFER.search(text)):
            return 0
        deadline = time.monotonic() + TOTAL_BUDGET_S
        checked = 0
        # A grant statement exempts only the PR reference nearest to it.
        for sentence in SENTENCE_SPLIT.split(text):
            found = refs(sentence)
            if not said_mwc and (MERGE_ASK.search(sentence) or MERGE_OFFER.search(sentence)):
                pass  # every PR a merge ask names is asked about
            elif not said_mwc:
                # Only the PRs a merge line names are asked about.
                spans = [line.span(1) for line in MERGE_LINE.finditer(sentence)]
                found = [f for f in found if any(a <= f[0] < b for a, b in spans)]
            exempt = exempt_refs(sentence, found)
            for position, (owner, repo, number) in found:
                if position in exempt:
                    continue
                if checked >= MAX_REFS:
                    return 0
                why = classify(owner, repo, number, deadline)
                if why and needs_no_word((owner, repo, number), text, False, deadline):
                    continue  # not counted, so settled references cannot use up the cap
                checked += 1
                if why:
                    deny(REASON.format(ref=f"{repo}#{number}", why=why))
                    return 0
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
