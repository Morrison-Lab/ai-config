# Python and CPython runtime behavior

Cross-project notes on Python-the-language and CPython-the-implementation:
compiled-code introspection, platform-divergent stdlib behavior, and the
measurements that settled each.

## A literal inside a collection display can be invisible to a top-level `co_consts` probe

`assert "gh" not in fn.__code__.co_consts` reads like a guard against the
literal `"gh"` reappearing in `fn`, and it is vacuous whenever the literal
sits inside a collection display that CPython's compiler constant-folds:
the display becomes a single nested constant, the string lives one level
down --- `co_consts` is `(None, ('gh', 'search', ...))` --- and top-level
membership never sees it, so the assertion passes on exactly the reverted
code it exists to catch.
A green check that measures nothing is worse than no check, because it
attests coverage that does not exist.

The folding is shape- and threshold-dependent, so probe it rather than
assuming either way (measured on CPython 3.13.7: a 2-element list display
was left unfolded and the top-level probe saw its elements; 3-element and
longer lists folded; tuple displays folded at every length; an `in {...}`
membership set folded to a `frozenset` constant; nested displays folded
into tuples of tuples, two levels down).

Search the constant tree recursively, not one level:

```python
def constant_literals(consts):
    for const in consts:
        if isinstance(const, (tuple, list, set, frozenset)):
            yield from constant_literals(const)
        else:
            yield const

assert "gh" not in set(constant_literals(fn.__code__.co_consts))
```

(A function whose body defines lambdas, nested `def`s, or generator
expressions carries their code objects in `co_consts`; extend the walk
into `const.co_consts` when guarding one of those.
List/set/dict comprehensions carry none since PEP 709's inlining in
CPython 3.12 --- measured on 3.13.7, a listcomp's literal lands directly
in the enclosing function's `co_consts`, where this guard already sees it;
on 3.11 and earlier they carry code objects like the rest.)
And negative-control the guard: compile a simulation of the revert and
confirm the assertion fails on it, since this failure mode is precisely a
guard that cannot fail.

- **Do:** walk nested collection consts recursively when asserting a
  literal's absence from compiled code, and negative-control the guard
  against a compiled revert.
- **Do:** re-probe the folding threshold on the interpreter you target
  before relying on a shape claim --- it is an optimizer detail, not a
  language guarantee.
- **Don't:** assert membership on `co_consts` directly for a literal that
  would sit inside a collection display --- folding hides it at three
  elements on 3.13.7, and `{...}` membership sets hide it in a `frozenset`.

(Measured 2026-08-23, CPython 3.13.7, during ai-config#1976's review loop:
the top-level form passed on both the fixed code and a compiled revert
simulation; the adversarial reviewer caught that, and a second round caught
the one-level search missing the `frozenset` and two-level-tuple shapes.)

## `os.kill(pid, 0)` on Windows is `GenerateConsoleCtrlEvent`, not a liveness probe

On Windows, `signal.CTRL_C_EVENT == 0`, so `os.kill(pid, 0)` takes the
console-control branch of CPython's `os_kill_impl`: it calls
`GenerateConsoleCtrlEvent(CTRL_C_EVENT, pid)`, where `pid` names a process
**group**.
Every signal value other than `CTRL_C_EVENT`/`CTRL_BREAK_EVENT` goes to
`OpenProcess` + `TerminateProcess` --- and the documentation's
"any other value for sig" sentence has always excluded 0, so the folk
belief that a signal-0 probe is lethal on Windows was wrong in both
directions: 0 was never routed to `TerminateProcess`, and what it does
instead is not a probe either.

Three measured consequences (2026-08-23, Windows 11, CPython 3.13.7):

- Against the caller's own `subprocess` child: the call returned without
  error and the child survived, so in that topology it walks and quacks
  like the POSIX probe.
- Against live unrelated processes it fails, in two measured shapes:
  `OSError` WinError 87 on verified same-user targets (`cmd.exe`,
  `explorer.exe`, `conhost.exe`) --- byte-identical to what a dead pid
  raises --- and WinError 5 on service or unverified-owner targets
  (`svchost.exe`), consistent with access-denied.
  So read as a probe, it reports live processes as gone.
  The exact Win32 predicate separating success from failure was not
  established; what the measurements support is "succeeds on the caller's
  own children and parent, fails variously on unrelated live processes",
  and the entry deliberately claims no more than that.
- Delivery: `GenerateConsoleCtrlEvent`'s own documentation says CTRL_C
  "cannot be generated for process groups" --- a nonzero id never
  delivers, and when the call succeeds nothing was received (measured: a
  `CREATE_NEW_PROCESS_GROUP` child probed with signal 0 survived
  untouched).
  Only `os.kill(0, 0)`, the POSIX self-group idiom, actually delivers ---
  a real CTRL_C to the caller's own console group, caller included.

So the POSIX idiom (probe with signal 0, treat `OSError` as gone) is
POSIX-only.
The one Windows context that tolerates it is a wait-for-death loop over a
process you have already signalled to die: there a false "gone" only ends
the wait early.
For a real Windows liveness check, ask the process API
(`OpenProcess`/`GetExitCodeProcess` via `ctypes`, or `psutil.pid_exists`).

Two caveats for wait-for-death loops keyed on the probe, one per
platform: on POSIX it succeeds
on a zombie (an unreaped child) until the reap, and on Windows it succeeds
on a terminated child while any handle stays open (a `subprocess.Popen`
object holds one) --- so in test topologies a dead child often stays
"observable" and the loop times out rather than confirming the death.
Give the timeout its own observable outcome, per
[`fail-fast`](../shared/principles/fail-fast.md).

- **Do:** treat `os.kill(pid, 0)` as a liveness probe on POSIX only, and
  use a process-API check for liveness on Windows.
- **Do:** record both halves of the correction: the retired belief was
  "Windows `os.kill` routes signal 0 to `TerminateProcess`"; the
  replacement is "signal 0 IS `CTRL_C_EVENT`, routed to
  `GenerateConsoleCtrlEvent`, whose success does not track liveness and
  which delivers nothing for a nonzero pid".
- **Don't:** generalize a probe that behaved on your own subprocess
  children to arbitrary pids --- the measured discrimination covers your
  own children and parent, not existence in general.
- **Don't:** treat a succeeding probe as proof of a live process anywhere
  --- zombies and open-handle corpses both pass it.

## `time.tzset()` and timezone resolution on Windows

`time.tzset()` is unavailable on Windows --- CPython documents it as `Availability: Unix`.
It resets the C library's time-conversion rules from the `TZ` environment variable;
merely reading the local time needs no `tzset()` on any platform (`time.localtime()`, `datetime.datetime.now().astimezone()`).
What Windows loses is the ability to re-apply a changed `TZ` inside a running process, which is why the bash `TZ=America/Los_Angeles date` recap recipe has no direct Python equivalent there.

Python's `zoneinfo` module (3.9+) reads the system IANA time zone database where one exists, and falls back to the first-party `tzdata` PyPI package otherwise.
Windows ships no IANA database in the format `zoneinfo` expects, so on a standard Windows Python installation without the `tzdata` package, `zoneinfo.ZoneInfo("America/Los_Angeles")` raises `zoneinfo.ZoneInfoNotFoundError` (a `KeyError` subclass).
The internal `ModuleNotFoundError` for `tzdata` is caught inside `zoneinfo` and survives only as the traceback's chained `__context__`, so `except ModuleNotFoundError` around the `ZoneInfo` call catches nothing.
Measured 2026-08-26 on CPython 3.11.15 (Linux), forcing the no-system-data path --- the one a Windows install without `tzdata` takes --- via `zoneinfo.reset_tzpath([])`;
the mechanism is `Lib/zoneinfo/_common.py`'s `load_tzdata()`, which catches `ImportError`/`FileNotFoundError` and raises `ZoneInfoNotFoundError`.

For dependency-free local-time output on Windows, do not substitute a fixed UTC offset: a DST-observing zone like `America/Los_Angeles` is UTC-7 or UTC-8 depending on the date, so a hard-coded `datetime.timedelta` is wrong for half the year.
Use the system's own local clock (`datetime.datetime.now().astimezone()`) when the machine's zone is the wanted one, or the DST-aware PowerShell fallback in [`timestamp-local-recaps`](../shared/workflow/timestamp-local-recaps.md) when it is not.

- **Do:** install the `tzdata` PyPI package when full IANA `zoneinfo` support is needed on Windows.
- **Do:** catch `zoneinfo.ZoneInfoNotFoundError` when handling a missing time zone database.
- **Don't:** assume `time.tzset()` exists, or that `zoneinfo.ZoneInfo("America/Los_Angeles")` succeeds out-of-the-box, on a Windows Python installation.
- **Don't:** wrap a `ZoneInfo` call in `except ModuleNotFoundError`, or hard-code a fixed UTC offset for a DST-observing zone.

## `Path(...).resolve()` silently tolerates an embedded NUL on Windows and raises on POSIX

`pathlib.Path("a\0b").resolve()` returns quietly on Windows --- confirmed here, CPython 3.13.7: no exception, `WindowsPath('.../a\x00b')`.
On POSIX (measured directly on CPython 3.12.3, the exact version this repo's own CI pins), the same call raises `ValueError: embedded null byte`, because the underlying `os.path.realpath`/`stat` syscalls reject a NUL in a path string outright.
A code path that assumes the POSIX behaviour --- catching that `ValueError` to treat a NUL-containing path as invalid input --- is unreachable on Windows: the `except` clause never fires, and whatever the `try` block does with the tainted path executes instead.

Measured directly on `Morrison-Lab/ai-config` PR [#3833](https://github.com/Morrison-Lab/ai-config/pull/3833): an earlier commit on that branch (`83bafbef`) narrowed a `try`/`except` in `entries_for` to catch only `OSError`.
Its commit message states, with the one word capitalized, "an embedded NUL was MEASURED not to raise" --- but the source comment it actually committed reads, all lowercase and with no platform named, "an embedded NUL was measured not to raise either (`resolve()` is non-strict by default)."
The emphasis lived only in the commit message, which a later reader of the file does not see;
the artifact that persists --- the comment --- carried the same wrong generalisation with none of the shouting that might have prompted a second look.
`472408f8`, the next commit on that branch, is where the crash surfaced: CI runs on `ubuntu-latest`, where the same construction raises `ValueError`, not `OSError`, so the script crashed with an uncaught traceback on exactly the malformed input it exists to survive --- JSON round-trips a NUL byte through its own escape, so the input is reachable from an otherwise syntactically valid file.
The fix widened the catch to `(OSError, ValueError)`, and that commit records why a fixture cannot pin this on its own: a real NUL byte written into a test fixture would assert nothing on Windows, the platform the wrong generalisation came from, so the regression case has to substitute the module's own `Path` rather than write the byte literally --- a NUL fixture is green in exactly the environment where the original mistake was made.

**A second, narrower instance of this same entry's own subject sat inside it until review caught it.**
An earlier draft of this entry, and PR #3833's own source comment and test fixture (`scripts/check-hook-delivery.py`, `scripts/test_check_hook_delivery.py`), quoted the POSIX message as `ValueError: embedded null character`.
The actual text, measured directly on CPython 3.12.3 --- the version this repo's own CI pins --- is `embedded null byte`.
The wrong wording was never empirically checked at its source either: PR #3833's regression test substitutes a mocked `Path.resolve()` that hand-writes the string `"embedded null character in path"` rather than capturing a real traceback, so the fixture necessarily agrees with the assertion it was meant to verify.
An entry whose whole point is "re-measure a stdlib call's exact behaviour rather than trust an unverified claim" shipped an unverified claim about the exact wording of that same call's exception message --- caught only by a reviewer who ran the command directly against the CI-pinned interpreter rather than trusting either the commit message or the mocked fixture.

This is a second, independent instance of the class [`heredoc-backslash-collapse.md`](../shared/coding/heredoc-backslash-collapse.md) states generally --- "Scope it before relying on it: this is a property of the environment, not of [the mechanism you happened to be testing]" --- and of [ai-config#2158](https://github.com/Morrison-Lab/ai-config/issues/2158)'s `ls` exit-code case (BSD `ls` returns 1 for "no such file", GNU coreutils `ls` reserves 2 for it).
Both of those are **shell command** behaviour;
this one is a **standard library call**, which is exactly why a rule framed around shell transport or coreutils exit codes does not fire when the thing being measured is `pathlib`.
The class is broader than either title suggests: any measured behaviour --- a shell command, a coreutils exit code, a stdlib function, an API response --- is scoped to the platform (and often the specific library version) it was measured on, and a comment or commit message that states the conclusion unconditionally turns a true observation into a wrong rule the moment it is read on a different platform.
[`metacognitive-monitoring.md`](../shared/workflow/metacognitive-monitoring.md)'s **Inference** claim type already names the general check --- "state what the measurement establishes and what you are claiming as two sentences, and check the second is not wider than or beside the first" --- the platform is one axis the claim can silently widen along.

- **Do:** name the platform (and interpreter/version where relevant) next to any claim about a stdlib call's exception behaviour, exactly as for a shell command's exit code.
- **Do:** re-measure on the actual target platform (here: POSIX, since the code shipped into Linux CI) before writing "unreachable" into a comment or commit message, rather than trusting a measurement taken on whichever platform the session happened to be running on.
- **Do:** put the platform-scoping caveat in the artifact a later reader actually encounters --- the source comment --- rather than only in the commit message that introduced it;
  a commit message's emphasis (capitals, a flagged caveat) does not travel with the code.
- **Do:** re-run the exact reproducer yourself, against the exact interpreter version the target CI pins, before quoting an exception's message text --- not just its type.
  A message string is as measurable, and as easy to get wrong from memory or from a secondhand quote, as the exception type itself.
- **Don't:** write a code comment or commit message asserting a branch is unreachable based on a measurement taken on one platform when the code runs on another --- here the comment itself never named a platform at all, which is a stronger miss than an emphasized-but-scoped claim would have been.
- **Don't:** assume the existing environment-scoping rule fires just because it exists --- it is stated narrowly (heredoc transport, `ls` exit codes) in both of its prior instances, so recognizing "this is the same class" for a stdlib call takes a deliberate generalization step, not pattern-matching on the rule's own title.
- **Don't:** trust that a strongly-worded commit message (capitals, "MEASURED") carries its caution into the code --- the comment a maintainer reads six months later is the one written in the diff, not the one narrated about it.
- **Don't:** trust a test fixture as corroboration for a message string it mocks rather than captures --- a fixture that hand-writes the expected string can never disagree with the assertion it exists to check.

## `itertools.islice` caps a generator by prefix, and the obvious integer stride collapses to it

`itertools.islice(gen, n)` takes the **first** `n` items, not `n` items spread across what `gen` produces.
Over a nested generator --- an outer loop varying one component, inner loops varying the rest --- the first `n` items therefore share whatever the outer loop emitted first, and a `--limit` implemented this way yields a sample that is narrow rather than merely small.
The structural claim holds whatever the corpus size: on `scripts/check-verdict-scan-parity.py` (shipped by [ai-config#2515](https://github.com/Morrison-Lab/ai-config/pull/2515), whose `--limit` now carries the fractional-step form below), `LEAD` is the outermost of seven `itertools.product` axes, so a prefix holds `LEAD[0]` fixed for the first 241,920 of 1,693,440 bodies.
The **blind-prefix length** is the part that has to be measured, and the measurement on record was wrong: re-derived 2026-08-28, the negative control's first divergence sits at prefix index **485**, with 120 divergences inside the first 8,000.
Those are figures about a *prefix*, so they say nothing about what a capped run does --- `--limit` strides, and at limit 500 the stride is 3,386, which never samples index 485.
Measured separately, a strided run at that cap finds **125** divergences and prints `DISCRIMINATES`;
the same 500 bodies taken as a prefix find 15.
Quoting the prefix index as the reason the capped run works is the very prefix-versus-stride conflation this entry exists to prevent.
An earlier reading of this entry said the first 8,000 were blind, and attributed that to figure decay --- the corpus having grown from 221,184 bodies to 1,693,440 under the same PR.
Recovering the history shows the decay story is wrong.
The claim was introduced by `936aea2`, the very commit that widened the corpus, so it never faced the smaller one.
What produced it was the **dead negative control** that commit also carried: patching `strip_cited_finding_vocab` after the scans had moved to `strip_cited_finding_vocab_with_mask`.
Measured at `936aea2` against base `936aea2^`, the dead control reports **0** divergences over the first 8,000 while the repaired control reports **120** over the identical corpus and revisions.
So the blind reading was an artifact of a control patching code nothing called, which is the failure [`validate-instruments.md`](../shared/workflow/validate-instruments.md#a-negative-control-must-enter-at-the-real-input)'s paragraph on a control whose patch point drifts describes, not the widening failure it was filed under.
The same stale sentence is still a source comment on `main`, tracked as [ai-config#2532](https://github.com/Morrison-Lab/ai-config/issues/2532). (For the record, the widening did happen and was substantial --- `FILLER_EXTRA` from 0 to 8 entries, `LEAD` from 4 to 7, `NEGATION` from 4 to 6, and a fourth template becoming a fifth --- it simply is not what made the figure wrong.)
Re-derive a blind-prefix length before quoting one;
quote the axis structure freely, since it does not decay.

Striding fixes it, and the arithmetic has one trap.
An integer step, `step = len(items) // limit`, is exactly `1` for every `limit` strictly above half the corpus, so the "stride" degenerates back to a prefix --- and that is the regime a generously-raised cap puts you in, which is why the naive form is likeliest to be wrong precisely when someone has tried to be careful.
Measured on a 100-item list: `limit=51` gives an integer step of 1 and stops at index 50, while the float stride reaches index 98.
Compute the step in floating point and round at each index instead:

```python
if limit is not None and limit < total:
    step = total / limit
    picked = (items[int(i * step)] for i in range(limit))
```

`total / limit` is a `float` and stays above 1 for every `limit < total`, so each index advances.
`range(0, total, total // limit)` fails in the **opposite** direction rather than reproducing the prefix bug: for `total=100, limit=51` the step is `1`, so it yields all 100 indices and caps nothing at all.
Only when `limit > total` does it fail loudly, the step being `0` and `range` raising `ValueError: range() arg 3 must not be zero`.
So the integer-step trap has two distinct outcomes worth separating --- a slice stride degenerates to a prefix, while a `range` step degenerates to no cap --- and neither is the even spread the arithmetic was supposed to buy.

A generator has no `len()`, so striding it requires either materializing it or making the generator itself accept the stride.
Apply the cap *inside* the generator where you can, since materializing first spends the whole cost the cap was meant to avoid ([ai-config#2534](https://github.com/Morrison-Lab/ai-config/issues/2534)).
Materializing is not free either, and "short strings" hides the cost: 1,693,440 of these bodies took about 1.5 s and raised peak RSS from 12 MB to 350 MB, measured 2026-08-28 on CPython 3.11 under Linux with nothing else in the process.
Read that 337 MB as the step's own cost only because the baseline was measured beside it;
peak RSS is process-wide, so a bare "peaked at N MB" attributes every other allocation in the run to whichever step you were watching. (A first reading of 5.9 s and 511 MB came from a run with `tracemalloc` enabled, which inflates both.)
That is affordable for a bounded corpus and unbounded for a generator with no end, which is the asymmetry that decides which form to reach for --- but quote the number rather than calling it cheap, since half a gigabyte is a real constraint on a small runner.

- **Do:** stride across a generated product space when capping it, computing the step as a float and indexing by `int(i * step)`.
- **Do:** state in the run's own output which sampling mode produced the figures, so a capped number is never read as a swept one (the tool this entry is drawn from does not, tracked as [ai-config#2534](https://github.com/Morrison-Lab/ai-config/issues/2534)).
- **Don't:** implement a `--limit` as `itertools.islice` over a nested product generator --- that fixes the slowest-varying component.
- **Don't:** use `total // limit` as a stride;
  it is 1 for every limit above half the corpus, which is a prefix by another name.

## An uncaught exception exits 1, which is a lie in any tool where 1 means something

Python's default status for an uncaught exception is **1**.
That is harmless in a script whose only other status is 0, and actively dangerous the moment a tool assigns 1 a meaning --- "absent", "not found", "no match", "clean" --- because a crash then reports that meaning.

The failure is not the crash.
It is that the crash is indistinguishable from a successful negative answer, so a caller branching on the exit code acts on a conclusion the tool never reached.

```python
try:
    result = scan(root, needle)
    ...
    return {"found": 0, "absent": 1, "degraded": 2}[outcome]
except Exception as exc:          # noqa: BLE001 -- mapped to 2, never to 1
    print(f"failed before it could answer: {type(exc).__name__}: {exc}",
          file=sys.stderr)
    return 2
```

**Guard the whole body, not the part you think can raise.**
Three sites are easy to leave outside it, and each was measured 2026-08-28 on [ai-config#2539](https://github.com/Morrison-Lab/ai-config/pull/2539):

- **Argument and root resolution**, which runs before the work.
  `CLAUDE_CONFIG_DIR='~nosuchuser/x'` made `Path.expanduser()` raise, and the tool exited 1 --- "no record contains it".
- **The reporting itself**, which runs after.
  Under `LC_ALL=C`, printing a matched record containing an em-dash raised `UnicodeEncodeError`: the tool **found** the record, then died showing it, and exited 1.
  Reconfigure the stream rather than only catching this: `sys.stdout.reconfigure(errors="replace")`, wrapped in its own `try` since it is absent on a replaced stream.
- **`__doc__` under `-OO`**, which strips docstrings, so `argparse.ArgumentParser(description=__doc__.splitlines()[0])` raises `AttributeError` on `None`.
  Use `(__doc__ or "fallback")`.

A broad `except Exception` is normally a [`fail-fast`](../shared/principles/fail-fast.md) violation.
It is the correct construct here precisely because it is not silent: it maps to a status that means *the work did not happen*, and it prints what failed.
That is the explicit, bounded, observable fallback that fragment asks for rather than the swallowing it forbids.

- **Do:** reserve a distinct status for "could not answer", and map every unexpected exception to it.
- **Do:** wrap argument resolution and output, not only the computation.
- **Do:** harden the output stream, so a value the console cannot encode does not destroy an answer already computed.
- **Don't:** leave exit 1 meaning both "the answer is no" and "there is no answer".
- **Don't:** read a bare `except Exception` as automatically wrong --- it is wrong when it hides the failure, not when it classifies it.

## `-W` reaches only the interpreter it is given to; a spawned child starts with a fresh filter

A `python3 -W error::SyntaxWarning script.py` flag governs the warnings filter of *that one process*.
It does not survive into a child `python` process the script itself spawns via `subprocess.run`/`Popen` --- the child starts with its own default filter, unaware the parent was ever given a flag at all.
Only environment variables cross that boundary: `PYTHONWARNINGS` (same `action::category` syntax as `-W`) is read by every interpreter that inherits the environment, parent and child alike.

The trap is specific to a **test harness that spawns its subject as a subprocess** rather than importing it in-process.
Applying `-W` only to the outer runner passes silently on exactly the case the flag exists to catch, because the warning fires inside the un-flagged grandchild and never becomes an error there.
The failure is invisible from the outside: the outer process still exits 0, and nothing in its own output distinguishes "no warning occurred" from "a warning occurred where nobody was listening".

- **Do:** set `PYTHONWARNINGS` in the subprocess environment (`env=dict(os.environ, PYTHONWARNINGS="error::SyntaxWarning,error:invalid escape sequence::")`) when the goal is for a spawned child to inherit the same warnings-as-errors behavior as its parent.
- **Do:** verify the propagation empirically --- inject the exact defect class into a subject invoked the same way production invokes it, and confirm the harness actually fails --- rather than trusting that a flag which works on the outer process must also reach an inner one.
- **Don't:** assume `-W` on the outer interpreter secures anything a subprocess it spawns does.

(Morrison-Lab/ai-config#1969/#2568, 2026-08-28: a fix adding `-W error::SyntaxWarning` to `scripts/test_hooks.py`'s suite runner passed review's own empirical check --- 46/46 suites still green --- because the corpus was already clean of warnings, which proved nothing about whether the mechanism would catch a *new* one.
Caught in review by injecting an invalid escape sequence into a hook whose test spawns it via `subprocess.run([sys.executable, HOOK], ...)` (~36 of 46 suites use this pattern;
a minority import their subject in-process instead): the suite still reported 19/19 correct, exit 0.
Fixed by switching to `PYTHONWARNINGS`, and reproducing the same injection to confirm the fixed suite now fails.)

### The category half of that filter is version-dependent, so key on the message

`PYTHONWARNINGS` takes `action:message:category:module:lineno`, and everything after the action is optional.
A category-only entry is the form everyone reaches for, and for one common defect class it is vacuous on half the interpreters in use.
An invalid escape sequence in a non-raw string literal is a `DeprecationWarning` on Python 3.11 and a `SyntaxWarning` on 3.12 and later, so `error::SyntaxWarning` alone catches it on one and silently ignores it on the other.

The empirical check the bullet above prescribes cannot see this on its own.
Injecting an invalid escape and watching the harness fail confirms the mechanism on whichever interpreter you happen to be running;
the version whose category you did not name still passes, and nothing in the green run says which version you proved anything about.
That is the same maintainer-versus-CI split [ai-config#3114](https://github.com/Morrison-Lab/ai-config/issues/3114) was filed about.

The message field is a literal, matched case-insensitively against the start of the warning text --- `warnings._setoption` calls `re.escape()` on it before building the filter --- so `error:invalid escape sequence::` fires on the diagnostic under any category.
Prefer it over adding `error::DeprecationWarning`, which would turn every unrelated deprecation in every suite into an error.

Measured 2026-09-03 on this machine.
A file containing `P = "a\s"` run under `PYTHONWARNINGS="error::SyntaxWarning"` exits 0 on `/usr/bin/python3.11` and exits 1 on `/usr/bin/python3.12`;
adding `error:invalid escape sequence::` makes both exit 1, while an unrelated `DeprecationWarning` still exits 0.
The same injection at suite level says it more plainly.
Adding one invalid escape to `hooks/flag-cop-out-offer.py` and running `hooks/test-flag-cop-out-offer.py` on 3.11 reported 11 passed, 0 failed under the category-only filter and 5 passed, 6 failed under the message-keyed one.

- **Do:** key a warnings-as-errors filter on the message text when the diagnostic's category varies by interpreter version.
- **Do:** name the interpreter version an empirical propagation check was run on, since the check only ever proves the mechanism for that one.
- **Don't:** rely on `error::SyntaxWarning` alone for invalid escapes --- it is vacuous on 3.11, and the injection test passes anyway on 3.12 and later.
- **Don't:** broaden a category-only filter to `error::DeprecationWarning` to cover the gap, which errors on every unrelated deprecation as well.
- **Don't:** put a regex in the `-W`/`PYTHONWARNINGS` message field, which is escaped to a literal there unlike `warnings.filterwarnings()`'s own `message=`, so `error:invalid.*sequence::` matches nothing and the filter is vacuous with no error.

## A VALID escape in a non-raw docstring corrupts prose, and no warning fires

Everything above is about the INVALID escape, which at least announces
itself.
The commoner corruption is a valid one.
A docstring or comment-adjacent literal that quotes a regex writes
`\n\s*\n` to mean three characters of pattern, and Python reads the two
`\n` sequences as newlines while leaving `\s` alone -- so the rendered
docstring carries a line break where the pattern's own text belongs, and
`check-python-escapes.py` flags only the `\s`.
Fixing the flagged half by escaping it, rather than by making the literal
raw, leaves the silent half in place and closes the only signal there was.

Measured 2026-09-24 on `hooks/flag-self-authored-verdict-echo.py`, whose
`_clause_start_ends` docstring explained why a variable-length clause
pattern backtracks to fit `endpos`.
The checker reported one invalid escape on that line;
reading the loaded `__doc__` showed the sentence had been split across two
lines at the very words it was quoting.
`r"""` fixed both at once, and the checker then examined 388 files with 0
invalid escapes.

- **Do:** make any docstring that quotes a regex a raw literal, whatever the
  checker says about it.
- **Do:** read the loaded `__doc__` back when a literal quotes a pattern,
  since only the rendered string shows what a reader will get.
- **Don't:** treat a clean `check-python-escapes.py` run as evidence that a
  docstring's pattern survived -- it sees invalid escapes only, and `\n`,
  `\t`, `\r` and `\\` are all valid.
- **Don't:** silence the flagged escape by doubling it while leaving the
  literal non-raw, which repairs the visible half and hides the other.

The same valid-escape trap hits a regex word boundary, and there it changes
what the pattern matches rather than how a docstring reads.
`\b` in a non-raw string, f-strings included, is a backspace character, so
`f'<(?:{tags})\b'` compiles to a pattern that never matches real HTML, and
no warning fires.
The boundary is needed at all because an alternation of tag names is a
prefix match: `<(?:p|h[1-6]|li)[^>]*>` matches `<pre ...>` through its `p`.
(Morrison-Lab/mds#22 and Morrison-Lab/gha#976, 2026-09-28: the defect was
a MISSING `\b`, which let `<p` match `<pre>` and swallow widget JSON up to
the next `</p>`, hanging a preview highlighter.
The backspace trap was avoided while writing the fix: it uses `rf''`,
because a plain f-string would have turned the new `\b` into a backspace.
See [`reviewing-prs.md`](reviewing-prs.md) for the review side.)

- **Do:** end a tag-name alternation with `\b`, and write the literal as
  `r''` or `rf''` so the `\b` reaches `re` intact.
- **Do:** test the pattern against a tag that shares a prefix with one in the
  alternation, such as `<pre>` for `p`.
- **Don't:** interpolate tag names into a plain `f''` pattern that carries
  `\b`, where it silently becomes a backspace.

## `Path.write_text` writes CRLF on Windows, and `read_text` hides it

`pathlib.Path.write_text("a\nb\n")` writes `b"a\r\nb\r\n"` on Windows, so any tool that reads those bytes without normalizing --- `grep`, `awk`, a shell anchor match, a later regex against LF-normalized text --- sees content the script never intended to write.
A Python round-trip cannot detect it: `read_text()` normalizes universal newlines on the way back in and returns `"a\nb\n"`, so the mismatch is invisible to the script that caused it.
Measured 2026-09-10 on Windows 11 / CPython 3.13.

Write and read bytes explicitly instead:

```python
s = p.read_bytes().decode("utf-8").replace("\r\n", "\n")
p.write_bytes(s.encode("utf-8"))
```

- **Do:** use `write_bytes`/`read_bytes` for content another tool will match against byte-for-byte.
- **Don't:** verify what `write_text` wrote by reading it back with `read_text` --- that round-trip normalizes the very bytes in question.
- **Don't:** diagnose the resulting anchor-match failure as a wrong anchor string;
  print `repr()` of the file's bytes.

## Mocking Windows paths in pathlib under Python 3.12+

In Python 3.12+, patching `os.name = "nt"` on non-Windows systems causes `pathlib.Path` to instantiate `WindowsPath`, which raises `NotImplementedError: cannot instantiate 'WindowsPath' on your system` when methods like `.with_name()` or `.resolve()` are invoked.
This breaks cross-platform unit tests that attempt to simulate Windows path handling on Linux CI runners.

Gating Windows-specific code on a module-level boolean constant (`IS_WINDOWS = os.name == "nt"`) allows tests to patch `subject.IS_WINDOWS = True` without altering `os.name`, so `pathlib.Path` constructs normal `PosixPath` instances that exercise the branch logic cleanly.
Learned 2026-09-21 on ai-config#3829 when patching `os.name` in `hooks/test-ensure-open-pr-monitor.py` crashed under Python 3.12 on Linux CI.

- **Do:** branch on a module-level constant (`IS_WINDOWS = os.name == "nt"`) rather than reading `os.name` directly in functions manipulating `pathlib.Path`.
- **Do:** patch `subject.IS_WINDOWS` in unit tests simulating Windows execution on Linux.
- **Don't:** monkeypatch `os.name = "nt"` in tests where code calls `pathlib.Path` constructors or mutating methods on POSIX hosts.

## Headless background execution on Windows requires pythonw

On Windows 11 with Windows Terminal set as the default terminal emulator,
launching bare `python3` via `subprocess.Popen` without `CREATE_NO_WINDOW`
will flash a console window or open a terminal tab,
and resolving `python3` through WindowsApps App Execution Aliases (`%LOCALAPPDATA%\Microsoft\WindowsApps\python3.exe`)
can trigger interactive launcher behavior.
To make background helper daemons or git hook controllers truly headless on Windows,
resolve to sibling `pythonw.exe` (`IMAGE_SUBSYSTEM_WINDOWS_GUI`, which allocates no console window),
falling back to `sys.executable`,
and pass `creationflags=subprocess.CREATE_NO_WINDOW` (`0x08000000`) on every child subprocess call (ai-config#3848).
Learned 2026-09-21 on ai-config#3827, #3829, and #3848.

- **Do:** check for `Path(sys.executable).with_name("pythonw.exe")` or `shutil.which("pythonw")` and pass `CREATE_NO_WINDOW` to child subprocesses when spawning background processes on Windows.
- **Don't:** invoke bare `"python3"` in `subprocess.Popen` on Windows for background processes.

## `Path.read_text`, `Path.write_text`, and `open` default to system encoding on Windows (cp1252)

In Python versions prior to 3.15, `pathlib.Path.read_text()`, `Path.write_text()`, and built-in `open()` without an explicit `encoding` argument default to `locale.getpreferredencoding(False)`.
On Windows without `PYTHONUTF8=1`,
this is typically `cp1252` (Windows-1252).

Reading or writing a file that contains UTF-8 characters using bare `Path.read_text()`, `Path.write_text()`, or `open()` either fails with `UnicodeDecodeError: 'charmap' codec can't decode byte 0x... in position ...` (or `UnicodeEncodeError`) or silently produces mojibake.
Which one depends on the bytes: decoding fails only on a byte cp1252 leaves undefined (`0x81`, `0x8d`, `0x8f`, `0x90`, `0x9d`).
So a right double quote (U+201D, `e2 80 9d`) raises, while an em dash (U+2014, `e2 80 94`) decodes to mojibake without error.
A regression test for a cp1252 crash therefore needs a character like U+201D;
an em-dash fixture passes whether the bug is present or not (ai-config#4158).
Likewise, printing non-ASCII glyphs (e.g. `✓` checkmarks) to stdout fails on Windows with cp1252;
scripts should use pure ASCII markers (e.g. `ok:`) per [`shared/coding/ascii-punctuation-in-source.md`](../shared/coding/ascii-punctuation-in-source.md).

Always pass `encoding="utf-8"` explicitly when calling `open()`, `Path.open()`, `Path.read_text()`, `Path.write_text()`, or `tempfile.NamedTemporaryFile("w")`, even in internal scripts, test fixtures, and CLI helpers that run primarily on developer machines.
When scanning trees for ignored directories (e.g. `IGNORED_DIRS`), test relative path components rather than absolute path strings, so directory names present in the parent path hierarchy (such as `.gemini`) are not falsely treated as ignored targets.
Mechanical enforcement is provided by `scripts/check-text-encoding.py` and gated in CI (`validate.yml`).

- **Do:** pass `encoding="utf-8"` explicitly to `open()`, `Path.open()`, `Path.read_text()`, `Path.write_text()`, and `tempfile.NamedTemporaryFile("w")` whenever reading or writing text files.
- **Do:** print ASCII markers (`ok:`) rather than Unicode checkmarks in CLI script output.
- **Do:** check relative path segments against `IGNORED_DIRS` rather than absolute paths.
- **Don't:** call bare `open()`, `p.read_text()`, or `p.write_text(content)` without an explicit `encoding` argument or with `encoding=None` on cross-platform code.

(Measured 2026-09-29 when running `scripts/install-hooks.py` on Windows, where reading UTF-8 characters in `hooks/hooks.json` raised `UnicodeDecodeError` in `cp1252`;
repo-wide audit and mechanical lint guard shipped in #4121.)

Code typed into a command (`python -c`, or a heredoc) needs the argument too, and no file check sees it.
On 2026-10-05 a one-liner on Windows misread a settings file, and the session reported a fault the file did not have ([ai-config#4288](https://github.com/Morrison-Lab/ai-config/issues/4288)).

The same default applies to `subprocess` in text mode: `run`, `check_output` or `Popen` with `text=True`, `universal_newlines=True` or a bare `errors=`, and no `encoding=`, decode the child's output with cp1252.
A `git diff` holding a U+201D then raises `UnicodeDecodeError` in the reader thread, `stdout` comes back `None`, and the caller crashes on the next line (ai-config#4154).
`scripts/check-text-encoding.py --diff` flags such a call on a line a PR adds, and CI runs it that way ([ai-config#4159](https://github.com/Morrison-Lab/ai-config/issues/4159)).
Whole-tree mode does not report the older calls.
Hooks run under `python3 -X utf8`, so only scripts run by hand still need the argument.

- **Do:** pass `encoding="utf-8", errors="replace"` to every text-mode subprocess call that can see git output, file paths, or commit messages.
- **Don't:** read a green CI run as covering an encoding fix, since CI's UTF-8 locale never exercises the cp1252 path (and see the em-dash fixture note above).

## Close a `mkstemp` descriptor before unlinking the file (Windows)

Tests here, hook self-tests included, also run on Windows, where `os.unlink` refuses a file that is still open (`PermissionError: [WinError 32]`).
`tempfile.mkstemp()` returns an open descriptor, so `tempfile.mkstemp(...)[1]` leaks it, and the test passes on Linux and crashes on Windows (ai-config#5531's Stop test, reproduced by the Flash read on the XPS, 2026-11-12).

- **Do:** write `fd, path = tempfile.mkstemp(...)` and `os.close(fd)` before reopening or unlinking `path`.
- **Don't:** index `mkstemp(...)[1]` and drop the descriptor.
