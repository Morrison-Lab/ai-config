#!/usr/bin/env python3
"""PreToolUse reminder: an outgoing forge-comment body asserts a count or an
enumerated list, with no deriving command anywhere nearby.

`hooks/remind-brief-premises.py` already carries this exact heuristic --
`shared/workflow/challenge-the-assignment.md`'s point that a claim which
merely INSTRUCTS ("here is what I found") reads with the sender's authority
rather than with evidence behind it -- but only on Agent/Task/SendMessage
BRIEFS. A forge comment is the same shape of artifact, posted to a wider
audience, and it went uncovered.

THE INCIDENT (Morrison-Lab/ai-config#2377)
-------------------------------------------
2026-08-26, a sparta ARDIA session. `remind-brief-premises.py` correctly
flagged an unverified "[cardinality] two comments ..." claim inside an Agent
brief. The SAME session then posted TWO forge comments
(`gh pr comment --body-file`) each asserting an enumerated file list recalled
from memory rather than derived. One was wrong: it claimed the fingerprinted
scripts were `cycle-charge-flee` / `interval-labels` /
`multi-unit-form-up-modes` / `group-attack`, when the derived truth was
`brace-vs-unbraced-charge` / `defensive-doctrine-plan` / `interval-labels` /
`reserve-trailing-advance` (and 18 files on `main`). It needed a public
correction comment on sparta#1401.

The pattern/anti-pattern pair this hook exists to enforce, quoted from the
issue: Do paste the deriving command (or its output count) beside any
enumerated claim in a comment body; Don't restate a population from working
memory because a related list was just read -- both slips happened minutes
after reading adjacent-but-different lists.

WHY A SEPARATE HOOK RATHER THAN WIDENING remind-brief-premises.py's OWN MATCH
-------------------------------------------------------------------------
That hook's `PATH` clause is anchored to THIS corpus's own tracked
directories (`shared/`, `memories/`, `skills/`, `hooks/`, `scripts/`,
`codex-skills/`, `CLAUDE.md`, `MEMORY.md`) -- correct for an Agent brief,
which is almost always about ai-config's own corpus state. A forge comment
fires in EVERY repo a session works in, and the incident itself was about
sparta's OWN game-script files, which carry none of those prefixes. So the
claim detector below is deliberately corpus-agnostic: a COUNT plus a
LISTABLE_NOUN, or a listable noun followed by a hand-typed list of
identifier-shaped tokens -- no path anchor at all. The trade is precision:
`remind-brief-premises.py` can key its discharge to the SPECIFIC path a claim
names; this hook cannot, so its discharge (below) is scoped differently on
purpose.

The command-detection and body-extraction machinery is NOT reinvented here.
`flag-uncited-rebuttal.py`'s `parse_comment_post()` already reads a
`gh pr comment` / `gh issue comment` / `gh api .../comments` body from
disk when it is file-based (`--body-file`, `-F body=@file`) or from the
command text when it is a literal (`--body`, `-f body=...`), per this
corpus's own "PowerShell CLI Command Safety" convention that the file is
always written before the `gh` call -- so it already exists by the time this
hook runs. Importing it (per the `_sibling()` pattern `remind-ums-on-scrutiny.py`
and `no-empty-promise.py` already use for a hyphenated module) is what
"the hook can read `--body-file`'s content" in the issue means in practice;
writing a second parser for the same six body-argument shapes would drift
from that one exactly the way `require-agent-disclosure.py`'s own docstring
warns four separate flags did before they were centralised.

A SECOND DETECTOR: WHAT A FILE OF THIS CORPUS SAYS (ai-config#1982, #3150)
-------------------------------------------------------------------------
A comment or a new issue that says "`shared/workflow/x.md` already covers this"
carries the same unverified premise as a brief, and it lasts longer. So
`premise_claims` runs `remind-brief-premises.py`'s own `evaluate` on the body,
with that hook's path anchor and its session-transcript discharge: an earlier
`grep` or `Read` of the named file is enough.

It covers comments and new issues, and not new pull requests. Measured
2026-12-27 over the 300 newest ai-config bodies, with no transcript to
discharge against: 6 of 67 issue bodies fired, and 51 of 233 pull request
bodies did. A pull request body mostly says what its own diff just changed, so
a reminder there would be noise. The same 300 bodies hold 11 sentences of the
form "predates" or "merged before", nearly all first-hand accounts, so that
claim class (#3150) has no detector.

WHAT COUNTS AS A CLAIM
-----------------------
Two shapes, deliberately narrower than a bare number-plus-noun anywhere in
the comment, because a forge comment says "found 2 issues" or "three commits"
constantly for things that need no re-deriving (this hook fires on EVERY
outgoing comment in EVERY repo, a far larger and more varied population than
Agent briefs):

  * CARDINALITY -- a COUNT (digit run or a number word) followed, within a
    small gap, by a plural noun drawn from LISTABLE_NOUN -- a curated
    vocabulary of countable, listable ARTIFACTS (files, scripts, lines,
    tests, comments, mentions, sites, hooks, skills, memories, ...).
    Routine review-housekeeping words (findings, PRs, commits, issues,
    fixes, bugs) are deliberately excluded to prevent false positives on
    routine summary prose (see vocabulary comments below).
    The noun carries the precision burden that `remind-brief-premises.py`'s
    PATH clause carries there: an unscoped "any plural noun" would fire on
    "three days" or "two people" just as readily as "18 files".
  * ENUMERATION -- a LISTABLE_NOUN followed shortly by a hand-typed list of
    two or more IDENTIFIER-shaped items joined by a comma or a spaced `/`
    (`ENUM_SEPARATOR`). An item is a letter-led, `/`-joined path whose
    segments may be bare, so long as at least ONE of them carries an
    internal hyphen/underscore/dot (`PATH_TOKEN`, below); an UNSPACED `/`
    is that path's own structure, never a list separator.
    This is the shape the incident's wrong list took --
    "`cycle-charge-flee` / `interval-labels` / ..." -- and it fires even with
    no explicit numeral in front. The hyphen/underscore/dot requirement is
    what keeps this off ordinary prose lists this corpus posts constantly
    ("Addressed, Rebutted, or Deferred" has no such token in it, and neither
    does an ordinary prose slash pair like `and/or`).

DISCHARGE
---------
Two tiers, both requiring the derivation to be CAUSALLY near this exact
post -- never a whole-session scan.

  1. A counting/listing-shaped command (`grep -c`, `rg --count`, `wc -l`,
     `find ... | wc -l`, `jq ... | length`, or any `grep`/`rg`/`find`/`jq`
     invocation) sitting in a CODE SPAN inside the comment body itself --
     the "paste the deriving command beside the claim" the issue asks for.
  2. The same shape in another SEGMENT of the same Bash call (the
     `N=$(gh api .../comments | jq length); gh pr comment ... --body "..."`
     idiom) -- checked over the command text with the extracted body
     substring removed, so a body that merely MENTIONS the word "grep" in
     prose cannot discharge itself by accident.

A CARDINALITY claim needs a COUNTING command specifically (`grep -c`,
`wc -l`, ...); an ENUMERATION claim is satisfied by any inspecting one
(`grep`, `find`, ...) -- listing files IS deriving the list, the same
asymmetry `remind-brief-premises.py` draws between its "cardinality" and
"content" claim kinds ("listing lines is not counting them" runs the other
way here: listing files *is* deriving an enumeration).

WHY NO TRANSCRIPT-WIDE (WHOLE-SESSION) DISCHARGE
--------------------------------------------------
`remind-brief-premises.py` also discharges a claim from an EARLIER
`grep`/`Read` anywhere in the session transcript, keyed to the SAME path. A
population-agnostic version of that check -- "was ANY counting command run
earlier this session" -- has no path key to scope it, and a real ARDI/PR-
babysitting session runs `grep`/`wc -l`/`find` constantly for unrelated
reasons across dozens of turns. Adding that tier would discharge nearly every
real comment in a live session, which is exactly the over-broad-discharge
failure `remind-brief-premises.py`'s own docstring names -- "silence is
indistinguishable from compliance". So this hook deliberately stops at the
two CAUSALLY-SCOPED tiers above and accepts the narrower coverage.

SCOPE: Bash ONLY, not MCP
--------------------------
`require-agent-disclosure.py` covers both the Bash CLI forms and the
`mcp__github__*` comment tools, because a remote/web session has no `gh` at
all. This hook covers Bash only, per the issue's stated trigger surface
("PreToolUse Bash commands matching gh pr comment / gh issue comment /
gh api ...comments"). Extending it to the MCP tools is a real gap for a
remote session and is left for a follow-up rather than folded in here.

WHY THIS INJECTS RATHER THAN BLOCKS
-------------------------------------
Same posture as every sibling in this file's family
(`remind-brief-premises.py`, `flag-uncited-rebuttal.py`,
`require-agent-disclosure.py`): a missed claim is cheap to correct with a
follow-up comment, while a blocked `gh pr comment` interrupts the one action
that makes work visible to other sessions. Emits only `additionalContext`
and a `systemMessage`; no `permissionDecision`.

Fires once per distinct (command, claim-set) per session, via the same
transcript-path-keyed `/tmp` sentinel `remind-brief-premises.py` uses, so a
retried identical command does not nag twice.

Fails OPEN and SILENT: any parse trouble prints nothing at all.

See `hooks/test-flag-uncounted-comment-claims.py` for the fixtures.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))


_LIB = os.path.join(os.path.dirname(HERE), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from sibling import load_sibling
except ImportError as _exc:
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/sibling.py "
          f"({_exc}); running without its sibling hooks", file=sys.stderr)
    load_sibling = None


def _sibling(name, key):
    """Import a hyphenated sibling module, or None (scripts/lib/sibling.py)."""
    return load_sibling(__file__, name, key) if load_sibling else None


_premises = _sibling("remind-brief-premises.py", "_sib_comment_cardinality_premises")
_rebuttal = _sibling("flag-uncited-rebuttal.py", "_sib_comment_cardinality_rebuttal")

# Reused verbatim -- all four are already corpus-agnostic in
# remind-brief-premises.py (they operate on arbitrary text, not on the PATH
# clause), so nothing here re-derives them.
COUNT = getattr(
    _premises, "COUNT",
    r"\d[\d,]*|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
    r"|zero|no",
)
NOT_PLURAL = getattr(_premises, "NOT_PLURAL", {
    "is", "was", "has", "does", "goes", "this", "its", "us", "thus",
    "less", "plus", "yes", "as", "hers", "theirs", "whose",
})
NOT_A_NOUN = getattr(_premises, "NOT_A_NOUN", re.compile(r"[_./\d]"))
DERIVE_ANY = getattr(
    _premises, "DERIVE_ANY",
    re.compile(
        r"\b(?:git\s+)?(?:grep|rg|ag|ack)(?![-\w])|\bsed\s+-n\b|\bwc\s+-"
        r"|\bjq(?![-\w])|\|\s*length\b",
    ),
)
DERIVE_COUNT = getattr(
    _premises, "DERIVE_COUNT",
    re.compile(
        r"\b(?:git\s+)?(?:grep|rg|ag)(?![-\w])\s+(?:-[a-z]*c[a-z]*\b|--count\b)"
        r"|\bwc\s+-[a-z]*l\b|\|\s*wc\b|\|\s*length\b|\bcount\s*\(",
    ),
)
visible_prose = getattr(_premises, "visible_prose", lambda t: t)
code_segments = getattr(_premises, "code_segments", lambda t: [])

# The one piece of real reuse this hook exists to do: reading a comment's
# body off disk (`--body-file`, `-F body=@file`) or out of the command text
# (`--body`, `-f body=...`) for `gh pr comment` / `gh issue comment` /
# `gh api .../comments` and `.../comments/N/replies`. See the module
# docstring's "not reinvented here" section.
parse_comment_post = getattr(_rebuttal, "parse_comment_post", None)

# `gh issue create`, and a `gh api .../issues` call that sends a title.
RX_ISSUE_CREATE = re.compile(
    r"(?:^|[;&|\n])\s*(?:[A-Za-z_]\w*=\S*\s+)*"
    r"gh\s+(?:issue\s+create\b"
    r"|api\b(?=[^;&|\n]*\srepos/[\w.-]+/[\w.-]+/issues(?:\s|$))(?=[^;&|\n]*\stitle=))")


def issue_create_body(command, cwd):
    """The body of the issue this command files, or None."""
    if _rebuttal is None:
        return None
    stripped = _rebuttal.strip_heredocs(command)
    if not RX_ISSUE_CREATE.search(stripped):
        return None
    return _rebuttal.extract_body_text(stripped, cwd)


def premise_claims(body_text, tpath):
    """Unverified claims about this corpus's files, as remind-brief-premises.py finds them.

    Its aggregate kind is left out: that one is about a brief's review history.
    """
    if _premises is None or not body_text:
        return []
    return [(kind, quote) for kind, quote in _premises.evaluate(body_text, tpath)
            if kind != "aggregate"]

# ---------------------------------------------------------------- vocabulary
# Countable, listable ARTIFACTS -- the noun carries the precision burden a
# path anchor carries in remind-brief-premises.py. Deliberately excludes
# generic measure words (minutes, dollars, times, people, days) that would
# fire on ordinary cardinality prose no forge comment needs to re-derive.
# Deliberately EXCLUDES the review-housekeeping words a forge comment uses
# in routine, self-evident summary prose ("found 2 issues", "three commits",
# "fixes one bug") -- an adversarial review of this hook (ai-config#2377
# round 1) measured that vocabulary firing on exactly those two phrasings,
# which is precisely the noise this hook's own docstring says it must not
# create. `issues?`/`prs?`/`pulls?`/`commits?`/`findings?`/`changes?`/
# `edits?`/`fixes?`/`bugs?`/`errors?`/`warnings?`/`rounds?`/`regressions?`
# were all in an earlier version of this list and are gone for that reason.
# What remains is ARTIFACT-enumeration vocabulary: the kind of noun a
# session names when it lists concrete, checkable things (files, scripts,
# skills, tests), not when it summarizes what a review round did.
LISTABLE_NOUN_PATTERN = (
    r"files?|scripts?|lines?|tests?|comments?|mentions?|sites?"
    r"|occurrences?|references?|instances?|entries?|threads?"
    r"|checks?|workflows?|functions?|methods?|classes?|modules?"
    r"|examples?|cases?|items?|rows?|columns?|records?|hooks?"
    r"|skills?|memories?|branches?|repos?|repositories?|places?"
    r"|spots?|locations?|callers?|usages?|matches?|hits?|results?"
)
LISTABLE_NOUN_RE = re.compile(r"(?:" + LISTABLE_NOUN_PATTERN + r")", re.I)

# An identifier- or filename-shaped token: a letter, then at least one
# hyphen/underscore/dot-separated segment. Requiring that separator is what
# keeps this off an ordinary word list ("Addressed, Rebutted, or Deferred"
# has no such token), while still matching `cycle-charge-flee`, `foo.gd`,
# `some_script`.
TOKEN = r"[A-Za-z][A-Za-z0-9]*(?:[-_.][A-Za-z0-9]+)+"

# A path SEGMENT that may itself be bare (no internal hyphen/underscore/dot
# at all) -- deliberately looser than `TOKEN`, which requires at least one
# such separator. Defined here, above `ENUM_RE`, because both the
# enumeration ITEM grammar (`PATH_TOKEN`, next) and the dangling-`/`
# continuation shape (`CONTINUATION_RE`, further down) are built from it.
_BARE_SEGMENT = r"[A-Za-z][A-Za-z0-9]*(?:[-_.][A-Za-z0-9]+)*"

# A path segment in a position where a digit may lead it -- an issue or run
# number, a year, a version directory (`.../issues/1148`, `.../runs/3139`).
# Only ever used AFTER the mandatory `TOKEN`, never before it, so no item
# can begin with a bare number and ordinary numeric prose ("files 3/4 done",
# "v1/v2") still matches nothing.
_NUMBERED_SEGMENT = r"[A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*"

# One ENUMERATION ITEM: a `/`-joined path whose segments may be BARE, as
# long as AT LEAST ONE segment is `TOKEN`-shaped (ai-config#2404).
#
# `TOKEN` alone required EVERY segment of a slash-joined citation to carry
# its own internal hyphen/underscore/dot, so a real path with one bare
# segment anywhere -- `ai-config/memories/tools.md`, `Support/glab-cli/
# config.yml`, `Morrison-Lab/gha`, `tests/testthat.R` -- could never be
# parsed as one enumeration item at all. The match truncated at the segment
# before the bare one (or, when the bare segment led, never started), and
# every recalled identifier after it fell outside the match, so a mixed
# list (one real citation plus recalled bare identifiers -- the founding
# incident's own composite shape) went silently unflagged. That is the
# false-negative family ai-config#2404 was filed for, and the reason it
# stayed open for a dedicated pass: the naive fix is to let a bare word be
# an item, which throws away the precision mechanism entirely.
#
# The precision mechanism is preserved here rather than traded away. Bare
# segments are admitted only BESIDE a still-mandatory `TOKEN`-shaped one,
# so an item cannot be built from bare words alone: "Addressed, Rebutted,
# or Deferred" matches nothing, and neither does an ordinary prose slash
# pair (`and/or`, `CI/CD`, `input/output`) or a two-segment all-bare
# directory (`shared/workflow`). What changes is only WHERE the
# separator has to sit -- somewhere in the item, rather than in every
# segment of it.
#
# Both hop counts are bounded at 8 rather than left unbounded. A `/` can be
# read either as an item's own segment separator or as the list separator
# between two items, so an unbounded chain of slashes admits exponentially
# many parses of one failing span, per
# `shared/coding/regex-backtracking-pitfalls.md`. No real citation
# approaches nine hops on either side.
#
# Scoped to the INLINE route (`ENUM_RE`) only. `BULLET_TOKEN_RE` still
# builds its per-item capture from `TOKEN`, deliberately: widening it there
# would fold a bare trailing segment into the capture and hand the
# following bare `/` to `_bullet_dangling_extends`, re-opening the round-11
# regression that function exists to prevent (see its docstring). The
# bulleted counterpart of this miss stays pinned as
# `BULLETED_ACCEPTED_MISS_BARE_WORD_LEADING_SEGMENT_TWO_ITEM`, still under
# ai-config#2404.
PATH_TOKEN = (
    rf"(?:{_BARE_SEGMENT}/){{0,8}}{TOKEN}(?:/{_NUMBERED_SEGMENT}){{0,8}}"
)

PATH_TOKEN_RE = re.compile(PATH_TOKEN)

# A path segment carrying no internal hyphen/underscore/dot of its own.
ONLY_BARE_SEGMENT_RE = re.compile(r"(?:^|/)[A-Za-z][A-Za-z0-9]*(?=/|$)")

# What separates two ITEMS of a hand-typed list, now that an item can carry
# its own internal `/`. A comma always separates -- no path contains one.
# A `/` separates ONLY when whitespace sits on one side of it; an unspaced
# `/` is path structure, since no path segment contains a space and no
# hand-typed list of this corpus's own writing omits the spaces
# ("`cycle-charge-flee` / `interval-labels` / ..." is the incident's own
# shape). The leading `/?` is route 6's dangling-directory absorption
# (`codex-skills/pre-push-review/, cycle-charge-flee`) and is unchanged.
#
# The previous separator accepted a bare unspaced `/`, which is what let a
# lone path citation read as a multi-item list whenever it had no extension
# to be recognized by -- `Morrison-Lab/gha/antigravity-review` split into
# three "items" and fired. A two-sided sweep over 3441 path-like strings
# harvested from this repo's own `shared/`, `skills/` and `memories/` prose,
# each embedded in four single-citation review-comment frames, measured
# 1572 such false positives before this change and 0 after, while the mixed
# citation-plus-identifier frame this hook exists for gained 1293
# detections and lost 7 (all of them harvest artifacts -- a captured
# trailing `.`, an ellipsis, a dot-led `.github` segment).
ENUM_SEPARATOR = r"\s*/?(?:,|(?<=\s)/|/(?=\s))\s*"

# CARDINALITY: `\bCOUNT [ \t]+ (bounded gap) PLURAL_LISTABLE_NOUN\b`. Two
# fixes layered on top of each other, both found by adversarial review of
# this hook (ai-config#2377), and the second is a direct side effect of the
# first.
#
# Round 1: with a lazy `{0,2}?` WORD-counted gap and an unconstrained noun
# group, the engine accepted the very first word it tried (zero gap) without
# ever needing to look further, so a real match like "18 new files" was
# never reached -- "new" satisfied an unconstrained noun group and the match
# returned before "files" was ever examined. Requiring the noun to end in
# `s` INSIDE the group itself (rather than filtering afterward) is what
# forces the engine to keep expanding the gap until it actually finds a
# plural word, mirroring remind-brief-premises.py's `plural_after`.
#
# Round 2: making the gap backtrack at all is what exposed a second bug --
# a WORD-counted gap (`(?:[\w./-]+\s+){0,2}?`) has no sense of a sentence or
# paragraph boundary, so once it needs to search past the first word, it
# happily walks straight through a period or a newline to find a plural noun
# in an ENTIRELY DIFFERENT SENTENCE: "Reviewed PR 12 on GitHub. Scripts
# still need work" matched "12 on GitHub. Scripts" as one claim, and
# "Filed as issue 5 in Slack.\nResults are pending" matched "5 in Slack.
# Results" -- both real review-comment phrasing, not contrived corpus text.
# `ENUM_RE` already had this guard (`[^\n.:]`) from round 1; this regex did
# not, because round 1's own bug happened to make the gap unreachable in
# practice. Switching from a word-counted gap to a CHARACTER-bounded one
# excluding newline/period/colon -- the same shape `ENUM_RE` uses -- closes
# both the sentence-crossing and paragraph-crossing cases at once: neither
# character can ever appear inside the gap, so the match simply fails
# rather than reaching into the next sentence.
#
# `CARDINALITY_COUNT` below is `COUNT` minus the word "no", found while
# verifying the ENUM_RE fix for ai-config#2377 round 2 against the review's
# own repro sentence: "No occurrences found in skills/select-model/SKILL.md"
# still fired a `('cardinality', 'No occurrences')` claim after the
# enumeration half was fixed, because `COUNT` (imported from
# remind-brief-premises.py, where it is correctly generic) treats "no" as a
# numeral alongside "zero". "No occurrences", "no matches", "no dead
# branches" are negations -- ordinary review-comment hedging, not a specific
# derived count someone could have gotten wrong -- and they are extremely
# common phrasing, which is exactly the erosion-of-trust risk the review
# comment itself named. "zero" is kept: it is unambiguous ("zero files
# remain" is a real, checkable count) in a way the negation particle "no" is
# not. This is a LOCAL exclusion, not a change to the shared `COUNT`
# constant -- `remind-brief-premises.py`'s own Agent-brief use of "no" is a
# different population (a brief instructing an agent, not review-comment
# prose) and is out of scope for this hook's fix.
# The number words run to `hundred`, not to `twelve`, but the two halves of
# that range are included on different grounds, and only the first half has
# the obvious argument behind it. For the teens and the tens, a spelled-out
# number is if anything a stronger signal than a digit run: prose spells out
# a count someone holds in mind and writes digits for one they just read off
# a command. `hundred` is the exception to that, and it is the weaker
# addition: it is the one vocabulary word that is overwhelmingly approximate
# in ordinary prose (`a few hundred lines up`), so it buys recall at a real
# cost in precision, and one of the three bodies this widening newly flags in
# this repository is exactly that phrasing. What settles `hundred` is the
# corpus measurement below, never the spelled-out-means-counted argument,
# which does not reach it.
#
# The widening's founding anecdote does NOT support it, and saying so is the
# point of writing it down. "Fourteen such references remain in text at this
# head" -- a real miscount, whose true figure was 23 -- did match nothing
# while the vocabulary stopped at twelve. But it was posted as a PULL-REQUEST
# BODY, and this hook watches comment bodies only: measured 2026-09-23,
# `gh pr create --body` and `gh issue create --body` carrying that sentence
# each yield `[]` from `evaluate()`, where the `gh pr comment` and
# `gh issue comment` forms yield a cardinality claim. It also carried its own
# deriving command, which `_derived_in_body(body, need_count=True)`
# discharges. So the widening would not have caught it twice over, and the
# case for the widening rests on the corpus measurement below rather than on
# that sentence. (The PR/issue-body surface was built and reverted
# separately; ai-config#3900 carries it.)
#
# `scripts/measure-cardinality-vocabulary.py` is the instrument, and its own
# module docstring owns the reading: what the refusals are, what the script
# measures instead of what the hook warns, and what each gained and lost
# claim actually is. Restating any of that here is what let two copies drift
# apart inside a single commit, which is the argument for keeping one.
#
# The one fact the widening rests on, which the script derives and reports:
# the flagged body set MOVED rather than merely growing in claim count, and
# the claims gained include counts of things rather than only positional line
# references. Run the script for the figures; it prints them, and this comment
# deliberately does not, because the copy that used to sit here is what drifted.
#
# An earlier revision of this comment read "the same 54 of 111 bodies",
# measured at that same ref from a SHALLOW clone carrying a small fraction of
# the multi-line bodies the complete history holds -- a fragment whose own
# depth is unrecoverable. `git log`
# reports a grafted fragment with no warning and exits 0, so the figures were
# true statements about a history nobody chose, and they inverted the
# conclusion. The script now refuses a shallow clone.
#
# Nothing runs that script automatically. It is a re-derivation to run by hand
# when this comment's figures are in question or the vocabulary changes again,
# not a check to read as green: when the body set moves, the script's own
# failure message asks for a human reading rather than announcing a verdict,
# so a CI step would go red the first time the hook legitimately caught
# something new.
#
# A tens word joined by a hyphen to a ones word is one count, so the compound
# needs its own alternative: without it the pattern fails on "Twenty-", which
# requires whitespace after the count, restarts at the next word boundary, and
# quotes "three files" out of "Twenty-three files" -- a surfaced figure the
# author never wrote.
#
# Its POSITION in the alternation is readability rather than correctness, which
# a mutation measured rather than reasoned: moving it after the bare ones words
# keeps both compound cases green, because Python backtracks within the group
# at one start position rather than committing to the first alternative that
# begins to match.
#
# A HEDGED count is still flagged, and that is a known cost rather than a
# decision this vocabulary made. "Roughly ten files were touched" and "About
# three scripts remain" each yield a cardinality claim, because
# `CARDINALITY_RE` begins its match at the count itself and never reads the
# word before it. It predates the widening rather than following from it --
# measured 2026-09-23, the pre-widening vocabulary flags both identically,
# since `ten` and `three` were always in it -- so narrowing `hundred` back
# would not recover either.
#
# `Twenty-odd files` matches nothing, and the HYPHEN is why. The compound
# alternative admits only a tens word joined to a ones word, and `odd` is not
# one, so the pattern rejects that string for the same reason it would reject
# `Twenty-purple files`. Nothing in the pattern recognises an approximation.
# `hooks/test-flag-uncounted-comment-claims.py` pins the OUTCOME, which is
# worth pinning, and its own comment now says so in those terms: an earlier
# revision of it read a designed hedge exemption into the outcome, and the
# comment refutes that reading rather than carrying it. ai-config#3907
# measures both halves of the refutation.
#
# The cost also runs the OPPOSITE way from the `no` exclusion above, which is
# what makes the analogy wrong rather than merely loose. Quoting #3907:
# "Over-exempting is the expensive direction here for the opposite reason it
# usually is: the hook's whole purpose is catching a figure nobody counted,
# and 'roughly' is exactly what an author writes when they did not count."
# So flagging a hedged count is the safe direction, and exempting one is what
# would cost the recall this hook exists for.
#
# The widening raises those stakes, for the reason already given above:
# `hundred` is the vocabulary's one overwhelmingly approximate word.
# #3907 adds that this repository's history carries no such phrasing, and
# that aside is wrong.
# Measured 2026-09-23 over the 2753 commit bodies at `origin/main`,
# five carry `a hundred`, `several hundred` or `a few hundred`, and two of
# those yield a `hundred` claim. One is `documented a few hundred lines up`,
# which is one of the THREE bodies the widening newly flags -- so the corpus
# carries the false positive #3907 expected to be absent, and it is a third
# of the measured set change. The other (`a hundred and fifty lines`) sits in
# a body the narrow vocabulary already flagged, so the body-set instrument is
# silent about it, which is what #3907's second clause describes. The aside
# is consistent with a shallow-clone measurement: the `a few hundred` body
# sits 1889 commits deep, far outside the fragment this checkout carried
# before `git fetch --unshallow`, which held 111 of the 2539 multi-line
# bodies and is reproduced by a 119-commit log-order prefix.
#
# #3907's candidate fix is a negative lookbehind over a closed set of lead-ins
# (`about`, `roughly`, `around`, `nearly`, `some`, `several`, `a few`). Its
# own stated trap is that the lead-in is not always adjacent, and
# `Roughly a hundred files` still flags today (measured), so a fixed-width
# lookbehind misses the article case.
CARDINALITY_TENS = r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
CARDINALITY_ONES = r"one|two|three|four|five|six|seven|eight|nine"
CARDINALITY_COUNT = (
    rf"\d[\d,]*|(?:{CARDINALITY_TENS})-(?:{CARDINALITY_ONES})"
    rf"|{CARDINALITY_ONES}|ten|eleven|twelve"
    r"|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen"
    rf"|{CARDINALITY_TENS}|hundred"
    r"|zero"
)
CARDINALITY_RE = re.compile(
    rf"\b({CARDINALITY_COUNT})\b[ \t]+[^\n.:]{{0,24}}?([A-Za-z][\w-]*s)\b", re.I,
)

# ENUMERATION: a listable noun, an optional short gap (never crossing a
# sentence boundary) and optional colon, then >=2 TOKENs joined by `/` or `,`.
#
# `(?![-_./])` immediately after the noun is load-bearing, not decorative:
# without it, a corpus path whose own segments happen to contain hyphens --
# `skills/select-model/SKILL.md`, this repo's own standard citation shape --
# reads as "skills" (the noun, taken straight from the path) followed by a
# two-item `/`-joined list ("select-model", "SKILL.md"). A narrower `(?!/)`
# is not enough on its own: a listable noun that is itself the FIRST
# hyphenated segment of a longer compound identifier (`checks?` matching
# "check" inside `check-open-prs-before-duplicating`) reads the rest of that
# same identifier as a `/`-joined list the same way. Requiring the noun be
# followed by neither a path separator NOR a hyphen/underscore/dot is what
# tells a single identifier's own internal structure apart from a hand-typed
# list of SEVERAL identifiers, without giving up the "no explicit numeral
# needed" case the incident's own wrong claim used -- a real list still
# needs only a colon or a space between the noun and its items, never a
# hyphen glued straight onto the noun. Measured in an adversarial review of
# this hook (ai-config#2377 round 1): the unguarded pattern matched 43% of
# this repo's own shared/**/*.md + skills/**/*.md files, the large majority
# of them exactly this class of false positive.
#
# That guard only protects the position IMMEDIATELY after the matched noun,
# and a DIFFERENT listable noun earlier in the same sentence still reaches
# the same false positive by a different route: the gap's own character
# class allowed `/`, so it could swallow an entire BARE directory segment
# (one with no internal hyphen/underscore/dot of its own -- "skills", not
# "select-model") plus its trailing slash, and resume the token-list match
# mid-path. "No occurrences found in skills/select-model/SKILL.md" matched
# noun "occurrences" (correctly passing the post-noun lookahead, since it is
# followed by a space) with a gap of "found in skills/" that swallowed the
# slash itself, so the token list started at "select-model/SKILL.md" -- a
# single-file citation misread as a two-item list. Found in an adversarial
# review of this hook (ai-config#2377 round 2), reproduced with
# `find_claims('No occurrences found in skills/select-model/SKILL.md after
# the fix.')`. Excluding `/` from the gap's own character class closes this:
# a real enumeration's gap is prose ("are:", "found in the"), never the
# list's own separator, so a gap that would need to cross a `/` to reach a
# token list is exactly the "this is a path, not a hand-typed list" signal
# -- and `skills`, tried as its own noun candidate once the gap can no
# longer swallow it, fails the SAME `(?![-_./])` lookahead that was already
# guarding this case directly.
#
# THE PATH-VS-LIST GRAMMAR CLASS -- TEN ROUTES ACROSS TEN REVIEW ROUNDS
# (EIGHT FIXED, TWO PRE-DISPOSITIONED -- SEE THE STANDING STATEMENT BELOW).
# Route 10 is OUT OF CLASS (a plain false positive in the bulleted-list
# path, not a coincidental-slash-continuation variant) and was fixed, not
# pre-dispositioned -- see its own entry below for why it stayed in scope.
# Renamed from "false-positive class" once route 6 found the mirror-image
# failure: the SAME underlying confusion -- `TOKEN` cannot tell "one file's
# own path, N directory segments then a filename" from "several hand-typed
# identifiers joined by `/`", because both are letters, hyphens, and dots
# joined by a slash -- produces an over-broad match in one direction
# (routes 1-5, false positives) and a match that stops too soon in the
# other (routes 6-9, false negatives). Routes 1-2 are about WHERE the match
# starts (the noun); routes 3-5 are about WHAT the captured list's items
# look like, and after the third one of THOSE the fix stopped being "count
# separators and items harder" and became a CLASS BOUNDARY, drawn once in
# `looks_like_one_path()` below rather than re-derived per shape:
#   1. The NOUN itself sits directly against the path with no separator
#      (`skills/select-model/SKILL.md` reading "skills" as the noun). Closed
#      by the `(?![-_./])` lookahead right after the noun, above.
#   2. A DIFFERENT, earlier noun's gap swallows a bare (non-hyphenated)
#      directory segment plus its slash, resuming the match mid-path
#      ("No occurrences found in skills/..."). Closed by excluding `/` from
#      the gap's own character class, above.
#   3. The path's OWN two segments are independently hyphen/dot-shaped
#      (`ai-config/claude-hook-adapter.py`, `local-bin/encrypt-gh-token.sh`)
#      and satisfy `TOKEN` on BOTH sides with no gap involved at all --
#      "No hits found in local-bin/encrypt-gh-token.sh" matches the noun
#      immediately adjacent, using neither of the tricks routes 1 and 2
#      closed. A three-or-more-segment version of the same thing
#      (`codex-skills/pre-push-review/SKILL.md`) was a fourth, narrower
#      route past an early exactly-two-item version of this same fix.
#   5. TWO SEPARATE path citations, joined by a COMMA
#      (`ai-config/claude-hook-adapter.py, local-bin/encrypt-gh-token.sh`),
#      each independently hyphen/dot-shaped and each containing its own
#      internal `/`. Every earlier fix for routes 3-4 keyed on "every
#      separator in the whole span is `/`" -- correct for ONE path split
#      into segments, wrong the moment TWO citations are cited together
#      with the ordinary English list separator.
#
# DESIGN DECISION (ai-config#2386 review round 5): patching route 5 the same
# way as routes 3-4 -- special-casing "a `,` may join two all-`/` runs" --
# would be a SIXTH regex-shaped patch on a problem that has now produced a
# new shape in three consecutive rounds. Five rounds hitting one grammar is
# itself the signal: the level `looks_like_one_path()` was operating at
# (count separators, count items, ask whether the SPAN look like a path) is
# the wrong level. The level that actually settles it is the ITEM: an
# extension-terminated, SLASH-CONTAINING token is citation-shaped, full
# stop, independent of how many of them appear or what joins them. A list
# whose items are ALL citation-shaped this way is a list of citations, never
# a hand-typed enumeration of identifiers -- so `looks_like_one_path()` now
# classifies the captured span by splitting on `,` FIRST (the one separator
# that is never itself part of a real path) and asking whether every
# resulting piece looks like one citation, rather than asking whether the
# WHOLE span does.
#
# This trades away real coverage, and the trade is deliberate rather than
# incidental: a genuine hand-typed enumeration of several FULL paths
# (`the affected files: scripts/alpha.py, scripts/beta.py, scripts/gamma.py`)
# now goes UNDETECTED as an enumeration claim. That is accepted because the
# guard's actual purpose is catching a RECALLED-NOT-DERIVED population
# claim, and a population claim about files essentially always carries an
# explicit count somewhere nearby ("the 3 affected files ...") -- which
# `CARDINALITY_RE` still catches, unaffected by any of this. What
# `ENUM_RE`/`looks_like_one_path()` give up is narrower: an enumeration with
# NO accompanying count, where every item is independently a real path
# citation. The original incident this hook exists for was never that shape
# -- its wrong claim named bare SCRIPT IDENTIFIERS (`cycle-charge-flee`,
# `interval-labels`, ...), not full paths with directories and extensions --
# so this class boundary does not weaken the one case the hook was built to
# catch. A bare identifier list, with or without a count, stays fully
# covered; a list of concrete path citations, which is closer to a
# reference than to a recalled population, stops being treated as one.
#
# No regex lookahead placed near the noun can close routes 3-5 -- the noun
# is not even adjacent to the part that is wrong -- which is why all three
# are closed downstream, by inspecting the captured list's own items in
# `looks_like_one_path()`, rather than by tightening the match itself.
#
#   6. A FALSE NEGATIVE, the first one in this class -- every route above is
#      an over-broad match; this one is a match that stops too SOON. `TOKEN`
#      cannot end on a bare trailing `/`, so when a directory citation
#      (`codex-skills/pre-push-review/`) sits BEFORE a comma in the middle
#      of a real enumeration, the token-list clause has no way to consume
#      that trailing slash and simply stops there -- the comma, and every
#      recalled identifier after it, fall completely outside the match.
#      "The fingerprinted scripts: codex-skills/pre-push-review/,
#      cycle-charge-flee, interval-labels." -- the exact composite shape
#      (one genuine citation, prefixed to a recalled list) the founding
#      incident itself used -- went entirely undetected: `find_claims`
#      returned `[]`, not a suppressed enumeration claim but no match at
#      all. `looks_like_citation`'s own per-item design was never the
#      problem here (a mixed list correctly fires once it reaches the
#      classifier, since not every piece is citation-shaped) -- the bug is
#      UPSTREAM, in the matcher, which never handed the classifier the full
#      span to classify. Closed by letting the token-list clause's own
#      separator optionally absorb a dangling `/` immediately before the
#      real `,`-or-`/` separator (`\s*/?(?:,|/)\s*` in place of
#      `\s*(?:,|/)\s*`), so a trailing-slash directory mid-list no longer
#      terminates the match -- it terminates the SAME way an ordinary
#      2-segment path already does when nothing valid follows it (via the
#      existing `trailing_char` fallback), but now the parser can also walk
#      past it when there IS something valid after, exactly as it already
#      does past an ordinary `,` or `/` between any other two items.
#
#      Verifying route 6 with an adversarial derivation swept up an ADJACENT
#      false positive, from a DIFFERENT, PRE-EXISTING cause: `TOKEN` has
#      always required every path SEGMENT to itself carry an internal
#      hyphen/underscore/dot, so a real citation whose own middle segment is
#      a bare word (`ai-config/memories/tools.md` -- "memories" has none)
#      truncates the match early, the same shape as route 6 but for a
#      different reason `TOKEN` itself cannot fix without giving up the
#      precision that keeps ordinary prose off this list entirely. The
#      truncated fragment left behind (bare `"ai-config"`, immediately
#      followed by the unconsumed `/memories/tools.md`) was being read as a
#      plain identifier rather than as the start of a cut-short citation.
#      Closed in `looks_like_citation()` by checking `trailing_char` BEFORE
#      requiring an internal `/` in the piece itself -- see that function's
#      own docstring. The underlying limitation (a bare-segment path is
#      never detected as an enumeration ITEM at all, so a real citation
#      shaped that way still goes unflagged when mixed with recalled
#      identifiers) was tracked separately as ai-config#2404, on the
#      grounds that fixing it means widening `TOKEN` -- a materially
#      larger and riskier change than anything routes 1-6 needed, and one
#      that belonged in its own design pass. That pass is route 11 below.
#
#   7. Route 6's own `trailing_char` fix was ITSELF too coarse: it treated
#      ANY `/` sitting immediately after the match as proof the preceding
#      item was a citation, with no regard for what followed that `/`. A
#      bare recalled identifier immediately followed by a coincidental,
#      UNRELATED `/`-suffix (a date, `cycle-charge-flee/2026`; a branch
#      name, `cycle-charge-flee/main`) got silently promoted to "citation"
#      and the whole mixed list -- the founding incident's own composite
#      shape -- went undetected. This is the identical LOCAL SHAPE as route
#      6's own fix target (a bare piece, no internal `/`, immediately
#      followed by another `/`): `ai-config` before `/memories/tools.md`
#      and `cycle-charge-flee` before `/2026` are LEXICALLY INDISTINGUISHABLE
#      from a single character of lookahead, which is why naively requiring
#      an internal `/` before `trailing_char` can apply (the reviewer's own
#      first-pass suggestion) would have REOPENED route 6's fix rather than
#      closing route 7 -- the two bugs cannot both be fixed by a piece-and-
#      one-character heuristic. What distinguishes them is what comes AFTER
#      the dangling `/`: `/memories/tools.md` is entirely `/`-segments
#      (however bare) that eventually resolve to a real extension; `/2026`
#      is not even segment-shaped (no path segment, bare or not, starts
#      with a digit); `/main` IS segment-shaped but resolves to neither an
#      extension nor a bare trailing `/`. Closed by widening `trailing_char`
#      into a bounded, whitespace-terminated CONTINUATION and classifying
#      it with `looks_like_path_continuation()` rather than a single
#      character -- see that function and `looks_like_citation()` for the
#      full mechanism.
#
#      SEVEN ROUNDS ON ONE GRAMMAR is the signal a structural rewrite --
#      not another item on this list -- deserves serious consideration
#      before shipping an eighth special case, and it was: a PRE-PASS that
#      scans raw prose for citation-shaped spans and replaces each with a
#      placeholder BEFORE `ENUM_RE` ever runs, so the citation grammar and
#      the list grammar never share a match to disagree about. Rejected,
#      not out of caution but because it does not actually buy what it
#      promises: `ai-config/memories/tools.md`'s own bare "memories"
#      segment defeats a PRE-PASS SCAN exactly the way it defeats `TOKEN`
#      inside `ENUM_RE` -- the scan cannot find "ai-config/memories/tools.md"
#      as one span either, so it would mask nothing, and the identical
#      truncated-fragment ambiguity resurfaces one layer up, needing the
#      SAME continuation-lookahead refinement to resolve. A pre-pass would
#      ALSO have reopened a NEW risk this design avoids: masking a long
#      citation down to a short placeholder can shrink the distance between
#      an unrelated COUNT and a distant noun below `CARDINALITY_RE`'s/
#      `ENUM_RE`'s own 24-character gap bounds, manufacturing cardinality
#      false positives that do not exist in the unmasked text. Given the
#      fix needed is the SAME either way, the narrow, already-reviewed
#      `looks_like_citation`/`looks_like_one_path` apparatus was extended
#      in place rather than rewritten wholesale seven rounds into this PR.
#      A genuinely NEW route 8 would need a shape none of the seven routes
#      or this analysis anticipated; testing "all orderings" for route 7
#      (see `COINCIDENTAL_SLASH_ITEM_FIRST_MUST_FIRE` in the test suite,
#      an accepted miss then and a positive fixture since route 11)
#      found exactly one more residual, and it traces to ai-config#2404's
#      ALREADY-TRACKED limitation (a coincidental-slash identifier as the
#      very FIRST list item defeats the token-list clause's own SEPARATOR,
#      a different mechanism than `trailing_char`/`continuation`), not to a
#      new, unrelated route.
#
#   8. Originally believed to be `looks_like_path_continuation()`'s
#      extension check confusing a real file extension with a version-
#      number tail (`feature/v2.1`), and pinned/named that way at first.
#      CORRECTED in round 10 (ai-config#2386, comment 5436484201): for the
#      two originally-pinned repro sentences, `local-bin/encrypt-gh-
#      token.sh` already self-satisfies `ENUM_RE`'s own `{1,}` minimum on
#      its two hyphenated segments, so the match ends at the following
#      comma and `feature/v2.1` is never reached at all --
#      `looks_like_path_continuation()`/`PATH_EXTENSION_RE` are NEVER
#      INVOKED for them. The true mechanism is `TOKEN` truncation at the
#      plain word "feature" (no internal separator of its own) -- the SAME
#      ai-config#2404 family as the coincidental-slash-item-first residual
#      above, confirmed by reproducing the identical silence with the
#      version suffix removed entirely. Renamed to
#      `ACCEPTED_MISS_BARE_WORD_TRUNCATION_*` to match, and renamed once
#      more by route 11 below, which fixed the 3-item one outright and
#      moved the 2-item one into the extension-vs-version residual.
#      The extension-vs-version-tail confusion this route was ORIGINALLY
#      named for is still real, just reachable through a different shape
#      (a coincidental item whose OWN leading segment is independently
#      `TOKEN`-shaped, so it joins the main match directly rather than
#      via `continuation` at all) -- pinned separately as
#      `ACCEPTED_MISS_GENUINE_EXTENSION_VS_VERSION_TWO_ITEM`. Both remain
#      PINNED AS ACCEPTED RESIDUALS, not fixed with a ninth predicate; the
#      lesson for future editors is to verify which code path a repro
#      actually reaches (as this correction did) before naming a fixture
#      after an assumed mechanism.
#   9. `looks_like_path_continuation()`'s OTHER branch --
#      `continuation.endswith("/")`, untouched by routes 7-8 -- has the same
#      gap: ANY coincidental continuation ending in a bare trailing `/`
#      (`cycle-charge-flee/main/`, `cycle-charge-flee/v2/`) is unconditionally
#      read as a directory citation, with nothing requiring the segment
#      itself to be meaningfully path-like. Scoped to exactly the 2-item
#      case, same as routes 6-8: a 3rd bare item elsewhere in the list still
#      independently fails the citation test, so `looks_like_one_path`'s
#      `all()` still returns `False` and the claim fires -- masked there,
#      not fixed. PINNED AS AN ACCEPTED RESIDUAL
#      (`ACCEPTED_MISS_TRAILING_SLASH_SUFFIX_*`), not fixed.
#
# STANDING PRE-DISPOSITION (ai-config#2386 review round 9, generalizing
# rounds 8-9's own per-instance decisions into a rule): routes 8 and 9 are
# not the last two coincidental-slash-continuation shapes `TOKEN`'s design
# admits -- they are two DEMONSTRATED instances of an open-ended class
# (`looks_like_path_continuation()` classifying a bounded, hand-derived
# regex shape can never enumerate every string a coincidental `/`-suffix in
# ordinary English prose might take). Nine review rounds establishing that
# pattern twice in a row is itself the evidence, not a coincidence to
# re-litigate a tenth time. ANY future coincidental-slash-continuation shape
# found reachable through this mechanism -- version suffixes, bare trailing
# slashes, or a shape not yet enumerated here -- is THEREFORE a
# PRE-DISPOSITIONED accepted residual of this hook's warn-only, fail-open
# design, exactly like routes 8 and 9, without needing its own round of
# review to establish that disposition fresh. `ai-config#2404` is the
# single tracked home for any future narrowing work across this entire
# class (routes 8, 9, and whatever comes after) -- add a new variant there
# rather than opening a new issue. A future review round that finds another
# member of this class should CITE THIS BLOCK rather than reopening the
# fix-vs-accept question; a pinned regression fixture for any newly
# DEMONSTRATED instance is still welcome, purely as documentation of what
# was checked, but is not a precondition for treating the class itself as
# already disposed of.
#
#   10. OUT OF CLASS, and FIXED rather than pre-dispositioned (ai-config#2386
#       review round 10, comment 5436484201): the bulleted-list enumeration
#       loop (`ENUM_BULLET_RE`/`BULLET_TOKEN_RE`, below) never called
#       `looks_like_one_path()` at all, so a bulleted list of genuine path
#       citations fired unfiltered -- the exact false-positive shape routes
#       1-5 spent five rounds closing for the INLINE form, just never
#       mirrored onto the bullet path when it was added. This is not a
#       member of the coincidental-slash-continuation class the standing
#       pre-disposition above covers: that class is about
#       `looks_like_path_continuation()` misclassifying WHAT a dangling `/`
#       continues into; this was a code path performing NO citation
#       classification whatsoever, and a false POSITIVE besides -- wrong
#       nags are what get a warn-only hook unregistered, which is why this
#       stayed in scope despite the standing pre-disposition covering
#       everything else found this round. Fixed by widening
#       `BULLET_TOKEN_RE` to capture each bullet's FULL multi-segment item
#       (not just its leading hyphen-segment) and filtering the joined
#       result through the same `looks_like_one_path()` the inline path
#       already uses, rather than inventing a second, bullet-specific
#       classifier.
#
#   11. THE ROOT LIMITATION ITSELF, closed at last (ai-config#2404, filed
#       out of round 6 and left open for a dedicated design pass). Every
#       false negative above traces back to one property of `TOKEN`: it
#       required EVERY segment of a slash-joined citation to carry its own
#       internal hyphen/underscore/dot, so a real path with a single bare
#       segment anywhere in it (`ai-config/memories/tools.md`,
#       `Support/glab-cli/config.yml`, `Morrison-Lab/gha`,
#       `tests/testthat.R`) could not be parsed as one enumeration ITEM at
#       all -- the match truncated at the segment before the bare one, or
#       never started when the bare segment led, and every recalled
#       identifier after it fell outside the match. Closed by `PATH_TOKEN`
#       (defined beside `TOKEN` above), which `ENUM_RE` now builds its
#       items from: bare segments are admitted BEFORE and AFTER a still-
#       mandatory `TOKEN`-shaped one, so the separator requirement moves
#       from every segment to somewhere in the item. That is what keeps
#       this from being the naive widening the issue warned against -- an
#       all-bare span (`shared/workflow`, `and/or`, `CI/CD`) still matches
#       nothing, so ordinary prose stays off `ENUM_RE` exactly as before.
#       Two consequences for the fixtures above: the 3-item bare-word
#       truncation miss is FIXED (renamed
#       `BARE_SEGMENT_PATH_MIXED_THREE_ITEM_MUST_FIRE`), and its 2-item
#       sibling stays silent for a DIFFERENT reason now that the item
#       parses in full -- `v2.1` satisfies `PATH_EXTENSION_RE` -- so it is
#       renamed `ACCEPTED_MISS_VERSION_TAIL_BARE_LEADING_SEGMENT_TWO_ITEM`
#       and joins route 8's genuine extension-vs-version residual rather
#       than this one. Scoped to the inline route: `BULLET_TOKEN_RE` still
#       builds from `TOKEN`, for the reason given at `PATH_TOKEN`, so
#       `BULLETED_ACCEPTED_MISS_BARE_WORD_LEADING_SEGMENT_TWO_ITEM` stays
#       pinned and ai-config#2404 stays open for it.
#
#       WIDENING THE ITEM FORCED TIGHTENING THE SEPARATOR, and shipping
#       only the first half would have been a net loss. Once an item can
#       carry bare segments, a lone extension-less path citation
#       (`Morrison-Lab/gha/antigravity-review`) is indistinguishable from
#       a `/`-joined list of two, so it fired -- a WRONG NAG, the failure
#       direction route 10 says stays in scope however far the standing
#       pre-disposition reaches. `ENUM_SEPARATOR` (beside `PATH_TOKEN`)
#       answers it by reading an unspaced `/` as path structure and only a
#       comma, or a `/` with whitespace beside it, as a list separator.
#       That also retires the SAME false positive for all-hyphenated
#       extension-less paths, which predates this change: measured over
#       3441 harvested path strings, 1572 single-citation false positives
#       before and 0 after. Both halves are pinned --
#       `BARE_*_SEGMENT_MIXED_LIST` for the widening,
#       `EXTENSION_LESS_*_MUST_NOT_FIRE` for the tightening -- and route
#       7's own coincidental-slash-item-first residual
#       (`COINCIDENTAL_SLASH_ITEM_FIRST_MUST_FIRE`) is fixed in passing,
#       since `_NUMBERED_SEGMENT` lets the item absorb the `/2026` that
#       used to strand the rest of the list outside the match.
ENUM_RE = re.compile(
    rf"\b(?:{LISTABLE_NOUN_PATTERN})\b(?![-_./])[^\n.:/]{{0,24}}?:?\s*"
    rf"({PATH_TOKEN}(?:{ENUM_SEPARATOR}{PATH_TOKEN}){{1,}})",
    re.I,
)

# Splits a captured token-list group on COMMAS ONLY, never on `/`. This is
# the round-5 design decision itself, mechanically: a `,` is never part of a
# real path, so it is the one separator safe to split on FIRST, before
# asking what each resulting piece looks like. A piece may still contain
# its own internal `/`-joined segments (a real path's own structure), which
# `looks_like_citation` below inspects on its own terms.
COMMA_SPLIT_RE = re.compile(r"\s*,\s*")

# The "this is a FILENAME" signal when an item ends in an extension-shaped
# suffix, per `looks_like_citation` below.
#
# GENERIC, not a curated extension list. An earlier version enumerated
# specific extensions (`.py`, `.md`, `.sh`, ...), and an adversarial sweep
# for ai-config#2386 round 5 -- deriving 600+ real path-like strings from
# this repo's own `*.md`/`*.qmd` files and stress-testing `find_claims`
# against each -- found dozens of real citations the curated list simply
# didn't know about (`.io`, `.jpg`, `.gz`, `.paper`, `.sbatch`, a GitHub
# repo styled `owner/name.git`): every one is a real extension SOMEWHERE,
# and a whitelist can only ever be a photograph of the ones already seen.
# A short alphanumeric suffix after a final dot is the general shape a file
# extension takes; nothing in a genuine hand-typed identifier list needs
# an item to look like that, so treating the shape itself as the signal is
# both simpler and closes the gap a whitelist cannot close by construction.
# The trade (documented, not hidden): a version-style item ending in a bare
# number after a dot ("v1.2") also matches this shape -- accepted since no
# case in this corpus's own comment history takes that form and the cost is
# a missed reminder, never a wrong one.
#
# THAT TRADE WAS ORIGINALLY BELIEVED not to transfer cleanly to
# `looks_like_path_continuation()`'s use of this same regex (added in round
# 7, ai-config#2386) -- round 8 reported a version-shaped continuation
# (`feature/v2.1`) reopening the coincidental-slash silencing through this
# extension check, and two fixtures were pinned and named for it.
#
# CORRECTED in round 10 (comment 5436484201): for BOTH of round 8's
# originally-pinned repro sentences, this regex -- and
# `looks_like_path_continuation()` entirely -- is NEVER REACHED. Verified
# directly: `dangling_continuation()` returns `""` for them, because
# `local-bin/encrypt-gh-token.sh` already self-satisfies `ENUM_RE`'s own
# `{1,}` minimum on its two hyphenated segments, so the match ends at the
# following comma. `feature/v2.1` is silently dropped for a DIFFERENT
# reason entirely: "feature" itself has no internal hyphen/underscore/dot,
# so `TOKEN` can't match it, and the `{1,}` repetition simply cannot extend
# past the already-complete citation to reach it -- the same
# `ai-config#2404` family (`TOKEN` requiring every item to carry its own
# separator) as the coincidental-slash-item-first residual documented
# above `ENUM_RE`. Confirmed by removing the version suffix entirely
# (`"...encrypt-gh-token.sh, feature was tested."`) and reproducing the
# identical silence. Those two fixtures were renamed
# `ACCEPTED_MISS_BARE_WORD_TRUNCATION_*` to match what caused them then;
# route 11's `PATH_TOKEN` fix has since parsed `feature/v2.1` in full, so
# the 3-item one now fires and the 2-item one is silenced by this very
# regex instead -- see route 11 for both renames.
#
# The extension-vs-version-tail confusion this section originally described
# is still real, just reachable through a DIFFERENT shape: a coincidental
# item whose own leading segment (`cycle-charge-flee`, unlike `feature`) is
# independently `TOKEN`-shaped, so `ENUM_RE`'s main match captures the whole
# `cycle-charge-flee/v2.1` directly (via the SAME internal-`/`-continuation
# mechanism route 3 always used, not `continuation` at all), and `v2.1`
# genuinely satisfies this regex the way `.md` would. Pinned separately as
# `ACCEPTED_MISS_GENUINE_EXTENSION_VS_VERSION_TWO_ITEM`.
#
# Both remain ACCEPTED, per round 8's original framing -- this hook is
# warn-only and fail-open, and this many rounds on one grammar is reason
# enough to stop adding narrower predicates. The known next step, if either
# residual ever bites in a real comment: require the extension to contain
# at least one LETTER (ruling out purely-numeric tails like `.1`/`.3` while
# still accepting `.md`/`.py`/`.io`) -- tracked as part of ai-config#2404,
# though note it would close ONLY the genuine extension-vs-version-tail
# fixture, not the bare-word-truncation ones, which need `TOKEN` itself
# widened (the same larger, out-of-scope change that issue already tracks).
PATH_EXTENSION_RE = re.compile(r"\.[A-Za-z0-9]{1,8}$")

# One or more `/segment` hops, each segment possibly bare, with an optional
# final bare `/`. This is the SHAPE `looks_like_path_continuation` requires
# a dangling continuation to have before it will even ask whether that
# continuation resolves to an extension -- see that function.
CONTINUATION_RE = re.compile(rf"(?:/{_BARE_SEGMENT})+/?")


def looks_like_path_continuation(continuation):
    """True when `continuation` -- text that starts with `/` and runs to
    the next whitespace in the source -- genuinely continues a path,
    rather than being a coincidental slash sitting next to unrelated
    prose.

    Found in an adversarial review of this hook (ai-config#2386 round 7),
    which discovered that the round-6 fix's `trailing_char` check --
    "is the very next character in the source a `/`?" -- cannot tell a
    genuine continuation from a coincidental one, because BOTH shapes are
    IDENTICAL at the single-character level:

      * `ai-config/memories/tools.md` (round 6's own fix target): TOKEN
        truncates the match after "ai-config" because "memories" has no
        internal hyphen/underscore/dot, leaving a dangling `/` that
        genuinely continues into a real file (`/memories/tools.md`).
      * `cycle-charge-flee/2026` and `cycle-charge-flee/main` (round 7's
        repro): a bare recalled identifier happens to sit next to an
        unrelated `/`-prefixed suffix (a year, a branch name) that has
        NOTHING to do with a citation.

    Both are "a piece with no internal `/`, immediately followed by
    another `/` in the source" -- indistinguishable from a single
    character of lookahead. What DOES distinguish them is what the
    continuation eventually resolves to: `/memories/tools.md` is entirely
    `/`-segments (however bare) ending in a real extension; `/2026` is not
    even segment-shaped (`2026` starts with a digit, which no path
    segment -- bare or not -- can); `/main` IS segment-shaped but resolves
    to neither an extension nor a bare trailing `/`, so it stays
    unclassified rather than being guessed at.

    A bare trailing `/` with NOTHING attached (the ordinary case a
    directory citation takes when it is the last thing in a sentence,
    `codex-skills/pre-push-review/ were found`) is the simple case and is
    handled by the caller directly -- this function is only reached when
    something IS attached to the slash.

    TWO ACCEPTED RESIDUALS remain in the classification below, found in
    rounds 8 and 9 (routes 8-9 in the class doc-comment above `ENUM_RE`,
    which also carries the standing pre-disposition covering any FURTHER
    variant of this same shape). Route 8 does NOT reach this function at
    all for its own originally-pinned repro (`feature/v2.1`, corrected in
    round 10, comment 5436484201) -- that one is silenced earlier, by
    `TOKEN` truncation at the bare word "feature", the same
    no-internal-separator family as the coincidental-slash-item-first
    residual documented above `ENUM_RE`. The extension-vs-version-tail
    confusion this function's own `PATH_EXTENSION_RE` check is genuinely
    exposed to needs a DIFFERENT shape, where the item before the slash is
    itself `TOKEN`-shaped (`cycle-charge-flee/v2.1`, not `/main/v2.1`) so
    the match reaches this function's extension check at all; `v2.1` then
    satisfies `PATH_EXTENSION_RE` exactly as `.md` would. Route 9 is
    unaffected by that correction: the `continuation.endswith("/")` branch
    below still cannot tell a genuine directory citation from a
    coincidental suffix that merely happens to end in a bare `/`
    (`/main/` -- route 9, the mirror of the very `/main` example above
    that this docstring already says "stays unclassified" -- it does,
    right up until one more trailing slash is appended). Both are pinned
    as regression fixtures (`ACCEPTED_MISS_GENUINE_EXTENSION_VS_VERSION_*`
    and `ACCEPTED_MISS_TRAILING_SLASH_SUFFIX_*`) rather than narrowed
    further; `ACCEPTED_MISS_VERSION_TAIL_BARE_LEADING_SEGMENT_TWO_ITEM`
    is pinned separately, nearer the enumeration-level matching it
    actually exercises, not here.
    """
    m = CONTINUATION_RE.match(continuation)
    if not m or m.end() != len(continuation):
        return False
    return continuation.endswith("/") or bool(PATH_EXTENSION_RE.search(continuation))


def dangling_continuation(prose, pos):
    """The non-whitespace run starting at `pos` in `prose`, if `prose[pos]`
    is `/` -- otherwise `""`. A path segment never contains whitespace, so
    this is exactly the span a continuation past a dangling `/` could
    plausibly occupy; `looks_like_path_continuation` classifies it. Bounded
    to 200 characters, matching this file's other gap bounds -- nothing a
    genuine path continuation needs approaches that length.
    """
    if prose[pos:pos + 1] != "/":
        return ""
    m = re.match(r"\S{0,200}", prose[pos:])
    return m.group(0) if m else ""


def looks_like_citation(text, continuation=""):
    """True when a single comma-separated PIECE of a captured list is
    itself shaped like a citation to one file or directory -- the item-level
    test the round-5 design decision (documented above `ENUM_RE`) is built
    on.

    A piece is a citation when it has an internal `/` with either an
    extension-shaped ending or a bare trailing `/` (a directory reference:
    `codex-skills/pre-push-review/` -- the round-5 sweep's single largest
    false-positive bucket before that round's fix, 104 of 140 hits, since a
    bare N-segment directory path has no extension anywhere to key on), OR
    -- checked FIRST, independent of any internal `/` in the piece itself --
    when `continuation` (the text immediately following the WHOLE match in
    the source, supplied only for the piece that actually abuts it; see
    `dangling_continuation`) is a bare `/` or genuinely continues a path
    (`looks_like_path_continuation`).

    The `continuation` check has to come before the internal-`/`
    requirement, not after it, because of a separate, PRE-EXISTING
    limitation `TOKEN` has always had: it requires every path SEGMENT to
    itself carry an internal hyphen/underscore/dot, so a real citation whose
    own middle segment is a bare word (`ai-config/memories/tools.md` --
    "memories" has no separator) truncates the whole `ENUM_RE` match right
    after the segment before it, leaving a piece like bare `"ai-config"` --
    no internal `/` of its own -- immediately followed by the unconsumed
    `/memories/tools.md` in the source. Checking the continuation first
    means that truncated fragment is judged as what it actually is: the
    START of a second, real citation cut short by the SAME segment
    limitation that keeps this hook from ever matching such a path in full
    -- rather than as a bare identifier. Round 6 first closed this with a
    single-character `trailing_char == "/"` check; round 7 found that
    single character cannot tell a genuine continuation from a coincidental
    one (`cycle-charge-flee/2026`), which is why `continuation` is now the
    full non-whitespace run rather than one character, classified by
    `looks_like_path_continuation`.

    `ENUM_RE` now parses a bare-segment path as one item (`PATH_TOKEN`,
    route 11 -- ai-config#2404), so the truncated fragment this paragraph
    describes arises less often than it did. The check stays: the item
    grammar still stops at a segment `PATH_TOKEN` cannot reach (one led by
    a digit, say), and a genuine continuation must still be told from a
    coincidental one when it does.
    """
    if text.endswith("/"):
        return True
    if continuation == "/" or looks_like_path_continuation(continuation):
        return True
    if "/" not in text:
        return False
    return bool(PATH_EXTENSION_RE.search(text))


def looks_like_one_path(group_text, continuation=""):
    """True when a captured ENUM_RE list is entirely made of path citations.

    Named for route 3 of the path-citation class documented above `ENUM_RE`
    -- "one file's own path, misread as a hand-typed list" -- and widened by
    round 5's design decision to cover any number of SEPARATE citations
    joined however they are joined, not only one path's own segments.

    Splits on `,` FIRST (via `COMMA_SPLIT_RE`), since a comma is never part
    of a real path, then asks whether EVERY resulting piece looks like one
    citation (`looks_like_citation`, above) on its own. A single piece with
    no comma covers routes 3-4 (one path, N `/`-joined segments); two or
    more pieces cover route 5 (two or more SEPARATE citations, comma-joined,
    each with its own internal `/`) -- both are the same underlying
    question at different granularities, which is why one function answers
    both rather than two.

    A bare identifier -- no internal `/` at all -- can never pass
    `looks_like_citation`, at any position, so a genuine comma-joined list
    of plain identifiers (`cycle-charge-flee, interval-labels`), or even of
    bare EXTENSION-terminated filenames with no directory component
    (`foo.py, bar.py`), still fires: neither piece contains a `/`, so
    neither ever reads as a citation. Only a piece that itself looks like a
    path -- because it names one, directory and all -- is exempted.

    Checked first, ahead of that per-piece test: a comma-joined list whose
    pieces ALL carry a bare segment and parse as `PATH_TOKEN` paths, at
    least one of them extension-less (`Morrison-Lab/gha,
    ai-config/memories/tools.md`), is citations too. `looks_like_citation`
    cannot see the extension-less piece one at a time -- it has no
    extension and no trailing `/` to key on -- and the same TOKEN-then-bare
    shape is also a recalled identifier beside a branch name
    (`cycle-charge-flee/main`, pinned as
    `COINCIDENTAL_SLASH_BRANCH_SUFFIX`), which is why the whole list, not
    the piece, is what carries the answer.

    WHICH property the list has to share is the whole content of that
    clause, and the first version of it shared the wrong one. It demanded
    that EVERY piece be extension-less and that only ONE carry a bare
    segment, so a single extension anywhere in the list closed the clause
    -- control fell through to the per-piece test, where an extension-less
    bare-segment piece can never pass, and a list of nothing but real
    citations (`Morrison-Lab/gha, ai-config/memories/tools.md`) was
    reported as a hand-typed enumeration. That is a WRONG NAG on the
    commonest citation-list shape there is, since most real lists mix a
    repo path with a file path, and route 11 is what created it: before
    `PATH_TOKEN`, neither piece parsed as an item at all.

    The quantifiers are therefore swapped: the BARE SEGMENT is what every
    piece must carry, and the missing extension is what only one must have.
    `COINCIDENTAL_SLASH_BRANCH_SUFFIX` keeps firing under that reading
    because its citation half (`local-bin/encrypt-gh-token.sh`) is
    TOKEN-shaped in every segment, so the list is not bare-segment
    homogeneous and the clause never opens -- the branch suffix stays a
    recalled identifier rather than becoming a citation.

    ACCEPTED RESIDUAL (`ACCEPTED_MISFIRE_EXTENSION_LESS_BESIDE_ALL_TOKEN`),
    unchanged by this fix and measured firing on `origin/main` too: a
    genuine extension-less bare-segment citation listed beside an
    all-TOKEN one (`local-bin/encrypt-gh-token.sh, Morrison-Lab/gha`)
    still fires, because that list has the same SHAPE as the branch-suffix
    one above -- `gha` and `main` are both bare segments trailing a
    `TOKEN`-shaped one, in a list whose other piece carries an extension --
    so no rule keyed on shape can separate a repo citation from a recalled
    identifier here. It is pinned rather than guessed at, on the same
    reasoning route 7 gives for leaving `/main` unclassified. An all-TOKEN
    directory beside a file citation (`memories/mistake-patterns.md,
    codex-skills/sync-pr-branch`) is pinned for the same reason, as
    `ACCEPTED_MISFIRE_ALL_TOKEN_DIRECTORY_BESIDE_FILE` (ai-config#3261).
    """
    pieces = COMMA_SPLIT_RE.split(group_text)
    if len(pieces) > 1 and all(
            "/" in piece
            and PATH_TOKEN_RE.fullmatch(piece)
            and ONLY_BARE_SEGMENT_RE.search(piece)
            for piece in pieces) and any(
            not PATH_EXTENSION_RE.search(piece) for piece in pieces):
        return True
    last = len(pieces) - 1
    return all(
        looks_like_citation(piece, continuation if i == last else "")
        for i, piece in enumerate(pieces)
    )

# The marker character(s) that start a markdown list line -- shared between
# `ENUM_BULLET_RE` (the intro-line + block scan) and `BULLET_TOKEN_RE` (the
# per-item scan), so the two can never drift apart on what counts as a list
# marker. Originally `[-*]` only; widened to also accept `+` and a numbered
# (`\d+\.`) marker in round 12 (ai-config#2386 comment 5436859164) -- both
# are standard GFM list syntaxes, and a numbered list in particular is an
# ordinary, arguably MORE common way to present an enumerated claim ("the
# following N files") than a hyphen bullet, so its total invisibility (no
# match at all, not a misclassification) was a real gap, not a contrived
# one. See the "BULLET-LIST FORMAT COVERAGE" note below `BULLET_TOKEN_RE`
# for the full inventory of markdown list shapes considered this round and
# what remains explicitly out of scope.
BULLET_MARKER = r"(?:[-*+]|\d+\.)"

# ENUMERATION, bulleted-list form: a listable noun introducing a markdown
# bullet list, each line an identifier-shaped token. `ENUM_RE` only sees
# items joined inline on one line ("a / b / c"); a poster listing the same
# claim as a bulleted list -- arguably the more natural way to present a
# file enumeration in a forge comment -- was invisible to it. `{2,}` bullet
# lines, matching ENUM_RE's own >=2-items bar. `/` excluded from the gap for
# the same reason it is excluded from `ENUM_RE`'s (ai-config#2377 round 2):
# an intro line ending in a colon and citing a path ("No occurrences found
# in skills/select-model/SKILL.md:") followed by unrelated bulleted content
# below it would otherwise let the gap swallow the whole path, including its
# slash, on the way to that colon.
ENUM_BULLET_RE = re.compile(
    rf"\b(?:{LISTABLE_NOUN_PATTERN})\b(?![-_./])[^\n/]{{0,40}}?:\s*\n"
    rf"((?:[ \t]*{BULLET_MARKER}\s+[^\n]*\n?){{2,}})",
    re.I,
)
# Captures a bullet line's FULL item, not just its leading segment: TOKEN,
# then any `/`-joined continuations -- the same multi-segment shape
# `ENUM_RE`'s own token-list clause builds for the inline form. Widened
# from a bare `{TOKEN}` capture (ai-config#2386 round 10): the narrower
# version threw away everything after the first `/`, so `find_claims`'s
# bullet loop could never even ASK whether a bullet item was a citation --
# it only ever saw "ai-config", never "ai-config/claude-hook-adapter.py" --
# which is why route 10's fix (below) needs this capture widened before
# `looks_like_one_path` has anything meaningful to classify.
#
# Deliberately does NOT also swallow a trailing `/?` the way round 10's
# first version did (ai-config#2386 round 11, comment 5436711690): a
# blind trailing `/?` consumes the very next `/` in the source regardless
# of what follows it, so a coincidental bare-segment suffix
# (`cycle-charge-flee/v2/` -- "v2" has no internal separator, matches no
# further `/{TOKEN}` hop) still gets a trailing `/` folded into the
# capture, making the token read as `cycle-charge-flee/` -- which then
# satisfies `looks_like_citation`'s unconditional `text.endswith("/")`
# branch directly, with `looks_like_path_continuation()` never even
# invoked. That is a genuine regression, not a member of the standing
# pre-disposition above: it fired correctly one commit before the round-10
# widening (verified against `git show 6c6f7174e6:...`), so it is fixed
# here rather than pinned as an accepted residual. Any trailing-`/`
# handling is deferred to `_bullet_dangling_extends` below, called once
# per token in `find_claims`'s bullet loop, on the SAME dangling text
# `dangling_continuation` already computes for the inline route.
#
# Marker class widened from a hard-coded `[-*]` to the shared `BULLET_MARKER`
# (round 12, ai-config#2386 comment 5436859164) -- see that constant's own
# comment above `ENUM_BULLET_RE` for why, and the "BULLET-LIST FORMAT
# COVERAGE" note below for the fuller inventory this round also produced.
#
# Optional GFM task-list checkbox (`[ ]`/`[x]`/`[X]`) tolerated between the
# marker and the token, round 13 (ai-config#2386 comment 5437115827): a
# checkbox-prefixed item (`- [ ] cycle-charge-flee`) previously extracted
# ZERO tokens, not a misclassified one -- `[` matches neither the optional
# backtick nor `TOKEN`'s required leading letter, so the per-item regex
# failed outright on every checkbox line while `ENUM_BULLET_RE`'s block
# scan (which does not care what follows the marker) still matched,
# meaning the surrounding claim silently vanished below the `len(tokens) <
# 2` floor. Fixed the same way the optional backtick already is: an
# optional non-capturing group consumed before the token, mirroring rather
# than duplicating that existing pattern. Unlike round 12's two reasoned
# exclusions (`)`-delimiters: rare; blockquotes: someone else's quoted
# text), a task-list checkbox has no comparable justification to leave
# out -- it is a first-party, extremely common way to present exactly the
# "here's what I checked" enumeration this hook exists to catch, so fixed
# rather than pinned as an accepted miss. See the "BULLET-LIST FORMAT
# COVERAGE" note below for where this is recorded in the inventory.
BULLET_TOKEN_RE = re.compile(
    rf"^[ \t]*{BULLET_MARKER}\s+(?:\[[ xX]\]\s+)?`?({TOKEN}(?:/{TOKEN})*)`?", re.M)

# BULLET-LIST FORMAT COVERAGE (ai-config#2386 rounds 12-13, comments
# 5436859164 and 5437115827): an inventory of markdown list/format shapes
# considered across these rounds, each tested directly against
# `find_claims`, so a future round can cite this note instead of
# re-discovering one format gap per round the way rounds 10/11/12/13 each
# did (the bulleted-list detection path itself predates this round's own
# review-round numbering, so no specific round is cited for its original
# introduction -- verified via `git log -S` that it landed in a
# self-review commit before round 4's own review ran, so "round 4" is NOT
# the right attribution and is deliberately not claimed here):
#
#   COVERED (fires correctly, verified by fixture in the test suite):
#   * Hyphen bullets (`- item`), the original marker this detection path
#     started with.
#   * Asterisk bullets (`* item`).
#   * Plus bullets (`+ item`) -- round 12.
#   * Numbered/ordered lists (`1. item`) -- round 12. Any digit count and
#     any starting number (GFM does not require lists to start at 1).
#   * A single leading space/tab of indentation before the marker (`[ \t]*`
#     in both regexes above) -- an ordinary, unindented-looking list that
#     happens to sit one space in still matches.
#   * GFM task-list checkboxes (`- [ ] item` / `- [x] item` / `- [X]
#     item`) -- round 13. An extremely common first-party syntax for
#     exactly the "here's what I checked" enumeration this hook exists to
#     catch, unlike the two reasoned exclusions below, so fixed (an
#     optional `(?:\[[ xX]\]\s+)?` tolerated between the marker and the
#     token, mirroring the existing optional-backtick tolerance) rather
#     than excluded. Works with any marker type, checked or unchecked,
#     and a list mixing checked and unchecked items.
#
#   TESTED, FOUND ALREADY COVERED (no code change needed):
#   * A lazy continuation line AFTER the last marker line in a block (a
#     final item's text wrapping onto a trailing unmarked line) does not
#     defeat detection: the `{2,}` marker-line minimum is already satisfied
#     by the preceding consecutive marker lines before the wrap is ever
#     reached, so the trailing line simply does not extend the match
#     further -- verified directly (`- cycle-charge-flee\n- interval-labels\n
#     continuing text here\n` still fires).
#   * Nested/indented sublists (a list item itself containing a further
#     indented list) still fire correctly, though NOT via any deliberate
#     nesting model -- `BULLET_TOKEN_RE`'s `^[ \t]*` matches any amount of
#     LEADING whitespace, with no concept of nesting depth, so an inner
#     marker line is captured as if it were just another top-level item:
#     nesting is flattened rather than recognized. Verified directly for
#     three shapes: an all-recalled-identifiers nested list (fires), an
#     all-citations nested list (correctly does not fire, the existing
#     citation filter applies identically to a flattened item), and a
#     nested NUMBERED sublist (fires). Flattening happens to produce the
#     right answer in every case tested, so left as-is rather than adding
#     deliberate nesting-depth modeling nothing has yet demonstrated a need
#     for.
#
#   EXPLICITLY OUT OF SCOPE (tested, does NOT fire, not fixed -- reasons
#   below; not pinned as accepted-miss fixtures the way routes 8-9-etc are,
#   since these are missing SYNTAX RECOGNITION rather than a classification
#   residual on already-recognized content):
#   * A lazy continuation line BETWEEN two marker lines breaks detection --
#     tested and found NOT covered (a plausible first guess, given the
#     trailing-continuation case above IS covered, is that any lazy
#     continuation is fine; verifying rather than assuming is what caught
#     the difference). The block regex's
#     `(?:[ \t]*{BULLET_MARKER}\s+[^\n]*\n?){2,}` requires CONSECUTIVE
#     marker-prefixed lines; an unmarked wrapped line in between ends the
#     repetition there, so a 2-item list split by one continuation line
#     (`- cycle-charge-flee\n  wraps here\n- interval-labels\n`) never
#     reaches the `{2,}` floor and produces no match at all -- confirmed via
#     direct `ENUM_BULLET_RE.search()` returning `None`. Distinguishing a
#     lazy-continuation line from an unrelated intervening line of prose
#     purely by indentation is exactly the kind of ambiguous, hand-derived
#     shape this file's own history (routes 6-9) shows is expensive to get
#     right without introducing a new false-positive surface, so left
#     out-of-scope rather than attempted this round; a poster whose list
#     item wraps mid-item is also a materially less common shape in a short
#     forge comment than the ordinary unwrapped case this hook is aimed at.
#   * Ordered lists with a `)` delimiter (`1) item` rather than `1. item`)
#     are NOT covered by `BULLET_MARKER`'s `\d+\.` -- CommonMark permits
#     both, but `)` is materially rarer in forge-comment prose (GitHub's
#     own list-rendering UI and most posters' habitual style use `.`), and
#     widening `\d+\.` to `\d+[.)]` risks colliding with an unrelated
#     parenthesized aside that happens to start with a digit
#     (`"see part 2) below"` -- untested against this file's own citation
#     apparatus, and not worth the risk for a syntax this rare without a
#     concrete repro motivating it, per this hook's established practice
#     of fixing demonstrated gaps rather than speculative ones.
#   * List items inside a blockquote (`> - item`) are invisible because
#     `visible_prose()` strips blockquote lines entirely before either
#     regex ever runs (see that function) -- a deliberate, EARLIER design
#     decision (predates this round), not a gap in the bullet-list regexes
#     themselves. A quoted list is someone else's prior text being quoted
#     back, not the poster's own claim, so stripping it is the same
#     reasoning `visible_prose` already applies to a blockquoted SENTENCE
#     claim (`> There are 3 files` does not fire either, by design) --
#     consistent rather than a new gap, so not revisited here.
#
#   ON FUTURE GFM CONSTRUCTS NOT LISTED ABOVE (per ai-config#2386 round 13,
#   comment 5437115827): rounds 10-13 each found and closed one format gap
#   -- marker character, then trailing-slash regression, then marker
#   character again (numbered/`+`), then this checkbox gap -- which is
#   diminishing returns on a per-item basis for a warn-only, fail-open
#   hook. If a future round finds a further GFM list/format construct this
#   inventory does not name, the right response is to extend THIS note's
#   reasoning wholesale (i.e. decide and document a general policy for
#   "an unlisted GFM construct is <covered-by-default|excluded-by-default>
#   unless it meets <criteria>", covering the whole remaining space at
#   once) rather than adding a fifteenth per-construct bullet the way this
#   list has grown so far. No such policy is stated yet because round 13
#   is not that trigger -- checkboxes had a clean, cheap, low-risk fix
#   available, same as rounds 10-12's gaps -- but the NEXT unlisted
#   construct, whatever it is, should prompt writing that policy rather
#   than another isolated fix-or-exclude decision.


def _bullet_dangling_extends(continuation):
    """True when a bulleted item's dangling `/`-suffix should be folded
    into its token text before citation classification -- STRICTER than
    `looks_like_path_continuation` above, and deliberately so.

    Two cases only: `continuation` is exactly `"/"` (the trailing slash
    directly abuts the captured token with nothing else attached -- the
    ordinary directory-citation case, `codex-skills/pre-push-review/`), or
    `continuation` is genuinely path-segment-shaped AND resolves to a real
    extension (`ai-config/memories/tools.md`-style, where a middle segment
    is bare but the whole continuation still ends in `.md`).

    What this explicitly does NOT accept, unlike `looks_like_path_continuation`:
    a continuation that is segment-shaped and ends in a bare trailing `/`
    but has a bare segment attached before that slash (`/v2/` --
    `looks_like_path_continuation("/v2/")` is True, matching route 9's own
    accepted `.../main/` residual for the INLINE route). Reusing that
    exact function here would silently re-accept the round-11 regression
    under route 9's umbrella instead of fixing it, which is not what was
    asked: the reviewer distinguished a demonstrated regression (fired
    correctly one commit ago) from a pre-existing, pre-dispositioned gap,
    and only the latter is accepted-residual material. The bullet route is
    therefore intentionally stricter here than the inline route is.
    """
    if continuation == "/":
        return True
    m = CONTINUATION_RE.match(continuation)
    if not m or m.end() != len(continuation):
        return False
    return bool(PATH_EXTENSION_RE.search(continuation))
# ACCEPTED RESIDUAL, found by round 10's own two-sided derivation sweep run
# against bulleted forms (not requested by either of round 10's two
# findings; confirmed NOT a regression -- reproduces identically against
# the pre-round-10 hook): because this regex is anchored to the bullet's
# line start, a leading path segment that fails `TOKEN` (no internal
# separator -- "tests" in "tests/testthat.R", the same bare-segment shape
# route 11's `PATH_TOKEN` fixed for the INLINE route only) drops
# the WHOLE item from the token count rather than partially matching it.
# In a 2-item bulleted list pairing one such citation with one bare
# recalled identifier, this collapses the count to 1, under
# `find_claims`'s `len(tokens) < 2` floor, so the claim goes unrecognized
# -- pinned as `BULLETED_ACCEPTED_MISS_BARE_WORD_LEADING_SEGMENT_TWO_ITEM`.
# Scoped to exactly 2 items (swept and confirmed silent at n=3-5, where the
# remaining items supply enough tokens on their own). Same
# `TOKEN`-separator-requirement family as routes 8-9's standing
# pre-disposition above, tracked under the same `ai-config#2404`, though
# arrived at via item-count collapse in this bullet route rather than
# `looks_like_path_continuation()` misclassifying a dangling `/` in the
# inline route -- the pre-disposition's own class definition, so no new
# numbered route or review round is needed to accept it.


def find_claims(body_text):
    """[(kind, quote)] for every cardinality/enumeration claim in body_text.

    Scans `visible_prose(body_text)` -- fences and blockquotes dropped,
    inline code unwrapped -- so a code span cannot itself supply a claim's
    noun (matching remind-brief-premises.py's NOT_A_NOUN reasoning) while an
    identifier a poster wrote in backticks (the common case for a file list)
    still reads as plain text.
    """
    prose = visible_prose(body_text)
    found, seen = [], set()

    for m in CARDINALITY_RE.finditer(prose):
        noun = m.group(2)
        low = noun.lower()
        if low in NOT_PLURAL or NOT_A_NOUN.search(noun):
            continue
        if not LISTABLE_NOUN_RE.fullmatch(low):
            continue
        quote = " ".join(m.group(0).split())
        key = ("cardinality", quote.lower())
        if key in seen:
            continue
        seen.add(key)
        found.append(("cardinality", quote))

    for m in ENUM_RE.finditer(prose):
        if looks_like_one_path(m.group(1), dangling_continuation(prose, m.end())):
            continue
        quote = " ".join(m.group(0).split())
        key = ("enumeration", quote.lower())
        if key in seen:
            continue
        seen.add(key)
        found.append(("enumeration", quote))

    for m in ENUM_BULLET_RE.finditer(prose):
        block = m.group(1)
        tokens = []
        for bm in BULLET_TOKEN_RE.finditer(block):
            token = bm.group(1)
            # Per-item dangling-`/` check (ai-config#2386 round 11): each
            # bullet item is its own line, so -- unlike the inline route,
            # where only the LAST item in one match can abut a dangling
            # continuation -- every item here can independently trail off
            # into a coincidental or genuine `/`-suffix. Checked and folded
            # in BEFORE joining, via `_bullet_dangling_extends` (stricter
            # than `looks_like_path_continuation`; see that function).
            continuation = dangling_continuation(block, bm.end(1))
            if _bullet_dangling_extends(continuation):
                token += continuation
            tokens.append(token)
        if len(tokens) < 2:
            continue
        # Mirror the inline path's own filtering (ai-config#2386 round 10):
        # a bulleted list of genuine path citations -- the exact
        # false-positive shape routes 1-5 spent five rounds closing for
        # `ENUM_RE` -- went unfiltered here, since this loop never called
        # `looks_like_one_path` at all. Joining the (now full-item,
        # continuation-extended) `tokens` with `,` reuses that same
        # comma-first, per-item classification rather than a second,
        # bullet-specific one.
        if looks_like_one_path(", ".join(tokens)):
            continue
        quote = " ".join(m.group(0).split())
        key = ("enumeration", quote.lower())
        if key in seen:
            continue
        seen.add(key)
        found.append(("enumeration", quote))

    return found


def _derived_in_body(body_text, need_count):
    """A counting/listing command sits in one of body_text's own code spans."""
    for _n, seg in code_segments(body_text):
        if DERIVE_COUNT.search(seg):
            return True
        if not need_count and DERIVE_ANY.search(seg):
            return True
    return False


def _derived_in_other_segments(command, body_text, need_count):
    """A counting/listing command sits elsewhere in the same Bash call.

    The extracted body substring is removed first, so a body that merely
    MENTIONS "grep" in ordinary prose cannot discharge itself -- this must
    be shell text the command would actually run, not text the command
    would merely post.
    """
    if body_text and body_text in command:
        outside = command.replace(body_text, "", 1)
    else:
        outside = command
    if need_count:
        return bool(DERIVE_COUNT.search(outside))
    return bool(DERIVE_ANY.search(outside))


def evaluate(command, cwd, tpath=""):
    """Return the undischarged claims as [(kind, quote)].

    Split out of `main` so the test suite can exercise it directly, per
    `shared/workflow/algorithmatize-checks.md`'s test-one-clause-at-a-time
    guidance that the sibling hooks in this file already follow.
    """
    if parse_comment_post is None:
        return []
    try:
        parsed = parse_comment_post(command, cwd)
    except Exception:
        return []
    if not parsed:
        return premise_claims(issue_create_body(command, cwd), tpath)
    _owner, _repo, _number, body_text = parsed
    if not body_text or not body_text.strip():
        return []

    found = find_claims(body_text)
    undischarged = premise_claims(body_text, tpath)
    for kind, quote in found:
        need_count = kind == "cardinality"
        if _derived_in_body(body_text, need_count):
            continue
        if _derived_in_other_segments(command, body_text, need_count):
            continue
        undischarged.append((kind, quote))
    return undischarged


NOTE = (
    "This comment or issue body asserts a count, an enumerated list, or what "
    "a file says, and a posted body is where an unverified claim survives "
    "best -- once it is on the record, a reader treats it as checked rather "
    "than as recalled from memory.\n\n"
    "Unverified claim(s):\n{claims}\n\n"
    "Either paste the deriving command beside the claim in the comment "
    "body, or run one before posting. A count needs a counting command "
    "(`grep -c`, `wc -l`, `find ... | wc -l`); listing files is enough for "
    "an enumerated list, but not for a count. A claim about what a file says "
    "([content]) needs a look at that file: a `grep` or a read.\n\n"
    "If you already derived these (a command run earlier in this same Bash "
    "call, or already pasted in the body), this is a false positive -- post "
    "anyway."
)


def _read_payload() -> tuple[dict, bool]:
    """Parse payload from sys.argv (--dry-run / --simulate) or sys.stdin."""
    args = sys.argv[1:]
    is_dry_run = "--dry-run" in args or "--simulate" in args
    if is_dry_run:
        positional = [a for a in args if not a.startswith("-")]
        if positional:
            raw_cmd = positional[0].strip()
            if raw_cmd.startswith("{") and raw_cmd.endswith("}"):
                try:
                    return json.loads(raw_cmd), True
                except Exception:
                    pass
            return {"tool_name": "Bash", "tool_input": {"command": raw_cmd}}, True

    try:
        payload = json.load(sys.stdin)
        return (payload if isinstance(payload, dict) else {}), is_dry_run
    except Exception as exc:
        print(f"flag-uncounted-comment-claims: unreadable hook input ({exc})",

              file=sys.stderr)
        return {}, is_dry_run


def main() -> int:
    payload, is_dry_run = _read_payload()
    if not payload:
        return 0
    if not isinstance(payload, dict) or payload.get("tool_name") not in ("Bash", "bash", "run_command", "execute_command", "terminal", "shell"):
        if is_dry_run:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}))
        return 0
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        if is_dry_run:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}))
        return 0
    command = tool_input.get("command") or tool_input.get("CommandLine") or tool_input.get("cmd") or tool_input.get("script")
    if not isinstance(command, str) or not command.strip():
        if is_dry_run:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}))
        return 0

    cwd = payload.get("cwd") or os.getcwd()

    try:
        tpath = payload.get("transcript_path") or ""
        undischarged = evaluate(command, cwd, tpath)
        if not undischarged:
            return 0

        if not is_dry_run:
            key = hashlib.sha256(
                (tpath + "|" + command + "|"
                 + "|".join(q for _, q in undischarged)).encode()
            ).hexdigest()[:16]
            sentinel = os.path.join(
                tempfile.gettempdir(), f".claude-comment-cardinality-{key}"
            )
            if os.path.exists(sentinel):
                return 0
            try:
                open(sentinel, "w", encoding="utf-8").close()
            except Exception:
                pass

        listed = "\n".join(
            f'  - [{k}] "{q}"' for k, q in undischarged[:3]
        )
        if len(undischarged) > 3:
            listed += f"\n  - ... and {len(undischarged) - 3} more"

        out = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "additionalContext": NOTE.format(claims=listed),
            },
        }
        if not os.environ.get("ANTIGRAVITY_AGENT"):
            out["systemMessage"] = (
                f"Forge post asserts a count, a list or a file's content ({len(undischarged)} "
                "unverified claim(s)); paste the deriving command or verify "
                "first."
            )
        print(json.dumps(out))
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
