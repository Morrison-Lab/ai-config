# A guard's discharge condition is a second matcher

A reminder or deny guard has a trigger and a discharge.
These rules cover anchoring the discharge as carefully as the trigger,
and the ways your own command's shape decides whether it fires.

Split out of [`algorithmatize-checks.md`](algorithmatize-checks.md) (ai-config#6821); read that fragment for the rule these apply.

## A reminder guard's discharge condition is a second matcher, and its failure is silence

[`validate-instruments.md`](validate-instruments.md) tests a guard's *fire* condition: does the matcher catch
the reported input, and does a benign mention pass through as a negative case.

**A discharge scoped by file path cannot separate the obligation from adjacent
routine work that touches the same paths, and in the guard's own home repo that
routine work is everywhere.**

- **Do:** test a reminder guard's discharge against a benign, unrelated edit in
  its own home repo, as a negative case alongside the fire-condition tests.
- **Do:** scope a load-bearing discharge to the artifact the obligation
  actually produces (a `hooks/`/CI path, an explicit signal), not to a path
  prefix the home repo edits routinely.
- **Don't:** treat a write to a broad path prefix as proof the obligation was
  met --- in the home repo that prefix matches almost every edit.
- **Don't:** read a reminder's silence as evidence the obligation is being met;
  an over-broad discharge produces the same silence as a repo full of compliant
  sessions.

## Anchor the discharge as carefully as the trigger --- the discharge is the more expensive half

A guard built from a transcript scan usually has two matchers: one that decides it should **fire**, and one that decides it is already **discharged**.
The instinct is to spend the care on the trigger, because that is the one whose false positives are visible.
That instinct is backwards.

**A false trigger usually costs one note.
A false discharge costs every remaining warning in the session, always.**
The qualifier is load-bearing, and the case record here breaches it.
A trigger is evaluated per event, so a wrong answer is normally wrong once --- but a trigger that matches *durable* transcript content re-matches on every later turn, which is why `no-unshipped-commit.py` fired permanently rather than once until that shape was fixed.
So the asymmetry is not that a trigger cannot fire forever.
It is that a discharge fires forever *by design*: it is the matcher whose whole job is to set state, so a wrong answer there is unrecoverable rather than merely repeated.
The discharge sets that *state*: once something in the transcript looks like the check was run, the guard is silent from then on, and its silence is indistinguishable from compliance.
That is the failure [`deterministic-tools`](../principles/deterministic-tools.md) warns about --- an instrument that has stopped measuring reports the same thing as an instrument reporting all-clear.

Measured 2026-08-20 on [ai-config#1749](https://github.com/Morrison-Lab/ai-config/pull/1749).
**The state described below is that PR's first draft, not its current head and not anything `main` carries.**
The draft anchored its trigger to a command position and carried a docstring paragraph explaining why --- this corpus quotes `gh pr create` constantly, so a substring matcher would fire on every reply citing the rule.
Its discharge, in the same file, was a bare substring search:

```
echo 'run gh pr list first'                     discharged=True
git commit -m 'mention gh pr view here'         discharged=True
heredoc body containing gh pr list --repo o/r   discharged=True
```

The reviewer's sharpest observation was that the hook's own reminder text names `gh pr list --repo <owner>/<repo>` --- so the guard told the user to run the command that would have disarmed it.

**That draft's bug is fixed, and the timing is the point rather than a caveat.**
`ca4a5651` added heredoc stripping at 09:57 PDT and `911f0ea8` anchored the discharge at 11:40 PDT, both on #1749's own branch.
Its head now reads `RX_DISCHARGE.search(strip_heredocs(text))`, so none of the three lines above still evaluates `True` there.
This section's first commit landed at 11:48 PDT --- **eight minutes after** the anchoring fix --- so the example was already historical when it was first written, and saying otherwise took three review rounds to catch.
Keep it as a worked example anyway: the discharge really was a bare substring search, the reviewer really did find it, and a bug fixed within the hour is still the bug this section is about.
What is not safe is the present tense.

**Command-position anchoring is not sufficient on its own, because a heredoc body is full of line starts.**
`^` matches inside quoted prose, so a fenced reproduction block in a PR comment satisfies the anchor.
`hooks/no-unshipped-commit.py` had exactly this shape, and fired permanently once a heredoc quoted a commit command ([#1775](https://github.com/Morrison-Lab/ai-config/issues/1775)).
That one is fixed: [#1807](https://github.com/Morrison-Lab/ai-config/pull/1807) merged 2026-08-21 and added `strip_quoted`, which **drops** a heredoc body written by `cat`/`tee` into a redirect before the trigger scans it --- distinct from `mask_heredocs` below, which blanks a body while preserving its length and line structure.
The example is kept in the past tense because the shape is the point, and because a present-tense claim about a hook's current behaviour is exactly what goes stale --- as this sentence did, four hours after that PR merged.

**The machinery already exists, which makes this a [`dont-reinvent-wheel`](../principles/dont-reinvent-wheel.md) finding too.**
`hooks/no-unauthorized-merge.py` solved the same problem across six review rounds, and carries `mask_heredocs` plus its `LEAD`/`PERMISSIVE_LEAD` pair for precisely this reason --- [`check-purpose-before-reusing`](check-purpose-before-reusing.md) records the rounds.
Two newer hooks each re-derived a weaker version instead of reusing it.

- **Do:** apply the same anchoring and the same heredoc masking to every matcher in a guard, including the discharge.
- **Do:** reuse `no-unauthorized-merge.py`'s masking rather than re-deriving it, and say so when you deliberately do not.
- **Do:** test the discharge against prose that quotes it, exactly as the trigger is tested.
- **Don't:** reason about the trigger's self-reference trap and leave its sibling unexamined --- writing the paragraph is what makes the omission feel handled.
- **Don't:** treat a command-position anchor as covering quoted text;
  strip heredoc bodies first.

**When every candidate discharge is satisfiable by typing the right characters, ship the guard with no discharge at all.**
The section above assumes the discharge can be anchored well enough to be sound, and asks for the same care the trigger gets.
Some obligations have no such matcher.
The design question there is whether to write a discharge at all.

The recognizable case is an obligation to have **derived** something, where every observable trace of the derivation is a string.
A guard warning that a required status-check context was set without deriving it from the default branch has no honest discharge: a run-jobs read names no branch, so it cannot show which branch was consulted;
`gh run list --branch <name>` accepts any branch, so its presence proves only that a branch was named;
and any transcript scan for the derived context string is satisfied by typing that string in a comment.
Each candidate is a check the obligation's own subject can write by hand, so it fails open in [`fail-fast`](../principles/fail-fast.md)'s sense --- "a precondition that can never fire is indistinguishable from one that fires correctly and finds nothing".

A guard with no discharge warns every time.
That is a real cost and it is the *right* one for a warning-only guard, because the alternative is not a quieter guard but a silent one --- and by the argument above, silence is indistinguishable from compliance.
The asymmetry decides it: a repeated warning is visible and annoying, while a typable discharge is invisible and permanent.
Note the boundary with the reminder-guard pattern, which does need a discharge because its obligation (run UMS, post a review) leaves a durable artifact a scan can anchor to.
The distinction is whether the obligation's satisfaction is *observable outside the transcript*, not whether the guard is a reminder.

- **Do:** enumerate the candidate discharges explicitly, and say in the guard which ones were rejected and why.
- **Do:** ship no discharge when every candidate is satisfiable by typing, and keep the guard warning-only so the cost stays a note rather than a block.
- **Don't:** add a weak discharge to reduce noise --- it converts a visible cost into an invisible one.
- **Don't:** read "this guard has no discharge" as an unfinished design;
  for an obligation with no artifact outside the transcript, it is the design.

(ai-config#3039 proposes such a guard, on ruleset and branch-protection writes.
Read as of 2026-09-03, its filed body carries a discharge this section would reject: the guard fires only when the transcript contains no default-branch job-name derivation, given as `gh run list ... --branch <default>` followed by `actions/runs/<id>/jobs`, "or an equivalent".
Both halves are strings a session can type, and neither names a workflow definition or the branch a run's job names came from, so the pair is the third candidate above wearing two commands.
The issue is open and no hook file exists on `main`, so this section is the argument that its discharge should be dropped rather than a description of a shipped file;
a comment recording that argument was posted on the issue on 2026-09-03.)

**A third component neither matcher covers: the WINDOW the scan runs over, and
where its lower bound sits.**
The trigger and the discharge above are both *matchers* --- questions about
whether a record is the kind of thing being looked for.
A guard that asks "has anything happened **since** X" carries a third thing,
which is the choice of X.
It is not a pattern, so neither of the rules above fires on it, and it is
usually one line: a `max`, an index, a `baseline =`.

The failure is that X gets chosen as **the most recent event of one kind**,
when what it has to be is the **maximum over every event that can start the
thing being guarded**.
Those two agree on the sequence you have in mind while writing the guard,
which is why the line reads as obviously correct, and they come apart exactly
when a second instance of the guarded thing begins after the last event of the
chosen kind.

Note which way it fails, because it is the discharging direction and it is
*inverted* rather than merely weakened: the guard is silent for the whole
interval in which its condition is true, and fires once that condition has
become false.
A guard that fires late is worse than one that never fires at all, since it
goes on producing output often enough to look alive, and a correctly-timed
silence is indistinguishable from this one.

- **Do:** write the lower bound as a `max` over every event kind that can put
  the guarded thing in flight, and say in the code why each kind is in that
  set.
- **Do:** trace the guard by hand over the *standard* sequence its subject
  actually performs, not over the incident that prompted it --- the incident
  is the sequence whatever bound you chose already handles.
- **Do:** ask of any late-firing guard whether its bound excludes a starter,
  rather than whether its matcher is too narrow.
- **Don't:** take the most recent event of one kind as "since when", however
  obviously that kind is the relevant one.
- **Don't:** read a guard's own docstring statement of its decidable condition
  as independent evidence --- the specification is where this defect is
  usually written down first, and the code then implements it faithfully.

(Measured 2026-09-17 on
[ai-config#3692](https://github.com/Morrison-Lab/ai-config/pull/3692),
`hooks/no-clean-stop-with-live-agent.py` --- a `Stop` guard that blocks a clean
stopping-point declaration made while a dispatched subagent is still live.
At `79363d7a` its bound read
`baseline = notification if notification >= 0 else dispatch`, so any dispatch
later than the last notification was discarded.
On this corpus's own standard sidecar shape --- dispatch, read the result,
check liveness, dispatch a sidecar, declare clean --- the sidecar has never
notified, so the liveness check taken *before* it still cleared the bound and
the guard stayed quiet while that agent ran.
It would then fire once the sidecar finally notified, which is after the moment
it exists to catch.
The docstring stated the same bound in prose --- "a liveness check taken AFTER
the last notification" --- so the implementation was faithful to a
specification that was itself wrong, and reading the two against each other
could not have found it.
An `adversarial-reviewer` dispatch did;
`f947dc94` changed the bound to `max(notification, dispatch)` and rewrote the
stated condition to match.
Both revisions were read directly, and the three `Do`s and the first `Don't`
follow from that pair.
That a late-firing guard is worse than an absent one is inferred rather than
measured, and rests on
[`deterministic-tools`](../principles/deterministic-tools.md)'s argument that
an instrument which has stopped measuring reports what an all-clear reports.)

## Your own command's shape is part of a transcript-read discharge condition

The section above is the guard author's side of a discharge: does the matcher separate the obligation from prose that merely quotes it?
This is the **subject's** side.
[`pr-on-claim`](pr-on-claim.md) already states it for one hook --- run the `requested_reviewers` POST as the sole or last command, and pipe it nowhere --- and what follows generalizes that from one hook to every transcript-read guard, because the reason it holds there has nothing to do with that hook.

A guard that reads the transcript sees the text of your command and the text of its output.
It cannot see the effect the command had.
So an ordinary formatting choice can destroy the evidence while the action itself succeeds perfectly, and the two outcomes are indistinguishable from where you are sitting: the thing you wanted happened, and the guard fired anyway.
The reliable tell is that the first conclusion is always *the guard is broken*, because the action visibly worked.

Two shapes, measured in one session, and they break different things:

- `gh pr view --json state` narrowed with `--jq` to pretty-print flattened `"state":"MERGED"` into `state=MERGED`, so the hook's terminal-state discharge regex, written against the JSON, could not match.
  What the guard reads is the output's **spelling**, and reshaping it is what destroys the record.
- A `requested_reviewers` POST written as `... ; echo rc=$?` and as `... | head` moved out of last-command position, so its exit status could no longer be attributed to it.
  What that guard needs there is the **position**, which is what makes the status attributable.

The distinction decides the remedy, and getting it wrong forbids the right shape.
`pr-on-claim` recommends narrowing that POST's response "with a flag on the POST itself rather than a downstream pipe".
That is safe, and the reason is worth stating rather than assuming: the same hook does read the request's body --- a `"status":4xx` shape marks a failed request --- but a genuinely failed `gh api` also exits non-zero, so a projection cannot manufacture a false success by itself.
The `gh pr view` above had no such second signal *for the fact in question*.
Exit status distinguishes a failed read from a successful one and cannot distinguish MERGED from OPEN, so the terminal state has exactly one reader --- a regex written against the JSON spelling, which `--jq` rewrote.

So ask what the guard reads, and expect the answer to name more than one thing.
`no-unreviewed-pr.py` consults the output's text, the command's position, and its exit status, all three in one discharge, which is why "the position is what matters here" is not a licence to reshape the body.

What the two shapes share is the moment.
`--jq`, a trailing `echo`, and a pipe are each applied for readability, while composing the command, with no thought of the guard --- and each is applied to the very thing that was going to serve as the record.
So the rule is about *which* commands get formatted rather than about formatting in general: a command that carries discharge evidence gets run bare, alone, and unchained, and the tidying goes on a separate follow-up call.

**The mirror is a check reading a different artifact, and that failure has nothing to do with the subject's command.**
The same session ran a CI-gate checker against the committed head while the fix sat uncommitted in the working tree.
The checker was right, and the first conclusion was again that it was broken.
That is [`verify-the-right-artifact`](verify-the-right-artifact.md)'s working-directory shape pointed the other way: there a stale checkout stands in for the authoritative revision, and here the authoritative revision stands in for the uncommitted change.
That fragment covers only the first direction today ([#3130](https://github.com/Morrison-Lab/ai-config/issues/3130)), so this is adjacent to it rather than owned by it --- and it is still not this section's subject, since no command shape is involved.
It is named here only because it wears the same disguise: an action that visibly worked, and a check that says it did not.
Committing costs one command and settles it.

- **Do:** run a discharge-relevant command alone and unchained, so the transcript carries its result verbatim.
- **Do:** ask what the guard reads --- the output's text, the command's position, its exit status --- and expect more than one of those to matter at once.
- **Do:** tidy or reshape that output in a separate call afterwards, when you want it readable.
- **Do:** ask whether a disagreeing check is reading the artifact you changed, before diagnosing the check.
- **Don't:** reshape the output of a command whose *text* is the evidence --- `--jq`, a downstream pipe, a formatting flag --- or chain anything after a command whose *position* is.
- **Don't:** read those as alternatives;
  a single guard can consult all three at once, so establishing that position matters says nothing about whether the body is inert.
- **Don't:** conclude a guard is defective from the fact that the underlying action worked --- the guard measures the record, not the effect.
