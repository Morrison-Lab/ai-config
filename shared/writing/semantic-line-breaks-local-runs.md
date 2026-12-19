# Running the semantic line break check locally

Split out of [`semantic-line-breaks.md`](semantic-line-breaks.md) (ai-config#6821).
That file states the rule and the advisory-exit-0 trap.
This one holds the ways a local run of the `new-line-breaks` check reports clean over lines it never read.

**Run it AFTER committing, not before: it diffs `<base>...HEAD`, so
uncommitted work is invisible to it and a pre-commit run reports clean
vacuously.**
This is a nastier version of the advisory-exit-0 trap in [`semantic-line-breaks.md`](semantic-line-breaks.md), because here
the output is a positive all-clear rather than a warning nobody reads.
With nothing committed yet, `HEAD` still equals the base ref, so the diff is
empty and the script says `No lines missing semantic breaks` --- a true
statement about an empty diff, easily misread as a verdict on the work in
the tree.
The tell is that it passes instantly on a diff you know is large.
So commit first, then run it, then amend or add a fixup for whatever it
names.
And when quoting the result as evidence (a PR body's verification section),
re-run it against the pushed head rather than reusing an earlier run's
output.
(ai-config#752, 2026-07-27: the pre-commit run reported clean and that claim
went into the PR body; the same content flagged 7 lines the moment it was
run again after committing.)

(A fourth pre-commit false clean, counting `memories/git-diffing.md`'s two:
ai-config#2381, 2026-08-27.
A pre-commit run passed over new uncommitted lines,
and the identical post-commit invocation flagged one of them.
The session then nearly recorded this rule a third time, in
`memories/tools.md`, because its dupe grep was phrase-keyed ---
`nlb|NLB_BASE_REF|gha-check-new-line-breaks` over `memories/` ---
a population that never included this fragment at all,
and `memories/git-diffing.md`'s entry contained none of those strings;
a mechanism-keyed grep (`unified=0`) found both at once, per
[`grep-is-not-coverage`](../workflow/grep-is-not-coverage.md).
That recurrence count meets
[`deterministic-tools`](../principles/deterministic-tools.md)'s bar for an
instrument rather than more prose:
a dirty-tree warning in the checker itself is tracked as ai-config#2382.
[Morrison-Lab/gha#826](https://github.com/Morrison-Lab/gha/pull/826) shipped that dirty-tree warning as `NLB_SCOPE=auto`, which widens the check to the working tree exactly when it is dirty.
[`warn-new-line-breaks-on-push.py`](../../hooks/warn-new-line-breaks-on-push.py) now pins `NLB_SCOPE=committed`,
so the pre-push hook keeps predicting CI on the pushed commits
rather than also warning on uncommitted edits CI will never see.
That pin closes the "hook over-warns" question [ai-config#3027](https://github.com/Morrison-Lab/ai-config/issues/3027) raised.
(measured 2026-09-02 on [ai-config#3089](https://github.com/Morrison-Lab/ai-config/pull/3089).)

**A third dirty-tree symptom, and the only one that flags a line you never
touched: the line NUMBERS come from the commit and the line CONTENT comes
from the tree.**
Both cases around this one describe the check reporting the *committed*
state --- vacuously clean, or stale.
This one reports a line that is unchanged in both states and appears in
neither's diff, which is why it reads as a checker bug rather than as the
run-after-committing rule firing again.

The mechanism is one function boundary.
`_added_line_numbers()` derives its line numbers from
`git diff --unified=0 <base>...HEAD`, so they are numbered against **HEAD**.
`find_violations()` then does `path.read_text()` and indexes
`lines[line_no - 1]`, which is the **working tree**.
An uncommitted insertion above shifts every later line, so the two
snapshots disagree by exactly that many lines and the check classifies a
neighbour it was never pointed at.

That is [`verify-the-right-artifact`](../workflow/verify-the-right-artifact.md)
inside a single instrument: an index from one artifact, content from
another.
It also explains why the flagged line is often a long pre-existing one ---
the corpus has many, and any of them can drift under the cursor.

- **Do:** commit, then re-run, before believing a flag on a line your diff
  does not contain.
- **Do:** check whether the reported line appears in `git diff -U0` at all;
  absent means the numbering is off, not that the checker is wrong about
  the line's contents.
- **Don't:** hand-edit the flagged line --- it is someone else's line, and
  editing it makes a pre-existing violation yours.
- **Don't:** file it as a checker bug; the check is documented to diff
  `<base>...HEAD` and never claimed to read the tree consistently.

(Measured 2026-08-21 on
[ai-config#1787](https://github.com/Morrison-Lab/ai-config/pull/1787).
A dirty-tree run flagged `skills/post-merge/SKILL.md:916`, an anti-pattern
bullet about force-pulling a diverged checkout, roughly 140 lines from the
nearest edit.
`git diff origin/main -- <path>` did not contain it and `git diff -U0` put
it outside every added hunk;
the merge base carried it verbatim.
Committing and re-running cleared it with no edit to that line.)

**On a branch that already has commits, the same mistake reports the opposite
symptom: the violations you just fixed, quoted in their pre-edit form.**
The case above assumes nothing is committed yet, so `HEAD` equals the base
and the diff is empty.
Fixing a *review* finding is the other situation, and the more common one:
the branch already carries commits, so the diff is not empty --- it is simply
the committed state, which still holds the long lines whose replacements sit
uncommitted in the tree.
The check duly reports them.

That inverts the misreading, and the inverted one is worse.
A vacuous all-clear at least invites suspicion, whereas this output looks
like a fix that did not work --- which invites re-editing prose that is
already correct, or doubting where the reviewer's finding actually pointed.
The tell from the case above, passing instantly on a large diff, does not
fire here, because the check runs normally and reports real lines.
The tell for this one is that the flagged text is the *old* wording of lines
you know you changed: if the report quotes a string no longer in the file, it
is describing `HEAD` rather than your tree.
One `grep` for a quoted fragment settles it.

So the rule is unchanged and only the failure looks different: commit first,
then measure.

- **Do:** re-run the check after committing whenever it flags lines you
  believe you already fixed, before touching the prose again.
- **Don't:** conclude a reflow failed because a pre-commit run still reports
  the old lines.

(Morrison-Lab/ai-config#835, 2026-07-30: a round-2 reflow was checked before
committing, and the scan returned the original 154- and 175-character lines
verbatim.
Re-running after the commit reported 0 multi-sentence lines and 1 over-80
line out of 38 added.)

**A rebase or cherry-pick expires the result, so re-run it after moving the
commit to a new base.**
The rule above covers a check that ran too early, against an empty diff.
This is its mirror: a check that ran correctly, and whose answer has since
stopped applying.
A diff-scoped check answers a question about `<base>...HEAD`, so changing the
base asks a different question, and the previous answer is about a diff that
no longer exists.

Cherry-picking onto a fresh `main` is the usual way this happens, and it is
the worst moment for it, because attention is on whether the *content*
survived the move.
The checks feel like settled history rather than like something the move
invalidated, so nothing re-runs them, and the PR opens carrying an all-clear
that was true of a different diff.

Treat any change of base as invalidating every diff-scoped result at once:
this check, the banned-punctuation scan in
[`ascii-punctuation-in-source`](../coding/ascii-punctuation-in-source.md),
and a repo's own `lint-changed-lines`.
The re-run is seconds; the alternative is a reviewer finding what your own
instrument already knew how to find.
(Morrison-Lab/ai-config#833 -> #836, 2026-07-29: #833 merged while a
follow-up commit was mid-push, so that commit was cherry-picked onto a fresh
branch off the new `main`.
The check had passed on the old branch and was not re-run against the new
head; review then flagged a two-sentence line, which the re-run reproduced on
the first try.)

**A reflow pass of your own expires it too, because the range has two ends and
a rebase only moves one of them.**
The section above states the mechanism generally --- a diff-scoped check
answers a question about `<base>...HEAD` --- and then narrows its conclusion to
the base.
The narrowing is what lets this through.
`HEAD` moves far more often than the base does, and it moves because of your
own edits, so a reformatting pass expires every line-scoped result taken before
it even when nothing rebased and every check ran at the right moment.

The mechanism is that a reformat changes **which lines are added**.
Splitting a long line at a sentence boundary retires one added line and creates
two, and neither of the new ones was in the set an earlier scan examined.
So the earlier answer is not merely old.
It is an answer about lines that no longer exist.

A reflow is the worst of the diff-mutating passes to run late, and the one a
pre-push sweep most encourages running late, because its findings arrive as
warnings to clear rather than as content to write.
Regenerating a generated tree and merging `main` do the same thing on a larger
scale.

The failure is silent and reads as verified, which is what separates it from an
ordinary stale result.
The earlier check genuinely passed, so its output is a true measurement --- and
a true measurement is exactly the kind of thing that gets quoted into a commit
message and a PR body's verification section, where a reviewer meets a specific
numeric claim with nothing in the diff to contradict it.

The remedy is ordering rather than vigilance: run every diff-mutating pass
first, and every line-scoped check afterwards, as one block at the end.
Ordering is checkable, and a resolution to remember is not.

- **Do:** run every diff-mutating pass --- a reflow, a rewrap, a re-sort, a
  generator re-run, a `main` merge --- before any line-scoped check, and run
  the checks last as one block.
- **Do:** re-run a line-scoped check after any pass that edited the diff,
  including one whose whole purpose was to satisfy a different check.
- **Don't:** treat a check's result as durable because it was taken after
  committing and with the three-dot range --- that range's `HEAD` end moves
  with every edit you make.
- **Don't:** quote a check's output in a commit message or PR body without
  re-running it at the head you are about to push.

**Re-run markdownlint in that block too, even though it is not line-scoped ---
it is the only one of these that actually reddens `validate`.**
The rule above enumerates line-scoped checks, and a reader takes the
enumeration as the list: this check, the banned-punctuation scan,
`lint-changed-lines`.
Markdownlint is not on it, because it is whole-file rather than diff-scoped,
so nothing about the phrase "line-scoped check" reaches it.

Its scope and its severity run opposite to everything else in the block, which
is what makes the omission expensive.
`validate.yml` runs both `npx --yes markdownlint-cli2` and
`check-new-line-breaks` as blocking checks (each fails the job on a non-zero
exit).
Markdownlint is the one the ordering rule above leaves out, and a reflow can
introduce a rule violation none of the enumerated line-scoped scans can see ---
MD018 when a split lands an issue reference in column 1 (the section further
down owns that collision), and MD022 when it disturbs the blank line around a
heading.

- **Do:** run markdownlint last, alongside the line-scoped checks, after every
  diff-mutating pass.
- **Don't:** read "line-scoped checks" as the whole re-run list --- the
  whole-file one is the only one that can fail the build.

(Morrison-Lab/ai-config#1259, 2026-08-07: `3c2cd225` moved 38 case records out
of `CLAUDE.md`, then converted em-dashes on the diff's added lines, verified
with `git diff | grep -c` for banned glyphs at 0, then reflowed long lines to
clear `check-new-line-breaks`, verified at 0 warnings, then pushed quoting the
punctuation result.
The reflow split a list item, so the line carrying an em-dash was not in the
set the punctuation pass had scanned, and that pass was never re-run.
Review found the surviving glyph at `CLAUDE.md:420` --- the only one left in
the whole diff --- and noted that it contradicted the commit message's own
claim.
Fixed in `a06aa88f`.
Both passes ran after committing and with the three-dot range, so every remedy
this file and [`semantic-line-breaks.md`](semantic-line-breaks.md) offer was already being followed.)

**Relocating prose makes its multi-sentence lines yours, for the same
diff-scoped reason.**
Moving a section between files edits none of its lines and still puts every one
of them in the diff as an added line, so a file split or extraction hands you
the whole moved body to reformat.
[`ascii-punctuation-in-source`](../coding/ascii-punctuation-in-source.md) owns
the full statement of this, including why the scope-creep caution does not apply
and why deferring to a corpus-wide sweep does not either --- read it there
rather than re-deriving it.

Two mechanics specific to this check when you do the pass.
Use the real `check-new-line-breaks` rather than a hand-rolled matcher: a local
heuristic disagrees with it in both directions, over-reporting on ordered-list
markers and under-reporting a boundary like `.)` where the period is not the
last character before the space.
And prove the reflow changed nothing else, by comparing whitespace- and
markup-normalized word lists against the pre-move version --- a mechanical
reflow is exactly the operation that can silently drop a marker or a clause.

**When hand-reformatting a line the check flagged, copy the raw line rather
than the check's own report of it.**
The script strips a bullet marker or blockquote prefix before handing the
text to its sentence splitter, which is right for counting sentences and
wrong for reproducing the line.
So a reformat built from that output quietly loses the `- ` or `> ` the
original carried: a changelog entry stops being a list item while every
sentence inside it stays intact.

Nothing catches that on its own.
Re-running the check passes, because it re-strips a marker that is no longer
there to strip, and the reformatted prose reads correctly to a human.
The one instrument that decides it is a word-level diff of the two texts with
whitespace normalized away --- a dropped marker shows up as a missing token,
and so does any punctuation the reformat rewrote in passing.
Treat both as real findings rather than noise, since the whole premise of a
reformat is that only line wrapping changed.

Run that diff in **both** directions, though, and not only in the
did-anything-go-missing direction its wording invites.
A token the move *added* is as much a violation of that premise as one it
dropped, and a one-sided comparison passes over it --- which is how a
`grep '^+'` extraction's own `++ b/<path>` diff header rode into merged prose
in ai-config#1290.
Note also what the normalization costs: a dropped blank line contributes no
words, so this instrument cannot see a paragraph boundary the move collapsed
either.
[`fail-fast`](../principles/fail-fast.md)'s third pattern direction owns both
halves.
(ai-config#779, 2026-07-28: a demo reformat of one of gha's changelog
fragments dropped its leading `- ` and rewrote an em dash as `---`.
The check reported the result clean; the word diff found both.)

**A third blind spot, and the one that survives running the diff both ways: a
defect BOTH sides share.**
The two above are differences the normalization cannot represent.
This one is a defect the normalization deliberately ERASES, so the comparison is
not merely silent about it --- it is silent in both directions at once, and the
both-ways rule just above buys nothing against it.

The reasoning is short.
A both-sides comparison validates the TRANSFORMATION, never the INPUT.
Whatever class of difference the normalization exists to ignore, whitespace and
inline markup here, is exactly the class it cannot report --- and a flaw already
present in the ORIGINAL text falls in that class as readily as one the reflow
would have introduced.
The check then passes with a reassuringly specific word count, and the defect
ships untouched.

The worked shape is a hyphenated compound the author split across a line break,
`close-` ending one line and `order foot.` opening the next.
Collapsing `\s+` to a single space turns the pre-reflow and the post-reflow text
alike into `close- order foot.`, so the word lists match exactly and the check
reports nothing lost and nothing added, while both versions render that stray
space.

So pair the transformation check with one aimed at the INPUT.
For a reflow the cheap one is a scan for a line ending in a hyphen, anchored on
an alphanumeric so this corpus's own `---` convention does not flood it:

```bash
grep -rnE '[[:alnum:]]-$' shared/
```

Run it against the PRE-reflow text as well, since its whole point is to judge
text the comparison has already agreed with itself about.
Do not answer this by widening the normalization instead, per
[`address-every-comment`](../workflow/address-every-comment.md)'s rule that
extending a normalizer can break a term the previous version matched.

- **Do:** name the class of difference a normalization erases, and add a check
  aimed at that class over the input.
- **Do:** run the input-side check on the pre-reflow text too --- a defect the
  comparison cannot see is one it never had an opinion about.
- **Don't:** read "identical, N words, nothing lost or added" as a statement
  about the text; it is a statement about the edit.
- **Don't:** widen the normalization to swallow such a defect --- that degrades
  the comparison it exists to make.

(2026-08-16: a design-doc reflow was verified this way and reported "identical,
6498 words, nothing lost or added", while `close-` / `order foot.` sat split
across a line break in both versions; it was caught by eye, reading the
reflowed output.
The detector above, run over `shared/` at `41d82611`, returns exactly four
pre-existing instances and no false positives from the `---` convention, so the
class is live in this corpus and the scan is precise enough to act on.)

**Breaking a line just before an issue reference turns it into a malformed
heading.**
This corpus writes `#NNNN` references constantly and mandates one clause per
line, so the two conventions eventually collide: a clause beginning with an
issue number puts `#` in column 1, markdownlint reads it as an ATX heading with
no space after the hash, and `validate` fails MD018.

It is worth knowing because of *where* it surfaces.
The banned-punctuation and multi-sentence scans both pass, since neither looks
at column 1, and the line reads perfectly as prose --- so the first report comes
from CI, on a file whose content is entirely correct.
Nothing about writing the sentence suggests a formatting problem.

Reword so the clause opens with a word rather than the reference:
prefer "Round 2 on #1287 sharpens why" over the possessive form that leads with
the number.
Note that quoting the bad form in prose reproduces the fault whenever the quote
wraps onto a fresh line, which is how this very paragraph first failed.
Derive the class rather than fixing the reported line, since one collision
usually means others: `git diff <base>...HEAD | grep '^+' | tail -n +2 |
sed 's/^+//' | grep -nE '^#[^ #]'` returns every added line that opens with a
bare `#`.
The `tail -n +2` is load-bearing whenever such a pipeline's output is *kept*
rather than filtered again --- the diff's own `+++ b/<path>` header starts with
`+` too, so it survives the first grep and the `sed` mangles it into
`++ b/<path>` instead of removing it.
Dropping it by position rather than by pattern is deliberate: no prefix
separates the header from an added line that itself begins with `++`, per
[`fail-fast`](../principles/fail-fast.md)'s third direction.
It is harmless in this particular pipeline only because the trailing `^#`
filter discards the mangled header anyway.

**`tail -n +2` strips exactly one header, so on a multi-file diff the
position trick under-corrects.**
A diff carries one `+++ b/<path>` header per file, all of them surviving the
`grep '^+'`, and `tail -n +2` removes only the first --- so a two-file diff
leaves one mangled `++ b/<path>` line in the stream, and an N-file diff
leaves N-1.
A trailing filter (the `^#` grep above) still discards them, but a pipeline
whose output is *counted* or *kept* silently inflates by N-1: an added-lines
count reads one high per extra file, and the phantom line reads as content.
For a count, skip the extraction entirely and sum
`git diff --numstat <base>...HEAD`'s first column, which has no headers to
strip.
For kept content, drop headers per file rather than by global position ---
`grep '^+' | grep -v '^+++ '` --- which is safe exactly when every `+++ `
line in the stream is a real header.
The dangerous class is an added source line beginning `++ ` (two pluses
then a space): git's own `+` prefix turns it into a raw `+++ ` line, which
no pattern can tell from a header, per the fail-fast caveat above.
So the precondition check is a per-line membership test, not a pattern and
not an aggregate: each `+++ ` line's target must be a changed file's
`b/<path>` or `/dev/null`, and any other target is a phantom.

```bash
git diff --name-only <base>...HEAD | sed 's|^|b/|' > /tmp/known
git diff -U0 <base>...HEAD | grep '^+++ ' | sed 's/^+++ //' |
  while read -r t; do
    [ "$t" = /dev/null ] && continue
    grep -qxF "$t" /tmp/known || echo "phantom: +++ $t"
  done
```

Any `phantom:` line means fall back to parsing the diff's hunk structure
instead of prefix-filtering.
An aggregate comparison --- the stream's `^+++ ` line count against
`--numstat`'s file count --- cannot serve here: a header-deflating file (a
binary, a mode-only change) and a `++ ` source line elsewhere in the same
diff cancel, leaving the totals equal over a stream that still carries a
phantom, while a per-item test has nothing to cancel.
Note the deflating files are irrelevant to the filter's own safety --- a
missing header drops nothing --- so the aggregate was also counting a
quantity the question never depended on.
The residual limit: a phantom whose text coincidentally names a changed
file's own `b/<path>` --- or is literally `/dev/null`, colliding with the
deletion-header sentinel the test skips --- is indistinguishable from a
real header by any stream inspection, so certainty past that point is
hunk-structure parsing.

- **Do:** count added lines from `--numstat`, not from a header-stripped
  extraction.
- **Do:** verify every `+++ ` line's target is a changed file's `b/<path>`
  or `/dev/null` before trusting a `^+++ ` header filter on kept content,
  and fall back to hunk-structure parsing on any phantom.
- **Don't:** reuse the single-`tail` pipeline on a multi-file diff when its
  output is counted or kept --- it was written for a one-file diff, and each
  extra file adds one phantom line.
- **Don't:** guard the header filter with a single-line pattern or an
  aggregate count --- a raw `+++ ` line matches every header pattern, and
  totals can cancel; only the per-line membership test decides it, up to
  the coincidental-path and `/dev/null`-sentinel limits above.

(Morrison-Lab/ai-config#1476, 2026-08-15, review round 1, finding 2: a PR
body claimed "13 added lines" over a two-file diff whose true count was 12
--- the extraction pipeline above had left the second file's `+++` header in
the stream, and the header was counted as an added line.
The reviewer derived 12 from the PR's own `additions` field; `--numstat`
confirms it.)

- **Do:** scan added lines for a column-1 `#` before pushing, with the same
  after-committing, three-dot discipline the other diff-scoped scans use.
- **Do:** reword the clause to open with a word, keeping the reference inline.
- **Don't:** rely on the punctuation or sentence-count scans to catch it ---
  neither reads column 1.
- **Don't:** fix only the line CI named; the same phrasing habit produces the
  collision wherever a clause happens to start with a reference.

**Repointing a citation to a longer filename can push an untouched
`memories/` file over its hard-gated size ceiling, with zero content added.**
The "Relocating prose" section above is about the *moved* content's own
lines growing.
The citing side has its own version, and it fires on a file you never meant
to touch beyond a one-word swap.
`memories/` files sit under a hard-gated ceiling --- the checker script
calls itself advisory, but `test_check_memory_file_size.py`'s own
regression test asserts the *live corpus* stays under it, which is a
different, non-advisory guarantee --- so a file already sitting exactly at
1250 lines has zero headroom.
Repointing one citation inside it to a longer replacement name rewraps the
sentence carrying it, and in this semantic-line-break corpus that rewrap can
add a whole line, pushing the file to 1251 and failing CI though not one
word of content changed.

- **Do:** after repointing a citation, `wc -l` any touched `memories/` file
  that was near 1250 lines, and re-wrap the sentence to recover the line if
  it crossed.
- **Do:** read `test_check_memory_file_size.py` itself, not just the
  checker script's docstring --- the docstring calls the check advisory,
  and the test suite hard-gates the live corpus anyway.
- **Don't:** assume a citation swap with no other content change cannot
  move a file's line count.

(Morrison-Lab/ai-config#1291, 2026-08-08: repointing citations from
`fully-clean.md` to the longer `review-verdict-pitfalls.md` inside
`memories/claude-bot-workflows.md` and `memories/github-actions.md` tipped
each from exactly 1200 to 1201 lines, failing `validate` with no content
change; fixed by re-wrapping the same sentences at a different clause
boundary, restoring both to 1200.)

**Neither gate can tell a clause reflow from a line-wise fill to 80 columns over the same sentences, so a green run is weak evidence that a reflow was done right.**

Both instruments are described at length in [`semantic-line-breaks.md`](semantic-line-breaks.md) and earlier in this file, and what matters here is how little of a line's shape they look at.
The gate asks two questions: does this line hold more than one sentence, and does an 80-plus-character line carry a mid-line semicolon.
The second is a within-sentence placement rule, and it is the only interior *break* position either instrument examines --- `MD013`, which would notice a column boundary directly, is the rule this repo disables, as noted near the top of this file.

The blindness turns on the **operation**, not on the input, and getting that backwards is what made two review rounds contradict each other.
A **line-wise** fill --- wrapping each source line separately --- merges no sentences and adds no semicolon, so it passes cleanly.
A **paragraph refill** --- `fmt`, `par`, an editor's fill-paragraph, which rejoins lines before wrapping --- does merge sentences, and turns the gate red on the very same input.
Measured on [ai-config#3103](https://github.com/Morrison-Lab/ai-config/pull/3103) (merged 2026-09-03) against its merge base `ba9657270`, classifying every added non-blank Markdown line with the gate's own `classify_line`:

| state | ref | added lines | sentence flags | clause flags | longest line | lines 76-80 | mid-phrase endings |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| unreflowed original | `02cbf00d8` | 184 | 0 | 0 | 630 | 7 | 0 |
| line-wise fill to 80 | `2d3e18fcf` | 440 | 0 | 0 | 84 | 83 | 36 |
| clause-boundary reflow | `ba265b546` | 362 | 0 | 0 | 184 | 31 | 0 |
| paragraph refill of the original | constructed | 336 | 82 | 1 | --- | --- | --- |

The fourth row is built from `02cbf00d8`'s added lines against the same base: contiguous non-blank runs rejoined into paragraphs, then `textwrap.wrap(width=80)` at Python's defaults, then classified the same way.
Its line count is sensitive to that construction --- passing `break_on_hyphens=False` at the same width gives 342 --- while the sentence-flag count holds at 82 across both, and the flag count is the figure the row is making a claim about.

The first three rows are states the PR actually had, and the gate cannot separate them.
The fourth is a construction, included because a reviewer produced it while trying to reproduce this measurement and reported its 83 flags as a refutation --- a correct measurement of a tree that never existed.
Citing the gate over the first three rows is the vacuous verification
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md)'s
"A checker that returns the same verdict on the broken tree is not evidence the fix worked" section describes.

Re-derive rather than trusting those refs: #3103 squash-merged as `2ba27cc7b`, and `git branch -r --contains 02cbf00d8` returns nothing, so the three shas survive only in a local clone.

Two measurements do discriminate, both run once per state rather than once over the branch.

The **longest added line** is the sharpest: a fill to 80 columns cannot exceed it by more than a token, so a ceiling of 84 against 630 and 184 identifies the fill immediately.
The 76-to-80 band is a supporting ratio rather than a second test --- 83 of 440 lines against 7 of 184 and 31 of 362 --- since clause-broken prose lands in that band too, just less often.

```bash
for ref in "$BEFORE" "$AFTER"; do
  git diff "$BASE" "$ref" -- '*.md' | grep '^+[^+]' | cut -c2- |
    awk 'length > 0 { print length }' | sort -n | tail -1
done
```

Then count added lines that end mid-phrase --- on an article, a preposition, a conjunction, or an open bracket --- which separates the fill from both hand-broken layouts at 36 against 0 and 0.

```bash
for ref in "$BEFORE" "$AFTER"; do
  git diff "$BASE" "$ref" -- '*.md' | grep '^+[^+]' | cut -c2- |
    grep -cE '\b(a|an|the|of|to|in|on|for|and|or|is|that|with|by|as|at)$|[[(]$' || true
done
```

Both figures depend on the definition as much as on the tree, so publish the base, the refs, and the pattern beside them, per
[`grep-is-not-coverage`](../workflow/grep-is-not-coverage.md)'s
"A published count needs the ref and the flags it was measured with".
This regex counts every added line rather than only prose lines, and the gate's own `prose_line_numbers` gives a stricter population, so a figure derived the other way will differ.

- **Do:** compare the longest added line and the mid-phrase count across the before and after refs before reporting a reflow verified.
- **Do:** publish the base, the refs, and the pattern with any of those figures, since none is defined by the gate.
- **Do:** say which fill operation you are describing, since a line-wise wrap and a paragraph refill land on opposite sides of the gate.
- **Don't:** cite the `new-line-breaks` gate or markdownlint as evidence that breaks landed at clause boundaries --- between two hand-broken layouts of the same sentences, both are silent.
- **Don't:** read a green gate on the reflowed tree as discriminating.
  Confirm the gate goes red on the **unreflowed** tree first, and drop the citation when it does not.
