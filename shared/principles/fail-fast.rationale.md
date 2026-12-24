# Rationale: fail fast

The mechanism, evidence, and argument behind the rules in
[`fail-fast.md`](fail-fast.md),
moved here to keep it out of the auto-loaded `CLAUDE.md` context.
Each heading mirrors the fragment's own section, and each passage
opens with the bold rule statement it argues for, repeated from the
fragment; the fragment's copy is authoritative.

## Catch conditions by class, never by message text

The rule above bans swallowing every error.
Its natural consequence is that code sometimes needs to handle exactly
*one* failure and let the rest through --- and the way that is reached for
in R, matching on the error's message, quietly reintroduces the problem.

[Advanced R, "Custom
conditions"](https://adv-r.hadley.nz/conditions.html#custom-conditions):

> if you want to detect a specific type of error, you can only work with the
> text of the error message.
> This is error prone, not only because the message might change over time,
> but also because messages can be translated into other languages.

A message-matching handler fails in the direction that hurts.
When the wording drifts or the session runs under another locale, the match
stops firing and the error escapes the handler that was supposed to own it
--- or, worse, a substring match starts catching an unrelated error and
routing it into recovery meant for something else.

Signal a classed condition instead, and put the machine-readable detail in
fields rather than in the sentence:

```r
rlang::abort(
  "Path `blah.csv` not found",
  class = "error_not_found",
  path  = "blah.csv"
)

tryCatch(
  read_thing(p),
  error_not_found = function(cnd) use_default(cnd$path)
)
```

The handler now keys on `error_not_found`, which is part of the interface,
while the sentence stays free to be rewritten or translated.
Unrelated errors are unaffected and keep propagating, which is the property
message matching cannot offer.
(Verified on rlang 1.3.0: the condition's class chain is
`error_not_found` / `rlang_error` / `error` / `condition`.
Note the book shows an older calling convention, passing the class as the
first argument; current `rlang::abort()` takes `message` first and `class`
as a named argument.)

This is also why `try()`, `suppressWarnings()`, and `suppressMessages()`
are listed above as swallowing rather than handling.
The book's own objection is precisely their lack of a class to aim at:

> These functions are heavy handed as you can't use them to suppress a
> single type of condition that you know about, while allowing everything
> else to pass through.

When a specific condition genuinely should be ignored, name it ---
`withCallingHandlers()` plus `rlang::cnd_muffle()` on that class, or
`tryCatch()` on that class --- rather than muting the whole category.
See [Ignoring
conditions](https://adv-r.hadley.nz/conditions.html#ignoring-conditions).

## When exit codes carry meaning, an error path must set its own

The "In code" bullets say to stop with a clear error rather than proceed on bad
state.
Those bullets are silent on **how the stop is spelled**, and in a program whose
exit codes are part of its contract that spelling is the whole of it.

Python's convenience idiom is where this bites.
`raise SystemExit("message")` --- and `sys.exit("message")` --- prints the
string to **stderr** and exits **1**, because a non-integer argument is taken
as a message and the status falls back to 1.
Measured on CPython 3.11.15:

| call | stderr | exit status |
|---|---|---|
| `raise SystemExit("some message")` | `some message` | **1** |
| `sys.exit("some message")` | `some message` | **1** |
| `raise SystemExit(2)` | (nothing) | 2 |
| `raise SystemExit(None)` | (nothing) | 0 |

That is harmless in a script whose only contract is zero-or-nonzero.
It is a **wrong-verdict** bug in one whose codes are semantic, because 1 is
already spoken for.

Note which way the damage runs, since it is not the usual one.
A wrong error message misinforms a human reading the output.
This hands a **substantive answer about the subject** to a machine that asked
a question, in the vocabulary that program is entitled to use --- so no caller
has any reason to doubt it, and the stderr line saying otherwise is read by
nobody.

The remedy is a named constant plus a helper, so no error path can inherit a
default that means something else:

```python
USAGE_EXIT = 2   # distinct from 1, which this script reserves for "not clean"

def die(msg: str) -> None:
    print(msg, file=sys.stderr)
    raise SystemExit(USAGE_EXIT)
```

Then assert the **code**, not the fact of exiting.
`assertRaises(SystemExit)` is satisfied by every value of it, including the
colliding one, so a suite written that way goes green on exactly this defect.
That is an assertion whose expected value makes it unfalsifiable, which
[`fact-check-code-logic`](../coding/fact-check-code-logic.md) already says to
flag in review.

## In a check you run by hand

The shape to watch for is a verification command whose failure path and
whose pass path print the same thing:

```bash
# Wrong -- "none" means "no matches" OR "grep never ran"
grep -P '[\x{2014}]' file || echo "none"
```

`grep` exits non-zero both when it finds nothing and when it errors out,
so a bad pattern, an unreadable file, or an unsupported flag reports
exactly like a clean file.
Nothing looks wrong, and the check is now worse than not having run one,
since it converts an unknown into a confident "verified".

Make the two outcomes distinguishable.
Test the exit status explicitly (`rc=$?`, treating 0 as found, 1 as clean,
anything else as an error), or write the check in a language that raises on
a bad pattern and print an explicit count -- a check reporting `0 hits` out
of a stated number of lines examined cannot silently mean "examined
nothing".

This is [`algorithmatize-checks`](../workflow/algorithmatize-checks.md)'s
partner: that rule says build the instrument instead of eyeballing, and
this one says an instrument that cannot fail loudly is not yet an
instrument.

Note what actually triggered that "code point value ... too large" error,
because it is the reason the pattern is worth keeping as the example.
U+2014 is an unremarkable code point, well inside Unicode's range; the
rejection came from the **locale**.
With `LANG`/`LC_ALL` unset, PCRE runs in non-UTF mode, where any `\x{...}`
above `0xFF` is "too large" -- so the identical command fails bare and
succeeds under `LC_ALL=C.UTF-8`:

```bash
$ grep -P '[\x{2014}]' file                 # LANG unset
grep: character code point value in \x{} or \o{} is too large   # rc=2
$ LC_ALL=C.UTF-8 grep -P '[\x{2014}]' file
file:1:<the matching line>                                      # rc=0
```

That environment-dependence is what makes the `||` so dangerous rather
than merely sloppy: the check can pass on a laptop and silently examine
nothing in a container, with no output difference to notice.
So set the locale explicitly in any check that matches non-ASCII, and
still make the error path distinguishable from the clean one.

**Setting it explicitly is not the same as setting it on the right command,
and a pipeline is where those two come apart.**
An environment-variable prefix binds to the single command it precedes, so in
a pipeline it never reaches the later stages:

```bash
LC_ALL=C.UTF-8 git diff | grep -P '[\x{2014}]'   # prefix reaches git diff only
```

`grep` still runs in the ambient locale, so this fails exactly as the bare
form does while *looking* like the fixed version above.
The correct string is present, one process to the left of where it was needed.

Put the assignment on the command that reads it, or export it around the whole
pipeline:

```bash
git diff | LC_ALL=C.UTF-8 grep -P '[\x{2014}]'                # on the consumer
( export LC_ALL=C.UTF-8; git diff | grep -P '[\x{2014}]' )    # whole subshell
```

This variant is more survivable than the `|| true` above, and worth recording
for the opposite reason: `grep` exits 2 with "code point value ... too large",
so it fails **loudly** and the fix is a one-token move.
The hazard is that a reader who has already internalized "set the locale" sees
the variable on the line and stops looking.

### The same vacuous zero has a second cause: an empty input

Everything above assumes the check **broke** --- a rejected pattern, a wrong
locale, a swallowed non-zero exit --- and prints its failure as a pass.
The identical zero arrives with nothing broken at all, when a perfectly sound
command runs over an input that is empty.
A diff-scoped scan run before anything is committed compares committed history
against itself, so it examines no lines and truthfully reports no findings.

That defeats the guards this section prescribes, which is why it needs
separating rather than folding in.
No command failed, so an `rc=$?` test passes; the exit status is 1, which here
is the *clean* answer rather than an error; and the locale was never involved.
A reader who has internalized "make the error path distinguishable" is still
caught, because there was no error path to distinguish.

The denominator is the one remedy above that covers both causes, and this is
the case that argues for it hardest: `0 findings in 0 lines examined` is
unmistakable where a bare `0` is not.
Report what a check *examined*, not only what it *found*.

Deciding **when** to run such a check, as opposed to how to write it, belongs
to [`skill-checklists`](../workflow/skill-checklists.md)'s pause-point rule ---
a correctly written check still reports on the wrong thing if it runs at the
wrong moment.

### A sound command can still examine almost nothing, when the selection stage collapses

The two cases above are the check **breaking** and the input being **empty**.
This is the one where neither holds: the command is well-formed, the file is
right there with the content in it, and an intermediate **selection** stage
quietly hands the matcher one line instead of forty.

The worked instance is an `awk` range whose closing pattern also matches its
own opening line:

```bash
# scripts/Unit.gd really does contain `func _separate(delta: float) -> void:`
awk '/^func _separate/,/^func [a-z_]+\(.*\) -> (void|bool)/' scripts/Unit.gd |
  grep "position +="        # returns nothing --- the range was ONE line
```

The start anchor matches the function header, and so does the end anchor, so
the range opens and closes on the same line.
`grep` then reports honestly on a single line, and the empty result reads as
"this function never writes `position`" --- which was published as a claim, and
was false.

**The existing awk-range caution does not cover this, and its check passes
here.**
[`avoid-hardcoding-external-data`](../coding/avoid-hardcoding-external-data.md)
warns that "a repeated start anchor makes an `awk` range restart and silently
widen", and prescribes confirming each anchor matches exactly once.
That is the **opposite** direction --- widening, not collapsing --- and both
anchors clear its test: the start matches once, and the end is a general pattern
that legitimately matches many lines.
Its *second* habit is the one that would have caught this, and it generalizes
past `awk`: run the selection once **without** the counting stage, and look at
what it selected.

That is the same point [`algorithmatize-checks`](../workflow/algorithmatize-checks.md)
makes in "A negative control must enter at the real input", where extraction is
named as the usual culprit "precisely because it looks like plumbing rather than
logic".
A denominator states it as a number: `0 hits in 1 line selected` is obviously
wrong, where a bare `0` is not.

### A fourth cause: the check is sound, and the subject is wrong

The three above all leave the instrument examining too little --- it broke, its
input was empty, or a selection stage collapsed.
This one examines a complete, non-empty input, correctly, and reports a true
result about **a different subject** than the question was about.

A diff-scoped checker takes its subject from the **working directory**, which is
the one input nobody passes and nobody prints:

```bash
cd /path/to/other-repo && python3 <checker>   # true, and about the wrong repo
```

Every remedy above passes here.
The exit status is the clean one, so an `rc=$?` test is satisfied.
The input is neither empty nor collapsed, so a denominator comes back non-zero
and healthy-looking --- which is the sharp part, because the denominator is the
remedy the three cases above converge on, and it is measuring the wrong tree.
And the scope line such a checker prints usually names the **comparison** rather
than the **subject**: a base ref like `origin/main` resolves in both
repositories, so the printed scope reads identically whichever one you are in.

That last point is what separates this from
[`deterministic-tools`](deterministic-tools.md)'s "Read the scope an instrument
prints".
There the scope line carries the answer and gets read past, so reading it is the
fix.
Here it is read, it is true, and it carries no information about the dimension
that is wrong.

So state the subject, not only the comparison, and prefer passing it explicitly
over inheriting it from wherever the shell happens to be:

```bash
git -C "$repo" rev-parse --show-toplevel   # name the tree the answer is about
```

The cwd deserves that suspicion specifically because it is **carried in** rather
than chosen: it is set by whatever ran last, so nothing about composing this
command decided it.
[`memories/claude-code-bash-tool.md`](../../memories/claude-code-bash-tool.md) records how it
persists (and, in an agent thread, resets) between calls.

### The narration can be the unfalsifiable part, while the check is fine

Everything above concerns a command whose *output* cannot distinguish pass
from fail.
The adjacent failure leaves the command correct and puts the ambiguity in the
sentence printed next to it:

```bash
git log --oneline HEAD..origin/main -- <files>
echo "(empty above = none of them touch my files)"
```

The `git log` is right, and the `echo` runs unconditionally.
So when the range is non-empty, the output says one thing and the label
beneath it asserts the opposite --- and the label is the part a reader
believes, because it is phrased as a conclusion while the lines above it are
raw data.

It is worse than an ambiguous check for two reasons.
It reads as *more* rigorous, since narrating what a command proves is what a
careful person does.
And it survives review of the command: someone checking your `git log`
invocation finds nothing wrong with it, because nothing is.

The fix is to compute the label or omit it.
Anything that makes the sentence depend on the data will do:

```bash
out="$(git log --oneline HEAD..origin/main -- <files>)"
[ -z "$out" ] && echo "none touch my files" || printf '%s\n' "$out"
```

This is the [`deterministic-tools`](deterministic-tools.md) rule applied to a
status line, which that fragment names outright as a thing to stop composing
by hand.

### A fan-out makes this worse, because every worker fails identically

The one-liner above swallows one command's failure.
A parallel sweep swallows every worker's, and the aggregate then reads as a
finding rather than as an error: not "the check broke" but "nothing was
found", across the whole corpus at once.

The shape is a scan whose per-item worker writes only on a hit, run under
`xargs`/`parallel` with stderr discarded:

```bash
xargs -P 12 -n 1 ./scan.sh < "$OUT/repos.txt" >/dev/null 2>&1   # every failure discarded
```

Any per-worker failure now produces an empty results file, which is exactly
what a clean corpus produces.
The specific trap worth naming: a `chmod +x` that lived in an earlier command
which never ran --- denied by a permission prompt, edited out, lost to a
failed compound --- leaves the script non-executable, so all N invocations
die with "permission denied" into `/dev/null`.
Nothing in the output distinguishes that from success.

Count what you examined, not only what you found.
A worker that appends its own identifier unconditionally, before any
early-exit path, turns the ambiguity into arithmetic:

```bash
echo "$item" >> "$OUT/scanned.txt"     # first line of the worker, not the last
...
echo "scanned $(wc -l < "$OUT/scanned.txt") of $(wc -l < "$OUT/repos.txt")"
```

`scanned 0 of 947` is unmistakable; a bare "no hits" is not.
Place that line **before** the worker's early exits, or the items that failed
their first lookup go unrecorded and the shortfall silently shrinks --- which
converts this instrument back into the thing it was built to replace.

Distrust a sweep that reports zero, and distrust one whose scanned count you
never printed.

#### A zero-shaped summary can be sound, and the scope line is what decides it

A well-behaved instrument prints its scope --- which is the remedy this
section asks for --- but it prints it on a **different line** from its
summary, and the summary can be phrased so that it reads as the vacuous-scan
signature:

```
Linting: 439 files
Summary: 0 issues in 0 files
```

That is `markdownlint-cli2`.
`0 files` counts **files with issues**, not files scanned.
So the line that looks like "this examined nothing" is the line reporting
that nothing was wrong, and the evidence against that reading is sitting two
lines up.

The failure this produces is not a swallowed error but a needless
retraction: you report your own check as having verified nothing, withdraw a
true claim, and spend a round re-running an instrument that was fine.
That is the same cost the fragment warns about elsewhere --- a check nobody
trusts stops being run --- arriving from over-application rather than from
under-application.

So read for the scope line before concluding a zero is vacuous, and quote it
alongside the result rather than quoting the summary alone.
Where a tool prints no scope at all, the original rule stands unchanged: that
zero is not yet evidence.

### A background watcher reports failure as silence by default

The cases above are all checks you read the output of.
A watcher is one you deliberately stop reading, which is its whole purpose ---
so its output channel is a *notification*, and the absence of one is
indistinguishable from the thing still running.

That inverts the usual economics of this bug.
A silent `|| echo "none"` at least sits in front of you.
A watcher's silence is what you asked for: quiet means nothing to report,
which is exactly what a healthy long-running job looks like.
So the failure is not merely unnoticed, it is *reassuring*.

The shape is a poll loop that emits only on the happy path:

```sh
for i in $(seq 1 25); do
  pending=$(...)
  if [ "$pending" = 0 ]; then echo "settled: ..."; break; fi
  sleep 60
done                       # <- falls out silently when it never settles
```

Every iteration finds work still pending, the loop exhausts its range, and the
script exits 0 having printed nothing.
Nothing failed, so nothing is reported, and the watcher's silence gets read as
"not finished yet" indefinitely.

Two fixes, and take both.
Give the loop a **terminal else**, so exhausting the range says so out loud and
names what it was waiting for.
And emit on **every** state you would act on, not just the one you hope for ---
a failed check, a blocking verdict, a job that vanished.

Note the second is the same instruction the Monitor tool's own documentation
gives ("if this process crashed right now, would my filter emit anything?"),
which is worth saying because reading that guidance is evidently not sufficient
to follow it.

A second route to the same silence, with a different cause, is recorded in
[`memories/claude-code-bash-tool.md`](../../memories/claude-code-bash-tool.md): a pipe stage that
consumes the content a later stage was meant to read (`grep -q`, `-l`, or `-c`
upstream of something that greps stdout) starves the loop of anything to emit.
That one is about what reaches the filter and this one is about what the filter
is written to match, so the fixes differ --- but the symptom is identical, and
in both cases the discrepancy surfaced only by running the underlying query by
hand.

### The pattern itself is the other half, and it fails without erroring

Everything above is about a check that *cannot report* its own failure.
The sibling case is a check that runs perfectly, exits 0, and answers the
wrong question, because the pattern was looser or narrower than intended.
There is no error to swallow here and no exit status to inspect -- the
instrument works, and its verdict is simply false.

Two directions, both seen in one session:

The fix is not "be careful with regexes".
It is to **test the instrument against a known positive before trusting a
negative**.
A grep that should find something, run against a case you know contains it,
either matches or exposes the assumption that was wrong.
Where the thing being matched has structure -- a YAML key, a Markdown
heading -- anchor to that structure (`^[[:space:]]*(- )?uses:`) rather than
to a substring that happens to appear inside it, and search the source text
rather than a re-serialization of it, since dumping and reformatting can
move or wrap the very string being looked for.

State the scope with the result, too.
"No matches" and "no matches **under these three paths**" are different
claims, and the second is the honest one when the search was scoped.

Distinct from
[`grep-is-not-coverage`](../workflow/grep-is-not-coverage.md), and the pair is
worth keeping apart.
That fragment governs a **sound** command whose conclusion overreaches --- the
null result is a real fact about the pattern, and only the step to "the corpus
lacks this" is wrong.
Here the command itself is unsound, so the result is not a fact about anything.

**A third direction, and the one the remedy above passes: the pattern is right
about the data and admits the stream's own metadata, because that metadata is
written in the data's alphabet.**
Both directions above are a pattern matching the wrong *things*.
Here it matches the right things and one more, because the stream it reads is
not pure data.
A unified diff marks added content with `+` and names the file that content
came from with `+++ b/<path>`, so a filter for added lines cannot separate the
two by prefix:

```bash
git diff <base> <head> -- <path> | grep '^+' | sed 's/^+//'   # leaks the header
```

`sed` then strips one character rather than the whole marker, so the header
does not leave --- it is *disguised*, arriving in the output as `++ b/<path>`.
The deletion side does the same, leaving `-- a/<path>`.
Neither `--no-prefix` nor `-U0` helps: the first shortens the header to
`+++ <path>` and the second changes only the context, so both still open with
the marker character.

Note that this defeats the remedy this section prescribes.
Testing the instrument against a known positive **passes**, since the pattern
does match the content, correctly, and merely takes one line more.
Anchoring to structure does not help either, because here the header *is* the
structure.
No prefix pattern separates them, which is worth stating plainly because the
obvious repair looks like it does.
`grep -v '^+++'` drops the header, and it also drops any added line whose own
text starts with `++`, since git prepends its marker to produce `+++i;`.
Anchoring the trailing space, `grep -v '^+++ '`, narrows that and does not
close it: an added line reading `++ foo` arrives as `+++ foo` and matches too.

The exact separator is **position**, not shape.
In a single-file diff the header is the first `+`-matching line and nothing
else can be, so drop it by ordinal:

```bash
git diff <base> <head> -- <path> | grep '^+' | tail -n +2 | sed 's/^+//'
```

That is a general move rather than a trick for this case.
When a delimiter cannot be told from its data by content, tell it by where it
sits --- and if position is not fixed either, stop parsing the stream and ask
the tool for the data directly (`git show <rev>:<path>`).

**Mind the precondition, because it is easy to lose.**
"First `+`-matching line" holds per **file**, so a multi-file diff carries one
header per file and `tail -n +2` drops only the first.
Scope the diff to one path, or loop over `git diff --name-only` and scan each
file separately.

**The precondition does not travel with the command, so knowing it is not
enough.**
The remedy ships as a copyable one-liner and the precondition ships as the
paragraph beneath it, so what reaches the next diff is the pipeline alone.
Nothing at the point of use asks how many files are in scope: a multi-file diff
runs the same command, exits 0, and returns a plausible denominator that is
`files - 1` too high.

Re-reading the pipeline will not catch that, because the pipeline is correct.
Cross-check the count against a quantity computed by something else:

```bash
git diff --shortstat origin/main...HEAD    # insertions, header-free
```

A disagreement is exactly the leftover headers.
This is
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md)'s
"a harness needs a self-check against a quantity it did not compute" applied to
a hand-run scan rather than to a harness --- and the reason a scope figure you
publish owes a second **origin**, not merely a fresh derivation.

**What the pattern feeds decides how much this costs.**
A too-loose pattern in a **detector** surfaces as a phantom finding, which is
the first direction above: somebody investigates it and finds nothing.
The same looseness in an **extractor** turns the extra match into *content*,
and nothing investigates content.
So one flaw is self-reporting in the first role and silent in the second.

**The tighter guard over-corrects, and what it loses is invisible to the check
that would look for it.**
`grep '^+[^+]'` drops the header in a single pass, and
[`memories/git-stash.md`](../../memories/git-stash.md)'s supersession bullet uses it
correctly --- there each added line is grepped for in `main`, so a blank line is
noise.
Reuse it on prose and it silently drops every added **blank** line, collapsing
paragraph boundaries.

Carry that pair together, because a whitespace-normalizing word-level
comparison --- the content-preservation check
[`semantic-line-breaks`](../writing/semantic-line-breaks.md) prescribes for
exactly this kind of move --- cannot see either failure.
The leaked header is an **addition**, and a check phrased as "did anything go
missing" is one-sided.
The dropped blank line contributes no words, and the check normalizes
whitespace away before comparing.
So the two candidate guards fail in precisely the two directions that check is
blind in.

The class is wider than diffs.
Any delimiter carried **in band**, in the data's own alphabet, has this
property: a fence marker inside fenced content, a heredoc terminator the
heredoc's own text can contain, a comment character that also opens a
directive.
[`batch-merge-and-resolve`](../workflow/batch-merge-and-resolve.md) records the
mirror failure, where `grep -c '^<<<<<<<'` returns 0 on a real conflict because
`merge-tree` indents every line by the diff's own leading character.
There the collision hides a true positive; here it manufactures a false one.
Read that one before concluding a concept is absent; read this one before
trusting any grep as an instrument.

**A fourth direction, and the one that answers a question you never asked:
`grep -o` reports the MATCH, so it cannot describe the VALUE.**
The three directions above all concern which lines a pattern selects.
This one selects the right lines and then truncates what it shows you, because
`-o` prints the matched substring and stops at the first character outside the
pattern.
So a pattern written to *find* something gets reused to *characterize* it, and
it reports the shape of itself rather than the shape of the data.

The output is what makes it convincing.
It is not empty, it is not obviously wrong, and it is a real list of real
substrings drawn from real lines --- so nothing about reading it suggests that
each entry has been cut short.
Worse, a pattern with a quantifier reports a *distribution*: matching `[0-9]+`
against ten-character alphanumeric identifiers returns runs of one to ten
digits, which reads as genuine variation in the data and is entirely an artifact
of where each value's first letter happened to fall.
The alphanumeric form never appears at all, so the one observation that would
have corrected the description is the one `-o` structurally cannot produce.

The cost is that a rule written from that description covers only the values the
pattern's own alphabet reaches.

The fix is to quote the whole value rather than the matched fragment.
Match the delimiters --- `"[^"]*"` for a quoted literal, the full field for a
delimited one --- and mask the contents before printing, so the shape is
observed without the value being reproduced:

```bash
git grep -Ehoi 'field *= *"[^"]*"' -- 'path/**' |
  sed -E 's/.*"([^"]*)"/\1/' |
  sed -E 's/[A-Za-z]/@/g; s/[0-9]/#/g' | sort | uniq -c
```

Mask with characters **outside** both classes you are collapsing.
Rewriting digits to `D` and then letters to `@` converts the `D`s too, so every
value reports as pure letters --- a masking instrument that erases the very
distinction it was built to show, which is this section's own subject one step
further in.

### The third one arrives in the repair, and only on the empty input

The two cases above are checks written wrong the first time.
This is the one written wrong the second time, inside the fix for the first,
which is the version that ships.

The standard repair for a check that read the wrong thing is to split its one
question across two commands: record a baseline, do the work, read again, and
compare the two.
That is sound while both reads encode their answers the same way.
It stops being sound when one read supplies a chosen sentinel and the other
supplies a default, because the two then agree on every input carrying data
and differ on the input carrying none.
Emptiness is usually the case such a check exists to catch, so it reports
success on the one input it was built for.

Two things keep this out of view.
A repair carries credibility the original had just lost, since it is visibly a
response to a real finding, so it reads as the hardened version rather than as
new and untested code.
And a check exercised against real data never meets the empty case at all, so
re-running it on more real data cannot surface the gap.

The control is therefore a question of **which input**, not of which stage.
[`algorithmatize-checks`](../workflow/algorithmatize-checks.md) already
requires a negative control to enter at the instrument's real input.
For a comparison check whose inputs can be empty, that control is an input
holding nothing, and it costs one run.

That qualifier is doing real work, so decide it rather than assuming it.
One question settles it: can any input this check will actually meet make
either side's read return nothing?
A PR that has never been reviewed is such an input, so the check below owes
the control.
A comparison over two fields a schema guarantees to be present is not, and
demanding an empty run there asks for a case nobody can construct.
Answer the question explicitly, because "absence cannot happen here" is itself
a claim about the input domain, and it is the claim that excuses the control.

### A fallback chain flattens which alternative won

A `||` chain advances **only** on failure, so a later branch running is proof
an earlier one failed.
Making that failure invisible takes two things at once: the loser's error is
suppressed, and the winner's output does not name itself.

```bash
ls "$A" 2>/dev/null || ls "$B" 2>/dev/null || { echo "searching..."; find ...; }
```

The first is this fragment's own opening principle rather than anything new ---
no silent failures, the same discarded stderr the fan-out section above marks
`>/dev/null 2>&1   # every failure discarded` --- and dropping that one token
makes the loser announce itself by name.
Be exact about which half is lost, though, because the "In code" bullets ban a
different mechanism: `|| true` and a bare `except:` swallow the **failure**,
while `2>/dev/null` suppresses only the **message** and leaves the exit status
intact, which is precisely what `||` then reads.
The second is the increment, and it is a property of the commands rather than
of `||`: `ls DIR/` prints the directory's **contents**, so its stdout never
names the directory it read.
`ls -d DIR/` prints the path, and `command -v` prints the resolved binary, so a
chain over those forms identifies its own winner and leaves only the
suppression to fix.

What makes the misreading survive a re-read is that the output is genuine
evidence.
Two files really were listed; nothing in the transcript says they were listed
from the path you had in mind, so looking again confirms the reading you
already had rather than exposing it.

Drop the suppression first.
Where the resolved value is what you actually want, take it from a variable and
fail loudly when nothing matched, per the canonical form at
[`use-mcp-servers`](../workflow/use-mcp-servers.md):

```bash
for p in "$A" "$B"; do
  [ -e "$p" ] && { GODOT="$p"; break; }
done
if [ -z "${GODOT:-}" ]; then
  echo "no Godot binary at $A or $B" >&2      # loud, and it names both candidates
  exit 1
fi
printf 'resolved: %s\n' "$GODOT"
```

A `||` chain is also one of the errexit-suppression contexts in
[`errexit-is-not-uniform`](../coding/errexit-is-not-uniform.md), so one chain
can be silent in two independent ways at once.
That fragment governs the exit status such a chain suppresses; this one governs
an output that does not name its source.

### A read-only question does not license a state-mutating answer

Every subsection above asks whether a hand-run check's **answer** can be
trusted.
This one asks what asking it **cost**, which is a property the answer never
reports: the check can return the right result and still have destroyed the
state you were checking against.

The shape is a diagnostic whose question is plainly read-only --- "does this
also fail on `main`?", "what did this file look like before?" --- answered by a
command that puts the working tree into the state being asked about.
Chained into one call it reads as a single act of looking:

```sh
# looks like one lookup; is a lookup plus two mutations
<run the failing check>; git stash -q; git checkout -q origin/main -- hooks/
```

Nothing in that line is wrong as a command.
`git stash` and `git checkout <ref> -- <path>` both do exactly what they say,
which is why the composition passes a read-through: the scrutiny lands on
whether each piece is correct rather than on whether a diagnostic should be
doing this at all.
The result is that uncommitted work is stashed and a whole directory in the
working tree **and index** is replaced by another ref's version, discarding the
branch's own committed changes from the tree, in service of a question that
only ever needed to read.

Materialize the other ref somewhere else instead.
Extraction to a scratch directory touches neither the tree nor the index:

```sh
scratch="$(mktemp -d)"
git archive <ref> <path> | tar -x -C "$scratch"   # nothing in the tree moves
```

A throwaway `git worktree add --detach <ref>` does the same for a whole tree,
and both leave `git status` unchanged --- which is the property to check after
running a diagnostic, not before.

The generalizable test is a sentence, not a command list: **say what the
question needs to read, and confirm the answer writes nothing outside a scratch
path.** A diagnostic that fails that test is not a diagnostic, whatever it
returns.

## In a guard you ship: partial is worse than absent

Moved to [`fail-fast-guards.rationale.md`](fail-fast-guards.rationale.md#in-a-guard-you-ship-partial-is-worse-than-absent) (ai-config#6821).

## A guard's discharge fires on positive success, not the absence of failure

Moved to [`fail-fast-guards.rationale.md`](fail-fast-guards.rationale.md#a-guards-discharge-fires-on-positive-success-not-the-absence-of-failure) (ai-config#6821).

## An empty substitution changes what the command operates on

Moved to [`fail-fast-guards.rationale.md`](fail-fast-guards.rationale.md#an-empty-substitution-changes-what-the-command-operates-on) (ai-config#6821).
