#!/usr/bin/env python3
"""Measure the context a repo auto-loads, and what a pin bump would add.

`scripts/check-memory-file-size.py` measures files that are read **on
demand**. This measures the ones that are **always** read: `CLAUDE.md` and
the transitive closure of its `@path` imports, which Claude Code loads in
full at launch. That is an unconditional per-session cost, paid whether or
not any of it turns out to be relevant, so it is the expensive half and was
the unmeasured one (ai-config#897).

A per-file line count cannot catch this, and never could -- no single
fragment in this corpus is unreasonable, and the total is. Nor does
splitting a fragment into more imports help, because Claude Code's memory
docs are explicit that "splitting into `@path` imports helps organization
but doesn't reduce context, since imported files load at launch". Only a
split *across* the auto-load boundary reduces loaded bytes. So the budget
has to be closure-level.

It measures cost, not compliance. Anthropic's docs say longer files also
reduce adherence, which no byte count shows; see
`memories/rule-length-and-compliance.md` (ai-config#2051).

Two modes, from ai-config#1028:

  1. **Budget** -- walk a checkout's closure and compare the total against
     `--budget`. Works for ai-config itself and for any consumer repo whose
     `.ai-config` submodule is populated.

  2. **Pin-bump delta** -- with `--compare REV`, re-measure the same import
     list with `.ai-config/...` paths resolved at REV instead, and report
     the difference. A consumer's import list is fixed; what changes under a
     bump is what those files weigh. Measured on `ucdavis/bcs` at a pin
     three days old, the same 33 imports had grown +62%, and nothing
     reported it -- the gitlink diff is one line.

Later came `--baseline REV` and `--merge-result REF` (ai-config#4234).

Per `shared/workflow/algorithmatize-checks.md`, "how many bytes does this
repo load before it starts" is decidable over data already on disk, so it
belongs in an instrument rather than in anyone's periodic judgment.

Threshold rationale (`--total-char-limit` and `--repo-margin`):

  The closure's size is not only our budget to set: Claude Code itself
  warns at launch when the instruction files it loads add up past a limit
  it derives from the model's context window (ai-config#4061). The formula,
  read out of the CLI bundle, is under CLI_TOTAL_FLOOR_CHARS below. Every
  model gets a total limit of at least 120,000 characters, so the closure
  is gated at that floor LESS a margin for the repo `CLAUDE.md` the CLI
  loads alongside this one. The gate counts characters the way the CLI
  does (`cli_char_count`), and it FAILS rather than warns: the CLI's
  warning is printed at every launch of every session until the file
  shrinks, which is the cost the check exists to prevent.

Threshold rationale (`--budget`, default below):

  The byte budget is the older, softer line (advisory by default; this
  repo's CI passes `--strict`, ai-config#4685), kept because the
  pin-bump report (`--compare`) is denominated in bytes. Its default
  mirrors the character gate (the 120,000-char floor less the 20,000-char
  margin), since this corpus is nearly pure ASCII and bytes track
  characters. Both it and `--bytes-per-token` are parameters rather than
  literals, per `shared/coding/configurable-parameters.md`.

Threshold rationale (`--fragment-cap`, default below):

  The budget above governs the closure's TOTAL, and the root cap governs one
  file. Neither constrains an individual `@shared/...` fragment, so the
  corpus grows one justified-looking fragment at a time with no per-file
  owner to ask. Measured over 2026-08-10 to 08-12, `CLAUDE.md` was trimmed
  52 KB while the total still rose 42 KB: trimming the one file anybody
  watches did not slow the total, because the growth is distributed.

  The default is a round policy line, not an aspiration and not a ratchet.
  An aspirational cap would turn CI red immediately on several files, which
  per `shared/workflow/algorithmatize-checks.md` trains every reader to
  ignore it and takes the real cases with it. A ratchet a few hundred bytes
  above the current largest fragment fails the other way: at the growth rate
  measured while writing this, it is red within a day on a PR that never
  touched the file. See DEFAULT_FRAGMENT_CAP_BYTES for the figures.

Reports what it examined, not only what it found: a closure that resolved
zero files must be distinguishable from one that is comfortably under
budget, since both would otherwise print a small number and exit 0. A
dangling **anchored** import is reported and fails even without `--strict`,
being a broken reference rather than a size finding -- see
`shared/principles/fail-fast.md` on checks whose failure path and pass path
look alike. An unresolved **inline** `@token` is reported but does not fail,
since most are prose (`@claude` mentions, email addresses) rather than
mistyped imports.

Advisory otherwise: exits 0 over budget unless `--strict` is passed. The
same stance ai-config#695 settled for the memory-file check -- crossing the
line is a prompt to decide what comes out, not a defect that should block an
unrelated PR. Under `--strict` in `--compare` mode, a bump that would cross
the budget fails too, even while the current pin is under it.

**The CLI's two limits are not advisory.** The closure's
total is gated against the CLI's own total limit (above). The root file
also has the CLI's per-file limit, stated in CHARACTERS (`--root-char-cap`,
default 150,000, the per-file limit on a 1M-context current model). Both
fail regardless of `--strict`, like a dangling anchored import, as do
the fragment cap, the AGENTS.md cap and the two growth gates. The CLI
2.1.283 only WARNS past either limit and still loads the file (measured
2026-09-28, ai-config#4061); earlier notes here said the file was not
loaded whole, which that version does not do. The warning is still the
thing to prevent, since it is printed on every launch and nothing in the
repo reports it. The count is reported on every run, passing or
failing, with a warning band below the cap, because on a file that has grown
thousands of characters in a day the remaining headroom is the actionable
number (ai-config#897, #1258).
"""
from __future__ import annotations

import argparse
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from fences import (  # noqa: E402
    count_unbalanced_fences,
    find_fence_spans,
    strip_code as _shared_strip_code,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_ROOT = "CLAUDE.md"

# --- Claude Code's own instruction-file limits -------------------------------
# Read out of the Claude Code 2.1.283 bundle on 2026-09-28 (ai-config#4061).
# Minified, so the names are the bundle's own:
#
#   var bEn=0.05, wEn=40000;
#   function $2e(e){ let n=<context window of model e>, r=n>0?n:R$e;  // R$e=200000
#     return Math.max(wEn, Math.round(r*bEn*Yy(e))) }                  // per-file
#   var vEn=120000;
#   function TEn(e){ return Math.max(vEn, $2e(e)) }                    // total
#   function Yy(e){ if(!e) return 4; ...; return ux.has(family)?4:3 }  // chars/token
#
# `ux` lists the pre-4.7 families (claude-3-*, opus and sonnet 4.0-4.6,
# haiku-4-5), so every current model counts 3 characters per token. That
# makes the per-file limit 40,000 on a 200k-context model (30,000, raised
# to the floor) and 150,000 on a 1M-context one; the total limit is
# 120,000 and 150,000 respectively.
#
# What the CLI counts: JS `string.length` (UTF-16 code units) of each
# CLAUDE.md-type file (User, Project, Local, Managed, and every `@`-import;
# not AGENTS.md, not auto-memory) after its YAML frontmatter and block-level
# HTML comments are stripped. A file over the per-file limit is left out of
# the total comparison, since it gets its own warning. Both are warnings
# ("will impact performance"); nothing is truncated.
CLI_PER_FILE_FLOOR_CHARS = 40_000
CLI_CONTEXT_FRACTION = 0.05
CLI_TOTAL_FLOOR_CHARS = 120_000
CLI_DEFAULT_CONTEXT_TOKENS = 200_000
CLI_CHARS_PER_TOKEN = 3
CLI_CHARS_PER_TOKEN_LEGACY = 4

# The gate uses the floor: it is the smallest total limit any model gets,
# so a closure under it never trips the total warning on its own. The
# margin is for the repo `CLAUDE.md` the CLI loads alongside the user-wide
# one, measured on each repo's `main` on 2026-09-28: mln 18,242 chars;
# sparta 30,367 (CLAUDE.md plus the one memory file its imports reach);
# gha 331,426, over every limit on its own, so no margin here could cover it
# (its CLAUDE.md is 33,660 since 2026-12-24, gha#1861).
# 20,000 covers mln-sized repos under the floor, and leaves sparta-sized
# ones under the 150,000 a 1M-context model gets.
DEFAULT_TOTAL_CHAR_LIMIT = CLI_TOTAL_FLOOR_CHARS
DEFAULT_REPO_MARGIN_CHARS = 20_000

DEFAULT_BUDGET_BYTES = DEFAULT_TOTAL_CHAR_LIMIT - DEFAULT_REPO_MARGIN_CHARS


def cli_limits(
    context_tokens: int = CLI_DEFAULT_CONTEXT_TOKENS,
    chars_per_token: int = CLI_CHARS_PER_TOKEN,
) -> tuple[int, int]:
    """(per-file, total) character limits the CLI uses for one model.

    `Math.round` rounds half up, unlike Python's `round`, so it is spelled
    out rather than delegated.
    """
    scaled = int(context_tokens * CLI_CONTEXT_FRACTION * chars_per_token + 0.5)
    per_file = max(CLI_PER_FILE_FLOOR_CHARS, scaled)
    return per_file, max(CLI_TOTAL_FLOOR_CHARS, per_file)


_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n.*?^---[ \t]*(?:\r?\n|\Z)", re.S | re.M)
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
_BLOCK_COMMENT_OPEN_RE = re.compile(r"^ {0,3}<!--")


def strip_block_html_comments(text: str) -> str:
    """Drop block-level HTML comments the way the CLI's loader does.

    The CLI lexes the file with `marked` and, for each block-level `html`
    token that starts with `<!--` and contains `-->`, removes every comment
    in it, dropping the token (with its trailing blank lines) when nothing
    else is left. This approximates that lexer: a block starts on a line
    opening with `<!--` outside a code fence and runs to the line holding
    `-->`. A comment inside a paragraph is not a block and is kept, as the
    CLI keeps it. Fences come from the shared `lib/fences.py` tracker, and
    an unclosed fence runs to the end of the file, as `marked` reads it.
    """
    lines = text.split("\n")
    fenced, _unclosed, _orphans = find_fence_spans(text, swallow_unclosed=True)
    last = len(lines) - 1
    out: list[str] = []
    i = 0
    while i <= last:
        if i not in fenced and _BLOCK_COMMENT_OPEN_RE.match(lines[i]):
            j = i
            while j <= last and "-->" not in lines[j]:
                j += 1
            if j <= last:
                j += 1
                while j <= last and not lines[j].strip():
                    j += 1
                block = "\n".join(lines[i:j]) + ("\n" if j <= last else "")
                rest = _HTML_COMMENT_RE.sub("", block)
                if rest.strip():
                    out.append(rest)
                i = j
                continue
        out.append(lines[i] + ("\n" if i < last else ""))
        i += 1
    return "".join(out)


def cli_char_count(text: str) -> int:
    """Characters the CLI counts for one instruction file.

    Frontmatter and block-level HTML comments are stripped first, and the
    length is in UTF-16 code units (JS `string.length`), so a character
    outside the Basic Multilingual Plane, such as most emoji, counts twice.
    """
    text = _FRONTMATTER_RE.sub("", text, count=1)
    text = strip_block_html_comments(text)
    return len(text.encode("utf-16-le")) // 2


# The root file has a per-file limit as well. This is the CLI's per-file
# limit on a 1M-context current model (`cli_limits(1_000_000)`), which the
# CLI reports as e.g.
#
#     /Users/<u>/.claude/CLAUDE.md is over the 150.0k-char limit (150.9k chars)
#
# On a 200k-context model the same limit is 40,000, which this corpus's root
# file cannot meet, so the gate sits at the larger figure. It fails
# regardless of `--strict`, like a dangling anchored import, rather than
# joining the budget, which is advisory by default (ai-config#897,
# #1258, #4061).
DEFAULT_ROOT_CHAR_CAP = 150_000

# Measured 2026-08-07: at 153,217 raw characters the harness reported
# "150.9k", so its count ran about 2,300 below a raw `len()` of the decoded
# text. HTML comments (2,750 chars in all) were checked then and did not
# match; the 2.1.283 bundle (ai-config#4061) shows why -- the CLI strips
# only BLOCK-level comments, not ones inside a paragraph. The count here is
# now `cli_char_count`, which applies the same stripping.
#
# The warning band exists because the cap is a cliff: at the corpus's
# observed growth this file can cross it between one session and the next,
# and a check that only speaks once it is too late gives no room to act.
DEFAULT_ROOT_CHAR_WARN_FRACTION = 0.90

# Per-file cap on the NON-root closure files, denominated in bytes like the
# budget. 100,000 is a round policy line rather than a ratchet, and the
# difference was forced by measurement rather than chosen.
#
# The ratchet this started as -- a cap a few hundred bytes above the current
# largest fragment -- is unimplementable here. Measured on 2026-08-12,
# `ardi.md` grew 87,448 -> 93,326 B and `fail-fast.md` 89,175 -> 91,835 B in
# roughly two hours, so a cap pinned to "today's largest" is red by tomorrow
# on a PR that never touched those files. Any threshold within a day's growth
# of the maximum is a coin flip on merge timing rather than a policy.
#
# So the line is round, states a rule a reader can hold ("no auto-loaded
# fragment over 100 KB"), and leaves the two largest 6-8 KB of runway. At the
# growth rate above that is days, not months -- which is the point rather
# than a defect: when it fires, the answer is to split case records out to a
# `.cases.md` companion, which several fragments already have.
#
# Unlike `--budget` this FAILS rather than warning, and deliberately so: a
# ratchet that only warns is the advisory-check-nobody-reads failure
# `shared/writing/semantic-line-breaks.md` records for `check-new-line-breaks`,
# where a green job and a warned job look identical to anyone reading exit
# codes. The budget is advisory by default (this repo's CI gates it under
# --strict since ai-config#4685) because crossing it is a prompt to
# decide what comes out; crossing this means one file grew past the largest
# thing anyone had accepted, which is a decision someone should make on
# purpose.
DEFAULT_FRAGMENT_CAP_BYTES = 100_000

# OpenAI Codex auto-loads AGENTS.md at launch with a default 32 KiB
# (32,768 bytes) project doc limit (`project_doc_max_bytes`), silently
# truncating anything beyond that (ai-config#4066). Like the root-char cap
# and CLI total limits, this gate fails regardless of --strict unless
# --no-agents-md-gate is passed.
DEFAULT_AGENTS_MD_CAP_BYTES = 32_768

# English prose runs roughly 3.5-4.5 bytes per token, so a token figure from
# any single divisor is an estimate with about +/-15% in it. Byte counts are
# exact, which is why the budget itself is denominated in bytes and tokens
# are only ever shown alongside as a reader aid.
DEFAULT_ROOT_GROWTH_GATE_FRACTION = 0.90
"""Fraction of the root cap above which the root file may not grow at all.

A RATCHET, not a budget, and the distinction is the whole design. The
advisory delta report (ai-config#1373, wired into validate.yml) has run on
every PR since 2026-08-15 (31ef46bd) and did not slow the root file: measured
2026-09-10, CLAUDE.md went 84,979 -> 143,827 bytes in the 26 days after the
trim that step was meant to make unnecessary. So reporting the number where
a reviewer already looks was tried, at length, and is not sufficient.

Gating ALL closure growth is still wrong for the reason validate.yml states:
a fragment that grows because it earned the words is the normal case, so a
flat no-growth rule fires on most PRs and trains everyone past it. This
gate avoids that by firing on ONE file and only near ITS OWN hard limit.
Below the fraction the root file grows freely; at or above it, any net
growth fails. The number of PRs affected is therefore zero until the cap is
genuinely close, which is exactly when a reviewer's attention is worth
spending -- and ai-config#1258 records the cap actually being breached, so
the failure this prevents is observed rather than hypothetical.

0.90 matches DEFAULT_ROOT_CHAR_WARN_FRACTION deliberately: the warning and
the gate should fire at the same line, or the warning becomes the notice
that a later, unrelated threshold exists. Pass --no-root-growth-gate to disable
the gate, which leaves the hard cap as the only root-file check. A
fraction above 1.0 does NOT disable it: a file already past the cap is
past that line too.
"""

DEFAULT_BYTES_PER_TOKEN = 4

# Claude Code evaluates an import written as `@path` but NOT one inside a
# code span or fenced code block -- its docs say "Import parsing skips
# Markdown code spans and fenced code blocks". Both are stripped before
# matching for that reason; a corpus that documents its own `@`-import
# syntax in examples would otherwise import whatever those examples name.
#
# Imports are NOT line-anchored. The docs say to "reference them with `@`
# syntax anywhere in your CLAUDE.md", and their own example is inline
# prose: "See @README for project overview". So both forms are matched.
#
# The two are tracked separately, because they warrant different failure
# behaviour rather than different counting. An unresolved ANCHORED import
# is almost certainly a broken reference. An unresolved INLINE token is
# usually prose -- `@claude` mentions, email addresses, and roxygen tags,
# all of which this corpus contains in quantity. Failing on those would
# make the check cry wolf, which is the failure mode
# `shared/workflow/algorithmatize-checks.md` warns about; silently
# dropping them would under-report a consumer's real closure, which is
# the failure `shared/principles/fail-fast.md` warns about. Counting both
# when they resolve, and failing only on the anchored ones, is what
# avoids each.
# The anchored form tolerates trailing horizontal whitespace and a CR.
# Without that, a CRLF checkout downgrades EVERY anchored import: `$` will
# not match before the `\r` and `[^\s`]+` cannot consume it, so the
# anchored matcher finds nothing while the inline matcher still finds the
# token -- turning a hard dangling-import failure into a non-fatal warning
# on Windows checkouts, silently and repo-wide.
_ANCHORED_IMPORT_RE = re.compile(r"^@([^\s`]+)[ \t]*\r?$", re.MULTILINE)
_INLINE_IMPORT_RE = re.compile(r"(?<![\w`])@([^\s`]+?)(?=[.,;:!?)\]]*(?:\s|$))")

# Both delimiters must match a RUN of markers, not a fixed one. A fenced
# block may open with three or more backticks or tildes, and a code span
# with any number of backticks -- so ``@a.md`` survived a single-backtick
# pattern (it stripped the two empty pairs and left the token), and a `~~~`
# block was not recognised at all. Either way a documented example became
# a counted import.
#
# Both follow CommonMark's own bounds:
#
#   * A fence may be indented up to three spaces, and its closer may be
#     indented independently. An unindented pattern leaves the block's
#     contents in the text, so an `@path` inside a documented example is
#     counted as a real import.
#   * An UNCLOSED fence is REPORTED but not swallowed to EOF, which is a
#     deliberate departure from CommonMark and the only one here. The spec
#     says an unclosed fence runs to the end of the document, and
#     implementing that verbatim is catastrophic on real content: this
#     repo's own CLAUDE.md contains same-length nested fences (an outer
#     ``` wrapping an inner ```{r}), so the outer closer reads as a fresh
#     unclosed opener and everything after it becomes code. Measured, that
#     dropped 19 genuine imports, taking the closure from 70 files to 51.
#     Under-reporting the closure by a quarter to be spec-correct about a
#     malformed fence is the wrong trade for a measuring instrument, so
#     unbalanced fences surface as a warning and the operator decides.
#   * A code span may contain line endings but NOT a blank line. That bound
#     is load-bearing rather than pedantic: an unbounded `[\s\S]*?` pairs a
#     stray backtick with another far later in the file and strips
#     everything between. Measured on this repo's own CLAUDE.md, that cut
#     the anchored-import count from 69 to 50 and the closure from 70 files
#     to 51. Stopping at a blank line keeps multi-line spans working while
#     confining any mismatch to a single paragraph.
def strip_code(text: str) -> str:
    """Remove fenced blocks, orphan fence markers, and code spans.

    Orphan markers are dropped between the two passes. A leftover opener
    from an unclosed fence is a block-level marker, not a span delimiter,
    so leaving it in lets the code-span pass pair it with a later marker
    and swallow real content. Only the marker line goes -- its body stays,
    per the deliberate no-swallow decision above (ai-config#1567).
    """
    return _shared_strip_code(text, swallow_unclosed=False)


# Claude Code stops following imports after this many hops: its docs say
# "Imported files can recursively import other files, with a maximum depth
# of four hops". A deeper file is not loaded, so counting it would inflate
# both the closure total and the pin-bump delta.
MAX_IMPORT_DEPTH = 4


def unbalanced_fences(text: str) -> int:
    """How many fence markers are left over after pairing closed blocks.

    An unclosed fence makes this parser's answer ambiguous: CommonMark says
    the rest of the document is code, while this module deliberately does
    not swallow it. Rather than pick silently, count the leftovers so the
    report can say so.
    """
    return count_unbalanced_fences(text)


def import_paths(text: str) -> tuple[list[str], list[str]]:
    """The `@path` imports a CLAUDE.md-style file declares.

    Returns (anchored, inline). Code spans and fenced blocks are stripped
    first, per Claude Code's own parsing. A path appearing both ways is
    reported only as anchored, so callers can union the two without
    double-counting.
    """
    stripped = strip_code(text)
    anchored = _ANCHORED_IMPORT_RE.findall(stripped)
    seen = set(anchored)
    inline = []
    for path in _INLINE_IMPORT_RE.findall(stripped):
        if path not in seen:
            seen.add(path)
            inline.append(path)
    return anchored, inline


def resolve(child: str, parent: str) -> str:
    """Resolve `child` as Claude Code does: relative to the citing file.

    Its docs say "Relative paths resolve relative to the file containing
    the import, not the working directory". For a root-level `CLAUDE.md`
    the two coincide, which is why a working walk over this repo says
    nothing about a consumer whose imports nest.

    `..` segments are normalised textually, so two spellings of one path
    collapse to a single cache key and the file is counted once. Purely
    lexical, deliberately: this resolves paths that may live in a git
    revision rather than on disk, so it must not touch the filesystem or
    follow symlinks the way `Path.resolve()` would.
    """
    if child.startswith(("/", "~")):
        return child
    return posixpath.normpath(posixpath.join(posixpath.dirname(parent), child))


def walk_closure(root: str, read, max_depth: int = MAX_IMPORT_DEPTH):
    """Walk `root`'s import closure using `read(path) -> bytes | None`.

    Returns (files, missing, unresolved_inline). `files` is a list of
    (path, n_bytes, depth) in discovery order; `missing` is a list of
    (path, cited_by) for anchored imports that did not resolve; and
    `unresolved_inline` is the same for inline ones, kept separate because
    an unresolved inline token is usually prose rather than a broken
    reference. `read` is injected so the same walk serves a working tree, a
    git revision, and a test fixture.
    """
    files: list[tuple[str, int, int]] = []
    missing: list[tuple[str, str]] = []
    unresolved_inline: list[tuple[str, str]] = []
    ambiguous: list[tuple[str, int]] = []
    # Two caches, not one. Caching every ATTEMPTED path meant an unresolved
    # inline token could claim a path and suppress a later anchored import
    # of the same path -- so a genuinely dangling anchored import was
    # downgraded to a non-fatal inline warning, purely by traversal order.
    # Only successful reads are cached unconditionally; a failed inline
    # attempt is recorded but must not block a stronger anchored one.
    #
    # `loaded` maps a path to the SHALLOWEST depth it has been processed
    # at, not merely to the fact that it was seen. A plain set makes the
    # result depend on traversal order: reach a file first down a depth-4
    # chain and its own imports are skipped for exceeding the limit, then
    # reach it again directly at depth 1 and the set suppresses the revisit,
    # so those imports are never counted although they are well inside the
    # four-hop limit. Re-walking on a strictly shallower route fixes that;
    # bytes are still counted once, on first load.
    loaded: dict[str, int] = {}
    failed: dict[str, bool] = {}  # path -> was it attempted as anchored?

    def visit(path: str, depth: int, cited_by: str, anchored: bool) -> None:
        if depth > max_depth:
            return
        if path in loaded and loaded[path] <= depth:
            return
        if path not in loaded and path in failed and (failed[path] or not anchored):
            # Already failed at this strength or stronger; nothing to gain.
            return
        blob = read(path)
        if blob is None:
            if anchored:
                # Upgrade: drop any earlier inline record of the same path,
                # so it is reported once, at its true strength.
                unresolved_inline[:] = [u for u in unresolved_inline if u[0] != path]
                missing.append((path, cited_by))
            else:
                unresolved_inline.append((path, cited_by))
            failed[path] = anchored or failed.get(path, False)
            return
        if path not in loaded:
            files.append((path, len(blob), depth))
        elif depth < loaded[path]:
            # Correct the RECORDED depth too, not just the cache. Otherwise
            # the report shows the deeper route a file happened to be found
            # by first, which is not its effective depth.
            for i, (p_, n_, d_) in enumerate(files):
                if p_ == path:
                    files[i] = (p_, n_, depth)
                    break
        loaded[path] = depth
        text = blob.decode("utf-8", errors="replace")
        stray = unbalanced_fences(text)
        if stray and all(a[0] != path for a in ambiguous):
            ambiguous.append((path, stray))
        child_anchored, child_inline = import_paths(text)
        for child in child_anchored:
            visit(resolve(child, path), depth + 1, path, True)
        for child in child_inline:
            visit(resolve(child, path), depth + 1, path, False)

    visit(root, 0, "(root)", True)
    return files, missing, unresolved_inline, ambiguous


def local_reader(base: Path):
    """Read blobs from a working tree rooted at `base`.

    A `~`-prefixed import is expanded rather than joined to `base`. Claude
    Code supports these -- its docs give
    `@~/.claude/my-project-instructions.md` as the way to share personal
    instructions across worktrees -- so joining would look under
    `<base>/~/...`, find nothing, and report a genuinely loaded file as a
    dangling import.
    """

    def read(path: str) -> bytes | None:
        candidate = Path(path).expanduser() if path.startswith("~") else base / path
        try:
            return candidate.read_bytes()
        except OSError:
            return None

    return read


def checkout_state(base: Path) -> str:
    """Say which commit a working-tree measurement came from.

    A figure read from a tree with uncommitted changes matches no commit, so
    nobody can reproduce it (ai-config#2356).
    """

    def git_output(*args: str) -> str | None:
        result = subprocess.run(
            ["git", "-C", str(base), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return None if result.returncode else result.stdout.strip()

    head = git_output("rev-parse", "--short=12", "HEAD")
    if not head:
        return "not a commit"
    changes = git_output("status", "--porcelain")
    if changes is None:
        return f"commit {head}, uncommitted changes unknown"
    if changes:
        return (
            f"commit {head} plus uncommitted changes: "
            "commit or stash them before you publish this figure"
        )
    return f"commit {head}"


def git_reader(base: Path, rev: str):
    """Read blobs from `rev` in the git repo at `base`."""

    def read(path: str) -> bytes | None:
        result = subprocess.run(
            ["git", "-C", str(base), "show", f"{rev}:{path}"],
            capture_output=True,
        )
        return None if result.returncode else result.stdout

    return read


def merge_result_tree(base: Path, ref: str) -> tuple[str | None, str]:
    """The tree that merging `ref` into HEAD at `base` would produce.

    Returns `(tree, "")`, or `(None, reason)`. CI measures the merge with
    `main` as it stood when CI ran, which can be stale (ai-config#4213).
    `git merge-tree --write-tree` (git 2.38+) leaves the checkout untouched. It exits 1 on a
    conflict, whose tree holds markers, and on an unknown ref, so the ref is
    checked first and a conflict is an error, not a measurement.
    """
    known = subprocess.run(
        ["git", "-C", str(base), "rev-parse", "--verify", "--quiet",
         f"{ref}^{{commit}}"],
        capture_output=True,
    )
    if known.returncode:
        return None, f"{ref} does not name a commit here; is it fetched?"
    result = subprocess.run(
        ["git", "-C", str(base), "merge-tree", "--write-tree", "HEAD", ref],
        capture_output=True,
        text=True,
    )
    if result.returncode == 1:
        return None, f"merging {ref} into HEAD conflicts; resolve it first"
    if result.returncode:
        return None, result.stderr.strip() or f"git merge-tree failed on {ref}"
    tree = result.stdout.split("\n", 1)[0].strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", tree):
        # An empty id would make every later `git show :path` read the
        # INDEX, a measurement of something else that looks like a pass.
        return None, f"git merge-tree printed no tree id ({tree!r})"
    return tree, ""


def tree_entries(base: Path, tree: str) -> list[tuple[str, str, str, str]]:
    """Every `(mode, kind, sha, path)` in `tree`, submodule pins included."""
    listing = subprocess.run(
        ["git", "-C", str(base), "ls-tree", "-r", "-z", tree],
        capture_output=True,
    )
    rows = []
    # git names are bytes: a name that is not UTF-8 must not stop the read.
    for line in filter(None, listing.stdout.decode("utf-8", "surrogateescape").split("\0")):
        meta, _, path = line.partition("\t")
        mode, kind, sha = meta.split()
        rows.append((mode, kind, sha, path))
    return rows


def merge_tree_reader(base: Path, tree: str):
    """Read paths from merge `tree`, descending into any gitlink in it.

    `git show TREE:path` cannot see inside a submodule, so a path under a
    gitlink (a consumer's `@.ai-config/...`) is read from that submodule's
    checkout at the commit the merge pins, as `submodule_reader` does.
    Absolute and `~` imports, and `../` paths, come from disk.
    A symlink is followed wherever it sits in the path: the file, a folder
    above it, or a file inside a pinned submodule (ai-config#5380).

    Returns `(read, missing_pins)`. `missing_pins` gains an entry when a
    read lands under a gitlink whose pinned commit the submodule checkout
    lacks; the caller fails on it rather than report those imports as
    dangling. A gitlink nothing imports cannot fail the run.
    """
    sub_readers, links = {}, set()
    for mode, kind, sha, path in tree_entries(base, tree):
        links.update([path] if mode == "120000" else [])
        if mode != "160000" or kind != "commit":
            continue
        have = subprocess.run(
            ["git", "-C", str(base / path), "cat-file", "-e", f"{sha}^{{commit}}"],
            capture_output=True,
        )
        absent = None if have.returncode == 0 else f"{path} at {sha[:12]}"
        sub_readers[path + "/"] = (git_reader(base / path, sha), absent)
        if not absent:
            links.update(f"{path}/{inner}" for m, _, _, inner in tree_entries(base / path, sha) if m == "120000")
    outer = baseline_reader(base, tree)
    missing_pins = []

    def blob(path: str) -> bytes | None:
        """What git holds at `path`, which for a symlink is its target's name."""
        for prefix, (sub, absent) in sub_readers.items():
            if path.startswith(prefix):
                if absent:
                    if absent not in missing_pins:
                        missing_pins.append(absent)
                    return None
                return sub(path[len(prefix) :])
        return outer(path)

    def read(path: str, hops: int = 40) -> bytes | None:
        if path.startswith("../"):  # outside the tree, so from disk
            try:
                path = str((base / path).resolve())
            except (OSError, RuntimeError):  # a symlink loop, on some Python versions
                return None
        parts = path.split("/")
        for i in range(1, len(parts) + 1):
            link = "/".join(parts[:i])
            if link in links:  # a cycle runs out of hops and reads as missing
                name = blob(link)
                if name is None:  # listed, but its object cannot be read, as in a partial clone
                    return None
                target = posixpath.normpath(posixpath.join(
                    posixpath.dirname(link), name.decode("utf-8", "surrogateescape"), *parts[i:]))
                return read(target, hops - 1) if hops else None
        return blob(path)

    return read, missing_pins


def gitlink_rev(base: Path, submodule: str) -> str | None:
    """The commit the parent repo RECORDS for `submodule`, or None.

    Deliberately not the submodule's checked-out HEAD. During a normal
    pin-bump workflow those differ: you check the submodule out at the
    target revision first, and the parent still records the old pin until
    you `git add` it. Measuring the baseline from the working tree then
    compares the target against itself and reports a zero delta -- the one
    number this tool exists to produce, silently wrong at exactly the
    moment it is consulted.
    """
    result = subprocess.run(
        ["git", "-C", str(base), "ls-tree", "HEAD", submodule],
        capture_output=True,
        text=True,
    )
    if result.returncode or not result.stdout.strip():
        return None
    fields = result.stdout.split()
    # `<mode> commit <sha>\t<path>` for a gitlink; anything else is not one.
    return fields[2] if len(fields) >= 3 and fields[1] == "commit" else None


def submodule_reader(base: Path, submodule: str, rev: str):
    """Read the consumer's own files from disk, `submodule/...` at `rev`.

    A pin bump changes only what the submodule contributes, so the
    consumer's own fragments are read from the working tree either way and
    the delta isolates the pinned content. `rev` is resolved inside the
    submodule's own checkout, since its objects live there.
    """
    prefix = submodule.rstrip("/") + "/"
    from_disk = local_reader(base)
    from_git = git_reader(base / submodule, rev)

    def read(path: str) -> bytes | None:
        if path.startswith(prefix):
            return from_git(path[len(prefix) :])
        return from_disk(path)

    return read


def baseline_reader(base: Path, rev: str):
    """Read this repo's own files at `rev`, but ABSOLUTE imports from disk.

    The mirror of `submodule_reader` for the single-repo case: there the
    split is by path prefix because only the submodule's content moves,
    here it is because an absolute import points OUTSIDE the repo, so no
    revision of this repo has a version of it. Reading those from disk
    matches what `local_reader` does and keeps a genuinely loaded file from
    being reported as a dangling import at the baseline.

    The test is `is_absolute()` (checking `/`, `~`, `os.path.isabs`, and drive-letter prefixes), matching `resolve()`'s
    own definition of "already absolute, do not join". Both other readers
    already fall through to disk for either spelling -- `local_reader`
    because `base / path` discards `base` when `path` is absolute, and
    `submodule_reader` via its non-submodule catch-all. Special-casing only
    `~` here sent a `/`-prefixed import to `git show REV:/abs/path`, which
    git rejects outright, so a file that is present on disk and unchanged
    from the baseline was reported dangling and its bytes were excluded
    from the baseline total -- inflating the reported growth by that file's
    full size on every run.
    """
    from_git = git_reader(base, rev)
    from_disk = local_reader(base)

    def is_absolute(p: str) -> bool:
        return (
            p.startswith(("/", "~"))
            or os.path.isabs(p)
            or (len(p) >= 2 and p[1] == ":" and p[0].isalpha())
        )

    def read(path: str) -> bytes | None:
        return from_disk(path) if is_absolute(path) else from_git(path)

    return read


def render(
    files, missing, unresolved_inline, ambiguous, budget, bytes_per_token, label,
    top_n=10,
) -> str:
    """Human-readable report for one closure measurement."""
    total = sum(size for _, size, _ in files)
    lines = [
        f"{label}: {len(files)} file(s), {total:,} bytes "
        f"(~{total // bytes_per_token:,} tokens at {bytes_per_token} B/token)"
    ]
    if files:
        lines.append("")
        lines.append(f"  largest {min(top_n, len(files))}:")
        for path, size, depth in sorted(files, key=lambda f: -f[1])[:top_n]:
            share = 100 * size / total if total else 0
            lines.append(f"   {size:>8,}  {share:>4.1f}%  d{depth}  {path}")
    if missing:
        lines.append("")
        lines.append(f"  {len(missing)} import(s) did not resolve:")
        for path, cited_by in missing:
            lines.append(f"    {path}  (cited by {cited_by})")
    if unresolved_inline:
        # Reported rather than counted or failed on: most are prose
        # (`@claude`, an email address), but a genuine inline import that
        # was mistyped would look the same, so the operator gets to see
        # them instead of the check silently under-reporting.
        lines.append("")
        lines.append(
            f"  {len(unresolved_inline)} inline @token(s) did not resolve "
            f"(probably prose, not imports; not counted):"
        )
        for path, cited_by in unresolved_inline[:top_n]:
            lines.append(f"    @{path}  (in {cited_by})")
        if len(unresolved_inline) > top_n:
            lines.append(f"    ... and {len(unresolved_inline) - top_n} more")
    if ambiguous:
        # An unclosed fence makes this file's parse ambiguous: CommonMark
        # would treat the remainder as code, this parser does not. Say so
        # rather than resolving it silently in either direction.
        lines.append("")
        lines.append(
            f"  {len(ambiguous)} file(s) have unbalanced code fences, so their "
            f"import parse is ambiguous:"
        )
        for path, n in ambiguous[:top_n]:
            lines.append(f"    {path}  ({n} unclosed fence marker(s))")
    lines.append("")
    if total > budget:
        over = total - budget
        lines.append(
            f"  OVER BUDGET by {over:,} bytes "
            f"(~{over // bytes_per_token:,} tokens); budget is {budget:,}."
        )
    else:
        lines.append(f"  Under the {budget:,}-byte budget by {budget - total:,}.")
    return "\n".join(lines)


def render_fragment_caps(files, cap):
    """Report non-root closure files over the per-file cap.

    Returns `(over, text)`, where `over` is True if any fragment breaches.

    The root file is excluded -- it is the only depth-0 entry, since
    `walk_closure` starts there -- because `--root-char-cap` already governs
    it, under a different limit in a different unit; double-gating one file
    invites a report where the two disagree about the same path.
    """
    fragments = [(path, size) for path, size, depth in files if depth > 0]
    breaches = sorted(
        ((size, path) for path, size in fragments if size > cap), reverse=True
    )
    # Report what was examined, not only what was found: a walk that
    # resolved no fragments and a corpus with none over the cap both print
    # zero breaches otherwise, per shared/principles/fail-fast.md.
    lines = [
        "",
        f"  {len(fragments)} fragment(s) examined against the "
        f"{cap:,}-byte per-file cap; {len(breaches)} over.",
    ]
    for size, path in breaches:
        lines.append(f"    {size:>8,}  (+{size - cap:,})  {path}")
    if breaches:
        lines.append(
            "  Split the case records out to a `.cases.md` companion, or "
            "raise --fragment-cap"
        )
        lines.append("  deliberately and say why.")
        # Naming the sweep here rather than only in prose: this message is
        # the observable moment the split is decided, and a positional
        # reference the split strands is invisible to every other check --
        # its referent is context that did not move, so no diff-scoped
        # check sees it, and it is prose rather than a link, so
        # check-links.py cannot either. See
        # shared/writing/reorganize-prose.md.
        lines.append(
            "  Then sweep both sides for positional references the split "
            "strands:"
        )
        # Reproduce forward-references.md's canonical pattern verbatim,
        # `this (section|file)` included. That section's own warning is that
        # a sweep narrowed to the wording the mover happens to recall is
        # "far narrower than the ordinary phrasing the real danglers wear",
        # so dropping an alternative here would commit the exact error the
        # cited rule exists to prevent.
        lines.append(
            "    rg -ni "
            "'\\b(above|below|here|earlier|later)\\b|this (section|file)' "
            "<companion> <fragment>"
        )
        lines.append(
            "  Fix each by naming its subject, not by repointing at the "
            "other file."
        )
    return bool(breaches), "\n".join(lines)


def render_delta(
    before_total, after_total, bytes_per_token, title, before_label, after_label
) -> str:
    """Human-readable before/after delta.

    The labels are parameters rather than literals because the two callers
    measure opposite things and would otherwise read backwards. In pin-bump
    mode `before` is the CURRENT pin and `after` is the target revision; in
    baseline mode `before` is the BASE REVISION and `after` is the working
    tree. Sharing one hard-coded pair of row labels would make one of the
    two reports state the reverse of what it measured.
    """
    delta = after_total - before_total
    pct = (100 * delta / before_total) if before_total else 0
    width = max(len(before_label), len(after_label), len("change"))
    # The sign goes in the format spec rather than a separate string. Prefixing
    # a manual "+" spends a column that the "-" of a negative number takes from
    # the field itself, so the two cases came out a character apart -- and the
    # negative case is a trim, which is exactly the run someone reads closely.
    # `//` also floors toward negative infinity, so a shrink reported one token
    # more than it saved; truncating toward zero keeps both directions honest.
    delta_tok = int(delta / bytes_per_token)
    return (
        f"\n{title}:\n"
        f"    {before_label:<{width}} {before_total:>10,} B  "
        f"~{before_total // bytes_per_token:>8,} tok\n"
        f"    {after_label:<{width}} {after_total:>10,} B  "
        f"~{after_total // bytes_per_token:>8,} tok\n"
        f"    {'change':<{width}} {delta:>+10,} B  "
        f"{delta_tok:>+9,} tok  ({pct:+.0f}%)"
    )


def root_char_count(base: Path, root: str) -> int | None:
    """Characters in the root file, or None if it cannot be read.

    Characters rather than bytes, because the harness's cap is stated in
    characters and this corpus's prose is not pure ASCII -- the two diverge
    by every multi-byte glyph in the file.
    """
    try:
        return cli_char_count((base / root).read_text(encoding="utf-8"))
    except OSError:
        return None


def root_char_count_at(base: Path, root: str, rev: str) -> int | None:
    """Characters in the root file at `rev`, or None if it cannot be read.

    The git-side twin of `root_char_count`, and it counts CHARACTERS from
    decoded text for the same reason that one does: the harness's cap is
    stated in characters, and this corpus's prose is not pure ASCII, so
    `git cat-file -s` (bytes) would read a few hundred characters high on a
    file this size and make a trim look smaller than it was.

    Undecodable content returns None rather than raising, so a baseline the
    gate cannot read degrades to "not checked" (reported by the caller)
    rather than to a confident comparison against zero -- which would score
    the entire file as growth.
    """
    blob = git_reader(base, rev)(root)
    if blob is None:
        return None
    try:
        return cli_char_count(blob.decode("utf-8"))
    except UnicodeDecodeError:
        return None


def render_root_chars(chars: int | None, root: str, cap: int, warn_fraction: float):
    """(over, text) for the root file's hard character cap.

    Always reports the count, passing or failing. A check that prints only
    on failure leaves a reader unable to tell a comfortable margin from one
    that is about to close -- and on this cap the margin is the actionable
    part, per `shared/principles/fail-fast.md` on reporting what was
    examined rather than only what was found.
    """
    if chars is None:
        return False, f"\n  {root}: unreadable, so the character cap was NOT checked."
    pct = 100 * chars / cap
    if chars > cap:
        return True, (
            f"\n  OVER THE HARD CHARACTER CAP: {root} is {chars:,} characters "
            f"against the harness's {cap:,} ({pct:.1f}%),\n"
            f"  so it is over by {chars - cap:,}. The harness will not load it "
            f"whole, and nothing else reports that.\n"
            f"  Move content into a linked companion file (plain link, not an "
            f"@-import; ai-config#1259, #4061) or an on-demand memory file."
        )
    text = (
        f"\n  {root}: {chars:,} characters against the harness's {cap:,}-char "
        f"cap ({pct:.1f}%), {cap - chars:,} to spare."
    )
    if chars >= cap * warn_fraction:
        text += (
            f"\n  WARNING: within {100 * (1 - warn_fraction):.0f}% of the cap. "
            f"This file has grown by thousands of characters in a day before, "
            f"so treat this as the moment to trim rather than the moment to "
            f"note it."
        )
    return False, text


def render_root_growth(before, after, root, cap, fraction):
    """(over, text) for the near-cap no-growth ratchet on the root file.

    Reports on every baseline run, passing or failing, and says which of the
    three states it is in -- below the line, above it and not grown, above it
    and grown. A check that prints only when it fails is indistinguishable
    from one that never ran, and here the interesting reading is the one
    just below the line, where an author still has room to plan a trim.
    """
    line = cap * fraction
    if after is None or before is None:
        return False, (
            f"\n  {root}: growth ratchet NOT checked (a character count was "
            f"unreadable on one side)."
        )
    delta = after - before
    if after < line:
        return False, (
            f"\n  {root} growth ratchet: inactive ({after:,} chars is below "
            f"{line:,.0f}, {100 * fraction:.0f}% of the {cap:,} cap); "
            f"this branch changed it by {delta:+,}."
        )
    if delta <= 0:
        return False, (
            f"\n  {root} growth ratchet: satisfied. At {after:,} chars the "
            f"file is past {100 * fraction:.0f}% of the cap, and this branch "
            f"changed it by {delta:+,}."
        )
    # Past the cap the subtraction goes negative, and "Only -2,000 characters
    # remain" is worse than useless next to the hard-cap message the same run
    # already prints. State the overshoot instead: it is the same number with
    # the sign carrying meaning rather than contradicting the sentence.
    headroom = (
        f"  Only {cap - after:,} characters remain before the harness stops "
        f"loading the file whole."
        if after <= cap
        else f"  The file is ALREADY {after - cap:,} characters over the cap, "
        f"so the harness is not loading it whole."
    )
    return True, (
        f"\n  ROOT FILE GREW INSIDE THE RATCHET: {root} is at {after:,} "
        f"characters, past {line:,.0f} ({100 * fraction:.0f}% of the {cap:,} "
        f"cap), and this branch adds {delta:+,} more.\n"
        f"{headroom} Near the cap the file may shrink or hold, "
        f"not grow.\n"
        f"  Move this section into a linked companion file (plain link, not an "
        f"@-import; ai-config#1259, #4061), or trim an equivalent amount of "
        f"prose elsewhere in {root}."
    )


def render_total_chars(file_chars, limit, margin):
    """(over, text) for the CLI total-limit gate on the whole closure.

    `file_chars` is a list of (path, chars) in the CLI's own count. Always
    reports the total and the headroom, passing or failing, so a closure
    that is about to cross reads differently from one that is comfortable.
    """
    total = sum(chars for _, chars in file_chars)
    gate = limit - margin
    per_200k, _ = cli_limits(CLI_DEFAULT_CONTEXT_TOKENS)
    per_1m, total_1m = cli_limits(1_000_000)
    lines = [
        "",
        f"  Claude Code instruction-file total: {total:,} chars (the CLI's count) "
        f"across {len(file_chars)} file(s).",
        f"  Gate: {gate:,} = the CLI's {limit:,}-char total floor less "
        f"{margin:,} for a repo CLAUDE.md loaded alongside.",
        f"  (Per-file limit {per_200k:,} on a 200k-context model, "
        f"{per_1m:,} on a 1M-context one; total {total_1m:,} on the latter.)",
    ]
    if total > gate:
        lines.append(
            f"  OVER THE CLI TOTAL-LIMIT GATE by {total - gate:,} chars. Move "
            f"whole sections out of the closure into linked (not @-imported)"
        )
        lines.append(
            "  fragments, keeping each rule's one-sentence core inline "
            "(ai-config#4061)."
        )
        return True, "\n".join(lines)
    lines.append(f"  Under the gate by {gate - total:,} chars.")
    return False, "\n".join(lines)


def render_agents_md_cap(size: int, cap: int) -> tuple[bool, str]:
    """(over, text) for the Codex 32 KiB byte gate on AGENTS.md.

    OpenAI Codex defaults project_doc_max_bytes to 32 KiB (32,768 B) and
    silently truncates any AGENTS.md exceeding that limit (ai-config#4066).
    Fails regardless of --strict unless --no-agents-md-gate is passed.
    """
    pct = (size / cap) * 100
    lines = [
        "",
        f"  AGENTS.md: {size:,} bytes against Codex's {cap:,}-byte cap ({pct:.1f}%), {cap - size:,} to spare.",
    ]
    if size > cap:
        lines.append(
            f"  OVER THE CODEX AGENTS.MD CAP by {size - cap:,} bytes. Move "
            "extended rationale and case records into linked companions under "
            "shared/ or AGENTS.cases.md (ai-config#4066)."
        )
        return True, "\n".join(lines)
    return False, "\n".join(lines)


def non_negative_int(value: str) -> int:
    """An argparse type for a count that may be zero but not negative."""
    try:
        parsed = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not an integer")
    if parsed < 0:
        raise argparse.ArgumentTypeError(f"must be zero or more, got {parsed}")
    return parsed


def unit_fraction(value: str) -> float:
    """An argparse type for a fraction in (0, 1].

    `--root-char-cap` already goes through `positive_int`; this flag decides
    a job's exit status and was going through bare `float`, which accepts
    three values that all make a build gate unconditional while printing a
    garbled reason for it. Measured before this guard existed: 0 rendered
    "past 0 (0% of the cap)", a negative rendered "past -130 (-100%)", and
    NaN rendered "past nan (nan%)" and gated because every comparison
    against NaN is false.

    That is `shared/principles/fail-fast.md` inverted -- bad input producing
    maximum strictness rather than a visible error -- and the NaN case is
    the one no reviewer would predict, so the type rejects at the boundary
    rather than trusting the caller. Disabling the gate is a separate flag
    (`--no-root-growth-gate`), because expressing "off" as an out-of-range
    number is what made the old help text false.
    """
    try:
        parsed = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number")
    # `not (0 < parsed <= 1)` rather than two comparisons: NaN fails every
    # ordered comparison, so only the negated form catches it.
    if not (0 < parsed <= 1):
        raise argparse.ArgumentTypeError(
            f"must be a fraction in (0, 1], got {value!r}; "
            "pass --no-root-growth-gate to turn the gate off"
        )
    return parsed


def positive_int(value: str) -> int:
    """An argparse type that rejects zero and negatives.

    `--bytes-per-token 0` would otherwise pass parsing and reach `render`
    as a ZeroDivisionError traceback, and a negative would silently produce
    a nonsense estimate. Per `shared/principles/fail-fast.md`, bad input
    should stop at the boundary with a clear message.
    """
    try:
        parsed = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not an integer")
    if parsed < 1:
        raise argparse.ArgumentTypeError(f"must be a positive integer, got {parsed}")
    return parsed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base",
        default=str(REPO_ROOT),
        help="repo checkout to measure (default: this repo)",
    )
    parser.add_argument(
        "--root",
        default=DEFAULT_ROOT,
        help=f"auto-loaded root file (default: {DEFAULT_ROOT})",
    )
    parser.add_argument(
        "--submodule",
        default=".ai-config",
        help="path of the vendored ai-config submodule (default: .ai-config)",
    )
    parser.add_argument(
        "--compare",
        metavar="REV",
        help="also measure with the submodule resolved at REV, and report the "
        "delta (the pin-bump report)",
    )
    parser.add_argument(
        "--baseline",
        metavar="REV",
        help="measure this repo's OWN closure at REV too, and report what the "
        "working tree adds (the per-PR report). Distinct from --compare, "
        "which needs a submodule gitlink and answers a different question.",
    )
    parser.add_argument(
        "--merge-result",
        metavar="REF",
        help="measure the tree merging REF (e.g. origin/main) into HEAD would "
        "produce, not the working tree, for the caps and the import check "
        "(ai-config#4234). Excludes --baseline, --compare, --max-growth.",
    )
    parser.add_argument(
        "--max-growth",
        type=int,
        metavar="BYTES",
        help="with --baseline, exit 1 if the closure grew by more than BYTES. "
        "Unset by default: reporting the delta is safe on, gating a build is "
        "a policy number for the maintainer to pick.",
    )
    parser.add_argument(
        "--budget",
        type=positive_int,
        default=DEFAULT_BUDGET_BYTES,
        help=f"closure bytes above which to flag (default: {DEFAULT_BUDGET_BYTES:,})",
    )
    parser.add_argument(
        "--bytes-per-token",
        type=positive_int,
        default=DEFAULT_BYTES_PER_TOKEN,
        help=f"divisor for the token estimate (default: {DEFAULT_BYTES_PER_TOKEN})",
    )
    parser.add_argument(
        "--root-char-cap",
        type=positive_int,
        default=DEFAULT_ROOT_CHAR_CAP,
        help=(
            "hard character cap on the root file, failing regardless of "
            f"--strict (default: {DEFAULT_ROOT_CHAR_CAP:,})"
        ),
    )
    parser.add_argument(
        "--root-char-warn-fraction",
        type=float,
        default=DEFAULT_ROOT_CHAR_WARN_FRACTION,
        help=(
            "warn once the root file reaches this fraction of the cap "
            f"(default: {DEFAULT_ROOT_CHAR_WARN_FRACTION})"
        ),
    )
    parser.add_argument(
        "--root-growth-gate-fraction",
        type=unit_fraction,
        default=DEFAULT_ROOT_GROWTH_GATE_FRACTION,
        help=(
            "with --baseline, forbid ANY net growth of the root file once it "
            "reaches this fraction of --root-char-cap "
            f"(default: {DEFAULT_ROOT_GROWTH_GATE_FRACTION}). Must be in "
            "(0, 1]; pass --no-root-growth-gate to turn the gate off."
        ),
    )
    parser.add_argument(
        "--no-root-growth-gate",
        action="store_true",
        help="with --baseline, report the root file's growth but never fail "
        "on it. For a caller whose baseline is not a merge base (a tip "
        "fallback counts the base's own trims as this branch's growth), and "
        "as the honest spelling of 'off' -- an out-of-range fraction is not.",
    )
    parser.add_argument(
        "--total-char-limit",
        type=positive_int,
        default=DEFAULT_TOTAL_CHAR_LIMIT,
        help=(
            "the CLI's total instruction-file limit to gate the closure "
            f"against, failing regardless of --strict (default: "
            f"{DEFAULT_TOTAL_CHAR_LIMIT:,}, the floor every model gets)"
        ),
    )
    parser.add_argument(
        "--repo-margin",
        type=non_negative_int,
        default=DEFAULT_REPO_MARGIN_CHARS,
        help=(
            "characters of --total-char-limit reserved for a repo CLAUDE.md "
            "loaded alongside this closure; pass 0 when measuring a repo's "
            f"own file (default: {DEFAULT_REPO_MARGIN_CHARS:,})"
        ),
    )
    parser.add_argument(
        "--fragment-cap",
        type=positive_int,
        default=DEFAULT_FRAGMENT_CAP_BYTES,
        help=(
            "per-file byte cap on non-root closure files, failing regardless "
            f"of --strict (default: {DEFAULT_FRAGMENT_CAP_BYTES:,})"
        ),
    )
    parser.add_argument(
        "--agents-md-cap",
        type=positive_int,
        default=DEFAULT_AGENTS_MD_CAP_BYTES,
        help=(
            "byte cap on AGENTS.md, matching Codex's 32 KiB project_doc_max_bytes "
            f"default (default: {DEFAULT_AGENTS_MD_CAP_BYTES:,})"
        ),
    )
    parser.add_argument(
        "--no-agents-md-gate",
        action="store_true",
        help="report AGENTS.md byte count but never fail on it",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="exit 1 if over budget (default: advisory, exits 0). In --compare "
        "mode this covers the compared total too, so a bump that would cross "
        "the budget fails even while the current pin is under it.",
    )
    args = parser.parse_args(argv)

    if args.baseline and args.compare:
        # They measure different closures against different references, so a
        # combined run would print two deltas with no stated relationship and
        # invite reading one as the other. Refuse rather than pick.
        print(
            "error: --baseline and --compare answer different questions "
            "(this repo's own change vs a submodule pin bump); pass one.",
            file=sys.stderr,
        )
        return 2
    if args.repo_margin >= args.total_char_limit:
        # A margin that eats the whole limit leaves a gate of zero or less,
        # which fails every closure while printing a reason about size.
        print(
            "error: --repo-margin must be smaller than --total-char-limit.",
            file=sys.stderr,
        )
        return 2
    if args.merge_result and (args.baseline or args.compare or args.max_growth is not None):
        print("error: --merge-result excludes --baseline, --compare, --max-growth.",
              file=sys.stderr)
        return 2
    if args.max_growth is not None and not args.baseline:
        # Otherwise the flag silently does nothing, which is the shape
        # `fail-fast.md` warns about: a guard whose pass path and whose
        # never-ran path look identical.
        print("error: --max-growth requires --baseline.", file=sys.stderr)
        return 2

    base = Path(args.base).resolve()
    reader = local_reader(base)
    if args.merge_result:
        tree, why = merge_result_tree(base, args.merge_result)
        if tree is None:
            print(f"error: --merge-result: {why}", file=sys.stderr)
            return 2
        reader, missing_pins = merge_tree_reader(base, tree)
        measured = f"{base} merged with {args.merge_result} (tree {tree[:12]})"
    else:
        measured = f"{base} ({checkout_state(base)})"
    files, missing, inline, ambiguous = walk_closure(args.root, reader)
    if args.merge_result and missing_pins:
        pins = ", ".join(missing_pins)
        print(f"error: --merge-result: unfetched submodule pins: {pins}", file=sys.stderr)
        return 2

    if not files:
        # A closure that resolved nothing is not a small closure. Fail loudly
        # rather than printing "0 bytes, under budget", which is what an
        # unreadable root or a wrong --base would otherwise look like.
        print(
            f"error: could not read {args.root} under {measured}; nothing measured.",
            file=sys.stderr,
        )
        return 2

    print(
        render(
            files, missing, inline, ambiguous, args.budget,
            args.bytes_per_token, measured,
        )
    )

    if args.merge_result:
        # Count the file the walk read; an uncheckable cap must not pass.
        try:
            root_chars = cli_char_count(reader(args.root).decode("utf-8"))
        except UnicodeDecodeError:
            print(f"error: {args.root} is not UTF-8 under --merge-result", file=sys.stderr)
            return 2
    else:
        root_chars = root_char_count(base, args.root)
    root_over, root_text = render_root_chars(
        root_chars,
        args.root,
        args.root_char_cap,
        args.root_char_warn_fraction,
    )
    print(root_text)

    frag_over, frag_text = render_fragment_caps(files, args.fragment_cap)
    print(frag_text)

    total_over, total_text = render_total_chars(
        [
            (path, cli_char_count(reader(path).decode("utf-8", errors="replace")))
            for path, _size, _depth in files
        ],
        args.total_char_limit,
        args.repo_margin,
    )
    print(total_text)

    agents_over = False
    agents_path = base / "AGENTS.md"
    agents_size = agents_path.stat().st_size if agents_path.is_file() else None
    if args.merge_result:
        agents_blob = reader("AGENTS.md")
        agents_size = None if agents_blob is None else len(agents_blob)
    if agents_size is not None:
        reported_over, agents_text = render_agents_md_cap(
            agents_size, args.agents_md_cap
        )
        print(agents_text)
        if reported_over and args.no_agents_md_gate:
            print("  (reported only: --no-agents-md-gate is set)")
        agents_over = reported_over and not args.no_agents_md_gate

    total = sum(size for _, size, _ in files)
    after_total = None
    growth_over = False
    root_growth_over = False
    if args.baseline:
        base_files, base_missing, base_inline, base_amb = walk_closure(
            args.root, baseline_reader(base, args.baseline)
        )
        baseline_total = sum(size for _, size, _ in base_files)
        if not base_files:
            # The dangerous failure, and the reason this is a hard error
            # rather than a zero baseline. An unresolvable rev makes every
            # file read as absent, so the delta would report the ENTIRE
            # closure as growth -- a confident "this PR added 1.2 MB" that
            # is an artifact of a typo'd ref. `fail-fast.md`: a check whose
            # failure path and pass path print the same shape is not a check.
            print(
                f"error: could not read {args.root} at {args.baseline}; "
                "nothing to baseline against. Is the revision fetched and "
                "does it contain that file?",
                file=sys.stderr,
            )
            return 2
        # The baseline is a different closure from the working tree's, so its
        # own diagnostics have to be surfaced too -- the same reasoning the
        # compare path applies. A fragment that was dangling at the baseline
        # and is fixed here would otherwise silently inflate the growth.
        for path, cited_by in base_missing:
            print(f"  note [at {args.baseline}]: {path} did not resolve "
                  f"(cited by {cited_by})")
        for path, cited_by in base_inline:
            print(f"  note [at {args.baseline}]: inline @{path} did not resolve "
                  f"(in {cited_by}; not counted)")
        for path, n in base_amb:
            print(f"  note [at {args.baseline}]: {path} has {n} unclosed fence "
                  f"marker(s), so its import parse is ambiguous")
        print(
            render_delta(
                baseline_total,
                total,
                args.bytes_per_token,
                f"Closure delta (this working tree against {args.baseline})",
                f"at {args.baseline}",
                "working tree",
            )
        )
        root_growth_reported, root_growth_text = render_root_growth(
            root_char_count_at(base, args.root, args.baseline),
            root_char_count(base, args.root),
            args.root,
            args.root_char_cap,
            args.root_growth_gate_fraction,
        )
        print(root_growth_text)
        if root_growth_reported and args.no_root_growth_gate:
            print("  (reported only: --no-root-growth-gate is set)")
        root_growth_over = root_growth_reported and not args.no_root_growth_gate
        growth = total - baseline_total
        if args.max_growth is not None and growth > args.max_growth:
            print(
                f"\n  GROWTH OVER LIMIT: +{growth:,} B exceeds the "
                f"{args.max_growth:,}-byte limit."
            )
            growth_over = True
    if args.compare:
        # Baseline the CURRENT side on the parent's recorded gitlink, not on
        # the submodule's checked-out tree -- see gitlink_rev's docstring for
        # why the two differ exactly when this tool is being used.
        pin = gitlink_rev(base, args.submodule)
        if pin is None:
            print(
                f"error: {args.submodule} is not a recorded submodule of "
                f"{base}; --compare needs a gitlink to baseline against.",
                file=sys.stderr,
            )
            return 2
        before_files, before_missing, before_inline, before_amb = walk_closure(
            args.root, submodule_reader(base, args.submodule, pin)
        )
        before_total = sum(size for _, size, _ in before_files)
        after_files, after_missing, after_inline, after_amb = walk_closure(
            args.root, submodule_reader(base, args.submodule, args.compare)
        )
        after_total = sum(size for _, size, _ in after_files)
        if not after_files:
            print(
                f"error: could not resolve the closure with {args.submodule} "
                f"at {args.compare}; is the submodule populated and fetched?",
                file=sys.stderr,
            )
            return 2
        # Validate the two closures INDEPENDENTLY. The previous condition,
        # `after_missing and not before_missing`, silently accepted three
        # wrong states: a baseline whose own dangling import the target
        # happens to fix, a new target-side miss whenever the baseline also
        # had one, and any baseline defect at all -- since in compare mode
        # the working-tree `missing` list is measured at whatever the
        # submodule is checked out to, which during a pin bump is the
        # target. So neither side was actually being checked.
        for label, misses in (
            (f"the recorded pin ({pin[:8]})", before_missing),
            (f"the target ({args.compare})", after_missing),
        ):
            if misses:
                print(
                    f"error: {len(misses)} dangling anchored import(s) at "
                    f"{label}:\n"
                    + "\n".join(f"    {p}  (cited by {c})" for p, c in misses),
                    file=sys.stderr,
                )
                return 2
        # An inline import that resolves at the pin but not at the target
        # makes `after_total` shrink for the wrong reason, so the delta would
        # read as a favourable bump rather than an incomplete comparison.
        resolved_before = {p for p, _, _ in before_files}
        lost = sorted(
            p for p, _ in after_inline if p in resolved_before
        ) + sorted(p for p, _ in after_missing if p in resolved_before)
        if lost:
            print(
                "error: these imports resolve at the current pin but not at "
                f"{args.compare}, so the delta would be incomplete:\n"
                + "\n".join(f"    {p}" for p in lost),
                file=sys.stderr,
            )
            return 2
        # Local mode reports unresolved inline tokens and ambiguous parses;
        # compare mode measures two DIFFERENT closures, neither of which is
        # the one local mode just reported, so its diagnostics have to be
        # emitted too or the delta is the only thing a reader sees.
        for label, inl, amb in (
            (f"recorded pin ({pin[:8]})", before_inline, before_amb),
            (f"target ({args.compare})", after_inline, after_amb),
        ):
            for path, cited_by in inl:
                print(f"  note [{label}]: inline @{path} did not resolve "
                      f"(in {cited_by}; not counted)")
            for path, n in amb:
                print(f"  note [{label}]: {path} has {n} unclosed fence "
                      f"marker(s), so its import parse is ambiguous")
        print(
            render_delta(
                before_total,
                after_total,
                args.bytes_per_token,
                f"Pin-bump delta (submodule resolved at {args.compare})",
                "current",
                f"at {args.compare}",
            )
        )
        if after_total > args.budget >= before_total:
            print(f"\n  This bump would cross the {args.budget:,}-byte budget.")
        total = before_total

    if missing:
        # A dangling anchored import is a defect rather than a size finding,
        # so it fails regardless of --strict. Unresolved INLINE tokens do not
        # fail: they are reported above, being usually prose.
        return 1
    if root_over:
        # Same reasoning as `missing` above, and deliberately NOT gated on
        # --strict: the byte budget is ours to miss, while this cap belongs
        # to the harness and crossing it means the file is not fully loaded.
        # See the DEFAULT_ROOT_CHAR_CAP comment for why that failure is
        # silent everywhere else.
        return 1
    if frag_over:
        # Same stance as root_over above, and NOT gated on --strict. See
        # DEFAULT_FRAGMENT_CAP_BYTES for why this one fails rather than warns.
        return 1
    if total_over:
        # The CLI's own total limit, so the same stance as root_over: not
        # gated on --strict. See DEFAULT_TOTAL_CHAR_LIMIT.
        return 1
    if agents_over:
        # OpenAI Codex's default project_doc_max_bytes limit, so the same
        # stance as root_over: not gated on --strict. See
        # DEFAULT_AGENTS_MD_CAP_BYTES.
        return 1
    if root_growth_over:
        # NOT gated on --strict, and not on --max-growth either. This one
        # defends the harness's own hard cap rather than a budget of ours,
        # so it takes the same stance as root_over above: on by default,
        # with --no-root-growth-gate as the way to turn it off. Making it
        # opt-IN instead would reproduce the advisory step this ratchet
        # exists because of.
        #
        # The flag named here was --root-growth-gate-fraction until that
        # flag stopped being a disable route: an out-of-range fraction never
        # reliably disabled anything (a file past the cap is past 1.5 * cap
        # too) and is now rejected by unit_fraction outright.
        return 1
    if growth_over:
        # Not gated on --strict either, but for the opposite reason to the
        # caps above: this one only fires when the operator passed an
        # explicit --max-growth, so asking for a second flag to honour the
        # first would make the limit silently inert.
        return 1
    # --strict covers the compared total too. Gating only on the current
    # total would print "this bump would cross the budget" and then exit 0,
    # which contradicts what the flag says it does.
    if args.strict and max(total, after_total or 0) > args.budget:
        return 1
    return 0


if __name__ == "__main__":
    from lib.provenance import print_provenance  # noqa: E402
    print_provenance(__file__)
    sys.exit(main())
