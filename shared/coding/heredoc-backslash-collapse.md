# Tool transport collapses doubled backslashes

Moved out of the auto-loaded `CLAUDE.md` (ai-config#3568), which keeps a short summary of the rule and links here for the pattern/anti-pattern pairs, the mechanics, the reproducers, the platform measurements and the recurrence records (summary trimmed in ai-config#4685).
The move changed three things and nothing else: two relative links were repointed for the new depth, every paragraph was reflowed by `scripts/semantic-line-breaks.py`, and the opening sentence's "above" was resolved to the section it used to sit below.

The sibling of the backtick hazard that `CLAUDE.md`'s "PowerShell CLI Command Safety" section covers, and the same class: content silently transformed between what you type and what the interpreter receives.

## Default: carry content with the Write tool, not a heredoc

When a command needs file content --- a commit message, a PR or comment body, a patch script, a test fixture --- write it with the Write tool (or Edit, for a change to an existing file) to a uniquely named scratchpad file, then point the command at that file: `git commit -F`, `gh ... --body-file`, `python3 script.py`.
The Write tool passes bytes through unchanged, and it succeeds or fails on its own.

A heredoc fails in two ways the Write tool cannot:

- **The body is transformed.**
  Doubled backslashes collapse in transit.
- **The body is silently never written.**
  When a hook denies the Bash call carrying the heredoc, no segment of that call runs, so the file keeps whatever an earlier step left there.
  A later `-F` then ships that stale content (see [`claude-code-hooks.md`](../../memories/claude-code-hooks.md)'s whole-call deny section).

Both happened in one session on 2026-09-28: a regex patch to a hook aborted on a collapsed backslash, and a commit landed with an unrelated earlier script's text as its message.
The same edit made through Edit, and the same message through Write, went through first time.

A heredoc stays fine for a short, plain-ASCII body with no backslashes and no backticks, such as a one-line status note.

- **Do:** use Write or Edit for any content carrying a backslash, a backtick, code, or more than a few lines, and hand the command a file path.
- **Do:** give the scratch file a unique, task-specific name, so a denied or skipped write can never hand a later command a stale file.
- **Do:** post from the file in the step after its Write returns, not in the same step.
  A Write to an existing file that has not been read since the last compaction is refused ("File has not been read yet"), and a post sent beside it publishes the file's earlier text (ai-config#7208, twice on 2026-12-23).
  `hooks/no-stale-body-file-post.py` denies a post whose body file holds exactly the text the last post from it sent,
  or that the last Write or Edit sent to it has not changed.
- **Don't:** embed a patch script, regex, commit message or PR body in a heredoc.
- **Don't:** treat building backslashes with `chr(92)` or a placeholder token as the default route.
  That workaround is for the rare case where a heredoc is genuinely unavoidable.

(2026-09-28: the user asked whether heredocs should be avoided, since they kept mangling content, and handed the call over with `daytb`.
Both sides of the pair are inferred from that session's two failures.
Tracked as [ai-config#4083](https://github.com/Morrison-Lab/ai-config/issues/4083).)

## The interpreter case is blocked, not warned about

A warning did not change behaviour.
Measured 2026-10-05 in a Morrison-Lab/psw session: about 15 `python - <<'EOF'` heredocs despite this rule and the warning below, one of which silently turned `\\frac` in a LaTeX formula into a form feed plus `rac`.
It was caught only by reading the written file back.

[`hooks/no-interpreter-heredoc.py`](../../hooks/no-interpreter-heredoc.py) therefore **denies** a command in which a heredoc body is the script an interpreter (for example `python`, `python3`, `py`, `node`, `Rscript`, `perl`, `ruby`, `bash`/`sh`;
also `R`, `php`, `pwsh`, `zsh`, `dash`, `ksh`, `pypy`) reads from stdin and the body contains a backslash or a backtick.
The denial names the remedy: write the script with the Write tool to a scratchpad file and run it by path.
A heredoc fed to anything else (`cat <<EOF > file`, `git commit -F -`) is not blocked and keeps the warn-only behaviour of `warn-heredoc-doubled-backslash.py`.

The refusal is always satisfiable, because the Write-then-run route is always available and costs one call.
That is why this case can deny where the general case cannot: the general hook cannot tell a mistaken doubled backslash from one a regex needs, but an interpreter script has a strictly better route.

Escape hatch, for a case the guard did not foresee, with the reason stated: prefix the command with `ALLOW_INTERPRETER_HEREDOC=1` (a real leading env assignment, so a command that merely mentions the string does not disarm it), or set it in the hook's environment.

Known gaps, accepted: a heredoc written to a `.py` file and run later in the same command is not seen (only the doubled-backslash warning covers it), and an interpreter option with a value other than `-W`, `-X`, `-Q` and `--check-hash-based-pycs` reads as a script path.
The opener regex is quote-blind, so a `<<` inside a quoted string on an interpreter line can cause a false deny, which costs one retry with the override.
See the hook docstring for the full list.

- **Do:** write an interpreter script with the Write tool and run it by path.
- **Don't:** reach for the override to get a heredoc past the denial.
  It is for a case the guard did not foresee.

(Tracked as [ai-config#4298](https://github.com/Morrison-Lab/ai-config/issues/4298).)

## The collapse, measured

Inside a Bash-tool heredoc with a **quoted** delimiter (`<<'PY'`), which should be entirely literal, a doubled backslash `\\` arrives as a single `\`.
A single `\` survives intact.
So one level of unescaping is applied somewhere in transport.

**Scope it before relying on it: this is a property of the environment, not of heredocs.**
Measured 2026-08-22 on Windows 11 / MINGW64 through the Claude Code Bash tool.
A reviewer running the same cases in a GitHub Actions Linux runner could **not** reproduce any of it, and was right not to --- so a claim stated unconditionally here is false there, which is how a true observation becomes a wrong rule.
Test your own environment before trusting either answer.

The reproducer is one command and needs no interpreter, which is what rules out Python's own string parsing as the cause:

```
cat <<'EOF' > out.txt
a\\nb
c\nd
EOF
```

Both lines land in `out.txt` carrying **one** backslash: the doubled form collapsed, the single form survived.
Nothing but the transport touched it.

It fails silently and plausibly.
A patch script's `assert target in s` fails, which reads as a slightly-wrong anchor string --- so the natural response is to re-dump the region and retype the anchor, which fails identically.
The tell only appears on printing `repr()` of the constructed string.

The worse case is not a failed assert.
A heredoc that *writes* `\\d` into a regex emits `\d` --- a corrupted matcher with no syntax error and a green suite.
Anything writing regexes, escape sequences, or Windows paths through a heredoc is exposed, including a `jq` filter: `test("\\*\\*Claude finished")` reaches `jq` as `test("\*\*...")` and dies with `Invalid escape`.

Build the character rather than typing it:

```
B = chr(92)
def bs(t): return t.replace("@@", B)

# A NON-RAW literal is where this bites. Expressing one backslash inside one
# requires typing two, and that doubled form is exactly what collapses -- so
# the placeholder is doing real work here.
target = bs('print("done@@n")')
# -> the 15 characters  print("done\n")  ... with a real backslash,
#    which is what the file being patched actually contains.
```

The same collapse is already described twice.
[`algorithmatize-checks.rationale.md`](../workflow/algorithmatize-checks.rationale.md) records it for **this same transport** --- a shell heredoc feeding Python --- where `\\b` arrives as `\b` and becomes a **backspace**, worked through as a mutation that silently corrupts a guard's own regex.
[`address-every-comment.rationale.md`](../workflow/address-every-comment.rationale.md) records a genuinely different one, backslash quoting collapsing across nested shell layers.
What is new here is the trigger context --- a Bash-tool heredoc whose delimiter is quoted, so it should be literal --- and the placeholder remedy.
Cross-linked because a dupe-check keyed on this file's vocabulary would otherwise miss both.

A **raw** string needs none of this: `r"^\d+$"` is single backslashes throughout, and those survive.
The machinery is for the doubled form --- a non-raw literal, or any target that must itself contain a backslash escape.

- **Do:** route every literal backslash through `chr(92)` (or a placeholder token) when heredoc content must survive verbatim.
- **Do:** print `repr()` of a constructed string when a match inexplicably fails, rather than retyping the anchor.
- **Don't:** assume a quoted heredoc delimiter guarantees literal content --- on this platform, measured 2026-08-22, it does not.
- **Don't:** carry the claim to another platform without re-measuring;
  it did not reproduce in a Linux CI runner.
  It also did not reproduce in a Linux remote Claude Code container on 2026-09-01: the same reproducer left both backslashes of `a\\nb` intact under `repr()`.
- **Do:** write a `jq` filter without a backslash (`[*]` for a literal star), since the collapse reaches quoted arguments too
  ([ai-config#3835](https://github.com/Morrison-Lab/ai-config/issues/3835)).
  `hooks/warn-heredoc-doubled-backslash.py` notes one that has a doubled backslash.
- **Don't:** trust a green suite after writing a regex through a heredoc;
  read the emitted line back.

**Knowing this rule does not stop you tripping it, so add a check rather than trusting recall.**
Measured 2026-09-01: this file was loaded and had just been read when a heredoc'd Python edit wrote `'\\n\\n'` into a file, which arrived as the literal text `\n` and corrupted the script it was patching.
`ast.parse` caught it immediately, and the fix was the `chr(92)` placeholder this entry prescribes.
So the remedy works;
what fails is noticing that the moment has arrived, because nothing about typing an escape sequence announces itself as the trigger.
Run a parse or round-trip check after any heredoc'd edit that writes escape sequences.

- **Do:** parse-check (or read back) a file a heredoc just wrote with escapes in it.
- **Don't:** treat having read this file as the check --- it was, and the collapse happened anyway.

(Measured 2026-08-22; tracked as [ai-config#1923](https://github.com/Morrison-Lab/ai-config/issues/1923).
Cost three identical failed patch attempts before the cause was visible, then recurred immediately in a `jq` filter reading a PR review body.)

**2026-09-08 recurrence, twice in one session --- believed pattern and displacing fact, stated as their own pair.**
Believed pattern: typing `"\\n"` inside a heredoc body reaches the interpreter as the two-character escape sequence it was typed as.
Displacing fact: on this transport it reaches the interpreter as `"\n"`, a real newline landing inside what was meant to be a literal string.
First instance: a `printf "...\n"` line, composed inside a heredoc that assembled a markdown snippet, had its `\n` collapse to a literal newline in the emitted snippet.
Second instance: a Python-heredoc edit writing `"\\n"` escapes into a test fixture produced literal newlines instead, yielding a `SyntaxError` that was pushed to a PR before being caught.

- **Do:** build the character with `chr(92)` (or a placeholder token) before it enters a heredoc body, and print `repr()` of the constructed string before writing it.
- **Don't:** type a doubled backslash directly inside any heredoc body, quoted delimiter or not.

`hooks/warn-heredoc-doubled-backslash.py` is the mechanism this recurrence produced: a warn-only `PreToolUse` guard on the `Bash` tool matcher that scans a command's heredoc bodies for a doubled backslash and names the offending line, so the rule fires at composition time instead of relying on having read this file. (Tracked as [ai-config#3362](https://github.com/Morrison-Lab/ai-config/issues/3362).)

**The rule has an inverse, and knowing the rule is what produces it.**
Everything above argues one direction:
a doubled `\\` typed into a heredoc body can arrive as a single `\`.
Every **Don't** here is about under-escaping.
So the natural compensation, for a reader who has absorbed all of it, is to
double the escapes on purpose --- which is wrong on every transport that does
not collapse, and this file has already measured one of those.

Measured 2026-09-15, in a Linux remote Claude Code container, the exact
environment the 2026-09-01 bullet above records as **not** collapsing.
A Python converter's table pass was written through a heredoc with its escapes
pre-doubled: `r"\\\\"` reached the file where `r"\\"` was meant, and
`r"\\hline"` where `r"\hline"` was meant.
Nothing collapsed, so nothing corrected them.

**The doubled form is not a safer version of the prescribed remedy.**
Building the character with `chr(92)` is transport-agnostic and correct either
way; doubling is a different move, wrong on exactly the transports where the
documented hazard is absent.
That asymmetry is why the compensation instinct has to be named rather than
left to follow from the remedy.
Building the character does not imply doubling it,
and the argument above is what makes doubling feel implied.

**The failure mode is quieter than the collapse case, because the corrupted
literals were anchors rather than output.**
`str.count()` and `str.partition()` over a four-backslash literal simply match
nothing.
The function returned its input unchanged, the converter exited 0, and its own
summary line reported `0 table(s) unruled` --- which reads as "no tables needed
it", not as "the pass never fired".
A corrupted regex at least tends to throw or to mismatch visibly;
a corrupted anchor reports an honest zero.

**Reading `grep` output is not the check, and it is the one that feels like
one.**
The literals here were "verified" by grepping the written file and reading the
result.
Backslash counts in unhighlighted terminal output are close to unreadable, so
the grep ran, returned the wrong-but-plausible line, and was misread --- which
is indistinguishable from a grep that confirmed the literal.
`repr()` is already prescribed above for a failing match;
it is equally the check for a literal you believe is correct.

- **Do:** build every literal backslash with `chr(92)` or a placeholder,
  whatever the transport is known to do.
- **Do:** print `repr()` of the emitted literal, rather than grepping for it.
- **Do:** distrust a pass that reports zero work done, when you did not first
  confirm it fires on a known-positive input.
- **Don't:** double escapes as compensation --- that is not the remedy above,
  and it is wrong wherever the hazard is absent.
- **Don't:** read this file's argument as making the doubled form the safe default;
  it is the failing form in both directions, which is why the hook flags it regardless of transport. (One bounded exception, stated here rather than pointed at: a heredoc writing SOURCE CODE puts two parsers between the keyboard and the behaviour rather than one, so on a non-collapsing transport the doubled form is what the second parser needs and is arithmetic rather than error.)

`hooks/warn-heredoc-doubled-backslash.py` needs nothing for this direction: it says the transport *can* collapse and prescribes building the character, both direction-neutral.
It fires on the doubled form either way, which is the right behaviour here --- the doubled form is what is wrong, not the collapse.

(Tracked as [ai-config#3710](https://github.com/Morrison-Lab/ai-config/issues/3710).)

**A heredoc that writes SOURCE CODE has two parse layers, and there the doubled form is not the failing form --- it is the arithmetic.**
Everything above is about content that must survive verbatim, where one layer sits between what you type and what the interpreter sees.
A generator adds a second: the heredoc feeds Python, and the string Python writes is itself Python source that will be parsed again.
On a transport that does not collapse, `"\\n"` in the generator is then exactly right: it puts `\n` in the generated file, which that file parses as a newline.
Neither the collapse rule nor its inverse applies there, and both of them read as though they do.

**On a collapsing transport the doubled form fails exactly as the sections above say, and this file deliberately does not say what number replaces it.**
The first layer eats one before Python ever sees it, so `"\\n"` hands the generator a real newline and the generated file gets a literal line break inside a string literal.
How many to type instead follows from what the transport does to a run, which this file has measured only at length two (`\\` arrives as `\`) and length one (`\` survives).
What that does to a run of three or four is not derivable from those two, and this container does not collapse, so it cannot be measured from here either.
So none is given: `chr(92)` is correct whatever the transport does to a run, which is the whole reason the arithmetic never had to be settled, and a number asserted here would be exactly the reasoning-instead-of-measuring this section exists to warn about.
That literal line break is the 2026-09-08 recurrence recorded above, which was a generator case: a Python-heredoc edit writing `"\\n"` into a test fixture produced literal newlines and a `SyntaxError` that reached a PR.
So layer counting says how many doublings the *parsers* need, and the transport says how many survive --- and `chr(92)` is correct on both, which is why it stays the prescription rather than any arithmetic.

The danger is diagnostic rather than mechanical, which is why it needs saying after everything above rather than being derivable from it.
Measured 2026-09-17, in a Linux remote Claude Code container: a generator heredoc carrying `"\\n"` produced a file containing `"\n"`, and that was read as the transport having collapsed it --- a conclusion that would have contradicted the 2026-09-01 and 2026-09-15 measurements recorded above, both of which are correct.
The canonical interpreter-free reproducer, run in the same session, left `a\\nb` intact.
So the wrong artifact was consulted: a two-layer edit cannot measure a one-layer transport, and it is the artifact nearest to hand at exactly the moment the question arises.

Counting the layers first settles it and costs nothing.
Ask how many times the text will be parsed between the keyboard and the behaviour, and expect one doubling per layer beyond the first.
A collapsing transport is another such layer rather than a fixed surcharge, so it wants a doubling of its own and not one extra backslash --- an earlier revision of this paragraph said "then one more", which happens to land on a working count for the two-layer case above and understates every longer one.
Or sidestep the count entirely with `chr(92)`, which is why the count is an aside here rather than the prescription.
Then confirm the outcome rather than the theory, by exercising the generated code --- here, the denial message printed with a real line break, which no amount of reasoning about backslashes establishes.

- **Do:** count the parse layers before judging whether a doubled escape is wrong.
- **Do:** measure a transport with the interpreter-free reproducer above, never with a generator edit that happens to be in front of you.
- **Do:** confirm the generated code behaves, rather than confirming the literal looks right.
- **Don't:** read a correct two-layer escape as evidence about the transport --- that is how a true measurement gets overturned by a wrong one.
- **Don't:** read the hook's warning on a generator heredoc as a defect;
  it cannot count layers, and flagging the form regardless is the behaviour the section above asks for.

(Tracked as [ai-config#3738](https://github.com/Morrison-Lab/ai-config/issues/3738).)

## A collapse into a VALID escape gets past the PARSER checks this file prescribes

One of the remedies above is a parser check --- `ast.parse` the file, prescribed as "parse-check (or read back) a file a heredoc just wrote with escapes in it".
It works because the collapses measured so far produced something broken --- a `SyntaxError`, a string literal spanning lines, an anchor matching nothing.
It does not fire when the surviving single backslash forms an escape Python accepts, and neither does `scripts/check-python-escapes.py`, the repo-wide instrument for the same question, which this section reaches for below.

`\b` is the case in hand.
A doubled `\\b` arriving single is read as BACKSPACE, `0x08`, and written into the file as that byte.
Nothing raises: `ast.parse` succeeds and the escapes checker has nothing to report, because the escape is valid.

**`repr()` is the exception, and it is this file's most emphasised Do for a reason --- but only where there is a literal to print.**
`repr('a\b')` renders `'a\x08'`, unmissably, so a round-tripped string literal gives the byte up immediately.
What it does not reach is a backslash that landed in a **comment**, which is where two of the three instances below landed: no literal is constructed, so there is nothing to `repr()`, and the byte sits in the file with every parser check green.
That is the gap --- not that the prescribed checks are weak, but that the one strong enough is scoped to emitted literals.

Observed 2026-09-15 on `Morrison-Lab/ai-config`, three collapses in one session, and recorded as an unverified session account rather than as a measurement for the first two: they were repaired before any commit, so no `0x08` byte is greppable in the corpus today and nothing anchors them.
All three occurred while editing the branches carrying this file's own subject matter.
Twice a `\b` meant as text became a literal `0x08` inside a comment.
The third is anchored, and landed on a different branch: an invalid escape reached `ums/cross-drive-media-type-guard` and took `scripts/check-python-escapes.py` red.
Under `test_hooks.py`'s `PYTHONWARNINGS` the affected suite raised `SyntaxError` and did not execute --- reported as a failure by the runner, not silently dropped.
The green runs recorded for it came from invoking the suite file DIRECTLY, without the environment the runner sets;
that is an omission at the call site, not a laxer local setting, per the retraction in [`derive-dont-enumerate`](../workflow/derive-dont-enumerate.md).
Fixed in `335861fc` (PR #3728).
Only `chr(92)` survived, which is what this file already prescribes.
The first two were caught by a control-character scan over the changed files;
the third by the escapes checker.
Neither instrument would have caught the other's case.

**So the post-edit scan is two instruments, not one, because the two failure modes are different bytes.**
An invalid escape is a parser question and a valid-but-unintended escape is a byte question, and outside an emitted literal only the parser question shows up in the checks above.

```bash
python3 -c "import re,sys;[print(f'{f}:{i}') for f in sys.argv[1:] for i,l in enumerate(open(f,'rb'),1) if re.search(rb'[\x00-\x08\x0b\x0c\x0e-\x1f]',l)]" <changed files>
python3 scripts/check-python-escapes.py   # the invalid-escape direction
```

The byte scan reports on stdout and exits 0 either way, so read its output rather than chaining it behind `&&` --- the same caution [`derive-dont-enumerate`](../workflow/derive-dont-enumerate.md)'s eighth occurrence states for a checker whose warning rides above its success line.
It is written in Python rather than as `grep -nP '[\x00-\x08...]'` deliberately, even though that character class is correct and does match.
`-P` is a GNU extension: on a BSD `grep` it exits non-zero with empty stdout and `grep: invalid option -- P`, which is indistinguishable from a clean scan if only the output is read.
[`hooks/flag-indirect-gnu-grep-flag.py`](../../hooks/flag-indirect-gnu-grep-flag.py) records that exact failure being written into a commit message as "no tracked file contains an em dash" when five did.
Prescribing a portability-dependent flag inside a section about checks that return green while missing the defect would reproduce this file's own subject.

- **Do:** run both a control-character scan and the escapes checker after any scripted edit that touches a backslash, rather than either alone.
- **Do:** treat a comment as needing the same care as a string literal --- the bytes land wherever the escape was typed, and a comment is where nothing will ever raise about them.
- **Don't:** read a clean `ast.parse` as evidence a heredoc'd backslash edit landed correctly;
  it answers only the direction that happens to be broken.

This is the same displacement this file's own "treat having read this file as the check" records, one level in: having a check is not the check either, when the check is blind to the half you hit.

## The Edit tool can decode a typed `\u` escape into the glyph

The default above says the Write tool passes bytes through unchanged.
A `\u` escape is the exception measured so far.
Measured 2026-11-24, in a Linux remote Claude Code container, on [ai-config#6121](https://github.com/Morrison-Lab/ai-config/pull/6121): Edit calls whose new text held a regex with a typed backslash-u escape for a right single quotation mark (U+2019) and an em dash (U+2014) wrote the glyphs themselves into `hooks/flag-tool-gap-handling.py`.
The `re` module reads the escape and the glyph the same way, so every test passed.
Only `scripts/check-ascii-punctuation.py`, run by `validate` and `new-line-breaks` in CI, caught the five glyphs.
It recurred on 2026-12-01 with the Write tool as well as Edit, on [gha#2260](https://github.com/Morrison-Lab/gha/pull/2260) and [ai-config#6297](https://github.com/Morrison-Lab/ai-config/pull/6297): a typed `ℕ` landed as the double-struck N glyph.
So neither file tool is exempt.
Check for non-ASCII bytes (`grep -nP '[^\x00-\x7F]'`) after writing any escape.

- **Do:** after an Edit that types a `\u` escape, run `python3 scripts/check-ascii-punctuation.py` before pushing.
- **Do:** write such an escape with a script that builds it from `chr(92)`, as above, when the file must hold the escape and not the glyph.
- **Don't:** read a green test suite as proof that a typed escape landed as an escape.
