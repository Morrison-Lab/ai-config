Write regular expressions that a person can read ([how](#write-a-regex-that-a-person-can-read)),
and whose repeated groups and quantifiers cannot backtrack catastrophically
on non-matching or pathological inputs.

## Self-ambiguous alternatives under repetition

A regular expression engine exploring a repeated group `(A|B)*` or quantifier
attempts every combination of alternatives when an input fails to match
downstream.
Even when every alternative branch consumes at least one character,
an alternative that can match the same token in multiple chunk sizes
is **self-ambiguous** and partitions input exponentially.

For example, `={3,}` under an outer `*` quantifier
can partition a run of `=` characters into chunks of size 3 or greater
in exponentially many distinct ways.
When matching a trailing tolerance group followed by non-matching text,
the engine evaluates all partitions before rejecting the input:

```python
# Backtracks exponentially on non-matching text following repeated '=':
pattern = re.compile(
    r"Reviewed-Commit:\s*[a-f0-9A-F]+(?:\s*(?:[A-Za-z]+|={3,}|\s*))*\Z"
)
```

Measured on an increasing prefix of a `"=" * 60` banner followed by non-matching text:
- 36 characters: 0.50s
- 42 characters: 4.01s
- 45 characters: 14.18s

Removing an empty `\s*` alternative is necessary but not sufficient:
`={3,}` alone under an outer `*` still partitions runs of `=` exponentially.

## Overlapping alternation branches

Alternation branches under a quantifier must remain disjoint on their matchable
character classes and prefixes.
If branch A and branch B can consume the same leading character
(such as `\([^()\n]{0,120}\)` and `[^,:;.!?]`, both of which consume `(`),
a failing input like `"(1) " * 24` triggers exponential backtracking.

A brief or review comment that proposes a regex is a claim about its cost, so time it first.
The pattern proposed in a brief for [ai-config#5782](https://github.com/Morrison-Lab/ai-config/pull/5782) (2026-11-18) was
`\bgh(?:\s+(?:-R|--repo|--hostname)(?:\s+|=)\S+|\s+--?\w[\w-]*)*\s+issue\s+(?:create|edit)\b`.
Its two alternatives under the `*` both start with `\s+` and both match `-R`, so they overlap.
The reviewer measured 3.6 s on `"gh " + "-R " * 34 + "x"`, about 1.6x per added token, against a 10 s hook timeout.
The shipped hook uses alternatives that do not overlap.

- **Do:** time a regex on a repeated-token non-matching input before proposing it in a brief or review, with `scripts/check_regex_patterns.py` or a short timing loop.
- **Don't:** propose a pattern with overlapping alternatives under `(...)*` on the strength of its matching cases alone.

A flagged pattern that you measured to be safe takes a `# regex-safe[<digest>]: worst case ..., timeout ...` comment.
The digest ties the measurement to the pattern's text, so an edited pattern is reported until it is measured again ([ai-config#4194](https://github.com/Morrison-Lab/ai-config/issues/4194)).

- **Do:** time the edited pattern on its new worst input, update the reason, and only then write the digest that the check prints.
- **Don't:** paste the new digest beside the old measurement.

## Backtracking through an optional group can defeat a following negative lookahead

Catastrophic backtracking wastes time; this failure wastes correctness while
running instantly, so nothing about a slow run flags it.
A negative lookahead placed immediately after an optional group is
positioned to reject the specific token that follows the group when it is
present --- but a regex engine tries the group's "present" branch first and
only falls back to its "absent" branch if the rest of the pattern then
fails.
So a lookahead written to suppress one phrase can still match, provided some
*other* token after the optional group makes the whole match succeed with
the group absorbed as absent.

```python
r"no (?:\w+ ){0,3}(?:can|will|could) (?:ever )?(?!be\b)\w+"
```

`(?!be\b)` was added to stop this pattern matching "will be needed" and
"will be required" --- ordinary, non-absolute prose.
It stops the literal case, "no X will be ...", because there the group is
empty and the lookahead sits directly before `be`.
It does not stop "no X will *ever* be ...": the engine first tries `(?:ever
)?` present, lands on `be`, and the lookahead --- which only inspects the
text immediately to its right --- has nothing to say about the `ever` that
already matched behind it.
The suppression and the phrase it was written for are separated by exactly
the group the fix never accounted for.

(Measured 2026-09-17 on `ai-config#3737`,
`hooks/warn-unmeasured-capability-claim.py`'s `RX_ABSOLUTE`.
Reproduced directly against the shipped pattern: `"No hooks can be read"` ---
a genuine absolute-capability claim, the true positive this hook exists to
catch --- does not match, because there the lookahead does sit directly
before `be`.
`"No changes will ever be needed"` --- ordinary prose, the exact false
positive `(?!be\b)` was added to suppress --- does match, at `"No changes
will ever"`, because the optional `ever` gave the engine a way in that skips
past the lookahead's blind spot entirely.)

- **Do:** test a negative lookahead placed after an optional group against
  the phrase with the optional part **both present and absent**; a fix
  verified only on the absent case has not exercised the group at all.
- **Do:** move the exclusion to look past the optional group too --- a
  lookahead of `(?!(?:ever )?be\b)` covers both branches the group can take
  --- when the group's content should not change what gets excluded.
- **Don't:** trust that a lookahead "right before" the token it excludes
  covers every path to that token; an optional group upstream is a second
  path the lookahead never sees.
- **Don't:** treat the false positive the lookahead was written for as
  fixed once one phrasing of it stops matching; vary the optional pieces of
  the match and re-test.

## Quadratic cost can come from restart positions, not from backtracking

Every section above describes a pattern that is slow **on one match
attempt**, so every remedy below targets the attempt: make the quantifiers
disjoint, flatten the nesting, scan line by line.
A `finditer` sweep has a second cost axis those remedies never touch.
`finditer` restarts the engine at each position where the pattern can begin,
and when the tail of the pattern can run to the end of the string, each
restart scans the whole remainder.
The total is then quadratic in the number of **start positions**, with no
backtracking anywhere.

The tell is that rewriting the quantifier changes nothing, which reads as
"I have not found the pathological construct yet" and is really "the cost is
not in the construct".
Confirm it by holding the input length fixed and varying the number of
positions the pattern can start at.
If time tracks the starts rather than the length, no rewrite of the pattern
will help.

Measured 2026-09-24 against a heredoc matcher whose opener is `<<` and whose
body runs to a terminator that an unterminated heredoc never supplies:

```text
openers   chars   seconds
    200    1614     0.020
    400    3214     0.080
    800    6414     0.314
   1600   12814     1.207
   3200   25614     4.787
```

Doubling the openers quadruples the time.
The same matcher over ONE terminated heredoc is untroubled by length:
240024 characters take 0.003s --- ten times the input of the 3200-opener case
and a sixteen-hundredth of the time.

Rewriting the body quantifier as a negated character class, in place of a
DOTALL `.`, is equivalent to the engine and changed nothing.

**The cost is the number of start positions multiplied by the work each start
does, and both factors need bounding.**
An earlier revision of this section stated the first factor alone and wrote
"length is not the variable", on the strength of a measurement that had held
openers-per-line fixed at one and never varied the other factor.
That is false for the very matcher it cites.
The pattern opens with a capturing `([^\n]*)` that may match empty, so the
engine also restarts at every character of every line and each restart walks
that line to its end, which makes the second factor the sum of the SQUARES of
the line lengths.
At an identical 25600 bytes, one long line took 1.65s and the same bytes
broken into 80-character lines took 0.007s, with no opener in either.
So a short input with many starts is one expensive case and a long LINE with
no start at all is another.

**Bound both, and bound them over the region the matcher will actually
scan.**
The shipped guard refuses past 32 heredoc openers, past a restart-cost budget,
and past a third term covered below, counting none of the three over heredoc
BODIES, which the matcher never rescans.
Skipping bodies is what makes the cost bound safe for the case a plain length
cap would have broken: a single heredoc carrying a 60KB body still matches, in
0.0008s, because its body scores nothing.
A 20000-opener command is refused in 0.036s, essentially all of it the split
into lines.

**A third factor hides between the first two, and bounding them is what
exposes it.**
Both bounds above are proxies: a count of start positions, and a restart cost
summed per line.
Neither can see a construct whose single match attempt scans to the END of the
input instead of to the end of its own line.
In the shipped guard that construct is an UNTERMINATED heredoc opener, where
the matcher walks from the opener to the end of the string looking for a
terminator that never arrives.
At 3.6 MB of four-character lines, 0 untied openers took 0.33s and 31 took
33.84s -- against a registered 10-second timeout -- while the restart cost
moved by 3000 and the opener count stayed well inside its bound.
Neither instrument registered the input that nearly stopped the hook.

Charging that third term correctly took a second measurement, and the first
one was wrong in the way this section opens with.
It held the untied opener's line at four characters and so read the cost as
untied openers times total length.
The pattern opens with a `([^\n]*)` that may match empty, so the restarts are
positions on the LINE rather than occurrences of the opener.
Varying the line length instead, at 200000 trailing lines, lines of
400/800/1600/2400 characters took 5.60s/11.26s/22.78s/34.40s -- all four
carrying a single opener, and all four admitted.
The charge is the untied LINE's length, once per line, times the total length,
so two untied openers sharing a line cost what one does.
A terminated heredoc scores nothing under this term, which is what keeps the
64 KB body case above admitted.

Say which way the refusal falls, because that is a separate decision from the
bound.
This one is an EXEMPTION -- past the bound the body is unreadable and the hook
stays silent -- which is right for a warn-only guard and wrong for a guard
whose silence is an approval.

- **Do:** vary each factor with the other held fixed, before concluding a
  pattern backtracks.
- **Do:** bound the start count AND the span each start scans.
- **Do:** compute either bound over the region the matcher rescans, so the
  input's own inert bulk does not vote.
- **Do:** ask whether any construct in the pattern can scan past the region a
  bound is computed over -- an unterminated opener, an unclosed delimiter, a
  lookahead with no floor -- and charge it its own term.
- **Don't:** read "rewriting the quantifier changed nothing" as evidence you
  have not found the construct --- it is evidence the cost is elsewhere.
- **Don't:** treat a length cap as a proxy for the start count, or the start
  count as a proxy for length; they are independent, and a measurement that
  varied only one of them cannot say the other is inert.
- **Don't:** read two bounded factors as a bounded cost -- each bound is a
  proxy, and the axis that actually times out can sit in the gap between them.

## The same quadratic has a caller-side twin that no regex review can see

Everything above is a property of a pattern, so every tell above is
something you can find by reading one.
The commonest shape of this defect is not in a pattern at all.
It is a loop that calls a per-item helper, where the helper rescans the
prefix from index 0 to answer a question about its item.
Each call is linear, every regex in it is linear, and the loop is
quadratic.

Reading the helper finds nothing, because the helper is correct.
Reading the loop finds nothing, because the loop is one line.
The cost lives in the composition, and the composition is the one thing
neither reading covers.

The tell is a helper whose first statement resets an accumulator to the
start of the input.
`for m in RX.finditer(text, 0, item.start())` inside a function called once
per item is the canonical spelling, and it looks like careful scoping
rather than like a scan.
The remedy is the one the section above already describes on its other
axis: compute the boundaries once, and have each item ask by bisection
which one precedes it.

Two things make it survive review.
It is invisible to a cost test whose input has many items but only ONE
call into the helper, and equally invisible to one with many calls over a
short input, so a suite can carry a cost ceiling that the defect passes.
And a second fix landing in the same change can hide it: a caller that
stops at the first item never runs the loop to completion, so the
quadratic is unreachable by that route even with the helper unchanged.
Both halves then look pinned by one test and neither is.

- **Do:** ask of every per-item helper whether it starts from index 0.
- **Do:** build the cost test so the loop runs to COMPLETION, and check
  how many times the helper was entered rather than how long the input is.
- **Do:** mutate each fix separately when two land together -- a survivor
  there means one test was covering both.
- **Don't:** read "every regex here is linear" as "this loop is linear".

(Measured on Morrison-Lab/ai-config PR
[#3928](https://github.com/Morrison-Lab/ai-config/pull/3928), which added the
section above and shipped this defect in the same diff.
`hooks/no-stale-pr-status.py` resolved each assertion's sentence start by
rescanning from index 0, so an ordinary multi-PR status recap cost 3.97s at
70 KB and 9.31s at 105 KB against a registered 10-second timeout, in a
blocking hook that fails open -- a timeout there is a silent approval.
Computing the starts once and bisecting took the same recap to 0.04s and
526 KB to 0.23s.
Having the rule in the diff was not enough: it was written about patterns,
and the defect was in a loop.)

## A lazy span regex is quadratic when openers are many and closers are absent

A non-nested lazy span such as `<!--.*?-->` under DOTALL has no nested quantifier, so it reads as linear.
The regex is not linear: every opener scans to the end of the body looking for a closer, fails, and the engine restarts at the next opener.
With N stray openers and no closer the total is O(N^2), the same start-position axis as "Quadratic cost can come from restart positions, not from backtracking".

Measured 2026-09-30 on [ai-config#4172](https://github.com/Morrison-Lab/ai-config/pull/4172), the PR that adds `_blank_html_comments` to `scripts/check-pr-fully-clean.py`:
20,000 stray `<!--` took 18 s on the PR author's machine, and doubling the openers quadruples the time.
(A re-run on another machine took 3.6 s, so trust the scaling rather than the absolute figure.)
A linear scan over the same input took about 1 ms.
That scan calls `str.find("-->", pos)` and caches the result, re-searching only once the scan position passes the cached closer, because closer positions only move forward.

- **Do:** measure worst-case time on a many-openers, no-closer input before shipping a span regex.
- **Do:** use a `find`-based scan with a forward-only cached closer when openers can be numerous.
- **Don't:** assume a non-nested lazy regex is linear because it has no nested quantifier.

## Remedies

1. **Replace nested quantifiers with linear scans.**
   When scanning for a structured marker or header preceded by delimiters,
   use line-by-line scans or string operations rather than nested regex
   quantifiers.
   A linear line scan cannot backtrack across line boundaries and runs in
   sub-millisecond time even on thousands of characters.
2. **Enforce first-character disjointness on alternations.**
   Ensure that branches under a shared quantifier cannot match the same starting
   characters or prefixes.
3. **Time pathological non-matching inputs.**
   Test regular expressions against repeated runs of delimiter characters
   followed by non-matching text (e.g. 60+ repeated characters) to confirm linear
   performance.

- **Do:** replace nested or repeated quantifiers with linear line scans
  or string operations.
- **Do:** ensure alternation branches under a quantifier have disjoint character
  classes.
- **Do:** test regular expressions with pathological non-matching inputs
  and measure execution time.
- **Don't:** assume non-empty token consumption prevents catastrophic
  backtracking --- self-ambiguous quantifiers partition inputs exponentially.
- **Don't:** rely on regex timeout defaults when parsing untrusted or multiline
  input.

(Measured on Morrison-Lab/ai-config PR [#2736](https://github.com/Morrison-Lab/ai-config/pull/2736):
`scripts/pre-push-review.py`'s fingerprint matcher backtracked on its own 60-character
banner separator.
Replacing the nested quantifier with a linear line scan reduced execution time
from 14.18s at 45 characters to 0.36ms at 4000 characters.)

## A regex that classifies prose needs its sentence ends, word edges and word lists tested

These are correctness faults rather than slow patterns.
Each cost a review round on the contrast check of [ai-config#5409](https://github.com/Morrison-Lab/ai-config/pull/5409) (2026-11-11).

- **Do:** when `[.!?]` and a space ends a sentence, exempt "e.g.", "i.e.", "vs.", "cf.", "Fig." and single letters in the first version of the pattern, and test each one.
- **Do:** give every alternate in the pattern at least one test.
  A loop such as `tuple(f"None, {w} ..." for w in WORDS)` covers many in one line.
- **Do:** when one list holds words inside a sentence and another holds words that open one, check that each word able to do both is in both lists.
- **Do:** when `_but_` (emphasis) must match and `handle_except_x` (an identifier) must not, start the word with `(?<![^\W_])(?<![^\W_]_)` and end it with `(?![^\W_])(?!_[^\W_])`.
- **Don't:** use `\b` for that edge.
  It counts `_` as a letter, so it misses `_but_`.

## Write a regex that a person can read

Every regex must be readable by a person ([ai-config#1755](https://github.com/Morrison-Lab/ai-config/issues/1755)).
This holds for a pattern you add or edit; it asks for no sweep of old ones.

- **No regex, when a plain call does it:** `str.startswith()` or `in` in Python, `startsWith()` or `fixed = TRUE` in R.
- **Python:** compile a pattern that has more than one part with `re.VERBOSE`, put one part on each line, and end the line with a comment that says what the part matches.
  Escape a literal space or `#` in that mode, since it ignores both.
  Keep the pattern one literal string: `scripts/check_regex_patterns.py` reads only literals, so a pattern joined from pieces skips the backtracking check.
- **R:** build the pattern with [`rex::rex()`](https://rex.r-lib.org/) where the package already uses `rex` or can take the dependency, set up as [psc's `rex` section](https://morrison-lab.github.io/psc/chapters/coding-practices.html#sec-rex) says.
  Elsewhere, `paste0()` named pieces.
  A `rex` pattern can need `perl = TRUE` ([`r-quarto`](../../memories/r-quarto.md#rex--base-regex-engines-in-r)).
- **Shell and other places with no such mode:** put a comment above the pattern with one string that it matches and one that it does not.

```python
REPO_REF = re.compile(r"""
    (?P<repo> [\w.-]+ )     # repository name
    \#                      # a literal hash
    (?P<number> \d+ )       # issue or pull request number
""", re.VERBOSE)
```

- **Do:** split a pattern into commented parts before it needs a second reading.
- **Don't:** ship a one-line pattern with several groups and lookarounds, and explain it in the pull request instead of beside the code.
