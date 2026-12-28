"""Tests for flag-uncounted-comment-claims.py.

Reproduces the incident it was named for (`Morrison-Lab/ai-config#2377`):
two `gh pr comment --body-file` posts, each asserting an enumerated file
list recalled from memory rather than derived, one of them wrong. The true-
positive fixture below reuses the incident's own wrong claim, paraphrased:
a "N files" cardinality claim and a hand-typed list of hyphenated script
names under the label "scripts".

Structured like its two siblings this hook reuses machinery from
(`test-remind-brief-premises.py` for the claim-detection unit checks,
`test-flag-uncited-rebuttal.py` for the end-to-end subprocess harness): one
guard clause isolated per case, so a failure names which clause broke rather
than "the hook is wrong somehow".

Run:  python3 hooks/test-flag-uncounted-comment-claims.py hooks/flag-uncounted-comment-claims.py
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

SUBJECT = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "flag-uncounted-comment-claims.py")


def load(path):
    spec = importlib.util.spec_from_file_location("subject_mod", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


failures = 0


def check(label, got, want):
    global failures
    if got != want:
        print(f"FAIL: {label}: got {got!r}, want {want!r}")
        failures += 1
    else:
        print(f"PASS: {label}")


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------

# The incident, paraphrased: a wrong enumerated list AND a wrong count in
# one comment body, neither backed by a deriving command.
INCIDENT_BODY = (
    "The fingerprinted scripts: cycle-charge-flee / interval-labels / "
    "multi-unit-form-up-modes / group-attack, and 18 files on main."
)

# Ordinary prose this hook must stay silent on: an ARD disposition summary,
# which lists three dispositions with no hyphenated tokens and no
# listable-noun-plus-count claim.
ARD_SUMMARY = "Addressed, Rebutted, or Deferred every finding this round."

# A cardinality claim about a non-listable subject (people/time), which
# LISTABLE_NOUN's curated vocabulary deliberately excludes.
NON_LISTABLE = "This took about three hours across two people."

# Regression fixtures for an adversarial review of this hook (ai-config#2377
# round 1), which found two blocking bugs in the original regexes -- see the
# comments on CARDINALITY_RE and ENUM_RE in the hook itself for the
# mechanism. Both are pinned here so neither regresses silently.

# Bug 1: a count followed by an adjective before the noun ("18 NEW files")
# was invisible, because the noun group had no plural-`s` requirement baked
# into the regex itself, so a lazy gap quantifier never backtracked past the
# adjective to find the real noun.
CARDINALITY_WITH_ADJECTIVE = "There are 18 new files on main."

# Bug 2: routine review-summary phrasing this corpus posts constantly
# ("found 2 issues", "three commits") used to fire, because the curated
# noun vocabulary originally included review-housekeeping words. It must
# not fire post-fix.
ROUTINE_REVIEW_PHRASING = "I found 2 issues while reviewing; three commits fixed them."

# Bug 2's sibling: a two-level corpus path whose own segments are hyphenated
# (`skills/<slug>/SKILL.md`, this repo's own standard citation shape) was
# misread as a listable noun ("skills") followed by a hand-typed two-item
# list. A third variant -- a listable noun that is itself the FIRST
# hyphenated segment of a longer compound identifier (`checks?` matching
# "check" inside `check-open-prs-before-duplicating`) -- reached the same
# false positive by a different route and needed the same fix widened.
PATH_CITATION = "See skills/select-model/SKILL.md for the routing logic."
COMPOUND_IDENTIFIER_PATH = (
    "The rule lives in skills/check-open-prs-before-duplicating/SKILL.md."
)

# The bulleted-list form of the incident's own enumeration claim -- the same
# content ENUM_RE already catches when slash-joined on one line, but as a
# markdown bullet list, which the original regex could not see at all.
BULLETED_LIST = (
    "The fingerprinted scripts:\n"
    "- cycle-charge-flee\n"
    "- interval-labels\n"
    "- multi-unit-form-up-modes\n"
    "- group-attack\n"
)

# Round 2 of the same adversarial review: fixing bug 1 by letting
# CARDINALITY_RE's gap backtrack exposed a second bug -- a WORD-counted gap
# has no sense of a sentence or paragraph boundary, so it happily walked
# through a period or a newline to find a plural noun in a DIFFERENT
# sentence. Both are real review-comment phrasing, not contrived text.
CROSS_SENTENCE_PERIOD = (
    "Reviewed PR 12 on GitHub. Scripts still need work before merge."
)
CROSS_PARAGRAPH_NEWLINE = (
    "Filed as issue 5 in Slack.\nResults are pending review from the team."
)

# ai-config#2386 review round 1 (claude-review, comment 5435096586): the
# path-citation guard on ENUM_RE only protects the position immediately
# after the noun it actually matched. A DIFFERENT listable noun earlier in
# the same sentence ("occurrences") let the gap swallow a whole bare
# directory segment ("skills") plus its trailing slash, resuming the
# token-list match mid-path.
PATH_CITATION_WITH_EARLIER_NOUN = (
    "No occurrences found in skills/select-model/SKILL.md after the fix."
)
# The same shape, reached via the bulleted-list pattern instead of the
# inline one -- an intro line citing a path and ending in a colon, followed
# by unrelated bulleted content.
PATH_CITATION_BEFORE_BULLETS = (
    "No occurrences found in skills/select-model/SKILL.md:\n"
    "- item1\n"
    "- item2\n"
)

# Found while verifying the fix above, in the SAME review repro sentence:
# CARDINALITY_RE's imported COUNT treats "no" as a numeral alongside "zero",
# so "No occurrences" (a negation -- nothing was found, not a specific
# derived count) still read as a cardinality claim after the enumeration
# half was fixed. "zero" stays a real count; "no" does not.
NEGATION_WITH_LISTABLE_NOUN = "There are no dead branches."
ZERO_IS_KEPT = "There are zero files remaining."

# ai-config#2386 review round 2 (claude-review, comment 5435218793): a THIRD
# route to the same path-citation false-positive class, needing neither of
# the first two tricks. A two-segment path whose directory AND filename are
# BOTH independently hyphen/dot-shaped satisfies ENUM_RE's own two-token
# list clause directly -- no gap-crossing needed, fires with the noun
# immediately adjacent. Both paths are real citations in this corpus
# (`ai-config/claude-hook-adapter.py` is cited in AGENTS.md).
PATH_BOTH_SEGMENTS_HYPHENATED_1 = (
    "No hits found in local-bin/encrypt-gh-token.sh after the sweep."
)
PATH_BOTH_SEGMENTS_HYPHENATED_2 = (
    "See files ai-config/claude-hook-adapter.py for the mapping."
)
PATH_BOTH_SEGMENTS_HYPHENATED_3 = (
    "Several references still point to ai-config/claude-hook-adapter.py "
    "directly."
)

# The true-positive counter-case the fix must NOT break: a genuine two-item
# `/`-joined enumeration whose second item does not end in a file
# extension. `looks_like_one_path` only rejects the (exactly-two-items,
# `/`-only, extension-terminated) shape, so this must still fire.
TWO_ITEM_SLASH_LIST_NOT_A_PATH = (
    "The fingerprinted scripts: brace-vs-unbraced-charge / "
    "defensive-doctrine-plan, and 18 files on main."
)
# A comma-joined two-item list is never rejected regardless of extension,
# since `,` is a list signal at any length -- confirms the rejection is
# keyed on the separator, not merely the item count.
TWO_ITEM_COMMA_LIST = (
    "The fingerprinted scripts: cycle-charge-flee, interval-labels, "
    "and 18 files on main."
)

# ai-config#2386 review round 4 (claude-review, comment 5435303313): a
# FOURTH route into the path-citation class. `looks_like_one_path`'s round-3
# fix only recognized EXACTLY two items; `ENUM_RE`'s own token-list clause
# places no cap on item count, so a real three-or-more-segment hyphenated
# path sailed past a `len(items) == 2` check untouched.
PATH_THREE_SEGMENTS_HYPHENATED = (
    "No matches in codex-skills/pre-push-review/SKILL.md were found."
)
PATH_MANY_SEGMENTS_HYPHENATED = (
    "See references in tracking-your-work-with-issues/using-issues/"
    "linking-a-pull-request-to-an-issue.md for details."
)

# ai-config#2386 review round 5: an adversarial sweep -- deriving 780+ real
# path-like strings from this repo's own shared/**/*.md + skills/**/*.md,
# embedded in review-comment-style sentences -- found 140 residual
# enumeration false positives across five categories the round-4 fix did
# not reach: a curated extension whitelist missing real extensions
# (`.io`, `.jpg`, `.gz`, `.paper`), bare trailing-slash directory
# references, and (the largest single cause, once the first two were
# fixed) a domain-plus-path citation whose FIRST segment ends in a
# TLD-shaped suffix that satisfied the "no earlier item may be
# extension-shaped" refinement's OWN extension check, defeating it.
PATH_UNCOMMON_EXTENSION = (
    "No matches in d-morrison/methods.paper were found."
)
PATH_TRAILING_SLASH_DIRECTORY = (
    "No matches in codex-skills/pre-push-review/ were found."
)
PATH_DOMAIN_SHAPED = (
    "No matches in adv-r.hadley.nz/conditions.html were found."
)
# The DELIBERATELY ACCEPTED cost of closing the domain-shaped case: dropping
# the "no earlier item may be extension-shaped" refinement means a genuine
# multi-file list joined by `/` with no comma is now ALSO silenced. This is
# no longer a true-positive fixture -- it PINS the accepted miss, so a
# future edit that reintroduces the refinement (and reopens the domain-
# citation false positive) has to consciously change this assertion too.
ACCEPTED_MISS_SLASH_ONLY_MULTI_FILE_LIST = (
    "See files foo.py / bar.py / baz.py in this update."
)

# ai-config#2386 review round 5 (claude-review, comment 5435642539): a
# FIFTH route -- TWO SEPARATE path citations joined by a comma, each
# independently hyphen/dot-shaped and each containing its own `/`. Every
# fix for routes 3-4 keyed on "every separator in the whole span is `/`",
# which is correct for one path split into segments and wrong the moment
# two citations are cited together with an ordinary comma. Both paths are
# the exact citations already used in `PATH_BOTH_SEGMENTS_HYPHENATED_1`/`_2`
# above, cited together instead of singly.
PATH_PAIR_COMMA_JOINED = (
    "See files ai-config/claude-hook-adapter.py, "
    "local-bin/encrypt-gh-token.sh for the mapping."
)
PATH_PAIR_COMMA_JOINED_2 = (
    "No hits in ai-config/claude-hook-adapter.py, "
    "local-bin/encrypt-gh-token.sh after the sweep."
)
# A distinct comma-pair, deliberately not identical to either literal
# review repro above, so this pins the MECHANISM (any two path citations
# joined by a comma) rather than only the two specific strings a reviewer
# happened to type.
PATH_PAIR_COMMA_JOINED_3 = (
    "See references in codex-skills/pre-push-review/SKILL.md, "
    "shared/workflow/ardi.md for the routing logic."
)

# ai-config#2386 review round 5's design decision (see the "PATH-CITATION
# FALSE-POSITIVE CLASS" doc comment above ENUM_RE): rather than patch route
# 5 the same narrow way as routes 3-4, `looks_like_one_path` was rewritten
# to classify the captured list per ITEM -- split on `,` first, then ask
# whether every resulting piece independently looks like one path citation
# (an internal `/`, extension-terminated or trailing-`/`). That closes
# routes 3-5 in one rule, but ALSO means a genuine hand-typed enumeration
# of several FULL paths (directory and extension both present) is no
# longer detected as an enumeration claim at all, comma-joined or not. This
# is accepted, not incidental: the guard's actual purpose is a
# RECALLED-NOT-DERIVED population claim, and such a claim about files
# essentially always carries an explicit count nearby ("the 3 affected
# files ..."), which CARDINALITY_RE still catches unaffected by any of
# this. The incident this hook exists for was never this shape either --
# its wrong claim named bare script IDENTIFIERS, not full paths with
# directories and extensions.
ACCEPTED_MISS_GENUINE_ALL_PATHS_COMMA_LIST = (
    "The affected files: scripts/alpha.py, scripts/beta.py, "
    "scripts/gamma.py."
)
# The mirror true positive the class boundary is drawn to PRESERVE: a
# comma-joined list of BARE filenames with no directory component (no
# internal `/` in any item) is never a citation under the item-level test,
# so it still fires -- unlike a `/`-joined bare-file list, which stays an
# accepted miss (see ACCEPTED_MISS_SLASH_ONLY_MULTI_FILE_LIST above; that
# fixture's own separator, not its extensions, is what keeps it silent).
BARE_FILENAMES_COMMA_JOINED = "See files foo.py, bar.py in this update."

# ai-config#2386 review round 6 (claude-review, comment 5435782017): the
# FIRST false negative in this class -- every route above is an over-broad
# match; this is a match that stops too soon. TOKEN cannot end on a bare
# trailing `/`, so a directory citation BEFORE a comma mid-enumeration
# truncated the match before the comma, dropping every recalled identifier
# after it. This is the founding incident's own composite shape: one
# genuine citation prefixed to a recalled list. All three orderings
# (citation first/middle/last) are pinned, for both citation flavors
# (trailing-slash directory and extension-terminated file).
MIXED_LIST_CITATION_FIRST_TRAILING_SLASH = (
    "The fingerprinted scripts: codex-skills/pre-push-review/, "
    "cycle-charge-flee, interval-labels."
)
MIXED_LIST_CITATION_MIDDLE_TRAILING_SLASH = (
    "The fingerprinted scripts: cycle-charge-flee, "
    "codex-skills/pre-push-review/, interval-labels."
)
MIXED_LIST_CITATION_LAST_TRAILING_SLASH = (
    "The fingerprinted scripts: cycle-charge-flee, interval-labels, "
    "codex-skills/pre-push-review/."
)
MIXED_LIST_CITATION_FIRST_EXTENSION = (
    "The fingerprinted scripts: local-bin/encrypt-gh-token.sh, "
    "cycle-charge-flee, group-attack."
)
MIXED_LIST_CITATION_MIDDLE_EXTENSION = (
    "The fingerprinted scripts: cycle-charge-flee, "
    "local-bin/encrypt-gh-token.sh, group-attack."
)
MIXED_LIST_CITATION_LAST_EXTENSION = (
    "The fingerprinted scripts: cycle-charge-flee, group-attack, "
    "local-bin/encrypt-gh-token.sh."
)
# All-citations lists in the same orderings must stay silent -- the
# mixed-list fix must not reopen route 5 (a list of ONLY citations).
ALL_CITATIONS_ORDER_TRAILING_SLASH_FIRST = (
    "No hits in codex-skills/pre-push-review/, "
    "ai-config/claude-hook-adapter.py, "
    "local-bin/encrypt-gh-token.sh after the sweep."
)
ALL_CITATIONS_ORDER_TRAILING_SLASH_MIDDLE = (
    "No hits in ai-config/claude-hook-adapter.py, "
    "codex-skills/pre-push-review/, "
    "local-bin/encrypt-gh-token.sh after the sweep."
)
ALL_CITATIONS_ORDER_TRAILING_SLASH_LAST = (
    "No hits in ai-config/claude-hook-adapter.py, "
    "local-bin/encrypt-gh-token.sh, "
    "codex-skills/pre-push-review/ after the sweep."
)

# The adjacent false positive found while verifying route 6 with an
# adversarial derivation: a real citation whose own middle segment is a
# bare (non-hyphenated) word ("memories") truncates the match early, the
# same shape as route 6 but for a DIFFERENT, pre-existing reason (TOKEN
# requires every path segment to itself be hyphen/underscore/dot-shaped --
# tracked separately as ai-config#2404). The truncated fragment
# ("ai-config") was being read as a bare identifier rather than as the cut-
# short start of a second citation.
TRUNCATED_CITATION_FRAGMENT = (
    "No matches in UCD-SERG/ucd-serg.github.io, "
    "ai-config/memories/tools.md were found."
)

# ai-config#2404, the false-negative family the fixture above only names in
# passing, and route 11's own fixtures. `TOKEN` required EVERY segment of a
# slash-joined citation to carry its own internal hyphen/underscore/dot, so
# a real path with one bare segment -- wherever it sat -- was never parsed
# as an enumeration ITEM at all, and a mixed list built around such a path
# (the founding incident's own composite shape: one genuine citation plus
# recalled bare identifiers) went entirely undetected. All three of the
# issue's own example paths are pinned, one per bare-segment position, so a
# future edit that re-narrows `PATH_TOKEN` has to break a named case rather
# than a single representative one.
BARE_MIDDLE_SEGMENT_MIXED_LIST = (
    "The fingerprinted scripts: ai-config/memories/tools.md, "
    "cycle-charge-flee, interval-labels."
)
BARE_LEADING_SEGMENT_MIXED_LIST = (
    "The fingerprinted scripts: Support/glab-cli/config.yml, "
    "cycle-charge-flee, interval-labels."
)
BARE_TRAILING_SEGMENT_MIXED_LIST = (
    "The fingerprinted scripts: Morrison-Lab/gha, cycle-charge-flee, "
    "interval-labels."
)
# The precision the fix must NOT trade away, which is the whole reason
# ai-config#2404 stayed open for a dedicated pass rather than being closed
# by letting a bare word be an item. `PATH_TOKEN` still demands ONE
# `TOKEN`-shaped segment somewhere in the item, so a span whose every
# segment is bare matches nothing -- whether it is an ordinary prose slash
# pair or a real all-bare directory citation.
PROSE_SLASH_PAIR_MUST_NOT_FIRE = (
    "The affected files: and/or handling, input/output checks."
)
ALL_BARE_DIRECTORY_PAIR_MUST_NOT_FIRE = (
    "No matches in shared/workflow, tests/fixtures were found."
)
# A bare-segment path cited on its own is a citation, not an enumeration:
# it is one item, which cannot satisfy ENUM_RE's own two-item minimum.
BARE_SEGMENT_PATH_ALONE_MUST_NOT_FIRE = (
    "See files ai-config/memories/tools.md for the mapping."
)
# ... and a list of nothing but bare-segment paths stays silent through
# `looks_like_one_path`, exactly as the all-hyphenated citation lists
# routes 3-5 closed already do.
ALL_BARE_SEGMENT_CITATIONS_MUST_NOT_FIRE = (
    "No hits in ai-config/memories/tools.md, "
    "Support/glab-cli/config.yml after the sweep."
)
# The same shape with NO extension on either side, which the fixture above
# cannot reach: both pieces are recognized by their bare segments alone,
# not by an extension.
EXTENSION_LESS_BARE_SEGMENT_CITATIONS_MUST_NOT_FIRE = (
    "No matches in Morrison-Lab/gha, Support/glab-cli were found."
)
# The MIXED shape, which the two fixtures above between them do not cover
# and which route 11's own bare-segment clause first got wrong: one
# extension-less bare-segment citation (`Morrison-Lab/gha`) beside one that
# ends in a real extension (`ai-config/memories/tools.md`). Both pieces are
# genuine citations, so the hook must stay silent -- and it did, on
# `origin/main`, where neither piece parsed as an enumeration item at all.
# The first version of the clause demanded that EVERY piece be
# extension-less, so one extension anywhere closed it, control fell through
# to the per-piece `looks_like_citation` test that cannot recognize an
# extension-less bare-segment piece, and the whole list was nagged as a
# hand-typed enumeration. Pinned in all four orderings -- the
# extension-less piece first and last, at two and at three items -- since
# the clause is quantified over the whole list, so position and length are
# exactly what a future re-narrowing would get wrong.
MIXED_BARE_SEGMENT_CITATIONS_EXTENSION_LESS_FIRST_MUST_NOT_FIRE = (
    "No matches in Morrison-Lab/gha, ai-config/memories/tools.md were found."
)
MIXED_BARE_SEGMENT_CITATIONS_EXTENSION_LESS_LAST_MUST_NOT_FIRE = (
    "No matches in ai-config/memories/tools.md, Morrison-Lab/gha were found."
)
MIXED_BARE_SEGMENT_CITATIONS_THREE_ITEM_EXTENSION_LESS_FIRST_MUST_NOT_FIRE = (
    "See files Morrison-Lab/gha, Support/glab-cli/config.yml, "
    "ai-config/memories/tools.md for details."
)
MIXED_BARE_SEGMENT_CITATIONS_THREE_ITEM_EXTENSION_LESS_LAST_MUST_NOT_FIRE = (
    "TOKEN failed on real files: ai-config/memories/tools.md, "
    "Support/glab-cli/config.yml, Morrison-Lab/gha."
)
# The residual the fix above deliberately does NOT close, pinned so a
# future edit has to break a named case rather than discover it: an
# extension-less bare-segment citation beside an all-TOKEN one. The list is
# not bare-segment homogeneous, so the clause never opens and the claim is
# reported -- the same verdict `origin/main` gives this sentence, and the
# price of keeping `COINCIDENTAL_SLASH_BRANCH_SUFFIX` below firing, whose
# `cycle-charge-flee/main` has the same shape as `Morrison-Lab/gha` in the
# same position: a bare segment trailing a `TOKEN`-shaped one.
ACCEPTED_MISFIRE_EXTENSION_LESS_BESIDE_ALL_TOKEN = (
    "No matches in local-bin/encrypt-gh-token.sh, Morrison-Lab/gha were found."
)
# A second residual (ai-config#3261): an extension-less all-TOKEN directory
# path beside a file citation. `codex-skills/sync-pr-branch` has the shape of
# `cycle-charge-flee/main`, so no rule keyed on shape can silence this list
# and still report `COINCIDENTAL_SLASH_BRANCH_SUFFIX`, and reporting that one
# is worth more than silence here.
ACCEPTED_MISFIRE_ALL_TOKEN_DIRECTORY_BESIDE_FILE = (
    "No matches in memories/mistake-patterns.md, codex-skills/sync-pr-branch were found."
)
# The price of `ENUM_SEPARATOR` reading an unspaced `/` as path structure:
# a list of recalled identifiers joined that way is no longer parsed as a
# list at all.
ACCEPTED_MISS_UNSPACED_SLASH_IDENTIFIER_LIST = (
    "The affected files: cycle-charge-flee/interval-labels were changed."
)
# An EXTENSION-LESS path cited alone, the false positive the widened item
# grammar would have created had `ENUM_SEPARATOR` not been tightened with
# it: nothing in `Morrison-Lab/gha/antigravity-review` is an extension or a
# trailing slash for `looks_like_citation` to key on, so the old bare-`/`
# separator split it into three "items" and reported a hand-typed list.
EXTENSION_LESS_PATH_ALONE_MUST_NOT_FIRE = (
    "No matches in Morrison-Lab/gha/antigravity-review were found."
)
# The same shape with every segment hyphenated, which the hook got wrong
# BEFORE this change too -- pinned because the separator fix closes it as
# well, and a future edit that restores a bare `/` separator would reopen
# both at once.
EXTENSION_LESS_HYPHENATED_PATH_ALONE_MUST_NOT_FIRE = (
    "No matches in codex-skills/pre-push-review were found."
)
# A citation carrying a digit-led segment (an issue number, a run id),
# mixed with recalled identifiers. `_NUMBERED_SEGMENT` is what keeps the
# item whole here; without it the item stops at "issues" and the rest of
# the list falls outside the match.
NUMBERED_SEGMENT_MIXED_LIST_MUST_FIRE = (
    "The fingerprinted scripts: github.com/Morrison-Lab/ai-config/issues/1148, "
    "cycle-charge-flee, interval-labels."
)

# ai-config#2386 review round 7 (claude-review, comment 5436013319): a
# coincidental slash sitting next to a bare recalled identifier (a date, a
# branch name) was being read, via round 6's single-character
# `trailing_char` check, as proof that identifier was itself a citation --
# silencing a genuine mixed list (real citation + bare recalled identifier)
# in exactly the founding incident's own composite shape. Both repro
# sentences from the review, plus the citation in first vs. last position
# relative to the coincidental-slash item -- ordering the way round 6/7's
# other fixtures do, by where the CITATION sits, since (see below) where
# the coincidental item itself sits is what actually still matters here.
COINCIDENTAL_SLASH_DIGIT_SUFFIX = (
    "No hits in local-bin/encrypt-gh-token.sh, "
    "cycle-charge-flee/2026 planned."
)
COINCIDENTAL_SLASH_BRANCH_SUFFIX = (
    "No hits in local-bin/encrypt-gh-token.sh, "
    "cycle-charge-flee/main was checked."
)
COINCIDENTAL_SLASH_CITATION_FIRST = (
    "The fingerprinted scripts: local-bin/encrypt-gh-token.sh, "
    "cycle-charge-flee/2026, interval-labels."
)

# ACCEPTED RESIDUAL, found while verifying round 7's fix in "all orderings"
# and tracked as an addendum to ai-config#2404: when the coincidental-slash
# item is the VERY FIRST item in the list (immediately after the
# introducing noun), the token-list clause's own separator
# (`\s*/?(?:,|/)\s*`) cannot skip past the non-token content between the
# stray `/` and the real `,` to reach the rest of the list at all --
# `ENUM_RE` fails to match ANYWHERE in the sentence, not merely
# misclassifies. This is a DIFFERENT mechanism than round 7's own finding
# (mid-match separator parsing, not post-match `continuation`
# classification), shares ai-config#2404's root cause (content adjacent to
# a `/` that `TOKEN` cannot parse), and is out of scope for the same
# reason: a real fix needs the same broader `TOKEN`-parsing redesign that
# issue already tracks.
#
# FIXED by that redesign (route 11, ai-config#2404), and renamed from
# `ACCEPTED_MISS_COINCIDENTAL_SLASH_ITEM_FIRST` accordingly. `PATH_TOKEN`
# absorbs `/2026` into the first item -- `_NUMBERED_SEGMENT` admits a
# digit-led segment after the mandatory `TOKEN` -- so the list parses in
# full, and `cycle-charge-flee/2026` still fails `looks_like_citation`
# (an internal `/`, but no extension and no trailing slash), exactly as
# round 7 requires. Kept as a positive regression fixture rather than
# deleted: it is the one ordering round 7's own fix could not reach.
COINCIDENTAL_SLASH_ITEM_FIRST_MUST_FIRE = (
    "The fingerprinted scripts: cycle-charge-flee/2026, "
    "local-bin/encrypt-gh-token.sh, interval-labels."
)

# ai-config#2386 review round 8 (claude-review, comment 5436238489): these
# two sentences were ORIGINALLY pinned and named as "version suffix defeats
# PATH_EXTENSION_RE via looks_like_path_continuation()". Round 10 (comment
# 5436484201) demonstrated that diagnosis was WRONG for these two specific
# sentences: `local-bin/encrypt-gh-token.sh` already satisfies `ENUM_RE`'s
# own `{1,}` minimum on its own two hyphenated segments, so the match ends
# at the following comma and `feature/v2.1` is never even reached --
# `dangling_continuation()` returns `""` (confirmed: the character right
# after the match is `,`, not `/`), so `looks_like_path_continuation()` and
# `PATH_EXTENSION_RE` are NEVER INVOKED for these fixtures. The real cause
# is `TOKEN` truncation at the plain word "feature" (no internal hyphen/
# underscore/dot of its own), the SAME `ai-config#2404` family as
# `COINCIDENTAL_SLASH_ITEM_FIRST_MUST_FIRE` above -- confirmed by
# reproducing the identical silence with the version-suffix removed
# entirely (`"...encrypt-gh-token.sh, feature was tested."` -> also `[]`).
# Renamed from `ACCEPTED_MISS_VERSION_SUFFIX_*` to name the TRUE mechanism,
# so a future reader (and a future implementer of ai-config#2404's
# "letter-required extension" remedy) is not misdirected: that remedy
# would NOT close either of these two fixtures, since the extension check
# it would narrow is never reached for them.
#
# RENAMED AGAIN, and split, by ai-config#2404's own fix (route 11 in the
# class doc-comment above `ENUM_RE`). `PATH_TOKEN` now parses
# `feature/v2.1` as one item, bare leading segment and all, so the two
# sentences no longer share a mechanism and no longer share a verdict:
#   * The 3-item sentence FIRES -- "interval-labels" is a bare identifier,
#     so `looks_like_one_path`'s `all()` fails and the claim is reported.
#     It is a positive regression fixture now, not an accepted miss.
#   * The 2-item sentence stays SILENT, but by way of `PATH_EXTENSION_RE`:
#     `feature/v2.1` ends in `.1`, which that regex accepts exactly as it
#     would `.md`. That is round 8's ORIGINAL diagnosis, correct for this
#     shape once the item parses in full, so this fixture joins
#     `ACCEPTED_MISS_GENUINE_EXTENSION_VS_VERSION_TWO_ITEM` below and would
#     be closed by the same letter-required-extension remedy.
ACCEPTED_MISS_VERSION_TAIL_BARE_LEADING_SEGMENT_TWO_ITEM = (
    "No hits in local-bin/encrypt-gh-token.sh, feature/v2.1 was tested."
)
BARE_SEGMENT_PATH_MIXED_THREE_ITEM_MUST_FIRE = (
    "The fingerprinted scripts: local-bin/encrypt-gh-token.sh, "
    "feature/v2.1, interval-labels."
)

# The GENUINE extension-vs-version-tail confusion DOES exist -- just not in
# the two fixtures above. Reached when the coincidental item's OWN leading
# segment ("cycle-charge-flee") is itself TOKEN-shaped (unlike "feature"),
# so `ENUM_RE`'s main match captures the whole `cycle-charge-flee/v2.1` as
# two internally-joined tokens directly (no `dangling_continuation` needed
# at all) -- and `v2.1` genuinely satisfies `PATH_EXTENSION_RE` the way a
# real extension would. This is what the letter-required-extension remedy
# tracked under ai-config#2404 would actually need to close. A third,
# unrelated bare item unmasks it again (`looks_like_one_path`'s `all()`),
# the same way route 9's trailing-slash-suffix residual is masked by a
# third item -- so only the 2-item form is pinned as an accepted miss here.
ACCEPTED_MISS_GENUINE_EXTENSION_VS_VERSION_TWO_ITEM = (
    "No hits in local-bin/encrypt-gh-token.sh, "
    "cycle-charge-flee/v2.1 was tested."
)

# ai-config#2386 review round 9 (claude-review, comment 5436345773): the
# THIRD variant of the same continuation-classification gap, this time in
# `looks_like_path_continuation()`'s OTHER branch --
# `continuation.endswith("/")` -- which routes 7-8 never exercised. Appending
# one bare `/` to round 7's own already-fixed `cycle-charge-flee/main`
# fixture reopens the identical silencing. Scoped to exactly the 2-item
# case, same as routes 6-8: with a third bare item elsewhere in the list,
# the claim still fires (pinned below as a positive confirmation, not an
# accepted miss), since that third item independently fails the citation
# test regardless of what happens to the coincidental one.
ACCEPTED_MISS_TRAILING_SLASH_SUFFIX_TWO_ITEM = (
    "No hits in local-bin/encrypt-gh-token.sh, "
    "cycle-charge-flee/main/ was checked."
)
ACCEPTED_MISS_TRAILING_SLASH_SUFFIX_VERSION = (
    "No hits in local-bin/encrypt-gh-token.sh, "
    "cycle-charge-flee/v2/ was tested."
)
# The 3-item case is NOT an accepted miss -- a third bare identifier in the
# list still makes the claim fire, since `looks_like_one_path`'s `all()`
# fails on that item regardless of the coincidental one's own
# misclassification. Pinned as a positive regression, matching the
# reviewer's own verification.
TRAILING_SLASH_SUFFIX_THREE_ITEM_STILL_FIRES = (
    "The fingerprinted scripts: local-bin/encrypt-gh-token.sh, "
    "interval-labels, cycle-charge-flee/v2/ was checked."
)

# ai-config#2386 review round 10 (claude-review, comment 5436484201): a
# genuinely NEW false-positive gap, OUTSIDE the pre-dispositioned
# coincidental-slash-continuation class (round 9's standing statement) --
# this is a code path that performed no citation classification at all,
# not a member of the classified-but-imperfect family that block covers.
# The bulleted-list enumeration loop never called `looks_like_one_path`,
# so a bulleted list of genuine path citations -- the exact shape routes
# 1-5 spent five rounds closing for the inline form -- fired unfiltered.
# Both citations are the exact strings this file's own inline fixtures
# (`PATH_BOTH_SEGMENTS_HYPHENATED_1`/`_2`) already use as real content.
BULLETED_ALL_CITATIONS_MUST_NOT_FIRE = (
    "The fingerprinted scripts:\n"
    "- ai-config/claude-hook-adapter.py\n"
    "- local-bin/encrypt-gh-token.sh\n"
)
# A bulleted list mixing citations with recalled bare identifiers -- the
# composite shape the inline mixed-list fixtures (rounds 6-7) already
# cover -- must still fire, mirroring the inline `all()` semantics.
BULLETED_MIXED_CITATION_AND_IDENTIFIERS = (
    "The fingerprinted scripts:\n"
    "- ai-config/claude-hook-adapter.py\n"
    "- cycle-charge-flee\n"
    "- interval-labels\n"
)
# A bulleted list of a trailing-slash directory citation plus an
# extension-terminated one -- both citation FLAVORS this file's inline
# fixtures already cover, now exercised via the bullet path.
BULLETED_ALL_CITATIONS_TRAILING_SLASH_AND_EXTENSION = (
    "The fingerprinted scripts:\n"
    "- codex-skills/pre-push-review/\n"
    "- local-bin/encrypt-gh-token.sh\n"
)

# ACCEPTED RESIDUAL, found by the round-10 two-sided derivation sweep
# (ai-config#2386 comment 5436484201's own instruction to re-run it against
# bulleted forms) -- not requested by either of round 10's two findings, and
# confirmed NOT a regression from round 10's fix: reproduces identically
# against the pre-round-10 hook (`git show HEAD:hooks/...` before this PR's
# round-10 commit). Same root cause the inline route's own bare-segment
# misses had before ai-config#2404's fix -- `TOKEN` requires an internal
# separator, so "tests" in
# "tests/testthat.R" cannot match it -- but a DIFFERENT failure shape:
# `BULLET_TOKEN_RE` is anchored to a bullet's line start, so when the
# leading segment of a multi-segment path fails `TOKEN`, the WHOLE line
# fails to match (not a partial capture the way the inline route's
# mid-string truncation works), and the item is dropped from the token
# count entirely rather than misclassified. In a 2-item bulleted list this
# collapses the token count to 1 (the single bare identifier), which is
# below `find_claims`'s `len(tokens) < 2` floor, so the whole claim goes
# unrecognized. Scoped to exactly 2 items: at 3+ the remaining items supply
# enough tokens on their own regardless of this one's loss (swept and
# confirmed: 0 failures at n=3,4,5 against 30 sampled orderings each).
# Tracked as part of ai-config#2404, the same TOKEN-separator-requirement
# family as the fixtures above, rather than opened as a new issue.
BULLETED_ACCEPTED_MISS_BARE_WORD_LEADING_SEGMENT_TWO_ITEM = (
    "The fingerprinted scripts:\n"
    "- tests/testthat.R\n"
    "- warn-pr-create\n"
)

# REGRESSION, found by claude-review (ai-config#2386 round 11, comment
# 5436711690): round 10's `BULLET_TOKEN_RE` widening blindly swallowed the
# very next `/` after a captured token regardless of what followed it, so
# a coincidental bare-segment suffix ("v2" has no internal separator, no
# further `/{TOKEN}` hop matches) still left a trailing `/` folded into
# the capture -- `cycle-charge-flee/v2/` read as `cycle-charge-flee/`,
# satisfying `looks_like_citation`'s unconditional `text.endswith("/")`
# branch directly. Confirmed a genuine regression, not a member of the
# standing pre-disposition: fired correctly one commit before round 10
# (verified against `git show 6c6f7174e6:hooks/...`). Fixed by dropping
# the blind trailing `/?` from `BULLET_TOKEN_RE` and replacing it with
# `_bullet_dangling_extends`, a per-item check STRICTER than
# `looks_like_path_continuation` -- see that function's own docstring for
# why it deliberately does not accept this shape the way the inline
# route's route-9 residual does.
BULLETED_MIXED_CITATION_AND_COINCIDENTAL_TRAILING_SLASH_MUST_FIRE = (
    "The fingerprinted scripts:\n"
    "- ai-config/claude-hook-adapter.py\n"
    "- cycle-charge-flee/v2/\n"
)

# Reinforces the route-10 must-not-fire coverage against the round-11 fix's
# OWN mechanism: a genuine multi-segment citation whose MIDDLE segment is
# bare ("memories" has no internal separator) must still resolve via
# `_bullet_dangling_extends`'s extension-terminated branch, exactly as
# `ai-config/memories/tools.md` already does for the inline route
# (rounds 6-7). If this fixture ever starts firing, `_bullet_dangling_extends`
# has been narrowed too far.
BULLETED_ALL_CITATIONS_BARE_MIDDLE_SEGMENT = (
    "The fingerprinted scripts:\n"
    "- ai-config/memories/tools.md\n"
    "- local-bin/encrypt-gh-token.sh\n"
)

# ai-config#2386 round 12 (comment 5436859164): ENUM_BULLET_RE/BULLET_TOKEN_RE
# only recognized `-`/`*` as a bullet marker, so a numbered (ordered) list or
# a `+`-marker list -- both standard GFM syntax -- were entirely invisible:
# no match at all, not a misclassification. Fixed by widening both regexes'
# marker class to the shared `BULLET_MARKER` (`[-*+]|\d+\.`). Must-fire
# fixtures for both new marker types, using the same founding-incident
# identifiers (`cycle-charge-flee`, `interval-labels`, `group-attack`) the
# reviewer's own repro used.
NUMBERED_LIST_RECALLED_IDENTIFIERS = (
    "The fingerprinted scripts:\n"
    "1. cycle-charge-flee\n"
    "2. interval-labels\n"
    "3. group-attack\n"
)
PLUS_MARKER_LIST_RECALLED_IDENTIFIERS = (
    "The fingerprinted scripts:\n"
    "+ cycle-charge-flee\n"
    "+ interval-labels\n"
)
# Must-not-fire pair: the round-10/11 citation filtering must apply
# IDENTICALLY to the two new marker types, not just to `-`/`*`. Same
# citation strings as `BULLETED_ALL_CITATIONS_MUST_NOT_FIRE` above, just
# reformatted with the new markers.
NUMBERED_LIST_ALL_CITATIONS_MUST_NOT_FIRE = (
    "The fingerprinted scripts:\n"
    "1. ai-config/claude-hook-adapter.py\n"
    "2. local-bin/encrypt-gh-token.sh\n"
)
PLUS_MARKER_LIST_ALL_CITATIONS_MUST_NOT_FIRE = (
    "The fingerprinted scripts:\n"
    "+ ai-config/claude-hook-adapter.py\n"
    "+ local-bin/encrypt-gh-token.sh\n"
)
# A single list mixing marker TYPES (`-` then `1.`) -- confirms the shared
# `BULLET_MARKER` constant does not require uniform markers within one
# block, matching how a real forge comment's markdown might render even if
# a poster would not typically hand-type this way.
MIXED_MARKER_TYPES_RECALLED_IDENTIFIERS = (
    "The fingerprinted scripts:\n"
    "- cycle-charge-flee\n"
    "1. interval-labels\n"
)
# Trailing lazy-continuation line after the last marker line: covered
# without any code change (see the BULLET-LIST FORMAT COVERAGE note above
# BULLET_TOKEN_RE) -- pinned as a positive regression fixture so a future
# change to the block regex's `{2,}` boundary cannot silently break it.
TRAILING_LAZY_CONTINUATION_STILL_FIRES = (
    "The fingerprinted scripts:\n"
    "- cycle-charge-flee\n"
    "- interval-labels\n"
    "  continuing text here\n"
)
# A lazy continuation line BETWEEN two marker lines: explicitly out of
# scope (see the same note) -- pinned as a deliberate, documented accepted
# miss rather than left to comment alone, matching this file's own
# established practice for every other accepted gap.
ACCEPTED_MISS_LAZY_CONTINUATION_BETWEEN_MARKER_LINES = (
    "The fingerprinted scripts:\n"
    "- cycle-charge-flee\n"
    "  wraps here\n"
    "- interval-labels\n"
)
# Nested/indented sublist: covered via flattening, not deliberate nesting
# modeling (see the same note) -- pinned as a positive regression fixture
# for the recalled-identifier case and a must-not-fire fixture for the
# all-citations case, confirming the flattened item still passes through
# the existing citation filter correctly either way.
NESTED_SUBLIST_RECALLED_IDENTIFIERS = (
    "The fingerprinted scripts:\n"
    "- cycle-charge-flee\n"
    "  - interval-labels\n"
    "  - group-attack\n"
)
NESTED_SUBLIST_ALL_CITATIONS_MUST_NOT_FIRE = (
    "The fingerprinted scripts:\n"
    "- ai-config/claude-hook-adapter.py\n"
    "  - local-bin/encrypt-gh-token.sh\n"
)
# Ordered list with a `)` delimiter: explicitly out of scope (see the same
# note) -- pinned as a deliberate accepted miss, not a regression, since
# `BULLET_MARKER` never claimed to cover it.
ACCEPTED_MISS_ORDERED_LIST_PAREN_DELIMITER = (
    "The fingerprinted scripts:\n"
    "1) cycle-charge-flee\n"
    "2) interval-labels\n"
)
# List items inside a blockquote: explicitly out of scope, a pre-existing
# `visible_prose()` design decision rather than a round-12 gap -- pinned so
# a future change to blockquote stripping cannot silently change this
# without a test noticing.
ACCEPTED_MISS_BLOCKQUOTED_LIST = (
    "The fingerprinted scripts:\n"
    "> - cycle-charge-flee\n"
    "> - interval-labels\n"
)

# ai-config#2386 round 13 (comment 5437115827): GFM task-list checkboxes
# (`- [ ] item` / `- [x] item`) extracted ZERO tokens per item -- `[`
# matches neither the optional backtick nor TOKEN's required leading
# letter -- so the whole claim silently vanished below the 2-token floor,
# even though ENUM_BULLET_RE's block scan already matched. Fixed by
# tolerating an optional checkbox between the marker and the token. Must-
# fire fixtures for unchecked, checked (lowercase and uppercase x), and
# mixed checked/unchecked forms; a must-not-fire fixture confirming the
# citation filter applies identically with a checkbox present.
TASK_LIST_UNCHECKED_RECALLED_IDENTIFIERS = (
    "The fingerprinted scripts:\n"
    "- [ ] cycle-charge-flee\n"
    "- [ ] interval-labels\n"
)
TASK_LIST_CHECKED_LOWERCASE_RECALLED_IDENTIFIERS = (
    "The fingerprinted scripts:\n"
    "- [x] cycle-charge-flee\n"
    "- [x] interval-labels\n"
)
TASK_LIST_CHECKED_UPPERCASE_RECALLED_IDENTIFIERS = (
    "The fingerprinted scripts:\n"
    "- [X] cycle-charge-flee\n"
    "- [X] interval-labels\n"
)
TASK_LIST_MIXED_CHECKED_STATE_RECALLED_IDENTIFIERS = (
    "The fingerprinted scripts:\n"
    "- [ ] cycle-charge-flee\n"
    "- [x] interval-labels\n"
)
TASK_LIST_ALL_CITATIONS_MUST_NOT_FIRE = (
    "The fingerprinted scripts:\n"
    "- [ ] ai-config/claude-hook-adapter.py\n"
    "- [x] local-bin/encrypt-gh-token.sh\n"
)


def body_file_with(text):
    fh = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False,
                                     encoding="utf-8")
    fh.write(text)
    fh.close()
    return fh.name


def run_hook(command, cwd=None, tpath=""):
    """Run the hook end-to-end over an arbitrary Bash command; return stdout.

    Gives the subprocess a FRESH `TMPDIR` per call, per
    `test-remind-brief-premises.py`'s own runner: the hook's fire-once
    sentinel lives in `tempfile.gettempdir()`, keyed by a hash of the
    command and its claims, and this suite calls the hook many times with
    overlapping (command, claim) pairs (the same incident text posted via
    `--body-file` and then again via inline `--body`, for instance). Without
    isolation a sentinel written by one case silently suppresses a LATER
    case in the same test run -- and, worse, silently suppresses a case in a
    SEPARATE run of this file minutes later, since the real `/tmp` sentinel
    outlives the process. Python's `tempfile.gettempdir()` checks `TMPDIR`
    first on every platform this suite runs on, so this is enough.
    """
    tmpdir = tempfile.mkdtemp()
    try:
        payload = {"tool_name": "Bash", "tool_input": {"command": command},
                   "cwd": cwd or os.getcwd(), "transcript_path": tpath}
        child_env = dict(os.environ, TMPDIR=tmpdir, TMP=tmpdir, TEMP=tmpdir)
        child_env.pop("ANTIGRAVITY_AGENT", None)
        proc = subprocess.run([sys.executable, SUBJECT], input=json.dumps(payload),
                              capture_output=True, text=True,
                              env=child_env)
        return proc.stdout.strip()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# --------------------------------------------------------------------------
# Unit-level checks on the pure functions
# --------------------------------------------------------------------------

def vocabulary_checks(mod):
    """The number words above twelve, added 2026-09-23.

    The founding case is a real miscount posted to a Morrison-Lab/mlg pull
    request body: "Fourteen such references remain in text at this head",
    where the true figure was 23. It matched nothing, because the vocabulary
    stopped at `twelve`.

    The widening MOVES the set rather than holding it fixed, which is the
    reading to carry away from it.
    `scripts/measure-cardinality-vocabulary.py` is the instrument and owns
    every figure: run it for the counts, which it prints beside what it
    examined. Two things about them decide whether the widening earned its
    place, and the script reports both -- whether the newly flagged bodies
    carry a positional line reference rather than a count, and how many of
    the gained claims are counts of things (`Fourteen markdown files`,
    `Fifteen tests`), the shape the widening was written for.

    Every case here was confirmed by mutation to go red, and the note on each
    names the mutation that kills it. Two earlier drafts of this block --
    "sixteenth" and "fortifications" as word-boundary cases -- are deliberately
    absent: no single-token mutation turns either red, because no vocabulary
    word occurs in "fortifications" at all, and "sixteenth" stays unreachable
    when the trailing boundary and the whitespace requirement are each removed
    on their own. Removing both at once does reach it, through the shorter
    "six" alternative, but that is a compound mutation rather than the single
    one each case here is written against. A case that passes under every
    single-token mutation tests nothing.
    """
    # Each positive case asserts the WHOLE return value rather than that some
    # cardinality claim is present. The quoted span is what reaches the
    # warning a reader acts on, so a case that only counts kinds would pass
    # over a truncated or over-long quote -- which is exactly the defect the
    # hyphen cases below exist for.
    #
    # Dies when the teens branch is dropped from CARDINALITY_COUNT.
    check("a teens number word is a cardinality claim",
          mod.find_claims(
              "Fourteen such references remain in text at this head."),
          [("cardinality", "Fourteen such references")])
    # Dies when the tens branch is dropped, while the teens case stays green
    # -- so the two branches are pinned separately rather than together.
    check("a tens number word is a cardinality claim",
          mod.find_claims("Ninety rows were rewritten."),
          [("cardinality", "Ninety rows")])
    # Dies when the `|hundred` alternative is dropped, while the tens case
    # stays green -- measured in both directions, so these two are pinned
    # separately rather than together. They share one source line
    # (`|{CARDINALITY_TENS}|hundred`), which is what made an earlier revision
    # of this comment claim the tens branch killed this case too; dropping
    # that branch alone leaves `|hundred` intact and this case passing.
    check("`hundred` is a cardinality claim",
          mod.find_claims("A hundred files still carry it."),
          [("cardinality", "hundred files")])
    # Dies when the hyphenated compound alternative is dropped: the match
    # then restarts at the trailing word and the quote reads "three files",
    # silently dropping the tens digit from a figure the hook is about to
    # ask someone to justify.
    #
    # Its POSITION in the alternation is not what these two cases pin --
    # moving it after the bare ones words was measured to keep both green,
    # because the engine backtracks within the group at the same start
    # position rather than committing to the first alternative that begins
    # to match. Ordering it first is readability, not correctness.
    check("a hyphenated compound keeps its tens word in the quote",
          mod.find_claims("Twenty-three files remain unchanged."),
          [("cardinality", "Twenty-three files")])
    # The same alternative, at the top of its range, where the trailing word
    # is itself a tens-range word rather than a small one.
    check("a hyphenated compound at the top of the range",
          mod.find_claims("Ninety-nine files still fail."),
          [("cardinality", "Ninety-nine files")])
    # Dies when the compound alternative admits anything after the hyphen
    # (`-[a-z]+` rather than the ones words), which is the whole of why this
    # string yields nothing: `odd` is not a ones word, so the compound
    # alternative rejects it exactly as it would reject `Twenty-purple`.
    #
    # An earlier revision of this comment read the outcome as a designed
    # exemption for hedged approximations, on the same reasoning that exempts
    # a negated `no` above. That reading is wrong twice over, and
    # ai-config#3907 measures both halves. Nothing in `CARDINALITY_RE`
    # recognises a hedge: `Roughly fifty files` and `Several hundred files`
    # both flag, because the match begins at the count itself. And the cost
    # runs the opposite way from `no` -- the hook exists to catch a figure
    # nobody counted, and "roughly" is what an author writes when they did
    # not count -- so an exemption here would remove recall rather than
    # protect trust. So this case pins the OUTCOME, which the mutation below
    # makes worth pinning, and asserts nothing about hedges.
    #
    # Two earlier drafts of this case tested nothing, and both read as
    # discriminating. "The twenty-first commit touched it" carries no plural
    # noun at all, so the pattern's trailing group never matches whatever the
    # vocabulary admits. Pluralizing it to "the twenty-first commits were
    # dropped" does not fix that: `find_claims` filters every match through
    # `LISTABLE_NOUN_RE`, and `commits` is not listable, so the claim is
    # dropped one step later than before and just as silently. Measured under
    # the mutation, this phrasing yields
    # [("cardinality", "Twenty-odd files")]; under the real pattern, [].
    check("a compound with a non-ones word after the hyphen is not a count",
          mod.find_claims("Twenty-odd files still carry it."), [])
    # Dies when CARDINALITY_RE's LEADING \b is removed, which lets a number
    # word embedded at the end of an ordinary word start a match. This guard
    # predates the widening; the case is here because the widening edits the
    # pattern that carries it.
    check("a number word inside a longer word is not a count",
          mod.find_claims("I asked someone files be renamed."), [])
    # Dies when `no` is restored to CARDINALITY_COUNT. The negation exemption
    # predates this change and the widening must not undo it: "no matches" is
    # hedging, not a derived figure someone could have gotten wrong.
    check("a negation is still not a cardinality claim",
          mod.find_claims("No occurrences found in that file."), [])


def unit_checks(mod):
    # find_claims: the incident text yields both claim shapes.
    claims = mod.find_claims(INCIDENT_BODY)
    kinds = sorted(k for k, _ in claims)
    check("find_claims on the incident text finds both claim kinds",
          kinds, ["cardinality", "enumeration"])
    check("find_claims cardinality quote names the count",
          any(q == "18 files" for k, q in claims if k == "cardinality"), True)
    check("find_claims enumeration quote carries the hyphenated list",
          any("cycle-charge-flee" in q for k, q in claims if k == "enumeration"),
          True)

    # False positive guards: an ordinary ARD summary and a non-listable
    # cardinality claim must both find nothing.
    check("find_claims silent on an ARD disposition summary",
          mod.find_claims(ARD_SUMMARY), [])
    check("find_claims silent on a non-listable cardinality claim",
          mod.find_claims(NON_LISTABLE), [])

    # A plain content claim ("CLAUDE.md carries...") with no count and no
    # hyphenated list is not this hook's concern either.
    check("find_claims silent on a bare content assertion",
          mod.find_claims("CLAUDE.md carries the units convention."), [])

    # Regression: bug 1 (adjective between count and noun).
    claims = mod.find_claims(CARDINALITY_WITH_ADJECTIVE)
    check("find_claims catches a count with an adjective before the noun",
          claims, [("cardinality", "18 new files")])

    # Regression: bug 2 (routine review-summary phrasing must stay silent).
    check("find_claims silent on routine 'found N issues'/'N commits' phrasing",
          mod.find_claims(ROUTINE_REVIEW_PHRASING), [])

    # Review-housekeeping words (findings, PRs, commits, issues, fixes, bugs)
    # are deliberately excluded from LISTABLE_NOUN_PATTERN (ai-config#3901).
    for excluded in ("findings", "PRs", "commits", "issues", "fixes", "bugs"):
        check(f"LISTABLE_NOUN_RE excludes review-housekeeping noun '{excluded}'",
              bool(mod.LISTABLE_NOUN_RE.fullmatch(excluded)), False)

    # Regression: bug 2's path-citation variant, both shapes.
    check("find_claims silent on a skills/<slug>/SKILL.md path citation",
          mod.find_claims(PATH_CITATION), [])
    check("find_claims silent on a noun-prefixed compound-identifier path",
          mod.find_claims(COMPOUND_IDENTIFIER_PATH), [])

    # New coverage: a bulleted-list enumeration (finding 4).
    claims = mod.find_claims(BULLETED_LIST)
    check("find_claims catches a bulleted-list enumeration",
          any(k == "enumeration" and "cycle-charge-flee" in q
              for k, q in claims),
          True)

    # Regression: round 2 of the same review -- fixing bug 1's backtracking
    # exposed a gap with no sentence/paragraph boundary. Must stay silent.
    check("find_claims silent on a count and noun split by a sentence period",
          mod.find_claims(CROSS_SENTENCE_PERIOD), [])
    check("find_claims silent on a count and noun split by a paragraph break",
          mod.find_claims(CROSS_PARAGRAPH_NEWLINE), [])

    # Regression: PR #2386 review round 1 -- ENUM_RE's noun-adjacent guard
    # did not stop a DIFFERENT listable noun earlier in the sentence from
    # swallowing a bare directory segment plus its slash into the gap.
    check("find_claims silent when an earlier noun's gap swallows a path",
          mod.find_claims(PATH_CITATION_WITH_EARLIER_NOUN), [])
    check("find_claims silent on the same shape before a bulleted list",
          mod.find_claims(PATH_CITATION_BEFORE_BULLETS), [])

    # Regression: found while verifying the fix above, in the same repro
    # sentence -- CARDINALITY_RE's COUNT treated "no" as a numeral, so a
    # negation ("no dead branches") read as a cardinality claim. "zero"
    # stays a real, checkable count.
    check("find_claims silent on a negation with a listable noun",
          mod.find_claims(NEGATION_WITH_LISTABLE_NOUN), [])
    check("find_claims still catches an explicit 'zero' cardinality claim",
          mod.find_claims(ZERO_IS_KEPT), [("cardinality", "zero files")])

    # Regression: PR #2386 review round 2 -- a THIRD route to the path-
    # citation class. A two-segment path whose directory AND filename are
    # both independently hyphen/dot-shaped satisfies ENUM_RE's own two-token
    # clause directly, with no gap-crossing trick and the noun adjacent.
    check("find_claims silent on a hyphenated-directory/hyphenated-file path (1)",
          mod.find_claims(PATH_BOTH_SEGMENTS_HYPHENATED_1), [])
    check("find_claims silent on a hyphenated-directory/hyphenated-file path (2)",
          mod.find_claims(PATH_BOTH_SEGMENTS_HYPHENATED_2), [])
    check("find_claims silent on a hyphenated-directory/hyphenated-file path (3)",
          mod.find_claims(PATH_BOTH_SEGMENTS_HYPHENATED_3), [])

    # True-positive counter-cases the round-2 fix must NOT break: a genuine
    # two-item enumeration, slash- or comma-joined, whose second item is not
    # itself filename-shaped.
    claims = mod.find_claims(TWO_ITEM_SLASH_LIST_NOT_A_PATH)
    check("find_claims still catches a genuine 2-item slash list (not a path)",
          any(k == "enumeration" and "brace-vs-unbraced-charge" in q
              for k, q in claims),
          True)
    claims = mod.find_claims(TWO_ITEM_COMMA_LIST)
    check("find_claims still catches a genuine 2-item comma list",
          any(k == "enumeration" and "cycle-charge-flee" in q
              for k, q in claims),
          True)

    # looks_like_one_path unit checks: the classifier itself, isolated from
    # the surrounding regex.
    check("looks_like_one_path rejects a 2-item slash pair ending in an extension",
          mod.looks_like_one_path("local-bin/encrypt-gh-token.sh"), True)
    check("looks_like_one_path keeps a 2-item slash pair with no extension",
          mod.looks_like_one_path("brace-vs-unbraced-charge/defensive-doctrine-plan"),
          False)
    check("looks_like_one_path keeps a comma-joined pair even with an extension",
          mod.looks_like_one_path("foo.py, bar.py"), False)
    # Round 4 generalized past exactly-two-items: a 3+-item slash list
    # extension-terminated at the end IS now rejected as one path -- this
    # assertion is the inverse of round 3's own (now superseded) fixture,
    # which pinned the pre-generalization "3+ items always keeps firing"
    # behaviour the review found too narrow.
    check("looks_like_one_path rejects a 3+-item slash list, extension-terminated",
          mod.looks_like_one_path("a-b/c-d/e-f.py"), True)
    check("looks_like_one_path keeps a 3+-item slash list with no extension",
          mod.looks_like_one_path("a-b/c-d/e-f"), False)
    # Review round 5 (comment 5435642539) design decision: comma-joined
    # PATH citations (each piece independently `/`-shaped and extension-
    # terminated) are now rejected regardless of how many there are.
    check("looks_like_one_path rejects a comma-joined pair of path citations",
          mod.looks_like_one_path(
              "ai-config/claude-hook-adapter.py, local-bin/encrypt-gh-token.sh"),
          True)
    check("looks_like_one_path rejects a comma-joined TRIPLE of path citations",
          mod.looks_like_one_path(
              "scripts/alpha.py, scripts/beta.py, scripts/gamma.py"),
          True)
    # The mirror: a comma-joined pair where only ONE piece is path-shaped
    # must still fire -- `all()` over the pieces is load-bearing, not `any()`.
    check("looks_like_one_path keeps a mixed pair (one path, one bare identifier)",
          mod.looks_like_one_path(
              "ai-config/claude-hook-adapter.py, interval-labels"),
          False)

    # Regression: PR #2386 review round 4 -- the length-generalized fix.
    check("find_claims silent on a 3-segment hyphenated path",
          mod.find_claims(PATH_THREE_SEGMENTS_HYPHENATED), [])
    check("find_claims silent on a many-segment hyphenated path",
          mod.find_claims(PATH_MANY_SEGMENTS_HYPHENATED), [])

    # Regression: PR #2386 review round 5 -- the adversarial-sweep fixes.
    check("find_claims silent on an uncommon-extension path citation",
          mod.find_claims(PATH_UNCOMMON_EXTENSION), [])
    check("find_claims silent on a bare trailing-slash directory reference",
          mod.find_claims(PATH_TRAILING_SLASH_DIRECTORY), [])
    check("find_claims silent on a domain-plus-path citation",
          mod.find_claims(PATH_DOMAIN_SHAPED), [])
    # The pinned accepted miss (see the fixture's own comment): dropping the
    # "no earlier item extension-shaped" refinement silences this too. A
    # future change that touches looks_like_one_path should see this flip
    # rather than silently regaining (and losing) coverage either way.
    check("find_claims ACCEPTS missing a slash-only multi-file list (documented)",
          mod.find_claims(ACCEPTED_MISS_SLASH_ONLY_MULTI_FILE_LIST), [])

    # Regression: review round 5 (comment 5435642539) -- the design-decision
    # fix. A comma-joined pair (or triple) of independent path citations
    # must stay silent, whichever literal strings are used.
    check("find_claims silent on a comma-joined path pair (repro 1)",
          mod.find_claims(PATH_PAIR_COMMA_JOINED), [])
    check("find_claims silent on a comma-joined path pair (repro 2)",
          mod.find_claims(PATH_PAIR_COMMA_JOINED_2), [])
    check("find_claims silent on a comma-joined path pair (distinct mechanism check)",
          mod.find_claims(PATH_PAIR_COMMA_JOINED_3), [])
    # The pinned NEW accepted miss the design decision trades away: a
    # genuine comma-joined enumeration of several FULL paths (directory and
    # extension both present, no count attached) is no longer flagged as an
    # enumeration claim. See the fixture's own comment for the rationale.
    check("find_claims ACCEPTS missing a genuine all-paths comma list (documented)",
          mod.find_claims(ACCEPTED_MISS_GENUINE_ALL_PATHS_COMMA_LIST), [])
    # The mirror true positive the boundary is drawn to preserve: bare
    # filenames (no directory, so no internal `/`) joined by a comma are
    # never citations under the item-level test, so this still fires.
    claims = mod.find_claims(BARE_FILENAMES_COMMA_JOINED)
    check("find_claims still catches a comma-joined list of bare filenames",
          any(k == "enumeration" and "foo.py" in q for k, q in claims),
          True)

    # Regression: review round 6 (comment 5435782017) -- the false-negative
    # fix. A mixed list (one citation, several recalled identifiers) must
    # fire in EVERY ordering, for both citation flavors.
    for label, fixture in [
        ("trailing-slash, citation FIRST", MIXED_LIST_CITATION_FIRST_TRAILING_SLASH),
        ("trailing-slash, citation MIDDLE", MIXED_LIST_CITATION_MIDDLE_TRAILING_SLASH),
        ("trailing-slash, citation LAST", MIXED_LIST_CITATION_LAST_TRAILING_SLASH),
        ("extension-terminated, citation FIRST", MIXED_LIST_CITATION_FIRST_EXTENSION),
        ("extension-terminated, citation MIDDLE", MIXED_LIST_CITATION_MIDDLE_EXTENSION),
        ("extension-terminated, citation LAST", MIXED_LIST_CITATION_LAST_EXTENSION),
    ]:
        claims = mod.find_claims(fixture)
        enum_claims = [c for c in claims if c[0] == "enumeration"]
        check(f"find_claims catches a mixed list ({label})",
              bool(enum_claims), True)

    # All-citations lists in the same orderings must stay silent -- the
    # false-negative fix must not reopen route 5.
    for label, fixture in [
        ("trailing-slash FIRST", ALL_CITATIONS_ORDER_TRAILING_SLASH_FIRST),
        ("trailing-slash MIDDLE", ALL_CITATIONS_ORDER_TRAILING_SLASH_MIDDLE),
        ("trailing-slash LAST", ALL_CITATIONS_ORDER_TRAILING_SLASH_LAST),
    ]:
        claims = mod.find_claims(fixture)
        enum_claims = [c for c in claims if c[0] == "enumeration"]
        check(f"find_claims stays silent on an all-citations list ({label})",
              enum_claims, [])

    # Regression: the adjacent false positive found while verifying round 6
    # -- a truncated citation fragment (from the separate, pre-existing
    # bare-segment limitation, ai-config#2404) must not be misread as a
    # bare identifier.
    check("find_claims silent on a truncated-citation-fragment pair",
          mod.find_claims(TRUNCATED_CITATION_FRAGMENT), [])

    # ai-config#2404: a citation with a bare segment, mixed with recalled
    # bare identifiers, must now be seen -- one fixture per bare-segment
    # position, since each defeated `TOKEN` by a different route.
    for label, text in (
        ("bare middle segment", BARE_MIDDLE_SEGMENT_MIXED_LIST),
        ("bare leading segment", BARE_LEADING_SEGMENT_MIXED_LIST),
        ("bare trailing segment", BARE_TRAILING_SEGMENT_MIXED_LIST),
    ):
        claims = mod.find_claims(text)
        enum_claims = [c for c in claims if c[0] == "enumeration"]
        check(f"find_claims catches a mixed list citing a path with a {label}",
              bool(enum_claims), True)
    # The precision half of the same fix: an item still needs one
    # TOKEN-shaped segment, so an all-bare span stays invisible.
    check("find_claims silent on an ordinary prose slash pair",
          mod.find_claims(PROSE_SLASH_PAIR_MUST_NOT_FIRE), [])
    check("find_claims silent on a comma-joined pair of all-bare directories",
          mod.find_claims(ALL_BARE_DIRECTORY_PAIR_MUST_NOT_FIRE), [])
    check("find_claims silent on a bare-segment path cited on its own",
          mod.find_claims(BARE_SEGMENT_PATH_ALONE_MUST_NOT_FIRE), [])
    check("find_claims silent on a list of only bare-segment citations",
          mod.find_claims(ALL_BARE_SEGMENT_CITATIONS_MUST_NOT_FIRE), [])
    check("find_claims silent on an extension-less pair of bare-segment citations",
          mod.find_claims(EXTENSION_LESS_BARE_SEGMENT_CITATIONS_MUST_NOT_FIRE), [])
    # The mixed shape: an extension-less bare-segment citation beside one
    # that ends in an extension. All four orderings, since the clause that
    # recognizes them is quantified over the whole list.
    for label, fixture in (
        ("extension-less first",
         MIXED_BARE_SEGMENT_CITATIONS_EXTENSION_LESS_FIRST_MUST_NOT_FIRE),
        ("extension-less last",
         MIXED_BARE_SEGMENT_CITATIONS_EXTENSION_LESS_LAST_MUST_NOT_FIRE),
        ("three items, extension-less first",
         MIXED_BARE_SEGMENT_CITATIONS_THREE_ITEM_EXTENSION_LESS_FIRST_MUST_NOT_FIRE),
        ("three items, extension-less last",
         MIXED_BARE_SEGMENT_CITATIONS_THREE_ITEM_EXTENSION_LESS_LAST_MUST_NOT_FIRE),
    ):
        check(f"find_claims silent on a mixed extension/extension-less citation list ({label})",
              mod.find_claims(fixture), [])
    claims = mod.find_claims(ACCEPTED_MISFIRE_EXTENSION_LESS_BESIDE_ALL_TOKEN)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims ACCEPTS misfiring on an extension-less citation beside an all-TOKEN one",
          bool(enum_claims), True)
    claims = mod.find_claims(ACCEPTED_MISFIRE_ALL_TOKEN_DIRECTORY_BESIDE_FILE)
    check("find_claims ACCEPTS misfiring on an all-TOKEN directory beside a file citation",
          [c[0] for c in claims], ["enumeration"])
    check("find_claims ACCEPTS missing an unspaced slash-joined identifier list",
          mod.find_claims(ACCEPTED_MISS_UNSPACED_SLASH_IDENTIFIER_LIST), [])
    # The separator half of the same fix: an unspaced `/` is path
    # structure, so a lone extension-less path is one item and can never
    # reach ENUM_RE's two-item minimum.
    check("find_claims silent on an extension-less bare-segment path alone",
          mod.find_claims(EXTENSION_LESS_PATH_ALONE_MUST_NOT_FIRE), [])
    check("find_claims silent on an extension-less all-hyphenated path alone",
          mod.find_claims(EXTENSION_LESS_HYPHENATED_PATH_ALONE_MUST_NOT_FIRE), [])
    claims = mod.find_claims(NUMBERED_SEGMENT_MIXED_LIST_MUST_FIRE)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims catches a mixed list citing a path with a numeric segment",
          bool(enum_claims), True)
    # PATH_TOKEN itself: one TOKEN-shaped segment is mandatory, bare ones
    # are optional on either side of it.
    for ok in ("ai-config/memories/tools.md", "Support/glab-cli/config.yml",
               "Morrison-Lab/gha", "tests/testthat.R", "cycle-charge-flee"):
        check(f"PATH_TOKEN parses {ok}",
              bool(re.fullmatch(mod.PATH_TOKEN, ok)), True)
    for bad in ("shared/workflow", "and/or", "CI/CD", "memories"):
        check(f"PATH_TOKEN rejects {bad}",
              bool(re.fullmatch(mod.PATH_TOKEN, bad)), False)
    check("looks_like_citation recognizes a bare fragment via a bare '/' continuation",
          mod.looks_like_citation("ai-config", continuation="/"), True)
    check("looks_like_citation still requires internal '/' with no continuation",
          mod.looks_like_citation("ai-config", continuation=""), False)
    # Regression: PR #2386 review round 7 -- the refined continuation check.
    # A coincidental slash (a date, a branch name) must NOT promote a bare
    # identifier to citation status, even though it has the exact same
    # single-character shape as the truncated-fragment case above.
    check("looks_like_citation rejects a coincidental digit-led continuation",
          mod.looks_like_citation("cycle-charge-flee", continuation="/2026"), False)
    check("looks_like_citation rejects a coincidental bare-word continuation",
          mod.looks_like_citation("cycle-charge-flee", continuation="/main"), False)
    check("looks_like_citation still accepts a genuine multi-hop continuation",
          mod.looks_like_citation("ai-config", continuation="/memories/tools.md"), True)

    # Regression: review round 7 (comment 5436013319) -- the refined
    # continuation fix. The reviewer's own two repro sentences, plus the
    # citation-first ordering, must fire; the coincidental-slash-item-first
    # ordering is a pinned, documented, accepted miss (see the fixture's
    # own comment -- a different mechanism than this round's fix, tracked
    # as an addendum to ai-config#2404).
    for label, fixture in [
        ("digit suffix, citation first", COINCIDENTAL_SLASH_DIGIT_SUFFIX),
        ("branch suffix, citation first", COINCIDENTAL_SLASH_BRANCH_SUFFIX),
        ("citation first, coincidental item middle", COINCIDENTAL_SLASH_CITATION_FIRST),
    ]:
        claims = mod.find_claims(fixture)
        enum_claims = [c for c in claims if c[0] == "enumeration"]
        check(f"find_claims catches a mixed list with a coincidental slash ({label})",
              bool(enum_claims), True)
    claims = mod.find_claims(COINCIDENTAL_SLASH_ITEM_FIRST_MUST_FIRE)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims catches a list starting with the coincidental-slash item",
          bool(enum_claims), True)

    # Regression: review round 8 (comment 5436238489), renamed in round 10
    # (comment 5436484201) and split again by ai-config#2404's fix -- see
    # the fixtures' own comment. The 3-item sentence now fires; the 2-item
    # one stays a pinned, tested accepted miss, via the extension check.
    check("find_claims ACCEPTS missing a 2-item list ending in a version tail",
          mod.find_claims(ACCEPTED_MISS_VERSION_TAIL_BARE_LEADING_SEGMENT_TWO_ITEM), [])
    claims = mod.find_claims(BARE_SEGMENT_PATH_MIXED_THREE_ITEM_MUST_FIRE)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims catches a 3-item list whose citation has a bare segment",
          bool(enum_claims), True)
    # The genuine extension-vs-version-tail confusion, confirmed reachable
    # via a different repro shape (see the fixture's own comment) -- this
    # is what ai-config#2404's letter-required-extension remedy would
    # actually need to close, unlike the two fixtures directly above.
    check("find_claims ACCEPTS missing a 2-item list via a genuine version-tail extension match",
          mod.find_claims(ACCEPTED_MISS_GENUINE_EXTENSION_VS_VERSION_TWO_ITEM), [])

    # Regression: review round 9 (comment 5436345773) -- the third variant,
    # in looks_like_path_continuation()'s bare-trailing-slash branch. Both
    # of the reviewer's own repro sentences, pinned as deliberate, tested
    # accepted misses; the 3-item case is pinned as a POSITIVE regression
    # (it still fires), matching the reviewer's own verification.
    check("find_claims ACCEPTS missing a 2-item list with a trailing-slash-suffix citation",
          mod.find_claims(ACCEPTED_MISS_TRAILING_SLASH_SUFFIX_TWO_ITEM), [])
    check("find_claims ACCEPTS missing a 2-item list with a version+trailing-slash citation",
          mod.find_claims(ACCEPTED_MISS_TRAILING_SLASH_SUFFIX_VERSION), [])
    claims = mod.find_claims(TRAILING_SLASH_SUFFIX_THREE_ITEM_STILL_FIRES)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims still catches the 3-item trailing-slash-suffix case (masked, not fixed)",
          bool(enum_claims), True)

    # Regression: review round 10 (comment 5436484201) -- a genuinely new,
    # out-of-class false positive: the bulleted-list loop never filtered
    # through looks_like_one_path the way the inline loop always has.
    check("find_claims silent on a bulleted list of genuine path citations",
          mod.find_claims(BULLETED_ALL_CITATIONS_MUST_NOT_FIRE), [])
    check("find_claims silent on a bulleted trailing-slash + extension citation pair",
          mod.find_claims(BULLETED_ALL_CITATIONS_TRAILING_SLASH_AND_EXTENSION), [])
    claims = mod.find_claims(BULLETED_MIXED_CITATION_AND_IDENTIFIERS)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims still catches a bulleted mixed citation+identifier list",
          bool(enum_claims), True)
    # Accepted residual (found by round 10's own two-sided sweep, confirmed
    # pre-existing -- see the fixture's comment): a bulleted 2-item list
    # loses this one to token-count collapse, the bulleted-route sibling of
    # the inline route's own pre-ai-config#2404 bare-segment misses.
    check("find_claims ACCEPTS missing a bulleted 2-item list via bare-word leading-segment truncation",
          mod.find_claims(BULLETED_ACCEPTED_MISS_BARE_WORD_LEADING_SEGMENT_TWO_ITEM), [])

    # Regression: review round 11 (comment 5436711690) -- round 10's own
    # BULLET_TOKEN_RE widening blindly folded a coincidental trailing `/`
    # into the capture; must fire again now that the fix is in.
    claims = mod.find_claims(BULLETED_MIXED_CITATION_AND_COINCIDENTAL_TRAILING_SLASH_MUST_FIRE)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims catches a bulleted mixed list with a coincidental trailing-slash suffix",
          bool(enum_claims), True)
    check("find_claims silent on a bulleted citation with a bare middle segment",
          mod.find_claims(BULLETED_ALL_CITATIONS_BARE_MIDDLE_SEGMENT), [])

    # Regression: review round 12 (comment 5436859164) -- numbered and
    # `+`-marker lists were entirely invisible (no match, not a
    # misclassification). Fixed via the shared BULLET_MARKER constant.
    claims = mod.find_claims(NUMBERED_LIST_RECALLED_IDENTIFIERS)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims catches a numbered list of recalled identifiers",
          bool(enum_claims), True)
    claims = mod.find_claims(PLUS_MARKER_LIST_RECALLED_IDENTIFIERS)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims catches a plus-marker list of recalled identifiers",
          bool(enum_claims), True)
    check("find_claims silent on a numbered list of genuine path citations",
          mod.find_claims(NUMBERED_LIST_ALL_CITATIONS_MUST_NOT_FIRE), [])
    check("find_claims silent on a plus-marker list of genuine path citations",
          mod.find_claims(PLUS_MARKER_LIST_ALL_CITATIONS_MUST_NOT_FIRE), [])
    claims = mod.find_claims(MIXED_MARKER_TYPES_RECALLED_IDENTIFIERS)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims catches a list mixing hyphen and numbered markers",
          bool(enum_claims), True)

    # BULLET-LIST FORMAT COVERAGE sweep (round 12): each shape enumerated
    # in the class doc-comment above BULLET_TOKEN_RE, pinned as either a
    # positive regression fixture (covered) or a deliberate accepted miss
    # (explicitly out of scope), matching what was actually verified.
    claims = mod.find_claims(TRAILING_LAZY_CONTINUATION_STILL_FIRES)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims still fires with a trailing lazy-continuation line",
          bool(enum_claims), True)
    check("find_claims ACCEPTS missing a list split by a mid-list lazy-continuation line",
          mod.find_claims(ACCEPTED_MISS_LAZY_CONTINUATION_BETWEEN_MARKER_LINES), [])
    claims = mod.find_claims(NESTED_SUBLIST_RECALLED_IDENTIFIERS)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims catches a nested/indented sublist of recalled identifiers",
          bool(enum_claims), True)
    check("find_claims silent on a nested/indented sublist of genuine path citations",
          mod.find_claims(NESTED_SUBLIST_ALL_CITATIONS_MUST_NOT_FIRE), [])
    check("find_claims ACCEPTS missing an ordered list using a ')' delimiter",
          mod.find_claims(ACCEPTED_MISS_ORDERED_LIST_PAREN_DELIMITER), [])
    check("find_claims ACCEPTS missing a blockquoted list",
          mod.find_claims(ACCEPTED_MISS_BLOCKQUOTED_LIST), [])

    # Regression: review round 13 (comment 5437115827) -- GFM task-list
    # checkboxes extracted zero tokens per item, silently discarding the
    # whole claim below the 2-token floor. Fixed via an optional checkbox
    # tolerated between the marker and the token.
    claims = mod.find_claims(TASK_LIST_UNCHECKED_RECALLED_IDENTIFIERS)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims catches an unchecked task list of recalled identifiers",
          bool(enum_claims), True)
    claims = mod.find_claims(TASK_LIST_CHECKED_LOWERCASE_RECALLED_IDENTIFIERS)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims catches a lowercase-checked task list of recalled identifiers",
          bool(enum_claims), True)
    claims = mod.find_claims(TASK_LIST_CHECKED_UPPERCASE_RECALLED_IDENTIFIERS)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims catches an uppercase-checked task list of recalled identifiers",
          bool(enum_claims), True)
    claims = mod.find_claims(TASK_LIST_MIXED_CHECKED_STATE_RECALLED_IDENTIFIERS)
    enum_claims = [c for c in claims if c[0] == "enumeration"]
    check("find_claims catches a task list mixing checked and unchecked items",
          bool(enum_claims), True)
    check("find_claims silent on a task list of genuine path citations",
          mod.find_claims(TASK_LIST_ALL_CITATIONS_MUST_NOT_FIRE), [])

    # Discharge: a counting command in the body's own code span discharges
    # a cardinality claim; a bare listing command does NOT (needs COUNT).
    body_with_count_deriv = "There are `grep -rc fingerprint scripts/` -- 18 files."
    check("cardinality discharged by an in-body counting command",
          mod._derived_in_body(body_with_count_deriv, need_count=True), True)
    body_with_list_deriv_only = "There are `grep -rl fingerprint scripts/` -- 18 files."
    check("cardinality NOT discharged by an in-body listing-only command",
          mod._derived_in_body(body_with_list_deriv_only, need_count=True), False)
    check("enumeration IS discharged by an in-body listing-only command",
          mod._derived_in_body(body_with_list_deriv_only, need_count=False), True)

    # Discharge: a deriving command in another segment of the same Bash
    # call, with the body substring removed so the body's own prose cannot
    # accidentally satisfy this.
    body = "There are 18 files fingerprinted."
    cmd_with_sibling_deriv = f'grep -rc fingerprint scripts/; gh pr comment 1 --body "{body}"'
    check("cardinality discharged by a sibling-segment counting command",
          mod._derived_in_other_segments(cmd_with_sibling_deriv, body,
                                          need_count=True), True)
    cmd_no_deriv = f'gh pr comment 1 --body "{body}"'
    check("cardinality NOT discharged with no deriving command anywhere",
          mod._derived_in_other_segments(cmd_no_deriv, body, need_count=True),
          False)


# --------------------------------------------------------------------------
# End-to-end cases
# --------------------------------------------------------------------------

def end_to_end_checks():
    # True positive: --body-file reading the incident text off disk.
    path = body_file_with(INCIDENT_BODY)
    out = run_hook(f"gh pr comment 1401 -R Morrison-Lab/sparta --body-file {path}")
    check("true positive (--body-file): hook fires", bool(out), True)
    if out:
        payload = json.loads(out)
        ctx = (payload.get("hookSpecificOutput") or {}).get("additionalContext")
        check("true positive: additionalContext names the unverified claims",
              bool(ctx and "18 files" in ctx), True)
        check("true positive: systemMessage is present",
              "systemMessage" in payload, True)
        check("true positive: no permissionDecision key",
              "permissionDecision" in json.dumps(payload), False)

    # True positive: an inline --body literal, same claim.
    out = run_hook(
        'gh pr comment 1401 -R Morrison-Lab/sparta --body '
        f'"{INCIDENT_BODY}"'
    )
    check("true positive (inline --body): hook fires", bool(out), True)

    # True positive: gh api against a .../comments endpoint with -F body=@file.
    path2 = body_file_with(INCIDENT_BODY)
    out = run_hook(
        "gh api repos/Morrison-Lab/sparta/issues/1401/comments "
        f"-F body=@{path2}"
    )
    check("true positive (gh api .../comments -F body=@file): hook fires",
          bool(out), True)

    # Guard: ordinary ARD-summary comment -> silent.
    path3 = body_file_with(ARD_SUMMARY)
    out = run_hook(f"gh pr comment 1401 --body-file {path3}")
    check("guard: ARD disposition summary -> silent", bool(out), False)

    # Guard: discharged by a counting command in the same Bash call.
    body = "There are 18 files fingerprinted."
    out = run_hook(
        'grep -rc fingerprint scripts/ ; '
        f'gh pr comment 1401 --body "{body}"'
    )
    check("guard: discharged by a sibling-segment counting command -> silent",
          bool(out), False)

    # Guard: discharged by a counting command pasted in the body itself.
    body_with_deriv = "`grep -rc fingerprint scripts/` -- 18 files fingerprinted."
    out = run_hook(f'gh pr comment 1401 --body "{body_with_deriv}"')
    check("guard: discharged by an in-body counting command -> silent",
          bool(out), False)

    # What a corpus file says (ai-config#1982, #3150).
    claim = "The rule is there already: `shared/workflow/ardi.md` already covers this case."
    path = body_file_with(claim)
    transcript = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
    with transcript as fh:
        fh.write(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "r1", "name": "Read",
             "input": {"file_path": "/r/shared/workflow/ardi.md"}}]}}) + "\n")
        fh.write(json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "r1", "content": "text of the file"}]}}) + "\n")
    for label, command, tpath, want in [
        ("gh issue create with a body file", f"gh issue create --title x --body-file {path}", "", True),
        ("a REST issue create", f"gh api repos/o/r/issues -f title=x -F body=@{path}", "", True),
        ("a comment", f"gh issue comment 5 --body-file {path}", "", True),
        ("a new pull request", f"gh pr create --title x --body-file {path}", "", False),
        ("a REST read of issues", "gh api repos/o/r/issues --jq '.[].title'", "", False),
        ("the file was read this session", f"gh issue create --title x --body-file {path}",
         transcript.name, False),
        ("a body with no claim about a file", 'gh issue create --title x --body "Please add a flag."', "", False),
    ]:
        check(f"corpus claim: {label}", bool(run_hook(command, tpath=tpath)), want)

    # Guard: non-Bash tool -> silent.
    payload = {"tool_name": "Read", "tool_input": {"file_path": "x"}}
    proc = subprocess.run([sys.executable, SUBJECT], input=json.dumps(payload),
                          capture_output=True, text=True)
    check("guard: non-Bash tool -> silent", bool(proc.stdout.strip()), False)

    # Guard: a Bash command that does not post a forge comment at all.
    out = run_hook("git status")
    check("guard: non-comment-posting Bash command -> silent", bool(out), False)

    # Guard: malformed JSON on stdin fails open.
    proc = subprocess.run([sys.executable, SUBJECT], input="not json",
                          capture_output=True, text=True)
    check("guard: malformed stdin JSON -> silent, no traceback",
          proc.stdout.strip(), "")


def main():
    global failures
    mod = load(SUBJECT)
    unit_checks(mod)
    vocabulary_checks(mod)
    end_to_end_checks()

    if failures:
        print(f"\n{failures} failure(s)")
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
