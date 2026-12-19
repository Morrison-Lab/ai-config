# Measure work with CPU time, and control what you compare

A timing assertion is a claim about work done.
These rules cover measuring CPU time rather than wall clock, choosing ratios that cancel noise,
and telling a slow machine from slow code.

Split out of [`algorithmatize-checks.md`](algorithmatize-checks.md) (ai-config#6821); read that fragment for the rule these apply.

## Measure CPU time, not wall clock, when the assertion is about work done

A performance regression test asserts something about the *code*.
`perf_counter` answers a question about the *machine*: it counts the time a measured span spends descheduled, waiting for a core, alongside the time spent computing.
On an idle laptop those are nearly the same number, which is why a wall-clock bound looks calibrated right up until it runs somewhere busy.

`time.process_time()` counts CPU actually consumed and does not advance while the process waits for a core.
That is the property that makes a reading reproducible across machines and across load, and it is a property of the instrument rather than of the statistic computed from it.

Measured on `offending()` in `hooks/no-unauthorized-merge.py`, under six busy-loops on four cores, against byte-identical code:

| clock | growth ratio over eight runs |
| --- | --- |
| `perf_counter` | 2.18 - 4.58x |
| `process_time` | 3.96 - 4.31x |

The same scan's wall-clock figure had already been reported at 342ms, 1122ms and 2115ms on three machines, a 6x spread with nothing about the scanner changed, across four separate issue filings ([#1314](https://github.com/Morrison-Lab/ai-config/issues/1314), [#1396](https://github.com/Morrison-Lab/ai-config/issues/1396), [#1785](https://github.com/Morrison-Lab/ai-config/issues/1785), [#1796](https://github.com/Morrison-Lab/ai-config/issues/1796)).
Four reports of one defect is itself the tell that the instrument was wrong rather than the code under it.

Two limits are worth knowing before reaching for it.

The one thing CPU time cannot see is a span that blocks on I/O instead of burning cycles, so keep a wall-clock ceiling where the measured code can block.
For a pure-CPU scan it cannot, and a CPU-time ceiling is the honest one.

Its resolution is also platform-dependent, which matters when the measured span is short.
Do not assume it, and do not generalize from the machine in front of you: read `time.get_clock_info('process_time')`, which reports the implementation and resolution for the interpreter actually running.
On the Linux container these figures were measured on, that call returns `clock_gettime(CLOCK_PROCESS_CPUTIME_ID)` at `1e-09`.
CPython uses a different call on Windows, whose effective granularity is coarse enough to quantize a span of a few tens of milliseconds.
Size the baseline to clear that granularity by a wide margin, and fail loudly when it does not rather than dividing by a number the clock could not measure.

- **Do:** time a performance regression test with `process_time`, and label the reported figure as CPU so a reader knows which clock produced it.
- **Do:** keep a wall-clock ceiling only where the measured code can actually block.
- **Don't:** read a red `perf_counter` bound as a regression.
  On a shared runner it is at least as likely to be a busy neighbour.
- **Don't:** treat a wall-clock bound as calibrated because it passes locally, which is the machine least like CI.

### A ratio cancels noise only when both terms are equally exposed to it

The obvious repair for a machine-dependent bound is to divide it out: time the same code at two input sizes and assert the growth factor, so the machine's speed appears in both terms and cancels.
That reasoning is sound about *speed* and wrong about *noise*, and the error is easy to miss because the ratio genuinely does fix the cross-machine half of the problem.

Preemption is not a constant factor applied to a measurement.
It is a hazard per unit of elapsed time, so a span four times longer is likelier to be interrupted at least once.
Taking the minimum of several runs does not repair the asymmetry either, and inverts in the unhelpful direction: the minimum filters the short measurement well, because a short span often lands inside one uninterrupted timeslice, and filters the long one badly for exactly the same reason.

Measured: the wall-clock growth ratio of an unchanged, genuinely linear scanner reached **8.45x** under four busy-loops on four cores, against a bound of 8.0 that its unloaded readings of 4.2x sat nowhere near.
The ratio was doing its job on speed and amplifying the noise it was supposed to remove.

The general form is what carries past this instance.
Before dividing one measurement by another to cancel a nuisance term, ask what that term is proportional to.
Where it does not enter both measurements with the same magnitude, the ratio amplifies it rather than removing it, and the resulting statistic looks stable on an idle machine, which is the condition under which every timing method looks fine.

- **Do:** ask what the nuisance term scales with before assuming a ratio removes it.
- **Do:** fix the instrument when the noise is instrument-borne, rather than building a statistic that tolerates it.
- **Don't:** assume min-of-N filters two measurements equally when one is much longer than the other.
- **Don't:** read a ratio's stability on an idle machine as evidence that it is load-independent.

### The same ratio compresses when the nuisance cost lands in the denominator

The section above measures load pushing a growth ratio *up*, and that is one of two directions it can move.
A ratio is large over small, so a nuisance cost that lands mostly in the **denominator** compresses it instead, and a genuinely quadratic scan then reads as sub-quadratic.

Measured 2026-09-03: the negative control in `hooks/test-no-unauthorized-merge.py`, a deliberately quadratic scan whose growth then had to clear an 8x bound, read 14.5-15.3x over five runs on an idle container and 7.3x on a loaded GitHub runner, going red on a PR whose whole diff was two `memories/*.md` files ([#3098](https://github.com/Morrison-Lab/ai-config/issues/3098)).
Nothing about the code differed between the two readings.

The direction inverts what the failure looks like, which is why it is worth naming separately.
An inflated ratio reports a regression that is not there, and reads as a finding about the code.
A compressed one reports that the control cannot discriminate, and reads as a broken control --- so the instrument accuses itself, and the tempting repair is to loosen a bound that was working.

Two repairs are on offer, and which one fits turns on whether the distortion is additive or multiplicative.
That is measurable rather than assumable, so measure it --- and measure it under the load the distortion appears under, since an idle reading of the same quantity looks like the same number and answers a different question.
Here it could not be: the fixed cost timeable off the runner is 0.62ms of a 6.2ms baseline, for the loop plus one zero-length scan call, which bounds the *interpreter's* share and says nothing about the runner's, since scheduler latency and a cold cache are load-dependent by construction.
So the distortion's shape stayed a hypothesis, and the repair was chosen for surviving either shape rather than for ruling one out.
Widening the input-size gap does that, because the quadratic term outruns the bound: at a size step of `s` the reading is `s ** 2` and the halfway bound is `s ** 1.5`, so the margin is `sqrt(s)` --- 1.9x at a 4x step against 3.6-3.7x at a 16x step, measured.

**Widening the gap while leaving the bound fixed is the trap**, and it hides well because the number in the bound never changes, so nothing looks edited.
A bound of 8.0 is the halfway line for a 4x step and sits *exactly on* the 8x a genuinely linear scan grows at an 8x step, so widening that far leaves it no margin against the shape it exists to reject.
Measured, a linear scan read 7.55-8.09x at an 8x step on one container and 7.83-8.11x on another, crossing 8.0 in 1 run of 12 and in 3 of 12.
At the 16x step the control actually runs at, a linear scan read 15.7-16.0x and cleared 8.0 in all six runs, so a widened control against the old bound would pass for either shape --- the one thing a control exists to rule out.
Recompute the bound at whatever step it is read against, and pin the separation with a positive control of the opposite shape rather than arguing it.

The 0.62ms, 3.6-3.7x and 7.55-8.09x figures here were read on one 4-core Linux container at load average ~2.5, through `time.process_time`, as the minimum of three baseline runs over the minimum of two target runs;
the 7.83-8.11x and 15.7-16.0x figures came from a second 4-core container at load average ~4.1 under the same protocol, and the 14.5-15.3x readings from a quieter one at load average ~0.5.
A timing figure is a claim about a machine, so re-measure rather than porting these.

- **Do:** ask which term a nuisance cost lands in, since load can push a ratio either way.
- **Do:** measure a fixed cost under the load it appears under before subtracting it, since an idle reading bounds the interpreter's share and not the runner's.
- **Do:** prefer the repair that survives both shapes of distortion when you cannot measure which shape you have.
- **Do:** recompute a bound at the size step it is read against, and pin the separation with a control of the opposite shape.
- **Don't:** read a control's "I cannot discriminate" as evidence about the code it controls.
- **Don't:** widen a ratio's input-size gap while leaving a bound that was derived for the old gap.
- **Don't:** rest a causal classification on a measurement taken where the cause cannot appear.

## A slow wall-clock reading is a claim about the machine before it is a finding about the code

The three sections above govern a timing **bound written into a test** --- which clock it uses, and whether a ratio cancels the noise it is meant to cancel or is instead inflated or compressed by it.
None of them reaches the reading you take **once**, by hand, in the middle of diagnosing something, and then report as a defect.
No assertion is being authored there and no threshold is being chosen, so nothing about the moment resembles the situation those sections describe.

**The reading is self-authenticating in a way a wrong value is not**, and that is the whole of the trap.
A number you computed incorrectly still looks like a number you might have computed incorrectly.
A stopwatch reading feels like a measurement rather than a guess, so it goes into a report as an observation instead of as a hypothesis --- and the question of what else was running on the machine is never posed, because posing it requires first noticing that the reading has a second input.

**The session iterating fastest is the session most likely to have saturated its own machine**, which inverts the intuition that a busy machine is somebody else's problem.
Background test runs, a re-invoked suite that was never reaped, several agents dispatched at once: each is a normal artifact of working quickly, and together they are the load that makes the next reading meaningless.
So the readings likeliest to be wrong are the ones taken during exactly the kind of session that generates a lot of them.

The figures below are reported from
[ai-config#3059](https://github.com/Morrison-Lab/ai-config/issues/3059), which is
the filed record of the session that took them.
They name no hook, command, or machine, so treat them as an illustration of the
spread's *shape* rather than as a magnitude to cite --- which is itself the
lesson, since a reading with no provenance is the one most easily quoted back as
established.

An end-to-end hook run took **8.0s** against a declared 10s timeout, which read as
a serious performance defect worth filing.
Profiling the internals put them under **0.6s** in total, which is the discrepancy
that prompted looking further.
`uptime` then reported a load average of **376**, attributed in that record to the
session's own stacked background runs.
Re-running the identical command varied between **0.59s and 8.0s** with nothing
about the code changed.
That last figure is the load-bearing one: a range spanning more than an order of
magnitude on unchanged code needs no attribution to make its point.

The check is two steps, and the **second** is the one that decides:

```bash
uptime                                   # step 1: load average
for i in 1 2 3 4 5; do                   # step 2: the one that decides
  ( TIMEFORMAT=%R; time <the command> >/dev/null 2>/dev/null \
      || echo "  ^ FAILED (exit $?)"; ) 2>&1
done                                     # -> one elapsed-seconds figure per run
```

The loop uses the shell's **reserved word** `time` rather than `/usr/bin/time -f %e`, which is the form that first suggested itself and does not run: the binary is absent from this corpus's own remote containers (`exit 127`, measured), and `-f` is GNU-only where it is present, so the step the prose calls decisive would have printed nothing and left the reader holding only the load average.

Four details in that one construct, each measured rather than reasoned:

- **Reserved word, not a builtin**, which is worth getting right because the misnomer invites the natural prefix form and that form does not do what it looks like:
  `type -t time` reports `keyword` and `compgen -b` does not list it.
  An assignment prefix **demotes** `time` from reserved word to an ordinary command word, so `TIMEFORMAT=%R time <cmd>` stops invoking the shell construct and looks `time` up on `PATH` instead.
  What you then see depends on the machine, which is why the symptom alone is the wrong thing to record:
  where no `time` binary is installed --- this corpus's own remote containers, as above --- it dies with `time: command not found`;
  where a `time` binary is installed, that binary runs instead and ignores `TIMEFORMAT`, which it has never read --- measured not here but by the reviewer who raised this, on a runner carrying `/usr/bin/time`.
  The mechanism is the transferable half and the demotion is directly checkable:
  put an executable named `time` on `PATH`, and the prefix form runs it while the bare form still prints `%R`.
  Note what this rules out --- the reserved word does not "take precedence and merely fail to apply `TIMEFORMAT`";
  a different program is running, which is why the variable goes unused.
- **Parentheses rather than braces**, because a brace group is not a subshell and `TIMEFORMAT` would leak into the calling shell, silently reformatting every later `time` in that session.
  Measured: the brace form leaves `TIMEFORMAT=%R` set afterwards, the paren form leaves it unset.
- **`2>&1` is load-bearing**, since `time` writes to stderr.
  With it, `| tee` captured `0.202`;
  without it, `tee` captured an empty file.
- **Both streams discarded, and a failure still announced.**
  The construct writes to stderr, so a timed command that warns on stderr interleaves its warnings with the elapsed figures and the spread stops being readable --- measured, a `stderr warning` line landed above every timing line until `2>/dev/null` was added.
  But discarding both streams leaves nothing to distinguish a fast command from one that never ran: measured, a nonexistent command reported `0.007 / 0.003 / 0.003`, a tight and entirely plausible spread.
  That is this section's own thesis inverted --- a reading that cannot return false --- and it is the live case here, since `/usr/bin/time` is absent from this corpus's own containers, so the shell reports 127.
  Hence the `|| echo`: silent on success, and on failure it prints the exit status under the figure.

Read `uptime` first, but do not stop there.
Its figures are 1-, 5- and 15-minute *decaying* averages, so a burst that inflated
the run you care about can be gone from the 1-minute figure by the time you look,
and a high reading persists for minutes after the load has cleared.
A low number therefore does not clear the run, and a high one does not tell you
the run overlapped it.

So re-run the timed command several times and report the **spread**.
That is what settles it, because it measures the interval you actually care about
rather than a decaying average over a window you did not choose.
A reading you cannot reproduce is not a measurement of the code, and a spread that
spans an order of magnitude names its own cause.

**A timing assertion written as a regression guard is the same exposure, and the sections above answer it** --- they are about exactly this, a busy machine distorting a timed reading in either direction.
What those sections do not separate, and what a session that has just learned its own machine was loaded most needs, is **which question the assertion asks**.

A **regression bound** asks whether the code got slower.
It compares against a figure chosen earlier, so it is the case those sections govern, and widening it under load is the wrong repair --- [`hooks/test-no-unauthorized-merge.py`](../../hooks/test-no-unauthorized-merge.py) states why in its own comment: "Any bound tight enough to catch a regression sits inside that spread, so it goes red on PRs that never touched this hook, which is how a gating check stops being read."
`process_time` is the repair there, and the section above measures it at 3.96--4.31x under load against `perf_counter`'s 2.18--4.58x --- reproducible across machines and load rather than immune to either.

A **watchdog** asks whether the code finishes at all, and that is a question about elapsed time by construction, so it stays wall-clock.
This repo's own catastrophic-backtracking checker is exactly that shape: [`scripts/check_regex_patterns.py`](../../scripts/check_regex_patterns.py) arms `signal.setitimer(signal.ITIMER_REAL, timeout)` against a `DEFAULT_TIMEOUT` of 0.25 seconds, with a thread-join fallback, and `validate.yml` gates on it.
A backtracking probe is therefore not the exception that proves a `process_time` rule.
It is a **second** exception, and it needs its own reason rather than the blocking one's, which does not reach it: that carve-out is stated as "keep a wall-clock ceiling only where the measured code can actually block", and its rationale is that "the one thing CPU time cannot see is a span that blocks on I/O instead of burning cycles".
A runaway regex burns cycles, so CPU time sees it perfectly well and the blocking carve-out excludes it by construction.
What justifies wall-clock here is different and narrower, and it is not availability: a CPU-time interval timer interrupts a runaway regex perfectly well (`ITIMER_VIRTUAL` fires on the same catastrophic pattern in 0.253s against `ITIMER_REAL`'s 0.250s, measured), so the choice is not forced by what exists.
It is forced by what is being budgeted.
A watchdog spends a **termination budget**, which is a real-time quantity by definition --- the question it answers is "has this taken too long", and too long is measured on the clock the caller is waiting on.

So ask which question the assertion asks before reaching for either repair.
The `< 1.0s` probe that prompted this entry was a *regression guard shaped like a watchdog*, which is why it was ambiguous and why it could flake.

- **Do:** read the load average before reporting a timing observation as a finding.
- **Do:** re-run a timed command several times and report the spread, so a reading that cannot be reproduced is visible as one.
- **Do:** reap your own background runs before timing anything, since they are the likeliest cause of the load you are about to measure through.
- **Do:** ask whether a timing assertion is a regression bound or a watchdog before repairing it --- the first wants `process_time`, the second stays wall-clock.
- **Don't:** treat a stopwatch reading as evidence about the code merely because it was measured rather than guessed.
- **Don't:** assume a fast-moving session is running on an idle machine --- it is the session most likely to have loaded it.

(Recorded 2026-09-03 from
[ai-config#3059](https://github.com/Morrison-Lab/ai-config/issues/3059), during a
nine-round adversarial hook iteration.
That session's PR also carried a `< 1.0s` wall-clock assertion as a
backtracking regression guard, which under the same load could have flaked ---
the case the paragraph on regression guards above answers, and the reason it
answers it with `process_time` rather than with a wider bound.)

### A REPEATED measurement is not a CONTROLLED one

The section above governs the one-off reading and names the load's likeliest source.
This governs what happens **next**, when you disbelieve the reading and run it again --- and it is the step at which a flake gets promoted to a regression, because repetition is the one check that cannot detect sustained load.

When the same result comes back a second and a third time, the failure reads as settled: it reproduces, so it is deterministic, so the change in the working tree caused it.
That inference is wrong, and it is wrong in a way repetition can never expose.
Re-running holds the tree constant, which is what makes it feel like a control --- and it holds the **confounder** constant with exactly the same fidelity.
A busy machine does not stop being busy between two consecutive runs.

So the section above's remedy of re-running and reporting the spread is necessary and not sufficient.
A wide spread does establish that the machine is the variable, as that section's own 0.59s-to-8.0s re-run shows.
A *narrow* one establishes nothing, because sustained load can hold every run in a batch at the same wrong value --- and narrowness is the reading most easily mistaken for precision.

The control that repetition imitates is a **clean copy**: apply the same change to a pristine `cp -a` of the tree, run it N times there, and compare.
Tally failures **by name** rather than by count, since the same total twice over says nothing about whether it was the same test both times, and a rotating failure is the signature of load rather than of code.
And run the *unchanged* copy the same N times, so a green run has something to be green against.

- **Do:** reproduce a suspected regression in a pristine copy of the tree before attributing it to the change.
- **Do:** record which test failed, not how many, and read a rotating name as a flake.
- **Do:** read a *narrow* spread across repeated runs as consistent with sustained load, not as evidence against it.
- **Don't:** read three identical results as a control --- consecutive runs share every confounder they were meant to rule out.
- **Don't:** report an attribution from a suite whose assertions include a wall-clock bound until the bound has been ruled out.

See [`algorithmatize-checks.cases.md`](algorithmatize-checks.cases.md), "A repeated measurement is not a controlled one".
