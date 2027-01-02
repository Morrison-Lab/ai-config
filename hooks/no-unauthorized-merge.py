#!/usr/bin/env python3
"""PreToolUse guard: mechanistically prohibit PR/MR merge commands and MCP merge tools.

Prohibits commands or MCP tool calls attempting to merge PRs/MRs (e.g. `gh pr merge`,
`glab mr merge`, `gh api .../merge`, `glab api .../merge`, GraphQL `mergePullRequest` /
`enablePullRequestAutoMerge` / `enqueuePullRequest`, or GitHub MCP `mcp__github__merge_pull_request` and
defensive auto-merge tool variants)
unless explicit authorization is present via ALLOW_MERGE=1, --allow-merge, active /mwc,
a standing per-repository grant, or the standing infra-PR grant.

Four authorization paths: the per-command ALLOW_MERGE=1 / --allow-merge
override, an active session `/mwc` grant (PR merges only: never a PR-less
`repos/O/R/merges` branch merge, ai-config#5959), a STANDING per-repository grant for
PRs targeting a repo in STANDING_MERGE_GRANT_REPOS, and a STANDING infra-PR
grant for PRs in an INFRA_GRANT_OWNERS repo whose every changed path matches
INFRA_PATH_PATTERNS (or is a GitLab CI file outside mlg, is_infra_path_in),
or whose every other changed line is a pure move, within
the PR or pooled with a cross-repo companion PR (pure_move_applies,
ai-config#6189), or that is a page split (reworded_split_applies), or that
moves blocks into new subfiles included where they stood
(subfile_extraction_applies, ai-config#6916), or that
changes only Quarto filter lists besides (quarto_filters_applies,
ai-config#6309), or that adds a shared site script copied from
Morrison-Lab/qwt with its post-render entry (site_script_applies,
ai-config#7068), or that otherwise changes only Python docstrings
(docstring_only_applies, ai-config#6630), or that only drops local
`theme_bw()` layers from R chunks in .qmd files (figure_theme_applies,
ai-config#7751).
"""
from __future__ import annotations

import bisect
import fnmatch
import json
import os
import platform
import posixpath
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

# A command word begins only at a *command position*. Segments reaching
# MERGE_PATTERNS are already split on `;`, `&&`, `||`, `|` and newlines, so
# within a segment the command positions are: its start, after a background
# `&`, and after a subshell / command-substitution opener (`(`, `` ` ``, `$(`).
#
# Plain whitespace is deliberately NOT one. It used to be, and that is what made
# the guard fire on any prose, grep pattern, or string literal that merely NAMED
# the command -- including its own refusal text, so it blocked writing
# documentation, filing a bug report, or debugging itself (ai-config#1279,
# defect 2). shared/principles/fail-fast.md states the bar this restores:
# "test that mentions, greps, and quotes of the gated command pass".
CMD_POS = r"""(?:^|[;&`(\n]|\$\()\s*"""
# Keywords and wrappers whose OPERAND is itself a command word, so the word
# after one is still at a command position. Dropping bare whitespace from
# CMD_POS also dropped every one of these, because each is separated from its
# operand by a space rather than by punctuation: `! gh pr merge`, `time gh pr
# merge`, `nohup gh pr merge`, `{ gh pr merge; }` and `if true; then gh pr
# merge; fi` are all executable bash that ran the merge while the guard
# returned allow (ai-config#1287 review, reproduced end to end).
#
# This does NOT re-admit bare whitespace, because a keyword only counts when a
# CMD_POS precedes it: prose like `you can gh pr merge later` still has no
# command position before `gh` and stays allowed. Bounded for the same reason
# VAR_PREFIX is -- see its note below.
KEYWORD_PREFIX = r"""(?:(?:!|\{|time|nohup|sudo|then|else|do|if|elif|while|until)\s+){0,4}"""
# Expansions that may expand to nothing and so leave the NEXT word as the
# command: `$FOO gh pr merge` runs the merge when $FOO is empty. Matched only
# after a command position, so a mid-command `echo $FOO gh pr merge` does not.
#
# The repetition is BOUNDED rather than `*`. Unbounded, each of the N command
# positions in a long run of substitutions rescans the rest of the run before
# failing, which is quadratic: measured 610ms on 800 chained backtick pairs
# against 2.8ms for the pre-anchor matcher, on a hook that runs before every
# Bash call. Four consecutive empty-expansion prefixes is already well past
# anything a real command does, and capping makes the work per position
# constant.
VAR_PREFIX = r"""(?:(?:\$\{?[A-Za-z0-9_]+\}?|\$\([^)]*\)|`[^`]*`)\s*){0,4}"""
LEAD = CMD_POS + KEYWORD_PREFIX + VAR_PREFIX
# The permissive counterpart: ANY whitespace is a command position, plus a
# closing `)`. Defined here beside LEAD because three separate places need a
# command-position anchor and each one that rolled its own has since had to be
# fixed. See the note above PERMISSIVE_MERGE_PATTERNS for why the permissive
# form exists at all, and HEREDOC_EXECUTOR for why the masking decision wants
# this one rather than the narrow one.
#
# The anchor is a one-character LOOKBEHIND, not a consumed delimiter plus
# `\s*`. The consumed form made every space a start position whose `\s*` then
# ran to the end of the space run before failing, so a long run of spaces
# (what mask_payloads leaves where a quoted body was) cost quadratic time in
# every pattern built on this lead: 43 s for a 7.6 KB `curl -d '<json>'`,
# past the hook's 20 s timeout (ai-config#6801). The positions accepted are
# the same: a word starts at the text's start, or right after one of
# `;&\`()` or whitespace, which covers `$(` and `; ` too. Nothing built on this
# lead can start with whitespace, and every consumer reads only a match's END
# or whether there is one, so dropping the delimiter from the match changes
# no result.
PERMISSIVE_LEAD = r"""(?:^|(?<=[;&`()\s]))""" + KEYWORD_PREFIX + VAR_PREFIX
ENV_WRAP = r"""(?:[A-Za-z_][A-Za-z0-9_]*=(?:"[^"]*"|'[^']*'|\S*)\s+)*"""
# Programs that RUN text handed to them, rather than consuming it as data.
#
# One list, three consumers, because getting it wrong in any of them fails open
# in the same way and each door was found separately: a quoted operand
# (`bash -c "<merge>"`), pass 2's quote masking, and a heredoc body fed to a
# shell (`bash <<EOF`). Three rounds of review found one door each. Keeping the
# membership in one place is what makes the residual a single reviewable list
# rather than three lists that drift.
#
# Both masking consumers now share ONE anchor (EXEC_AT_CMD_POS below). The
# third, EXEC_WRAP, is pattern-side and is measured DEAD against the suite --
# see its own note.
#
# A shell can be installed under a versioned name, such as `bash-5.2`, `zsh-5.9`
# or `ksh93`, and that name runs its input too (ai-config#7799).
SHELL_NAME = r"(?:bash|sh|zsh|ksh|dash)(?:-?\d[\d.]*)?"
EXEC_PROGS = r"env|exec|command|" + SHELL_NAME + r"|eval|trap|watch|su|ssh"

# Lets a matching pattern step over an executor between the command position
# and `gh`, e.g. `bash -c gh pr merge`. The optional non-flag word is `ssh`'s
# hostname.
#
# MEASURED DEAD, and kept deliberately. Since mask_inert_quotes stopped
# blanking an executor's live operand, the permissive pass anchors on the
# whitespace left where the quote was and matches the operand directly, so
# dropping EXEC_WRAP from all nine patterns fails ZERO of the suite's cases --
# including every one it was originally added for. Retained because this is a
# guard: a redundant path costs a few characters of regex, while removing one
# on suite evidence alone fails OPEN if the suite is the thing that is
# incomplete. Its removal is a reviewable simplification, not a bug fix.
#
# Pass 1 itself is NOT dead: removing it fails two cases, both `gh api graphql`
# mutations whose payload the permissive pass has already masked.
EXEC_WRAP = (
    r"""(?:[/\w.-]+/)?(?:""" + EXEC_PROGS + r""")"""
    r"""(?:\s+-[a-zA-Z0-9]+)*(?:\s+[A-Za-z0-9_.@-]+)?(?:\s+-[a-zA-Z0-9]+)*"""
    r"""(?:\s+["'])?\s*"""
)

# A heredoc whose consumer is one of the above is a SCRIPT, not data: `bash
# <<EOF` and `ssh host <<EOF` execute the body line by line. The quoted-delimiter
# form is not an exception -- `<<'EOF'` only suppresses expansion, and bash still
# runs what it reads.
# Built from the SAME LEAD machinery the matching passes use, not a hand-rolled
# anchor. The first version rolled its own and accepted only an env assignment
# before the executor, so `sudo bash <<EOF`, `time bash <<EOF`, `! bash <<EOF`
# and `if true; then bash <<EOF` all walked through -- the keyword-prefix gap
# from round 1, reproduced in a fourth place by the very commit that
# consolidated EXEC_PROGS into one list. Consolidating one duplicated concept
# is no protection against forking a different one in the same edit.
# PERMISSIVE_LEAD, not LEAD. The narrow one still carries a closed enumeration
# of what may precede a command word, so `sudo -u x bash <<EOF`, `timeout 30
# bash <<EOF`, `nice bash <<EOF` and `xargs bash <<EOF` all failed the anchor
# and had their bodies masked as prose. Building it from LEAD fixed the
# keyword forms and left every wrapper-with-an-argument form open, which is the
# same enumeration failing in the same place a round later.
#
# The permissive one is not merely wider, it is the CORRECT direction here.
# This anchor decides whether to MASK, and over-detecting an executor means
# declining to mask -- so the body is scanned rather than skipped. A false
# positive costs a scan; a false negative hides a merge. That asymmetry is the
# reverse of pass 1's, which is why the MASKING side is permissive while the
# MATCHING side keeps the narrow lead.
# One anchor for "an executor is invoked here", shared by both masking
# decisions -- now literally the same compiled object, not two built from a
# common part. Rolling a second one produced round 5's gap and round 6's; the
# leftover DIFFERENCE between them produced round 7's.
#
# The heredoc consumer used to require the executor to come BEFORE the `<<`
# token (`EXEC_AT_CMD_POS + r"[^\n]*?<<"`). A redirection may appear anywhere in
# a simple command, so `<<EOF bash`, `<<'EOF' sh` and `<<EOF ssh host` are all
# ordinary bash that run the body -- and all of them failed a forward-only scan,
# so the body was masked as prose and the merge ran.
#
# What the decision actually needs is CO-OCCURRENCE: this line introduces a
# heredoc (that is why the caller is asking), and an executor is invoked
# somewhere on it. Order was never part of the question, and assuming it was is
# the same shape as enumerating what may precede a command word.
EXEC_AT_CMD_POS = re.compile(
    PERMISSIVE_LEAD + ENV_WRAP + r"(?:[/\w.-]+/)?(?:" + EXEC_PROGS + r")\b"
)
# HEREDOC_EXECUTOR is bound below, once DOT_SOURCE_AT_CMD_POS exists.
# The quote-masking counterpart. A quoted span is inert only when nothing
# before it in the same simple command can run it; `bash -c "<merge>"`,
# `eval "<merge>"` and `ssh host "<merge>"` are the executor's own operand and
# are LIVE. Same asymmetry as the heredoc anchor above: over-detecting means
# declining to mask, which costs a scan, while under-detecting hides a merge.
EXEC_BEFORE_QUOTE = EXEC_AT_CMD_POS
# `source` and `.` run the CONTENTS of what they are handed, so a process
# substitution or a heredoc given to either is a script exactly as
# `bash <(...)` and `bash <<EOF` are.
#
# Deliberately NOT folded into EXEC_PROGS, which has THREE consumers where only
# two want this. EXEC_BEFORE_QUOTE reads an operand as a COMMAND, while
# `source`'s operand is a FILENAME, so adding it there would keep
# `source "gh pr merge"` live for no gain. And `.` cannot take the `\b` that
# consumer appends: `\b` after a non-word character requires a word character
# next, which `. <(` does not have.
#
# Getting that split wrong once already cost a hole. The first version of this
# comment reasoned about the quoted-operand consumer, concluded "not in
# EXEC_PROGS", and never asked what the OTHER consumers needed -- so
# `source /dev/stdin <<'EOF' ... EOF` had its body masked as inert prose while
# bash ran the merge inside it. Enumerating one consumer and stopping is the
# same shape as enumerating what may precede a command word.
#
# The lookahead keeps `./script.sh` from matching, since `.` is followed by
# `/`. It does NOT keep a bare `.` pathspec from matching: PERMISSIVE_LEAD
# makes any whitespace a command position, so the ` . ` in `rsync -a . <(...)`
# matches and that substitution is read as executed. The over-block is
# accepted rather than narrowed -- this anchor decides whether to SCAN, where
# a false positive costs a scan and a false negative hides a merge -- but it
# is stated here because the claim, not the behaviour, was wrong before.
DOT_SOURCE_AT_CMD_POS = re.compile(
    PERMISSIVE_LEAD + ENV_WRAP + r"(?:source|\.)(?=[ \t])"
)
# "This construct's CONTENTS are executed", for a caller that only asks WHETHER
# one is present. `mask_heredocs` is that caller: it decides whether the line's
# consumer RUNS the body, and `source`/`.` do (ai-config#1308 review, finding
# 3) -- `source /dev/stdin <<'EOF'` executes what it reads.
#
# An alternation is sound for `search`, and NOT for `finditer`. A single
# pattern consumes text non-overlappingly, so one branch's match can swallow a
# position the other branch would have reported: over 60,000 random token
# strings its match-end set differed from the true union in 2,027 of them, and
# `')$FOO )`bash` . '` reports only the `.` while dropping the `` `bash` ``.
# For a guard a dropped executor position is the fail-open direction, so the
# scanner that enumerates POSITIONS uses `executes_its_input_ends` below
# instead. Calling this one "the union" was wrong (same review, finding 6).
HEREDOC_EXECUTOR = re.compile(
    "(?:" + EXEC_AT_CMD_POS.pattern + ")|(?:" + DOT_SOURCE_AT_CMD_POS.pattern + ")"
)
# An executor whose STDIN is the command's own output: the right side of a
# pipe (`| bash`, `|& sh -s`) or an output process substitution
# (`> >(bash)`). What that executor reads is a script, so quoted text upstream
# of it is live (ai-config#3639). `xargs` is added here only: it builds and runs
# commands from stdin, but it does not run a quoted operand, so it stays out of
# EXEC_PROGS's other consumers. Over-matching costs a scan of quoted text in a
# command that pipes into a shell, which is the cheap direction.
#
# The executor is the receiving stage's first word, or follows a leading
# wrapper that runs its trailing command. Allowing only a bare `sudo` let
# `| sudo -u root bash`, `| timeout 5 bash` and `| nice bash` through; scanning
# the whole stage for any executor word then blocked `| grep bash` and
# `| tee bash`, where the name is only an argument (#4394 review, rounds 1-2).
# A wrapper's own arguments are skipped without parsing them, so
# `| sudo -u root grep bash` over-matches, the cheap direction. A wrapper not
# in this list is a missed executor, so add one when it is found. The skip
# stops at a bare `)`, the end of a `>(...)` stage. A `)` closing a command
# substitution in a wrapper argument would stop it too, so every balanced
# `$(...)`, at any depth, is blanked by `blank_substitutions` before this
# runs: `| sudo -u $(id -u $(whoami)) bash` is still seen (#4394 review,
# rounds 3-4; a regex can match only a fixed nesting depth).
STAGE_WRAPPERS = (
    r"sudo|doas|timeout|nice|ionice|nohup|time|stdbuf|setsid|unbuffer"
    r"|chrt|taskset|xargs"
)
STDIN_EXECUTOR = re.compile(
    r"(?:\|&?|>\()\s*" + ENV_WRAP
    + r"(?:(?:[/\w.-]+/)?(?:" + STAGE_WRAPPERS + r")\b"
    r"[^|;&\n)]*?(?<![\w.-]))?"
    r"(?:[/\w.-]+/)?"
    r"(?:(?:" + EXEC_PROGS + r"|xargs)(?=[\s)]|$)|(?:source|\.)(?=[ \t]))"
)


def blank_substitutions(text: str) -> str:
    """Replace each balanced `$(...)` in `text`, at any depth, with `x`s.

    Length-preserving. An unbalanced `$(` is left as it is. One pass with a
    stack of open parentheses, so an unbalanced run of `$(` stays linear.
    """
    stack, cover = [], [0] * (len(text) + 1)
    for j, ch in enumerate(text):
        if ch == "(":
            stack.append(j - 1 if j and text[j - 1] == "$" else -1)
        elif ch == ")" and stack:
            start = stack.pop()
            if start >= 0:
                cover[start] += 1
                cover[j + 1] -= 1
    out, depth = [], 0
    for j, ch in enumerate(text):
        depth += cover[j]
        out.append("x" if depth else ch)
    return "".join(out)


def unmask_piped_statements(inert: str, masked: str) -> str:
    """Return `inert` with each statement that pipes into an executor dequoted.

    A statement ends at `;`, `&&`, `||` or a newline outside parentheses and
    braces, so `(echo "<merge>"; true) | bash` stays one statement while an
    unrelated `echo "<merge>" | tee f; curl ... | bash` does not lend its
    neighbour's shell to the quoted text (#4394 review). Both inputs have the
    same length, and so does the result, so offsets into either still apply.
    """
    # A backslash-escaped character is literal to the shell, so `\)` or `\;`
    # must neither end a statement nor stop a wrapper's argument skip
    # (#4394 review round 5). Blank each escape pair, length-preserving.
    scan = re.sub(r"\\.", "xx", inert, flags=re.S)
    pieces, start, depth, i = [], 0, 0, 0
    while i <= len(scan):
        ch = scan[i] if i < len(scan) else "\n"
        two = scan[i:i + 2]
        if ch in "({":
            depth += 1
        elif ch in ")}":
            depth = max(depth - 1, 0)
        sep = 2 if two in ("&&", "||") else 1 if ch in ";\n" else 0
        if sep and (depth == 0 or i >= len(scan)):
            stmt = inert[start:i]
            if STDIN_EXECUTOR.search(blank_substitutions(scan[start:i])):
                stmt = re.sub(r"[\"']", " ", masked[start:i])
            pieces.append(stmt + inert[i:i + sep])
            start = i = i + sep
            continue
        i += 1
    return "".join(pieces)


def executes_its_input_ends(text: str) -> list:
    """Sorted end offsets where `text` invokes something that RUNS its input.

    Each anchor is run separately and the results merged, because ONE
    alternation cannot report a position another branch consumed: its
    match-end set differed from the merged one in 2,027 of 60,000 random
    strings.

    NOT every such position, which this docstring claimed until round 3
    finding 6. `finditer` is non-overlapping WITHIN each anchor too, so
    `EXEC_AT_CMD_POS` alone still drops an executor consumed by an earlier
    match of itself -- 14 of 20,000 random strings disagree with a
    match-at-every-offset scan. That residue changed 0 of 40,000 fuzzed
    verdicts, and reverting this function to the alternation fails 0 suite
    cases, so it narrows a known fail-open direction rather than fixing a
    reachable defect. Stated here rather than left looking complete.
    """
    return sorted({m.end() for m in EXEC_AT_CMD_POS.finditer(text)}
                  | {m.end() for m in DOT_SOURCE_AT_CMD_POS.finditer(text)})


# Where the current simple command begins. An operand cannot be separated from
# its executor by a command separator, so scanning back only this far keeps
# `bash -c "x"; echo "prose"` from treating the second quote as live.
COMMAND_SEPARATOR = re.compile(r"[;&|\n`()]")
OPT_VAL = r"""(?:="[^"]*"|='[^']*'|=[^\s;&|`()]+|\s+"[^"]*"|\s+'[^']*'|\s+[^\s;&|`()]+|\$\{IFS\}[^\s;&|`()]+)"""
OPT_FLAGS = rf"(?:\s+-[A-Za-z0-9_-]+(?:{OPT_VAL})?)*"
HTTP_METHOD = r"(?:[pP][uU][tT]|[pP][oO][sS][tT]|[pP][aA][tT][cC][hH])"
# `(?<![\w-])-[fF]` has no trailing boundary on purpose: gh accepts an attached
# `-fkey=value` field, which `-f\b` missed (ai-config#5959). It also reads any
# other `-f...` short-flag token as a write, which only fails closed.
API_WRITE_FLAG = rf"(?:-X\s*=?\s*{HTTP_METHOD}|--method\s*=?\s*{HTTP_METHOD}|(?<![\w-])-[fF]|--field\b|--raw-field\b|--input\b)"

DELIM = r"(?:\s+|\$\{IFS\}|\$IFS\b|\$\([^)]*\)|\$[A-Za-z0-9_]+)+"
GH_PROG = r"(?:[/\w.-]+/)?(?:gh|\$GH|\$\{GH\})\b"
GLAB_PROG = r"(?:[/\w.-]+/)?(?:glab|\$GLAB|\$\{GLAB\})\b"

def _upto(token: str) -> str:
    """Match a line's characters up to and including the FIRST `token`.

    `[^\\n]*X` tries every later X on backtracking, so a chain of them from
    each `gh` on a long line grows polynomially (13 s for `gh api` repeated
    500 times, ai-config#6829). Taking the first X loses no match in these
    patterns: each stage after it is another run over the rest of the line,
    so anything a later X would reach, the first X reaches too.
    """
    return rf"(?:(?!{token})[^\n])*(?:{token})"


API_WORD = r"\s+api\b"
# Each path form is "up to the first path prefix, one character, then up to
# the first merge suffix": the original `pulls/[^\n]+/merge\b`, with no run
# left to retry every later prefix or suffix.
PULLS_MERGE = _upto(r"(?:^|[\s/])pulls/") + r"[^\n]" + _upto(r"/merge\b")
REPO_MERGES = _upto(r"(?:^|[\s/])repos(?:itories)?/") + r"[^\n]" + _upto(r"/merges\b")
MR_MERGE = _upto(r"(?:^|[\s/])merge_requests/") + r"[^\n]" + _upto(r"/merge\b")


def _merge_patterns(lead: str) -> list:
    """Build the merge-command patterns against a given command-position LEAD.

    Parameterized so the same patterns can run twice: once with the narrow
    LEAD over raw text, and once with PERMISSIVE_LEAD over quote-masked text.
    See the two-pass note on `offending`.
    """
    return [
        (lead + ENV_WRAP + r"(?:" + EXEC_WRAP + r")?" + GH_PROG + OPT_FLAGS + DELIM + r"pr\b" + OPT_FLAGS + DELIM + r"merge\b", "gh pr merge"),
        (lead + ENV_WRAP + r"(?:" + EXEC_WRAP + r")?" + GLAB_PROG + OPT_FLAGS + DELIM + r"mr\b" + OPT_FLAGS + DELIM + r"merge\b", "glab mr merge"),
        (lead + ENV_WRAP + r"(?:" + EXEC_WRAP + r")?" + GH_PROG + _upto(API_WORD) + _upto(API_WRITE_FLAG) + PULLS_MERGE, "gh api PR merge"),
        (lead + ENV_WRAP + r"(?:" + EXEC_WRAP + r")?" + GH_PROG + _upto(API_WORD) + PULLS_MERGE + _upto(API_WRITE_FLAG), "gh api PR merge"),
        (lead + ENV_WRAP + r"(?:" + EXEC_WRAP + r")?" + GH_PROG + _upto(API_WORD) + _upto(API_WRITE_FLAG) + REPO_MERGES, "gh api repository merge"),
        (lead + ENV_WRAP + r"(?:" + EXEC_WRAP + r")?" + GH_PROG + _upto(API_WORD) + REPO_MERGES + _upto(API_WRITE_FLAG), "gh api repository merge"),
        (lead + ENV_WRAP + r"(?:" + EXEC_WRAP + r")?" + GH_PROG + r"(?=\s)" + _upto(API_WORD) + _upto(r"graphql\b") + _upto(r"mergePullRequest|enablePullRequestAutoMerge|disablePullRequestAutoMerge|enqueuePullRequest"), "gh api GraphQL PR merge"),
        (lead + ENV_WRAP + r"(?:" + EXEC_WRAP + r")?" + GH_PROG + r"(?=\s)" + _upto(API_WORD) + _upto(r"graphql\b") + _upto(r"mergeBranch"), "gh api GraphQL branch merge"),
        (lead + ENV_WRAP + r"(?:" + EXEC_WRAP + r")?" + GLAB_PROG + _upto(API_WORD) + _upto(API_WRITE_FLAG) + MR_MERGE, "glab api MR merge"),
        (lead + ENV_WRAP + r"(?:" + EXEC_WRAP + r")?" + GLAB_PROG + _upto(API_WORD) + MR_MERGE + _upto(API_WRITE_FLAG), "glab api MR merge"),
    ]


MERGE_PATTERNS = _merge_patterns(LEAD)

# Pass 2's command position: ANY whitespace, plus a closing `)`.
#
# Enumerating what may precede a command word cannot be finished. Two rounds of
# review found five constructs and then two more (`case $x in p) <merge>`, and
# `f() { <merge>; }; f`), each a real bypass, each a member of a class with no
# closed definition -- and every miss fails OPEN, which is the direction that
# matters for a guard whose stated purpose is to be unbypassable.
#
# So pass 2 stops enumerating. It treats every position as a command position
# and instead removes the text that cannot execute. That inverts the failure:
# an unforeseen construct is now blocked rather than allowed, and the cost of
# being wrong is an over-block, which ALLOW_MERGE=1 clears.
#
# The measurement that chose this: making the narrow LEAD permissive changed
# exactly seven of 141 cases, and all seven were prose inside quotes. Nothing
# else in the suite depends on the narrowness -- so masking quotes buys back
# every one of them, and keeps defect 2 (ai-config#1279) fixed by construction
# rather than by enumeration.
PERMISSIVE_MERGE_PATTERNS = _merge_patterns(PERMISSIVE_LEAD)

# The leading-whitespace allowance is OUTSIDE the repeated env-assignment group,
# not inside it. Inside, it only ever applied to assignments AFTER the first, so
# a segment whose first token was the override itself failed the `^` anchor the
# moment it carried any leading whitespace -- which every segment after a `&&`,
# `;` or `|` does, because SPLIT leaves the separator's trailing space on the
# next segment. `ALLOW_MERGE=1 <merge>` was accepted while
# `cd /repo && ALLOW_MERGE=1 <merge>` was not (ai-config#1279, defect 4), and the
# refusal message printed the segment `.strip()`ed, removing the very character
# that caused the mismatch. Leading whitespace in a segment is inert in bash, so
# accepting it authorizes nothing a bare `ALLOW_MERGE=1 ...` did not already.
# An optional `env` (or `/usr/bin/env`) command wrapper prefix is also permitted
# (#4325), as shells on Windows or scripts commonly prefix child process env vars
# with `env`.
ALLOW_ENV_FLAG = re.compile(
    r"^\s*(?:(?:/usr/bin/)?env\s+)?(?:(?:export\s+)?[A-Za-z_][A-Za-z0-9_]*=(?:\"[^\"]*\"|'[^']*'|[^\s\"']*)\s+)*ALLOW_MERGE=(?:\"1\"|'1'|1\b)"
)
SPLIT = re.compile(r"&&|\|\||;|\||\n")


def unquote_words(text: str) -> str:
    """Normalize bash quote-removal on individual command/subcommand word tokens.

    In Bash, quoting part or all of a word token without spaces or subshells
    (e.g. "gh", 'gh', "pr", "merge", g""h, 'glab', "mr", "/usr/bin/gh")
    is identical to the unquoted word. This function strips inert quotes from single-word tokens
    so MERGE_PATTERNS matches regardless of quote placement on command/subcommand names.
    """
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r'''(["'])([A-Za-z0-9_./-]+)\1''', r'\2', text)
        text = re.sub(r'''(?<=[A-Za-z0-9_./-])(?:""|'')(?:(?=[A-Za-z0-9_./-])|$)''', '', text)
        text = re.sub(r'''(?:^|(?<=[\s;&|`()]))(?:""|'')(?:(?=[A-Za-z0-9_./-])|$)''', '', text)
    return text


def has_allow_override(segment: str) -> bool:
    """Check if command segment contains an explicit authorization override.

    Matches either:
    1. ALLOW_MERGE=1 env assignment anchored at segment start.
    2. Standalone --allow-merge flag token occurring OUTSIDE of string quotes.
       Tokenizing quote context ensures forged --allow-merge strings inside unmasked flag values
       or bare positional text (e.g. --reviewer "please --allow-merge this") do not bypass authorization.
    """
    if ALLOW_ENV_FLAG.search(segment):
        return True

    for m in re.finditer(r"(?:^|[\s;&|`\n])(--allow-merge)\b", segment):
        idx = m.start(1)
        in_single = False
        in_double = False
        escaped = False
        for i in range(idx):
            c = segment[i]
            if escaped:
                escaped = False
                continue
            if c == "\\" and not in_single:
                escaped = True
                continue
            if c == "'" and not in_double:
                in_single = not in_single
                continue
            if c == '"' and not in_single:
                in_double = not in_double
                continue
        if not in_single and not in_double:
            return True
    return False


# Read from the left, so a `#` inside a quote or after an escape is never a comment.
_QUOTE_OR_COMMENT = re.compile(
    r"""\\.\#*                    # an escaped character, and any # right after it
    | \$'(?:\\.|[^'\\])*'?        # $'...', where a backslash escapes
    | '[^']*'?
    | "(?:\\.|[^"\\])*"?
    | (?<![^ \t\n;&|`(])\#[^\n]*  # a comment, where a word starts
    """,
    re.DOTALL | re.VERBOSE,
)


def mask_trailing_comments(text: str) -> str:
    """`text` with each shell comment (`# ...`) written as spaces, at the same offsets.

    A character is hidden only where two readings call it a comment, because each
    one alone hides a real merge. The per-line reading forgets a quote that spans
    lines, so it reads a `#` line inside a quoted message as a comment. The
    whole-text reading can be turned inside out by one stray apostrophe, such as
    one in heredoc text that no earlier step blanked.

    A `#` in a plain `${...}`, as in `${line%% #*}`, starts no comment
    (ai-config#7314). Only the per-line reading knows that.

    Quotes nested in `"$(...)"` are not followed by either reading.
    """
    whole = _QUOTE_OR_COMMENT.sub(
        lambda m: " " * len(m[0]) if m[0][0] == "#" else m[0], text)
    return "".join(a if a == b else c for a, b, c in
                   zip(whole, _mask_comments_by_line(text), text))


# The same as `RX_PLAIN_EXPANSION` in scripts/lib/shellcmd.py, which says why it
# matches no more. This hook must still refuse a merge when that file is broken.
# regex-safe[0ef09f79]: each branch starts with another character; worst case 100k-char default of `$name`s 0.01s, hook timeout 20s
RX_PLAIN_EXPANSION = re.compile(r"""
    (?<!\$) \$\{ (?![\s|])          # not `$$` and a brace; not bash 5.3's `${ cmd; }`
    (?: [^{}()<>`'"\\$\n]           # a plain character, a `#` or a blank included
      | \\[^\n] | '[^'\n]*' | "[^"\\`$\n]*"
      | \$\w | \$\{ (?![\s|]) [^{}()<>`'"\\$\n]* \}
    )* \}""", re.VERBOSE)


def _mask_comments_by_line(text: str) -> str:
    """`text` with its comments as spaces, the quote state starting over on each line."""
    masked_lines = []
    for line in text.split("\n"):
        in_single = in_double = escaped = False
        expansion_end = 0  # where the last plain `${...}` ends
        for i, c in enumerate(line):
            if escaped:
                escaped = False
            elif c == "\\" and not in_single:
                escaped = True
            elif c == "'" and not in_double:
                in_single = not in_single
            elif c == '"' and not in_single:
                in_double = not in_double
            elif in_single or in_double or i < expansion_end:
                pass
            elif c == "$" and (found := RX_PLAIN_EXPANSION.match(line, i)):
                expansion_end = found.end()
            elif (c == "#"
                    and (i == 0 or line[i - 1] in " \t;&|`()")):
                line = line[:i] + " " * (len(line) - i)
                break
        masked_lines.append(line)
    return "\n".join(masked_lines)


def mask_subexpressions(val: str) -> str:
    """Mask literal prose inside payload flags with spaces, while preserving live command substitutions (`...` or $(...)) unmasked."""
    sub_pattern = r"(`[^`]*`|\$\([^)]*\))"
    tokens = re.split(sub_pattern, val)
    result = []
    for i, tok in enumerate(tokens):
        if i % 2 == 1:
            result.append(tok)
        else:
            result.append("".join("\n" if c == "\n" else " " for c in tok))
    return "".join(result)


# Where a shell word ends. Anything not in here is part of the word, so
# `use_case` is one word and not a `case`.
_WORD_BREAK = set(" \t\n;&|()<>\"'`$\\")


def _paren_scan(text: str, quote_aware: bool):
    """`(closes, starts, quotes_balanced)` for one pass over `text`.

    `closes` maps an opener index to its closer; `starts` lists each expandable
    `<(` as `(lt_index, open_index)`.

    SOME `)` CHARACTERS ARE NOT CLOSERS. The three below are the ones this
    scanner models, each found the same way -- by a reviewer executing a merge
    the scanner had read past. They are NOT the whole set: this docstring once
    said "THREE THINGS" and there turned out to be at least five, which is why
    `_body_is_simple` now trusts a matched `)` only for a body containing none
    of `_APPROXIMATED`. Read that function's comment for the ones NOT modelled
    here; do not read this list as exhaustive.

    A `case` PATTERN's `)` opened nothing (round 3). Pairing it with the
    nearest open paren truncated that paren's body, so
    `bash <(case x in x) echo "<merge>";; esac)` recorded `case x in x` and ran
    the merge. The discriminator is the stack DEPTH the `case` was opened at: a
    `)` while the stack has grown no deeper cannot close anything that `case`
    contains. `case` also requires its `in` -- without that, `grep -c case f`
    armed pattern mode and the substitution's own closer was skipped, which
    over-blocked every later quoted merge mention on the line (round 4).

    An EXPANSION's `)` or `}` belongs to the expansion (round 4). `${x//)/}`,
    `$(echo ")")` and a backtick span all make a `)` literal to bash, and the
    quote-aware pass reported BALANCED for each -- so the fail-closed default
    never engaged and the merge ran. `$(`, `${` and backticks are therefore
    tracked as their own nesting contexts rather than left to the quote state.

    A `)` inside QUOTES is not a closer, which is the original quote tracking.
    """
    closes = {}
    starts = []
    stack = []            # (kind, index); kind is proc, paren, subst or brace
    case_depths = []      # stack depth at each `case`, once its `in` is seen
    pending_case = []     # stack depth at each `case` awaiting its `in`
    at_cmd_pos = True     # the word about to be flushed starts a command
    prev_word = ""        # the last complete unquoted word
    word = ""
    in_single = in_double = in_backtick = escaped = ansi_c = False
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if escaped:
            escaped = False
        # `$'...'` is ANSI-C quoting, where a backslash DOES escape -- unlike a
        # plain `'...'`, where it does not.
        #
        # MEASURED DEAD AT VERDICT LEVEL AND KEPT, like `EXEC_WRAP` and the
        # comment masking below: reverting this branch fails 0 suite cases and
        # produces 0 verdict differences across 30,000 random inputs, because
        # `$'` is in `_APPROXIMATED` and short-circuits the region either way.
        # It stays live at SCANNER level (quote balance differs), and it is
        # kept because the whitelist's coverage of `$'` is itself the thing
        # under review. The fail-open below is stated in the PAST tense for
        # that reason (ai-config#1308 review, round 8 finding 6). Reading `$'a\')'` under plain
        # single-quote rules ended the string one quote early, closed the
        # substitution at the `)` that followed, and truncated the body past
        # the merge (ai-config#1308 review, round 4 finding 2).
        elif (quote_aware and c == "$" and i + 1 < n and text[i + 1] == "'"
              and not in_single and not in_double and not in_backtick):
            in_single = ansi_c = True
            i += 2
            continue
        elif quote_aware and c == "\\" and (not in_single or ansi_c):
            escaped = True
        elif quote_aware and c == "'" and not in_double and not in_backtick:
            if in_single:
                ansi_c = False
            in_single = not in_single
        elif quote_aware and c == '"' and not in_single and not in_backtick:
            in_double = not in_double
        elif quote_aware and c == "`" and not in_single and not in_double:
            # A backtick span is a command substitution whose parens are its
            # own. Treated as opaque rather than modelled, which is the
            # fail-closed direction for the span that contains it.
            in_backtick = not in_backtick
        elif not in_single and not in_double and not in_backtick:
            # Word tracking runs only outside quotes, so a quoted "esac" in
            # prose closes nothing.
            #
            # A word ends at a shell METACHARACTER, not at any non-letter.
            # Accumulating `c.isalpha()` alone gave the word no LEFT boundary,
            # so `use_case` and `test_case` flushed as the bare word `case`,
            # pushed a spurious depth, and the substitution's own `)` was
            # skipped -- 36 fail-opens in a 660-command fuzz, every one that
            # class (round 3).
            #
            # `$case` is NOT in that list and never was: `$` is a word break
            # here, so it still flushes `case`. It is harmless now only because
            # `in` is also required, and saying otherwise was a false claim in
            # this comment's previous version (round 4).
            if c not in _WORD_BREAK:
                word += c
            else:
                # The `in` must belong to the `case`, which means no command
                # separator between them: `for case in a b` and
                # `grep -c case f; grep -c in f` both armed pattern mode
                # otherwise, ran the body to end of text, and blocked a later
                # prose mention (round 5 finding 9).
                # `for case in a b` and `select case in ...` name a VARIABLE
                # `case`, and its `in` follows immediately with no separator,
                # so the separator test above cannot tell them apart. The
                # preceding word can (round 5 finding 9).
                if word == "case" and prev_word not in ("for", "select"):
                    pending_case.append(len(stack))
                elif word == "in" and pending_case:
                    if pending_case.pop() == len(stack):
                        case_depths.append(len(stack))
                elif word == "esac" and at_cmd_pos:
                    # Guarded on COMMAND POSITION and on DEPTH. With neither,
                    # an ordinary argument word `esac` (`echo esac`,
                    # `grep esac f`) disarmed a live `case` mid-construct and
                    # the next arm's `)` truncated the body the same way
                    # (round 6 finding 2). A real `esac` always follows `;;`
                    # or a newline, so it is always at a command position.
                    if case_depths and case_depths[-1] == len(stack):
                        case_depths.pop()
                    elif pending_case and pending_case[-1] == len(stack):
                        pending_case.pop()
                # A NEWLINE is a command separator everywhere EXCEPT between
                # a `case` and its `in`, where bash permits one:
                #
                #     case b
                #     in b) echo hi;; esac
                #
                # Counting it left a real `case` unarmed, its first arm's `)`
                # popping the `proc` frame, and the truncated body passing
                # `_body_is_simple` -- the THIRD executing fail-open in this
                # model, blocked by rounds 4 and 5 and allowed by 6 and 7. A
                # grammar enumeration of 103,680 valid `case` shapes found
                # 28,350 executing strings, every one carrying a newline in
                # this window and none carrying a plain space (round 7
                # finding 1).
                #
                # The cost is that a newline-separated prose mention
                # (`grep -c case f` then `grep -c in f` on the next line) now
                # arms pattern mode and extends the body. That is the
                # fail-closed direction, and it is narrower than the `;`-
                # separated shape round 5 finding 9 was about, which
                # `del pending_case[:]` below still catches.
                if c in ";&|":
                    # A real separator proves every PENDING `case` was not a
                    # construct: bash allows only whitespace and newlines
                    # between `case WORD` and its `in`, so `: case; ...` is an
                    # argument word, not a keyword.
                    #
                    # Leaving the entry on the stack let a later argument word
                    # `in` pop it and arm a SECOND `case_depths` entry that the
                    # construct's single `esac` never disarmed. The
                    # substitution's own `)` was then consumed as a pattern
                    # terminator, `closes` came back empty, and
                    # `< <(: case; case x in x) : in; echo "<merge>";; esac) bash`
                    # ran a real merge -- the fourth fail-open in this model,
                    # present on every revision of this branch, and one whose
                    # body carries no `_APPROXIMATED` token at all
                    # (ai-config#3649). Both decoys are load-bearing: remove
                    # either `: case;` or `: in;` and it blocks.
                    #
                    # A newline deliberately does NOT clear it, because
                    # `case b` / `in b)` across two lines is legal bash and is
                    # the round-7 fail-open.
                    #
                    # THIS LINE SUBSUMED A WHOLE `separated` FLAG, which used
                    # to gate the `in` above and is now removed. The flag was
                    # set on `;&|` and on a newline with nothing pending; the
                    # first case clears `pending_case` on the very next line,
                    # and the second leaves it empty -- so reaching the `in`
                    # branch at all needs a `case` pushed afterwards, which
                    # is where the flag was reset. It could therefore never be
                    # True where it was read.
                    #
                    # Measured rather than argued alone: reverting the
                    # conjunct failed 0 of 343 cases, reverting its assignment
                    # failed 0, and an instrumented build recorded 0 hits at
                    # the read site across 300,000 random token strings --
                    # against 4,640 reads of that site, which is the negative
                    # control making the 0 a measurement rather than a
                    # detector that never ran.
                    #
                    # A sanity mutant for THAT harness -- dropping the
                    # `separated = False` reset in the `case` push, the only
                    # edit that can make the flag True at the read -- records
                    # 621 hits. An earlier version of this comment said "a
                    # sanity mutant on the same harness failed 2", which
                    # attached a SUITE-failure count to a harness that reports
                    # hits, and named no mutant, so the figure could not be
                    # reproduced by anyone but its author (ai-config#3681,
                    # finding 4). The file
                    # annotates its other measured-dead clauses (`EXEC_WRAP`,
                    # the ANSI-C `$'` branch) rather than leaving them to read
                    # as load-bearing; this one was removed instead, because
                    # unlike those it has a proof and not only a measurement
                    # (ai-config#3635 pre-merge gate).
                    del pending_case[:]
                # A command position is the start of the TEXT, or anything
                # just past a separator or a bare `(`. Flushing a real word
                # consumes it: the NEXT word is an argument.
                #
                # Two things this deliberately is NOT, both checked rather
                # than assumed (round 7 finding 4 corrected the earlier
                # wording, which claimed both):
                #   - not the start of a REGION. The flag is initialized once
                #     per `_paren_scan` pass and never reset at a `<(`, so a
                #     body's first word reads as an argument.
                #   - not the `(` of `$(`, `${` or `<(`. Each of those
                #     branches runs AFTER this block and skips its `(` with
                #     `i += 2; continue`, so only a bare subshell `(` arrives
                #     here.
                # Both divergences leave a `case` armed for longer than
                # strictly necessary, which extends the body -- the
                # fail-closed direction.
                if c in ";&|\n(":
                    at_cmd_pos = True
                elif word:
                    at_cmd_pos = False
                if word:
                    prev_word = word
                word = ""
            if c == "$" and i + 1 < n and text[i + 1] == "(":
                stack.append(("subst", i + 1))
                i += 2
                continue
            if c == "$" and i + 1 < n and text[i + 1] == "{":
                stack.append(("brace", i + 1))
                i += 2
                continue
            if c == "(":
                stack.append(("paren", i))
            elif c == "}":
                if stack and stack[-1][0] == "brace":
                    stack.pop()
            elif c == ")":
                # The case-pattern test comes FIRST. Popping a `subst`
                # unconditionally consumed the pattern terminator of a `case`
                # opened inside `$( )`, after which the substitution's real `)`
                # popped the enclosing region and truncated the body
                # (round 5 finding 2).
                if case_depths and len(stack) <= case_depths[-1]:
                    pass                 # a `case` pattern terminator
                elif stack and stack[-1][0] == "subst":
                    stack.pop()          # closes the command substitution
                elif stack and stack[-1][0] in ("paren", "proc"):
                    closes[stack.pop()[1]] = i
            elif c == "<" and i + 1 < n and text[i + 1] == "(":
                starts.append((i, i + 1))
                stack.append(("proc", i + 1))
                i += 2
                continue
        else:
            word = ""
        i += 1
    return closes, starts, not (in_single or in_double or in_backtick)


def _paren_matches(text: str):
    """`(closes, starts)`, quote-aware, with a quote-blind reading merged in.

    An odd quote leaves every later character reading as quoted, so the
    quote-aware scan silently stops seeing `<(` at all. Masking comments closes
    one source of that; it is not the only one, because `mask_heredocs`
    deliberately leaves an EXECUTING heredoc's body live and an apostrophe
    there arrives unmasked (round 3). Enumerating the sources is the failure
    this file keeps recording, so when the quote state does not balance -- the
    scan calling itself unreliable -- a second, quote-blind pass runs.

    The two readings are MERGED, never substituted. A quote-blind pass finds
    more region STARTS and can find strictly SHORTER bodies, because a `)`
    inside quotes closes a region it should not, which is what the substituted
    version did (round 4). So a start is kept if either pass saw it, and a body
    runs to the FURTHER of the two closers.

    A body whose CLOSER only one pass found runs to the end of the text. That
    is about the closer, not about the region: both passes routinely see the
    same start while only one finds a closer, and the earlier wording here --
    "when only one pass saw the region at all" -- described a narrower
    condition than the code applies (round 5 finding 10). The implemented rule
    is the one stated now.

    Calling it "the more fail-closed of the two" was false when written, and
    is true only because of a later fix. Dropping the closer leaves
    `_proc_subst_regions` with no entry for that opener, and blanking to the
    defaulted end of text erased a TRAILING executor -- so an apostrophe or a
    lone backtick in an executing heredoc body, which is what makes this pass
    run at all, opened an executing bypass rather than closing one
    (ai-config#3635 pre-merge gate). `_depth_view` now reads the region's
    `closed` field and blanks only the `<(` delimiter in that case, which is
    what makes the sentence hold.

    `starts` from the fallback may include a `<(` inside quotes, which bash
    would not expand. That is an over-detection and it is deliberate: the pass
    only runs on input whose quoting this scanner has already failed to read.
    """
    closes, starts, balanced = _paren_scan(text, quote_aware=True)
    if balanced:
        return closes, starts
    blind_closes, blind_starts, _ = _paren_scan(text, quote_aware=False)
    merged = dict(closes)
    for open_idx, close_idx in blind_closes.items():
        merged[open_idx] = max(merged.get(open_idx, close_idx), close_idx)
    seen = {open_idx for _lt, open_idx in starts}
    all_starts = list(starts)
    for lt_idx, open_idx in blind_starts:
        if open_idx not in seen:
            all_starts.append((lt_idx, open_idx))
            seen.add(open_idx)
    all_starts.sort()
    # A region only one pass saw has no closer the other can confirm, so it
    # runs to the end of the text. `_proc_subst_regions` reads a missing key
    # that way already.
    for _lt, open_idx in all_starts:
        if open_idx not in closes or open_idx not in blind_closes:
            merged.pop(open_idx, None)
    return merged, all_starts


# Past this many nested process substitutions, stop analysing and treat the
# body as executed. The analysis costs one linear pass per nesting LEVEL, so an
# unbounded depth is unbounded work on a guard that runs before every Bash
# call; a cap turns that into a constant. Failing CLOSED at the cap is the
# direction this whole file takes -- an over-block clears with ALLOW_MERGE=1,
# and nothing anyone writes by hand nests six deep.
MAX_PROC_SUBST_DEPTH = 6


# Constructs this scanner models APPROXIMATELY. A body containing any of them
# is not one whose closing `)` can be trusted.
#
# WHY A WHITELIST, after five rounds of the other thing. The design rested on
# "a modelling error fails closed", and that held only when the error also
# unbalanced the QUOTE state, because the fail-closed path is keyed on quote
# balance alone. Every fail-open found since has been a `)` misread while
# quotes stayed balanced, so the net never fired: a `)` in a shell comment, a
# `case` pattern inside `$( )` whose terminator pops the substitution first, a
# `$( )` or `${ }` or backtick nested inside DOUBLE QUOTES where bash restarts
# quoting and this scanner does not, and a `)` inside an executing heredoc body
# that `mask_heredocs` deliberately leaves live.
#
# Each was found by a reviewer executing a real merge. `_paren_scan`'s
# docstring ABOVE enumerates the three this scanner models, and says there that
# the list is not exhaustive; there were at least
# five, and this file records the same enumeration failing five separate times
# for command-position anchors. An enumeration of what BREAKS the model cannot
# be finished. An enumeration of what the model provably HANDLES can.
#
# So the matched `)` is trusted only for a body with none of these in it, and
# any other body runs to the end of the text. The cost is an over-block on a
# command that both contains one of these constructs AND carries a merge-shaped
# string later on the same line; the benefit is that the next unmodelled
# construct is a blocked command rather than a silent merge.
_APPROXIMATED = ("#", "`", "$(", "${", "$'", "<<")


def _body_is_simple(text: str, body_start: int, body_end: int) -> bool:
    """True when nothing in this body defeats the paren model.

    Deliberately conservative and deliberately cheap: a substring scan over one
    region, with no attempt to decide whether a given occurrence is really the
    construct it looks like. A `#` inside a word is not a comment, and paying
    an over-block for it is the whole design.

    `case` is the one construct NOT listed, and that exemption is the weakest
    joint in this design. The whitelist's safety argument is "everything not
    on the list is modelled", so exempting a construct is a claim that needs a
    proof rather than an assertion -- and the first version of this paragraph
    asserted it. Round 6 of review then executed two real merges straight
    through the `case` model: a `case` after any separator failed to arm, and
    an argument word `esac` disarmed a live one. Round 6 was therefore a
    REGRESSION against rounds 4 and 5, which both blocked those strings.

    Both holes are closed in `_paren_scan`: the first because the `in` arm is
    now unconditional, the second by its `at_cmd_pos` handling. The six
    regression cases are in the suite.

    `del pending_case[:]` was named here for the first of them and does not do
    that work. Reverting it fails exactly one case and that case is an ALLOW:
    it prevents the round-5-finding-9 over-block and closes no fail-open
    (ai-config#3681, finding 5). Round 6's hole is closed by the ABSENCE of
    the `separated` gate, which is a consequence of removing it rather than of
    any line added. The
    exemption stays because listing `case` extends every body merely MENTIONING
    the word to end of text, re-creating the over-block the `in` requirement
    was added to remove -- `bash <(grep -c case f); echo "<prose>"` blocking a
    prose mention. A `case` nested inside `$( )`, which the model does not
    handle, is covered by `$(` being listed.

    A third one did turn up -- round 7's newline between the case word and its
    `in` -- and a previous version of this paragraph said what to do about it:
    "the honest alternative if a third one turns up is to list `case` and pay
    the over-block." That instruction was WRONG, and it was measured wrong
    rather than argued away.

    Listing `case` (word-bounded, which is the cheaper of the two spellings)
    moves 5 suite cases -- four verdict-level over-blocks and one scanner-level
    span change. The figure 6 stood here briefly and belonged to the PLAIN
    SUBSTRING spelling, which is the one a `_APPROXIMATED` entry gets for free
    and which this sentence does not name: the parenthetical calls
    word-bounded the cheaper of the two, and cheaper means fewer, so the
    sentence contradicted its own number (ai-config#3681, finding 1). Both
    re-derived here:

        word-bounded  `re.search(r"\bcase\b", body)`   338/343   moves 5
        substring     `"case" in body`                  337/343   moves 6

    The four over-blocks are `source <(...)`, a bare argument word `case`, a
    loop variable named `case`, and an `in` in a later simple command; the
    fifth is the span check `a case pattern's `)` is not the closer`, whose
    verdict does not change. The paragraph this replaced drew that
    distinction and the rewrite collapsed it.

    The span for

        < <(case x in x) echo "<merge>";; esac) bash

    goes `[(4, 46)]` to `[(4, 52)]` -- longer, with `len(text) = 52` -- and
    the verdict stays BLOCK.

    THAT IS A CHANGE, and the paragraph it replaces is worth stating because
    the correction runs the reassuring way. It read "8 suite cases ... 3
    fail-opens ... `[(4, 46)]` becomes `[]`", and all three figures were true
    when written. The commit that split `real_end` from the extended
    `close_idx` -- and its follow-up, which stopped blanking past a region
    whose closer was never recorded -- invalidated them without touching this
    paragraph. A measurement quoted beside a mechanism it can no longer
    exercise is how the next reader learns a wrong cost model, which is what
    the sibling suite legislates against: re-measure, never copy forward.

    So the ARGUMENT for the exemption has changed even though the exemption
    has not. It used to be that listing `case` opened fail-opens, which made
    keeping it out mandatory. It is now that listing `case` extends every body
    merely MENTIONING the word to end of text, re-creating the over-block the
    `in` requirement was added to remove -- `bash <(grep -c case f); echo
    "<prose>"` blocking a prose mention. A cost, not a hazard.

    The model still has to hold, because the whitelist's safety argument is
    "everything not on the list is modelled". Four fail-opens have been found
    in it, the last a stale `pending_case` popped by an argument word `in`,
    which `_paren_scan` now discards at a separator.

    The general property -- that extending a body is fail-closed for a leading
    executor and fail-OPEN for a trailing one -- is ai-config#3649, and it is
    NOT a constraint on future entries only. That is how a previous version of
    this paragraph and of #3649 both put it, and it was the more damaging
    error: five of the six entries ALREADY shipped an executing bypass, each
    blocked by four earlier revisions of this branch.

    Blanking to the real closer restores the premise the whitelist rests on
    ONLY where a closer was recorded. Where none was, `real_end` defaults to
    end of text and the split is a no-op -- two more executing bypasses lived
    there, and `_depth_view` now reads the region's `closed` field instead.
    The suite carries one trailing-executor case per whitelist member, and one
    per no-recorded-closer route.

    Finding a mechanism that invalidates a design premise and then scoping it
    to future work reads as diligence -- a rule written, an issue filed --
    while the live instances go unexamined. The check cost one loop over six
    strings.
    """
    body = text[body_start:body_end]
    return not any(token in body for token in _APPROXIMATED)


def _proc_subst_regions(text: str) -> list:
    """`(lt_idx, body_start, close_idx, depth, parent, real_end, closed)` per `<(`.

    Ordered by position, so siblings at one depth are disjoint and a child
    always follows its parent. `parent` indexes back into this same list, or is
    `-1` at the top level.

    A candidate with no matching `)` has its BODY taken to run to the end of
    the text, which is the fail-closed direction for `bash <(...)` and the
    fail-OPEN direction for `< <(...) bash` -- the extended body swallows the
    trailing executor, so the region is never classified as executed and the
    span list comes back empty rather than longer. An earlier version of this
    paragraph called the behaviour fail-closed without qualification, four
    paragraphs after the note that records the asymmetry. The seventh tuple
    field says whether a closer was actually recorded, and `_depth_view` reads
    it so the blanking does not reach past the region.

    The earlier version dropped it, justified as "bash rejects the command
    outright". That is a claim about bash, and the condition is a claim about
    THIS SCANNER -- `bash <(use_case=1; echo "<merge>")` is balanced, bash
    accepts it, bash runs the merge, and a modelling bug here read it as
    unbalanced (ai-config#1308 review, round 3 findings 1 and 3). Dropping made
    every present and future error in the paren model an ALLOW, which is the
    one direction this file never takes. A genuinely unbalanced command is
    rejected by bash before anything runs, so over-blocking one costs nothing.
    """
    closes, candidates = _paren_matches(text)
    regions, stack = [], []
    for lt_idx, open_idx in candidates:
        real_end = closes.get(open_idx, len(text))
        close_idx = real_end
        if not _body_is_simple(text, open_idx + 1, close_idx):
            close_idx = len(text)
        while stack and lt_idx > regions[stack[-1]][2]:
            stack.pop()
        # Both ends are kept, and the difference is load-bearing.
        #
        # `close_idx` is what the SPAN uses: an unmodelled body is assumed to
        # run to end of text, so everything after it is live. `real_end` is
        # what BLANKING uses, and blanking to the extended end was an
        # executing fail-open.
        #
        # `bash <(...)` puts the executor BEFORE the region, where a longer
        # body cannot hide it. `< <(...) bash` puts it AFTER, so blanking to
        # end of text erased the `bash` itself; `executes_its_input_ends`
        # then found no executor, the region was never classified as
        # executed, and the span list came back EMPTY rather than longer.
        # Five of the six `_APPROXIMATED` entries had a `bash -n` clean
        # proof of concept that ran a real merge, each blocked by four
        # earlier revisions of this branch and allowed from the whitelist
        # commit onward (ai-config#3649).
        #
        # The premise the whitelist rests on -- "extending a body is the
        # fail-closed direction" -- is therefore true only once blanking
        # stops at the real closer.
        #
        # `real_end` alone was not enough, and that is this fix's own missed
        # half. `closes.get(open_idx, len(text))` DEFAULTS to end of text, so
        # for a candidate with no recorded closer `real_end` IS the extended
        # end and blanking erased the trailing executor exactly as before.
        # Two routes reach that state with valid bash -- a `case` pattern's
        # `)`, and `_paren_matches` popping the closer on quote imbalance --
        # and each ran a real merge while the hook allowed it, with the
        # leading-executor twin of the same command blocking (ai-config#3635
        # pre-merge gate). `closed` is what lets `_depth_view` tell the two
        # apart.
        regions.append((lt_idx, open_idx + 1, close_idx,
                        len(stack), stack[-1] if stack else -1, real_end,
                        open_idx in closes))
        stack.append(len(regions) - 1)
    return regions


# What a blanked region is filled with, and it is deliberately NOT a space.
#
# EXEC_AT_CMD_POS is quadratic on a long WHITESPACE run -- its command-position
# lead is `[;&`()\n\s]\s*` followed by two bounded repetitions that each end in
# `\s*`/`\s+`, so every position in the run re-tries the same partitions.
# Measured on `main`: `echo x` plus 1200 trailing spaces takes 1502ms inside
# `offending`, and 2400 takes 5886ms. That is pre-existing (ai-config#3640) --
# but filling a view with spaces would hand that regex its worst input once per
# nesting level, so a 400-deep nest cost 1288ms here before this character
# changed.
#
# What makes NUL work is narrow, and an earlier version of this note overstated
# it as "NUL is in no character class this file matches" -- false, since `\S`,
# ENV_WRAP and VAR_PREFIX all match it. What is true is the only part that
# matters: NUL is not in PERMISSIVE_LEAD's `[;&`()\n\s]`, so no command
# position opens inside a filled run and the whitespace partitioning above
# cannot start (ai-config#1308 review, finding 5).
#
# `_FILL` fixes the WHITESPACE shape and not the others. A run of `$(` is still
# quadratic in EXEC_AT_CMD_POS itself, and where a depth view IS built, running
# that scan once per view multiplies it -- bounded by `MAX_PROC_SUBST_DEPTH` at
# 7 rather than by the nesting depth, so a constant factor on a pre-existing
# quadratic rather than a new order. The quadratic itself is ai-config#3640.
#
# An earlier version of this comment quoted "380ms on `main` against 923ms
# here" for 6 KB of `$( ` repetitions. Re-measured on this revision: 385ms,
# against 381ms on `main`. The figure was wrong AND the mechanism could not
# have applied to that input, because `'$( ' * 2000` contains no `<(` at all --
# `_proc_subst_regions` returns 0 regions, `live_proc_subst_spans` returns at
# `if not regions`, and `_depth_view` is never called. A measurement quoted
# beside a mechanism it cannot exercise is how the next reader learns a wrong
# cost model (round 6 finding 7).
_FILL = "\x00"


def _blank(view: list, start: int, stop: int) -> None:
    """Fill `view[start:stop]` with `_FILL`, keeping one space at each end.

    The end spaces replace the `<` and the `)` themselves, so they supply the
    command position PERMISSIVE_LEAD needs on either side of a filled run.

    They are NOT what saves `< <(...) bash`: the space before that `bash` sits
    outside the blanked range and is never touched, and deleting both
    assignments still blocks it and fails no suite case. An earlier version of
    this docstring claimed otherwise (ai-config#1308 review, finding 4). What
    they do change is degenerate input -- a fuzz over 120,000 random token
    strings found 103 verdict differences with them removed -- so they stay,
    with the reason stated as what it is.
    """
    # `stop` may run one past the end: a candidate with no matching `)` fails
    # closed with its body taken to the end of the text, and the caller then
    # asks to blank through `body_end + 1`.
    stop = min(stop, len(view))
    if stop <= start:
        return
    for i in range(start, stop):
        view[i] = _FILL
    view[start] = " "
    view[stop - 1] = " "


def _depth_view(text: str, regions: list, depth: int) -> str:
    """`text` with only the simple commands at nesting `depth` legible.

    Length-preserving, so one set of offsets indexes this and `text` alike.

    Two blankings, and the second is the whole point. Everything outside a
    depth-`depth` body is blanked, so a separator in an enclosing shell cannot
    bound a command in this one. Then every depth-`depth` substitution is
    blanked WHOLE -- its `<(`, its body, and its `)` -- so the enclosing simple
    command reads as one contiguous run.

    Blanking the DELIMITERS is what finding 1 of ai-config#1308's review
    turned on. `(` and `)` are COMMAND_SEPARATORs, so leaving them in place
    cuts the enclosing simple command in two, and an executor written on the
    far side of the substitution lands in a different segment:
    `< <(echo "<merge>") bash` really runs the merge, and a scan that only
    looked BEFORE the `<(` never saw the `bash`. This file already recorded
    that lesson for heredocs -- "A redirection may appear anywhere in a simple
    command ... Order was never part of the question" -- and the first draft of
    this scanner reproduced it anyway.
    """
    if depth == 0:
        view = list(text)
    else:
        view = [_FILL] * len(text)
        for (_lt, body_start, body_end, region_depth, _parent, _real,
                _closed) in regions:
            if region_depth == depth - 1:
                view[body_start:body_end] = list(text[body_start:body_end])
                # The `(` and `)` just outside the body become the command
                # positions its first and last simple commands anchor on.
                if body_start:
                    view[body_start - 1] = " "
                if body_end < len(view):
                    view[body_end] = " "
    for (lt_idx, body_start, _body_end, region_depth, _parent, real_end,
            closed) in regions:
        if region_depth != depth:
            continue
        if closed:
            # `real_end`, never the extended end -- see `_proc_subst_regions`.
            _blank(view, lt_idx, real_end + 1)
        else:
            # No closer was recorded, so `real_end` is the extended end and
            # blanking to it erases whatever follows -- including a trailing
            # executor. Blank the `<(` DELIMITER only: that is what has to go,
            # since `(` is a COMMAND_SEPARATOR and would otherwise cut the
            # enclosing simple command in two. Everything after it stays
            # legible, which is the over-detecting direction and the one this
            # file takes everywhere else.
            _blank(view, lt_idx, body_start)
    return "".join(view)


def live_proc_subst_spans(text: str) -> list:
    """Body spans of `<(...)` process substitutions whose output is EXECUTED.

    `<(...)` runs the body and hands the caller a `/dev/fd/N` path whose
    contents are the body's OUTPUT. When the caller runs what it is given, that
    output is a script -- so `bash <(echo "<merge>")`, `sh <(printf "%s"
    "<merge>")`, `source <(...)` and `. <(...)` all run the merge, while the
    merge text never appears at a command position anywhere in the command
    line.

    `mask_inert_quotes` could not see it. `(` is a COMMAND_SEPARATOR, so
    scanning back from a quote inside the body stops at the `(` and never
    reaches the `bash` in front of it: the quoted merge was masked as prose and
    the guard returned allow (ai-config#1308). Widening the command-position
    anchor does not reach this, and neither does the live-operand rule -- the
    executor is plainly visible and it is the OPERAND that is unreachable.

    The test is CO-OCCURRENCE, not order: does the simple command owning this
    `<(` invoke something that executes its input, anywhere on it? A
    redirection may be written before the command name, so `bash <(...)` and
    `< <(...) bash` are the same command and both run the body's output. See
    `_depth_view`.

    Comments are masked first. A `)` inside a shell comment is literal to bash,
    structural to this scanner, and leaves the quote state BALANCED, so the
    quote-blind merge never runs and the body is truncated -- which is why the
    call belongs here.

    Its history is worth stating precisely, because the obvious summary is now
    wrong. Removing the call WAS a fail-open in round 5's code, where
    `sh <(#)\necho "<merge>")` ran a real merge with it gone (round 5
    finding 1). It is no longer, because `_APPROXIMATED` lists `#`: with the
    masking removed the body reads `#`, `_body_is_simple` returns False, the
    region runs to end of text, and all three variants still BLOCK (verified
    round 6 finding 6). So this call is now redundant with the whitelist for
    the case that motivated it, and is kept because the whitelist's coverage of
    `#` is itself the thing under review -- not because removing it would
    reopen that merge today. Stating the round-5 finding in the present tense
    was the error the round-5 docstring made about round 4, one revision on.

    Returns maximal `(body_start, body_end)` pairs, disjoint and sorted by
    start. Disjoint because a substitution inside an already-live body is
    skipped rather than recorded: its own enclosing command may well not be an
    executor (`bash <(cat <(echo "<merge>"))`), and the outer span already
    covers it.

    `cat <(echo "<merge>")` is deliberately NOT a span, because `cat` does not
    run its input. That is a claim about `cat`, NOT about the command line, and
    two shapes make the difference concrete. `cat <(echo "<merge>") | bash`
    merges, because SPLIT makes the pipe a segment boundary. And
    `echo "<merge>" > >(bash)` merges with no pipe at all, because only `<(` is
    collected here -- an OUTPUT substitution fed by the enclosing command's
    stdout is a script this scanner never looks at.

    Both are allowed on this branch and on `main` alike, and both are
    ai-config#3639. Naming only the pipe was wrong (ai-config#1308 review,
    finding 3): the diff's own `echo x > >(bash -c "<merge>")` BLOCK case
    catches the merge INSIDE the substitution and says nothing about the merge
    FEEDING it, which is the shape that is open.
    """
    text = mask_trailing_comments(text)
    regions = _proc_subst_regions(text)
    if not regions:
        return []

    # `covered` means live OR inside something live, and the OR is the point:
    # skipping a child because its parent runs must mark the CHILD too, or a
    # grandchild reads an unmarked parent, evaluates itself, and records a span
    # already inside a recorded one -- breaking the disjointness
    # `mask_inert_quotes` bisects on.
    #
    # There was a second array, `live`, kept for that contrast. It was written
    # and never read, so it explained a distinction the code did not make
    # (ai-config#1308 review, round 3 finding 5).
    covered = [False] * len(regions)
    spans = []
    by_depth = {}
    for index, region in enumerate(regions):
        by_depth.setdefault(region[3], []).append(index)
    deepest = max(by_depth)
    for depth in range(deepest + 1):
        at_depth = by_depth.get(depth)
        if not at_depth:
            continue
        if depth > MAX_PROC_SUBST_DEPTH:
            # Past the cap, stop asking and assume the body runs.
            #
            # `covered` is set on EVERY region here, not only the ones that
            # record a span. Marking only the recorders left the first region
            # past the cap uncovered -- its parent was covered, so it was
            # skipped without being marked -- and its own child then read an
            # uncovered parent and appended a span INSIDE the recorded
            # ancestor. That breaks the disjointness `mask_inert_quotes`
            # bisects on, and the bisect then lands on the inner span and
            # reports the quote as dead: a nest one level past the cap ran a
            # real merge and was allowed (ai-config#1308 review, finding 1).
            # The loop that did this was written as a separate tail pass, which
            # is how it came to disagree with the main loop about `covered`.
            for index in at_depth:
                parent = regions[index][4]
                if parent < 0 or not covered[parent]:
                    spans.append((regions[index][1], regions[index][2]))
                covered[index] = True
            continue
        view = _depth_view(text, regions, depth)
        separators = list(COMMAND_SEPARATOR.finditer(view))
        sep_ends = [m.end() for m in separators]
        sep_starts = [m.start() for m in separators]
        exec_ends = executes_its_input_ends(view)
        for index in at_depth:
            (lt_idx, body_start, body_end, _depth, parent, _real,
             _closed) = regions[index]
            if parent >= 0 and covered[parent]:
                covered[index] = True
                continue  # already covered by an enclosing executed body
            # bisect_RIGHT: a separator ENDING exactly at `lt_idx` bounds this
            # segment, and bisect_left would return its own index and hand back
            # the separator before it -- reaching into the previous segment for
            # an executor that never introduced this command.
            i = bisect.bisect_right(sep_ends, lt_idx)
            seg_start = sep_ends[i - 1] if i else 0
            j = bisect.bisect_left(sep_starts, body_end)
            seg_end = sep_starts[j] if j < len(sep_starts) else len(view)
            if bisect.bisect_right(exec_ends, seg_end) > bisect.bisect_left(
                    exec_ends, seg_start):
                covered[index] = True
                spans.append((body_start, body_end))
    spans.sort()
    return spans


def _double_quoted_spans(text: str) -> list:
    """`(open, close, in_subst)` for each double-quoted span, sorted by open.

    Models what a flat regex cannot: inside `"..."` a `$(` starts a command
    substitution whose own quotes are fresh words, so a `"` there does not
    close the outer span (ai-config#3646). An unterminated span is not
    reported, as the regex this replaced did not report one either.

    `in_subst` says the span sits inside a `$( )`, quoted or not. Its text is
    printed by a command whose output the enclosing command may well run
    (`eval "$(echo "<merge>")"`, `eval $(echo "<merge>")`), and this scanner
    does not model which consumers run their input, so such a span is kept
    live. The flat regex kept most of them live by mispairing their quotes;
    that was the fail-closed direction reached by accident, and it failed
    open as soon as an escaped quote shifted the pairing.

    A single quote is skipped only inside a substitution. At top level it is
    ignored, as the regex ignored it: an apostrophe in an executing heredoc
    body is unbalanced, and skipping to the next `'` swallowed the rest of
    the line and hid a merge after it.

    Iterative, with an explicit stack, so a deep `"$("$(...` nest cannot hit
    Python's recursion limit.
    """
    spans, stack, i, n = [], [], 0, len(text)
    subst_depth = 0
    while i < n:
        c = text[i]
        top = stack[-1] if stack else None
        if c == "\\":
            i += 2
            continue
        if top is not None and top[0] == "d":
            if c == '"':
                _kind, start, nested = stack.pop()
                spans.append((start, i, nested))
            elif c == "$" and text.startswith("$(", i):
                stack.append(["s", 1])
                subst_depth += 1
                i += 2
                continue
            elif c == "`":
                k = text.find("`", i + 1)
                i = i + 1 if k < 0 else k + 1
                continue
        elif c == "'" and top is not None:
            k = text.find("'", i + 1)
            i = i + 1 if k < 0 else k + 1
            continue
        elif c == '"':
            stack.append(["d", i, subst_depth > 0])
        elif c == "$" and text.startswith("$(", i):
            stack.append(["s", 1])
            subst_depth += 1
            i += 2
            continue
        elif top is not None and c == "(":
            top[1] += 1
        elif top is not None and c == ")":
            top[1] -= 1
            if top[1] == 0:
                stack.pop()
                subst_depth -= 1
        i += 1
    return sorted(spans)


def mask_inert_quotes(text: str, exec_subject: str | None = None) -> str:
    """Blank quoted spans that bash cannot execute, preserving length.

    `exec_subject` is the text the EXECUTOR scan reads, defaulting to `text`.
    The caller passes the pre-`mask_payloads` string, because `mask_payloads`
    blanks a flag's following word without checking that the flag belongs to a
    `gh`/`glab` invocation -- so `nsenter -t 1 -m bash -c "<merge>"` had its
    `bash` erased before this function ever saw it, and the operand was then
    masked as prose. The executor word was invisible to the check that decides
    whether it is there.

    Both strings are length-preserving, so one set of offsets indexes either.
    Separator offsets still come from `text`: a separator inside a quoted span
    is not a command separator, and reading them off the unmasked subject would
    push a segment boundary PAST a real executor -- under-detecting, which is
    the direction that hides a merge.

    Length-preserving because `offending` derives segment offsets from one
    string and slices another with them; a shorter result would misalign the
    segment reported in the refusal message.

    A single-quoted span is wholly inert. A double-quoted span is inert EXCEPT
    for `$(...)` and backtick substitutions, which bash still expands inside
    double quotes -- those are preserved verbatim, so hiding a merge in one
    still blocks.

    An executor's own quoted operand (`bash -c "<merge>"`, `eval "<merge>"`,
    `ssh host "<merge>"`) is NOT inert -- bash runs it -- so it is kept
    verbatim and only its delimiters are blanked. Blanking the delimiters
    rather than skipping the span is what leaves a whitespace command position
    in front of the operand for the permissive pass to anchor on.

    An earlier version masked every quoted span and relied on the narrow pass
    to catch these on raw text via EXEC_WRAP. That worked only while the
    wrapper before the executor was one of KEYWORD_PREFIX's six literals: any
    flag or unlisted wrapper (`sudo -u x bash -c`, `timeout 5 bash -c`,
    `xargs -0 bash -c`) broke the narrow anchor, the span was masked as prose,
    and the merge ran. The enumeration failing in a third place is what moved
    the decision here, where the safe direction is to mask LESS.
    """
    def blank(s: str) -> str:
        return "".join("\n" if c == "\n" else " " for c in s)

    if exec_subject is None or len(exec_subject) != len(text):
        exec_subject = text
    exec_ends = [m.end() for m in EXEC_AT_CMD_POS.finditer(exec_subject)]
    # Read off the SAME subject the executor scan reads, for the same reason:
    # `mask_payloads` can blank the executor word before this function sees it.
    # Both strings are length-preserving, so these offsets index either.
    proc_spans = live_proc_subst_spans(exec_subject)
    proc_starts = [start for start, _ in proc_spans]

    def live_operand_test(subject: str):
        """A `quote_start -> bool` test over one fixed subject string.

        BOTH the separator offsets and the executor offsets are computed once
        per pass, and each quote then answers by binary search. Scanning for an
        executor per quote is quadratic in the number of quoted spans -- and
        bounding the scan by the nearest separator does not fix it, because a
        long command line with no separators at all leaves every scan starting
        from zero. Measured on 2000 quoted spans: 1787ms rescanning, 305ms
        precomputed, against a hook that runs before every Bash call. Same trap
        VAR_PREFIX's bound was added for, reached by a different route.
        """
        seps = [m.end() for m in COMMAND_SEPARATOR.finditer(subject)]

        def test(quote_start: int) -> bool:
            # A quote anywhere inside an EXECUTED process-substitution body is
            # live, whatever separators sit between it and the `<(`. Bash runs
            # the body's whole output, so `bash <(echo a; echo "<merge>")`
            # merges exactly as `bash <(echo "<merge>")` does -- and the `;`
            # would otherwise reset the command position past the executor.
            k = bisect.bisect_right(proc_starts, quote_start)
            if k and quote_start < proc_spans[k - 1][1]:
                return True
            j = bisect.bisect_right(exec_ends, quote_start)
            if j == 0:
                return False
            i = bisect.bisect_left(seps, quote_start)
            seg_start = seps[i - 1] if i else 0
            return exec_ends[j - 1] >= seg_start

        return test

    live = live_operand_test(text)

    # The spans come from a scanner rather than a regex, because bash restarts
    # quoting inside `"$( ... )"`. A flat `"..."` regex closed the outer word
    # at the first inner quote, so `eval "$(cat <(echo "a\"b"; echo "<merge>"))"`
    # paired the quotes wrongly and masked the merge as prose (ai-config#3646).
    # Outer spans come first. A live span keeps its inner text and loses only
    # its delimiters, so a span nested in it is judged on its own; an inert
    # span is masked whole, and anything nested in it is already handled. A
    # span inside a substitution is kept live; see `_double_quoted_spans`.
    out, masked_to = list(text), -1
    for start, end, in_subst in _double_quoted_spans(text):
        if start < masked_to:
            continue
        out[start] = out[end] = " "
        if not in_subst and not live(start):
            out[start + 1:end] = mask_subexpressions(text[start + 1:end])
            masked_to = end
    text = "".join(out)

    live = live_operand_test(text)

    def repl_single(m: "re.Match") -> str:
        if live(m.start()):
            return " " + m.group(0)[1:-1] + " "
        return blank(m.group(0))

    return re.sub(r"'[^']*'", repl_single, text, flags=re.DOTALL)


# A delimiter that is one quoted string, or one plain word with an optional `\` before
# it. Any other spelling (`<<EOF"x"`, `<<EOF$x`) is not read, so its body is judged as commands.
HEREDOC_START = re.compile(
    r"""<<-?[ \t]*
    (?: (?P<quote>['"]) (?P<text>[^'"\\$`\n]+) (?P=quote)
      | (?P<escape>\\?) (?P<word>[A-Za-z_][\w.+-]*) )
    (?=[\s;&|<>()]|$)""",
    re.VERBOSE,
)


def _heredoc_intro(line: str):
    """The first `<<DELIM` on `line` that is a REAL heredoc introducer, or None.

    Quote context decides it, and getting this wrong fails OPEN rather than
    noisily: `echo "see <<EOF for details"` introduces no heredoc, but treating
    it as one masks every following line until a lone `EOF` that never comes --
    hiding any real merge command underneath it. Same for a `grep "<<PATTERN"`.

    `<<<` is a herestring, not a heredoc, and is skipped whole: scanning it
    character by character would otherwise match `<<` at its second `<` and read
    the rest as a delimiter.
    """
    in_single = in_double = escaped = False
    i, n = 0, len(line)
    while i < n:
        c = line[i]
        if escaped:
            escaped = False
        elif c == "\\" and not in_single:
            escaped = True
        elif c == "'" and not in_double:
            in_single = not in_single
        elif c == '"' and not in_single:
            in_double = not in_double
        elif c == "<" and not in_single and not in_double:
            if line.startswith("<<<", i):
                i += 3
                continue
            m = HEREDOC_START.match(line, i)
            if m:
                return m
        i += 1
    return None


def mask_heredocs(text: str) -> str:
    """Mask heredoc bodies, preserving length and line structure.

    A QUOTED delimiter (`<<'EOF'`, `<<"EOF"`, `<<\\EOF`) tells bash to perform no expansion
    at all in the body, so nothing in it can execute: it is inert text and is
    masked in full. An UNQUOTED delimiter (`<<EOF`) does expand, so only the
    literal prose is masked and `$(...)` / backtick substitutions are left live,
    exactly as mask_subexpressions does for payload flags.

    Without this a heredoc carrying prose ABOUT a merge command was matched as
    one -- which is how filing ai-config#1279 was itself blocked, by the guard
    matching its own refusal text quoted inside a `gh issue create` heredoc.

    But "inert text" is a claim about the CONSUMER, not about the heredoc. A
    body fed to a shell (`bash <<EOF`, `ssh host <<EOF`) is a script, and
    masking it hid a real merge from both later passes -- the quoted-delimiter
    form included, since `<<'EOF'` suppresses expansion and bash still runs
    what it reads. Those are left untouched; see HEREDOC_EXECUTOR.

    A `<<WORD` with no closing `WORD` line is left untouched too. It is often not a
    heredoc at all (`$((1<<N))`), and masking to the end of the text hid every
    command after it.
    """
    lines = text.split("\n")
    out = list(lines)
    last_line = {line.strip(): n for n, line in enumerate(lines)}
    i = 0
    while i < len(lines):
        m = _heredoc_intro(lines[i])
        delim = m and (m["text"] or m["word"])
        if not m or last_line.get(delim, 0) <= i:
            i += 1
            continue
        quoted = bool(m["quote"] or m["escape"])
        executes = bool(HEREDOC_EXECUTOR.search(lines[i]))
        j = i + 1
        while lines[j].strip() != delim:
            if not executes:
                out[j] = " " * len(lines[j]) if quoted else mask_subexpressions(lines[j])
            j += 1
        i = j + 1
    return "\n".join(out)


def mask_payloads(text: str) -> str:
    """Mask string payload flags (--body, -m, etc.) so benign occurrences of gh pr merge inside commit/PR messages do not trigger false positives.

    Leaves command substitutions (`...` or $(...)) inside payload flags unmasked so malicious execution cannot be hidden inside payload flags.
    """
    flag_pattern = (
        r"(?:--body-file\b|--body\b|--title\b|--subject\b|--comment\b|--message\b|"
        r"--commit-title\b|--commit-message\b|--reason\b|--notes\b|--description\b|"
        r"--summary\b|-m\b|-b\b|-d\b|-t\b|-s\b|"
        r"(?:-f|-F|--field|--raw-field|--input)\s+"
        r"(?:body|title|subject|comment|message|commit_title|commit_message|reason|notes|description|text|summary)\b)"
    )
    # The spaces, an optional `=`, and the spaces after it. Written so the
    # second run of spaces can only follow an `=`: the plain
    # `[ \t]*=?[ \t]*` splits one run of spaces between its two halves in
    # every possible way, which is quadratic on the long run of spaces left
    # where a masked quoted body was (3 s for a 28 KB command, ai-config#6801).
    assign = r"[ \t]*(?:=[ \t]*)?"

    def repl_double(m):
        return m.group(1) + mask_subexpressions(m.group(2))

    def repl_single(m):
        val = m.group(2)
        return m.group(1) + "".join("\n" if c == "\n" else " " for c in val)

    def repl_unquoted(m):
        return m.group(1) + mask_subexpressions(m.group(2))

    text = re.sub(rf"({flag_pattern}{assign})(\"(?:\\.|[^\"])*\")", repl_double, text, flags=re.DOTALL)
    text = re.sub(rf"({flag_pattern}{assign})(\'(?:\\.|[^\'])*\')", repl_single, text, flags=re.DOTALL)
    text = mask_trailing_comments(text)
    text = re.sub(rf"({flag_pattern}{assign})(`[^`]*`|\$\([^)]*\)|[^-;\s&|\n][^;\s&|\n]*)", repl_unquoted, text)
    return text


# --- Standing per-repository merge grant ---------------------------------
#
# ai-config#1352: the user granted a STANDING merge permission for PRs
# targeting the ai-config repository (and later the macros repo, below) -- "PRs targeting the ai-config repo should have a
# standing mwc". That is not the session-scoped kind `/mwc` records, so the
# guard has to honour it with no marker file and no per-session enabling step.
#
# The grant is TARGET-scoped, which makes it strictly TIGHTER than the session
# grant it sits beside: `check_mwc_active()`'s marker lives in the CURRENT
# repository's git dir, so an active MWC authorizes `gh pr merge -R other/repo`
# run from an ai-config checkout. This one reads the repo the merge lands in.
#
# Deliberately NOT env-configurable, against the usual
# shared/coding/configurable-parameters.md default. An env-settable allowlist
# would widen a security guard from ambient state that a reader of the command
# cannot see, and `ALLOW_MERGE=1` already covers the one-off case from inside
# the command text. Adding a repository here is a one-line diff, and code
# review is the right gate for an allowlist.
#
# The shared math-macros repo carries the same standing grant (user directive,
# 2026-10-02: "the macros repo should have a standing mwc grant"). It answers
# to both owner spellings: d-morrison/macros and Morrison-Lab/macros both
# resolved, with the same HEAD (fb15659c), to `git ls-remote` on 2026-10-02.
#
# The gha repo (reusable workflows and actions) carries it too (user
# directive, 2026-10-16: "gha should have a standing merge grant"). Its own
# CLAUDE.md already claimed the grant (ai-config#3490); this makes the hook
# agree. The Scope Limit binds it like the others.
STANDING_MERGE_GRANT_REPOS = frozenset(
    {
        "morrison-lab/ai-config",
        "d-morrison/macros",
        "morrison-lab/macros",
        "morrison-lab/gha",
        # The lab's template repositories count as infra (Ezra, 2026-12-08:
        # "all template repos count as infra").
        "morrison-lab/qwt",
        "morrison-lab/qbt",
        "morrison-lab/qmt",
        "morrison-lab/qet",
        "morrison-lab/rpt",
        "morrison-lab/grt",
        "morrison-lab/slidebreak",
        # The lab's Quarto extension repositories (Ezra, 2026-12-10: "quarto
        # extensions count as infra"). A vendored copy in another repository
        # counts through the `_extensions/` entry of INFRA_PATH_PATTERNS.
        "morrison-lab/answer-space",
        "morrison-lab/rainbow-parens",
        "morrison-lab/div-anchors",
        "morrison-lab/quarto-callouty-theorem",
        "morrison-lab/authors-block",
        "d-morrison/code-language-labels",
        # Ezra, 2026-12-10: "add racket-doc-links to the standing merge-grant
        # list".
        "morrison-lab/racket-doc-links",
        # The lab's shared Quarto extension (Ezra, 2026-12-17: swapping in or
        # bumping it is infra).
        "morrison-lab/qwx",
        # Ezra, 2026-12-31, tapping "Both, from now on" on a card that named
        # it (ai-config#7862). The repository moved from d-morrison, and cloud
        # sessions still use the old name.
        "morrison-lab/equation-anchors",
        "d-morrison/equation-anchors",
    }
)

# Only the GitHub PR-merge forms carry the grant, which is what the user
# granted: "PRs targeting the ai-config repo".
#   - `repos/<owner>/<name>/merges` is a direct BRANCH merge, not a PR merge --
#     it writes to the default branch with no PR, review or required check.
#   - a GraphQL `mergePullRequest` names its target by node id, so no repo is
#     derivable from the command at all.
#   - the two glab forms are GitLab; this repository is on GitHub.
# Each of those three keeps the baseline prohibition.
STANDING_GRANT_LABELS = frozenset({"gh pr merge", "gh api PR merge"})
# The labels of a direct branch merge (REST `repos/O/R/merges` or GraphQL
# `mergeBranch`). No grant read from the transcript or the mwc marker covers
# one; only the per-command override does (ai-config#5959).
BRANCH_MERGE_LABELS = frozenset({
    "gh api repository merge", "gh api GraphQL branch merge",
    "HTTP client repository merge", "HTTP client GraphQL branch merge",
    # An HTTP client call the guard cannot read is denied whatever grant
    # is active, like a branch merge (ai-config#6799).
    "HTTP client unresolved merge",
})

# --- Merges sent by a generic HTTP client (ai-config#6779) -----------------
#
# `curl -X PUT https://api.github.com/repos/O/R/pulls/N/merge` and
# `curl -X POST .../repos/O/R/merges` reach the same REST endpoints as
# `gh api`, and no pattern above names curl, so both passed with no grant.
#
# Not folded into _merge_patterns, for two reasons:
#   - mask_payloads blanks the word after `-d` and `-s`, which for curl are a
#     request body and the silent flag. So the masked views can hide the URL
#     (`curl -s https://.../merge`) or a GraphQL body
#     (`-d '{"query":"mutation{mergePullRequest...}"}'`). Only the client's
#     COMMAND POSITION is read from the masked views; its arguments are read
#     from the unmasked segment.
#   - The method is not read at all. Every write flag a client takes (curl
#     -X/--request/-d/--data*/--json/-F/-T, a combined `-sXPUT`, a `-K`
#     config, wget --method/--post-data, httpie's positional PUT) would be
#     another enumeration, and each miss fails open. A read of these
#     endpoints (GET pulls/N/merge, "is it merged?") is rare and `gh api`
#     serves it, so it is blocked too; ALLOW_MERGE=1 clears a real one.
#
# The arguments are split into shell words by `shlex`, which joins and
# removes quotes and backslashes as bash does (`"https://.../pulls/1/"merge`
# is one word) and ends a word at `( ) < > & | ;` as bash does
# (`.../merges>/dev/null`). Each word is then decoded (JSON `\uXXXX` escapes, percent-
# encoding), and a URL's path is matched after its query and fragment are
# dropped and its dot segments resolved. Matching ignores case.
#
# Run-time expansions are NOT evaluated, and no word-level rule decides
# whether one hides a merge. Review of ai-config#6799 showed word-level rules keep missing shapes
# (split path words such as `re$'p'os`, whole-URL substitutions, curl
# `--variable`), so the rule is per CALL. A call holding any run-time
# expansion (`$`, a backtick, an unquoted bash brace or pathname glob, a
# curl URL glob it cannot expand, `--variable`/`--expand-*`/`-K`), or a
# write with no URL in sight (`xargs curl -X PUT`), is HTTP_UNRESOLVED_LABEL
# unless it cannot reach GitHub: every literal host non-GitHub (or a
# GitHub web host), "github" nowhere else, and each expansion a plain
# double-quoted `$NAME` in a value-only option's value (`--output="$F"`, or
# the word after a curl `_CURL_VALUE_WORDS` option, `-H "$H"`) or an
# httpie item after the URL. Never in a command substitution, beside
# "graphql", or in a URL whatever its host (GitLab and GitHub Enterprise
# have merge endpoints too); no xargs, parallel, file or stdin of URLs, or
# process substitution. GitHub reads with a variable (`pulls/$N`) are
# denied too; `gh api` serves those.
#
# Labels: the PR and MR forms are PR merges, which an active mwc grant
# covers as it covers `gh api ... pulls/N/merge`. The branch forms and the
# unresolved label are in BRANCH_MERGE_LABELS, so no grant covers them. None
# is in STANDING_GRANT_LABELS, so the standing, named and infra grants,
# which read the target from gh's own flags, never apply to an HTTP client.
#
# Not closed here: ai-config#6802 (`\curl`, `eval`), #6805 (files, rc
# files, redirects, other programs), #6800 (a quoted separator,
# except in _LITERAL_TEXT_COMMAND).
HTTP_CLIENT_NAMES = (
    r"curl|curlie|wget|wget2|http|https|httpie|httpx|xh|xhs|hurl|aria2c|lwp-request"
)
HTTP_CLIENT_PROG = (
    r"(?:(?:[/\w.-]+/)?(?:" + HTTP_CLIENT_NAMES + r")"
    r"|\$\{?(?:CURL|WGET|HTTP)\w*\}?"
    # A brace expansion that yields a client name: `{curl,}` runs curl.
    # Bounded, so a run of `{curl` cannot make the scan quadratic.
    r"|\{[^{}\s]{0,64}?(?<![\w-])(?:" + HTTP_CLIENT_NAMES + r")(?![\w-])[^{}\s]{0,64}\})"
    # `https://...` is a URL, not the httpie `https` program: a program name
    # ends at whitespace or the end of the text, never at `:` or `/`.
    r"(?![\w.:/-])"
)


def _http_client_anchor(lead: str) -> re.Pattern:
    return re.compile(lead + ENV_WRAP + r"(?:" + EXEC_WRAP + r")?" + HTTP_CLIENT_PROG,
                      re.IGNORECASE)


HTTP_CLIENT_ANCHORS = (_http_client_anchor(LEAD), _http_client_anchor(PERMISSIVE_LEAD))

# The endpoint shapes, matched against a word's normalized path (scheme,
# host, query and fragment removed; `.`/`..` and `//` resolved, as curl and
# GitHub do), so `-o /tmp/merge`, `merge.md` and `pulls/5/merge?x=/..` all
# read as what they are. `repositories/<id>/...` is GitHub's id-addressed
# form of `repos/<o>/<r>/...`.
# `pull/<n>/merge` (singular) is the github.com web form's merge action.
# The path is labelled whatever the method: a GET of `pulls/N/merge` (the
# merge-status read) is denied too, since curl's method can come from
# `-X`, a body, `-T`, `--json` or a config file, and reading it from the
# text would be one more parser to get wrong. `gh api` serves that read.
_HTTP_PR_MERGE = re.compile(r"(?:^|/)pulls?/[^/]+/merge/*$", re.IGNORECASE)
_HTTP_BRANCH_MERGE = re.compile(
    r"(?:^|/)(?:repos/[^/]+/[^/]+|repositories/[^/]+)/merges/*$", re.IGNORECASE)
# GitLab: `merge_requests/<iid>/merge`, and adding an MR to a merge train
# (`merge_trains/merge_requests/<iid>`), which merges it.
_HTTP_MR_MERGE = re.compile(
    r"(?:^|/)(?:merge_requests/[^/]+/merge|merge_trains/merge_requests/[^/]+)/*$", re.IGNORECASE)
_URL_PREFIX = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://[^/]*")
_HTTP_GRAPHQL_PR_MERGE = re.compile(
    # enqueuePullRequest adds a PR to a merge queue, which merges it once
    # its checks pass, as auto-merge does.
    # mergeRequestAccept is GitLab's GraphQL MR merge.
    r"mergePullRequest|enablePullRequestAutoMerge|disablePullRequestAutoMerge|enqueuePullRequest"
    r"|mergeRequestAccept",
    re.IGNORECASE)
_HTTP_GRAPHQL_BRANCH_MERGE = re.compile(r"mergeBranch", re.IGNORECASE)
_JSON_ESCAPE = re.compile(r"\\u([0-9A-Fa-f]{4})")
# A word that is a URL: a scheme, or a host-like first segment.
_URL_WORD = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.-]*://|[\w-]+(?:\.[\w-]+)+(?::\d+)?/)")
_LITERAL_HOST = re.compile(
    r"^(?:[A-Za-z][A-Za-z0-9+.-]*://)?(\[[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]*\]|[\w.-]+)(?::\d+)?(?:/|$)")
# The one write with no readable URL that is allowed (ai-config#6806): a whole
# command `curl <options> <loopback URL> <options>`, each option from this
# closed list and each value one literal word. A second URL, a second
# transfer, a config file, a redirect, `--connect-to`, or a variable falls
# outside the form and stays denied. Extend the list only with an option that
# cannot name a host or add a transfer.
_LOOPBACK_VALUE = r"""(?:'[^']*'|"[^"$`\\]*"|[\w@./:=,+-]+)"""
_LOOPBACK_OPTION = (
    r"(?:-[sSifv]+|(?:-X|--request)[ ]+[A-Z]+"
    r"|(?:-H|--header|-d|--data|--data-raw|--data-binary|--json)[ ]+" + _LOOPBACK_VALUE + ")")
_LOOPBACK_WRITE = re.compile(
    r"\s*curl(?:[ ]+" + _LOOPBACK_OPTION + r")*"
    r"[ ]+(?:localhost|127\.0\.0\.1)(?::\d+)?(?:/[\w./-]*)?"
    r"(?:[ ]+" + _LOOPBACK_OPTION + r")*\s*")
# Client options that build the request from text the hook cannot read.
# Case-sensitive, as curl's options are: `-k` is not `-K`.
_OPAQUE_OPTION = re.compile(
    r"^(?:--variable|--expand-[\w-]+|--config|--url-query)(?:=|$)|^-[A-Za-z]*K")
# curl takes any unique prefix of a long option (`--conf`, `--upl`); these
# are written out. Options whose prefix would loosen the check (`--globoff`,
# value options) stay out, so their prefixes stay unknown options.
_CURL_PREFIXED_LONG = ("--config", "--variable", "--url-query", "--upload-file")


def _curl_long_option(word: str) -> str:
    """`word` with a prefix of a `_CURL_PREFIXED_LONG` option written out."""
    name, eq, value = word.partition("=")
    if (not name.startswith("--") or len(name) < 4 or name in _CURL_PREFIXED_LONG
            or name == "--url"):  # a whole option of its own, not a prefix
        return word
    for option in _CURL_PREFIXED_LONG:
        if option.startswith(name):
            return option + eq + value
    return word


# Options and words that make a call a write, for a call that names no URL
# (`xargs curl -X PUT`, `wget --method=PUT -i -`).
_WRITE_WORD = re.compile(
    r"^(?:--request|--method|--data[\w-]*|--json|--form[\w-]*|--upload-file"
    r"|--post-data|--post-file|--body-data|--body-file|PUT|POST|PATCH|DELETE)(?:=|$)"
    r"|^-[A-Za-z]*[XdFT]")

HTTP_UNRESOLVED_LABEL = "HTTP client unresolved merge"
HTTP_UNRESOLVED_TEXT = (
    "This HTTP client call can reach GitHub and builds part of its request at run time "
    "(`$`, a backtick, a glob or brace, `--variable`/`--expand-*`/`-K`, stdin URLs) or has "
    "an unknown curl option before a value, so the guard cannot tell whether it merges. "
    "Use `gh api` for GitHub. For another host, write the URL literally, put unknown "
    "options after it, and keep each `$VAR` double-quoted in an option value "
    "(curl `-H \"Authorization: Bearer $T\"`; wget or httpie `--header=\"...$T\"`)."
)


def _decode_http_word(word: str) -> str:
    """A shell word as the client and the server read it.

    The shell's own quote and backslash removal is done by `shlex` before
    this. Decodes JSON `\\uXXXX` escapes, which GitHub's JSON parser resolves
    in a GraphQL body before GraphQL reads the query, then percent-encoding
    until stable, since a doubly encoded `%256D` can still be decoded by a
    proxy on the way.
    """
    word = _JSON_ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), word)
    for _ in range(4):
        decoded = urllib.parse.unquote(word)
        if decoded == word:
            break
        word = decoded
    return word


def _url_path(word: str) -> str:
    """The path part of a URL-like word, with dot segments resolved.

    Query and fragment go first, so a `/..` in either cannot reach back
    into the path; curl leaves the query alone and never sends the fragment.
    """
    word = _URL_PREFIX.sub("", word)
    word = re.split(r"[?#]", word, maxsplit=1)[0]
    if not word:
        return ""
    lead = "/" if word.startswith("/") else ""
    return lead + posixpath.normpath(word).lstrip("/")


def _shell_words(text: str) -> tuple[list, list]:
    """The shell words of `text`, quotes joined and removed as bash does.

    `"https://.../pulls/1/"merge` is one word, `.../pulls/1/merge`. Returns
    the words of the readings shlex parsed (empty when none did, and the
    call is then unreadable), and those plus a quote-stripped reading.
    """
    # The anchor can sit inside a quoted operand (`bash -c "curl ..."`,
    # `echo "curl ..." | bash`), where the first quote in this text CLOSES
    # the operand. Which reading is right depends on text before the anchor,
    # so every reading that parses is kept, and their words are pooled:
    # more words can only add matches.
    readings = [text]
    for quote in ('"', "'"):
        cut = re.search(r'(?<!\\)' + quote, text)
        if cut:
            readings.append(text[:cut.start()])
    parsed = []
    first = None
    for reading in readings:
        # Bash ends a word at `( ) < > & | ;` as well as at whitespace, so
        # `.../merges>/dev/null` and `(curl .../merge)` hand the client a
        # clean URL; plain shlex.split would leave the operator attached.
        lex = shlex.shlex(reading, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        lex.commenters = ""
        try:
            tokens = list(lex)
        except ValueError:
            continue
        if reading is text:
            first = tokens  # only the full reading decides opacity
        parsed += tokens
    # One more reading, with every quote and backslash removed, for an
    # operand whose inner quotes are escaped (`bash -c "curl \"$URL\""`),
    # which neither reading above splits into the words bash runs. It is
    # only ever searched for merges: its split is no evidence of an opaque
    # word, since it breaks `-H "X: $(date)"` apart.
    stripped = re.split(r"[\s()<>&|;]+", re.sub(r"[\"'\\]", "", text))
    return first or [], parsed + stripped


_QUERY_START = re.compile(r"[\w.%-]+=")


def _unquoted_expansion(text: str, braces_only: bool = False) -> bool:
    """Whether bash would brace-expand (or, unless `braces_only`, glob) in `text`.

    Only an unquoted `{a,b}`, `{a..b}`, `*`, `?` or `[` expands, so quoting
    is tracked here, on the raw text, rather than read after shlex has
    removed it: a JSON body in single quotes (`'{"a":1,"b":2}'`) is literal.
    One pass with a stack of open braces, so the scan is linear.
    """
    quote = None
    braces = []  # per open `{`: whether a `,` or `..` sits inside it
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if quote:
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c.isspace():
            braces.clear()
        elif not braces_only and (
                c in "*[" or (c == "?" and not _QUERY_START.match(text, i + 1))):
            return True  # a glob; `?key=` starts a URL query instead
        elif c == "{":
            braces.append(False)
        elif c == "}" and braces:
            if braces.pop():
                return True
        elif braces and (c == "," or text.startswith("..", i)):
            braces[-1] = True
        i += 1
    return False


def _unquoted_substitution(text: str) -> bool:
    """Whether `text` holds a `$` or backtick outside double or single quotes.

    Bash splits the result of an unquoted expansion into words, so
    `-o $OUT` can hand the client a second URL; a double-quoted one
    (`--output="$OUT"`) stays one word. A `$( )` inside double quotes is
    skipped whole, with its own quoting, so `"$(jq --arg a "$A" ...)"`
    reads as quoted.
    """
    quote = None
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if quote == '"' and text.startswith("$(", i):
            i = _skip_substitution(text, i + 2)
            continue
        if quote:
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c in "$`":
            return True
        i += 1
    return False


def _skip_substitution(text: str, i: int) -> int:
    """The index just past the `)` that closes a `$(` whose body starts at `i`.

    Tracks quotes inside the body, so a `)` in a quoted string does not close
    it. An unclosed body runs to the end of the text. Callers resume after
    the returned index, so the whole scan stays one pass.
    """
    depth = 1
    quote = None
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if quote:
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


# Long options whose `--name=value` word may hold a double-quoted expansion
# to a literal non-GitHub host: the value is never a request target. Only
# the `=` form counts. `--url`, `--proxy`, `--connect-to`, `--resolve`,
# `--config` and `--input-file` are deliberately absent.
_SAFE_VALUE_OPTIONS = {
    "output", "output-document", "output-file", "output-dir", "directory-prefix",
    "user", "password", "http-user", "http-password", "auth", "oauth2-bearer",
    "data", "data-raw", "data-binary", "data-urlencode", "data-ascii", "json",
    "form", "form-string", "post-data", "body-data", "raw",
    "header", "user-agent", "referer", "cookie", "cookie-jar", "write-out",
}
# curl takes no `--name=value` form: these standalone words take the next
# word as their value, which may hold a double-quoted expansion.
_CURL_VALUE_WORDS = {
    "-H", "--header", "-o", "--output", "-u", "--user", "-d", "--data",
    "--data-raw", "--data-binary", "--data-urlencode", "--json", "-A",
    "--user-agent", "-e", "--referer", "-b", "--cookie", "-c", "--cookie-jar",
    "-F", "--form", "--oauth2-bearer", "-w", "--write-out", "-X", "--request",
    "-m", "--max-time", "--retry", "--retry-delay", "--retry-max-time",
    "--connect-timeout", "--max-redirs", "--cacert", "--capath", "-E", "--cert",
    "--key", "-r", "--range", "-Y", "--speed-limit", "-y",
    "--speed-time", "--limit-rate",
}
# Absent: `-x`/`--proxy`, and `-T`, whose name curl appends to the path
# (`_upload_targets`).
_CURL_VALUE_LETTERS = set("HoudAebcFwXmEryY")  # a cluster's last letter: `-sSo`
# curl options with no value. After any unknown option no word is skipped:
# it may take the next word (`--noproxy -H "$X"` makes `"$X"` a URL).
_CURL_FLAG_LETTERS = set("sSfLkiIvgGNqRjJlOZ#")
_CURL_FLAG_WORDS = {
    "--silent", "--show-error", "--fail", "--fail-with-body", "--location",
    "--insecure", "--include", "--head", "--verbose", "--compressed",
    "--globoff", "--get", "--remote-name", "--no-buffer", "--http1.1",
    "--http2", "--no-progress-meter", "--fail-early", "--create-dirs",
    "--retry-connrefused", "--retry-all-errors", "--tcp-nodelay",
    "--location-trusted",
}
_HTTP_CLIENT_FAMILY = {
    "curl": "curl", "curlie": "curl", "wget": "wget", "wget2": "wget",
    "http": "httpie", "https": "httpie", "httpie": "httpie", "xh": "httpie",
    "xhs": "httpie",
}
# An httpie request item (`Header:value`, `field=value`, `q==v`, `f@file`)
# after the URL: its key is literal and cannot be a host, since a host
# holds a dot.
_HTTPIE_ITEM = re.compile(r"^[A-Za-z0-9_-]+(?::=@|:=|==|=@|=|:(?!//)|@)")
# Options that read URLs or settings from a file or stdin (wget/aria2c `-i`,
# wget `-e`). curl's `-i`/`-e` are harmless, so a curl-only segment skips it.
_INPUT_OPTION = re.compile(r"^(?:--input-file|--execute|--config)(?:=|$)|^-[A-Za-z]*[ie]")
def _run_by_stdin_args(prefix: str) -> bool:
    """Whether the client after `prefix` is run by xargs or parallel.

    Such a client takes further words, URLs included, from stdin. One pass
    over the whitespace-split words: a separator word ends the command, and
    a redirect such as `2>&1` does not.
    """
    found = False
    for word in prefix.split():
        if re.fullmatch(r"[;&|]+|.*[;|]", word):
            found = False
        elif word.rsplit("/", 1)[-1].lstrip("(").lower() in ("xargs", "parallel"):
            found = True
    return found
# GitHub hosts that serve no API, so no merge endpoint, for a fully
# literal URL in a call whose expansions all sit in safe option values.
_GITHUB_WEB_HOSTS = {
    "github.com", "codeload.github.com", "raw.githubusercontent.com",
    "objects.githubusercontent.com", "gist.githubusercontent.com",
}
_GITHUB_WEB_HOST_TEXT = re.compile(
    r"(?<![\w.-])(?:" + "|".join(re.escape(h) for h in _GITHUB_WEB_HOSTS) + r")(?![\w.-])",
    re.IGNORECASE)
_SHELL_OPERATOR = re.compile(r"^[()<>&|;]+$")
_SAFE_VALUE_WORD = re.compile(r"^--([\w-]+)=")
_CURL_GLOB_WORD = re.compile(r"[{}\[\]]")
# A URL whose scheme and host are literal: a glob after the host only
# changes the path, so the host test decides the call.
_IPV6_LITERAL = r"\[[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]*\]"
_LITERAL_AUTHORITY_URL = re.compile(
    r"^[A-Za-z][\w+.-]*://(?:[^/?#{}\[\]\s@]*@)?(?:" + _IPV6_LITERAL
    + r"|[^/?#{}\[\]\s]+)(?::\d+)?(?:[/?#]|$)")
_IPV6_BRACKET = re.compile(_IPV6_LITERAL)


def _curl_glob_word(words: list) -> tuple:
    """The URL globs curl would expand: (an unreadable glob, literal-host globs).

    Options are read as `_uncertain_target` reads them (a value option's
    next word is skipped only while every option is known, before any
    operator or `--`), and `-g`/`--globoff` count only then. A literal-host
    URL goes in the list, to be expanded; any other glob word sets the flag.
    """
    skip = False
    options_done = False
    ambiguous = False
    globoff = False
    found = False
    literal = []
    for word in words:
        if _SHELL_OPERATOR.match(word):
            ambiguous = True
            skip = False
            continue
        if skip:
            skip = False
            continue
        if word == "--" and not options_done:
            options_done = True
            continue
        if not options_done and word.startswith("-") and len(word) > 1:
            if ambiguous:
                continue  # an option, or an unknown option's value: no URL
            if word in _CURL_VALUE_WORDS:
                skip = True
            elif word == "--globoff":
                globoff = True
            elif word == "--no-globoff":
                globoff = False
            elif not word.startswith("--") and set(word[1:]) <= _CURL_FLAG_LETTERS:
                globoff = globoff or "g" in word
            elif (not word.startswith("--") and word[-1] in _CURL_VALUE_LETTERS
                  and set(word[1:-1]) <= _CURL_FLAG_LETTERS):
                # `-sSo`, `-sd`: flag letters, then one that takes the next word
                globoff = globoff or "g" in word[1:-1]
                skip = True
            elif word not in _CURL_FLAG_WORDS:
                ambiguous = True  # may take the next word; stop skipping
            continue
        if _CURL_GLOB_WORD.search(word):
            if _LITERAL_AUTHORITY_URL.match(word):
                literal.append(word)
            else:
                found = True
    # globoff counts only when every option was read: past an unknown option
    # (`--next`, which resets options, or one hiding a later `--no-globoff`)
    # globbing may be back on.
    if globoff and not ambiguous:
        return False, []
    return found, literal


_GLOB_EXPANSION_CAP = 512
_GLOB_RANGE = re.compile(r"(\d+)-(\d+)(?::(\d+))?|([A-Za-z])-([A-Za-z])(?::(\d+))?")


def _upload_targets(words: list, url_words: list) -> tuple:
    """The URLs a curl `-T`/`--upload-file` call PUTs to, and whether unread.

    curl appends the file's base name to a path ending in `/` (`-T merge
    .../pulls/1/` is `PUT .../pulls/1/merge`); here every URL's path gets
    it, which can only add labels. A value with `$`, a backtick or an
    unexpandable glob is unread.
    """
    values = []
    for i, word in enumerate(words):
        after = words[i + 1] if i + 1 < len(words) else ""
        if word in ("-T", "--upload-file"):
            values.append(after)
        elif word.startswith("--upload-file="):
            values.append(word.partition("=")[2])
        elif word.startswith("-") and not word.startswith("--"):
            for k, letter in enumerate(word[1:], start=1):
                if letter == "T":
                    values.append(word[k + 1:] or after)
                    break
                if letter not in _CURL_FLAG_LETTERS:
                    break
    targets = []
    for value in values:
        if "$" in value or "`" in value:
            return [], True
        names = _curl_glob_expansions(value) if _CURL_GLOB_WORD.search(value) else [value]
        if names is None or len(names) * max(len(url_words), 1) > _GLOB_EXPANSION_CAP:
            return [], True
        for name in names:
            # curl cuts the name at its last `/` or backslash, on any OS.
            base = re.split(r"[/\\]", name.rstrip("/"))[-1]
            for url in url_words:
                # Every URL's normalized path gets the name, not only one
                # ending in `/`: curl appends after `/.`, `/x/..` and `/#f`
                # too, and an extra candidate only adds a label.
                targets.append(_url_path(url).rstrip("/") + "/" + base)
    return targets, False


def _glob_set(word: str, start: int):
    """The members of the curl set opened just before `start`, and the index
    after its `}`; (None, start) if it is nested or never closed. A
    backslash makes the next character literal, a comma among them."""
    members = []
    current = []
    i = start
    while i < len(word):
        c = word[i]
        if c == chr(92) and i + 1 < len(word):
            current.append(word[i + 1])
            i += 2
            continue
        if c == "}":
            members.append("".join(current))
            return members, i + 1
        if c in "{[]":
            return None, start
        if c == ",":
            members.append("".join(current))
            current = []
        else:
            current.append(c)
        i += 1
    return None, start


def _glob_alternatives(opener: str, body: str):
    """The alternatives of one curl range body, or None if unread."""
    m = _GLOB_RANGE.fullmatch(body)
    if not m:
        return None
    if m.group(1) is not None:
        lo, hi, step = int(m.group(1)), int(m.group(2)), int(m.group(3) or 1)
        if step < 1 or hi < lo or (hi - lo) // step >= _GLOB_EXPANSION_CAP:
            return None
        width = len(m.group(1))
        return [str(n).zfill(width) for n in range(lo, hi + 1, step)]
    lo, hi, step = ord(m.group(4)), ord(m.group(5)), int(m.group(6) or 1)
    if step < 1 or hi < lo:
        return None
    return [chr(n) for n in range(lo, hi + 1, step)]


def _curl_glob_expansions(word: str):
    """The URLs curl makes from a glob word, or None past the cap or unread.

    As curl 8.5.0 reads them: `{a,b}` sets, `[x-y:step]` ranges, no nesting;
    a backslash escapes any character in a set (`{m\\erge}` is `merge`) and
    only `{[}]` outside one; an IPv6 bracket is literal. Anything else is
    None, so the caller treats the call as unresolved.
    """
    backslash = chr(92)
    parts = []
    literal = []
    i = 0
    while i < len(word):
        c = word[i]
        if c == backslash:
            if i + 1 < len(word) and word[i + 1] in "{[}]":
                literal.append(word[i + 1])
                i += 2
            else:
                literal.append(c)
                i += 1
            continue
        if c in "}]":
            return None
        if c not in "{[":
            literal.append(c)
            i += 1
            continue
        if c == "[":
            m = _IPV6_BRACKET.match(word, i)
            if m:
                literal.append(m.group(0))
                i = m.end()
                continue
            j = word.find("]", i + 1)
            body = word[i + 1:j] if j >= 0 else ""
            if j < 0 or any(ch in body for ch in "{}["):
                return None
            alts = _glob_alternatives(c, body)
            if alts is None:
                return None
            i = j + 1
        else:
            alts, i = _glob_set(word, i + 1)
            if alts is None:
                return None
        parts.append(["".join(literal)])
        parts.append(alts)
        literal = []
    parts.append(["".join(literal)])
    total = 1
    for alts in parts:
        total *= len(alts)
        if total > _GLOB_EXPANSION_CAP:
            return None
    out = [""]
    for alts in parts:
        out = [o + a for o in out for a in alts]
    return out
_PLAIN_PARAMETER = re.compile(r"\$(?:[A-Za-z_]\w*|\{[A-Za-z_]\w*\})")


def _uncertain_target(tokens: list, family: str) -> tuple[bool, set]:
    """Whether any word of the call could supply a request target unseen.

    Returns that flag and the literal hosts of the URL words; the rules are
    in the comment above HTTP_CLIENT_NAMES.
    """
    uncertain = False
    hosts = set()
    seen_url = False
    skip = False
    options_done = False
    ambiguous = False
    for word in tokens:
        if _SHELL_OPERATOR.match(word):
            # A redirect's target word (`>-H`) is no argument at all, and an
            # operator is never an option's value (`-H >/dev/null -H "$U"`
            # gives curl `-H -H "$U"`), so the hook's view of argv would
            # shift: skip no value word from here on.
            ambiguous = True
            skip = False
        if skip:
            skip = False
            if not ("$(" in word or "`" in word):
                continue
        if word == "--" and not options_done:
            options_done = True  # every later word is a URL, `--header=...` too
            continue
        if family == "curl" and not options_done and not ambiguous:
            if word in _CURL_VALUE_WORDS:
                skip = True  # curl reads the next word as this option's value
                continue
            if word.startswith("-") and not (
                    word in _CURL_FLAG_WORDS
                    or (not word.startswith("--") and set(word[1:]) <= _CURL_FLAG_LETTERS)):
                ambiguous = True  # may take the next word; stop skipping
        if options_done:
            if "$" in word or "`" in word:
                uncertain = True
            if _URL_WORD.search(word):
                m = _LITERAL_HOST.search(word)
                if m:
                    hosts.add(m.group(1).lower())
                else:
                    uncertain = True
            continue
        if _SHELL_OPERATOR.match(word):
            if re.search(r"[<>]\(", word):
                uncertain = True  # a process substitution: `-i <(...)`
            continue
        expanded = "$" in word or "`" in word
        if word.startswith("-") and len(word) > 1:
            if _OPAQUE_OPTION.search(word) or (
                    family != "curl" and _INPUT_OPTION.search(word)):
                uncertain = True
            m = _SAFE_VALUE_WORD.match(word)
            if expanded and not (m and m.group(1) in _SAFE_VALUE_OPTIONS):
                uncertain = True  # `--url=$X`, `-o$F`, or an unlisted option
            continue
        if _URL_WORD.search(word):
            m = _LITERAL_HOST.search(word)
            if m:
                hosts.add(m.group(1).lower())
                seen_url = True
            if expanded or not m:
                uncertain = True
            continue
        if family == "httpie" and seen_url and _HTTPIE_ITEM.match(word):
            continue
        if expanded:
            uncertain = True
    return uncertain, hosts


def http_client_merge_labels(raw_seg: str, masked_seg: str, inert_seg: str) -> set:
    """The merge labels of an HTTP client call in this segment, or an empty set.

    The client's command position is found in either masked view (the same
    two passes the gh patterns use), and the words after it are read from
    `raw_seg`, the segment before payload masking, since that blanks the word
    after curl's `-d` and `-s`. All three are slices of length-preserving
    transforms, so one offset indexes each. Only the EARLIEST anchor is read:
    the words after any later one are a subset of its words, so reading one
    tail keeps this linear in the segment's length.
    """
    matches = [m for seg, anchor in zip((masked_seg, inert_seg), HTTP_CLIENT_ANCHORS)
               for m in anchor.finditer(seg)]
    if not matches:
        return set()
    first = min(matches, key=lambda m: m.end())
    prog = re.search(r"[^\s/]*$", first.group(0)).group(0).lower()
    family = _HTTP_CLIENT_FAMILY.get(prog, "")
    if len({m.end() for m in matches}) > 1:
        family = ""  # two clients in one segment (`wget ... & curl ...`)
    tail = raw_seg[first.end():]
    parsed, words = _shell_words(tail)
    unsplit = not parsed and bool(tail.strip())  # `command -v curl` has no tail
    raw_parsed = parsed or tail.split()
    raw_words = [w for w in words if w]
    parsed = [_decode_http_word(w) for w in raw_parsed]
    words = [_decode_http_word(w) for w in raw_words]
    if family in ("curl", ""):
        parsed = [_curl_long_option(w) for w in parsed]
        raw_parsed = [_curl_long_option(w) for w in raw_parsed]
    # curl URL globs. A glob in a word that is not a literal-host URL
    # (`[a-a]pi.github.com/...`, `{h}ttps://...`) makes the call unresolved;
    # one in the path of a literal host (`https://ghe.example/.../mer{g}e`)
    # is expanded, and each URL it makes is matched like any other word.
    glob_unread, glob_literal = (
        _curl_glob_word(parsed) if family in ("curl", "") else (False, []))
    if family in ("curl", ""):
        # The raw words' globs too, so an encoded `%3F` stays in the path.
        glob_literal = glob_literal + _curl_glob_word(raw_parsed)[1]
    expanded_count = 0
    for word in glob_literal:
        expansions = _curl_glob_expansions(word)
        expanded_count += len(expansions or ())
        if expansions is None or expanded_count > _GLOB_EXPANSION_CAP:
            glob_unread = True  # too many URLs to read in bounded time
            break
        raw_words.extend(expansions)
        words.extend(_decode_http_word(w) for w in expansions)
    # Each path is read decoded-then-split (`merg%65`) and split-then-decoded,
    # as curl resolves `..` on the raw path (`pulls/1/%3F/../merge`).
    candidates = words + raw_words
    upload_unread = False
    if family in ("curl", ""):
        uploads, upload_unread = _upload_targets(
            parsed, [w for w in candidates if _URL_WORD.search(w)])
        candidates = candidates + uploads
    labels = set()
    for word in candidates:
        for path in (_url_path(_decode_http_word(word)),
                     _decode_http_word(_url_path(word))):
            if _HTTP_PR_MERGE.search(path):
                labels.add("HTTP client PR merge")
            if _HTTP_BRANCH_MERGE.search(path):
                labels.add("HTTP client repository merge")
            if _HTTP_MR_MERGE.search(path):
                labels.add("HTTP client MR merge")
    # GraphQL: the body may be split over several words (curl joins repeated
    # `--json` values with nothing between them), so the mutation names are
    # read across the words joined, and again with the option words dropped
    # and each `--name=` prefix cut, so `--json 'mutation{merge' --json
    # 'PullRequest(...)'` reads as one name.
    joined = "\n".join(words)

    def option_values(items):
        return "".join(
            w.partition("=")[2] if w.startswith("--")
            else ("" if w.startswith("-") else w)
            for w in items)

    values = option_values(parsed + words)
    # The raw words are joined BEFORE decoding too: an escape split across
    # two `--json` words (`merge\u00` + `50ullRequest`) is one to the server.
    raw_texts = [_decode_http_word("".join(raw_words)),
                 _decode_http_word(option_values(raw_parsed + raw_words))]
    if re.search("graphql", joined + "".join(raw_texts), re.IGNORECASE):
        for text in [joined.replace("\n", ""), values] + raw_texts:
            if _HTTP_GRAPHQL_PR_MERGE.search(text):
                labels.add("HTTP client GraphQL PR merge")
            if _HTTP_GRAPHQL_BRANCH_MERGE.search(text):
                labels.add("HTTP client GraphQL branch merge")
    # Whether the request is readable at all.
    uncertain, hosts = _uncertain_target(parsed, family)
    if upload_unread:
        uncertain = True  # `-T "$F"`: the path curl PUTs to is not in the text
    if glob_unread:
        # A curl URL glob that is not a literal-host URL, or one too large
        # or malformed to expand: `[a-a]pi.github.com/...` and `{h}ttps://...`
        # are URLs to curl, and `graph{q}l` hides the GraphQL endpoint from
        # the name scan above. The value of a known value option
        # (`-d '{"query":...}'`, `-H`) is not a URL, so curl never globs it.
        uncertain = True
    if unsplit:
        # The full text does not parse (a comment holding `'`, or a call
        # inside a quoted operand), so no reading is known to be bash's.
        uncertain = True
    if _run_by_stdin_args(raw_seg[:first.end() - len(prog)]):
        uncertain = True  # xargs or parallel adds words from stdin
    if _unquoted_substitution(tail):
        uncertain = True  # word splitting can add a URL anywhere
    if "$(" in tail or "`" in tail:
        # A command substitution is a whole command that bash runs first,
        # even inside a quoted option value: `--data="$(curl -X PUT ...)"`.
        uncertain = True
    if any(not _PLAIN_PARAMETER.match(tail, m.start()) for m in re.finditer(r"\$", tail)):
        # Only `$NAME` and `${NAME}` stay one word with no side effect.
        # `"$@"` and `"${A[@]}"` expand to several words (a second URL,
        # `-X PUT`), and `"${V@P}"` runs the command substitutions in V.
        uncertain = True
    if "$" in tail and ("graphql" in tail.lower()
                        or re.search("graphql", joined, re.IGNORECASE)):
        # A GraphQL body in a variable hides its mutation. The decoded words
        # are read too, so `graphq%6c` counts.
        uncertain = True
    if re.search(r"--url(?:=|\s+)['\"]?@", tail):
        uncertain = True  # curl `--url @file` reads URLs from a file
    if _unquoted_expansion(tail, braces_only=True):
        uncertain = True  # bash expands `mer{g..g}e` before any client runs
    opaque = (
        unsplit or uncertain
        or "$" in tail or "`" in tail
        or _unquoted_expansion(tail)
        or any(_OPAQUE_OPTION.search(w) for w in parsed)
        or any(_URL_WORD.search(w) and re.search(r"[{}\[\]]", w) for w in parsed)
    )
    url_words = [w for w in parsed if _URL_WORD.search(w)]
    if (not url_words and any(_WRITE_WORD.search(w) for w in parsed)
            and not _LOOPBACK_WRITE.fullmatch(raw_seg)):
        opaque = True  # a write whose URL comes from somewhere else
    if opaque:
        # "github" anywhere outside a web-only host's name: in the raw text,
        # and in the shell words, where quotes no longer split it (`git''hub`).
        text = _GITHUB_WEB_HOST_TEXT.sub("", tail + "\n" + "\n".join(words))
        names_github = "github" in text.lower()
        literal_elsewhere = bool(hosts) and not any(
            "github" in h and h not in _GITHUB_WEB_HOSTS for h in hosts)
        if names_github or uncertain or not literal_elsewhere:
            labels.add(HTTP_UNRESOLVED_LABEL)
    return labels


BRANCH_MERGE_TEXT = (
    "A branch merge (`repos/<owner>/<name>/merges`, or GraphQL `mergeBranch`) has no "
    "pull request, so no PR, CI check or review gate covers it, and no grant (`mwc`, "
    "`mwr`, a named PR, or a standing grant) extends to it: the `mwc` steps below do "
    "not apply. Open a PR for the branch and merge that instead."
)

NWO = r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+"
# `-R x/y`, `-Rx/y`, `-R=x/y`, `--repo x/y`, `--repo=x/y`. Anchored so a longer
# flag ending in `-R` is not read as one.
REPO_FLAG = re.compile(rf"(?:^|[\s;&|`()])(?:-R|--repo)\s*=?\s*({NWO})(?:\b|$)")
# `gh api .../repos/<owner>/<name>/pulls/N/merge`, with or without a leading
# slash. The trailing `/` is required so the two path components cannot run
# past the repo name.
REPO_API_PATH = re.compile(rf"""(?:^|[\s/'"])repos/({NWO})/""")

# Mutation measurements over the 243-case suite, taken 2026-08-09. Reverting a
# clause and counting the cases that then fail is the only thing that tells a
# load-bearing clause from a decorative one, so the numbers live here rather
# than in a commit message that nobody re-reads.
#
#   merge-type subset check ................................  8 cases
#   target ambiguity (`len(targets) != 1`) .................  2
#   allowlist membership ................................... 17
#   payload-masked target subject (mutated at the call site)  3
#   `-R` token anchor ......................................  1
#   the standing-grant call site ........................... 10
#
# Three clauses fail ZERO and are KEPT, per shared/principles/fail-fast.md:
# for a guard, a redundant path costs a few characters while removing one on
# suite evidence alone fails OPEN when the suite is the incomplete thing. Each
# is a reviewable simplification rather than a bug fix.
#
#   - REPO_API_PATH's trailing `/`. `/` is outside NWO's charset, so neither
#     component can over-consume with or without it.
#   - `matched_merge_labels`'s permissive pass. NOT inert: it adds a label the
#     narrow pass misses on 29 of the suite's 233 commands. In none of those 29
#     does the extra label change the outcome, because each is denied on other
#     grounds anyway -- so it is additive but not yet decisive.
#   - `standing_grant_target`'s `not labels` guard, unreachable from the one
#     call site (which only calls after a hit, so a label always re-derives).
#     It matters if anything ever calls this without pre-matching, since an
#     empty set is a subset of every set and would ALLOW.
#
# Those last two cover each other: mutating BOTH together still fails zero.
# A case separating them would need the narrow pass to see only granted labels
# while the permissive pass adds an excluded one, and GH_PROG plus `[^\n]*`
# means any segment opening with a command-position `gh` matches every gh
# pattern narrowly -- so it may not be constructible at all.


def matched_merge_labels(masked_seg: str, inert_seg: str) -> set:
    """EVERY merge interpretation these segments match, not just the first.

    `offending` stops at its first hit, which is all a BLOCK decision needs --
    one match is enough to refuse. An ALLOW decision needs the whole set,
    because the patterns are unanchored `[^\\n]*` scans over the segment and a
    single command line can satisfy several of them at once.
    """
    labels = set()
    for seg, patterns in ((masked_seg, MERGE_PATTERNS), (inert_seg, PERMISSIVE_MERGE_PATTERNS)):
        for pattern, label in patterns:
            if re.search(pattern, seg):
                labels.add(label)
    return labels


def standing_grant_target(masked_seg: str, inert_seg: str) -> bool:
    """True when this segment's merge provably lands in a granted repository.

    TWO ambiguity tests, and they are the same test on two axes: WHAT kind of
    merge this is, and WHICH repository it lands in. Either one coming back
    undetermined denies, per shared/principles/fail-fast.md -- a guard's
    discharge fires on positive evidence, and "I could not tell" is not
    evidence.

    **Merge type.** Every interpretation the segment matches must be a granted
    one. Reading the FIRST matched label instead is a bypass, because
    `_merge_patterns` tries the `pulls/N/merge` forms before the
    `repos/<o>/<n>/merges` ones and both scan the whole segment unanchored: a
    real BRANCH merge carrying a forged `pulls/1/merge` substring in an
    unmasked flag (`-H "X-Note: .../pulls/1/merge"` -- `-H` is not in
    `mask_payloads`'s list) is labelled `gh api PR merge`, and the two forged
    and real `repos/<o>/<n>/` paths then name the SAME granted repo, so the
    target test sees one target and grants a direct push to the default
    branch with no PR, review or required check. Reported and reproduced on
    ai-config#1353.

    That is precisely the reasoning the target test below already rejects,
    one axis over: the first match is not the determination.

    **Target.** Read from the COMMAND TEXT only -- an `-R`/`--repo` flag or a
    REST `repos/<owner>/<name>/` path -- never from the current working
    directory. A cwd fallback would fail OPEN on the commonest shape there is:
    `offending` splits on `&&`, so `cd ../other-repo && gh pr merge 1` reaches
    this function as a bare `gh pr merge 1` while the hook's own cwd is still
    the ai-config checkout, and the merge would be allowed into a repo nobody
    granted anything for. `hooks/require-gh-repo-flag.py` already refuses a
    `gh pr merge` with no -R, so requiring an explicit target costs nothing.

    Zero targets denies, and so do two different ones -- reading the first
    would let `gh api -X PUT repos/other/repo/pulls/1/merge -R
    morrison-lab/ai-config` through on the strength of a repo it does not
    touch.

    Targets come from the PAYLOAD-MASKED segment, so that an `-R` flag or a
    `repos/.../` path forged inside a `--body` or a trailing `#` comment
    cannot supply one.
    """
    target = granted_merge_target(masked_seg, inert_seg)
    return target is not None and target in STANDING_MERGE_GRANT_REPOS


def granted_merge_target(masked_seg: str, inert_seg: str) -> str | None:
    """The one repository this segment's PR merge lands in, or None.

    The shared half of both standing grants: the merge-type and target
    ambiguity tests `standing_grant_target` documents. None means "not a
    determination", and every caller denies on it.

    Known gap (ai-config#5959): this reads the command text, not gh's own
    argument parsing, so a decoy `repos/O/R/pulls/N/merge` in a field or a
    repeated `--repo` can name another target than gh merges. The mwr grant
    no longer reads this route (round 12), nor do the named and infra grants,
    which read `fixed_form_merge` instead; the standing grant still does.
    """
    labels = matched_merge_labels(masked_seg, inert_seg)
    if not labels or not labels <= STANDING_GRANT_LABELS:
        return None
    targets = {m.group(1).lower() for m in REPO_FLAG.finditer(masked_seg)}
    targets |= {m.group(1).lower() for m in REPO_API_PATH.finditer(masked_seg)}
    if len(targets) != 1:
        return None
    return next(iter(targets))


# --- Standing infra-PR merge grant ---------------------------------------
#
# The user granted a second STANDING merge permission: "a standing infra-PR
# mwc grant", for PRs in any Morrison-Lab repository whose changes are all
# tooling or agent configuration. Unlike the per-repository grant above, this
# one is decided by WHAT the PR changes, so the guard has to read the PR's
# file list from GitHub. Everything below fails closed: an unreadable PR
# number, a failed or timed-out fetch, an empty or truncated file list, or
# any one path outside INFRA_PATH_PATTERNS denies.
#
# Like STANDING_MERGE_GRANT_REPOS, the owner set and the path list are NOT
# env-configurable: widening either is a code change, reviewed as one.
INFRA_GRANT_OWNERS = frozenset({"morrison-lab"})

# Matched with fullmatch against every changed path, and against a renamed
# file's previous path too, so moving a content file under `.github/` is not
# infra. The groups are:
#   - tooling: CI workflows, reusable actions and their scripts, dependabot,
#     and lint, spell and link-check configuration;
#   - agent configuration: CLAUDE.md, AGENTS.md and GEMINI.md at any depth,
#     `.claude/`, and Copilot's instructions (both under `.github/`).
#   - checkers: `tools/check_*` and `tools/check-*` scripts, `tools/tests/`,
#     and the `tools/<name>_known.txt` ratchet files checkers read
#     (ai-config#6158).
#     Also `tools/test_check_*.py`, a checker's test beside it, and
#     `tools/run_local_checks.py`, which starts the checks that CI runs.
#     A blanket `tools/` is absent: lds keeps figure and data generators there,
#     which change what readers see (ai-config#5102).
#   - preview and CI helpers under `tools/`, by name: each one's job is what
#     a PR preview or a CI run does, not what the published site shows
#     (Ezra, 2026-11-11, of lds#2319: "the infra grant should cover this";
#     ai-config#5293). `skip-pdf-in-previews` drops the PDF format from PR
#     previews, and `rerun_timed_out` re-runs CI jobs killed by the time
#     limit. Like a workflow file, a broken edit to one could still reach the
#     publish build (skip-pdf runs as a pre-render step there too), which is
#     why the fully-clean review gate still binds. Build steps that shape the published site (`build_math_macros`,
#     `provision-python`, `set-mtimes-from-git`) stay
#     out, like the figure and content generators: add a helper here by name
#     only after checking that the published site cannot change with it.
#   - a Quarto project's root `filters/*.lua` (ai-config#6309), unlike the
#     build steps above: Ezra granted it by name for lds#3517.
#   - the root `latex-macros` submodule pin, the lab's shared macros
#     (ai-config#6315): every PR in the macros repo is infra already.
#   - dependency lockfiles and toolchain pins (ai-config#6642).
#   - Quarto extensions: `_extensions/` at any depth, and
#     `tools/install-extensions.py`, which fetches the ones not vendored
#     (Ezra, 2026-12-10: "quarto extensions count as infra").
# A top-level `scripts/` is deliberately absent: in a content repository it
# can hold analysis code, not tooling.
INFRA_PATH_PATTERNS = tuple(re.compile(p) for p in (
    r"\.github/.+",
    # AI instruction files and .gitignore files, at any depth (Ezra,
    # 2026-11-29: "edits to .gitignore files and ai files like claude.md
    # count as infra"; ai-config#6227, pds#532).
    r"(?:.+/)?\.claude/.+",
    r"(?:.+/)?(?:CLAUDE|AGENTS|GEMINI)\.md",
    r"(?:.+/)?\.gitignore",
    # A changelog fragment in the root `news.d/` (Ezra, 2026-12-16: "yes, news
    # fragments are infra"; bcs's CLAUDE.md lists them as tracking). Flat
    # files only; the collated NEWS.md stays content.
    r"news\.d/[^/]+\.md",
    r"(?:.+/)?\.cursorrules",
    r"(?:.+/)?\.cursor/rules/.+",
    # A repo's own authoring or contributing instructions, at the root only
    # (lds AUTHORING.md: lds#3246, lds#3279). A chapter named AUTHORING.md
    # deeper in the tree is content, so the pattern is not path-prefixed.
    r"(?:AUTHORING|CONTRIBUTING)\.md",
    r"\.lintr(?:\.R)?",
    r"lychee\.toml",
    r"_typos\.toml",
    r"inst/WORDLIST",
    r"tools/check[_-][\w.-]+",
    r"tools/tests/.+",
    # Ezra, 2026-12-30, tapping "Merge from now on, unasked" on a card that
    # named these two (ai-config#7714, ai-config#6817).
    r"tools/run_local_checks\.py",
    r"tools/test_check_[\w.-]+\.py",
    # A checker's ratchet file (lds tools/calendar_refs_known.txt), which only
    # that checker reads (ai-config#6158, lds#3251).
    r"tools/[a-z0-9_]+_known\.txt",
    # The derivation checker's inputs (ai-config#6380, lds#3579, lds#3580):
    # a `<subfile>.derivations.yml` sidecar lists which displays the checker
    # reads and never renders, so a reader never sees it. Its data files and
    # simulator, and the Lean 4 pilot under `tools/lean/` (nothing in the
    # render runs it), change no published page either. The `.qmd` beside a
    # sidecar stays content, and so does a lookalike such as
    # `tools/derivations-figure.py`.
    r"(?:.+/)?[^/]+\.derivations\.ya?ml",
    r"tools/derivations/.+",
    r"tools/simulate_derivations\.py",
    r"tools/lean/.+",
    r"tools/skip(?:-pdf-in-previews|_pdf_in_previews)\.py",
    r"tools/rerun(?:-timed-out|_timed_out)\.py",
    # A Quarto project's own Lua filters, at the root (Ezra, 2026-12-01, of
    # lds#3517: "yes"; ai-config#6309). The filter lists in `_quarto*.yml` that
    # name them count through `quarto_filters_applies`.
    r"filters/[\w.-]+\.lua",
    # And a Lua filter at the root itself, such as mcs's `cross-page-refs.lua`
    # (Ezra, 2026-12-10, of mcs#298: "mcs 298 counts as infra, right?";
    # ai-config#6642). Only the root: a `.lua` deeper in the tree may be
    # content, such as example code a page shows.
    r"[\w.-]+\.lua",
    # The lab's shared-macros submodule pin, at the root (Ezra, 2026-12-01:
    # "count a macros pin bump as infra"; ai-config#6315). GitHub lists a submodule
    # bump as one file named by the submodule's path. `.gitmodules` is not
    # here, so adding, moving or removing the submodule still denies.
    r"latex-macros",
    # Dependency lockfiles and toolchain pins, at any depth (Ezra, 2026-12-10:
    # "bumping submodules and other dependencies counts as infra";
    # ai-config#6642). Each file only records which version of a dependency
    # the build uses. Any other submodule's pointer counts through
    # `submodule_bump_applies`, which reads the diff, since a submodule path
    # is a name only its repository knows. A manifest that declares a
    # dependency (`DESCRIPTION`, `package.json`, `requirements.txt`) is not
    # listed: it can add a new dependency, not only bump one.
    r"(?:.+/)?(?:renv|uv|poetry|Pipfile|Cargo|Gemfile|composer|flake|yarn)\.lock",
    r"(?:.+/)?(?:package-lock\.json|pnpm-lock\.yaml|go\.sum|lake-manifest\.json|lean-toolchain)",
    r"renv/activate\.R",
    # Quarto extensions, vendored at any depth, and the pre-render step that
    # fetches the unvendored ones (Ezra, 2026-12-10: "quarto extensions count
    # as infra"). An extension does shape the published site, like the build
    # steps kept out above; Ezra's rule counts it anyway, and the fully-clean
    # review gate still binds.
    r"(?:.+/)?_extensions/.+",
    r"tools/install-extensions\.py",
    # Bibliography files and the references page, at any depth (Ezra,
    # 2026-12-17: "citations and references are infra; only prose, code, and
    # math are content"; ai-config#6916). A `.bib` entry is what a citation
    # key resolves to, and `references.qmd` only prints the list.
    r"(?:.+/)?[^/]+\.bib",
    r"(?:.+/)?references\.qmd",
))

# Setting this only ever DENIES (the infra grant stops firing), so unlike an
# allowlist it cannot widen the guard. The subprocess test suite sets it so
# no case depends on a live PR's files; the grant's own logic is tested
# in-process with the fetch stubbed.
INFRA_GRANT_DISABLE_ENV = "NO_UNAUTHORIZED_MERGE_DISABLE_INFRA_GRANT"
# ONE budget shared by both GitHub calls, and well under the `timeout`
# hooks.json gives this hook (20s; this budget plus PURE_MOVE_FETCH_BUDGET_S is
# 14s). A hook killed by its timeout does not deny, so a
# fetch allowed to outlast it would turn a slow network into an allowed merge;
# running out of budget here returns None, which denies.
INFRA_FETCH_BUDGET_S = 6.0
# The checks in infra_grant_applies run one after another, so their budgets
# add up to more than those 20 s. Every fetch any of them makes also stops
# here, which leaves 4 s for reading the answers (review of ai-config#6630).
INFRA_GRANT_TOTAL_S = 16.0
_grant_stop = float("inf")


def _fetch_deadline(budget: float) -> float:
    """When a check with `budget` seconds must stop fetching."""
    return min(time.monotonic() + budget, _grant_stop)


# GitHub's "list pull request files" endpoint returns at most 3000 files, so
# a list that long may be truncated and cannot prove every file is infra.
GITHUB_PR_FILES_CAP = 3000
INFRA_FETCH_USER_AGENT = "ai-config-infra-grant"

# Flags of `gh pr merge` (and gh's global `-R`) that take a value, so a bare
# number right after one is that value, not the PR number.
_GH_PR_MERGE_VALUE_FLAGS = frozenset({
    "-R", "--repo", "-t", "--subject", "-b", "--body", "-F", "--body-file",
    "-A", "--author-email", "--match-head-commit",
})
_PULLS_MERGE_NUMBER = re.compile(r"(?:^|[\s/'\"])pulls/(\d+)/merge\b")


def is_infra_path(path: str) -> bool:
    return any(p.fullmatch(path) for p in INFRA_PATH_PATTERNS)


# GitLab CI files, at the root only (Ezra, 2026-12-31, tapping "Both, from now
# on" on a card that said "in every repository except mlg"; ai-config#7006).
# mlg's `.gitlab-ci.yml` publishes a private site that holds answer keys. The
# answer depends on the repository, so these are not in INFRA_PATH_PATTERNS,
# which `merge-infra-pr` reads with no repository. The grants that read a diff
# do not know them, so a PR that mixes one of these files with, say, a pure
# move still denies.
GITLAB_CI_PATH = re.compile(r"\.gitlab-ci\.yml|\.gitlab/ci/.+")
GITLAB_CI_CONTENT_REPOS = frozenset({"morrison-lab/mlg"})
# GitHub's API also answers `./mlg`, `%6dlg` and `mlg/`, which the exception
# would not recognize, so only a plainly spelled name can pass.
PLAIN_REPO = re.compile(r"[a-z0-9-]+/[a-z0-9_.-]*[a-z0-9_-](?<!\.git)")


def is_infra_path_in(target: str, path: str) -> bool:
    """Whether `path` is infra in the repository `target` ("owner/name")."""
    if GITLAB_CI_PATH.fullmatch(path):
        target = target.lower()
        return PLAIN_REPO.fullmatch(target) is not None and target not in GITLAB_CI_CONTENT_REPOS
    return is_infra_path(path)


# Every PR that changes a page of the psw book needs Ezra's word, even where
# its edits would count as infra in another repo. Ezra chose that for links on
# 2027-01-01, tapping "Yes, psw needs my word" on "Should psw chapter pull
# requests that only add links need your word?" (ai-config#7979), and his psw
# project's instructions say it of all book content. The rule reads the paths
# and no diff, so no odd diff shape can pass it. Matched on the name alone,
# since GitHub also answers a repo's old owner.
BOOK_NEEDS_WORD_REPOS = frozenset({"psw"})
_BOOK_PAGE = re.compile(r"chapters/.+|.+\.qmd")


def book_needs_word(target: str, paths) -> bool:
    """True when `paths` hold a page of a book that Ezra merges himself. A
    page that is infra by its path, such as `references.qmd`, is not one."""
    name = target.split("/", 1)[-1].lower()
    # A spelling GitHub may read as another name (`%70sw`, `psw/`) fails closed.
    if PLAIN_REPO.fullmatch(target.lower()) and name not in BOOK_NEEDS_WORD_REPOS:
        return False
    return any(_BOOK_PAGE.fullmatch(p) and not is_infra_path_in(target, p) for p in paths)


_PR_WORD = re.compile(r"\bpr\s+")
_MERGE_TOKEN = re.compile(r"(?<!\S)merge\b")


def pr_merge_tail(inert_seg: str) -> str | None:
    """Text after the `merge` token of the first `pr ... merge`, or None.

    Equivalent to one lazy `pr`, tokens, `merge`, rest-of-line `re.search`
    over the whole segment, which was O(n^2) twice over.
    It retried every `pr` word (18.6s at 100k chars of `pr `),
    and tried `(.*)$` at every `merge` token
    (4.3s at 100k, 13.7s at 200k chars of `merge ` before a newline;
    ai-config#3989).
    Both are avoided by deciding the answer from positions
    instead of backtracking:

    - Only the FIRST `pr` word is tried. A later one can match only if the
      first does, because its candidate `merge` tokens are a subset.
    - `(.*)$` (no DOTALL) succeeds at a `merge` only when no newline follows
      it except possibly as the string's final character. So the answer is
      the first `merge` token after the last such newline.
    """
    head = _PR_WORD.search(inert_seg)
    if head is None:
        return None
    body_end = len(inert_seg) - 1 if inert_seg.endswith("\n") else len(inert_seg)
    start = max(head.end(), inert_seg.rfind("\n", 0, body_end) + 1)
    m = _MERGE_TOKEN.search(inert_seg, start)
    if m is None:
        return None
    newline = inert_seg.find("\n", m.end())
    return inert_seg[m.end():newline if newline != -1 else len(inert_seg)]


def merge_pr_number(inert_seg: str) -> int | None:
    """The one PR number this segment's merge names, or None.

    Read from the QUOTE-MASKED segment. The payload-masked one keeps the text
    of a double-quoted `--body`, so a number forged there (`gh pr merge -R o/r
    --body "see 12"`, merging the current branch's PR) would otherwise be read
    as the PR whose files get checked. A quoted single-token REST path is
    not a payload: `unquote_words` has already removed its quotes, so it is
    read as the real operand it is.

    Only a bare decimal number counts. A PR URL or branch name, or no
    argument at all (the current branch's PR), is not a number and denies.
    A decoy `pulls/N/merge` placed in a field is a known gap of this parser
    on the routes that still read it (ai-config#5959).
    """
    numbers = set(m.group(1) for m in _PULLS_MERGE_NUMBER.finditer(inert_seg))
    tail = pr_merge_tail(inert_seg)
    if tail is not None:
        tokens = tail.split()
        for i, tok in enumerate(tokens):
            if tok.isdigit() and not (i and tokens[i - 1] in _GH_PR_MERGE_VALUE_FLAGS):
                numbers.add(tok)
    if len(numbers) != 1:
        return None
    return int(next(iter(numbers)))


def _fetch_pr_via_rest(target: str, number: int, deadline: float) -> tuple[list[str], str] | None:
    """Fetch changed paths and head commit SHA directly via GitHub REST API.

    Used as fallback when `gh` is not installed on PATH (e.g. in cloud/web sessions)
    or when subprocess invocation fails with OSError.
    """
    if number <= 0:
        return None
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    headers = {
        "User-Agent": INFRA_FETCH_USER_AGENT,
        "Accept": "application/vnd.github+json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None

    info_url = f"https://api.github.com/repos/{target}/pulls/{number}"
    req = urllib.request.Request(info_url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=remaining) as resp:
            info_data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            exc.close()
        except OSError:
            pass
        return None
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None

    if not isinstance(info_data, dict):
        return None

    changed_files = info_data.get("changed_files")
    if not isinstance(changed_files, int) or changed_files <= 0 or changed_files >= GITHUB_PR_FILES_CAP:
        return None

    head = info_data.get("head")
    if not isinstance(head, dict):
        return None
    head_sha = head.get("sha")
    if not isinstance(head_sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40,64}", head_sha):
        return None

    current: list[str] = []
    previous: list[str] = []
    page = 1

    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None

        files_url = f"https://api.github.com/repos/{target}/pulls/{number}/files?per_page=100&page={page}"
        req = urllib.request.Request(files_url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=remaining) as resp:
                page_data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                exc.close()
            except OSError:
                pass
            return None
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            return None

        if not isinstance(page_data, list):
            return None
        if not page_data:
            break

        for item in page_data:
            if not isinstance(item, dict):
                return None
            fn = item.get("filename")
            if not isinstance(fn, str) or not fn:
                return None
            current.append(fn)
            prev = item.get("previous_filename")
            if prev is not None:
                if not isinstance(prev, str) or not prev:
                    return None
                previous.append(prev)

        if len(current) >= GITHUB_PR_FILES_CAP:
            return None
        if len(page_data) < 100 or len(current) >= changed_files:
            break
        page += 1

    if not current or len(current) >= GITHUB_PR_FILES_CAP or len(current) != changed_files:
        return None
    return current + previous, head_sha


def fetch_pr_changed_paths(target: str, number: int) -> tuple[list[str], str] | None:
    """Every changed path and the head commit SHA of PR `number` in `target`.

    Returns (paths, head_sha), or None on any failure, malformed output, or any list
    that cannot be shown complete (a mismatch with changed_files or hitting cap).
    Uses `gh api` when available on PATH; falls back to direct REST via urllib
    when `gh` is not installed or raises OSError (e.g. in cloud sessions).
    """
    if number <= 0:
        return None
    deadline = _fetch_deadline(INFRA_FETCH_BUDGET_S)

    if shutil.which("gh"):
        def gh_api(*args: str) -> tuple[bool, str | None]:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return True, None
            try:
                out = subprocess.run(
                    ["gh", "api", *args], capture_output=True, text=True,
                    timeout=remaining, check=False,
                )
            except OSError:
                return False, None
            except subprocess.SubprocessError:
                return True, None
            return True, (out.stdout if out.returncode == 0 else None)

        gh_runnable, info = gh_api(f"repos/{target}/pulls/{number}", "--jq", r".changed_files, .head.sha")
        if not gh_runnable:
            pass
        elif info is None:
            return None
        else:
            info_lines = info.strip().splitlines()
            if len(info_lines) != 2:
                return None
            count_str, head_sha = info_lines[0].strip(), info_lines[1].strip()
            if not count_str.isdigit() or not re.fullmatch(r"[0-9a-fA-F]{40,64}", head_sha):
                return None
            gh_runnable, listing = gh_api(
                "--paginate", f"repos/{target}/pulls/{number}/files?per_page=100",
                "--jq", r'.[] | "F\t\(.filename)", (.previous_filename // empty | "P\t\(.)")',
            )
            if not gh_runnable:
                pass
            elif listing is None:
                return None
            else:
                current, previous = [], []
                for line in listing.splitlines():
                    kind, _, path = line.partition("\t")
                    if kind == "F" and path:
                        current.append(path)
                    elif kind == "P" and path:
                        previous.append(path)
                    elif line.strip():
                        return None
                if not current or len(current) >= GITHUB_PR_FILES_CAP or len(current) != int(count_str):
                    return None
                return current + previous, head_sha

    return _fetch_pr_via_rest(target, number, deadline)


def infra_grant_applies(target: str | None, number: int | None, pinned_sha: str | None) -> bool:
    """True only when PR `number` in `target` is provably an infra PR and `pinned_sha` matches."""
    global _grant_stop
    _grant_stop = time.monotonic() + INFRA_GRANT_TOTAL_S
    if os.environ.get(INFRA_GRANT_DISABLE_ENV):
        return False
    if not target or number is None or number <= 0 or not pinned_sha:
        return False
    owner, _, name = target.lower().partition("/")
    if owner not in INFRA_GRANT_OWNERS or not name:
        return False
    res = fetch_pr_changed_paths(target.lower(), number)
    if not res:
        return False
    if isinstance(res, tuple):
        paths, head_sha = res
    else:
        paths, head_sha = res, ""
    if not paths or not head_sha:
        return False
    p_sha = pinned_sha.lower()
    h_sha = head_sha.lower()
    if not (p_sha == h_sha or (len(p_sha) >= 7 and h_sha.startswith(p_sha))):
        return False
    if all(is_infra_path_in(target, p) for p in paths):
        return True
    if book_needs_word(target, paths):
        return False
    # The merge pins `pinned_sha`, so a diff read after a newer push describes
    # a head the merge will refuse; the diff read here is the one merged.
    # A crash or a timeout in the hook does not deny, so the pure-move check
    # fails closed on any error inside it.
    try:
        if submodule_bump_applies(target.lower(), number, set(paths)):
            return True
        # Decided here when `.gitmodules` changed, so a PR that read the diff
        # for this check spends no further fetch budget.
        if ".gitmodules" in paths:
            return submodule_removal_applies(target.lower(), number, set(paths))
        if macros_include_applies(target.lower(), number, set(paths), head_sha):
            return True
        if quarto_filters_applies(target.lower(), number, set(paths), head_sha):
            return True
        if gha_copy_applies(target.lower(), number, set(paths), head_sha):
            return True
        if site_script_applies(target.lower(), number, set(paths), head_sha):
            return True
        if docstring_only_applies(target.lower(), number, set(paths), head_sha):
            return True
        if figure_theme_applies(target.lower(), number, set(paths), head_sha):
            return True
        return pure_move_applies(target.lower(), number, set(paths), head_sha)
    except Exception:
        return False


# --- A byte-identical copy of a Morrison-Lab/gha file counts as infra -------
#
# Ezra, 2026-12-15, on the dependency-graph re-sync PRs (mcs#346, lds#4043 and
# four more): "shouldn't these be infra?", then "should we generalize the list
# to all of gha?" and "daytb" on "do it by content rather than by name". A
# notes repo vendors some gha files (the dependency-graph script and its
# builder) because a local pre-render step needs a copy. A PR whose only
# non-infra files are exact copies of the matching file on gha main changes
# nothing gha has not already merged under its own standing grant.
#
# The gha counterpart is the file at the same path on gha main, or, for a
# known vendored file, the path GHA_VENDORED_SOURCES names for its basename.
# Any byte that differs, an unreadable file at either end, a deleted or
# renamed file (its old path reads as unreadable at the head), an empty file,
# or too many files makes the PR content. Every fetch shares one budget under
# the hook's timeout, and a timeout reads as unreadable.
GHA_COPY_REPO = "morrison-lab/gha"
GHA_COPY_REF = "main"
GHA_COPY_MAX_FILES = 6
GHA_COPY_FETCH_BUDGET_S = 6.0
GHA_VENDORED_SOURCES = {
    "dependency-graph.js": "build-dependency-graph/dependency-graph.js",
    "build_dependency_graph.py": "build-dependency-graph/build_dependency_graph.py",
}


def _gha_copy_candidates(path: str) -> list[str]:
    """The gha paths `path` may be a copy of: its vendored source, then itself."""
    out = []
    source = GHA_VENDORED_SOURCES.get(path.rsplit("/", 1)[-1])
    if source:
        out.append(source)
    if path not in out:
        out.append(path)
    return out


def gha_copy_applies(target: str, number: int, paths: set, head_sha: str = "") -> bool:
    """True when every non-infra path is byte-identical to its gha main copy."""
    if target == GHA_COPY_REPO or not head_sha:
        return False
    rest = sorted(p for p in paths if not is_infra_path(p))
    if not rest or len(rest) > GHA_COPY_MAX_FILES:
        return False
    deadline = _fetch_deadline(GHA_COPY_FETCH_BUDGET_S)
    for path in rest:
        head_text = fetch_file_text(target, path, head_sha, deadline)
        if not head_text:
            return False
        if not any(fetch_file_text(GHA_COPY_REPO, src, GHA_COPY_REF, deadline) == head_text
                   for src in _gha_copy_candidates(path)):
            return False
    return True


# --- Loading the shared math macros counts as infra (ai-config#6287) --------
#
# Ezra, 2026-12-01, on mds#948: "this should count as infra". A page that adds
# an include of the lab's shared macros file, the `latex-macros` submodule of
# Morrison-Lab/macros, changes no text a reader sees: the file defines math
# macros, and a page loading it renders the macros its math already uses.

MACROS_INCLUDE_TARGET = "latex-macros/macros.qmd"
MACROS_FETCH_BUDGET_S = 6.0
_MACROS_INCLUDE = re.compile(r"\{\{< include (\S+) >\}\}")


def _names_macros(inc: str, page: str) -> bool:
    """True when include path `inc`, written in file `page`, loads the shared
    macros file, read from `page`'s folder (for a page at the repository root,
    that is the path from the root)."""
    # Repository paths use `/` on every platform, hence posixpath. The names
    # differ from the module's `path` and `target`, which the hook-path check
    # reads as bound to `__file__`.
    return posixpath.normpath(posixpath.join(posixpath.dirname(page), inc)) == MACROS_INCLUDE_TARGET


def _in_place_text_diff(text: str) -> bool:
    """True when diff `text` is non-empty, holds no line break other than
    `\\n`, and changes every file outside the infra paths in place: no rename,
    mode change, new or deleted file, or binary patch."""
    if not text or _OTHER_BREAK.search(text):
        return False
    cur = None
    for line in text.splitlines():
        if line.startswith("diff --git "):
            m = _DIFF_HEADER.fullmatch(line)
            if not m:
                return False
            cur = None if is_infra_path(m.group(1)) and is_infra_path(m.group(2)) else m.group(2)
            if cur is not None and m.group(1) != m.group(2):
                return False
        elif cur is not None and line.startswith(
                ("old mode", "new mode", "new file mode", "deleted file mode",
                 "similarity index", "Binary files ", "GIT binary patch")):
            return False
    return True


def macros_added_only(text: str, head_text) -> bool:
    """True when every non-infra file of diff `text` is a Quarto (`.qmd`)
    page changed in place by added lines alone, each an include of the shared
    macros file or a blank line beside one, with blank lines on both sides of
    each include, outside fenced code and `$$` math in the head file that
    `head_text(path)` reads (None when unreadable). Each include comes before
    any of the page's text: only front matter, blank lines and other added
    lines precede it. A blank line elsewhere, or an include further down,
    could split a paragraph, a list or a table, and so is denied."""
    if not _in_place_text_diff(text):
        return False
    found = False
    for path, (status, hunks) in _file_hunks(text).items():
        if is_infra_path(path):
            continue
        # Only a Quarto page: R Markdown rendered by rmarkdown, or Markdown
        # outside a Quarto project, would show the shortcode as text.
        if status != "changed" or not hunks or not path.endswith(".qmd"):
            return False
        head = head_text(path)
        if head is None:
            return False
        lines = head.split("\n")
        blocked = code_or_math_lines(head)
        if blocked is None:
            return False
        added = set()
        for start, count, old, new in hunks:
            if any(changed for _, changed in old):
                return False
            s = start if count == 0 else start - 1
            if [x for x, _ in new] != lines[s:s + len(new)]:
                return False
            added |= {s + k for k, (_, changed) in enumerate(new) if changed}

        def blank(i):
            return i < 0 or i >= len(lines) or lines[i] == ""

        def include(i):
            # `added` holds only indices inside `lines` (each was checked
            # against the head above), so testing it first keeps `lines[i]`
            # from reading past either end.
            m = _MACROS_INCLUDE.fullmatch(lines[i]) if i in added else None
            return m is not None and _names_macros(m.group(1), path)

        # The page body starts after its front matter. An include must come
        # before any of the body's text, so it cannot split a table, a list
        # or a paragraph, even with blank lines around it (round-2 review).
        body = 0
        if lines and lines[0] == "---":
            ends = [j for j in range(1, len(lines)) if lines[j] in ("---", "...")]
            if not ends:
                return False
            body = ends[0] + 1

        def leads(i):
            return i >= body and all(lines[j] == "" or j in added for j in range(body, i))

        for i in added:
            if lines[i] == "":
                if not (include(i - 1) or include(i + 1)):
                    return False
            elif (not include(i) or i in blocked or not leads(i)
                  or not (blank(i - 1) and blank(i + 1))):
                return False
            else:
                found = True
    return found


def _diff_names_all(text: str, paths: set) -> bool:
    """True when diff `text` has a `diff --git` header for each of `paths`,
    so no changed file escapes the check that reads the diff."""
    seen = set()
    for line in text.splitlines():
        m = _DIFF_HEADER.fullmatch(line) if line.startswith("diff --git ") else None
        if m:
            seen |= {m.group(1), m.group(2)}
    return paths <= seen


def macros_include_applies(target: str, number: int, paths: set, head_sha: str) -> bool:
    """True when PR `number` in `target` changes nothing outside infra paths
    but lines that load the shared macros file (`macros_added_only`)."""
    if not all(is_infra_path(p) or p.endswith(".qmd") for p in paths):
        return False
    deadline = _fetch_deadline(MACROS_FETCH_BUDGET_S)
    text = fetch_pr_text(target, number, "diff", deadline)
    if not text or not _diff_names_all(text, paths):
        return False
    return macros_added_only(text, lambda p: fetch_file_text(target, p, head_sha, deadline))


# --- Submodule pointer bumps count as infra (ai-config#6642) ----------------
#
# Ezra, 2026-12-10: "bumping submodules and other dependencies (like mcs#287
# and mcs#286) counts as infra". GitHub lists a submodule bump as one file
# named by the submodule's path, and only the diff says the file is a
# submodule: git writes its mode, 160000, on the `index` line, and the hunk
# swaps one `Subproject commit` line for another. Adding a submodule (`new
# file mode 160000`) or changing `.gitmodules` has any other shape, so it
# still denies here; removing one is `submodule_removal_applies`, below.

# With INFRA_FETCH_BUDGET_S and PURE_MOVE_FETCH_BUDGET_S, which can run in the
# same call, 18s: under the 20s timeout hooks.json gives this hook.
SUBMODULE_FETCH_BUDGET_S = 4.0
_GITLINK_INDEX = re.compile(r"index [0-9a-f]{7,64}\.\.[0-9a-f]{7,64} 160000")
_SUBPROJECT_LINE = re.compile(r"([-+])Subproject commit ([0-9a-f]{40,64})")


def submodule_bump_paths(text: str) -> set | None:
    """The paths whose section of unified diff `text` only moves a submodule
    pointer from one commit to another, or None when `text` holds anything
    before its first `diff --git` header."""
    sections = []
    for line in text.splitlines():
        if line.startswith("diff --git "):
            sections.append([line])
        elif sections:
            sections[-1].append(line)
        elif line.strip():
            return None
    bumps = set()
    for section in sections:
        while section and not section[-1].strip():
            section.pop()
        m = _DIFF_HEADER.fullmatch(section[0])
        if not m or m.group(1) != m.group(2) or len(section) != 7:
            continue
        path = m.group(1)
        old = _SUBPROJECT_LINE.fullmatch(section[5])
        new = _SUBPROJECT_LINE.fullmatch(section[6])
        if (_GITLINK_INDEX.fullmatch(section[1])
                and section[2:5] == [f"--- a/{path}", f"+++ b/{path}", "@@ -1 +1 @@"]
                and old and new and old.group(1) == "-" and new.group(1) == "+"
                and old.group(2) != new.group(2)):
            bumps.add(path)
    return bumps


def submodule_bump_applies(target: str, number: int, paths: set) -> bool:
    """True when every changed path of PR `number` in `target` outside
    INFRA_PATH_PATTERNS is a submodule whose pointer alone moves."""
    rest = {p for p in paths if not is_infra_path(p)}
    # A submodule path names a repository, so it has no file extension. The
    # check skips the fetch for any other PR, keeping this hook's total fetch
    # time under its timeout, which would otherwise end in an allow.
    if not rest or any("." in p.rsplit("/", 1)[-1] for p in rest):
        return False
    deadline = _fetch_deadline(SUBMODULE_FETCH_BUDGET_S)
    text = fetch_pr_text(target, number, "diff", deadline)
    if not text or not _diff_names_all(text, paths):
        return False
    bumps = submodule_bump_paths(text)
    return bumps is not None and rest <= bumps


# --- Removing a submodule counts as infra (ai-config#7071) ------------------
#
# Ezra, 2026-12-22, of ifp#75 (removing the mds submodule with its
# bibliography line, its cross-page-refs fallback and its render exclusion):
# "make it infra". A removal changes, outside INFRA_PATH_PATTERNS, the
# submodule's gitlink (`deleted file mode 160000`), `.gitmodules`, and the
# lines of a root Quarto config, `LICENSE.md` or `README.md` that name it. It
# counts when the diff has exactly that shape:
#   - each removed gitlink's section deletes one `Subproject commit` line;
#   - `.gitmodules` only loses lines, and those lines are whole
#     `[submodule "..."]` sections whose `path` is a removed gitlink;
#   - in each other file, every hunk deletes at least as many lines as it
#     adds, every deleted line names a removed submodule, and no added line
#     does, so an edit can only drop or reword a line that named it;
#   - in a root Quarto config, comment lines are left out of that count and
#     may change freely, since a reader sees none of them.
# Anything else, including a file outside that list, denies.

_REMOVAL_TEXT_FILES = re.compile(r"_quarto(?:-[\w.-]+)?\.ya?ml|LICENSE\.md|README\.md")
_GITMODULES_LINE = re.compile(r"-(?:\[submodule \"[^\"]+\"\]|\t(path|url|branch|update|shallow|ignore) = (.+))")


def _diff_sections(text: str) -> dict | None:
    """Map each path of unified diff `text` to the lines of its section, or
    None when `text` holds anything before its first header or names a path
    twice or under two names."""
    sections: dict = {}
    current = None
    for line in text.splitlines():
        if line.startswith("diff --git "):
            m = _DIFF_HEADER.fullmatch(line)
            if not m or m.group(1) != m.group(2) or m.group(1) in sections:
                return None
            current = m.group(1)
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
        elif line.strip():
            return None
    return sections


def _hunks(section: list) -> list | None:
    """The hunks of one diff section, each a list of its `+`, `-` and ` `
    lines, or None when a line after the first `@@` has another shape."""
    hunks = []
    for line in section:
        if line.startswith("@@ "):
            hunks.append([])
        elif hunks:
            if line[:1] not in ("+", "-", " ") and line != "\\ No newline at end of file":
                return None
            hunks[-1].append(line)
    return hunks


def submodule_removal_paths(text: str, paths: set) -> bool:
    """True when diff `text`, which names every one of `paths`, removes one
    or more submodules and changes nothing outside INFRA_PATH_PATTERNS but
    what the removal needs (see the section comment)."""
    sections = _diff_sections(text)
    if sections is None or set(sections) != paths:
        return False
    removed = set()
    for path, lines in sections.items():
        body = [l for l in lines if l.strip()]
        if (len(body) == 6 and body[0] == "deleted file mode 160000"
                and re.fullmatch(r"index [0-9a-f]{7,64}\.\.0{7,64}", body[1])
                and body[2:5] == [f"--- a/{path}", "+++ /dev/null", "@@ -1 +0,0 @@"]
                and re.fullmatch(r"-Subproject commit [0-9a-f]{40,64}", body[5])):
            removed.add(path)
    if not removed or ".gitmodules" not in sections:
        return False
    names = {p.rsplit("/", 1)[-1] for p in removed}
    mention = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(n) for n in sorted(names)) + r")(?![\w-])")
    for path, lines in sections.items():
        if path in removed or is_infra_path(path):
            continue
        hunks = _hunks(lines)
        if not hunks:
            return False
        if path == ".gitmodules":
            gone, headers = set(), 0
            for hunk in hunks:
                # Whether the section the current line sits in is being
                # deleted; a hunk can open mid-section, which counts as kept.
                in_deleted = False
                for line in hunk:
                    if line.startswith("\\"):
                        # `\ No newline at end of file`: about the line
                        # above it, not a line of the file.
                        continue
                    if line.startswith("+"):
                        return False
                    if not line.startswith("-"):
                        if line[1:].startswith("["):
                            in_deleted = False
                        elif line[1:].strip() and in_deleted:
                            return False
                        continue
                    m = _GITMODULES_LINE.fullmatch(line)
                    if not m:
                        return False
                    if m.group(1) is None:
                        headers += 1
                        in_deleted = True
                    elif not in_deleted:
                        return False
                    elif m.group(1) == "path":
                        gone.add(m.group(2))
            if gone != removed or headers != len(removed):
                return False
            continue
        if not _REMOVAL_TEXT_FILES.fullmatch(path):
            return False
        # A comment line in a Quarto config changes nothing a reader sees,
        # so it may change freely, like the one that explained the fallback.
        free = _YAML_COMMENT if _ROOT_QUARTO_CONFIG.fullmatch(path) else None
        for hunk in hunks:
            minus = [l[1:] for l in hunk if l.startswith("-")]
            plus = [l[1:] for l in hunk if l.startswith("+")]
            if free:
                minus = [l for l in minus if not free.fullmatch(l)]
                plus = [l for l in plus if not free.fullmatch(l)]
                if not minus and not plus:
                    continue
            if (not minus or len(plus) > len(minus)
                    or not all(mention.search(l) for l in minus)
                    or any(mention.search(l) for l in plus)):
                return False
    return True


def submodule_removal_applies(target: str, number: int, paths: set) -> bool:
    """True when PR `number` in `target` only removes submodules, with the
    lines that named them (`submodule_removal_paths`)."""
    if ".gitmodules" not in paths:
        return False
    deadline = _fetch_deadline(SUBMODULE_FETCH_BUDGET_S)
    text = fetch_pr_text(target, number, "diff", deadline)
    if not text or not _diff_names_all(text, paths):
        return False
    return submodule_removal_paths(text, paths)


# --- Quarto filter lists count as infra (ai-config#6309) --------------------
#
# Ezra, 2026-12-01, of lds#3517 (a new Lua filter and one line naming it in a
# format's filter list), asked whether to widen the grant "so changes like this
# merge under the standing grant": "yes". A root `filters/*.lua` file is in
# INFRA_PATH_PATTERNS. A Quarto config file holds the render list, the navbar
# and format settings too, which change what readers see, so a change to one
# counts only when every changed line is an entry of a block `filters:` list
# (a Lua path, `quarto`, an extension's `owner/name`, or the `- path: x.lua`
# line of a mapping entry) or a comment beside one. The YAML is read line by
# line, not parsed: any shape the reading below does not know denies.

QUARTO_FILTERS_FETCH_BUDGET_S = 6.0
_ROOT_QUARTO_CONFIG = re.compile(r"_quarto(?:-[\w.-]+)?\.ya?ml")
_YAML_END = r"(?:[ \t]+#.*|[ \t]*)"
_YAML_LUA = r"(?:[\w./-]+\.lua|\"[\w./-]+\.lua\"|'[\w./-]+\.lua')"
_YAML_COMMENT = re.compile(r" *#.*")
_YAML_BARE_KEY = re.compile(r"( *)[A-Za-z0-9_.-]+:" + _YAML_END)
_YAML_FILTERS_KEY = re.compile(r"( *)filters:" + _YAML_END)
# An entry is a Lua path, `quarto` (Quarto's own filters), or an extension's
# `owner/name`, which has no dot, so `- filters/x.py` is none of them.
_YAML_FILTER_ENTRY = re.compile(r"( *)- (?:quarto|[\w-]+/[\w-]+|" + _YAML_LUA + ")" + _YAML_END)
# A filter given as a mapping (`- path: x.lua` then `at: post-render`), which
# an added entry may sit beside. Its `at:` and `type:` lines never count as
# infra when changed; its `- path:` line may (below).
_YAML_FILTER_MAP_ITEM = re.compile(r"( *)- (?:path|at|type): [\w./-]+" + _YAML_END)
_YAML_FILTER_MAP_KEY = re.compile(r"( *)(?:path|at|type): [\w./-]+" + _YAML_END)
# The `- path: x.lua` line that opens such a mapping entry, which is a changed
# line when a PR repoints the filter at an extension's copy (ai-config#6871).
# Like a plain `- x.lua` entry, any Lua path counts, quoted or not and in or out
# of `_extensions/`: the Lua file itself is judged by its own path rules.
_YAML_FILTER_PATH_ITEM = re.compile(r"( *)- path: " + _YAML_LUA + _YAML_END)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _skippable(line: str) -> bool:
    return line.strip() == "" or _YAML_COMMENT.fullmatch(line) is not None


def _plain_key_chain(lines: list, j: int) -> bool:
    """True when every line that holds line `j` of YAML `lines` (each line
    above it indented less than the last one found) is a key with no value
    on its line, up to one at the left margin."""
    t = _indent(lines[j])
    for k in range(j - 1, -1, -1):
        if t == 0:
            break
        if _skippable(lines[k]) or _indent(lines[k]) >= t:
            continue
        if not _YAML_BARE_KEY.fullmatch(lines[k]):
            return False
        t = _indent(lines[k])
    return t == 0


def _filter_entry_in_list(lines: list, i: int) -> bool:
    """True when line `i` of YAML `lines` is a filter entry (`- x.lua`,
    `- quarto`, `- owner/name` or `- path: x.lua`) of a block list under a `filters:` key, each line between them
    is a sibling entry or a key of a mapping entry, and the key's holders are
    plain keys (`_plain_key_chain`). A line in a block scalar or a multi-line
    quoted value meets a line of another shape on the way up, and denies."""
    m = _YAML_FILTER_ENTRY.fullmatch(lines[i]) or _YAML_FILTER_PATH_ITEM.fullmatch(lines[i])
    if not m:
        return False
    k = len(m.group(1))
    for j in range(i - 1, -1, -1):
        s = lines[j]
        if _skippable(s):
            continue
        ind = _indent(s)
        key = _YAML_FILTERS_KEY.fullmatch(s)
        if key and ind <= k:
            return _plain_key_chain(lines, j)
        if ind == k and (_YAML_FILTER_ENTRY.fullmatch(s) or _YAML_FILTER_MAP_ITEM.fullmatch(s)):
            continue
        if ind > k and _YAML_FILTER_MAP_KEY.fullmatch(s):
            continue
        return False
    return False


def _filter_list_line(lines: list, i: int) -> bool:
    """True when line `i` is a filter entry in a filter list, or a comment
    whose nearest line of YAML above or below is one."""
    if _YAML_FILTER_ENTRY.fullmatch(lines[i]) or _YAML_FILTER_PATH_ITEM.fullmatch(lines[i]):
        return _filter_entry_in_list(lines, i)
    if not _YAML_COMMENT.fullmatch(lines[i]):
        return False
    for step in (1, -1):
        j = i + step
        while 0 <= j < len(lines) and _skippable(lines[j]):
            j += step
        if 0 <= j < len(lines) and _filter_entry_in_list(lines, j):
            return True
    return False


def _quarto_config_lines_only(text: str, head_text, added_ok, removed_ok) -> bool:
    """True when every non-infra file of diff `text` is a root Quarto config
    file (`_quarto.yml`, `_quarto-<profile>.yml`) changed in place, and
    `added_ok(lines, i)` holds for each line the diff adds to the head file
    that `head_text(path)` reads (None when unreadable), and `removed_ok` for
    each line it removes from the base file, rebuilt from the head and the
    diff."""
    if not _in_place_text_diff(text):
        return False
    found = False
    for path, (status, hunks) in _file_hunks(text).items():
        if is_infra_path(path):
            continue
        if not _ROOT_QUARTO_CONFIG.fullmatch(path) or status != "changed" or not hunks:
            return False
        head = head_text(path)
        if head is None:
            return False
        lines = head.split("\n")
        added, end = [], 0
        for start, count, old, new in hunks:
            s = start if count == 0 else start - 1
            if s < end or [x for x, _ in new] != lines[s:s + len(new)]:
                return False
            end = s + len(new)
            added += [s + n for n, (_, changed) in enumerate(new) if changed]
        rebuilt = _base_ordered(text, path, lines)
        if rebuilt is None:
            return False
        base, removed = rebuilt
        if not added and not removed:
            return False
        if not all(added_ok(lines, i) for i in added):
            return False
        if not all(removed_ok(base, i) for i in removed):
            return False
        found = True
    return found


def quarto_filters_only(text: str, head_text) -> bool:
    """True when diff `text` changes only filter-list lines
    (`_filter_list_line`) of root Quarto config files, besides infra files."""
    return _quarto_config_lines_only(text, head_text, _filter_list_line, _filter_list_line)


def quarto_filters_applies(target: str, number: int, paths: set, head_sha: str) -> bool:
    """True when PR `number` in `target` changes nothing outside infra paths
    but Quarto filter lists (`quarto_filters_only`)."""
    if not all(is_infra_path(p) or _ROOT_QUARTO_CONFIG.fullmatch(p) for p in paths):
        return False
    deadline = _fetch_deadline(QUARTO_FILTERS_FETCH_BUDGET_S)
    text = fetch_pr_text(target, number, "diff", deadline)
    if not text or not _diff_names_all(text, paths):
        return False
    return quarto_filters_only(text, lambda p: fetch_file_text(target, p, head_sha, deadline))


# --- Shared site scripts from qwt count as infra (ai-config#7068) -----------
#
# Ezra, 2026-12-22, of itds#260 (a copy of qwt's `anchor-index.py` and the
# `post-render` entry that runs it): "should 260 be infra", then
# "approve ai-config#7068". The script reads the rendered pages and writes a
# JSON list of link targets, so it changes no prose, code or math.
#
# The scripts are listed by name, because qwt also shares files that do change
# what a page shows (its theme picker, its Racket engine): add one here only
# after checking that it writes to no page. A listed script counts only while
# it equals qwt main's copy, apart from whole-line `# check-<name>: allow`
# pragmas, so a local edit is content. A config file may only gain the
# `post-render:` key of `project:`, entries naming a listed script, and
# comments beside them. As for filter lists, the YAML is read line by line,
# and any shape the reading below does not know denies.
SITE_SCRIPT_REPO = "morrison-lab/qwt"
SITE_SCRIPT_REF = "main"
SITE_SCRIPTS = frozenset({"anchor-index.py"})
SITE_SCRIPT_FETCH_BUDGET_S = 6.0
_CHECK_PRAGMA_LINE = re.compile(r"# check-[\w-]+: allow(?:-[\w-]+)?(?:[: ].*)?")
_YAML_PROJECT_KEY = re.compile(r"project:" + _YAML_END)
_YAML_POST_RENDER_KEY = re.compile(r"( +)post-render:" + _YAML_END)
_YAML_LIST_ITEM = re.compile(r"( *)- ([\w./-]+)" + _YAML_END)


def _without_pragmas(text: str) -> list:
    """`text`'s lines, less each whole-line check pragma."""
    return [x for x in text.split("\n") if not _CHECK_PRAGMA_LINE.fullmatch(x)]


def _post_render_items(lines: list, i: int) -> dict | None:
    """{line index: entry} for the block list under the `post-render:` key at
    line `i` of YAML `lines`; or None unless that key is directly under
    `project:`, is the only `post-render:` line in the file, and holds
    nothing but one-word entries at one indent."""
    m = _YAML_POST_RENDER_KEY.fullmatch(lines[i])
    if not m or sum("post-render:" in x and not _skippable(x) for x in lines) != 1:
        return None
    key = len(m.group(1))
    holder = next((x for x in reversed(lines[:i]) if not _skippable(x) and _indent(x) < key), "")
    if not _YAML_PROJECT_KEY.fullmatch(holder):
        return None
    items, at = {}, None
    for j in range(i + 1, len(lines)):
        if _skippable(lines[j]):
            continue
        ind = _indent(lines[j])
        if ind < key or (ind == key and not lines[j].lstrip().startswith("-")):
            break
        item = _YAML_LIST_ITEM.fullmatch(lines[j])
        if not item or (at is not None and ind != at):
            return None
        at = ind
        items[j] = item.group(2)
    return items or None


def _site_script_line(lines: list, i: int) -> bool:
    """True when line `i` of YAML `lines` is a `post-render` entry naming a
    listed script, the `post-render:` key of a list of only those, or a
    comment directly beside one of these at the same indent."""
    keys = [j for j, x in enumerate(lines) if _YAML_POST_RENDER_KEY.fullmatch(x)]
    items = _post_render_items(lines, keys[0]) if len(keys) == 1 else None
    if not items:
        return False
    good = {j for j, name in items.items() if name in SITE_SCRIPTS}
    # An added key above a list that was already there would turn another
    # key's entries into post-render steps, so the key needs a list of its own.
    if len(good) == len(items):
        good.add(keys[0])
    if i in good:
        return True
    if not _YAML_COMMENT.fullmatch(lines[i]):
        return False
    for step in (1, -1):
        j = i + step
        while 0 <= j < len(lines) and _YAML_COMMENT.fullmatch(lines[j]):
            j += step
        if j in good and _indent(lines[j]) == _indent(lines[i]):
            return True
    return False


def _diff_without(text: str, drop: frozenset) -> str:
    """Diff `text` less the sections of files in `drop` changed at one path."""
    out = []
    for part in re.split(r"(?m)^(?=diff --git )", text):
        m = _DIFF_HEADER.fullmatch(part.split("\n", 1)[0])
        if not (m and m.group(1) == m.group(2) and m.group(1) in drop):
            out.append(part)
    return "".join(out)


def site_script_applies(target: str, number: int, paths: set, head_sha: str) -> bool:
    """True when PR `number` in `target` changes nothing outside infra paths
    but root copies of qwt's SITE_SCRIPTS and the `post-render` entries that
    run them."""
    rest = {p for p in paths if not is_infra_path(p)}
    configs = {p for p in rest if _ROOT_QUARTO_CONFIG.fullmatch(p)}
    if target == SITE_SCRIPT_REPO or not head_sha or not rest or rest - configs - SITE_SCRIPTS:
        return False
    deadline = _fetch_deadline(SITE_SCRIPT_FETCH_BUDGET_S)
    # A config entry runs the script the head holds, so that copy is checked
    # even when the PR leaves it alone.
    for name in sorted(SITE_SCRIPTS if configs else rest):
        copy = fetch_file_text(target, name, head_sha, deadline)
        source = fetch_file_text(SITE_SCRIPT_REPO, name, SITE_SCRIPT_REF, deadline)
        if not copy or not source or _without_pragmas(copy) != _without_pragmas(source):
            return False
    if not configs:
        return True
    text = fetch_pr_text(target, number, "diff", deadline)
    if not text or not _diff_names_all(text, paths):
        return False
    return _quarto_config_lines_only(
        _diff_without(text, SITE_SCRIPTS),
        lambda p: fetch_file_text(target, p, head_sha, deadline),
        _site_script_line, lambda lines, i: False)


# --- Docstring-only PRs count as infra (ai-config#6630) --------------------
#
# Ezra, 2026-12-10, of csci201#120: "docstrings are infra". The rest of the
# PR must be Python files edited in place, whose two versions parse to the
# same syntax tree without their docstrings and have the same lines, blank
# ones included, once the docstrings are dropped. So a changed comment or a
# reformatted line is still content. So is a docstring in a script Quarto or
# Jupytext renders from cell markers, and one under a page directory, whose
# code a page shows.
#
# A docstring something reads can change what a program does. The libraries
# that read one are an open family (click, typer, docopt, fire, PLY), so the
# file may import only DOC_SAFE_IMPORTS, and may name `__doc__` only as an
# argparse help text. This is not a proof: a read by another file, or an
# indirect read by this one (`np.info(f)`, or a script that scans its own
# folder), is accepted as a residue and not listed spelling by spelling.
DOCSTRING_FETCH_BUDGET_S = 4.0
_PAGE_DIRS = frozenset({"chapters", "_subfiles", "exercises", "slides"})
_CELL_MARKER = re.compile(r"[ \t]*#[ \t]*(?:%%|---[ \t]*$|\+(?:[ \t]*$|-))")
_DOC_READERS = frozenset({"__doc__", "help"})
DOC_SAFE_IMPORTS = (frozenset(getattr(sys, "stdlib_module_names", ())) | {"yaml", "numpy", "pandas"}) - {
    "ast", "cmd", "doctest", "idlelib", "importlib", "inspect", "linecache", "pdb", "pkgutil", "pydoc",
    "runpy", "symtable", "tokenize", "trace", "unittest", "xmlrpc"}
_PLAIN_SECTION_HEAD = ("diff --git ", "index ", "--- ", "+++ ")


def _names_docstring_reader(tree) -> bool:
    """True when the code can read a docstring: it imports a module outside
    DOC_SAFE_IMPORTS, or names `help`, or names `__doc__` other than as an
    argparse help text or `__file__` other than as `Path(__file__).parent`."""
    import ast
    fine = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            func = node.func
            if func.attr == "add_parser" or ast.unparse(func) == "argparse.ArgumentParser":
                fine |= {id(k.value) for k in node.keywords if k.arg in ("description", "epilog")}
        elif isinstance(node, ast.Attribute) and node.attr in ("parent", "parents"):
            if ast.unparse(node.value) in ("Path(__file__)", "Path(__file__).resolve()"):
                fine |= {id(x) for x in ast.walk(node.value)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [x.name for x in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = ["." if node.level else node.module]
        else:
            modules = []
        if any(m.split(".")[0] not in DOC_SAFE_IMPORTS for m in modules):
            return True
        names = {getattr(node, x, None) for x in ("id", "attr", "name")}
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            # A format string, such as "%(__doc__)s", names it too.
            names |= {x for x in ("__doc__", "__file__") if x in node.value}
        if names & (_DOC_READERS | {"__file__", "__import__"}) and id(node) not in fine:
            return True
    return False


def _without_docstrings(lines: list) -> tuple | None:
    """(a dump of the syntax tree, the lines, the comments on lines 1 and 2) of
    a Python file, the first two without its docstrings; or None when it does
    not parse, can read a docstring, or has code on a docstring's lines."""
    import ast
    import warnings
    text = "\n".join(lines) + "\n"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return None
    # Tools read a PEP 723 `# /// script` block from the raw text, so one
    # inside a docstring counts too.
    if "# ///" in text:
        return None
    dropped = set()
    for node in ast.walk(tree):
        if (isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and ast.get_docstring(node, clean=False) is not None):
            doc = node.body[0]
            own = "\n".join(lines[doc.lineno - 1:doc.end_lineno])
            if own.strip() != ast.get_source_segment(text, doc):
                return None
            dropped |= set(range(doc.lineno - 1, doc.end_lineno))
            node.body = node.body[1:]
    # After the docstrings are out, since one may name `__doc__` in its text.
    if _names_docstring_reader(tree):
        return None
    # A shebang works only on line 1, and an encoding comment on line 1 or 2.
    top = [x if x.lstrip().startswith("#") else "" for x in lines[:2]]
    return ast.dump(tree), [x for i, x in enumerate(lines) if i not in dropped], top


def _hunks_whole(part: str) -> bool:
    """True when each hunk of a file's diff holds as many lines as its header
    says, so a diff cut short is not read as a smaller change."""
    for hunk in re.split(r"(?m)^(?=@@ )", part)[1:]:
        m = re.match(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@", hunk)
        body = [x[:1] for x in hunk.split("\n")[1:]]
        # The text after the last newline is empty, not a context line.
        if body and body[-1] == "":
            body.pop()
        both = body.count(" ") + body.count("")
        if (not m or both + body.count("-") != int(m.group(1) or 1)
                or both + body.count("+") != int(m.group(2) or 1)):
            return False
    return True


def docstrings_only(text: str, rest: set, head_text) -> bool:
    """True when diff `text` changes each file in `rest` in place, and only in
    its docstrings."""
    for part in re.split(r"(?m)^(?=diff --git )", text):
        m = _DIFF_HEADER.fullmatch(part.split("\n", 1)[0])
        if not part or (m and not {m.group(1), m.group(2)} & rest):
            continue
        top = part.split("\n@@", 1)
        if (not m or m.group(1) != m.group(2) or len(top) != 2
                or not all(x.startswith(_PLAIN_SECTION_HEAD) for x in top[0].split("\n"))
                or _odd_space(part) or not _hunks_whole(part)):
            return False
    for path in sorted(rest):
        got = head_text(path)
        if not got or _odd_space(got):
            return False
        head = got.splitlines()
        built = _base_ordered(text, path, head)
        if not built or any(_CELL_MARKER.match(x) for x in built[0] + head):
            return False
        base_code, head_code = _without_docstrings(built[0]), _without_docstrings(head)
        if base_code is None or base_code != head_code:
            return False
    return True


def _odd_space(text: str) -> bool:
    """True when a line of `text` holds whitespace other than spaces and tabs,
    which can end a line for one reader and not for another."""
    return any(_OTHER_SPACE.search(x) for x in text.split("\n"))


def docstring_only_applies(target: str, number: int, paths: set, head_sha: str) -> bool:
    """True when PR `number` in `target` changes nothing outside infra paths
    but Python docstrings."""
    rest = {p for p in paths if not is_infra_path(p)}
    if not head_sha or not rest or any(
            not p.endswith(".py") or _PAGE_DIRS & set(p.split("/")[:-1]) for p in rest):
        return False
    deadline = _fetch_deadline(DOCSTRING_FETCH_BUDGET_S)
    text = fetch_pr_text(target, number, "diff", deadline)
    if not text or not _diff_names_all(text, paths):
        return False
    return docstrings_only(text, rest, lambda p: fetch_file_text(target, p, head_sha, deadline))


# --- A figure-theme removal counts as infra (Ezra, 2026-12-29) --------------
#
# Ezra, 2026-12-29, of rme#2079 (35 figures that drop a local `theme_bw()`
# so the plot follows the page's global `theme_set()`): "let's make figure
# formatting changes count as infra". The grant stays narrow, since a path
# match on `_subfiles/*.qmd` would also pass a change to the book's text, data
# or analysis. The guard reads the diff: each hunk of a changed `.qmd` file
# must equal its new text exactly once a `+ theme_bw()` layer (with the
# whitespace before it) is dropped from its old text, and its new text must
# hold no `theme_bw()`, so an unrelated reindent denies too. The changed lines
# must also sit in an R chunk of the head file, which closes the family of
# prose, comment and string look-alikes in one test, and every hunk of the
# diff must be whole.
# Any other changed word, argument or line in the hunk makes the PR content.
# A hunk that adds a theme call, or removes anything but this one layer,
# denies. Other figure-formatting changes (a legend position, a palette) are
# read from the diff by the agent, as the policy says; add one here only with
# a test that pins what it may and may not change.
FIGURE_THEME_FETCH_BUDGET_S = 4.0
# The layer is a line of its own, after a line that ends in `+`, so the same
# text inside a label, a string, a comment or a sentence is not a layer.
_THEME_LAYER = re.compile(r"[ \t]*\+[ \t]*\n[ \t]*theme_bw\(\)(?=[ \t]*(?:\+[ \t]*)?(?:\n|$))")


_R_CHUNK_OPEN = re.compile(r"`{3,}\{r[ ,}]")
_FENCE_CLOSE = re.compile(r"`{3,}[ \t]*")


def _r_chunk_lines(lines: list) -> set:
    """Indexes of the lines of `lines` from an R chunk's opening fence to its
    closing fence, both included."""
    inside, in_r = set(), False
    for i, line in enumerate(lines):
        if not in_r and _R_CHUNK_OPEN.match(line):
            in_r = True
        if in_r:
            inside.add(i)
            if i and _FENCE_CLOSE.fullmatch(line):
                in_r = False
    return inside


def figure_theme_removals_only(text: str, paths: set, head_text) -> bool:
    """True when every non-infra file of diff `text` is a `.qmd` file changed
    in place whose every hunk only drops `+ theme_bw()` layers, inside an R
    chunk of the head file that `head_text(path)` reads (None when unreadable).
    A diff cut short, or one that does not match the head file, is not read as
    a smaller change."""
    if not _in_place_text_diff(text):
        return False
    if not all(_hunks_whole(part) for part in re.split(r"(?m)^(?=diff --git )", text) if part):
        return False
    found = False
    for path, (status, hunks) in _file_hunks(text).items():
        if is_infra_path(path):
            continue
        if not path.endswith(".qmd") or status != "changed" or not hunks:
            return False
        head = head_text(path)
        if head is None:
            return False
        lines = head.split("\n")
        chunk = _r_chunk_lines(lines)
        for start, count, old, new in hunks:
            if count == 0 or [t for t, _ in new] != lines[start - 1:start - 1 + len(new)]:
                return False
            old_text = "\n".join(t for t, _ in old)
            new_text = "\n".join(t for t, _ in new)
            if "theme_bw()" not in old_text or "theme_bw()" in new_text:
                return False
            if _THEME_LAYER.sub("", old_text) != new_text:
                return False
            # Each layer's line above it, in the head file, must sit in the
            # chunk: the old line n lines down is the head line n less one per
            # layer dropped above it.
            for k, layer in enumerate(_THEME_LAYER.finditer(old_text)):
                if start - 1 + old_text.count("\n", 0, layer.start()) - k not in chunk:
                    return False
        found = True
    return found


def figure_theme_applies(target: str, number: int, paths: set, head_sha: str) -> bool:
    """True when PR `number` in `target` changes nothing outside infra paths
    but `.qmd` figure code that drops `+ theme_bw()` layers."""
    rest = {p for p in paths if not is_infra_path(p)}
    if not head_sha or not rest or any(not p.endswith(".qmd") for p in rest):
        return False
    deadline = _fetch_deadline(FIGURE_THEME_FETCH_BUDGET_S)
    text = fetch_pr_text(target, number, "diff", deadline)
    if not text or not _diff_names_all(text, paths):
        return False
    # Read every head at once: a 35-figure batch would overrun the budget
    # if each file were fetched in turn.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(PREFETCH_WORKERS, len(rest))) as pool:
        names = sorted(rest)
        heads = dict(zip(names, pool.map(lambda p: fetch_file_text(target, p, head_sha, deadline), names)))
    return figure_theme_removals_only(text, rest, heads.get)


# --- Pure-move PRs count as infra (ai-config#6189) ------------------------
#
# Ezra, 2026-11-28: "pure moves count as infra, even between repos". A PR whose
# every changed line outside INFRA_PATH_PATTERNS is a line deleted in one place
# and added unchanged in another merges under the infra grant. The detector is
# the PR-size cap's move exemption (`no-oversized-pr-push.py`, ai-config#6172,
# kept in step with gha's check-pr-size), loaded from that file, not copied.
#
# A move between repositories is two PRs, one deleting and one adding. Each
# names the other in its body ("Moved from Morrison-Lab/lds#3355", "Moved to
# Morrison-Lab/dds#80"), and their two diffs are pooled, so each PR passes only
# when every changed line of BOTH is paid for as a move. A one-way mention
# does not pool: an unrelated PR cannot lend its deletions.
#
# Before matching, each changed line is reduced to its reader-visible text
# (`visible_text`): outside code spans and `$` math, an inline link whose
# target looks like one (`#id`, a URL, a page path) is unwrapped to its text,
# one-line HTML comments are dropped and runs of spaces collapse; leading
# indentation is kept exactly. A line that differs from its partner only in
# crossref ids pairs too, when those ids follow a label rename (_XREF,
# ai-config#6197). So a hyperlink change, which is infra on its own
# (Ezra, 2026-11-21: "hyperlink changes count as infra"), passes whether it
# stands alone or rides on a moved line (ai-config#6063). A file passes as a
# hyperlink change only line for line: each run of deleted lines is replaced
# by as many added lines, each reading the same as its partner, none indented
# four spaces or more unless it continues a list item (list_continuation,
# ai-config#7055), and none inside a fenced code block or a `$$` display
# block of the head file (read with scripts/lib/fences.py). A joined
# paragraph, an indentation change or a link-shaped edit in code all deny,
# except a run that only turns prose into a list or back (list_reformat), and
# a run that only rewraps its exact text (rewrap_only, ai-config#6919).
# Nothing else is normalized: any other edit, a new line, an image change, a
# binary file or a mode-only change denies. A line that opens or closes a
# multi-line comment passes only inside a block moved whole: the same lines, in
# order, deleted by one run and added by another (ai-config#6195). A page
# split's scaffolding is the one kind of new line that passes; see
# drop_split_scaffolding.
# Everything fails closed, on its own budget, which with the path fetch's stays
# under the 20 s hooks.json timeout (a killed hook does not deny).
PURE_MOVE_FETCH_BUDGET_S = 8.0
# Kept with the two budgets above 2 s inside the hook's 20 s timeout, since a
# hook killed by its timeout does not deny (round-1 review of #6206).
SPLIT_INCLUDER_EXTRA_S = 3.0
_COMPANION_RE = re.compile(
    r"\bmov(?:ed|es|e|ing)\s+(?:from|to)\s+(?:https://github\.com/)?"
    r"([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+?)(?:#|/pull/)(\d+)\b",
    re.IGNORECASE,
)
# An inline link `[text](target)`, not an image `![alt](src)`: the words a
# reader sees are `text`, so adding, removing or repointing the link leaves
# them the same (Ezra, 2026-11-21: "hyperlink changes count as infra").
_INLINE_LINK = re.compile(
    r"(?<!!)\[([^\[\]]*)\]\(([^()\s]*(?:\([^()\s]*\)[^()\s]*)*)(?:\s+\"[^\"]*\")?\)")
# Only a target shaped like a link is unwrapped, so code such as `f[i](x)` that
# the pattern also matches is compared as written. `@itds:thm-x` is the short
# label of another course site (gha's check-cross-site-links; ai-config#7805).
_LINK_TARGET_OK = re.compile(
    r"#[\w:.-]+|@[a-z][a-z0-9]*:[A-Za-z]+-[\w.-]*\w|https?://\S+|mailto:\S+|[\w./-]+\.(?:qmd|md|html|pdf)(?:#[\w:.-]+)?")
_HUNK_HEADER = re.compile(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
# A one-line HTML comment, which no page renders. One holding a shortcode
# (`<!-- {{< include ... >}} -->`) is not stripped: Quarto expands a shortcode
# even inside a comment, so its text can reach the page. This is a linear scan
# rather than a regex: a lazy `<!--.*?-->` pattern rescans the rest of the
# line from every unclosed opener, 8.7 s on 8000 of them (memories/hooks.md
# section 5.6).
_DIFF_HEADER = re.compile(r"diff --git a/(\S+) b/(\S+)$")


def strip_comments(line: str) -> str:
    """`line` with each complete `<!-- ... -->` span dropped, except a span
    holding `{{`, which is kept whole. An opener with no closer is kept."""
    out = []
    pos = 0
    while True:
        start = line.find("<!--", pos)
        if start < 0:
            break
        end = line.find("-->", start + 4)
        if end < 0:
            break
        out.append(line[pos:start])
        span = line[start:end + 3]
        if "{{" in span:
            out.append(span)
        pos = end + 3
    out.append(line[pos:])
    return "".join(out)


def _split_code_spans(line: str) -> list:
    """[(is_prose, text), ...] for `line`, with each backtick code span as a
    non-prose piece. An opener with no closer makes the rest non-prose."""
    out, pos, n = [], 0, len(line)
    while True:
        start = line.find("`", pos)
        if start < 0:
            out.append((True, line[pos:]))
            return out
        stop = start
        while stop < n and line[stop] == "`":
            stop += 1
        run = stop - start
        close = -1
        scan = stop
        while True:
            k = line.find("`", scan)
            if k < 0:
                break
            m = k
            while m < n and line[m] == "`":
                m += 1
            if m - k == run:
                close = k
                break
            scan = m
        out.append((True, line[pos:start]))
        if close < 0:
            out.append((False, line[start:]))
            return out
        out.append((False, line[start:close + run]))
        pos = close + run


def _split_math(text: str) -> list:
    """[(is_prose, text), ...] with each `$...$` span non-prose; an unpaired
    `$` makes the rest non-prose."""
    marks = [i for i, c in enumerate(text) if c == "$" and (i == 0 or text[i - 1] != "\\")]
    out, pos = [], 0
    for a, b in zip(marks[0::2], marks[1::2]):
        out.append((True, text[pos:a]))
        out.append((False, text[a:b + 1]))
        pos = b + 1
    if len(marks) % 2:
        out.append((True, text[pos:marks[-1]]))
        out.append((False, text[marks[-1]:]))
    else:
        out.append((True, text[pos:]))
    return out


# A Quarto cross-reference (`@def-x`) or the label it points at (`{#def-x}`):
# fixing one is infra (Ezra, 2026-11-28: "fixing hyperlinks and/or crossrefs
# counts as infra"; ai-config#6197). A line that differs from its partner only
# in such ids pairs in place, and the PR passes only when every changed id
# follows a label rename the same PR makes (`{#old}` to `{#new}`), one to one,
# with no new id that is also an old one. So a reference keeps pointing at the
# same div. A repoint between two labels that both stay, or a swap of two
# labels, would change which result a sentence cites, and denies, as does a
# change of type (an example to a solution) or an added or dropped id. Only
# Quarto's crossref types and the course sites' `dat-`, never a citation key.
_XREF = re.compile(
    r"(?<![\w@#.])([@#])(fig|tbl|lst|tip|nte|wrn|imp|cau|thm|lem|cor|prp|cnj|def|exm|exr"
    r"|sol|rem|eq|sec|alg|dat)-[\w:.-]*\w")


# While links are unwrapped, a math span is held out as `\x00N\x00` and a code
# span as `\x02N\x03`. The two use different characters, so that text between
# two math spans never reads as a code span.
_HELD_OUT = re.compile(r"[\x00\x02\x03]")


def _unwrap_links(text: str) -> str:
    def words(m):
        # A cross-site label with no link text may render as the label's own
        # name, which a reader sees, so it is compared as written.
        empty_label = m.group(2).startswith("@") and not m.group(1).strip()
        # Pandoc ends a link at the first `)` that fits, even inside backticks
        # or dollar signs, so a target or title holding a held-out span may
        # hide words that follow the link (ai-config#7979).
        held_out = _HELD_OUT.search(m.group(0), m.end(1) - m.start())
        if held_out or empty_label or not _LINK_TARGET_OK.fullmatch(m.group(2)):
            return m.group(0)
        return m.group(1)

    return _INLINE_LINK.sub(words, text)


# Citations and cross-references are infra (Ezra, 2026-12-17: "citations and
# references are infra; only prose, code, and math are content";
# ai-config#6916). A Pandoc citation key, `@key` or `-@key`, is also how a
# Quarto cross-reference (`@thm-x`) is written. Inner punctuation counts only
# when a word character follows, as Pandoc reads keys. A bracketed citation
# holds only keys and their locators (`[@a, p. 3; @b]`); one with prefix
# words (`[see @a]`) keeps them, since a reader sees them.
_CITE_KEY = r"-?@\w(?:\w|[:.#$%&+?<>~/-](?=\w))*"
_BARE_CITE = re.compile(r"(?<![\w@\\])" + _CITE_KEY)
_BRACKET_CITE = re.compile(
    r"\[\s*" + _CITE_KEY + r"(?:\s*,[^\[\]@;]*)?"
    r"(?:\s*;\s*" + _CITE_KEY + r"(?:\s*,[^\[\]@;]*)?)*\s*\]")
_CITE_MARK = "\x01"


def _drop_citations(text: str) -> str:
    """`text`, prose with math already masked, with every citation and
    cross-reference removed, along with the space before it and any
    parentheses left holding nothing else. Unchanged when it holds the
    marker character itself, so the caller's comparison fails closed."""
    if _CITE_MARK in text:
        return text
    t = _BRACKET_CITE.sub(_CITE_MARK, text)
    t = _BARE_CITE.sub(_CITE_MARK, t)
    t = re.sub(r"\(\s*" + _CITE_MARK + r"[\s" + _CITE_MARK + r",;]*\)", _CITE_MARK, t)
    t = re.sub(r"^\s*" + _CITE_MARK + r"\s*", "", t)
    return re.sub(r"[ \t]*" + _CITE_MARK, "", t)


# A held-out code span, and the end of one that touches another code span or an
# attribute block (`{=html}`, `{.r}`).
_CODE_MARK = re.compile(r"(\x02\d+\x03)")
_TOUCHING_CODE = re.compile(r"\x03[\x02{]")


def _unwrap_links_over_code(pieces: list, open_math: bool) -> list:
    """`pieces`, [(is_prose, text), ...] of one line, with every link-shaped
    inline link unwrapped, also one whose text holds a code span, as in
    `[`ridge()`](#exm-ridge)` (ai-config#7979).

    Every link over a code span on the line stays as written when unwrapping
    them would make a code span touch another one or an attribute block, which
    can change what the code renders as, or when a `$` is unpaired between code
    spans (`open_math`), since then math may run through a code span."""
    alone = [(prose, _unwrap_links(text) if prose else text) for prose, text in pieces]
    if open_math or all(prose for prose, _ in pieces):
        return alone
    joined = "".join(text if prose else f"\x02{i}\x03" for i, (prose, text) in enumerate(pieces))
    unwrapped = _unwrap_links(joined)
    if len(_TOUCHING_CODE.findall(unwrapped)) > len(_TOUCHING_CODE.findall(joined)):
        return alone
    return [(False, pieces[int(part[1:-1])][1]) if _CODE_MARK.fullmatch(part) else (True, part)
            for part in _CODE_MARK.split(unwrapped)]


def visible_text(line: str, drop_citations: bool = False) -> str:
    """A changed line's reader-visible text (ai-config#6063): outside code spans
    and `$` math, one-line HTML comments dropped, link-shaped inline links
    unwrapped to their text, which may hold code spans and math, and runs of
    whitespace collapsed. A line holding one of the characters that mark the
    held-out spans is returned as written. Leading
    indentation is kept exactly, and trailing whitespace dropped, except that
    two or more trailing spaces (a Markdown hard break) leave a marker. With
    `drop_citations`, citations and cross-references outside code spans and
    math are dropped too (ai-config#6916); the line's head position must still
    be checked against fenced code, where `@` starts a decorator or a macro."""
    if _HELD_OUT.search(line):
        return line
    body = line.lstrip()
    lead = line[:len(line) - len(body)]
    # Each `$` math span becomes a placeholder before links are unwrapped,
    # so a link whose text holds math (`[mean of $Y$](#def-x)`) unwraps,
    # while a bracket inside math is never read as a link (ai-config#6228).
    maths = []
    pieces = []
    open_math = False
    for prose, seg in _split_code_spans(body):
        if prose:
            masked = []
            split = _split_math(seg)
            # An even count means that a `$` with no partner ended the split.
            open_math = open_math or len(split) % 2 == 0
            for prose2, piece in split:
                if prose2:
                    masked.append(piece)
                else:
                    masked.append(f"\x00{len(maths)}\x00")
                    maths.append(piece)
            seg = strip_comments("".join(masked))
        pieces.append((prose, seg))
    parts = []
    for prose, text in _unwrap_links_over_code(pieces, open_math):
        if prose:
            if drop_citations:
                text = _drop_citations(text)
            text = re.sub(r"\s+", " ", text)
            text = re.sub(r"\x00(\d+)\x00", lambda m: maths[int(m.group(1))], text)
        parts.append(text)
    hard_break = "  <hard break>" if line.endswith("  ") and line.strip() else ""
    return (lead + "".join(parts)).rstrip() + hard_break


def change_runs(text: str) -> dict:
    """{new path: [(deleted texts, [(new line number, added text), ...]), ...]},
    one entry per run of changed lines between context lines of a diff."""
    runs, cur, new_no = {}, None, None
    minus, plus = [], []

    def flush():
        if cur is not None and (minus or plus):
            runs.setdefault(cur, []).append((list(minus), list(plus)))
        minus.clear()
        plus.clear()

    for line in text.splitlines():
        if line.startswith("diff --git "):
            flush()
            m = _DIFF_HEADER.fullmatch(line)
            cur, new_no = (m.group(2) if m else None), None
            continue
        if line.startswith("@@"):
            flush()
            h = _HUNK_HEADER.match(line)
            new_no = int(h.group(1)) if h else None
            continue
        if cur is None or new_no is None:
            continue
        if line.startswith("-"):
            minus.append(line[1:])
        elif line.startswith("+"):
            plus.append((new_no, line[1:]))
            new_no += 1
        elif line.startswith(" ") or line == "":
            flush()
            new_no += 1
    flush()
    return runs


def _xref_key(text: str) -> str:
    """`text` with each crossref or label id read as its sigil and type."""
    return _XREF.sub(lambda m: f"{m.group(1)}<{m.group(2)}>", text)


def _xref_subs(old: str, new: str) -> list:
    """[((sigil, old id), (sigil, new id)), ...] where `old` and `new`, which
    read the same under _xref_key, name different ids."""
    a = [(m.group(1), m.group(0)[1:]) for m in _XREF.finditer(old)]
    b = [(m.group(1), m.group(0)[1:]) for m in _XREF.finditer(new)]
    return [(x, y) for x, y in zip(a, b) if x != y]


def xref_renames_consistent(subs: list) -> bool:
    """True when every changed crossref id follows a label rename in the same
    PR, one to one, and no new id is also an old one (ai-config#6197)."""
    if not subs:
        return True
    renames = {}
    for (sig_a, old), (sig_b, new) in subs:
        if sig_a != sig_b:
            return False
        if renames.setdefault(old, new) != new:
            return False
    if len(set(renames.values())) != len(renames) or set(renames) & set(renames.values()):
        return False
    labels = {(old, new) for (sig, old), (_, new) in subs if sig == "#"}
    return all((old, new) in labels for old, new in renames.items())


# A list-only formatting change is infra (Ezra, 2026-11-29: "list-only
# formatting should count as infra"; pds#538). Such a run turns lines of prose
# into bullet or numbered items, or back, and changes nothing a reader reads:
# with each line's list marker dropped, its indentation stripped, and a colon
# that only introduces the list dropped, the run's deleted and added lines
# join to the same text. At least one side must hold a list item; a plain
# rewrap is rewrap_only's case.
_LIST_MARKER = re.compile(r"(?:[-*+]|\d{1,9}[.)])(?:\s+|$)")


def _list_item(line: str) -> bool:
    return bool(_LIST_MARKER.match(line.strip()))


def _list_joined(lines: list) -> str:
    """The visible texts of `lines` joined by single spaces, with list markers
    and blank lines dropped, and a trailing colon dropped where the next
    non-blank line is a list item."""
    rows = [visible_text(t).strip() for t in lines]
    nonblank = [r for r in rows if r]
    out = []
    for i, row in enumerate(nonblank):
        m = _LIST_MARKER.match(row)
        if m:
            row = row[m.end():]
        if row.endswith(":") and i + 1 < len(nonblank) and _LIST_MARKER.match(nonblank[i + 1]):
            row = row[:-1].rstrip()
        if row:
            out.append(row)
    return " ".join(out)


def list_reformat(minus: list, plus: list) -> bool:
    """True when one changed run only turns prose into a Markdown list, or a
    list into prose, keeping every word, link text, code span and math span
    (pds#538). A line indented four spaces or a tab denies, since it can make
    an indented code block or a nested list."""
    added = [t for _, t in plus]
    if not minus or not added:
        return False
    if any(t.startswith(("    ", "\t")) for t in minus + added):
        return False
    if sum(map(_list_item, minus)) == sum(map(_list_item, added)):
        return False
    return _list_joined(minus) == _list_joined(added)


def citation_only(line: str) -> bool:
    """True when `line` holds a bracketed citation and, with its citations
    dropped, no word, code span or math: a line such as `[@a, Chapter 3].`
    (ai-config#6916). Not indented four spaces, which can make a code block;
    the bracket is required so a decorator such as `@property` never counts."""
    if not line.strip() or line.startswith(("    ", "\t")):
        return False
    if "`" in line or "$" in line or not _BRACKET_CITE.search(line):
        return False
    return not re.search(r"\w", visible_text(line, drop_citations=True))


# A line that opens with one of these can start a block of its own (a heading,
# list item, quote, table row, fence, div, HTML block or footnote), so a
# rewrap that moves text to or from the start of a line can change structure.
_BLOCK_START = re.compile(
    r"\s*(?:[#>*+|=:`~<{\[$@^_-]|\d+[.)](?:\s|$)|\(?[A-Za-z]\)(?:\s|$)"
    r"|[A-Za-z][.](?:\s|$)|\(?[ivxlcdmIVXLCDM]+[.)](?:\s|$))")


def _opener(line: str):
    """The block opener `line` starts with, stripped, or None."""
    m = _BLOCK_START.match(line)
    return m.group(0).strip() if m else None


def _lead_ws(line: str) -> str:
    return line[:len(line) - len(line.lstrip())]


def comment_only(line: str) -> bool:
    """True when `line` holds one complete one-line HTML comment and nothing
    else, such as a lint pragma: it renders nothing."""
    s = line.strip()
    # Quarto expands a shortcode even inside a comment, so one is not inert.
    return (s.startswith("<!--") and s.endswith("-->") and s.count("<!--") == 1
            and "{{<" not in s
            and s.count("-->") == 1 and not line.startswith(("    ", "\t")))


def rewrap_only(minus: list, plus: list, cited: bool = False) -> bool:
    """True when a run's deleted lines and added lines hold the same text
    once each run of whitespace, line breaks included, reads as one space
    (ai-config#6919). Fails closed on what whitespace can change: a blank
    line (a paragraph break), a line indented four spaces or a tab (a code
    block), a hard line break (two trailing spaces or a backslash), and a
    continuation line that opens like a block (a heading, list item, quote,
    fence or the like). The first lines of both sides must open alike.

    With `cited`, the two sides are compared by their visible text, joined,
    with citations dropped (visible_text), so a citation may take a
    sentence's closing punctuation onto a line of its own; an added line
    that is only a comment is skipped, and a continuation line that is only
    a citation may open with its bracket (ai-config#6921)."""
    if not minus or not plus or minus == plus:
        return False
    if cited:
        plus = [line for line in plus if not comment_only(line)]
        if not plus:
            return False
    for side, other in ((minus, plus), (plus, minus)):
        # A line that continues the paragraph on both sides was not moved to
        # or from a line start, so its opener changes nothing. A blank line
        # never takes this shortcut: where it sits decides the paragraphs.
        kept = {line for line in other[1:] if line.strip()}
        for i, line in enumerate(side):
            if i and line in kept:
                continue
            if not line.strip() or line.startswith(("    ", "\t")):
                return False
            # Two trailing spaces end even a run's last line in a hard break
            # before the unchanged line after it, so every line is checked.
            if line.endswith("  "):
                return False
            if i < len(side) - 1 and line.rstrip().endswith("\\"):
                return False
            if i and _BLOCK_START.match(line) and not (cited and citation_only(line)):
                return False
    if _opener(minus[0]) != _opener(plus[0]) or _lead_ws(minus[0]) != _lead_ws(plus[0]):
        return False
    if cited:
        return (visible_text(" ".join(minus), drop_citations=True)
                == visible_text(" ".join(plus), drop_citations=True))
    return " ".join(" ".join(minus).split()) == " ".join(" ".join(plus).split())


def split_in_place(runs: list, xref_subs: list | None = None) -> tuple[list, list, list] | None:
    """Split a file's changed runs into in-place edits and the rest.

    A deleted line and an added line of the SAME run that read the same are
    an edit in place (a hyperlink change), never a move: their head line
    numbers are returned for the caller's code and math check. Pairing
    ignores order within a run, so a reorder there passes too; a reorder is
    a move, which is infra anyway. Front matter and raw HTML blocks are not
    told apart from prose: a link edit inside one passes. Returns
    (head line numbers, unmatched added texts, unmatched deleted texts).
    An in-place line indented four spaces is a ("deep", number) entry, which
    the caller passes only where the head reads it as list text
    (list_continuation, ai-config#7055). Returns None when such a line starts
    with a tab, or shares the file with any other kind of change, which could
    have moved the list around it. With `xref_subs`, a line left over that
    differs from a deleted partner only in crossref ids pairs too, and its id
    changes are appended to `xref_subs` for xref_renames_consistent."""
    numbers, added, deleted = [], [], []
    plain = True  # every run so far only swaps lines in place

    def in_place(no, new, old):
        nonlocal plain
        plain = plain and _indent(new) == _indent(old) and _list_marker(new) == _list_marker(old)
        if not new.startswith(("    ", "\t")) and not old.startswith(("    ", "\t")):
            return no
        same = _indent(new) == _indent(old)
        return ("deep", no) if same and "\t" not in new[:_indent(new) + 1] else None

    for minus, plus in runs:
        # A list-only formatting change keeps every word; its added lines
        # still go through the caller's code and math check (pds#538).
        if list_reformat(minus, plus):
            numbers.extend(no for no, _ in plus)
            plain = False
            continue
        # A rewrap keeps the run's exact text and moves only its line breaks
        # and spacing (Ezra, 2026-12-17, ai-config#6919); its added lines
        # still go through the caller's code and math check.
        texts = [new for _, new in plus]
        if rewrap_only(minus, texts) or rewrap_only(minus, texts, cited=True):
            numbers.extend(no for no, _ in plus)
            plain = False
            continue
        # Added lint-pragma comments, with blank lines between them, render
        # nothing (ai-config#6921). A blank line could split a paragraph, so
        # such a run is handed back as a ("gap", first, last) entry, and the
        # caller passes it only where the head already breaks a block there.
        if (not minus and plus and any(comment_only(t) for t in texts)
                and all(comment_only(t) or not t.strip() for t in texts)):
            numbers.extend(no for no, t in plus if t.strip())
            if any(not t.strip() for t in texts):
                numbers.append(("gap", plus[0][0], plus[-1][0]))
            plain = False
            continue
        pending = {}
        for old in minus:
            pending.setdefault(visible_text(old), []).append(old)
        left = []
        for no, new in plus:
            key = visible_text(new)
            if pending.get(key):
                old = pending[key].pop()
                numbers.append(in_place(no, new, old))
            else:
                left.append((no, new, key))
        # A line that differs from a deleted partner only in its citations and
        # cross-references pairs in place, and so does a line that holds
        # nothing but a bracketed citation, added or deleted (ai-config#6916).
        # Added lines still go through the caller's code and math check.
        by_cite = {}
        for k, olds in pending.items():
            for old in olds:
                by_cite.setdefault(visible_text(old, drop_citations=True), []).append((k, old))
        unpaired = []
        for no, new, key in left:
            cands = by_cite.get(visible_text(new, drop_citations=True))
            if cands:
                k, old = cands.pop()
                pending[k].remove(old)
                numbers.append(in_place(no, new, old))
            elif citation_only(new):
                numbers.append(no)
                plain = False
            else:
                unpaired.append((no, new, key))
        left = unpaired
        for k in list(pending):
            kept = [old for old in pending[k] if not citation_only(old)]
            plain = plain and len(kept) == len(pending[k])
            pending[k] = kept
        by_xref = {}
        if xref_subs is not None:
            for k, olds in pending.items():
                for old in olds:
                    if _XREF.search(old):
                        by_xref.setdefault(_xref_key(k), []).append((k, old))
        for no, new, key in left:
            cands = by_xref.get(_xref_key(key)) if _XREF.search(new) else None
            if cands:
                k, old = cands.pop()
                pending[k].remove(old)
                numbers.append(in_place(no, new, old))
                xref_subs.extend(_xref_subs(k, key))
            else:
                added.append(key)
        deleted.extend(k for k, olds in pending.items() for _ in olds)
    deep = any(isinstance(n, tuple) and n[0] == "deep" for n in numbers)
    if None in numbers or (deep and (added or deleted or not plain)):
        return None
    return numbers, added, deleted


# A bullet or decimal marker, one to three spaces, then text. Pandoc's other
# markers ((a), i., #., (@x)) are not read, so a line under one denies.
_ITEM_START = re.compile(r"( *)([-*+]|[0-9]{1,9}[.)])( {1,3})(?=[^ ])")
# Read with the line's spaces dropped.
_THEMATIC_BREAK = re.compile(r"-{2,}|\*{2,}")
# A line that can open or close another block inside a list: a fence, raw
# HTML or a comment, a definition or footnote, or a line of rule characters.
_OTHER_BLOCK = re.compile(r"```|~~~|<|:|\[[^\]]*\]:|[-*_=+| ]+$")
# A TeX environment or an HTML tag that this line leaves open.
_LEFT_OPEN = re.compile(r"\\begin\b|<[^<>]*$")
# The markers CommonMark lets start a list right under a line of text.
_INTERRUPTS = re.compile(r"[ ]*(?:[-*+]|1[.)]) ")
# HTML elements whose content runs across blank lines.
_RAW_HTML = re.compile(r"<(?:pre|script|style|textarea)\b", re.IGNORECASE)


def _list_marker(line: str) -> tuple | None:
    """(marker column, text column) of the list item that `line` opens, or
    None."""
    m = _ITEM_START.match(line)
    if m is None or _THEMATIC_BREAK.fullmatch(line.replace(" ", "")):
        return None
    return len(m.group(1)), m.end()


def _opens_other_block(line: str) -> bool:
    """True when `line`, or the text after its list markers, can open a block
    or a span that a later line of the item would be inside."""
    text = line.lstrip(" ")
    if _OTHER_BLOCK.match(text) or _LEFT_OPEN.search(text):
        return True
    if text.count("`") % 2 or text.count("$") % 2:
        return True
    while (m := _ITEM_START.match(text)) is not None:
        text = text[m.end():]
        if _OTHER_BLOCK.match(text):
            return True
    return False


def _list_item_at(lines: list, blocked: set, i: int, depth: int = 0) -> bool:
    """True when line `i`, which looks like a list item, is one: the line
    above is blank or another item, its own marker is not deep enough to be
    code, and any item it nests under is one too."""
    here = _list_marker(lines[i])
    if here is None or i in blocked or depth > 20 or _opens_other_block(lines[i]):
        return False
    j = i - 1
    while j >= 0 and lines[j].strip():
        if _opens_other_block(lines[j]):
            return False
        above = _list_marker(lines[j]) if j not in blocked else None
        if above is not None and above[0] == here[0]:
            # The item before it at the same level.
            return _list_item_at(lines, blocked, j, depth + 1)
        if above is not None and above[1] == here[0] and j == i - 1:
            # The parent item, directly above.
            return bool(_INTERRUPTS.match(lines[i])) and _list_item_at(lines, blocked, j, depth + 1)
        if _indent(lines[j]) <= here[0]:
            return False
        j -= 1
    if j != i - 1:
        # Indented text directly above, under no item of this list: a
        # paragraph, which the marker line continues.
        return False
    if here[0] == 0:
        return True
    # A blank line above an indented marker: it must nest under a real item.
    return list_continuation(lines, blocked, i, depth + 1)


_OTHER_SPACE = re.compile(r"[^\S \t]|\ufeff")


def list_continuation(lines: list, blocked: set, i: int, depth: int = 0) -> bool:
    """True when line `i` (0-based) is text of a list item, at the column where
    the item's text starts, so its indentation does not make it code
    (ai-config#7055).

    Reads up from the line to the nearest item whose text column is the line's
    own indentation. Every line between must be blank or indented at least
    that far. Anything less exact is False, which denies. `blocked` holds the
    fenced code and display math lines, whose text opens no item. Pandoc reads
    a space character other than a space or a tab as text, where Python's
    `strip` and `\\s` read it as blank, so a file holding one is refused.
    So is one holding a byte order mark, which Pandoc drops from the first line."""
    column = _indent(lines[i])
    if depth == 0 and (any(_RAW_HTML.search(line) for line in lines[:i])
                       or any(_OTHER_SPACE.search(line) for line in lines)):
        return False
    for j in range(i - 1, -1, -1):
        line = lines[j]
        if not line.strip():
            continue
        if "\t" in line[:_indent(line) + 1] or "-->" in line or _opens_other_block(line):
            return False
        marker = _list_marker(line) if j not in blocked else None
        if marker is not None and marker[1] == column:
            return _list_item_at(lines, blocked, j, depth + 1)
        if _indent(line) < column:
            return False
    return False


def _load_fences():
    lib = Path(__file__).resolve().parent.parent / "scripts" / "lib" / "fences.py"
    import importlib.util
    spec = importlib.util.spec_from_file_location("_nua_fences", lib)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception:  # noqa: BLE001 -- any load failure denies, below
        return None
    return module if hasattr(module, "find_fence_spans") else None


def code_or_math_lines(text: str) -> set | None:
    """0-based indices of lines inside a fenced code block or in a paragraph
    that holds a `$$`, or None when the fences cannot be read.

    Pandoc ends no display math across a blank line, so a run of lines with no
    blank line between them holds every display that starts in it. Taking the
    whole run needs no guess about which `$$` opens and which closes. Pairing
    them once left `$$x = 1$$ {#eq-x}` open, which refused a links-only PR
    (itds#262) and read the next real display as prose. A blank line inside a
    fence does not end a run."""
    fences = _load_fences()
    if fences is None:
        return None
    try:
        fenced, unclosed, _orphans = fences.find_fence_spans(text)
    except Exception:  # noqa: BLE001 -- fail closed
        return None
    if unclosed:
        return None
    lines = set(fenced)
    run = []
    has_math = False
    for i, line in enumerate(text.split("\n") + [""]):
        if line.strip() or i in fenced:
            run.append(i)
            has_math = has_math or "$$" in line
            continue
        if has_math:
            lines.update(run)
        run = []
        has_math = False
    return lines


def _comment_blocks(lines: list) -> list | None:
    """Each multi-line comment in `lines` (one run of a diff), as a tuple of
    stripped lines from opener to closer, or None when a delimiter is unpaired
    within the run or blocks nest."""
    blocks, cur = [], None
    for line in lines:
        rest = strip_comments(line)
        opens, closes = "<!--" in rest, "-->" in rest
        if cur is None:
            if closes:
                return None
            if opens:
                cur = [line.strip()]
            continue
        if opens:
            return None
        cur.append(line.strip())
        if closes:
            blocks.append(tuple(cur))
            cur = None
    return None if cur is not None else blocks


def comment_blocks_moved_whole(runs: dict) -> bool:
    """True when the multi-line comments the diff's runs add are exactly the
    ones they delete, each block whole and line for line (ai-config#6195).
    `runs` is `change_runs` output for the files checked. Text moved out from
    between UNCHANGED delimiters is `hidden_deletions`'s job."""
    sides = []
    for pick in (lambda r: [t.strip() for t in r[0]], lambda r: [t.strip() for _, t in r[1]]):
        found = Counter()
        for rs in runs.values():
            for run in rs:
                blocks = _comment_blocks(pick(run))
                if blocks is None:
                    return False
                found.update(blocks)
        sides.append(found)
    return sides[0] == sides[1]


def _deletion_points(text: str) -> dict:
    """{path: [head line number each run of deleted lines sits before]}, for
    the files a diff changes without deleting them."""
    points, cur, new_no, gone, last = {}, None, None, set(), None
    for line in text.splitlines():
        if line.startswith("diff --git "):
            m = _DIFF_HEADER.fullmatch(line)
            cur, new_no, last = (m.group(2) if m else None), None, None
            continue
        if cur is not None and new_no is None and line.startswith("deleted file mode"):
            gone.add(cur)
        if line.startswith("@@"):
            # A hunk that keeps no new line (`+2,0`) sits AFTER its start line.
            h = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line)
            new_no, last = None, None
            if h:
                new_no = int(h.group(1)) + (1 if h.group(2) == "0" else 0)
            continue
        if cur is None or new_no is None:
            continue
        if line.startswith("-"):
            if last != new_no:
                points.setdefault(cur, []).append(new_no)
                last = new_no
        elif line.startswith("+") or line.startswith(" ") or line == "":
            new_no += 1
    return {p: v for p, v in points.items() if p not in gone}


# A fenced div or raw HTML element that can keep its content off a page.
_HIDING_DIV = re.compile(
    r"content-hidden|content-visible|\.hidden\b|when-format|unless-format|when-profile"
    r"|unless-profile|display:\s*none|\bhidden\b", re.IGNORECASE)


def _open_after(lines: list, front_matter: bool = True) -> list:
    """open_after[i]: after the first i lines, the YAML front matter (when
    `front_matter`), an HTML comment, a code fence, a fenced div that can hide
    content, or a raw `<div>` is still open."""
    comment, fence, divs, raw, out = False, None, [], 0, [False]
    fm = front_matter_len(lines) if front_matter else 0
    for n, line in enumerate(lines):
        if n < fm:
            out.append(n < fm - 1)
            continue
        s = line.strip()
        rest = strip_comments(line)
        if comment:
            comment = "-->" not in rest
        elif fence is not None:
            if s.startswith(fence) and not s[len(fence):].strip("`~").strip():
                fence = None
        elif "<!--" in rest:
            comment = "-->" not in rest[rest.rfind("<!--"):]
        else:
            m = re.match(r"(`{3,}|~{3,})", s)
            if m:
                fence = m.group(1)
            elif re.fullmatch(r":{3,}", s):
                if divs:
                    divs.pop()
            elif re.match(r":{3,}\s*\S", s):
                divs.append(bool(_HIDING_DIV.search(s)))
            raw += len(re.findall(r"<div\b", s, re.IGNORECASE))
            raw -= len(re.findall(r"</div\s*>", s, re.IGNORECASE))
            raw = max(raw, 0)
        out.append(comment or fence is not None or any(divs) or raw > 0)
    return out


def hidden_deletions(text: str, head_text) -> bool:
    """True when a run of deleted lines in a Markdown or Quarto file sat
    inside an HTML comment, a code fence, a fenced div that can hide content
    or a raw HTML `<div>`, whose delimiters stay in place, or when a file
    cannot be read: text that was hidden or code there may read as prose
    where it was added (ai-config#6195).

    A run whose every deleted line is re-added in the same run reading the
    same (a link retargeted in place, split_in_place) moves nothing out of
    hiding, so its point is skipped: a caption link retargeted inside a
    `when-format` div was denied (lds#3424). revealed_text still compares
    what each side hides, so a retargeted link that closes a comment early
    is caught there."""
    in_place = {}
    for path, runs in change_runs(text).items():
        for run in runs:
            minus, plus = run
            split = split_in_place([run]) if minus and plus else None
            if split is not None and not split[1] and not split[2]:
                in_place.setdefault(path, set()).add(plus[0][0])
    for path, points in _deletion_points(text).items():
        if is_infra_path(path) or not path.endswith((".qmd", ".md", ".Rmd")):
            continue
        points = [n for n in points if n not in in_place.get(path, ())]
        if not points:
            continue
        head = head_text(path)
        if head is None:
            return True
        # Front matter text that lands as prose is caught by revealed_text;
        # a split edits its source page's front matter as scaffolding.
        state = _open_after(head.split("\n"), front_matter=False)
        if any(state[min(max(n - 1, 0), len(state) - 1)] for n in points):
            return True
    return False


def _file_hunks(text: str) -> dict:
    """{new path: (status, [(new start, new count, old lines, new lines)])}
    for a diff, with status "new", "deleted" or "changed"."""
    out, cur, hunk = {}, None, None
    for line in text.splitlines():
        if line.startswith("diff --git "):
            m = _DIFF_HEADER.fullmatch(line)
            cur, hunk = (m.group(2) if m else None), None
            if cur is not None:
                out[cur] = ["changed", []]
            continue
        if cur is None:
            continue
        if hunk is None and line.startswith("new file mode"):
            out[cur][0] = "new"
        elif hunk is None and line.startswith("deleted file mode"):
            out[cur][0] = "deleted"
        elif line.startswith("@@"):
            h = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line)
            if not h:
                hunk = None
                continue
            hunk = (int(h.group(1)), 1 if h.group(2) is None else int(h.group(2)), [], [])
            out[cur][1].append(hunk)
        elif hunk is not None and line.startswith(("-", "+", " ")) or (hunk is not None and line == ""):
            body = line[1:] if line else ""
            if line.startswith("-"):
                hunk[2].append((body, True))
            elif line.startswith("+"):
                hunk[3].append((body, True))
            else:
                hunk[2].append((body, False))
                hunk[3].append((body, False))
    return {p: (s, h) for p, (s, h) in out.items()}


# A path a line names: an include target, or an entry in a table of files.
_PATH_TOKEN = re.compile(r"[\w./*-]+\.(?:qmd|Rmd|md)")


def _root_prefix(pre: str, page: str, self_link) -> bool:
    """True when `pre`, written in file `page` in front of a path from the
    repository root, leads to that root: nothing (in a file at the root), a
    leading `/`, the repository's link to its own root (`mds/` in mds), or
    `../` steps back up to the root."""
    if pre == "":
        return "/" not in page
    if pre == "/":
        return True
    if self_link and pre == f"{self_link}/" * (len(pre) // (len(self_link) + 1)):
        return True
    if not re.fullmatch(r"(?:\.\./)+", pre):
        return False
    # Repository paths use `/` on every platform, hence posixpath.
    return posixpath.normpath(posixpath.join(posixpath.dirname(page), pre)) == "."


def _repoint(line: str, path: str, renames: dict, self_link=None) -> str:
    """`line`, from file `path`, with each path it names that leads to a
    renamed file (a key of `renames`) rewritten to name that file's new path,
    written from the same root prefix. A glob (`_sec-*.qmd`) is rewritten when
    the renamed files it matches all sit in its own directory and all moved to
    one directory (ai-config#6274)."""
    if not renames:
        return line

    def sub(m):
        tok = m.group(0)
        for cut in [0] + [i + 1 for i, c in enumerate(tok) if c == "/"]:
            pre, rest = tok[:cut], tok[cut:]
            if not _root_prefix(pre, path, self_link):
                continue
            if "*" not in rest:
                if rest in renames:
                    return pre + renames[rest]
                continue
            folder = os.path.dirname(rest)
            if "*" in folder or "?" in rest or "[" in rest:
                continue
            hits = [o for o in renames if os.path.dirname(o) == folder
                    and fnmatch.fnmatchcase(os.path.basename(o), os.path.basename(rest))]
            dirs = {os.path.dirname(renames[o]) for o in hits}
            if hits and len(dirs) == 1:
                d = dirs.pop()
                return pre + (d + "/" if d else "") + os.path.basename(rest)
        return tok
    return _PATH_TOKEN.sub(sub, line)


def _reorg_renames(text: str, self_link=None) -> dict:
    """{old path: new path} for the files a diff moves: git's renames, and each
    deleted file paired with a new file of the same name whose lines equal the
    deleted file's lines with the paths they name repointed through the moves
    found so far (a file whose include lines name moved files is no 100%
    rename to git) (ai-config#6274)."""
    renames = {}
    for line in text.splitlines():
        m = _DIFF_HEADER.fullmatch(line) if line.startswith("diff --git ") else None
        if m and m.group(1) != m.group(2):
            renames[m.group(1)] = m.group(2)
    hunks = _file_hunks(text)
    gone = {p: [b for h in hs for b, _ in h[2]] for p, (s, hs) in hunks.items() if s == "deleted"}
    born = {p: [b for h in hs for b, _ in h[3]] for p, (s, hs) in hunks.items() if s == "new"}
    changed = True
    while changed:
        changed = False
        taken = set(renames.values())
        for old in sorted(gone):
            if old in renames:
                continue
            for new in sorted(born):
                if new in taken or os.path.basename(new) != os.path.basename(old):
                    continue
                renames[old] = new
                if [_repoint(x, old, renames, self_link) for x in gone[old]] == born[new]:
                    changed = True
                    taken.add(new)
                    break
                del renames[old]
    return renames


def _sides(status: str, hunks: list, head: list) -> tuple | None:
    """(base lines, changed base indices, changed head indices) for one file,
    the base rebuilt from its head and its hunks; None when they disagree."""
    if status == "deleted":
        base = [t for h in hunks for t, _ in h[2]]
        return base, set(range(len(base))), set()
    if status == "new":
        new = [t for h in hunks for t, _ in h[3]]
        body = head[:-1] if head and head[-1] == "" else head
        return ([], set(), set(range(len(new)))) if body == new else None
    base, gone, came, pos = [], set(), set(), 0
    for start, count, old, new in hunks:
        s = start if count == 0 else start - 1
        if s < pos or s + count > len(head):
            return None
        base.extend(head[pos:s])
        for i, (t, changed) in enumerate(new):
            if changed:
                came.add(s + i)
            if head[s + i] != t:
                return None
        for t, changed in old:
            if changed:
                gone.add(len(base))
            base.append(t)
        pos = s + count
    base.extend(head[pos:])
    return base, gone, came


def _text_of(path: str, status: str, head_text) -> list | None:
    if status == "deleted":
        return []
    head = head_text(path)
    return None if head is None else head.split("\n")


def _code_mask(lines: list) -> list:
    """mask[j]: line j is inside the YAML front matter, an HTML comment or a
    code fence (its closer included), where a `# comment` or a `:::` is not
    a heading or a div delimiter. Raw `<pre>`, `<script>`, `<style>` and
    `<textarea>` blocks count too (round-15 review). Hiding divs are left
    out: their own delimiters still nest."""
    fm = front_matter_len(lines)
    comment, fence, raw, out = False, None, None, []
    for n, line in enumerate(lines):
        if n < fm:
            out.append(True)
            continue
        s = line.strip()
        rest = strip_comments(line)
        if comment:
            out.append(True)
            comment = "-->" not in rest
        elif fence is not None:
            out.append(True)
            if s.startswith(fence) and not s[len(fence):].strip("`~").strip():
                fence = None
        elif raw is not None:
            out.append(True)
            if re.search(rf"</{raw}\s*>", s, re.IGNORECASE):
                raw = None
        else:
            out.append(False)
            tag = re.match(r"<(pre|script|style|textarea)\b", s, re.IGNORECASE)
            if "<!--" in rest:
                comment = "-->" not in rest[rest.rfind("<!--"):]
            elif tag:
                name = tag.group(1).lower()
                if not re.search(rf"</{name}\s*>", s, re.IGNORECASE):
                    raw = name
            else:
                m = re.match(r"(`{3,}|~{3,})", s)
                if m:
                    fence = m.group(1)
    return out


def _label_body(lines: list, i: int, opened: list) -> tuple:
    """What the label on line `i` cites, as visible lines with crossref ids
    read by type: a div's lines to its closer, a heading's lines to the next
    heading of its level or above, or else the labelled line and the next
    visible one. An unchanged line, such as a div title, can sit between a
    label and the body it names, so the whole body is compared. `opened` is
    _code_mask(lines): a `# comment` or `:::` inside a code fence, comment
    or front matter ends nothing (round-12 review of ai-config#6196)."""
    s = lines[i].strip()
    div = re.match(r":{3,}\s*\S", s)
    if not div and not re.match(r"(#+)\s", s):
        return _label_block(lines, i)
    # One rule for both: the span _label_span reads, less a div's closer.
    # No cap: a truncated body would hide a swap below the cut.
    _, hi = _label_span(lines, i, opened)
    if div and hi > i and re.fullmatch(r":{3,}", lines[hi].strip()):
        hi -= 1
    out = [_xref_key(visible_text(lines[i]).strip())]
    for j in range(i + 1, hi + 1):
        key = visible_text(lines[j]).strip()
        if key:
            out.append(_xref_key(key))
    return tuple(out)


def _label_block(lines: list, i: int) -> tuple:
    """For a label on neither a div opener nor a heading (a `$$ {#eq-x}`
    closer, a `: Caption {#tbl-x}` line, an image or code-cell line): the
    blank-line block holding it, which holds an equation's math, and for a
    caption the block on each side of it too, which holds a table's rows; a
    caption can lead or follow its table across one blank line. The next
    visible line after the block is included as well."""
    def edge(j, step):
        while 0 <= j + step < len(lines) and lines[j + step].strip():
            j += step
        return j

    def skip_blank(j, step):
        while 0 <= j < len(lines) and not lines[j].strip():
            j += step
        return j

    lo, hi = edge(i, -1), edge(i, 1)
    if re.match(r"(:|Table:)\s", lines[i].strip()):
        # The caption's table: the one just above it when there is one, else
        # the one just below.
        up = skip_blank(lo - 1, -1)
        down = skip_blank(hi + 1, 1)
        if up >= 0 and re.match(r"[|+]", lines[up].strip()):
            lo = edge(up, -1)
        elif down < len(lines):
            hi = edge(down, 1)
    out = [_xref_key(visible_text(lines[i]).strip())]
    out += [_xref_key(visible_text(lines[j]).strip()) for j in range(lo, hi + 1) if j != i]
    nxt = skip_blank(hi + 1, 1)
    if nxt < len(lines):
        out.append(_xref_key(visible_text(lines[nxt]).strip()))
    return tuple(k for n, k in enumerate(out) if k or n == 0)


def _label_span(lines: list, i: int, opened: list) -> tuple:
    """The line range (lo, hi), inclusive, that the label on line `i` cites,
    by the same rules as _label_body: a div to its closer, a heading to the
    line before the next heading of its level or above, or else the
    _label_block range through its next visible line.

    A heading's section ends only at a heading at its own div depth: a
    callout's `## Tip` title, or a heading inside a hiding or raw `<div>`,
    does not end it (round-13 review of ai-config#6196). Every doubt widens
    the span rather than shortening it, since a short span leaves lines with
    no owner and can hide a swap."""
    s = lines[i].strip()
    heading = re.match(r"(#+)\s", s)
    depth = 1 if re.match(r":{3,}\s*\S", s) else 0
    if depth or heading:
        nest = 0
        for j in range(i + 1, len(lines)):
            t = "" if opened[j] else lines[j].strip()
            if depth:
                if re.fullmatch(r":{3,}", t):
                    depth -= 1
                    if not depth:
                        return i, j
                elif re.match(r":{3,}\s*\S", t):
                    depth += 1
                continue
            if re.fullmatch(r":{3,}", t):
                nest -= 1
            elif re.match(r":{3,}\s*\S", t):
                nest += 1
            if re.match(r"</?div\b", t, re.IGNORECASE):
                # Raw HTML block lines only: a `</div>` in prose or inline
                # code closes nothing (round-14 review).
                nest += len(re.findall(r"<div\b", t, re.IGNORECASE))
                nest -= len(re.findall(r"</div\s*>", t, re.IGNORECASE))
            # A closer with no opener in the section never ends it: a span
            # may only run long, never stop short and leave lines unowned.
            nest = max(nest, 0)
            # An ATX heading has at most three leading spaces; four or more
            # make an indented code line (round-15 review).
            m = None if opened[j] else re.match(r" {0,3}(#+)\s", lines[j])
            if not nest and m and len(m.group(1)) <= len(heading.group(1)):
                return i, j - 1
        return i, len(lines) - 1

    def edge(j, step):
        while 0 <= j + step < len(lines) and lines[j + step].strip():
            j += step
        return j

    def skip_blank(j, step):
        while 0 <= j < len(lines) and not lines[j].strip():
            j += step
        return j

    lo, hi = edge(i, -1), edge(i, 1)
    if re.match(r"(:|Table:)\s", s):
        up = skip_blank(lo - 1, -1)
        down = skip_blank(hi + 1, 1)
        if up >= 0 and re.match(r"[|+]", lines[up].strip()):
            lo = edge(up, -1)
        elif down < len(lines):
            hi = edge(down, 1)
    nxt = skip_blank(hi + 1, 1)
    return lo, min(nxt, len(lines) - 1)


def _owners(spans: list, i: int) -> set:
    """The innermost containers holding line `i`: those of the smallest
    span in `spans` (container, lo, hi) that encloses it, ties all kept."""
    best, out = None, set()
    for c, lo, hi in spans:
        if lo <= i <= hi:
            size = hi - lo
            if best is None or size < best:
                best, out = size, {c}
            elif size == best:
                out.add(c)
    return out


def _swapped(events: tuple, present: tuple, moved: tuple) -> bool:
    """True when two containers that exist on both sides, each a label's body
    or an included subfile (`_name.qmd`), exchange moved lines: each gains a
    line the other loses, or three or more rotate them in a cycle. That
    swaps what kept labels cite, so every
    reference to them names the other content. A one-way move between them
    is a reorg and passes (Ezra, 2026-11-29: "pure reorg PRs like 3374 count
    as infra").

    `events[0]` maps each deleted line's key to a count of the containers it
    was deleted from, and `events[1]` each added line's key to a count of
    the containers it was added to. A line counts only for its innermost container, the
    smallest span enclosing that line's own position. Counting it for every
    enclosing label let a labelled subsection moved whole between labelled
    chapters read as its parents trading lines (round-10 review), and
    deciding ownership by text rather than position let a copy of the
    statement in a smaller label elsewhere hide a swap (round 11).

    Each event is a count, and a container trades a key only by its net
    change: one that loses and gains the same key has kept it, as a div moved
    whole to another file loses and regains its own opener. Keys keep their
    ids: read with ids generalized (`:::{#<rem>}`), every remark moved read
    as trading openers with every other (mds#895, ai-config#6202), and under
    net counts two lines that differ only in the ids they cite would cancel,
    letting two labels swap them (round-1 review of #6206).

    A slide break is left out: it cites nothing, and a subfile split moves
    the ones between divs into the pieces while each page that includes
    them gains its own, which read as every container trading slide breaks
    with every other (mds#895)."""
    deleted = {k for k in moved[0] if re.search(r"\w", k) and not _is_separator(k)}
    added = {k for k in moved[1] if re.search(r"\w", k) and not _is_separator(k)}
    kept = present[0] & present[1]
    succ = {}
    for k in deleted & added:
        net = Counter(events[1].get(k, Counter()))
        net.subtract(events[0].get(k, Counter()))
        losers = [c for c, n in net.items() if n < 0 and c in kept]
        gainers = [c for c, n in net.items() if n > 0 and c in kept]
        for y in losers:
            succ.setdefault(y, set()).update(gainers)
    return _has_cycle(succ)


def _has_cycle(succ: dict) -> bool:
    """True when the directed graph `succ` (node -> set of successors) has a
    cycle of any length. A rotation of moved lines among three or more
    containers is a cycle with no pair of opposite edges, so checking only
    pairs let it through (round-9 review of ai-config#6196)."""
    state = {}
    for root in succ:
        if root in state:
            continue
        state[root] = 1
        stack = [(root, iter(succ.get(root, ())))]
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[node] = 2
                stack.pop()
            elif state.get(nxt) == 1:
                return True
            elif nxt not in state:
                state[nxt] = 1
                stack.append((nxt, iter(succ.get(nxt, ()))))
    return False


def revealed_text(*diffs, self_link=None) -> bool:
    """True when a Markdown or Quarto line that was hidden or code at base (in
    a comment, a code fence, a hiding div or a raw `<div>`) reads as prose at
    head, counted over all the files of every (diff text, head_text) pair in
    `diffs` together, or when a file cannot be read. Moving a delimiter past
    the text it hid changes no text line, so only the two sides' states show
    it (ai-config#6195). Also True when a label (`{#id}`) on a changed line is
    followed by a different line than it was, read by content: a label moved
    or swapped alone, or renamed (by the in-place pairing of
    xref_renames_consistent) onto another div, changes which content a
    reference cites (ai-config#6197). The base side is read with the paths its
    lines name repointed through the files the diff moves, so a label whose
    include line now names the moved file cites what it did (ai-config#6274)."""
    seen = {"base_vis": Counter(), "base_hid": Counter(), "head_vis": Counter()}
    after = ({}, {})
    # The containers (labels, subfiles) on each side, and for each changed
    # line the innermost container at its position: lines traded between
    # labels that stay (two results' statements swapped under fixed labels)
    # change what those labels cite.
    events = ({}, {})
    present = (set(), set())
    moved = (Counter(), Counter())
    renames = {}
    for text, _head in diffs:
        subs = []
        for runs in change_runs(text).values():
            split_in_place(runs, subs)
        renames.update({old: new for (sig, old), (_, new) in subs if sig == "#"})
    files = []
    for text, head_text in diffs:
        moves = _reorg_renames(text, self_link)
        olds = {new: old for old, new in moves.items()}
        files += [(path, entry, head_text, moves, olds.get(path, path))
                  for path, entry in _file_hunks(text).items()]
    for path, (status, hunks), head_text, moves, old_path in files:
        if is_infra_path(path) or not path.endswith((".qmd", ".md", ".Rmd")):
            continue
        head = _text_of(path, status, head_text)
        if head is None:
            return True
        sides = _sides(status, hunks, head)
        if sides is None:
            return True
        base, gone, came = sides
        base = [_repoint(x, old_path, moves, self_link) for x in base]
        for side, (lines, vis, hid, changed) in enumerate(
                ((base, "base_vis", "base_hid", gone), (head, "head_vis", None, came))):
            state = _open_after(lines)
            spans = []
            mask = _code_mask(lines)
            for i, line in enumerate(lines):
                for label in re.findall(r"\{#([\w:.-]+)", line):
                    if i in changed:
                        # Heading levels are read off, since relevel_headings
                        # lets a heading and its subheadings shift together;
                        # a shift that moves a section's end changes the text
                        # its body holds, which still differs here.
                        body = _label_body(lines, i, mask)
                        body = tuple((h[1] if (h := _heading(x)) else x) if isinstance(x, str) else x
                                     for x in body)
                        after[side].setdefault(label, set()).add(body)
                    present[side].add(label)
                    spans.append((label, *_label_span(lines, i, mask)))
            if Path(path).name.startswith("_"):
                # An included subfile holds what its parent's label cites.
                # A moved file is the same container at its new path.
                key = ("file", moves.get(path, path) if side == 0 else path)
                present[side].add(key)
                spans.append((key, 0, max(len(lines) - 1, 0)))
            keys = Counter()
            for i in changed:
                # Ids kept: lines that differ only in the ids they cite are
                # different content, so two labels trading them is a swap
                # (round-1 review of #6206).
                key = visible_text(lines[i]).strip()
                keys[key] += 1
                if re.search(r"\w", key):
                    events[side].setdefault(key, Counter()).update(_owners(spans, i))
            moved[side].update(keys)
            for i, line in enumerate(lines):
                key = visible_text(line).strip()
                # A heading may change level as it moves (relevel_headings), so
                # a hidden `## x` counts against a visible `# x`.
                h = _heading(key)
                key = h[1] if h else key
                # A delimiter with no word (`:::`, a fence) shows nothing itself;
                # what it reveals is the lines it no longer encloses.
                if not re.search(r"\w", key):
                    continue
                if state[i] or state[i + 1]:
                    if hid:
                        seen[hid][key] += 1
                else:
                    seen[vis][key] += 1
    if any(after[0][k] != after[1][k] for k in after[0].keys() & after[1].keys()):
        return True
    if any(after[0].get(old) != after[1].get(new) for old, new in renames.items()):
        return True
    if _swapped(events, present, moved):
        return True
    return any(n > seen["base_vis"][k] and seen["base_hid"][k]
               for k, n in seen["head_vis"].items())


def _yaml_parents(lines: list) -> list:
    """For each line of a YAML file, the keys of the lines it nests under."""
    out, stack = [], []
    for line in lines:
        body = line.lstrip(" ")
        if not body.strip() or body.startswith("#"):
            out.append(tuple(k for _, k in stack))
            continue
        indent = len(line) - len(body)
        item = body.startswith("- ")
        if item:
            indent += 2
            body = body[2:]
        while stack and stack[-1][0] >= indent:
            stack.pop()
        out.append(tuple(k for _, k in stack))
        m = re.match(r"([\w.-]+):", body)
        if m:
            stack.append((indent, m.group(1)))
    return out


def yaml_moves_keep_parents(text: str, head_text) -> bool:
    """True when every line a YAML config deletes and adds again sits under
    the same keys on both sides: a reorder within a list, never a move from
    `render:` to `resources:` (ai-config#6198). False when a file cannot be
    read."""
    for path, (status, hunks) in _file_hunks(text).items():
        if is_infra_path(path) or not path.endswith((".yml", ".yaml")):
            continue
        head = _text_of(path, status, head_text)
        if head is None:
            return False
        sides = _sides(status, hunks, head)
        if sides is None:
            return False
        base, gone, came = sides
        bp, hp = _yaml_parents(base), _yaml_parents(head)
        was, now = {}, {}
        for i in gone:
            was.setdefault(base[i].strip(), set()).add(bp[i])
        for i in came:
            now.setdefault(head[i].strip(), set()).add(hp[i])
        if any(k in was and now[k] != was[k] for k in now):
            return False
    return True


# --- A page split's scaffolding counts as part of the move (ai-config#6195) --
#
# Ezra, 2026-11-28, of lds#3355 (the SVM page split): "this kind of reorg
# counts as infra". Splitting a page moves its content and also adds lines
# that move nothing. When a PR adds a new `.qmd` page and moves lines from an
# existing page (a source) onto it, these are dropped before the move check,
# each only in a shape that carries no new words for a reader. Every kind is
# an allowlist (the second adversarial review of ai-config#6196 broke each
# denylist the first version had):
#   - a new page's front matter lines: a plain `title` of at most
#     TITLE_MAX_WORDS words, each from a moved heading or the old page's
#     title, a line matching _FM_ALLOWED (format and output
#     keys, engine, resources), or a line that stands in a source page's front
#     matter;
#   - its preamble, before its first heading: `{r}`, `{python}` or `{julia}`
#     chunks with `#| include: false` whose other lines match _SETUP_LINE
#     (library, import, literal py_require, file and label options), or whose
#     every line stands on a source page, and a `Source` callout whose opener
#     equals a source page's and whose words stand, in order, in that callout;
#   - a closing references section (`# References`, `::: {#refs}`, `:::`);
#   - short lines (blank, a fence, a div marker) that stand on a source page;
#   - `_quarto*.yml` entries naming a new page, and `text:` equal to its title;
#   - a new `moved-anchors-*.html` stub whose every line matches the redirect
#     template in _STUB_LINES, jumping only to a new page, loaded by a source
#     page's `include-in-header: <path>` line naming that file, which is
#     dropped too, with the `html: default` it opens up to `html:`;
#   - one pointer block on a source page: at most one heading of at most
#     TITLE_MAX_WORDS + 4 words, len(new pages) + 2 prose lines and
#     POINTER_MAX_WORDS words per new page, each from _POINTER_VOCAB or a
#     moved heading, no shortcode, and prose that links every new page outside
#     comments and code.
# Every new page must still hold a moved line; everything else must still be
# a move, so a rewrite of moved code is an edit.
POINTER_EXTRA_LINES = 2
PREAMBLE_MAX_LINES = 80
_REDIRECT_STUB = re.compile(r"(?:.+/)?moved-anchors-[\w.-]+\.html")
_QUARTO_CONFIG = re.compile(r"(?:.+/)?_quarto(?:-[\w-]+)?\.ya?ml")
_NAV_ENTRY = re.compile(r"(?:-\s+)?(?:(href|file|text):\s+)?([\"']?)(.+?)\2")
# Front matter lines a new page may add, block style only (no flow mapping,
# no block scalar): output plumbing, never words a reader sees. A title is
# words, and is bounded by TITLE_MAX_WORDS.
_FM_ALLOWED = tuple(re.compile(p) for p in (
    r"---|\.\.\.",
    r"format:",
    r"\s+(?:html|revealjs|pdf|docx)(?::|: default)",
    r"\s+output-file: [\w.-]+",
    r"\s+shift-heading-level-by: -?\d",
    r"engine: (?:knitr|jupyter)",
    r"resources:",
    # A listed file stays inside the repo: no `..` segment, so a page cannot
    # publish a private file from above its own directory.
    r"\s+- (?!.*\.\.)[\w./-]+",
))
TITLE_MAX_WORDS = 8
_TITLE = re.compile(r"title: (?:\"([^\"|>{}\[\]]+)\"|'([^'|>{}\[\]]+)'|([^\"'|>{}\[\]#][^|>{}\[\]#]*))")
# A setup chunk renders nothing: `include: false`, and besides options that
# name a file or label, only library, import and py_require lines.
_CHUNK_OPEN = re.compile(r"```+\s*\{(?:r|python|julia)\}\s*")
_SETUP_LINE = re.compile(
    r"#\| include: false|#\| (?:file|label): [\w./-]+|library\([\w.]+\)"
    r"|import [\w.]+(?: as \w+)?|py_require\(\"[\w.=<>-]+\"(?:, ?\"[\w.=<>-]+\")*\)")
# The one script a redirect stub may hold, line by line: a list of ids per
# new page, and a jump to the page that holds the id in the address.
_STUB_LINES = tuple(re.compile(p) for p in (
    r"<script>", r"</script>", r"//.*", r"\(function \(\) \{", r"\}\)\(\);",
    r"var id = decodeURIComponent\(location\.hash\.slice\(1\)\);", r"if \(!id\) return;",
    r"var [A-Za-z_]\w* = \[", r"\];", r"\"[\w:.-]+\",?",
    r"if \([A-Za-z_]\w*\.indexOf\(id\) !== -1\) \{", r"return;", r"\}",
    r"location\.replace\(\"([\w./-]+\.html)\" \+ location\.hash\);",
))
POINTER_MAX_WORDS = 25
# The words a pointer or a new page's title may use: the words of the headings
# the split moves and of the old page's title, and for a pointer these few
# words that say where the content went. A number or any other word is new
# content (the third adversarial review of ai-config#6196 had a pointer state
# "The HW3 Q2 answer is C = 10").
_POINTER_VOCAB = frozenset((
    "see also the a an and of on in to for from is are now has have its this "
    "that these those page pages section sections chapter chapters covers cover "
    "covered moved move lives live continues continued more details detail "
    "further here there which where next other part parts topic topics read "
    "rest material content notes own separate split out").split())


def _tokens(text: str) -> list:
    return [t.lower() for t in re.findall(r"[^\W_]+", text)]


def _known(token: str, words: set) -> bool:
    return (token in words or token.rstrip("s") in words or f"{token}s" in words)


def new_files(text: str) -> set:
    """The paths a diff adds as new files."""
    out, cur = set(), None
    for line in text.splitlines():
        if line.startswith("diff --git "):
            m = _DIFF_HEADER.fullmatch(line)
            cur = m.group(2) if m else None
        elif cur is not None and line.startswith("new file mode "):
            out.add(cur)
    return out


def front_matter_len(lines: list) -> int:
    """How many leading lines a YAML front matter block takes, or 0."""
    if not lines or lines[0].strip() != "---":
        return 0
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            return i + 1
    return 0


def front_matter_title(lines: list) -> str | None:
    for line in lines[1:max(front_matter_len(lines) - 1, 1)]:
        if line.startswith("title:"):
            value = line[len("title:"):].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            return value or None
    return None


def _fenced(lines: list) -> set | None:
    fences = _load_fences()
    if fences is None:
        return None
    try:
        fenced, unclosed, _orphans = fences.find_fence_spans("\n".join(lines))
    except Exception:  # noqa: BLE001 -- fail closed
        return None
    return None if unclosed else set(fenced)


def _words(lines: list) -> str:
    """The reader-visible words of `lines`, joined with single spaces."""
    return " ".join(" ".join(visible_text(t).split()) for t in lines if visible_text(t).strip())


def source_callout(lines: list) -> tuple | None:
    """(opener line, words of the body) of a page's `Source` callout, or None."""
    for i, line in enumerate(lines):
        nxt = next((t for t in lines[i + 1:] if t.strip()), "")
        if (re.fullmatch(r":{3,}\s*\{\.callout-[\w-]+[^}]*\}\s*", line)
                and re.fullmatch(r"#{1,6} Source\s*", nxt)):
            j = i + 1
            while j < len(lines) and not lines[j].startswith(":::"):
                j += 1
            body = [t for t in lines[i + 1:j] if not re.fullmatch(r"#{1,6} Source\s*", t)]
            return line.strip(), _words(body)
    return None


def _setup_chunk(chunk: list, copies: set) -> bool:
    """A preamble chunk that renders nothing new: an R, Python or Julia chunk
    with `#| include: false` whose other lines name a file or label or load a
    package, or one whose every line already stands on a source page."""
    if not _CHUNK_OPEN.fullmatch(chunk[0].strip()) or chunk[-1].strip("`").strip():
        return False
    body = [t.strip() for t in chunk[1:-1] if t.strip()]
    if body and all(t in copies for t in body):
        return True
    return "#| include: false" in body and all(_SETUP_LINE.fullmatch(t) for t in body)


def _title_ok(line: str, known: set) -> bool:
    m = _TITLE.fullmatch(line.rstrip())
    if not m:
        return False
    value = next(g for g in m.groups() if g is not None)
    return (len(value.split()) <= TITLE_MAX_WORDS
            and all(_known(t, known) for t in _tokens(value)))


def page_scaffolding(lines: list, fm_allowed: set, callouts: set, copies: set,
                     known: frozenset = frozenset()) -> list:
    """The scaffolding lines of a new page (ai-config#6195); see the comment
    above TITLE_MAX_WORDS. `fm_allowed` holds the stripped front matter lines
    of the source pages, `callouts` their Source callouts, `copies` the
    stripped lines that stand or stood on them, and `known` the words a title
    may use."""
    fm = front_matter_len(lines)
    out = []
    for line in lines[:fm]:
        if (line.strip() in fm_allowed or _title_ok(line, known)
                or any(p.fullmatch(line.rstrip()) for p in _FM_ALLOWED)):
            out.append(line)
    fenced = _fenced(lines)
    if fenced is None:
        return out
    preamble, i = [], fm
    while i < len(lines):
        line = lines[i]
        if i not in fenced and line.startswith("#"):
            break
        if not line.strip():
            preamble.append(line)
            i += 1
            continue
        if i in fenced:
            j = i
            while j + 1 < len(lines) and j + 1 in fenced:
                j += 1
            chunk = lines[i:j + 1]
            # A chunk that is not setup stays in the move check, where it
            # denies unless it moved.
            if _setup_chunk(chunk, copies):
                preamble.extend(chunk)
            i = j + 1
            continue
        nxt = next((t for t in lines[i + 1:] if t.strip()), "")
        if (re.fullmatch(r":{3,}\s*\{\.callout-[\w-]+[^}]*\}\s*", line)
                and re.fullmatch(r"#{1,6} Source\s*", nxt)):
            j = i + 1
            while j < len(lines) and not lines[j].startswith(":::"):
                j += 1
            if j >= len(lines) or not re.fullmatch(r":{3,}\s*", lines[j]):
                return out + _references_tail(lines)
            # The opener must be a source page's, and the words must stand, in
            # order, in that callout: trimming the old credit adds no words.
            mine = source_callout(lines[i:j + 1])
            if mine and mine[1] and any(mine[0] == o and mine[1] in w for o, w in callouts):
                preamble.extend(lines[i:j + 1])
            i = j + 1
            continue
        return out + _references_tail(lines)
    if sum(1 for t in preamble if t.strip()) <= PREAMBLE_MAX_LINES:
        out.extend(preamble)
    return out + _references_tail(lines)


def _references_tail(lines: list) -> list:
    tail = [t for t in lines if t.strip()][-3:]
    if (len(tail) == 3 and re.fullmatch(r"# References(?: \{[^}]*\})?\s*", tail[0])
            and re.fullmatch(r":::\s*\{#refs\}\s*", tail[1])
            and re.fullmatch(r":::\s*", tail[2])):
        return tail
    return []


def _take(items: list, value) -> bool:
    """Remove one `value` from `items`; False when there is none."""
    try:
        items.remove(value)
    except ValueError:
        return False
    return True


def _relative(path: str, frm: str) -> str:
    # Repo-relative paths from a diff, never a filesystem self-path, so the
    # parts are compared as text by hand.
    here = [d for d in frm.split("/")[:-1] if d]
    there = [d for d in path.split("/") if d]
    k = 0
    while k < len(here) and k < len(there) - 1 and here[k] == there[k]:
        k += 1
    return "/".join([".."] * (len(here) - k) + there[k:])


def _repo_join(frm: str, ref: str) -> str | None:
    """`ref`, written in repo file `frm`, as a repo-relative path, or None
    when it climbs above the repo root."""
    parts = [d for d in frm.split("/")[:-1] if d]
    for d in ref.split("/"):
        if d == "..":
            if not parts:
                return None
            parts.pop()
        elif d and d != ".":
            parts.append(d)
    return "/".join(parts)


def _prose_view(line: str) -> str:
    """`line` outside code spans and with HTML comments dropped."""
    return "".join(seg for prose, seg in _split_code_spans(strip_comments(line)) if prose)


# Quarto strips the quotes off a quoted shortcode argument, so
# `{{< include "a/_b.qmd" >}}` loads `a/_b.qmd` (round-1 review of #6206).
_INCLUDE_LINE = re.compile(r"""\{\{<\s*include\s+(?:"([^"\n]+)"|'([^'\n]+)'|([^\s"']+?))\s*>\}\}""")


def _include_ref(line: str) -> str | None:
    """The path of an include shortcode standing alone on `line`, or None."""
    m = _INCLUDE_LINE.fullmatch(line.strip())
    return next((g for g in m.groups() if g), None) if m else None


def _may_include(line: str, names: set) -> bool:
    """True when `line` names one of `names` and is not an include shortcode
    standing alone: the guard cannot tell what such a line loads (a knitr
    `child` option, an inline include, a notebook cell's JSON string), so the
    caller denies. A prose mention denies too, which only costs a typed line
    (round 3 of #6206)."""
    return _include_ref(line) is None and any(n in line for n in names)


def _split_include(frm: str, line: str, wanted: set, self_link: str | None = None) -> str | None:
    """The one subfile in `wanted` that `line`, an include shortcode alone on
    its line in repo file `frm`, can load, or None.

    Quarto reads an include's path from the page it renders, which for a
    subfile the guard cannot know, so the path is tried from `frm`'s
    directory and from the repo root. A leading directory is dropped only
    when it is `self_link`, a directory the caller read as a link to the
    repo root (mds writes `mds/_subfiles/...` through `mds -> .`)."""
    ref = _include_ref(line)
    if ref is None:
        return None
    refs = [ref]
    if self_link and ref.startswith(self_link + "/"):
        refs.append(ref[len(self_link) + 1:])
    hits = set()
    for r in refs:
        for cand in (_repo_join(frm, r), _repo_join("x", r)):
            if cand in wanted and os.path.basename(cand).startswith("_"):
                hits.add(cand)
    return hits.pop() if len(hits) == 1 else None


def _tail_deletion(text: str, path: str) -> list | None:
    """The lines a diff deletes from the end of `path`, in order, when that is
    all it does to `path` (one block of deleted lines that reaches the end of
    the file, and no added line), else None."""
    cur, body = None, []
    for line in text.splitlines():
        if line.startswith("diff --git "):
            m = _DIFF_HEADER.fullmatch(line)
            cur = m.group(2) if m else None
            continue
        if cur == path and not line.startswith("\\"):
            body.append(line)
    hunks, h = [], None
    for line in body:
        if line.startswith("@@"):
            h = []
            hunks.append(h)
        elif h is not None:
            h.append(line)
    if len(hunks) != 1:
        return None
    lines = hunks[0]
    first = next((k for k, t in enumerate(lines) if t.startswith("-")), None)
    if first is None or any(t.startswith("+") for t in lines):
        return None
    tail = lines[first:]
    if not all(t.startswith("-") for t in tail):
        return None
    return [t[1:] for t in tail]


_SEPARATOR = re.compile(r"\{\{<\s*slidebreak\s*>\}\}")


def _is_separator(line: str) -> bool:
    """A blank line or a slide break: what stands between a split's pieces."""
    t = line.strip()
    return not t or bool(_SEPARATOR.fullmatch(t))


def _pieces_after_include(f, head, plus, s, tails, page_lines, new,
        self_link=None) -> tuple | None:
    """(added lines, breaks between the pieces, the anchor's line index) for
    one run in repo file `f` that loads, right after its unchanged include of
    `s`, the subfiles split off the end of `s`, in the order they stood in
    `s` (ai-config#6202), or None."""
    k = plus[0][0] - 2
    # Git may slide the added block past a separator that stood after `s`.
    while k >= 0 and _is_separator(head[k]):
        k -= 1
    if k < 0 or _split_include(f, head[k], {s}, self_link) != s:
        return None
    # Each piece is written as the anchor's sibling, so whichever page renders
    # `f`, it loads the file beside the one the anchor loads.
    anchor = _include_ref(head[k])
    base = anchor[:anchor.rfind("/") + 1]
    home = s[:s.rfind("/") + 1]
    pieces = []
    for _, line in plus:
        if _is_separator(line):
            continue
        ref = _include_ref(line) or ""
        name = ref[len(base):] if ref.startswith(base) else ""
        # A piece is a subfile (`_name.qmd`), which Quarto never renders as
        # a page of its own.
        if not name.startswith("_") or "/" in name or home + name not in new:
            return None
        pieces.append(home + name)
    # The tail of `s` is the pieces' lines, whole and in this order, with
    # only blank lines and slide breaks between and around them.
    tail = [visible_text(t) for t in tails[s]]
    i, tail_gaps = 0, []
    for p in pieces:
        gap = []
        while i < len(tail) and _is_separator(tail[i]):
            gap.append(tail[i])
            i += 1
        tail_gaps.append(gap)
        body = [visible_text(t) for t in page_lines.get(p, [])]
        if not body or tail[i:i + len(body)] != body:
            return None
        i += len(body)
    rest = tail[i:]
    if not pieces or not all(_is_separator(t) for t in rest):
        return None
    tail_gaps.append(rest)
    # What the page holds after the include of `s` must be what it held
    # there before with the tail of `s` put back in front, line for line:
    # the pieces in order and every blank line and slide break where it
    # stood, so every slide holds what it held. Git may report the added
    # block shifted past an identical line, which changes no file, so the
    # resulting lines are compared, not the added ones (rounds 1 and 2 of
    # #6206: a slide break moved between or around the pieces passed).
    added_at = {n - 1 for n, _ in plus}
    order = iter(pieces)
    actual, before, j = [], [], k + 1
    while j < len(head) and (j in added_at or _is_separator(head[j])):
        if j in added_at and not _is_separator(head[j]):
            actual.append(("piece", next(order)))
        else:
            actual.append(visible_text(head[j]))
            if j not in added_at:
                before.append(visible_text(head[j]))
        j += 1
    expected = list(tail_gaps[0])
    for p, gap in zip(pieces, tail_gaps[1:]):
        expected += [("piece", p)] + gap
    if actual != expected + before:
        return None
    between = Counter(t for gap in tail_gaps for t in gap)
    return [line for _, line in plus], between, k


def drop_split_scaffolding(text: str, files: dict, head_text, self_link=None,
        find_includers=None) -> dict | None:
    """`files` (diff_lines output) with a page split's scaffolding removed, or
    None to deny. `head_text(path)` returns a file's head text, or None.
    `self_link` names a directory read as a link to the repo root, and
    `find_includers(subfiles)` returns the paths of the files that may
    include any of them, or None. Unchanged when the PR adds no new page."""
    new = new_files(text)
    pages = sorted(p for p in new if p.endswith(".qmd"))
    if not pages:
        return files
    runs = change_runs(text)
    out = {p: (list(a), list(d)) for p, (a, d) in files.items()}
    page_lines = {p: [t for _, plus in runs.get(p, []) for _, t in plus] for p in pages}
    on_pages = {visible_text(t) for p in pages for t in page_lines[p]
                if len(t.strip()) >= 8 and re.search(r"\w", t)}
    # A source page gives lines to a new page.
    sources = [p for p in out if p.endswith(".qmd") and p not in new
               and any(t in on_pages for t in out[p][1])]
    if not sources:
        return None
    source_lines = {}
    for s in sources:
        head = head_text(s)
        if head is None:
            return None
        source_lines[s] = head.split("\n")
    fm_allowed = {t.strip() for s in sources
                  for t in source_lines[s][:front_matter_len(source_lines[s])]}
    callouts = {source_callout(source_lines[s]) for s in sources} - {None}
    copies = {t.strip() for s in sources for t in source_lines[s]}
    copies |= {t.strip() for s in sources for minus, _ in runs.get(s, []) for t in minus}
    titles = {front_matter_title(page_lines[p]) for p in pages} - {None}
    # The words of the headings the split moves and of the old pages' titles.
    known = {t for s in sources for minus, _ in runs.get(s, []) for line in minus
             if line.startswith("#") for t in _tokens(visible_text(line))}
    known |= {t for s in sources for t in _tokens(front_matter_title(source_lines[s]) or "")}
    known = frozenset(known)
    for p in pages:
        if p in out:
            for line in page_scaffolding(page_lines[p], fm_allowed, callouts, copies, known):
                _take(out[p][0], visible_text(line))
    # A subfile split (ai-config#6202) cuts a subfile's later blocks off its
    # end into new subfiles, and every file that includes it loads them right
    # after that include. `find_includers` lists the files that may include
    # it; without it, or when it fails, the include lines stay content.
    tails = {s: _tail_deletion(text, s) for s in sources}
    tails = {s: t for s, t in tails.items() if t}
    if tails and find_includers is not None:
        loaded, anchors = set(), set()
        for f in sorted(q for q in runs if q in out and q not in new):
            head = head_text(f)
            if head is None:
                return None
            lines = head.split("\n")
            for minus, plus in runs[f]:
                if minus or not plus:
                    continue
                for s in sorted(tails):
                    got = _pieces_after_include(f, lines, plus, s, tails, page_lines,
                                                new, self_link)
                    if got is None:
                        continue
                    added, between, k = got
                    for line in added:
                        _take(out[f][0], visible_text(line))
                    anchors.add((f, k, s))
                    # The breaks between the pieces in the tail of `s` are
                    # paid by this page's copy of them, once however many
                    # files load `s`.
                    if s not in loaded and s in out:
                        loaded.add(s)
                        for t in between.elements():
                            _take(out[s][1], t)
                    break
        # A file that includes a split subfile and does not load its pieces
        # loses them, so every include that may name one, read by its file
        # name since its directory depends on the page, must be an anchor.
        if loaded:
            found = find_includers(sorted(loaded))
            if found is None:
                return None
            names = {os.path.basename(s) for s in loaded}
            for q in sorted(set(found) | set(runs)):
                head = head_text(q)
                if head is None:
                    if q not in runs:
                        return None
                    continue
                for j, line in enumerate(head.split("\n")):
                    if _may_include(line, names):
                        return None
                    ref = _include_ref(line)
                    if ref is None or os.path.basename(ref) not in names:
                        continue
                    s = _split_include(q, line, loaded, self_link)
                    if s is None or (q, j, s) not in anchors:
                        return None
    # Short lines that stand on a source page, past those that pay a deletion.
    on_source = {visible_text(t) for s in sources for t in source_lines[s]
                 if len(t.strip()) < 8 or not re.search(r"\w", t)}
    added_total, deleted_total = Counter(), Counter()
    for a, d in out.values():
        added_total.update(a)
        deleted_total.update(d)
    for p in pages:
        if p not in out:
            continue
        for t in list(out[p][0]):
            if t in on_source and added_total[t] > deleted_total[t]:
                out[p][0].remove(t)
                added_total[t] -= 1
    # Navigation entries.
    for path in [q for q in out if _QUARTO_CONFIG.fullmatch(q)]:
        for t in list(out[path][0]):
            m = _NAV_ENTRY.fullmatch(t.strip())
            if not m:
                continue
            key, value = m.group(1), m.group(3)
            if (key == "text" and value in titles) or (key != "text" and value in pages):
                out[path][0].remove(t)
    # Redirect stubs, the include-in-header lines that load them, and the
    # `html: default` each opens up to `html:` to hold that line.
    loads = {}
    for s in sources:
        for line in source_lines[s][:front_matter_len(source_lines[s])]:
            m = re.fullmatch(r"\s*include-in-header:\s*(\S+)\s*", line)
            if m:
                loads.setdefault(os.path.basename(m.group(1)), []).append((s, line))
    for p in sorted(q for q in new if _REDIRECT_STUB.fullmatch(q) and q in out):
        body = [t.strip() for _, plus in runs.get(p, []) for _, t in plus if t.strip()]
        name = os.path.basename(p)
        loaders = [(s, line) for s, line in loads.get(name, [])
                   if _repo_join(s, line.split(":", 1)[1].strip()) == p]
        if not loaders or out[p][1] or len(body) < 2:
            continue
        if body[0] != "<script>" or body[-1] != "</script>":
            continue
        # Every line is one of the stub template's, and each jump lands on a
        # new page, written relative to every page that loads the stub.
        targets = {_relative(q[:-len(".qmd")] + ".html", s) for q in pages for s, _ in loaders}
        ok = True
        for t in body:
            hit = next((m for m in (rx.fullmatch(t) for rx in _STUB_LINES) if m), None)
            if hit is None or (hit.groups() and hit.group(1) not in targets):
                ok = False
                break
        if not ok:
            continue
        del out[p]
        for s, line in loaders:
            if not _take(out[s][0], visible_text(line)):
                continue
            for minus, plus in runs.get(s, []):
                for old in minus:
                    m = re.fullmatch(r"(\s*[\w-]+:)\s*default\s*", old)
                    if (m and any(t.rstrip() == m.group(1) for _, t in plus)
                            and visible_text(m.group(1)) in out[s][0]):
                        _take(out[s][1], visible_text(old))
                        _take(out[s][0], visible_text(m.group(1)))
    # One pointer block per source page.
    for s in sources:
        fm = front_matter_len(source_lines[s])
        left = Counter(out[s][0])
        mine = {no: line for _, plus in runs.get(s, []) for no, line in plus
                if no > fm and left[visible_text(line)] > 0
                and added_total[visible_text(line)] > deleted_total[visible_text(line)]}
        marked = [no for no, line in mine.items() if visible_text(line).strip()]
        if not marked:
            continue
        # One block of the head file: between its first and last added line,
        # every line is one of them or reads as blank, like a one-line comment
        # (the diff can split the block into runs around blank context lines).
        head = source_lines[s]
        span = range(min(marked), max(marked) + 1)
        if not all(n in mine or (n - 1 < len(head) and not visible_text(head[n - 1]).strip())
                   for n in span):
            continue
        lines = [mine[n] for n in span if n in mine]
        headings = [t for t in lines if t.startswith("#")]
        prose = [t for t in lines if visible_text(t).strip() and not t.startswith("#")]
        joined = "\n".join(_prose_view(t) for t in prose)
        # The pointer is the one place new words pass, so they are few, and
        # each says where the content went or names it.
        words = len(_words(prose).split())
        heading_words = len(_words(headings).split())
        vocab = known | _POINTER_VOCAB
        if (len(headings) <= 1 and heading_words <= TITLE_MAX_WORDS + 4
                and all(_known(t, vocab) for t in _tokens(_words(prose + headings)))
                and len(prose) <= len(pages) + POINTER_EXTRA_LINES
                and words <= POINTER_MAX_WORDS * len(pages)
                and not any("{{" in t for t in lines)
                and all(f"]({_relative(p, s)}" in joined for p in pages)):
            for line in lines:
                _take(out[s][0], visible_text(line))
    # Each new page must still carry moved content: a substantive line, as the
    # move detector's `is_short` counts one.
    for p in pages:
        if p not in out or not any(len(t.strip()) >= 8 and re.search(r"\w", t)
                                   for t in out[p][0]):
            return None
    return {p: v for p, v in out.items() if v[0] or v[1]}


# --- A page split that moves include lines and renames what it splits ------
#
# Ezra, 2026-12-01 01:12 PST, after merging the mds page splits mds#933,
# mds#934 and mds#936 by hand: "cai: page splits should count as infra". The
# check above passes a split whose moved lines arrive verbatim. Those three did
# not: mds pages are include lines, so a split moves `{{< include >}}` lines
# between pages and wrapper subfiles, loads a subfile straight from the new
# page that an unchanged wrapper used to load, and names the new pages in new
# headings, a new title for the old page, a rewrapped and reworded overview
# line on the index page, and `page-xrefs` entries in `_quarto.yml`.
#
# This check compares what the pages show rather than the lines the diff
# moves. Every include line on either side of the diff is replaced by the text
# of the file it loads, recursively: at head for an added line, and for a
# deleted line at the PR's base, rebuilt from the head text and the diff. A
# file loaded on both sides moved whole and is read only for its words. Then:
#   - a line that reads the same on both sides moved, and passes;
#   - a line only the head side shows (new) must sit outside fenced code and
#     `$$` math, hold no shortcode, raw HTML, image or div opener, repeat
#     every `$` math span it holds verbatim from the base side, and use words
#     that the base side shows (the moved content, so a heading or a summary
#     can name what moved, in its own words) or _POINTER_VOCAB, with at most
#     SPLIT_UNKNOWN_WORDS_PER_PAGE others per new page and no number;
#   - the words new lines add beyond the words that left are at most
#     SPLIT_NEW_WORDS_PER_PAGE per new page, and the words that left beyond
#     the words new lines add are at most SPLIT_DROPPED_WORDS;
#   - a non-heading line of a file the PR leaves unchanged that only one side
#     shows denies, so a split cannot stop loading a definition, or load an
#     old subfile on a new page, however short it is;
#   - each new page must show a moved line or load a moved file;
#   - in `_quarto*.yml`, an added line is a comment, a `pages:` key, a
#     `- index: <page>.qmd` entry, an entry naming a new page or a `text:`
#     equal to its title, and a deleted line is a comment;
#   - a new page's front matter holds only _FM_ALLOWED lines and a title,
#     and an old page's front matter changes only its title; each title is
#     checked as a new line;
#   - only `.qmd` and `_quarto*.yml` files change (a redirect stub or a
#     setup chunk passes only through drop_split_scaffolding).
# A word count is the deny-capable form here: whether reworded words say the
# same thing is not decidable, and the fully-clean review gate still binds.
# The caps came from mds#933, mds#934 and mds#936: 42, 40 and 18 new words
# beyond those that left, at most 9 words that left, and 4 other words.
# Everything fails closed, including an include the guard cannot resolve (but
# for one that already stands in an old file, such as the macros include) and
# more than SPLIT_EXPAND_MAX_FILES files to read.
SPLIT_NEW_WORDS_PER_PAGE = 60
SPLIT_UNKNOWN_WORDS_PER_PAGE = 5
SPLIT_DROPPED_WORDS = 40
SPLIT_EXPAND_MAX_FILES = 60
SPLIT_EXPAND_ROUNDS = 12
# Marks an include of a file loaded on both sides, which moved whole.
_MOVED_MARK = "\x00moved:"
_ATTR_BLOCK = re.compile(r"\{[#.][^{}]*\}")


def _split_words(line: str) -> list:
    """The words a reader sees on `line`: its visible text without heading
    and span attribute blocks such as `{#sec-x}`."""
    return _tokens(_ATTR_BLOCK.sub(" ", visible_text(line)))
_YAML_SKIP = re.compile(r"\s*(?:#.*)?")
_XREF_INDEX = re.compile(r"\s*-\s+index:\s+[\w./-]+\.qmd\s*")
_PAGES_KEY = re.compile(r"\s*pages:\s*")
_FM_TITLE = re.compile(r"title:\s*(.*)")
_MATH_SPAN = re.compile(r"(?<!\\)\$[^$\n]+?(?<!\\)\$")


def _include_candidates(frm: str, ref: str, self_link: str | None) -> set:
    """The repo paths an include of `ref` in `frm` may load. Quarto resolves
    from the rendered page, which the guard cannot know, so the repo root and
    `frm`'s directory are both tried, with `self_link` read as the root."""
    refs = [ref]
    if self_link and ref.startswith(self_link + "/"):
        refs.append(ref[len(self_link) + 1:])
    return {c for r in refs for c in (_repo_join("x", r), _repo_join(frm, r)) if c}


def _include_target(frm: str, ref: str, self_link: str | None, exists) -> str | None:
    """The one existing path an include of `ref` in `frm` loads, or None when
    none exists or two do."""
    hits = {c for c in _include_candidates(frm, ref, self_link) if exists(c)}
    return hits.pop() if len(hits) == 1 else None


def _base_front_matter_deletions(text: str, path: str, head: list) -> list | None:
    """The lines of `path`'s base front matter that the diff deletes, or None
    when the diff cannot be read."""
    rebuilt = _base_ordered(text, path, head)
    if rebuilt is None:
        return None
    base, deleted = rebuilt
    fm = front_matter_len(base)
    return [base[i] for i in deleted if i < fm]


def _inline_link_title(s: str) -> bool:
    """True when an inline link in `s` may carry a title, as in
    `[text](page.qmd "title")`. The link's parentheses are read to their
    matching close, with nested pairs counted, and any whitespace left inside
    once the ends are trimmed counts as a title: a destination can hold a
    space only in angle brackets (`<my page.qmd>`), which a page split has no
    need for, so the check fails closed on it. A scan rather than a regex,
    since a repeated group would risk catastrophic backtracking."""
    start = s.find("](")
    while start != -1:
        i, depth = start + 2, 1
        while i < len(s) and depth:
            depth += {"(": 1, ")": -1}.get(s[i], 0)
            i += 1
        inner = s[start + 2:i - 1 if not depth else i].strip()
        if any(c.isspace() for c in inner):
            return True
        start = s.find("](", start + 2)
    return False


def _base_ordered(text: str, path: str, head: list) -> tuple | None:
    """`path`'s base lines in order, rebuilt from its head lines and its
    hunks, and the 0-based indices of the lines the diff deletes; or None
    when the diff cannot be read."""
    base, deleted, at, cur, in_hunk = [], set(), 0, None, False
    for line in text.splitlines():
        if line.startswith("diff --git "):
            m = _DIFF_HEADER.fullmatch(line)
            cur, in_hunk = (m.group(2) if m else None), False
            continue
        if cur != path:
            continue
        if line.startswith("@@"):
            h = _HUNK_HEADER.match(line)
            if not h:
                return None
            start = max(int(h.group(1)) - 1, 0)
            # A hunk that goes backwards, or starts past the head file's
            # end, does not describe this head: deny rather than guess.
            if start < at or start > len(head):
                return None
            base += head[at:start]
            at, in_hunk = start, True
        elif not in_hunk:
            continue
        elif line.startswith("-"):
            deleted.add(len(base))
            base.append(line[1:])
        elif line.startswith("+"):
            at += 1
        elif line.startswith(" ") or line == "":
            base.append(line[1:])
            at += 1
    if at > len(head):
        return None
    base += head[at:]
    return base, sorted(deleted)


def reworded_split_applies(text: str, files: dict, head_text, self_link=None,
        read_many=None) -> bool:
    """True when the PR is a page split whose new words only name what moved
    (Ezra, 2026-12-01); see the comment above SPLIT_NEW_WORDS_PER_PAGE.
    `files` is diff_lines output, `head_text(path)` a file's head text or
    None, and `read_many(paths)` reads several head files at once."""
    status = {p: s for p, (s, _h) in _file_hunks(text).items()}
    pages = sorted(p for p, s in status.items() if s == "new" and p.endswith(".qmd")
                   and not os.path.basename(p).startswith("_"))
    if not pages:
        return False
    runs = change_runs(text)
    configs = [p for p in files if _QUARTO_CONFIG.fullmatch(p)]
    if any(not (p.endswith(".qmd") or p in configs) for p in files):
        return False
    titles = {}
    for p in pages:
        head = head_text(p)
        if head is None:
            return False
        titles[p] = front_matter_title(head.split("\n"))
    named = set()
    for p in configs:
        for minus, plus in runs.get(p, []):
            if any(not _YAML_SKIP.fullmatch(t) for t in minus):
                return False
            for _, t in plus:
                m = _NAV_ENTRY.fullmatch(t.strip())
                if _YAML_SKIP.fullmatch(t) or _PAGES_KEY.fullmatch(t) or _XREF_INDEX.fullmatch(t):
                    continue
                if m and m.group(1) == "text" and m.group(3) in titles.values():
                    continue
                if m and m.group(1) != "text" and m.group(3) in pages:
                    named.add(m.group(3))
                    continue
                return False
    if named != set(pages):
        return False
    # An existing subfile holds content: a split moves its include lines,
    # adds headings and slide breaks, and repoints its links, but a line of
    # its prose that reads differently is new content, however few its words.
    for p in files:
        if (status[p] == "changed" and p.endswith(".qmd")
                and os.path.basename(p).startswith("_")):
            for minus, plus in runs.get(p, []):
                was = {visible_text(t).strip() for t in minus}
                for _, t in plus:
                    v = t.strip()
                    if (v and _include_ref(t) is None and not v.startswith("#")
                            and v != "{{< slidebreak >}}" and visible_text(t).strip() not in was):
                        return False
    cache = {}

    def exists(path):
        if path in status:
            return True
        return cache.get(path) is not None

    def head_lines(path):
        if path not in cache:
            cache[path] = head_text(path)
        return None if cache[path] is None else cache[path].split("\n")

    rebuilt = {}

    def base_of(path):
        # (base lines in order, indices the diff deletes) for a file the PR
        # touches, rebuilt from its head and its hunks; None if unreadable.
        if path not in rebuilt:
            head = [] if status[path] == "deleted" else head_lines(path)
            rebuilt[path] = None if head is None else _base_ordered(text, path, head)
        return rebuilt[path]

    def base_lines(path):
        # The base text, in order: a file the PR leaves alone is its head.
        if path not in status:
            return head_lines(path)
        got = base_of(path)
        return None if got is None else got[0]

    def prefetch(paths):
        want = sorted(p for p in paths if p not in cache and status.get(p) != "deleted")
        if not want:
            return
        if read_many is not None:
            cache.update(read_many(want))
        else:
            cache.update({p: head_text(p) for p in want})

    # side: [(text, path, 1-based head line or None, page it renders on,
    # the files whose includes loaded it)], with includes replaced, below,
    # by the text they load.
    sides = {"A": [], "D": []}
    for p in files:
        if not p.endswith(".qmd"):
            continue
        head = head_lines(p) if status[p] != "deleted" else []
        if head is None:
            return False
        fm = front_matter_len(head)
        for _, plus in runs.get(p, []):
            for no, t in plus:
                if no <= fm:
                    m = _FM_TITLE.fullmatch(t)
                    if m:
                        sides["A"].append((m.group(1).strip("\"'"), p, None, p, ()))
                    elif not (status[p] == "new" and any(r.fullmatch(t.rstrip()) for r in _FM_ALLOWED)):
                        return False
                    continue
                sides["A"].append((t, p, no, p, ()))
        # An old page's front matter loses only its title, as it gains only one.
        fm_gone = _base_front_matter_deletions(text, p, head)
        if fm_gone is None or any(not _FM_TITLE.fullmatch(t) for t in fm_gone
                                  if t.strip() not in ("---", "...")):
            return False
        if base_of(p) is None:
            return False
        base, gone_at = base_of(p)
        for i in gone_at:
            m = _FM_TITLE.fullmatch(base[i])
            sides["D"].append((m.group(1).strip("\"'"), p, None, p, ()) if m
                              else (base[i], p, i + 1, p, ()))
    # A NUL byte could pass a changed line off as the marker for a moved file,
    # below, which no check reads; no page needs one. A file read through an
    # include holds only what its base held or what its own diff, here, adds.
    if any("\x00" in r[0] for recs in sides.values() for r in recs):
        return False
    # A file the guard cannot read, such as the macros in a submodule, passes
    # as an include line that already stood in the base of an old file the PR
    # changes, as boilerplate every page carries; a line the PR adds cannot
    # vouch for itself.
    boiler = set()
    for p in files:
        if status[p] == "changed" and p.endswith(".qmd"):
            boiler |= {t.strip() for t in base_lines(p) or [] if _include_ref(t)}
    # The fenced code and `$$` math lines of a file, on one side.
    fenced = {}

    def in_code(side, path, no):
        if no is None:
            return False
        if (side, path) not in fenced:
            lines = head_lines(path) if side == "A" else base_lines(path)
            fenced[(side, path)] = None if lines is None else code_or_math_lines("\n".join(lines))
        if fenced[(side, path)] is None:
            raise ValueError(f"cannot read the code and math blocks of {path}")
        return no - 1 in fenced[(side, path)]

    # Whether an include chain, keyed by side and the files it passed
    # through, loads its file inside fenced code or `$$` math; and, for each
    # file loaded, whether each side loads it inside one.
    enclosed, loaded_in = {}, {}
    read, moved_files = set(), set()
    seen = {"A": set(), "D": set()}
    for _ in range(SPLIT_EXPAND_ROUNDS):
        todo = {(side, i): (frm, ref) for side, recs in sides.items()
                for i, (t, frm, _no, _root, _via) in enumerate(recs)
                for ref in [_include_ref(t)] if ref is not None}
        if not todo:
            break
        prefetch(set().union(*(_include_candidates(frm, ref, self_link)
                               for frm, ref in todo.values())))
        targets = {}
        for (side, i), (frm, ref) in todo.items():
            # Two files an include could load: the guard cannot tell which.
            if sum(map(exists, _include_candidates(frm, ref, self_link))) > 1:
                return False
            target = _include_target(frm, ref, self_link, exists)
            if target is None and sides[side][i][0].strip() not in boiler:
                return False
            if target is not None and not target.endswith(".qmd"):
                return False
            targets[(side, i)] = target
            if target is not None:
                seen[side].add(target)
        # A file loaded on both sides moved, wherever its include went: it
        # shows the same text, or its own diff carries the change. It is not
        # expanded, and what an earlier round expanded from it is dropped.
        moved_files |= seen["A"] & seen["D"]
        if any(status.get(t) == "deleted" for t in moved_files):
            return False
        # Expand as little as can still match: the files the PR changes first,
        # else every unmatched include on the side with fewer of them, since
        # the other side may reach the same files deeper down.
        open_ = {side: {t for (s, _), t in targets.items()
                        if s == side and t is not None and t not in moved_files}
                 for side in sides}
        changed = {side: {t for t in ts if t in status} for side, ts in open_.items()}
        if changed["A"] or changed["D"]:
            expand = {(side, t) for side, ts in changed.items() for t in ts}
        else:
            # A side with nothing left to open cannot stall the other.
            side = ("D" if open_["D"] and (len(open_["D"]) <= len(open_["A"]) or not open_["A"])
                    else "A")
            expand = {(side, t) for t in open_[side]}
        for side in sides:
            out = []
            for i, rec in enumerate(sides[side]):
                t, frm, no, root, via = rec
                if moved_files & set(via):
                    continue
                if (side, i) not in targets:
                    out.append(rec)
                    continue
                target = targets[(side, i)]
                if target is None:
                    continue
                try:
                    inside = enclosed.get((side, via), False) or in_code(side, frm, no)
                except ValueError:
                    return False
                loaded_in.setdefault(target, set()).add((side, inside))
                if target in moved_files:
                    out.append((_MOVED_MARK + target, target, None, root, via))
                    continue
                if (side, target) not in expand:
                    out.append(rec)
                    continue
                read.add(target)
                lines = head_lines(target) if side == "A" else base_lines(target)
                if lines is None or len(read) > SPLIT_EXPAND_MAX_FILES:
                    return False
                # An included file's line could pose as a moved-file marker too.
                if any("\x00" in x for x in lines):
                    return False
                enclosed[(side, via + (target,))] = inside
                out += [(x, target, k + 1, root, via + (target,))
                        for k, x in enumerate(lines)]
            sides[side] = out
    else:
        return False
    # A moved file whose include moved into fenced code, or out of it, shows
    # its text as code on one side and as prose on the other.
    for f in moved_files:
        marks = loaded_in.get(f, set())
        if {inside for s, inside in marks if s == "A"} != {inside for s, inside in marks if s == "D"}:
            return False
    # A moved file's base text, not its head: a line the PR adds to it is
    # checked below like any other, so it cannot vouch for its own words.
    moved_text = []
    for f in sorted(moved_files):
        lines = base_lines(f)
        if lines is None:
            return False
        moved_text += [visible_text(t) for t in lines if _include_ref(t) is None]

    def keep(t):
        v = visible_text(t).strip()
        return (bool(v) and not _is_separator(v) and not re.fullmatch(r":{3,}", v)
                and not t.startswith(_MOVED_MARK))

    def coded(side, rec):
        # In fenced code or `$$` math where it lands: in its own file, or
        # through an include line that sits in one.
        _t, path, no, _root, via = rec
        return in_code(side, path, no) or enclosed.get((side, via), False)

    # A line that moves into a fence, or out of one, reads differently, so it
    # counts as new on the side it reaches.
    try:
        a_keys = {(visible_text(r[0]).strip(), coded("A", r)) for r in sides["A"] if keep(r[0])}
        d_keys = {(visible_text(r[0]).strip(), coded("D", r)) for r in sides["D"] if keep(r[0])}
        a_coded = [coded("A", r) for r in sides["A"]]
    except ValueError:
        return False
    a_set = {v for v, _ in a_keys}
    d_set = {v for v, _ in d_keys}
    new_lines = {v for v, _ in a_keys - d_keys}
    gone = {v for v, _ in d_keys - a_keys}
    # A line whose text the base shows only on the other side of a fence
    # changed how it renders (code turned into prose, or prose into code).
    if any(v in d_set for v in new_lines):
        return False
    # What the base side shows: the lines that left or stayed, and the files
    # that moved whole.
    d_text = "\n".join(sorted(d_set) + moved_text)
    d_math = {span for line in d_text.split("\n") for span in _MATH_SPAN.findall(line)}
    # A raw line the base side does not hold, even one that renders as no
    # words: an empty-text link still points somewhere, and inline code runs.
    raw_d = {t.strip() for t, _, _, _, _ in sides["D"]}
    for t, _path, _no, _root, _via in sides["A"]:
        s = t.strip()
        if s in raw_d or t.startswith(_MOVED_MARK):
            continue
        if re.search(r"\[\s*\]\(", s) or re.search(r"`\{?(?:r|python|julia|ojs)[\s}]", s):
            return False
        # Math in any delimiter but a single `$`, which is compared below, and
        # an attribute with a value, which can show words the caps never count.
        if re.search(r"\$\$|\\[(\[]|\\begin\{", s) or re.search(r"\{[^{}]*=[^{}]*\}", s):
            return False
        # A link title, inline or on a link definition, which shows its words
        # on hover while the link text reads the same.
        if _inline_link_title(s):
            return False
        # A link definition whose destination is followed by anything, or
        # holds a space (`<my page.qmd>`), fails closed the same way.
        ref = re.match(r"\s*\[[^\]]+\]:", s)
        if ref and any(c.isspace() for c in s[ref.end():].strip()):
            return False
    for i, (t, _path, _no, _root, _via) in enumerate(sides["A"]):
        v = visible_text(t).strip()
        if v not in new_lines:
            continue
        if ("{{" in v or "![" in v or re.search(r"<[A-Za-z/!?]", v)
                or re.match(r":{3,}", v)):
            return False
        if any(span not in d_math for span in _MATH_SPAN.findall(v)):
            return False
        if a_coded[i]:
            return False
    # A line of a file the PR leaves alone, read through an include, that only
    # one side shows is that file's content gained or lost by a page, not a
    # renamed heading or a reworded overview: it denies however few its words.
    for side, diff_set in (("A", new_lines), ("D", gone)):
        for t, path, _no, _root, via in sides[side]:
            v = visible_text(t).strip()
            if via and path not in status and v in diff_set and not v.startswith("#"):
                return False
    vocab = set(_split_words(d_text)) | _POINTER_VOCAB
    tok_new = Counter(w for v in new_lines for w in _split_words(v))
    tok_gone = Counter(w for v in gone for w in _split_words(v))
    unknown = [w for w in tok_new if not _known(w, vocab)]
    if (any(re.search(r"\d", w) for w in unknown)
            or sum(tok_new[w] for w in unknown) > SPLIT_UNKNOWN_WORDS_PER_PAGE * len(pages)):
        return False
    if (sum((tok_new - tok_gone).values()) > SPLIT_NEW_WORDS_PER_PAGE * len(pages)
            or sum((tok_gone - tok_new).values()) > SPLIT_DROPPED_WORDS):
        return False
    # Each new page shows a moved line or loads a moved file.
    moved = a_set & d_set
    for p in pages:
        shown = [t for t, _, _, root, _ in sides["A"] if root == p]
        if not any(t.startswith(_MOVED_MARK) or (len(v) >= 8 and re.search(r"\w", v) and v in moved)
                   for t in shown for v in [visible_text(t).strip()]):
            return False
    return True


def _load_move_detector():
    """The PR-size cap hook, loaded as a module for its move detector."""
    import importlib.util
    path = Path(__file__).with_name("no-oversized-pr-push.py")
    spec = importlib.util.spec_from_file_location("_nua_move_detector", path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception:  # noqa: BLE001 -- any load failure denies, below
        return None
    if not all(hasattr(module, n) for n in ("parse_diff", "unmoved_counts")):
        return None
    return module


def fetch_pr_text(target: str, number: int, kind: str, deadline: float) -> str | None:
    """PR `number`'s unified diff (`kind="diff"`) or body (`kind="body"`), or None."""
    remaining = deadline - time.monotonic()
    if remaining <= 0 or number <= 0:
        return None
    endpoint = f"repos/{target}/pulls/{number}"
    if shutil.which("gh"):
        args = ["gh", "api", endpoint]
        args += (["-H", "Accept: application/vnd.github.diff"] if kind == "diff"
                 else ["--jq", '.body // ""'])
        try:
            out = subprocess.run(args, capture_output=True, text=True,
                                 timeout=remaining, check=False)
        except (OSError, subprocess.SubprocessError):
            out = None
        if out is not None:
            return out.stdout if out.returncode == 0 else None
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    headers = {"User-Agent": INFRA_FETCH_USER_AGENT,
               "Accept": ("application/vnd.github.diff" if kind == "diff"
                          else "application/vnd.github+json")}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"https://api.github.com/{endpoint}", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=remaining) as resp:
            raw = resp.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None
    if kind == "diff":
        return raw
    try:
        body = json.loads(raw).get("body")
    except (ValueError, AttributeError):
        return None
    return body if isinstance(body, str) else ""


def fetch_file_text(target: str, path: str, sha: str, deadline: float) -> str | None:
    """`path`'s text in `target` at commit `sha`, or None."""
    import urllib.parse
    remaining = deadline - time.monotonic()
    if remaining <= 0 or not sha:
        return None
    endpoint = f"repos/{target}/contents/{urllib.parse.quote(path)}?ref={sha}"
    accept = "application/vnd.github.raw"
    if shutil.which("gh"):
        try:
            out = subprocess.run(["gh", "api", endpoint, "-H", f"Accept: {accept}"],
                                 capture_output=True, text=True,
                                 timeout=remaining, check=False)
        except (OSError, subprocess.SubprocessError):
            out = None
        if out is not None:
            return out.stdout if out.returncode == 0 else None
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    headers = {"User-Agent": INFRA_FETCH_USER_AGENT, "Accept": accept}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"https://api.github.com/{endpoint}", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=remaining) as resp:
            return resp.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


_INCLUDER_SUFFIXES = (".qmd", ".md", ".Rmd", ".Rmarkdown", ".markdown", ".ipynb")


SEARCH_PAGES_MAX = 5


def _code_search_page(q: str, page: int, deadline: float):
    """One page (100 items) of a GitHub code search, as parsed JSON, or None."""
    import json
    import urllib.parse
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    body = None
    if shutil.which("gh"):
        try:
            out = subprocess.run(["gh", "api", "-X", "GET", "search/code", "-f", f"q={q}",
                                  "-f", "per_page=100", "-f", f"page={page}"],
                                 capture_output=True, text=True, timeout=remaining, check=False)
        except (OSError, subprocess.SubprocessError):
            out = None
        if out is not None and out.returncode == 0:
            body = out.stdout
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            return None
        url = (f"https://api.github.com/search/code?per_page=100&page={page}&q="
               + urllib.parse.quote(q))
        req = urllib.request.Request(url, headers={
            "User-Agent": INFRA_FETCH_USER_AGENT, "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json"})
        try:
            with urllib.request.urlopen(req, timeout=remaining) as resp:
                body = resp.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            body = None
    try:
        data = json.loads(body) if body else None
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _code_search(q: str, deadline: float) -> list | None:
    """Every item of a GitHub code search, or None when a page fails, is
    incomplete, or the results run past SEARCH_PAGES_MAX pages. Results can
    shift between pages, so one item can come back twice while another is
    skipped: items are counted once each by repository and path, and that
    count must reach the reported total (round 2 of #6206)."""
    items = {}
    for page in range(1, SEARCH_PAGES_MAX + 1):
        data = _code_search_page(q, page, deadline)
        if data is None or data.get("incomplete_results"):
            return None
        got, total = data.get("items"), data.get("total_count")
        if not isinstance(got, list) or not isinstance(total, int):
            return None
        for item in got:
            if not isinstance(item, dict):
                return None
            repo = (item.get("repository") or {}).get("full_name")
            items.setdefault((repo, item.get("path")), item)
        if len(items) >= total or not got:
            return list(items.values()) if len(items) == total else None
    return None


def search_includers(target: str, subfiles: list, deadline: float):
    """(paths in `target`, [(repo, path, ref), ...] in its owner's other
    repos) of the Markdown and Quarto files that GitHub code search finds
    may include one of `subfiles`. In `target`, a file holding the word
    "include" or "child" and the name of a subfile's directory, or one
    inside that directory holding either word (an include by bare file name
    from a sibling). Elsewhere, a
    file holding the directory's whole path, which an include of the
    subfile from another repo writes (mcs includes mds subfiles through a
    submodule). None when a search fails, is incomplete, or runs past
    SEARCH_PAGES_MAX pages. Code search reads only the default branch, so a
    file that gained such an include in the last few minutes can be missing
    (ai-config#6202)."""
    owner = target.split("/")[0]
    dirs = set()
    for s in subfiles:
        parts = s.split("/")
        if len(parts) < 2:
            return None
        dirs.add(("/".join(parts[:-1]), parts[-2]))
    # A knitr child chunk loads a file with no word "include" in it, but
    # always with the word "child" (`#| child:`, `child=`, `knit_child`), so
    # each query runs with both words (round 4 of #6206). GitHub's code
    # search takes no OR, so searching each file name would cost one query
    # per piece, past the rate limit for a split like mds#895's.
    queries = sorted({f'"{name}" {word} repo:{target}' for _, name in dirs
                      for word in ("include", "child")}
                     | {f"{word} repo:{target} path:{full}" for full, _ in dirs
                        for word in ("include", "child")}
                     | {f'"{full}" org:{owner}' for full, _ in dirs})
    found, foreign = set(), set()
    for q in queries:
        items = _code_search(q, deadline)
        if items is None:
            return None
        for item in items:
            if not isinstance(item, dict):
                return None
            path = item.get("path")
            repo = (item.get("repository") or {}).get("full_name")
            if not isinstance(path, str) or not isinstance(repo, str):
                return None
            if not path.endswith(_INCLUDER_SUFFIXES):
                continue
            if repo.lower() == target:
                found.add(path)
                continue
            ref = re.search(r"[?&]ref=([0-9a-f]{40})\b", item.get("url") or "")
            if not ref:
                return None
            foreign.add((repo.lower(), path, ref.group(1)))
    return found, sorted(foreign)


def foreign_includes(text: str, subfiles: list) -> bool:
    """True when `text`, a file of another repo, may include one of
    `subfiles` (a path ending in one), which that repo would lose when it
    takes the split."""
    names = {os.path.basename(s) for s in subfiles}
    for line in text.split("\n"):
        if _may_include(line, names):
            return True
        # By file name, not path: `./` or `//` segments load the same file.
        ref = _include_ref(line)
        if ref and os.path.basename(ref) in names:
            return True
    return False


def companions(body: str, target: str, number: int) -> set:
    """Every (repo, number) a Morrison-Lab PR body names as the other half of a move."""
    found = set()
    for owner, name, num in _COMPANION_RE.findall(body or ""):
        ref = (f"{owner}/{name}".lower(), int(num))
        if owner.lower() in INFRA_GRANT_OWNERS and ref != (target, number):
            found.add(ref)
    return found


def diff_lines(text: str, detector) -> tuple[dict, dict] | None:
    """({path: (added, deleted)}, {path: [head line numbers]}) for a PR diff's
    non-infra files: the files left for the move detector, and the hyperlink
    changes, whose lines the caller must still find outside code and math.
    None when the diff holds anything the move detector cannot vouch for."""
    pairs, cur, binary, pure_rename = {}, None, set(), set()
    for line in text.splitlines():
        if line.startswith("diff --git "):
            m = _DIFF_HEADER.fullmatch(line)
            if not m:
                return None
            cur = m.group(2)
            pairs[cur] = m.group(1)
        elif cur is not None and line == "similarity index 100%":
            pure_rename.add(cur)
        elif cur is not None and (line.startswith("Binary files ") or line == "GIT binary patch"):
            binary.add(cur)
    if not pairs:
        return None
    parsed = detector.parse_diff(text)
    runs = change_runs(text)
    checked = {p: r for p, r in runs.items()
               if not (is_infra_path(p) and is_infra_path(pairs.get(p, p)))}
    # A line that opens or closes a multi-line comment passes only as part of
    # a block moved whole (ai-config#6195); then it is paid like any moved line.
    if not comment_blocks_moved_whole(checked):
        return None
    files, links, subs = {}, {}, []
    for new, old in pairs.items():
        if is_infra_path(new) and is_infra_path(old):
            continue
        if new in binary:
            return None
        if new not in parsed:
            # No changed line: only a 100% rename is a move; a mode change is not.
            if new in pure_rename:
                continue
            return None
        # A hyperlink change is a line swapped in place for one that reads the
        # same with links unwrapped (ai-config#6063); the rest must be moves.
        split = split_in_place(runs.get(new, []), subs)
        if split is None:
            return None
        numbers, added, deleted = split
        if numbers:
            links[new] = numbers
        if added or deleted:
            files[new] = (added, deleted)
    if not xref_renames_consistent(subs):
        return None
    return files, links


def links_outside_code(target: str, links: dict, sha: str, deadline: float,
                       head_text=None) -> bool:
    """True when every hyperlink-change line sits outside fenced code and `$$`
    display math in the head file at `sha` (read through `head_text` when
    given), and a line indented four spaces is list text, not code."""
    for path, numbers in links.items():
        text = (head_text(path) if head_text is not None
                else fetch_file_text(target, path, sha, deadline))
        if text is None:
            return False
        blocked = code_or_math_lines(text)
        if blocked is None:
            return False
        lines = text.split("\n")
        for n in numbers:
            if isinstance(n, tuple) and n[0] == "deep":
                # Each line is read against the lines above it, so many in a
                # long file could outrun the hook's timeout, which allows.
                if time.monotonic() > deadline:
                    return False
                if n[1] - 1 in blocked or not list_continuation(lines, blocked, n[1] - 1):
                    return False
            elif isinstance(n, tuple):
                # A ("gap", first, last) run of added comments and blank lines
                # passes only beside a blank line, an ATX heading, a div fence
                # or the file's edge, where a block already breaks, so it
                # cannot split a paragraph (split_in_place, ai-config#6921).
                _tag, first, last = n
                if any(i - 1 in blocked for i in range(first, last + 1)):
                    return False
                before = lines[first - 2] if first >= 2 else ""
                after = lines[last] if last < len(lines) else ""
                if not any(not s.strip() or _heading(s) or _DIV_FENCE.fullmatch(s)
                           for s in (before, after)):
                    return False
            elif n - 1 in blocked:
                return False
    return True


# `str.splitlines` breaks a line at each of these as well as at "\n", so a
# diff holding one is read as lines git never saw, and text after it escapes
# the line checks. A pure move holds none of them.
_OTHER_BREAK = re.compile("[\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]")


PREFETCH_WORKERS = 8


def _prefetch_heads(target: str, sha: str, deadline: float, text: str, links: dict) -> dict:
    """{path: head text or None} for every non-infra Markdown or Quarto file
    the diff adds or changes, plus each hyperlink-change file, read
    concurrently. A path left out is read on demand by the caller."""
    want = set(links)
    for path, (status, _hunks) in _file_hunks(text).items():
        if (status != "deleted" and not is_infra_path(path)
                and path.endswith((".qmd", ".md", ".Rmd"))):
            want.add(path)
    if not want:
        return {}
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(PREFETCH_WORKERS, len(want))) as pool:
        texts = pool.map(lambda p: fetch_file_text(target, p, sha, deadline), sorted(want))
        return dict(zip(sorted(want), texts))


# A closing run of `#` counts only after a space, as Pandoc reads it, so
# `## Programming in C#` keeps its `#` (round 1 of #6210).
_ATX = re.compile(r"(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*")
_SETEXT = re.compile(r"(=+|-+)[ \t]*")
_HEADING_PAGES = (".qmd", ".md", ".Rmd")


def _heading(key: str):
    """(level, text) for a line that is an ATX heading written at the left
    margin, else None."""
    m = _ATX.fullmatch(key)
    return (len(m.group(1)), m.group(2)) if m and m.group(2).strip() else None


_DIV_FENCE = re.compile(r"(:{3,})[ \t]*(\S.*)?")


# A div whose first heading Quarto makes its title, not a section: a
# callout, or a cross-reference div such as a definition or theorem.
_CALLOUTS = {"callout-note", "callout-tip", "callout-warning", "callout-caution", "callout-important"}
_CROSSREF_ID = re.compile(r"(?:def|thm|lem|cor|prp|cnj|exm|exr|sol|rem|alg)-\S")
_QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'")
_ATTR_TOKEN = re.compile(r"(?<![^\s{])([#.])([^\s{}=]+)(?=[\s}]|$)")
_NAMED_DIV = re.compile(r"(?<![^\s{])(?:title|name)=(?:\"[^\"]+\"|'[^']+'|[^\s}\"']+)")
_EMPTY_ATX = re.compile(r"#{1,6}[ \t]*")
# A line that loads another file's text, which may hold headings the outline
# never reads: an include shortcode (expanded even inside a comment) or a
# knitr child chunk (round 7 of #6210).
_LOADS_TEXT = re.compile(r"\{\{<\s*include\b|^\s*`{3,}\s*\{.*\bchild\s*=|^\s*#\|\s*child\s*:")


def _div_classes(attrs: str) -> set:
    """The classes a div opener names, with quoted values blanked."""
    attrs = attrs.strip().rstrip(":").strip()
    if not attrs.startswith("{"):
        return {attrs}
    return {n for k, n in _ATTR_TOKEN.findall(_QUOTED.sub('""', attrs)) if k == "."}


def _valid_opener(attrs: str) -> bool:
    """True when a div opener's text after the colons is one word or one
    `{...}` group, then nothing but colons, as Pandoc requires; anything else
    makes the line paragraph text (round 6 of #6210)."""
    rest = attrs.strip().rstrip(":").strip()
    if re.fullmatch(r"[^\s{}]+", rest):
        return True
    bare = _QUOTED.sub('""', rest)
    return bare.startswith("{") and bare.endswith("}") and bare.count("{") == bare.count("}") == 1


def _titled_div(attrs: str) -> bool:
    """True when a div opener's attributes (the text after its colons) name
    a callout type exactly, or give the div a cross-reference id; a value
    inside quotes, or a class that only starts with `callout-`, does not
    count (round 5 of #6210)."""
    attrs = attrs.strip().rstrip(":").strip()
    if not attrs.startswith("{"):
        return attrs in _CALLOUTS
    # Quarto takes the first heading as the title only when the div has no
    # title (callouts) or name (theorem divs) of its own (round 6 of #6210).
    if _NAMED_DIV.search(attrs):
        return False
    for kind, name in _ATTR_TOKEN.findall(_QUOTED.sub('""', attrs)):
        if (kind == "." and name in _CALLOUTS) or (kind == "#" and _CROSSREF_ID.match(name)):
            return True
    return False


def _outline(lines: list) -> tuple | None:
    """(headings, unsure) for a page: headings is [(line index, level,
    text)] of the ATX and setext headings Pandoc surely makes sections, and
    unsure is the set of indices of lines it may or may not read as one;
    None when the page's div fences cannot be read.

    Neither error is safe (rounds 2 to 4 of #6210): a heading read where
    Pandoc reads none ends a section early, and a real heading missed lets a
    promotion adopt it. So a heading is sure only outside fenced divs and
    where a block may start: at the top of the content, after a blank line,
    a sure heading or a div fence, or after a comment or code fence that
    itself started a block (one that starts mid-paragraph is inline text,
    and so is the line after it). The first heading inside a callout or a
    cross-reference div is its title and no heading at all. Any other
    heading-shaped line is unsure, and relevel_headings denies when one sits
    inside a shifted section. Front matter, comments, code, raw blocks and
    math hold no heading. A div opener where no block may start, or a fence
    left unbalanced, makes the whole page unreadable."""
    blocked = code_or_math_lines("\n".join(lines))
    if blocked is None:
        return None
    mask = _code_mask(lines)
    start = front_matter_len(lines)

    def hidden(i):
        # Past the last line nothing is hidden: a file with no final newline
        # asked for the line after its last one and crashed the check.
        return i in blocked or (i < len(mask) and bool(mask[i]))

    may_start, sure_lines = {}, set()

    def ends_block(j):
        s = lines[j].strip()
        if not hidden(j):
            return bool(_DIV_FENCE.fullmatch(s))
        k = j
        while k > start and hidden(k - 1):
            k -= 1
        # _code_mask leaves a whole-line `<!--` opener unmasked, so the run
        # starts there (round 5 of #6210).
        if k > start and not hidden(k - 1) and lines[k - 1].strip() == "<!--":
            k -= 1
        return (may_start.get(k, False) and lines[k].strip().startswith(("```", "~~~", "<!--"))
                and (s.startswith(("```", "~~~")) or s.endswith("-->")))

    out, unsure, stack = [], set(), []
    for i, line in enumerate(lines):
        if i < start:
            continue
        may_start[i] = (i == start or not lines[i - 1].strip() or (i - 1) in sure_lines
                        or ends_block(i - 1))
        s = line.strip()
        m = None if hidden(i) else _DIV_FENCE.fullmatch(s)
        if m and m.group(2) and not m.group(2).startswith(":"):
            if not may_start[i] or not _valid_opener(m.group(2)):
                return None
            if stack:
                # A nested div is its parent's first block, so no heading
                # after it is the parent's title (round 5 of #6210).
                stack[-1][1] = True
            tabset = "panel-tabset" in _div_classes(m.group(2))
            stack.append([_titled_div(m.group(2)), False, tabset, None])
            continue
        if m:
            if not stack:
                return None
            stack.pop()
            continue
        title = False
        if stack and s:
            title = stack[-1][0] and not stack[-1][1]
            stack[-1][1] = True
        if _LOADS_TEXT.search(line):
            # The loaded file may hold a subheading or a sibling the shift
            # check cannot see, so a shifted section over it denies.
            unsure.add(i)
        if hidden(i):
            # A paragraph that holds `$$` is hidden whole, with any heading
            # right above the math (review of ai-config#6211).
            if not mask[i] and _ATX.fullmatch(line):
                unsure.add(i)
            continue
        indented = line[:1].isspace()
        h = None if indented else _heading(line)
        setext = False
        under = lines[i + 1] if i + 1 < len(lines) else ""
        if not h and (s and not _SETEXT.fullmatch(s) and not hidden(i + 1)
                      and _SETEXT.fullmatch(under.strip())):
            h, setext = (1 if under.strip()[0] == "=" else 2, s), True
            # Pandoc reads a setext heading indented up to three spaces
            # (round 5 of #6210), so an indented one is unsure, not missed.
            indented = indented or under[:1].isspace()
        if not h and not indented and _EMPTY_ATX.fullmatch(line):
            # An empty heading (`##`) is a real section to Pandoc; it pairs
            # with nothing, so it can only be unsure (round 6 of #6210).
            if not title:
                unsure.add(i)
            continue
        if not h or title:
            continue
        tab = False
        if len(stack) == 1 and stack[0][2] and not indented:
            # A heading at a top-level tabset's first heading level is a tab
            # label in HTML but a real heading in the PDF and DOCX handouts,
            # so it is sure: a shift must carry it (rounds 7 and 8 of #6210).
            if stack[0][3] is None:
                stack[0][3] = h[0]
            tab = h[0] == stack[0][3]
        if may_start[i] and (tab or not stack) and not indented:
            out.append((i, *h))
            sure_lines.update((i, i + 1) if setext else (i,))
        else:
            unsure.add(i)
    if stack:
        return None
    return out, unsure


# A page with more include files than this under its shifted sections is
# denied: each file costs one read of the fetch budget.
MAX_INCLUDE_READS = 100
_SUB_FENCE = re.compile(r"(`{3,}|~{3,})[ \t]*(\{[^`]*\}|[\w+-]*)[ \t]*")
# A run of `#` standing as a word, wherever it is: a heading can sit in a quote,
# a list item, a footnote or a table cell, so no list of openers is complete.
_SUB_ATX = re.compile(r"(?:^|[\s>|])#{1,6}(?:\s|$)")
_SUB_SETEXT = re.compile(r"[\s>]*(?:=+|-+)\s*")
# HTML that is a heading, or that hides what follows it when left open.
_SUB_HTML = re.compile(r"<(?:h[1-6]|pre|script|style|textarea)\b|<[!?]", re.I)


def _stands_apart(lines: list, i: int) -> bool:
    """True when line `i` has a blank line, or the page's edge, on each side,
    so the text it loads cannot join a paragraph into a setext heading."""
    return ((i == 0 or not lines[i - 1].strip())
            and (i + 1 >= len(lines) or not lines[i + 1].strip()))


def _headless_includes(lines: list) -> list | None:
    """The include lines of a subfile that surely holds no heading and leaves
    nothing open, or None when it might.

    `_outline` weighs what Pandoc may read as a heading; here any line shaped
    like one is refused, but for a comment in a plain code fence and the title
    of a titled div, since a false refusal only costs a typed merge line
    (review of ai-config#6211)."""
    fence, depth, title, note, includes = None, 0, False, False, []
    for i, line in enumerate(lines):
        s = line.strip()
        if fence:
            if s and set(s) == {fence[0]} and len(s) >= len(fence) and line[0] == fence[0]:
                fence = None
            elif (re.search(r"\basis\b", line) or _LOADS_TEXT.search(line)
                    or s.startswith(fence)):
                # The chunk may print a heading or load a file, or Pandoc may
                # end it at this line.
                return None
            continue
        if not s:
            note = False
            continue
        note = note or bool(re.match(r"\s*\[\^[^\]]+\]:", line))
        after_break = i == 0 or not lines[i - 1].strip()
        opens = _SUB_FENCE.fullmatch(line)
        if opens and (after_break or _DIV_FENCE.fullmatch(lines[i - 1].strip())):
            # A raw block (`{=html}`, `{=latex}`) can hold a heading of its format.
            if re.search(r"\basis\b|\bchild\b|\{\s*=", line):
                return None
            fence, title = opens.group(1), False
            continue
        div = _DIV_FENCE.fullmatch(s)
        if div and (note or line[0].isspace()):
            return None  # text of a footnote, a list item or the div itself
        if div:
            attrs = div.group(2)
            named = bool(attrs) and not attrs.startswith(":")
            # An opener Pandoc reads as text would leave its `:::` to close a
            # div of the page that includes this file.
            if named and not (_valid_opener(attrs) and (
                    after_break or _DIV_FENCE.fullmatch(lines[i - 1].strip()))):
                return None
            depth += 1 if named else -1
            if depth < 0:
                return None
            title = named and after_break and _titled_div(attrs)
            continue
        bare = strip_comments(line)
        if _SUB_HTML.search(bare) or "-->" in bare:
            return None
        if _LOADS_TEXT.search(line):
            if _include_ref(line) is None or not _stands_apart(lines, i):
                return None
            includes.append(line)
        elif _SUB_ATX.search(line):
            if not (title and _heading(line)):
                return None
        elif _SUB_SETEXT.fullmatch(line) and (">" in line or not after_break):
            return None
        title = False
    return None if fence or depth else includes


def _page_include(page: str, ref: str, self_link) -> str | None:
    """The repo path that an include of `ref` loads while `page` renders.
    Quarto resolves it from the page, in a nested include too, and never from
    the subfile that holds it. Measured with Quarto 1.11.10 on 2026-12-27:
    with `_c.qmd` beside both, an include of it in a subfile loaded the page's
    copy, and with only the subfile's copy the render failed."""
    path = _repo_join("page" if ref.startswith("/") else page, ref)
    if path and self_link and path.startswith(self_link + "/"):
        path = path[len(self_link) + 1:]
    return path


def _renders_alone(path: str, lines: list) -> bool:
    """True when `path` is a page Quarto renders, so includes resolve from it.

    Quarto renders no file in or under a name that starts with `_`. A subfile
    named otherwise (`chapters/notation/macros.qmd` in psw) has no front
    matter, so a file that opens without one is refused too."""
    return bool(lines) and lines[0].rstrip() == "---" and not any(
        part.startswith("_") for part in path.split("/"))


def _includes_hold_no_heading(todo: list, changed: set, head_text, self_link) -> bool:
    """True when no file that the (page, line) includes of `todo` load, at any
    depth, may hold a heading (ai-config#6211).

    Anything else is False: a file the PR changes, since its base text would
    need reading too; and a file that cannot be read."""
    from concurrent.futures import ThreadPoolExecutor
    seen = set()
    while todo:
        paths = {_page_include(page, _include_ref(line) or "", self_link) for page, line in todo}
        if None in paths or paths & changed or len(seen | paths) > MAX_INCLUDE_READS:
            return False
        fresh = sorted(paths - seen)
        seen |= paths
        if not fresh:
            return True
        with ThreadPoolExecutor(max_workers=min(PREFETCH_WORKERS, len(fresh))) as pool:
            texts = dict(zip(fresh, pool.map(head_text, fresh)))
        deeper = []
        for page, line in todo:
            text = texts.get(_page_include(page, _include_ref(line), self_link), "")
            nested = (None if text is None or _OTHER_BREAK.search(text)
                      else _headless_includes(text.split("\n")))
            if nested is None:
                return False
            deeper += [(page, sub) for sub in nested]
        todo = sorted(set(deeper))
    return True


def relevel_headings(files: dict, diff_text: str, head_text, self_link=None) -> dict | None:
    """`files` (diff_lines output) with each heading whose level alone
    changed rewritten to its old line, so the move detector pays it as moved;
    None to deny. Ezra, 2026-11-29: "that kind of heading adjustment counts
    as infra too", "especially when a heading becomes a page title"
    (ai-config#6201).

    Each changed page's base is rebuilt from its head and the diff, and the
    headings changed on each side pair by text, by position within a page
    first and then across pages, so a heading may move and change level at
    once. A pair changes the level only when every heading inside its
    section, on the base page and on the head page alike, shifts by the
    same amount: a promotion carries its subheadings and adopts no sibling,
    and two headings cannot trade levels. A heading whose words change, a
    heading in a file that is not a page, and a line that reads as a
    heading only on one side stay content (round 1 of #6210)."""
    pages, unsure, texts, loads = [], {}, {}, []
    for path, (status, hunks) in sorted(_file_hunks(diff_text).items()):
        if path not in files or is_infra_path(path) or not path.endswith(_HEADING_PAGES):
            continue
        a, d = files[path]
        if not any(map(_heading, list(a) + list(d))):
            continue
        head = _text_of(path, status, head_text)
        if head is None:
            return None
        sides = _sides(status, hunks, head)
        if sides is None:
            return None
        base, gone, came = sides
        bo, ho = _outline(base), _outline(head)
        if bo is None or ho is None:
            return None
        unsure[path] = (bo[1], ho[1])
        texts[path] = (base, head)
        pages.append((path, [[*e, 0] for e in bo[0]], gone, [[*e, 0] for e in ho[0]], came))
    olds = [(p, e) for p, bo, gone, _, _ in pages for e in bo if e[0] in gone]
    news = [(p, e) for p, _, _, ho, came in pages for e in ho if e[0] in came]
    pairs, used = [], set()
    for same_page in (True, False):
        for p, e in news:
            if any(e is n for _, _, n in pairs):
                continue
            for k, (q, o) in enumerate(olds):
                if k not in used and o[2] == e[2] and (q == p) == same_page:
                    used.add(k)
                    pairs.append((q, o, e))
                    break
    # A changed heading with no partner gets no shift, which every section
    # it sits in then refuses unless it shifts by zero too.
    for _, o in olds:
        o[3] = None
    for _, e in news:
        e[3] = None
    for _, o, e in pairs:
        o[3] = e[3] = e[1] - o[1]
    for path, bo, _, ho, _ in pages:
        for outline, doubt, lines in zip((bo, ho), unsure[path], texts[path]):
            for j, (at, level, _, delta) in enumerate(outline):
                if not delta:
                    continue
                end = None
                for sub_at, sub_level, _, sub_delta in outline[j + 1:]:
                    if sub_level <= level:
                        end = sub_at
                        break
                    if sub_delta != delta:
                        return None
                # A line Pandoc may read as a heading, inside the section,
                # could be a sibling the shift adopts (round 3 of #6210). An
                # include is one only when a file it loads may hold a heading;
                # one in a comment could close it and reveal what follows.
                for k in doubt:
                    if at < k and (end is None or k < end):
                        if (_include_ref(lines[k]) is None or not _stands_apart(lines, k)
                                or _code_mask(lines)[k] or not _renders_alone(path, lines)):
                            return None
                        loads.append((path, lines[k]))
    if loads and not _includes_hold_no_heading(
            sorted(set(loads)), set(_file_hunks(diff_text)), head_text, self_link):
        return None
    out = {p: (list(a), list(d)) for p, (a, d) in files.items()}
    for q, o, e in pairs:
        if not e[3]:
            continue
        p = next(pg[0] for pg in pages if any(x is e for x in pg[3]))
        a, d = out[p][0], out[q][1]
        new_key = next((t for t in a if _heading(t) == (e[1], e[2])), None)
        old_key = next((t for t in d if _heading(t) == (o[1], o[2])), None)
        if new_key is None or old_key is None:
            return None
        a[a.index(new_key)] = old_key
    return out


# --- Blocks extracted into new subfiles, each include in their place --------
#
# rme#1534 and rme#1545 (2026-12-17) cut blocks out of a subfile into new
# subfiles and put an include of each where the block stood. That is a pure
# move, but the two split checks above deny it: drop_split_scaffolding takes
# only pieces cut off a subfile's end and loaded after its include, and
# reworded_split_applies needs a new page (ai-config#6916). This check reads
# the text Quarto assembles: with each include of a new subfile replaced by
# that subfile's head text, every old file the PR changes must read, line for
# line, as its base did. One-line HTML comments aside, which no page renders,
# nothing is normalized. Everything else fails closed: a rename, a deleted
# file, a file that is not `.qmd`, a new file that is not a subfile, a new
# subfile loaded other than exactly once, an include that could load two
# files, one in front matter, or a line that names a new subfile other than
# as a standalone include.
def _source_blocks(lines: list) -> list:
    """`lines` (an expanded page) as a list of blocks for comparing two
    renders' sources: ("raw", lines) for each run of front matter, fenced
    code or `$$` math, compared as written, and ("para", lines) for each run
    of other non-blank lines, with one-line comments dropped; each ATX
    heading and div fence is a raw block of one line. Blank lines
    only separate blocks, so their number does not matter. Raises
    ValueError when the fences cannot be read."""
    blocked = code_or_math_lines("\n".join(lines))
    if blocked is None:
        raise ValueError("fences")
    blocked = set(blocked) | set(range(front_matter_len(lines)))
    blocks, para, raw = [], [], []

    def flush():
        if para:
            blocks.append(("para", tuple(para)))
            para.clear()
        if raw:
            blocks.append(("raw", tuple(raw)))
            raw.clear()

    for i, line in enumerate(lines):
        if i in blocked:
            if para:
                flush()
            raw.append(line)
            continue
        if raw:
            flush()
        if comment_only(line):
            continue
        if not line.strip():
            flush()
            continue
        # An ATX heading or a div fence is a block of its own with or without
        # blank lines around it, so a blank line added beside one changes
        # nothing; it is compared as written.
        if _heading(line) or _DIV_FENCE.fullmatch(line):
            flush()
            blocks.append(("raw", (line,)))
            continue
        para.append(line)
    flush()
    return blocks


def subfile_extraction_applies(text: str, head_text, self_link=None) -> bool:
    """True when the PR moves blocks of `.qmd` files into new subfiles, each
    loaded by an include, and every page reads the same at base and head
    (ai-config#6916, ai-config#6921). Each touched file that no touched file
    includes is expanded through the includes of touched files at base and
    at head; the two are compared block by block (_source_blocks): front
    matter, code and math as written, and each paragraph either unchanged or
    a rewrap whose visible text, citations dropped, is the same
    (rewrap_only with `cited`). So a block may move into a new subfile
    loaded where it stood or just before the include of the file it left,
    while its file also takes link, citation and pragma-comment edits.
    `head_text(path)` returns a file's head text, or None."""
    for line in text.splitlines():
        if line.startswith("diff --git "):
            m = _DIFF_HEADER.fullmatch(line)
            if not m or m.group(1) != m.group(2):
                return False
    status = {p: s for p, (s, _h) in _file_hunks(text).items() if not is_infra_path(p)}
    new = {p for p, s in status.items() if s == "new"}
    old = {p for p, s in status.items() if s == "changed"}
    if not new or set(status) != new | old:
        return False
    if any(not p.endswith(".qmd") for p in status):
        return False
    if any(not os.path.basename(p).startswith("_") for p in new):
        return False
    names = {os.path.basename(p) for p in new}
    cache, used, included = {}, Counter(), set()

    def lines_of(path, side):
        key = (path, side)
        if key not in cache:
            got = head_text(path)
            lines = None if got is None else got.split("\n")
            if side == "base" and path in old and lines is not None:
                rebuilt = _base_ordered(text, path, lines)
                lines = None if rebuilt is None else rebuilt[0]
            cache[key] = lines
        return cache[key]

    def exists(path, side):
        if side == "base" and path in new:
            return False
        return path in status or lines_of(path, side) is not None

    def expand(path, side, depth):
        lines = lines_of(path, side)
        if lines is None or depth > SPLIT_EXPAND_ROUNDS:
            raise ValueError(path)
        fm = front_matter_len(lines)
        out = []
        for i, line in enumerate(lines):
            if _may_include(line, names):
                raise ValueError(path)
            ref = _include_ref(line)
            cands = _include_candidates(path, ref, self_link) if ref is not None else set()
            hit = cands & (old if side == "base" else new | old)
            if not hit:
                out.append(line)
                continue
            if i < fm or sum(exists(c, side) for c in cands) != 1:
                raise ValueError(path)
            sub = hit.pop()
            included.add(sub)
            if side == "head" and sub in new:
                used[sub] += 1
            body = expand(sub, side, depth + 1)
            out += body[:-1] if body and body[-1] == "" else body
        return out

    try:
        sides = {p: (expand(p, "base", 0), expand(p, "head", 0)) for p in sorted(old)}
        for p in sorted(old):
            if p in included:
                continue
            base_blocks = _source_blocks(sides[p][0])
            head_blocks = _source_blocks(sides[p][1])
            if len(base_blocks) != len(head_blocks):
                return False
            for (kind_b, b), (kind_h, h) in zip(base_blocks, head_blocks):
                if kind_b != kind_h:
                    return False
                if b != h and (kind_b == "raw" or not rewrap_only(list(b), list(h), cited=True)):
                    return False
    except ValueError:
        return False
    return all(used[p] == 1 for p in new)


def pure_move_applies(target: str, number: int, paths: set, head_sha: str = "") -> bool:
    """True when PR `number` in `target`, alone or pooled with a companion that
    names it back, changes nothing outside infra paths but moved lines and
    hyperlinks."""
    detector = _load_move_detector()
    if detector is None:
        return False
    deadline = _fetch_deadline(PURE_MOVE_FETCH_BUDGET_S)
    own_text = fetch_pr_text(target, number, "diff", deadline)
    if not own_text or _OTHER_BREAK.search(own_text):
        return False
    res = diff_lines(own_text, detector)
    if res is None:
        return False
    own, own_links = res
    # The diff must cover every path the file list named (renames' old paths too).
    seen = set()
    for line in own_text.splitlines():
        m = _DIFF_HEADER.fullmatch(line) if line.startswith("diff --git ") else None
        if m:
            seen |= {m.group(1), m.group(2)}
    if not paths <= seen:
        return False
    # Read the head files the checks below need in parallel: a link-fix PR
    # touches dozens of pages, and read one by one they outran the budget.
    heads = _prefetch_heads(target, head_sha, deadline, own_text, own_links)

    def own_head(path):
        if path not in heads:
            heads[path] = fetch_file_text(target, path, head_sha, deadline)
        return heads[path]

    if own_links and not links_outside_code(target, own_links, head_sha, deadline, own_head):
        return False
    # A repo such as mds holds a link to its own root, named after the repo,
    # that its include paths are written through; GitHub reads it as ".".
    name = target.split("/")[-1]
    link = own_head(name)
    self_link = name if link is not None and link.strip() in (".", "./") else None

    # Text moved out from between comment delimiters that stay in place was
    # hidden, and may be visible where it lands (ai-config#6195).
    if hidden_deletions(own_text, own_head):
        return False
    # A delimiter moved past the text it hid reveals that text with no text
    # line changed, and a config line moved to another list changes what it
    # does (ai-config#6195, ai-config#6198).
    if (revealed_text((own_text, own_head), self_link=self_link)
            or not yaml_moves_keep_parents(own_text, own_head)):
        return False
    # An empty `own` is a pass: every non-infra file was a hyperlink change or
    # a 100% rename (a PR with no non-infra path passed the path test already).
    own = relevel_headings(dict(own), own_text, own_head, self_link)
    if own is None:
        return False

    def all_moved(files):
        return all(n == 0 for n in detector.unmoved_counts(files).values())

    if all_moved(dict(own)):
        return True
    # A file reorganization: files moved, and the lines naming them repointed
    # at their new paths (Ezra, 2026-11-28, lds#3355: "this kind of reorg
    # counts as infra"). Each deleted line is read with the paths it names
    # repointed through the moves, and must then be a moved line like any
    # other (ai-config#6274).
    moves = _reorg_renames(own_text, self_link)
    if moves:
        olds = {new: old for old, new in moves.items()}
        repointed = {p: (added, [_repoint(x, olds.get(p, p), moves, self_link) for x in deleted])
                     for p, (added, deleted) in own.items()}
        if all_moved(repointed):
            return True
    # A page split within this repo: its scaffolding counts as part of the
    # move (ai-config#6195). A cross-repo pair below is pooled without it.

    def find_includers(subfiles):
        # Reading every file that may include a split subfile takes longer
        # than the rest of the check (mds#895: 77 files), so it gets a few
        # seconds more, still well inside the hook's 20-second timeout.
        late = deadline + SPLIT_INCLUDER_EXTRA_S
        res = search_includers(target, subfiles, late)
        if res is None:
            return None
        found, foreign = res
        want = sorted(p for p in found if p not in heads)
        jobs = [(target, p, head_sha) for p in want] + list(foreign)
        texts = []
        if jobs:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=min(PREFETCH_WORKERS, len(jobs))) as pool:
                texts = list(pool.map(lambda j: fetch_file_text(j[0], j[1], j[2], late), jobs))
        heads.update(zip(want, texts[:len(want)]))
        # A file of another repo that includes a split subfile, as mcs pages
        # include mds subfiles through a submodule, loses the pieces when that
        # repo takes the split, and no diff here can show it loading them.
        for text in texts[len(want):]:
            if text is None or foreign_includes(text, subfiles):
                return None
        return found

    split = drop_split_scaffolding(own_text, own, own_head, self_link, find_includers)
    if split is not None and all_moved(split):
        return True
    if subfile_extraction_applies(own_text, own_head, self_link):
        return True

    def read_many(paths):
        late = deadline + SPLIT_INCLUDER_EXTRA_S
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(PREFETCH_WORKERS, len(paths))) as pool:
            texts = list(pool.map(lambda p: fetch_file_text(target, p, head_sha, late), paths))
        return dict(zip(paths, texts))

    # A page split that moves include lines and names what it moved in its
    # own words (Ezra, 2026-12-01: "page splits should count as infra").
    if reworded_split_applies(own_text, own, own_head, self_link, read_many):
        return True
    body = fetch_pr_text(target, number, "body", deadline)
    refs = companions(body or "", target, number)
    if len(refs) != 1:
        return False
    (other_repo, other_number), = refs
    other_body = fetch_pr_text(other_repo, other_number, "body", deadline)
    if (target, number) not in companions(other_body or "", other_repo, other_number):
        return False
    other_text = fetch_pr_text(other_repo, other_number, "diff", deadline)
    if other_text and _OTHER_BREAK.search(other_text):
        return False
    res = diff_lines(other_text, detector) if other_text else None
    # The companion's head is not pinned, so its hyperlink-only files cannot
    # be read at a known commit: they deny.
    if res is None or res[1]:
        return False
    # Its head is read through GitHub's `refs/pull/N/head` ref.
    other_ref = f"refs/pull/{other_number}/head"
    other_heads = {}

    def other_head(path):
        if path not in other_heads:
            other_heads[path] = fetch_file_text(other_repo, path, other_ref, deadline)
        return other_heads[path]

    # Text hidden on one side may be moved to the other, so the two pool.
    if (hidden_deletions(other_text, other_head)
            or revealed_text((own_text, own_head), (other_text, other_head))
            or not yaml_moves_keep_parents(other_text, other_head)):
        return False
    other = res[0]
    pooled = {("a", p): v for p, v in own.items()}
    pooled.update({("b", p): v for p, v in other.items()})
    return all_moved(pooled)


# The only Bash merge commands the named and infra grants cover
# (ai-config#5959): the exact REST form `fixed_form_merge` reads, as the
# whole command, every word plain. Nine review rounds on a free-form reader
# each found a new way for bash to hand gh an `--auto`, another PR number or
# another program; an exact match of plain words leaves bash nothing to
# expand. Any other shape needs the user's word, or mwc.
_FIXED_WORD = re.compile(r"[A-Za-z0-9_./:=-]+")
_FIXED_REPO = r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*"
_FIXED_NUMBER = re.compile(r"[1-9][0-9]{0,8}")
_FIXED_SHA = re.compile(r"[0-9a-fA-F]{40}")
_FIXED_API_PATH = re.compile(rf"repos/({_FIXED_REPO})/pulls/({_FIXED_NUMBER.pattern})/merge")
_FIXED_API_FIELDS = {"merge_method": re.compile(r"squash|merge|rebase"), "sha": _FIXED_SHA}


def _fixed_api_merge(words: list) -> tuple | None:
    """`gh api -X PUT repos/O/R/pulls/N/merge` plus `-f merge_method=M`, `-f sha=S`."""
    if words[:4] not in (["gh", "api", "-X", "PUT"], ["gh", "api", "--method", "PUT"]):
        return None
    path = _FIXED_API_PATH.fullmatch(words[4]) if len(words) > 4 else None
    if path is None:
        return None
    fields, rest = {}, words[5:]
    while rest:
        key, eq, value = rest[1].partition("=") if len(rest) > 1 else ("", "", "")
        if (rest[0] != "-f" or not eq or key in fields or key not in _FIXED_API_FIELDS
                or not _FIXED_API_FIELDS[key].fullmatch(value)):
            return None
        fields[key], rest = value, rest[2:]
    return path.group(1).lower(), int(path.group(2)), fields.get("sha")


def fixed_form_merge(command: str) -> tuple | None:
    """(owner/repo, PR number, pinned SHA or None) when `command` is the exact merge form.

    The form is `gh api -X PUT repos/O/R/pulls/N/merge` (or `--method PUT`)
    with optional `-f merge_method=squash|merge|rebase` and `-f sha=<40 hex>`,
    each at most once. Not `gh pr merge`: on a branch that requires a merge
    queue it turns on auto-merge with no `--auto` in the command (gh
    `pkg/cmd/pr/merge/merge.go`, `shouldAddToMergeQueue`), and the REST
    merge never does.
    Words are split at single spaces; anything else, a second statement, a
    redirect, a quote or an `--auto` included, gives None.
    """
    words = command.strip().split(" ")
    if not all(_FIXED_WORD.fullmatch(w) for w in words):
        return None
    return _fixed_api_merge(words)


def sanitize(name: str) -> str:
    """Sanitize session ID matching ai-session.sh: tr -c 'A-Za-z0-9._-' '_'"""
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)


def is_session_alive(sess_file: Path) -> bool:
    try:
        content = sess_file.read_text(encoding="utf-8")
        sess_data = dict(line.split("=", 1) for line in content.splitlines() if "=" in line)
        pid = sess_data.get("pid")
        host = sess_data.get("host")
        local_host = platform.node()
        if pid and pid.isdigit() and int(pid) > 0:
            if not host or host.split(".")[0].lower() == local_host.split(".")[0].lower():
                try:
                    os.kill(int(pid), 0)
                    return True
                except OSError:
                    return False  # PID is dead on local host
        hb = int(sess_data.get("heartbeat") or sess_data.get("started") or 0)
        return (time.time() - hb) < 1800
    except Exception:
        pass
    return False


def get_git_common_dirs() -> list[Path]:
    dirs = []
    try:
        common_dir = subprocess.check_output(
            ["git", "rev-parse", "--git-common-dir"],
            text=True,
            stderr=subprocess.DEVNULL,
            cwd=os.getcwd(),
        ).strip()
        common_path = Path(common_dir)
        if not common_path.is_absolute():
            common_path = (Path.cwd() / common_path).resolve()
        dirs.append(common_path)
    except Exception:
        pass

    repo_dir = os.environ.get("CLAUDE_PROJECT_DIR") or str(Path(__file__).resolve().parents[1])
    try:
        common_dir = subprocess.check_output(
            ["git", "-C", repo_dir, "rev-parse", "--git-common-dir"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        common_path = Path(common_dir)
        if not common_path.is_absolute():
            common_path = (Path(repo_dir) / common_path).resolve()
        if common_path not in dirs:
            dirs.append(common_path)
    except Exception:
        pass

    pwd_git = Path.cwd() / ".git"
    if pwd_git.is_dir() and pwd_git.resolve() not in dirs:
        dirs.append(pwd_git.resolve())

    return dirs


def resolve_session_id(payload: dict | None = None) -> str | None:
    """The id of the session this hook is running under, or None.

    The harness supplies its own session id in the hook payload, alongside
    `transcript_path`; that is the SAME id `/mwc` passes to
    `ai-session.sh enable-mwc --id`, so it is the authoritative one. Reading it
    is what makes a granted MWC visible to the guard at all: the hook process
    inherits neither AI_SESSION_ID nor CLAUDE_SESSION_ID (both measured unset on
    a machine where the grant was live), so the env-only lookup this replaces
    returned None unconditionally and no legitimate grant ever reached the guard
    (ai-config#1279, defect 1).

    Order: the payload's session fields (session_id, sessionId, sessionID,
    conversation_id, conversationId), then transcript filename stem, then
    environment forms.
    """
    if payload:
        for key in ("session_id", "sessionId", "sessionID", "conversation_id", "conversationId"):
            sid = payload.get(key)
            if isinstance(sid, str) and sid.strip():
                return sid.strip()
        tpath = payload.get("transcript_path") or payload.get("transcriptPath")
        if isinstance(tpath, str) and tpath.strip():
            stem = Path(tpath.strip()).stem
            if stem:
                return stem
    return os.environ.get("AI_SESSION_ID") or os.environ.get("CLAUDE_SESSION_ID")


def _load_merge_word_detector():
    """The merge-word hook, loaded by path (one copy of the rule), or None (fails closed)."""
    import importlib.util
    path = Path(__file__).resolve().parent / "remind-plain-english-merge-word.py"
    try:
        spec = importlib.util.spec_from_file_location("_nua_merge_word", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:
        return None


def _prompt_text(rec) -> str | None:
    """The text the user typed in transcript record `rec`, or None.

    Tool results, meta, sidechain and compact-summary records are not typed
    prompts and give None.
    """
    if not isinstance(rec, dict) or rec.get("type") != "user":
        return None
    if rec.get("isMeta") or rec.get("isSidechain") or rec.get("isCompactSummary"):
        return None
    if "toolUseResult" in rec:
        return None
    msg = rec.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        text = "\n".join(b.get("text", "") for b in content
                         if isinstance(b, dict) and b.get("type") == "text")
        return text or None
    return None


def _mwr_grant_source(rec) -> str | None:
    """Which kind of record may START an mwr grant: "typed", "sdk", or None.

    The strict allowlist (round 7). "typed" is a typed CLI prompt: no
    `promptSource` key and no `origin` key (the merge-word hook then also
    refuses text that opens with `<`). "sdk" is an SDK principal wake:
    `promptSource == "sdk"` with an `origin` whose `kind` is "human" (the
    hook then requires the text to open with `<wake` and a double-quoted
    human-principal `<message>` tag). Every other record, `promptSource`
    "system", any other origin, an SDK record with no origin, is None and
    can only revoke. `type: user` and not-isMeta are `_prompt_text`'s.
    """
    has_source = "promptSource" in rec
    has_origin = "origin" in rec
    if not has_source and not has_origin:
        return "typed"
    if rec.get("promptSource") == "sdk" and has_origin:
        origin = rec.get("origin")
        if isinstance(origin, dict) and origin.get("kind") == "human":
            return "sdk"
    return None


def _transcript_records(transcript_path: str):
    """Each JSON record of the transcript, oldest first; unparsable lines skipped."""
    with open(transcript_path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict):
                yield rec


def _queued_principal_bodies(rec, detector) -> list:
    """The principal's message bodies in a wake queued while the agent was working (ai-config#6135).

    A message the person types in a project thread while a turn is running
    reaches the transcript as an `attachment` record of type
    `queued_command`, not as a user record, so a merge line typed then was
    never read. Only a strict human-principal wake counts: the prompt opens
    with `<wake` and the body comes from a `<message>` tag whose attributes
    are exactly `from="human"`, `trust="principal"` and `trigger="true"`
    (`sdk_principal_bodies`). Meta, sidechain, task-notification and
    non-human-origin records give nothing, and so does a relay's
    `<cited>` entry. Each body is returned on its own, as plain text.
    """
    if not isinstance(rec, dict) or rec.get("type") != "attachment":
        return []
    if rec.get("isMeta") or rec.get("isSidechain"):
        return []
    att = rec.get("attachment")
    if not isinstance(att, dict) or att.get("type") != "queued_command" or att.get("isMeta"):
        return []
    if att.get("commandMode") == "task-notification":
        return []
    for origin in (att.get("origin"), rec.get("origin")):
        if origin is not None and not (isinstance(origin, dict) and origin.get("kind") == "human"):
            return []
    prompt = att.get("prompt")
    if not isinstance(prompt, str) or detector is None \
            or not hasattr(detector, "sdk_principal_bodies"):
        return []
    return [b for b in detector.sdk_principal_bodies(prompt) if b.strip()]


def _user_prompts(transcript_path: str, detector=None):
    """Each prompt the user typed, oldest first; tool results, meta and sidechain records skipped.

    With `detector`, a human-principal wake queued mid-turn counts too,
    one prompt per principal message body (`_queued_principal_bodies`).
    """
    for rec in _transcript_records(transcript_path):
        text = _prompt_text(rec)
        if text is not None:
            yield text
            continue
        yield from _queued_principal_bodies(rec, detector)


def transcript_merge_grant(payload: dict | None = None) -> bool:
    """Whether this session's latest merge word or revocation is a grant (ai-config#5612).

    Needs no Bash call, so a cloud session can merge with the MCP tool.
    Unlike the mwr grant, this reads every non-meta user record, whatever
    its `promptSource` or `origin`; that exposure is pre-existing and
    tracked in ai-config#5959.
    """
    path = (payload or {}).get("transcript_path") or (payload or {}).get("transcriptPath")
    if not isinstance(path, str) or not path.strip() or not os.path.isfile(path.strip()):
        return False
    detector = _load_merge_word_detector()
    if detector is None:
        return False
    granted = False
    try:
        for prompt in _user_prompts(path.strip(), detector):
            if detector.revokes(prompt):
                granted = False
            elif detector.merge_word(prompt, strict=True):
                granted = True
    except Exception:
        return False
    return granted


def transcript_named_grant(payload: dict | None, target: str | None, number: int | None) -> bool:
    """Whether the user typed a merge instruction naming this PR (ai-config#5703).

    "merge PR 113" or "merge csci201 PRs 28, 24 and 25" grants exactly those
    numbers. When the instruction names a repository, the merge's `target`
    (`owner/repo`) must be that repository; an unknown target then denies.
    An instruction that names no repository ("merge PR 113") matches that
    number in any repository, as the typed blanket grant already matches
    every PR. A later revocation clears every named grant before it, as for
    the session-wide grant.
    """
    if number is None:
        return False
    detector = _load_merge_word_detector()
    if detector is None or not hasattr(detector, "named_merge_grants"):
        return False
    path = (payload or {}).get("transcript_path") or (payload or {}).get("transcriptPath")
    granted = set()
    try:
        if _transcript_has_prompts(payload):
            for prompt in _user_prompts(path.strip(), detector):
                if detector.revokes(prompt):
                    granted = set()
                else:
                    granted |= detector.named_merge_grants(prompt)
        elif hasattr(detector, "ledger_named_grants"):
            # A project thread has no transcript with prompts; the ledger the
            # UserPromptSubmit hook wrote from the principal's wake stands in,
            # as it does for the session-wide grant.
            granted = set(detector.ledger_named_grants(resolve_session_id(payload)))
    except Exception as exc:
        # Fails closed, but not silently: a detector bug would otherwise look
        # like a grant that never applies.
        print(f"no-unauthorized-merge: named-grant read failed ({exc})", file=sys.stderr)
        return False
    repo = target.split("/")[-1].lower() if target else None
    return any(n == number and (r is None or r == repo) for r, n in granted)


# The owner a bare "name#N" mwr reference means (round 4). A fixed constant,
# never read from a checkout: the agent chooses the cwd and can repoint its
# origin, and no scan of later tool calls can rule that out.
MWR_DEFAULT_OWNER = "morrison-lab"


def _mwr_spec(ref_repo) -> str | None:
    """The "owner/name" an mwr reference names, lowercased, or None.

    "owner/name#N" and a PR URL name their repository; a bare "name#N"
    means Morrison-Lab/name. A repo-less "#N" or "PR N" names no
    repository, so it is None and grants nothing.
    """
    if not isinstance(ref_repo, str) or not ref_repo.strip():
        return None
    ref_repo = ref_repo.strip().lower()
    return ref_repo if "/" in ref_repo else f"{MWR_DEFAULT_OWNER}/{ref_repo}"


# The repo-wide `amwr` grant (ai-config#3946, step 3): a line that is exactly
# AMWR_MARKER, outside any fenced code block, in the root AGENTS.md of the
# repository's DEFAULT branch. It is read from the default branch only
# (Ezra's card, 2026-11-20: "read from main only"), so a PR cannot grant
# itself, and the mwr gates refuse a PR that changes the root AGENTS.md, so
# an mwr merge cannot switch it on either.
AMWR_FILE = "AGENTS.md"
AMWR_MARKER = "<!-- amwr: on -->"
AMWR_FETCH_BUDGET_S = 6.0
AMWR_TARGET_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
AMWR_FENCE_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")


def amwr_marked(text) -> bool:
    """Whether `text` (an AGENTS.md) holds the amwr marker as a line of its own.

    A line inside a fenced code block does not count, so a document that
    shows the marker as an example does not switch the grant on, and neither
    does an indented code block (four spaces or a tab). Up to three leading
    spaces and any trailing whitespace are ignored; anything else on the line
    is not.

    This reads line by line and only approximates CommonMark: it can misread a
    marker inside a multi-line HTML comment, or in a fence whose info string
    holds a backtick. Only someone who can already merge to the default branch
    can write that file (ai-config#6048).
    """
    if not isinstance(text, str):
        return False
    fence = None
    for line in text.splitlines():
        match = AMWR_FENCE_RE.match(line)
        if match:
            mark = match.group(1)
            if fence is None:
                fence = mark[0] * len(mark)
            elif mark[0] == fence[0] and len(mark) >= len(fence):
                fence = None
            continue
        # Up to three leading spaces, as for a fence; four or a tab make an
        # indented code block, which only shows the marker.
        bare = line.rstrip()
        indent = len(bare) - len(bare.lstrip(" "))
        if fence is None and indent <= 3 and bare.lstrip(" ") == AMWR_MARKER:
            return True
    return False


def fetch_default_branch_agents_md(target: str) -> str | None:
    """The root AGENTS.md of `target`'s default branch, or None.

    The contents route with no `ref` reads the default branch. Uses `gh api`,
    and direct REST only when `gh` is absent or cannot start: a `gh` that ran
    and failed is not retried. Any failure, a missing file included, is None.
    """
    if not isinstance(target, str) or not AMWR_TARGET_RE.match(target.strip()):
        return None
    target = target.strip()
    if any(part.strip(".") == "" for part in target.split("/")):
        return None  # "." or ".." is a path step, not a name
    route = f"repos/{target}/contents/{AMWR_FILE}"
    deadline = time.monotonic() + AMWR_FETCH_BUDGET_S
    if shutil.which("gh"):
        try:
            out = subprocess.run(
                ["gh", "api", "-H", "Accept: application/vnd.github.raw", route],
                capture_output=True, text=True, timeout=AMWR_FETCH_BUDGET_S, check=False,
            )
        except subprocess.SubprocessError:
            return None
        except OSError:
            out = None
        if out is not None:
            return out.stdout if out.returncode == 0 else None
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    headers = {"User-Agent": INFRA_FETCH_USER_AGENT,
               "Accept": "application/vnd.github.raw"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        req = urllib.request.Request(f"https://api.github.com/{route}", headers=headers)
        with urllib.request.urlopen(req, timeout=remaining) as resp:
            return resp.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, ValueError):
        return None


# Setting this to "1" turns the amwr read off: no network read, and no amwr
# grant. It can only take a grant away, never give one, so the test suites
# set it to stay offline.
AMWR_OFF_ENV = "AI_CONFIG_AMWR_OFF"
_AMWR_CACHE: dict = {}


def repo_amwr(target) -> bool:
    """Whether `target` ("owner/name") carries the amwr marker on its default
    branch. Fails closed: a read failure is False, and the failure is
    reported on stderr, so a grant that never applies is visible. Each
    repository is read at most once per hook process."""
    if os.environ.get(AMWR_OFF_ENV) == "1":
        return False
    key = str(target or "").strip().lower()
    if key in _AMWR_CACHE:
        return _AMWR_CACHE[key]
    text = fetch_default_branch_agents_md(target)
    if text is None:
        print(f"no-unauthorized-merge: could not read {AMWR_FILE} on the default "
              f"branch of {target}; no amwr grant", file=sys.stderr)
        result = False
    else:
        result = amwr_marked(text)
    _AMWR_CACHE[key] = result
    return result


def _queued_prompt(rec) -> str | None:
    """The text of a message the user typed while the agent was working, or None.

    Claude Code records it as an `attachment` of type `queued_command`.
    Task notifications and peer messages are skipped, as
    no-unapproved-announcement.py and no-unnamed-repo-pr.py skip them.
    """
    if not isinstance(rec, dict) or rec.get("isSidechain"):
        return None
    att = rec.get("attachment")
    if not isinstance(att, dict) or att.get("type") != "queued_command":
        return None
    if att.get("commandMode") == "task-notification":
        return None
    origin = att.get("origin")
    if isinstance(origin, dict) and origin.get("kind") == "peer":
        return None
    return str(att.get("prompt") or "")


def transcript_mwr_grant(payload: dict | None = None, target: str | None = None,
                         number: int | None = None) -> bool:
    """Whether the user typed an `mwr`/`mwrs` grant that covers this merge (ai-config#3946).

    Read from the transcript with the merge-word hook's `mwr_grant()`, as
    transcript_merge_grant() reads `mwc`; no file marker. Only a whole
    message that is the grant counts ("mwr #5940", "mwrs").

    The grant covers a PR merge only: the caller must have determined the
    one repository (`target`) and PR `number` of a `gh pr merge`, a
    `gh api .../pulls/N/merge` or the MCP merge tool. Anything else, a
    branch merge through `repos/O/R/merges` included, gets no mwr grant,
    blanket or named, since no CI gate reads those routes.

    A grant that names its PRs covers those PRs only; `mwrs` alone covers
    every PR merge of the session. A bare `mwr` names no PR and grants
    nothing, and neither does a repo-less "#N" or "PR N" (round 4): a
    checkout's origin cannot stand in for the repository, since the agent
    chooses the cwd. A bare "name#N" means Morrison-Lab/name (`_mwr_spec`).
    A later revocation, the mwr-only kind included, clears every mwr grant
    before it, and so does one the user typed while the agent was working
    (a `queued_command` record), which can revoke but never grant.
    Only an allowlisted record starts a grant (`_mwr_grant_source`, round
    7): a typed CLI prompt (no `promptSource`, no `origin`, text not opening
    with `<`), or an SDK principal wake (`promptSource == "sdk"`, an
    `origin` of kind "human", text opening with `<wake`, and a `<message>`
    tag with double-quoted from="human", trust="principal" and
    trigger="true"). Every other record can only revoke, and
    `<cited author="user">` never grants.

    The repo-wide `amwr` marker (`repo_amwr`, step 3) also covers every PR
    of a repository whose default-branch root AGENTS.md holds it, unless
    the user revoked mwr earlier in the session. It still needs a readable
    transcript, like every other grant here.

    This is PERMISSION only. block-merge-without-clean-checker.py still
    needs the checker's MERGE-READY line for the merge's own head, and only
    under this grant does that line stand in for FULLY CLEAN. Fails closed:
    any read error is no grant.
    """
    if not isinstance(target, str) or not target.strip() or number is None:
        return False
    path = (payload or {}).get("transcript_path") or (payload or {}).get("transcriptPath")
    if not isinstance(path, str) or not path.strip() or not os.path.isfile(path.strip()):
        return False
    detector = _load_merge_word_detector()
    if (detector is None or not hasattr(detector, "mwr_grant")
            or not hasattr(detector, "revokes_mwr")):
        return False
    blanket = False
    named = set()   # ("owner/name", number)
    revoked = False
    try:
        for rec in _transcript_records(path.strip()):
            queued = _queued_prompt(rec)
            if queued is not None:
                # Typed mid-turn: it can only revoke (round 4, finding 1).
                if detector.revokes_mwr(queued):
                    blanket, named, revoked = False, set(), True
                continue
            prompt = _prompt_text(rec)
            if prompt is None:
                continue
            if detector.revokes_mwr(prompt):
                blanket, named, revoked = False, set(), True
                continue
            # Only an allowlisted record can START a grant (round 7): a typed
            # CLI prompt, or an SDK principal wake with a human origin. Any
            # other record, promptSource "system" or an SDK record with no
            # origin included, was read above for revocation only.
            source = _mwr_grant_source(rec)
            if source == "typed":
                grant = detector.mwr_grant(prompt)
            elif source == "sdk":
                grant = detector.mwr_grant(prompt, sdk=True)
            else:
                continue
            if grant == detector.MWR_ALL:
                blanket = True
                continue
            for ref_repo, ref_num in grant or ():
                spec = _mwr_spec(ref_repo)
                if spec is not None:
                    named.add((spec, ref_num))
    except Exception as exc:
        print(f"no-unauthorized-merge: mwr-grant read failed ({exc})", file=sys.stderr)
        return False
    if blanket or (target.strip().lower(), number) in named:
        return True
    # The repo-wide amwr marker (step 3) covers every PR of its repository,
    # until the user revokes mwr in this session: after any revocation only
    # a later typed grant counts.
    if revoked:
        return False
    return repo_amwr(target)


def check_mwc_active(payload: dict | None = None) -> bool:
    if transcript_merge_grant(payload):
        return True
    # A marker counts only beside the user's typed grant (ai-config#5959): an
    # agent can create a file in many ways no command parser models, and a
    # marker must not outlive a later typed revocation.
    if not typed_mwc_on_record(payload):
        return False
    try:
        current_session = resolve_session_id(payload)
        if not current_session:
            return False

        sanitized_session = sanitize(current_session)
        for common_dir in get_git_common_dirs():
            reg_dir = common_dir / "ai-sessions"
            if not reg_dir.exists():
                continue
            mwc_file = reg_dir / f"{sanitized_session}.mwc"
            if mwc_file.exists():
                sess_file = reg_dir / f"{sanitized_session}.session"
                if sess_file.exists() and is_session_alive(sess_file):
                    return True
    except Exception:
        pass
    return False


def mwc_diagnosis(payload: dict | None = None) -> str:
    """The diagnosis line, which can never raise.

    A crash inside this PreToolUse hook exits 1 and does not stop the command,
    so the merge would go through; check_mwc_active guards its own filesystem
    walk the same way.
    """
    try:
        return _mwc_diagnosis(payload)
    except Exception as exc:
        return f"Grant lookup: the diagnosis itself failed ({type(exc).__name__}); the refusal stands."


def _mwc_diagnosis(payload: dict | None = None) -> str:
    """One sentence saying which id the grant lookup used and what it found.

    Mirrors check_mwc_active, case for case, so a refusal names the actual
    reason instead of a generic "run enable-mwc" (ai-config#4950): a live
    grant under a different id, a marker whose session record is missing, and
    a marker whose session reads dead each need a different remedy.
    """
    current = resolve_session_id(payload)
    if not current:
        return ("Grant lookup: no session id in the hook payload or in "
                "AI_SESSION_ID / CLAUDE_SESSION_ID, so no grant could be found.")
    sanitized = sanitize(current)
    seen_dirs = 0
    for common_dir in get_git_common_dirs():
        reg_dir = common_dir / "ai-sessions"
        if not reg_dir.exists():
            continue
        seen_dirs += 1
        mwc_file = reg_dir / f"{sanitized}.mwc"
        sess_file = reg_dir / f"{sanitized}.session"
        if not mwc_file.exists():
            continue
        if not sess_file.exists():
            return (f"Grant lookup for session id `{sanitized}`: found the mwc marker "
                    f"{mwc_file} but no session record {sess_file.name}, so the grant "
                    "does not count. Re-run `ai-session.sh enable-mwc --id "
                    f"{sanitized}`, which writes both.")
        if not is_session_alive(sess_file):
            return (f"Grant lookup for session id `{sanitized}`: found the mwc marker and "
                    f"{sess_file.name}, but the session reads dead (its pid is gone or its "
                    "heartbeat is over 30 minutes old). Refresh it with "
                    f"`ai-session.sh heartbeat --id {sanitized}`, then retry.")
    where = (f"searched {seen_dirs} ai-sessions director{'y' if seen_dirs == 1 else 'ies'}"
             if seen_dirs else "found no ai-sessions directory")
    return (f"Grant lookup for session id `{sanitized}`: no mwc marker under that id "
            f"({where}). If the user granted /mwc under a different id, run "
            f"`ai-session.sh enable-mwc --id {sanitized}`.")


# A whole command that only prints or searches for literal text: `echo`, `printf`
# or `grep` with plain or fully quoted words, sent nowhere or to a `.md` or
# `.txt` file, alone or joined by `;` or `&&` (ai-config#6924). The segment
# split below cuts at a `;` or `(` inside such a quote and reads the rest of
# the sentence as a command. The form is closed on purpose: a pipe, an
# expansion, a second kind of command (`bash note.md`) or any other word falls
# outside it and is read as before.
#
# `printf` can run code held in its operands: `printf -v 'a[$(cmd)]' x`, or in
# zsh `printf %d 'path[$(cmd)]'`. So its first word may not start with `-`, and
# no later word may hold a `[`.
_LITERAL_WORD = r"""(?:'[^']*'|"[^"$`\\!]*"|[\w./:=,+%@-]+)"""
_PRINTF_FORMAT = r"""(?![\"']*-)""" + _LITERAL_WORD
_PRINTF_OPERAND = r"""(?:'[^'\[]*'|"[^"$`\\!\[]*"|[\w./:=,+%@-]+)"""
_LITERAL_TEXT_STATEMENT = (
    r"(?:(?:echo|grep)(?:[ ]+" + _LITERAL_WORD + r")+"
    r"|printf[ ]+" + _PRINTF_FORMAT + r"(?:[ ]+" + _PRINTF_OPERAND + r")*)"
    r"(?:[ ]*>>?[ ]*(?:~/)?[\w./-]+\.(?:md|txt)(?![\w./-]))?")
_LITERAL_TEXT_COMMAND = re.compile(
    r"\s*" + _LITERAL_TEXT_STATEMENT
    + r"(?:[ ]*(?:;|&&)[ ]*" + _LITERAL_TEXT_STATEMENT + r")*\s*")


# What matters to finding the `)` that closes a `$( )`. A `case` pattern's `)`
# closes nothing, so a `case` is open until its `esac`.
_SUBSTITUTION_PART = re.compile(
    r"""\\.|\$\(|\$'|\(\(|[()"'`\n]|<<<|<<(?P<dash>-?)[ \t]*(?P<quote>['"]?)\\?(?P<word>[^\s;&|<>()'"`$\\]+)(?P=quote)
    (?=[\s;&|<>()]|$)|(?<![^\s;&|(])\#|(?<![^\s;&|()])(?:case(?=\s)|esac(?![\w-]))""", re.DOTALL | re.VERBOSE)
# What may stand before a `case` that opens a construct, not `echo case`.
_BEFORE_CASE = re.compile(
    r"(?:^|[\n;&|(){}!]|(?<![\w-])(?:if|then|elif|else|while|until|do|time))[ \t]*$")
HEREDOC_TEXT = "<<"
_ANSI_C_END = re.compile(r"(?:\\.|[^'\\])*'", re.DOTALL)
SUBSTITUTION_DEPTH = 4


def misread_substitutions(text: str, heredoc: bool = False) -> list:
    """The body of each outermost `$( )` in `text` that holds a `)`.

    The masks above read a `$( )` as ending at its first `)`, and blank what
    follows as prose: `echo "$(case x in x) <merge>;; esac)"` hid a merge that
    runs (ai-config#4404). `offending` reads each body again as a command of
    its own, so a misreading here can only miss a merge, never excuse one that
    the masks left visible. The scan stops at a `$( )` that never closes.

    The lines of a heredoc are not commands. With a quoted delimiter they are
    skipped; else they are read as `heredoc` text, where only a `$( )` or a
    backtick runs. Only a `<<` outside quotes, comments and `(( ))` opens one,
    and one with no closing line runs to the end.
    """
    closers, end = {}, -1  # where each line that could close a heredoc ends
    for line in text.split("\n"):
        end += len(line) + 1
        closers.setdefault(("", line), []).append(end)
        closers.setdefault(("-", line.lstrip("\t")), []).append(end)
    bodies, stack, heredocs, start, i = [], [HEREDOC_TEXT] if heredoc else [], [], 0, 0
    while m := _SUBSTITUTION_PART.search(text, i):
        part, i = m.group(), m.end()
        top = stack[-1] if stack else ""
        if part == "$(":
            if "$(" not in stack:
                start = i
            stack.append(part)
        elif part == '"' and top != HEREDOC_TEXT:
            stack.pop() if top == '"' else stack.append(part)
        elif top in ('"', HEREDOC_TEXT):
            i = m.start() + 1 if part == "$'" else i
        elif part == "\n":
            for dash, word, quoted in heredocs:
                ends = closers.get((dash, word), [])
                n = bisect.bisect_left(ends, i + len(word))
                closed = n < len(ends)
                end = ends[n] if closed else len(text)
                if not (quoted and closed) and "$(" not in stack:
                    bodies += misread_substitutions(text[i:end], heredoc=True)
                i = end
            heredocs = []
        elif part in "'`":
            i = text.find(part, i) + 1
            if not i:
                break
        elif part == "$'":
            end = _ANSI_C_END.match(text, i)
            if not end:
                break
            i = end.end()
        elif part == "#":
            i = text.find("\n", i)
            if i < 0:
                break
        elif m["word"]:
            if "((" not in stack:
                heredocs.append((m["dash"], m["word"], bool(m["quote"])))
        elif part == "((":
            stack += [part, part]
        elif not top:
            continue
        elif part == "case" and not _BEFORE_CASE.search(text[max(0, i - 80):i - 4]):
            continue
        elif part in ("(", "case"):
            stack.append("((" if text.endswith("$((", 0, i) else part)
        elif (part == ")" and top != "case") or (part == "esac" and top == "case"):
            stack.pop()
            if "$(" not in stack and ")" in text[start:i - 1]:
                bodies.append(text[start:i - 1])
    return bodies


def offending(command: str, payload: dict | None = None, depth: int = 0):
    """The first unauthorized merge in `command`, or None."""
    hit = offending_as_masked(command, payload)
    if hit is not None or depth == SUBSTITUTION_DEPTH:
        return hit
    text = re.sub(r"\\\n", "", command)
    hits = (offending(body, payload, depth + 1) for body in misread_substitutions(text))
    return next((hit for hit in hits if hit is not None), None)


def offending_as_masked(command: str, payload: dict | None = None):
    if _LITERAL_TEXT_COMMAND.fullmatch(command):
        return None
    # 1. Normalize bash backslash-newline line continuations (matching bash semantics: remove backslash and newline without inserting a space)
    norm_command = re.sub(r"\\\n", "", command)
    # 2. Mask heredoc bodies BEFORE unquote_words, which would otherwise strip
    #    the quotes off a `<<'EOF'` delimiter and make an inert body look live.
    #    Length-preserving, so later slice offsets stay aligned.
    heredoc_masked = mask_heredocs(norm_command)
    # 3. Normalize single-word token quote removal (e.g. "gh" -> gh, "pr" -> pr, "merge" -> merge, g""h -> gh)
    unquoted_command = unquote_words(heredoc_masked)
    # 4. Mask prose payloads across the entire command BEFORE splitting on separators/newlines
    masked_command = mask_payloads(unquoted_command)

    # 5. Use finditer on masked_command to derive exact character slice offsets for unquoted_command
    matches = list(SPLIT.finditer(masked_command))
    starts = [0] + [m.end() for m in matches]
    ends = [m.start() for m in matches] + [len(masked_command)]

    # 6. Two passes, both length-preserving so the same offsets slice both.
    #    Pass 1 (narrow LEAD, raw text) is what still sees a `gh api graphql`
    #    mutation, whose payload pass 2 has masked. It no longer carries the
    #    executor's quoted operand -- mask_inert_quotes keeps that live now.
    #    Pass 2 (permissive LEAD, quote-masked text) is strictly ADDITIVE: it
    #    stops asking which constructs may precede a command word -- an
    #    enumeration two review rounds showed cannot be finished -- and instead
    #    removes the text that cannot execute. See PERMISSIVE_LEAD.
    inert_command = mask_inert_quotes(masked_command, unquoted_command)
    # Text piped into a shell is a script, wherever its quotes sit: SPLIT puts
    # `echo "gh pr merge N"` and `| bash` in different segments, so the quote
    # has no executor before it in its own segment and pass 2 masks it as
    # prose (ai-config#3639). In a statement that feeds stdin to an executor,
    # pass 2 reads the quote-UNmasked text instead, with each quote character
    # blanked (length-preserving) so the command word inside a quoted span
    # sits at a command position. Only that statement: another one joined by
    # `;` or `&&` keeps its quotes masked. The grant and label checks below
    # read the same view, so they see the merge pass 2 found. Detection reads
    # the quote-masked text, so a pipe-to-shell merely quoted in a body does
    # not trigger it.
    inert_command = unmask_piped_statements(inert_command, masked_command)

    for start, end in zip(starts, ends):
        orig_seg = unquoted_command[start:end]
        if has_allow_override(orig_seg):
            continue
        hit = None
        for seg, patterns in (
            (masked_command[start:end], MERGE_PATTERNS),
            (inert_command[start:end], PERMISSIVE_MERGE_PATTERNS),
        ):
            for pattern, label in patterns:
                if re.search(pattern, seg):
                    hit = label
                    break
            if hit is not None:
                break
        # An HTTP client call (ai-config#6779). Its labels are carried apart
        # from the gh ones because the grants below read their target from
        # gh's flags: a segment holding both, such as
        # `curl .../repos/O/R/merges -d "$(gh pr merge 1 -R <granted repo>)"`,
        # must not be allowed by a grant that saw only the gh merge.
        http_labels = http_client_merge_labels(
            orig_seg, masked_command[start:end], inert_command[start:end])
        if hit is None and not http_labels:
            continue
        if http_labels:
            labels = http_labels | matched_merge_labels(
                masked_command[start:end], inert_command[start:end])
            if not BRANCH_MERGE_LABELS & labels and check_mwc_active(payload):
                continue  # Allowed via active MWC session grant
            if HTTP_UNRESOLVED_LABEL in labels:
                note = HTTP_UNRESOLVED_TEXT
            else:
                note = BRANCH_MERGE_TEXT if BRANCH_MERGE_LABELS & labels else ""
            return labels, orig_seg.strip(), note
        # A blanket mwc grants PR merges only (ai-config#5959, gap 2). A
        # `repos/O/R/merges` write merges a branch with no PR, so the
        # checker and review gates, which key on a PR number, never see it,
        # and it would skip every CI and review gate. Every matched label is
        # read, not `hit`: a branch merge carrying a decoy `pulls/N/merge`
        # string matches the PR label first (ai-config#1362).
        if (not BRANCH_MERGE_LABELS & matched_merge_labels(masked_command[start:end],
                                                           inert_command[start:end])
                and check_mwc_active(payload)):
            continue  # Allowed via active MWC session grant
        # A typed "merge PR N" grants that PR (ai-config#5703), and the infra
        # grant an infra PR pinned to its head, but only for a command that
        # is exactly one of `fixed_form_merge`'s forms: never --auto, which
        # merges whatever the PR holds once checks pass.
        fixed = fixed_form_merge(command)
        if fixed and transcript_named_grant(payload, fixed[0], fixed[1]):
            continue
        # No mwr grant on this route (round 12): a typed `mwr`/`mwrs` grants
        # the MCP merge tool only (check_mcp_merge), whose input is strict.
        # A free-form gh or curl command is parsed here differently from
        # how gh, curl or the server read it (a decoy path in a field, a
        # repeated --repo, a sha pin the server ignores), so under mwr alone
        # it is denied as if no grant existed.
        if standing_grant_target(masked_command[start:end], inert_command[start:end]):
            continue  # Allowed via the standing per-repository grant
        if fixed and fixed[2] and infra_grant_applies(*fixed):
            continue  # Allowed via the standing infra-PR grant
        # Report every interpretation this segment matches, not just the
        # first: `hit` alone can name the wrong merge type when a segment
        # satisfies several patterns at once (ai-config#1362) -- a real
        # BRANCH merge carrying a forged `pulls/N/merge` substring reads as
        # "gh api PR merge", pointing whoever is debugging the refusal at
        # patterns that explain nothing.
        labels = matched_merge_labels(masked_command[start:end], inert_command[start:end])
        note = ""
        if payload is not None and transcript_mwr_grant(
                payload, granted_merge_target(masked_command[start:end], inert_command[start:end]),
                merge_pr_number(inert_command[start:end])):
            note = MWR_MCP_ONLY_TEXT
        if BRANCH_MERGE_LABELS & labels:
            note = (note + "\n\n" if note else "") + BRANCH_MERGE_TEXT
        return labels, orig_seg.strip(), note
    return None


def is_mcp_merge_tool(tool_name: str) -> bool:
    if not tool_name:
        return False
    name = tool_name.lower()
    return bool(re.search(r"(?:^|__)(?:merge_pull_request|(?:enable|disable)_(?:pull_request_|pr_)?auto_merge)$", name))


MCP_PULL_KEYS = ("pullNumber", "pull_number", "number")


def mcp_pull_number(tool_input: dict) -> tuple[bool, object]:
    """(ok, value) for the PR number of an MCP merge input.

    The GitHub MCP server acts on `pullNumber` and ignores unknown keys, so a
    call carrying `pull_number=5, pullNumber=6` merges PR 6, while a hook
    that read `pull_number` first would check PR 5. When more than one of
    MCP_PULL_KEYS is present and their values differ after `str().strip()`,
    ok is False and the caller denies; otherwise the value is `pullNumber`'s,
    or the one alternate key's. Every merge hook reads the repository from
    `owner` and `repo` only, the server's own keys, so those need no such
    check. The same logic is copied in block-merge-without-clean-checker.py
    and enforce-mwc-review-gate.py, which cannot import this file.
    """
    present = [tool_input[k] for k in MCP_PULL_KEYS
               if k in tool_input and tool_input[k] is not None]
    if len({str(v).strip() for v in present}) > 1:
        return False, None
    return True, (present[0] if present else None)


# The keys of the GitHub MCP merge tool's input schema (round 12). Under an
# mwr grant with no other authority, the input may hold these keys only.
MWR_MCP_KEYS = frozenset({"owner", "repo", "pullNumber", "expectedHeadSha",
                          "merge_method", "commit_title", "commit_message"})
MWR_SHA40 = re.compile(r"[0-9a-f]{40}")

MWR_MCP_ONLY_TEXT = (
    "Under an `mwr` or `mwrs` grant with no other authority, the only merge route "
    "is the MCP merge tool `mcp__github__merge_pull_request`, with `owner`, `repo`, "
    "`pullNumber`, and `expectedHeadSha` set to the full 40-character lowercase head "
    "sha, and no key outside the tool's schema (`owner`, `repo`, `pullNumber`, "
    "`expectedHeadSha`, `merge_method`, `commit_title`, `commit_message`). A `gh` or "
    "`curl` merge is refused under `mwr`, since the hooks cannot read its target and "
    "sha pin the way gh, curl and the server do."
)


def mwr_mcp_input_problem(tool_input) -> str:
    """Return "" when an MCP merge input is strict enough for an mwr-only merge, else why not.

    Round 12: an mwr-only merge goes through the MCP merge tool alone, with
    every key in MWR_MCP_KEYS (so no `pull_number`, `number` or
    `expected_head_sha` the server ignores), non-empty string `owner` and
    `repo`, a `pullNumber` that is an int or a string of ASCII digits, and an
    `expectedHeadSha` of exactly 40 lowercase hex characters, which GitHub
    enforces at merge time. block-merge-without-clean-checker.py and
    enforce-mwc-review-gate.py read this function as the one copy.
    """
    if not isinstance(tool_input, dict):
        return "the tool input is not an object."
    extra = sorted(str(k) for k in tool_input if k not in MWR_MCP_KEYS)
    if extra:
        return f"the input holds keys outside the tool schema: {extra!r}."
    for key in ("owner", "repo"):
        val = tool_input.get(key)
        if not isinstance(val, str) or not val.strip():
            return f"`{key}` is missing or not a non-empty string."
    num = tool_input.get("pullNumber")
    if isinstance(num, bool) or not (
            (isinstance(num, int) and num > 0)
            or (isinstance(num, str) and re.fullmatch(r"[0-9]+", num) and int(num) > 0)):
        return f"`pullNumber` is not a positive int or digit string: {num!r}."
    sha = tool_input.get("expectedHeadSha")
    if not isinstance(sha, str) or not MWR_SHA40.fullmatch(sha):
        return f"`expectedHeadSha` is not 40 lowercase hex characters: {sha!r}."
    return ""


def check_mcp_merge(payload: dict) -> tuple[str, str] | tuple[str, str, str] | None:
    tool_input = payload.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    tool_name = payload.get("tool_name") or "mcp__github__merge_pull_request"

    # Conflicting PR-number keys: the server merges `pullNumber` while a
    # grant check could read another key, so no grant or override applies.
    if not mcp_pull_number(tool_input)[0]:
        keys = {k: tool_input[k] for k in MCP_PULL_KEYS if k in tool_input}
        return tool_name, f"{tool_name}(conflicting PR number keys {keys!r})"

    if tool_input.get("allow_merge") in (1, "1", True) or tool_input.get("ALLOW_MERGE") in (1, "1", True):
        return None

    if check_mwc_active(payload):
        return None

    owner = tool_input.get("owner")
    repo = tool_input.get("repo")
    if isinstance(owner, str) and isinstance(repo, str) and owner.strip() and repo.strip():
        target = f"{owner.strip()}/{repo.strip()}".lower()
        if target in STANDING_MERGE_GRANT_REPOS:
            return None

    pull_num = mcp_pull_number(tool_input)[1]
    pull_num = "" if pull_num is None else pull_num
    # A typed "merge PR N" grants that PR through the merge tool only, not
    # auto-merge (ai-config#5703).
    if (tool_name.lower().endswith("merge_pull_request")
            and str(pull_num).strip().isdigit()
            and transcript_named_grant(
                payload,
                f"{owner.strip()}/{repo.strip()}" if isinstance(owner, str) and isinstance(repo, str)
                and owner.strip() and repo.strip() else None,
                int(str(pull_num).strip()))):
        return None
    # A typed `mwr`/`mwrs` grants the merge tool only, not auto-merge
    # (ai-config#3946), and only on a strict input (round 12).
    mwr_problem = ""
    if (tool_name.lower().endswith("merge_pull_request")
            and transcript_mwr_grant(
                payload,
                f"{owner.strip()}/{repo.strip()}" if isinstance(owner, str) and isinstance(repo, str)
                and owner.strip() and repo.strip() else None,
                int(str(pull_num).strip()) if str(pull_num).strip().isdigit() else None)):
        mwr_problem = mwr_mcp_input_problem(tool_input)
        if not mwr_problem:
            return None
    mcp_sha = tool_input.get("expectedHeadSha") or tool_input.get("expected_head_sha") or ""
    # The infra-PR grant covers the merge tool only: enabling auto-merge
    # merges whatever the PR holds when checks pass, not what it holds now.
    if (tool_name.lower().endswith("merge_pull_request")
            and isinstance(owner, str) and isinstance(repo, str)
            and str(pull_num).strip().isdigit()
            and isinstance(mcp_sha, str) and mcp_sha.strip()
            and infra_grant_applies(f"{owner.strip()}/{repo.strip()}", int(str(pull_num).strip()), mcp_sha.strip())):
        return None
    segment = f"{tool_name}(owner='{owner}', repo='{repo}', pull='{pull_num}')"
    if mwr_problem:
        return tool_name, segment, f"The mwr grant does not apply: {mwr_problem} {MWR_MCP_ONLY_TEXT}"
    return tool_name, segment


def _join_labels(labels) -> str:
    """Render a set of matched merge-type labels as backtick-quoted prose:
    one label alone, two joined by "and", three or more Oxford-commaed."""
    quoted = sorted(f"`{label}`" for label in labels)
    if len(quoted) == 1:
        return quoted[0]
    if len(quoted) == 2:
        return f"{quoted[0]} and {quoted[1]}"
    return ", ".join(quoted[:-1]) + f", and {quoted[-1]}"


# A self-granted mwc marker (ai-config#5959). The authority is on the read side:
# check_mwc_active() honours a marker only beside the user's typed grant on record
# (typed_mwc_on_record: the transcript, else the ledger). The command checks below
# are a best-effort second layer that names the problem before the merge.
_SEGMENT_BREAKS = frozenset(";&|\n()`")


def _split_segments(body: str) -> list:
    """Simple commands of `body`, split at unquoted `;`, `&`, `|`, newline, parentheses
    and backticks, so a quoted commit message stays one word and `$(...)` its own segment.

    A `|` or `&` that is part of a redirect (`>|`, `>&`, `&>`) does not split, and an
    unquoted `#` that starts a word comments out the rest of the line, as in bash.
    """
    segments, current, quote, i = [], [], None, 0
    while i < len(body):
        ch = body[i]
        if quote:
            current.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < len(body):
                current.append(body[i + 1])
                i += 1
            elif ch == quote:
                quote = None
        elif ch == "\\" and i + 1 < len(body):
            current.extend((ch, body[i + 1]))
            i += 1
        elif ch in "'\"":
            quote = ch
            current.append(ch)
        elif ch == "#" and (not current or current[-1].isspace()):
            while i + 1 < len(body) and body[i + 1] != "\n":
                i += 1
        elif ch in "|&" and ((current and current[-1] == ">")
                             or (ch == "&" and i + 1 < len(body) and body[i + 1] == ">")):
            current.append(ch)
        elif ch in _SEGMENT_BREAKS:
            segments.append("".join(current))
            current = []
        else:
            current.append(ch)
        i += 1
    segments.append("".join(current))
    return segments


_READ_ONLY_WORDS = frozenset({
    "echo", "printf", "grep", "egrep", "fgrep", "rg", "git", "cat", "less", "head",
    "tail", "awk", "wc", "ls", "test", "[", "true", "false", ":", "gh", "stat", "file",
    "find", "diff",
})
# Commands that `_runs_enable_mwc` treats as mentioning `enable-mwc` rather than running it.
# The typed-grant ledger's parent directory under ~/.claude (a computed name is a known limit).
_LEDGER_NAMES = ("ai-config-state",)
# The ledger and transcripts take a reader allowlist, since review rounds on
# #6785 kept finding writers a blocklist missed: a command naming one passes only
# when every segment is one of these readers (none runs a command or writes a file).
_PROTECTED_READERS = frozenset({"ls", "cat", "head", "tail", "wc", "grep", "egrep", "fgrep",
                                "stat", "diff", "echo", "printf", "test", "[", "jq",
                                "true", "false", ":"})
# A shell function or alias definition, which can rename a writer as a reader.
_DEFINES_COMMAND = re.compile(r"(?:^|[\s;&|(])(?:function|alias)\s|[A-Za-z_][\w.:-]*\s*\(\s*\)")
# Path-shaped tokens inside a word, so a path quoted in a `-c` script still counts.
_ARG_PATH_TOKEN = re.compile(r"[^\s'\"(),;=]+")
# A read-write redirect (`1<>file`), which opens and creates its target.
_READ_WRITE_REDIRECT = re.compile(r"\d*<>\s*(\S+)")
# Session transcripts: a forged user record in one reads as a typed grant.
TRANSCRIPT_WRITE_TEXT = (
    "MECHANISTIC PROHIBITION: a session transcript (`~/.claude/projects/**/*.jsonl`) is "
    "written only by the harness, since the merge guard reads typed grants from it "
    "(ai-config#5959).\n\n    Offending segment: {segment}\n\nA Bash command that names "
    "one may only read it, with a reader such as `cat`, `grep` or `jq`."
)
# `... | bash`: a shell reading its script from a pipe.
_PIPE_INTO_SHELL = re.compile(r"\|\s*(?:\S*/)?" + SHELL_NAME + r"\b(?:\s+-\S+)*\s*(?:$|[;&|)\n])")
_DEST_WRITERS = frozenset({"cp", "mv", "install", "ln", "rsync", "rename"})
_ALL_ARG_WRITERS = frozenset({"touch", "tee", "truncate", "mkdir", "mkfifo"})
_IN_PLACE_EDITORS = frozenset({"sed", "perl"})
_SHELL = re.compile(SHELL_NAME)
_PREFIX_WORDS = frozenset({"sudo", "env", "command", "exec", "nohup", "time", "nice",
                           "timeout", "stdbuf", "!", "builtin"})
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_REDIRECT_TARGET = re.compile(r"(?:^|[^<0-9])\d*(&>>?|>>?[|&]?)\s*(\S+)")
_SHELL_C = re.compile(r"^-[A-Za-z]*c[A-Za-z]*$")
_QUOTE_CHARS = re.compile(r"['\"\\]")
SELF_GRANT_MESSAGE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                                  "messages", "no-unauthorized-merge-self-grant.md")
SELF_GRANT_FALLBACK = (
    "MECHANISTIC PROHIBITION: writing the mwc marker requires the user's own typed grant "
    "(ai-config#5959).\n\n    Offending segment: {segment}\n\n"
    "No typed `mwc` from the user is on record in this session. Ask the user.{ledger_note}"
)


def _self_grant_text(segment: str, ledger_note: str) -> str:
    """The self-grant deny reason, read from hooks/messages/ (a short fallback if unreadable)."""
    try:
        with open(SELF_GRANT_MESSAGE, encoding="utf-8") as fh:
            template = fh.read().rstrip("\n")
    except OSError:
        template = SELF_GRANT_FALLBACK
    # Fill the note first, so a segment that quotes "{ledger_note}" stays as typed.
    return template.replace("{ledger_note}", ledger_note).replace("{segment}", segment)



OTHER_ID_TEXT = (
    "MECHANISTIC PROHIBITION: `enable-mwc` may only record this session's own grant "
    "(ai-config#5959).\n\n    Offending segment: {segment}\n\n"
    "Its `--id` names a different session from the one this hook runs under, and a grant "
    "typed here does not extend to another session. Run it with this session's id, or "
    "have the user grant `mwc` in the other session."
)
LEDGER_WRITE_TEXT = (
    "MECHANISTIC PROHIBITION: the typed-grant ledger (`~/.claude/ai-config-state/merge-grants/`) "
    "is written only by remind-plain-english-merge-word.py, from the user's own prompts "
    "(ai-config#5959).\n\n    Offending segment: {segment}\n\nA Bash command that names "
    "that directory may only read it, with a reader such as `ls`, `cat`, `grep` or `jq` "
    "and no redirect onto it. If the user "
    "granted `mwc` and it was not recorded, say so and ask them to type it again."
)


def _segment_words(segment: str) -> list:
    """The segment's words, dequoted, with leading assignments and prefix commands removed."""
    import shlex
    try:
        words = shlex.split(segment)
    except ValueError:
        words = [_QUOTE_CHARS.sub("", w) for w in segment.split()]
    while words and (_ASSIGNMENT.match(words[0]) or os.path.basename(words[0]) in _PREFIX_WORDS
                     or (words[0].startswith("-") and len(words) > 1)):
        words = words[1:]
    return words


def _redirect_targets(segment: str) -> list:
    """The files a segment redirects into; a descriptor after `>&` (`2>&1`, `>&-`) is not a file."""
    targets = []
    for m in _REDIRECT_TARGET.finditer(segment):
        operator, target = m.group(1), _QUOTE_CHARS.sub("", m.group(2))
        if operator.endswith("&") and re.fullmatch(r"\d+|-", target):
            continue
        targets.append(target)
    targets += [_QUOTE_CHARS.sub("", m.group(1)) for m in _READ_WRITE_REDIRECT.finditer(segment)]
    return targets


def _writes_path(segment: str, words: list, predicate) -> bool:
    """Whether the segment writes a path `predicate` accepts, through a redirect or a common writer.

    Used for the mwc marker, which the read side also guards; the ledger and
    transcripts use the reader allowlist in `_protected_problem` instead.
    """
    if any(predicate(t) for t in _redirect_targets(segment)):
        return True
    if not words:
        return False
    head = os.path.basename(words[0])
    args = [w for w in words[1:] if not w.startswith("-")]
    if head in _ALL_ARG_WRITERS:
        return any(predicate(w) for w in args)
    if head in _DEST_WRITERS:
        targets = args[-1:]
        targets += [words[i + 1] for i, w in enumerate(words[:-1]) if w in ("-t", "--target-directory")]
        targets += [w.split("=", 1)[1] for w in words if w.startswith("--target-directory=")]
        return any(predicate(w) for w in targets)
    if head == "dd":
        return any(w.startswith("of=") and predicate(w[3:]) for w in words[1:])
    if head == "sort":
        return any(predicate(w) for w in words[1:])  # sort -o (any spelling) onto a marker
    if head in _IN_PLACE_EDITORS and any(w.startswith("--in-place")
                                         or (w.startswith("-") and not w.startswith("--") and "i" in w[1:])
                                         for w in words[1:]):
        return any(predicate(w) for w in args)
    return False


def _is_mwc_marker(path: str) -> bool:
    low = path.lower()
    return low.endswith(".mwc") or (".mwc" in low and "ai-sessions" in low)


def _enable_mwc_ids(words: list):
    """The `--id` values an `enable-mwc` call names; [] when it names none."""
    ids = []
    for i, w in enumerate(words):
        if w == "--id" and i + 1 < len(words):
            ids.append(words[i + 1])
        elif w.startswith("--id="):
            ids.append(w[5:])
    return ids


def _runs_enable_mwc(words: list) -> bool:
    if "enable-mwc" not in words[1:]:
        return False
    head = os.path.basename(words[0])
    if head in _READ_ONLY_WORDS:
        return False
    return (any(os.path.basename(w) == "ai-session.sh" for w in words)
            or _SHELL.fullmatch(head) is not None or head in ("xargs", "eval", "source", ".")
            or any(w.startswith("$") for w in words[:words.index("enable-mwc")]))


def _unresolved(path: str) -> bool:
    """A path this hook cannot place on disk: a variable, or relative with no known cwd."""
    return path.startswith("$") or _is_relative_path(path)


def _slashed(path: str) -> str:
    """A path with forward slashes, the form every path test below matches on.

    `os.path` hands back backslashes on Windows, where a test for `/projects/`
    then matched nothing and let every write through (ai-config#5704).
    """
    return path.replace(os.sep, "/")


# Git Bash writes a drive as a directory: `/c/Users/me` is `C:/Users/me`.
_GIT_BASH_DRIVE = re.compile(r"^/([A-Za-z])(?=/|$)")


def _real_path(path: str) -> str:
    """The real path a shell or a file tool means by `path`, slashed."""
    if os.name == "nt":
        path = _GIT_BASH_DRIVE.sub(r"\1:", path)
    return _slashed(os.path.realpath(os.path.expanduser(path)))


def _norm_path(raw: str) -> str:
    return _slashed(os.path.normpath(raw))


def _rest_under(arg: str, root_name: str):
    """The part of `arg` below ~/.claude/<root_name> ("" for the root), or None; judged
    by realpath (`//`, `..`, symlinks), or by normalised text when unresolved."""
    if _unresolved(arg):
        low = _norm_path(arg).lower().rstrip("/") + "/"
        marker = f".claude/{root_name}/"
        return low.split(marker, 1)[1] if marker in low else None
    root = _real_path(f"~/.claude/{root_name}").lower()
    real = _real_path(arg).lower()
    if real == root:
        return ""
    return real[len(root) + 1:] + "/" if real.startswith(root + "/") else None


def _names_ledger(path: str) -> bool:
    return bool(path) and _rest_under(path, _LEDGER_NAMES[0]) is not None


def _in_projects_tree(path: str) -> bool:
    """Whether a path is anywhere under ~/.claude/projects, memory folders included."""
    return bool(path) and _rest_under(path, "projects") is not None


def _transcript_predicate(transcript):
    """A predicate for paths that name a session transcript (this session's, or any under ~/.claude/projects/)."""
    own = _real_path(transcript) if isinstance(transcript, str) and transcript.strip() else None

    def is_transcript(path: str) -> bool:
        if not path:
            return False
        # Anything under ~/.claude/projects but a memory folder: a directory
        # destination (`cp f ~/.claude/projects/p/`) writes transcripts too.
        rest = _rest_under(path, "projects")
        if rest is not None:
            return "/memory/" not in "/" + rest
        return bool(own) and _real_path(path) == own
    return is_transcript


def _is_relative_path(path: str) -> bool:
    # A drive (`C:/x`) is absolute; splitdrive() finds one only on Windows.
    return not path.startswith(("/", "~", "$")) and not os.path.splitdrive(path)[0]


def _cwd_walk(segments: list, start=None) -> list:
    """(segment, words, cwd) for each non-`cd` segment, following the `cd`s before it.

    cwd starts at `start` (the payload's cwd) and is normalised; `cd -`
    returns to the previous one. A relative `cd` from an unknown place keeps
    the relative path, since the ledger and transcript tests match on substrings.
    """
    walk = []
    cwd = _norm_path(os.path.expanduser(start)) if isinstance(start, str) and start.strip() else None
    previous, cdpath = None, None
    for seg in segments:
        if not seg:
            continue
        # `CDPATH=dir cd x` and `export CDPATH=dir` make a relative cd land under dir.
        m = re.search(r"(?:^|\s)CDPATH=['\"]?([^\s:'\"]+)", seg)
        if m:
            cdpath = m.group(1)
        words = _segment_words(seg)
        if words and words[0] in ("cd", "pushd", "popd"):
            target = "-" if words[0] == "popd" else \
                next((w for w in words[1:] if not w.startswith("-") or w == "-"), "~")
            if target == "-":
                cwd, previous = previous, cwd
                continue
            previous = cwd
            if _is_relative_path(target) and cdpath and not target.startswith("."):
                cwd = _norm_path(os.path.join(cdpath, target))
            elif _is_relative_path(target) and cwd:
                cwd = _norm_path(os.path.join(cwd, target))
            else:
                cwd = _norm_path(target)
            continue
        walk.append((seg, words, cwd))
    return walk


def _at(here, predicate):
    """`predicate` with a relative path resolved against `here` (when known)."""
    def resolved(path: str) -> bool:
        if here and _is_relative_path(path):
            return predicate(os.path.join(here, path))
        return predicate(path)
    return resolved


def _safe_redirects(segment: str, protected) -> bool:
    """Whether every redirect in the segment goes to a descriptor or to a plain,
    unquoted path that is not protected.

    Judged on the raw text, so a quoted, escaped or expanded target
    (`> "/tmp/a b/x"`, `> $D/x`) is refused rather than read as `/tmp/a`.
    """
    if _READ_WRITE_REDIRECT.search(segment):
        return False
    for m in _REDIRECT_TARGET.finditer(segment):
        operator, target = m.group(1), m.group(2)
        if operator.endswith("&") and re.fullmatch(r"\d+|-", target):
            continue
        if re.search(r"['\"\\$`]", target) or protected(target):
            return False
    return True


def _is_plain_read(segment: str, words: list, protected) -> bool:
    """Whether a segment is a plain reader: an allowlisted command called by bare
    name, with no assignment or prefix command before it and no redirect but to
    a descriptor or a plain, unprotected path."""
    import shlex
    try:
        raw = shlex.split(segment)
    except ValueError:
        return False
    if not raw or not words or raw[0] != words[0]:
        return False  # an assignment or a prefix command (env, sudo, ...) came first
    if "/" in words[0]:
        return False  # `/tmp/cat` or `./cat` can be anything
    # `sort` with no output option, `uniq` with at most one file, and `cut` only read.
    # (sort's long options include --compress-program, which runs a program.)
    filters = (words[0] == "sort" and not any(w.startswith("--") or (w.startswith("-") and "o" in w)
                                              for w in words[1:])) \
        or (words[0] == "uniq" and sum(w == "-" or not w.startswith("-") for w in words[1:]) <= 1) \
        or words[0] == "cut"
    if words[0] not in _PROTECTED_READERS and not filters:
        return False
    return _safe_redirects(segment, protected)


_MESSAGE_OPTIONS = frozenset({"-m", "--message", "-t", "--title", "-b", "--body"})
# `git log -S x`, `-G x` and `--grep x` take a search pattern, not a path.
_GIT_PATTERN_OPTIONS = frozenset({"-S", "-G", "--grep"})
_GREP_HEADS = frozenset({"grep", "egrep", "fgrep", "rg"})
_GH_FIELD_OPTIONS = frozenset({"-f", "-F", "--field", "--raw-field"})
# A command substitution or process substitution, quoted or not.
_SUBSTITUTION = re.compile(r"\$\(|`|<\(|>\(")


def _argument_words(segment: str) -> list:
    """The segment's words that can name a file: assignments and arguments,
    without the command name, bare options (`-p`), a grep-family search
    pattern, or git and gh prose (a message, title, body or `git log -S`
    pattern). Prose that holds a command substitution is kept, since the
    substitution runs."""
    import shlex
    try:
        raw = shlex.split(segment)
    except ValueError:
        raw = [_QUOTE_CHARS.sub("", w) for w in segment.split()]
    head = next((i for i, w in enumerate(raw) if not _ASSIGNMENT.match(w)), None)
    if head is None:
        return raw
    cmd, rest, kept = os.path.basename(raw[head]), raw[head + 1:], raw[:head]
    prose = set()
    if cmd in ("git", "gh"):
        prose |= _MESSAGE_OPTIONS
    if cmd == "git":
        prose |= _GIT_PATTERN_OPTIONS
    if cmd in _GREP_HEADS:
        prose |= {"-e", "--regexp"}
    pattern_pending = cmd in _GREP_HEADS or (cmd == "git" and "grep" in rest[:3])
    i = 0
    while i < len(rest):
        w = rest[i]
        nxt = rest[i + 1] if i + 1 < len(rest) else ""
        if w in prose or (cmd == "git" and re.fullmatch(r"-[a-zA-Z]+m", w)) \
                or (cmd == "gh" and w in _GH_FIELD_OPTIONS
                          and nxt.split("=", 1)[0] in ("body", "title")):
            if _SUBSTITUTION.search(nxt):
                kept.append(nxt)
            if w in ("-e", "--regexp"):
                pattern_pending = False
            i += 2
            continue
        if any(w.startswith(o + "=") for o in prose if o.startswith("--")):
            if _SUBSTITUTION.search(w):
                kept.append(w)
            i += 1
            continue
        if w.startswith("-") and "/" not in w and "=" not in w:
            i += 1
            continue
        if pattern_pending and not (cmd == "git" and w == "grep"):
            pattern_pending = False
            if not _SUBSTITUTION.search(w):
                i += 1
                continue
        kept.append(w)
        i += 1
    return kept


_QUOTED_CAT_HEREDOC = re.compile(r"\$\(\s*cat\s+<<-?\s*(['\"])(\w+)\1[ \t]*\n.*?\n\s*\2\s*\n\s*\)", re.DOTALL)
# The message option a `git`/`gh` segment gives that heredoc to; anywhere else it could hide a path.
_MESSAGE_OPTION = re.compile(r"(?:^|[;&|(\n])\s*(?:git|gh)\s[^;&|\n]*?(?:-a?m|--message=?|-b|--body=?|--title=?)\s*\"?$")


def _message_heredoc(m) -> str:
    return "MSG" if _MESSAGE_OPTION.search(m.string[:m.start()]) else m.group(0)


# `~/.claude` spelled with the variable. A bare `$HOME` is left alone, since
# harmless commands name it often (`HOME="$HOME" make test`), but not a longer
# path that leads back to it (`$HOME/.claude/..`).
_HOME_CLAUDE = re.compile(r"\$(?:HOME|\{HOME\})(/\.claude)?")


def _is_claude_ancestor(path: str) -> bool:
    """Whether a path is the home directory or ~/.claude itself."""
    m = _HOME_CLAUDE.fullmatch(_norm_path(path))
    if m and (m.group(1) or ".." in path):
        return True
    if not path or _unresolved(path):
        return False
    home = _real_path("~")
    return _real_path(path) in (home, f"{home}/.claude")


def _ledger_token(token: str, here) -> bool:
    """Whether a path token names the ledger. A token with no `/` and no known
    working directory (a word such as `ai-config-state`) does not count."""
    if "/" not in _slashed(token) and not here:
        return False
    return _at(here, _names_ledger)(token)


# One variable set to a plain value, and nothing run (`W=C:/x/y`). `PATH`, or
# `path` in zsh, could change which `awk` runs.
_ONLY_ASSIGNMENT = re.compile(r"""(?!PATH=|path=)[A-Za-z_]\w*=[\w./:~-]*""")
# `awk`, then any `-F` or `-v` options with a plain or single-quoted value, then
# the program: single-quoted, so the shell passes it on unchanged, and not
# starting with `-`, which awk would read as an option. `[ \t]` and not `\s`,
# since the shell keeps a carriage return inside a word.
_PLAIN_AWK = re.compile(
    r"""awk(?:[ \t]+-[Fv][ \t]*(?:'[^']+'|[\w.,:=/-]+))*[ \t]+'([^'-][^']*)'(?=[ \t]|$)""")


def _awk_program(segment: str):
    """The program of a `_PLAIN_AWK` call that holds no `system`, `|` or `@`, or None.

    Without those three, an awk program cannot start another command.
    """
    m = _PLAIN_AWK.match(segment)
    return m.group(1) if m and not re.search(r"system|[|@]", m.group(1)) else None


def _tilde_is_awk_match(walk: list, body: str) -> bool:
    """Whether a lone `~` in an awk program here is only awk's match operator (ai-config#6932).

    Every segment must be an assignment, a plain read or an `_awk_program`, with
    no substitution, so no segment the split finds can run the program's text.
    """
    return not _SUBSTITUTION.search(body) and all(
        _ONLY_ASSIGNMENT.fullmatch(seg) or _awk_program(seg) is not None
        or _is_plain_read(seg, words, lambda p: False)
        for seg, words, _ in walk)


def _protected_problem(walk: list, is_transcript, body: str = ""):
    """("transcript" | "ledger", segment) for a command that names a transcript or
    the ledger, directly or relative to a `cd`, and is not entirely plain reads.

    The whole command is judged, not one segment: a reader can hand the path to
    a writer through a pipe, xargs, `while read` or a command substitution, so
    a command that names one and holds any substitution (`$(...)`, backticks,
    `<(...)`), even inside double quotes, is refused outright.
    A path counts when it is a path-shaped token of an argument (so one inside a
    `-c` script counts, and prose in a commit message does not), a redirect
    target, or relative to the working directory a `cd` left.
    """
    named = None
    awk_match = _tilde_is_awk_match(walk, body)
    for seg, words, here in walk:
        program = _awk_program(seg) if awk_match else None
        tokens = [t for w in _argument_words(seg) + _redirect_targets(seg)
                  for t in _ARG_PATH_TOKEN.findall(w) if not (w == program and t == "~")]
        # A path glued to a short option (`sort -o/abs`, `cp -t~/x`) counts from its first / ~ or $.
        tokens += [t[m.start():] for t in tokens if t.startswith("-")
                   for m in [re.search(r"[/~$]", t)] if m]
        if any(_ledger_token(t, here) for t in tokens):
            named = named or ("ledger", seg)
        if any(_at(here, is_transcript)(t) for t in tokens):
            named = named or ("transcript", seg)
        # `~` or `~/.claude` itself: a recursive copy, an archive or a symlink there reaches both trees.
        if any(_at(here, _is_claude_ancestor)(t) for t in tokens):
            named = named or ("ledger", seg)
        # A link, copy or move into a memory folder can plant a symlink
        # (`memory/up -> ..`) that a later path through it would follow.
        if words and os.path.basename(words[0]) in _DEST_WRITERS \
                and any(_at(here, _in_projects_tree)(t) for t in tokens):
            named = named or ("transcript", seg)
    if not named:
        return None
    kind = named[0]
    if _SUBSTITUTION.search(body):
        return kind, body.strip()[:300]
    if any(_DEFINES_COMMAND.search(seg) for seg, _, _ in walk):
        return kind, next(seg for seg, _, _ in walk if _DEFINES_COMMAND.search(seg))
    for seg, words, here in walk:
        protected = _at(here, lambda p: _names_ledger(p) or is_transcript(p))
        if not _is_plain_read(seg, words, protected):
            return kind, seg
    return None


def self_grant_problem(command: str, session=None, depth: int = 0, transcript=None, cwd=None):
    """(kind, segment) for a command that enables mwc, writes a marker, or touches a transcript or the ledger.

    kind is "marker", "other-id", "transcript" or "ledger"; None when the command does none of these.
    """
    if not isinstance(command, str):
        return None
    flat = _QUOTE_CHARS.sub("", command).lower()
    own_name = os.path.basename(transcript).lower() if isinstance(transcript, str) and transcript.strip() else None
    # `.claude` rather than `.claude/projects`, so `~/.claude//projects` and
    # `cd ~/.claude && ... projects/p/s.jsonl` reach the path checks; so does a cwd an earlier `cd` left.
    if "mwc" not in flat and not any(n in flat for n in _LEDGER_NAMES) \
            and ".claude" not in flat + str(cwd) and not (own_name and own_name in flat):
        return None
    # `"$(cat <<'EOF' ... EOF)"`, the usual commit-message idiom, is inert prose.
    command = _QUOTED_CAT_HEREDOC.sub(_message_heredoc, command)
    body = mask_heredocs(re.sub(r"\\\n", "", command))
    segments = [s.strip() for s in _split_segments(body)]
    walk = _cwd_walk(segments, cwd)
    is_transcript = _transcript_predicate(transcript)
    found = _protected_problem(walk, is_transcript, body)
    if found:
        return found
    # A heredoc fed to an interpreter is a script the walk above cannot see,
    # so a protected path written anywhere in it counts.
    # Any consumer but a reader or git/gh (whose heredoc is a message) may run it.
    if any("<<" in seg and words and os.path.basename(words[0]) not in ("git", "gh")
           and not _is_plain_read(seg, words, lambda p: False)
           for seg, words, _ in walk):
        for t in _ARG_PATH_TOKEN.findall(command):
            if _ledger_token(t, cwd) or _at(cwd, is_transcript)(t):
                return ("ledger" if _ledger_token(t, cwd) else "transcript"), t
    if "enable-mwc" in flat and (_PIPE_INTO_SHELL.search(body)
                                 or re.search(r"(?:\$\(|`)[^`)]*enable-mwc", command)):
        return "marker", body.strip()
    for seg in segments:
        if not seg:
            continue
        words = _segment_words(seg)
        if not words:
            continue
        head = os.path.basename(words[0])
        if _SHELL.fullmatch(head) and depth < 3:
            for i, w in enumerate(words[1:-1], start=1):
                if _SHELL_C.match(w):
                    j = i + 1
                    if words[j] == "--" and j + 1 < len(words):
                        j += 1
                    inner = self_grant_problem(words[j], session, depth + 1, transcript, cwd)
                    if inner:
                        return inner
                    break
        if head == "eval" and depth < 3:
            inner = self_grant_problem(" ".join(words[1:]), session, depth + 1, transcript, cwd)
            if inner:
                return inner
        if _runs_enable_mwc(words):
            ids = _enable_mwc_ids(words)
            if session and any(sanitize(i) != sanitize(session) for i in ids
                               if not i.startswith("$")):
                return "other-id", seg
            return "marker", seg
        if _writes_path(seg, words, _is_mwc_marker):
            return "marker", seg
    return None


def _transcript_has_prompts(payload: dict | None) -> bool:
    """Whether the transcript on disk holds any user prompt (a project thread's stub holds none)."""
    path = (payload or {}).get("transcript_path") or (payload or {}).get("transcriptPath")
    if not isinstance(path, str) or not path.strip() or not os.path.isfile(path.strip()):
        return False
    try:
        return any(True for _ in _user_prompts(path.strip(), _load_merge_word_detector()))
    except Exception:
        return False


def typed_words_note(payload: dict | None) -> str:
    """What a refusal says about words the user did type; never raises.

    With no transcript to read, blaming the wording sends the user to retype a
    line the guard never saw (ai-config#6096).
    """
    if _transcript_has_prompts(payload):
        return ("If the user typed a grant and this still blocks, the words were not recognized, "
                "so say so rather than retrying.")
    try:
        ledger = _load_merge_word_detector()._ledger_file(resolve_session_id(payload))
        held = ("The record holds an entry, but none that covers this merge."
                if ledger.is_file() else "That record is empty here.")
    except Exception:
        held = "That record could not be read here."
    return ("This session has no transcript that holds the user's messages, so the guard "
            f"reads only the grants recorded as messages arrived. {held} If the user did type a "
            "grant, its wording may not be the cause: say that the guard has no record of it, "
            "and do not ask for the same line in other words.")


def typed_mwc_on_record(payload: dict | None) -> bool:
    """Whether the user typed an `mwc` grant this session.

    A transcript that holds the user's prompts decides alone, so a revocation
    it records wins over a ledger that never saw it. The ledger is read only
    when no transcript with prompts is on disk, as in a project thread.
    """
    if transcript_merge_grant(payload):
        return True
    if _transcript_has_prompts(payload):
        return False
    detector = _load_merge_word_detector()
    if detector is None or not hasattr(detector, "ledger_merge_grant"):
        return False
    try:
        return bool(detector.ledger_merge_grant(resolve_session_id(payload)))
    except Exception:
        return False


def self_grant_denial(command: str, payload: dict | None):
    """The deny reason for a self-granted marker or a ledger write, else None; never raises."""
    try:
        transcript = (payload or {}).get("transcript_path") or (payload or {}).get("transcriptPath")
        found = self_grant_problem(command, resolve_session_id(payload), transcript=transcript,
                                   cwd=(payload or {}).get("cwd"))
    except Exception as exc:
        return f"no-unauthorized-merge: the mwc marker check failed ({type(exc).__name__}); refusing."
    if not found:
        return None
    kind, segment = found
    if kind == "transcript":
        return TRANSCRIPT_WRITE_TEXT.format(segment=segment[:300])
    if kind == "ledger":
        return LEDGER_WRITE_TEXT.format(segment=segment[:300])
    if kind == "other-id":
        return OTHER_ID_TEXT.format(segment=segment[:300])
    if typed_mwc_on_record(payload):
        return None
    ledger_note = ""
    if os.environ.get("CLAUDE_CODE_PROJECTS_SESSION") == "1":
        ledger_note = (" In a project thread the grant is read from the typed-grant ledger, "
                       "which records only messages sent after this hook version loaded.")
    return _self_grant_text(segment[:300], ledger_note)


_FILE_TOOLS = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})


def file_tool_denial(payload: dict):
    """The deny reason for a file-tool write of the ledger or a self-granted marker, else None."""
    try:
        inp = payload.get("tool_input")
        inp = inp if isinstance(inp, dict) else {}
        raw = inp.get("file_path") or inp.get("notebook_path") or ""
        if not isinstance(raw, str) or not raw.strip():
            return None
        path = _real_path(raw.strip())
        state_dir = _real_path("~/.claude/ai-config-state")
        if path == state_dir or path.startswith(state_dir + "/"):
            return LEDGER_WRITE_TEXT.format(segment=f"{payload.get('tool_name')}({raw[:200]})")
        transcript = payload.get("transcript_path") or payload.get("transcriptPath")
        projects = _real_path("~/.claude/projects")
        if (path.startswith(projects + "/") and path.lower().endswith(".jsonl")
                and "/memory/" not in path[len(projects):]) \
                or (path.lower().endswith(".jsonl") and _transcript_predicate(transcript)(path)):
            return TRANSCRIPT_WRITE_TEXT.format(segment=f"{payload.get('tool_name')}({raw[:200]})")
        if _is_mwc_marker(path) and not typed_mwc_on_record(payload):
            return _self_grant_text(f"{payload.get('tool_name')}({raw[:200]})", "")
    except Exception as exc:
        return f"no-unauthorized-merge: the mwc marker check failed ({type(exc).__name__}); refusing."
    return None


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
        print(f"no-unauthorized-merge: unreadable hook input ({exc})",

              file=sys.stderr)
        return {}, is_dry_run


# ai-config#6833: a `gh` wrapper written into a PATH directory by an EARLIER
# Bash call is invisible to every command parser here, and can add `--auto`
# or merge another PR. A real `gh` is a compiled binary; a wrapper an agent
# writes is a script. So a merge-shaped `gh` command is refused while a
# recently written `gh` script sits in a PATH directory. The hook's PATH can
# be narrower than the shell's, so the usual user bin directories are read
# too. Override, after reading the file: ALLOW_GH_WRAPPER=1.
GH_MERGE_SHAPE_RX = re.compile(r"\bgh\b[^\n]*\bmerge\b")
GH_WRAPPER_MAX_AGE_S = 24 * 3600


def _gh_candidate_dirs() -> list:
    raw = os.environ.get("AI_CONFIG_GH_WRAPPER_DIRS")
    if raw is not None:
        return [d for d in raw.split(os.pathsep) if d]
    home = os.path.expanduser("~")
    dirs = [d for d in os.environ.get("PATH", "").split(os.pathsep) if d]
    return dirs + [os.path.join(home, ".local", "bin"), os.path.join(home, "bin")]


def recent_gh_wrappers(now: float | None = None) -> list:
    """Paths of `gh` scripts (a `#!` first line) written in the last day."""
    now = time.time() if now is None else now
    found, seen = [], set()
    for d in _gh_candidate_dirs():
        path = os.path.join(d, "gh")
        try:
            real = os.path.realpath(path)
            if real in seen or not os.path.isfile(real):
                continue
            seen.add(real)
            if now - os.path.getmtime(real) > GH_WRAPPER_MAX_AGE_S:
                continue
            with open(real, "rb") as fh:
                if fh.read(2) == b"#!":
                    found.append(path)
        except OSError:
            continue
    return found


def gh_wrapper_denial(command: str) -> str | None:
    if not GH_MERGE_SHAPE_RX.search(command or "") or "ALLOW_GH_WRAPPER=1" in command:
        return None
    wrappers = recent_gh_wrappers()
    if not wrappers:
        return None
    return (
        "[hook: no-unauthorized-merge] This merge-shaped `gh` command would run "
        f"through a `gh` script written in the last day: {', '.join(wrappers)}. A real "
        "`gh` is a compiled binary, and a wrapper on PATH can add `--auto` or merge "
        "another PR where no parser here can see it (ai-config#6833). Read the file. "
        "If you wrote it, delete it and rerun; if it is a legitimate shim, rerun with "
        "`ALLOW_GH_WRAPPER=1` and say why.")


def main() -> int:
    payload, is_dry_run = _read_payload()
    if not payload:
        return 0

    tool_name = payload.get("tool_name") or ""
    hit = None

    if tool_name in ("Bash", "bash", "run_command", "execute_command", "terminal", "shell"):
        inp = payload.get("tool_input")
        inp = inp if isinstance(inp, dict) else {}
        command = inp.get("command") or inp.get("CommandLine") or inp.get("cmd") or inp.get("script") or ""
        denial = self_grant_denial(command, payload) or gh_wrapper_denial(command)
        if denial:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": denial,
            }}))
            return 0
        hit = offending(command, payload)
    elif tool_name in _FILE_TOOLS:
        denial = file_tool_denial(payload)
        if denial:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": denial,
            }}))
        elif is_dry_run:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}))
        return 0
    elif is_mcp_merge_tool(tool_name):
        hit = check_mcp_merge(payload)
    else:
        if is_dry_run:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}))
        return 0

    if not hit:
        if is_dry_run:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}))
        return 0

    label_or_labels, segment = hit[0], hit[1]
    mwr_note = hit[2] if len(hit) > 2 else ""
    # check_mcp_merge (the MCP path) returns a single label string; offending
    # (the Bash path) returns the full set every interpretation matches, per
    # ai-config#1362. Normalize both to a set before rendering.
    labels = (label_or_labels if isinstance(label_or_labels, (set, frozenset))
              else {label_or_labels})
    verb = "is" if len(labels) == 1 else "are"
    reason = (
        f"MECHANISTIC PROHIBITION: {_join_labels(labels)} {verb} strictly "
        "blocked without explicit permission.\n\n"
        f"    Offending call/segment: {segment}\n\n"
        + (f"{mwr_note}\n\n" if mwr_note else "")
        +
        "AI agents are mechanistically forbidden from merging PRs/MRs unless explicitly instructed "
        "by the user, executing under an explicit override (e.g. ALLOW_MERGE=1 or active /mwc), or "
        "merging a PR whose target repo carries a standing grant (see STANDING_MERGE_GRANT_REPOS), "
        "or merging an infra-only PR under the standing infra-PR grant (see INFRA_PATH_PATTERNS and is_infra_path_in).\n\n"
        "The typed named grant and the infra-PR grant cover one Bash form only: "
        "`gh api -X PUT repos/<owner>/<repo>/pulls/<N>/merge`, or `--method PUT`, with at most "
        "`-f merge_method=squash|merge|rebase` and `-f sha=<40-hex head sha>`, each once; "
        "the infra-PR grant also requires the `-f sha=` field, so an infra merge without it is refused. "
        "Any extra word (`--jq`, a redirect, a pipe, a quote, `&&`) makes the command a free-form "
        "merge, which those two grants do not cover, so an infra PR is refused for that alone. "
        "(The per-repository standing grant has no such form requirement.) "
        "Re-run the exact form before concluding the PR is not infra.\n\n"
        "A plain-English grant the user typed in this session (`mwc`, `mwr`, `mwrs`, \"merge them all\", "
        "\"merge when ready\") is read from the transcript and needs no command. An `mwr` grant is read only from a message that is nothing but the grant "
        "and names the PR with its repository (\"mwr owner/repo#N\", or \"mwr repo#N\" "
        "for Morrison-Lab/repo); a bare `mwr`, or a repo-less \"mwr #N\", grants nothing, so "
        "ask the user to name the repository and PR, or to type `mwrs` for the session. Under `mwr` only a PR merge "
        "through `mcp__github__merge_pull_request` is granted, with `expectedHeadSha` set to "
        "the full head sha; `gh` and `curl` merges are refused. An `mwr` or "
        "`mwrs` grant is not an `mwc` grant: for a merge `mwr` does not cover, ask the user "
        "to type `mwc`, and never run `ai-session.sh enable-mwc` on the strength of `mwr`. "
        "Otherwise, only if the user typed an `mwc` grant in this session (a relay's "
        "`<cited author=\"user\">` copy counts only in a session with a transcript; in a "
        "project thread, ask the user to type `mwc` there), run `ai-session.sh enable-mwc`, confirm with "
        "`check-mwc`, then retry; the marker is refused with no typed grant on record "
        "(ai-config#5959). "
        "Without that grant, do not merge.\n\n"
        + typed_words_note(payload) + "\n\n" + mwc_diagnosis(payload)
    )
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
