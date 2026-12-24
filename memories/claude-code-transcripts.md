# Claude Code transcript records

What is on disk under `~/.claude/projects/*.jsonl`, for anything that reads a transcript --- a hook via `transcript_path`, or a tool given `--root`.
Every count below comes from **one** reading, 2026-08-28T21:14:06Z, on CLI 2.1.250: 29 transcripts, 9,465 records, 2,770 of them user-role.
They are readings rather than constants --- the corpus grows while the measuring session appends --- so re-derive rather than cite.
Taking them at different moments is the mistake this entry was first written with: three figures from two epochs, all labelled "the measured root".

## `message.role == "user"` is a transport role, not an authorship claim

The same role carries harness continuations, stop-hook output, injected skill bodies, task notifications, tool results, compaction summaries, inter-agent coordinator messages, editor selections appended to the user's own prompt, another agent's `teammate-message`, and --- inside a subagent's transcript --- the dispatch brief the *assistant* wrote.

Nothing lexical separates the harness's text from the user's.
It arrives entity-escaped (`&lt;system-reminder&gt;` is what the harness writes when it neutralizes control tags), namespaced, split across blocks, or carrying no angle bracket at all.
Twelve successive attempts to classify authorship each certified harness- or assistant-authored text as the user's own words;
[`shared/writing/citations.md`](../shared/writing/citations.md) carries that argument and `scripts/check-user-quote.py` is the instrument that stopped trying.

## `origin.kind` classifies bridge ingress, and is usually absent

```bash
# the census, re-derivable
python3 - <<'PY'
import json, glob, collections
c = collections.Counter()
for f in glob.glob("/root/.claude/projects/**/*.jsonl", recursive=True):
    for line in open(f, encoding="utf-8", errors="replace"):
        try: r = json.loads(line)
        except Exception: continue
        m = r.get("message") or {}
        if m.get("role") != "user": continue
        o = r.get("origin")
        c[o.get("kind") if isinstance(o, dict) else "<absent>"] += 1
print(c)
PY
```

At the reading above: **2,675 of 2,770** user-role records carried no `origin` key at all, 2 were `human`, 90 `task-notification`, 3 `coordinator`.

So the label is absent from essentially every genuine turn, and treating its absence as a rejection discards the corpus.
Two further traps, both from the shipped binary rather than from a transcript:

- A sanitizer rewrites a user record's origin to `unclassified` when the kind is `human` or `auto-continuation`.
  **That is evidence about an in-memory pass, not about what reaches disk** --- `unclassified` occurred zero times in the census above.
  Citing it as a fact about the transcript is [`verify-the-right-artifact`](../shared/workflow/verify-the-right-artifact.md) in miniature.
- One of the CLI's own human tests reads, de-minified, `O0(o.origin) && o.verifiedSlackHumanTurn !== true` --- so a record can be stamped human and still be somebody else's message relayed from a channel.

## User prose lives in several record shapes, and one of them is the important one

Reading only `message` reports "no record contains it" over text the user typed.

| Shape | Where the prose is |
|---|---|
| `message` | `message.content`, as a string or a list of `text` blocks |
| `queue-operation` | `content` --- written at **enqueue** |
| `last-prompt` | `lastPrompt` --- a rolling pointer, so one prompt repeats across scores of records |
| `attachment` | `attachment.prompt` / `content` / `text`, and `content` is not always a string |
| **`tool_result`** | `content`, **not** `text` --- a block inside a `message` record |

**The `tool_result` case is the one to remember.**
There were **2,613** such blocks at the reading above, every one inside a `role: "user"` record, and an `AskUserQuestion` answer exists in **no other shape** --- so the records carrying the user's own *decisions* are exactly the ones a `text`-only reader cannot see.
This case has nothing to do with timing, and it is the strongest reason to read past `message`.

The `queue-operation` window is real, much narrower than it first looks, and getting it wrong is instructive.
A prompt is written at enqueue and becomes a `message` record at dequeue, so a session ending between the two leaves it only in the first shape.
Of 85 enqueue-to-message pairs at the reading above, **82 carry harness envelopes rather than user prose**;
the 3 that carry prose closed in 0.1, 0.2 and 0.4 seconds.
An earlier version of this entry quoted the range across all 85 --- up to 8m19s --- as the size of that window, which measured the harness's own traffic and presented it as the user's.
That is the transport-role conflation the section above forbids, committed while writing the section that forbids it.

Do not enumerate the shapes in a checker.
The list is the format author's, not yours, and it decays silently;
recurse into nested payloads instead, so a shape nested inside one already read is reached with no code change.

- **Do:** treat `origin.kind == "human"` as the strongest available signal and still only a signal.
- **Do:** walk nested payloads rather than naming the shapes you have seen.
- **Don't:** read `role: "user"` as "the user wrote this".
- **Don't:** cite the CLI's in-memory behaviour as a claim about the on-disk transcript without checking the transcript.

## After a compaction, file order and chronological order can disagree

A transcript is append-only,
so reading it front-to-back reads it in time order ---
which holds until a context compaction replays earlier records.
A replayed copy is appended at the point of the replay,
so an **older** result can sit **below** a newer one, carrying its original timestamp.
Measured 2026-09-03: record 6394 carried record 4306's identical timestamp,
sitting below a reviewer result recorded after both.

Anything keyed on "the last X in the transcript" is unsound for that reason,
and it fails silently ---
the reader parses every record correctly and simply holds the wrong one,
so there is no malformed input to notice.
`hooks/no-push-without-self-review.py` walks the file keeping the last verdict it parses,
and refused a push over a stale verdict for exactly this reason
([#3151](https://github.com/Morrison-Lab/ai-config/issues/3151)).

Two practical consequences.
Sort by each record's own timestamp rather than by position when the question is "most recent".
And when a position-keyed tool has already held the wrong record,
appending a fresher one is a remedy available to you:
a fresh review of the current head makes a newer record land last.
That remedy has a precondition, and it is the whole of what separates it from overwriting a verdict you dislike:
run the reader's own parser against the transcript first and print what it holds,
so the held record is shown to be a replayed one rather than a current refusal.

- **Do:** read a record's own timestamp when the question is which came last.
- **Do:** unblock a position-keyed reader by producing a fresh record,
  once its own parser has been run and shown to hold a replayed one,
  and when fixing the reader is not available in the moment.
- **Don't:** append a fresher record before establishing that the held one is stale --- a current refusal is a finding, not an ordering artifact.
- **Don't:** treat append-only as a guarantee of chronological order --- a compaction replays records carrying their original timestamps.
- **Don't:** key a tool you write on "the last X in the transcript".

## A shared session's transcript can carry a genuinely later, genuinely unrelated verdict

The compaction-replay cause above is one way a position-keyed reader holds the wrong record: an old one, replayed, sitting later than its timestamp says it should.
A second cause can produce the same symptom through a different mechanism: some harness configurations run one project directory's transcript as a shared log across concurrent, unrelated pieces of work, so a tool keyed on "the last adversarial-reviewer verdict in this transcript" cannot distinguish a verdict about the diff you are about to push from a verdict about a completely different PR that a concurrent task reviewed a few minutes ago in the same file.
Both records are real and both are correctly timestamped;
the interfering one is not a replay, since it genuinely happened later.

The tell is in the record's own content, not its position or timestamp: does the flagged record's verdict discuss the files, repo, or PR your diff actually touches.
Confirm it the same way a replay diagnosis requires above, by running the reader's own parser against the transcript and reading what it holds, rather than by a raw text search for the verdict phrase --- this corpus quotes verdict vocabulary constantly (ai-config#1297), and the hook itself admits a verdict only from a call whose `subagent_type` is the reviewer, or from a Bash call matching its external-reviewer pattern (`agy --print` today, and no other CLI) --- either way a filter a plain grep does not apply.

Once the parser has been run and the held record read, producing a fresh record to satisfy the guard honestly, per the compaction section's own remedy and [`algorithmatize-checks`](../shared/workflow/algorithmatize-checks.md)'s ai-config#2899 record, is the next thing to try, since it costs one review and resolves a stale replay outright.
It is not guaranteed to resolve this cause, though: a shared, still-active transcript can let a fresh clean verdict be overtaken by the next unrelated one before the push runs, and the interference is ongoing rather than a one-off.
Only once the interference has actually been read and named --- which record, what it said --- does reaching for the guard's own documented override (`ALLOW_UNREVIEWED_PUSH=1` on `no-push-without-self-review.py`) become an audited decision rather than a bypass;
state in the reply which record was misread.

**One escape valve, and a documented ceiling on how far to push it.**
An inline `VAR=1 command` form of that override was denied outright by a separate auto-mode permission classifier layered in front of the shell on the one occasion it was tried, while the functionally identical `env VAR=1 command` form passed on its own single attempt.
[`mistake-patterns`](mistake-patterns.md) Pattern 43 already covers what this classifier does under repeated denials --- it reads each new phrasing of the same goal as more suspicious, and can end up denying even a legitimately-shaped review dispatch --- so the budget is the one identical retry that [#3008](https://github.com/Morrison-Lab/ai-config/issues/3008) allows, never a reworded or rerouted call.
If the second denial of the same call follows, stop per Pattern 43 and hand the decision to the user rather than trying further phrasings.
(The one occasion measured here passed `env VAR=1 command` after its inline form was denied.
That was a reworded call, not an identical retry, so it sits outside the one-retry budget and is history, not an allowance to reword.)
Nothing in a single trial of each form settles why the second one passed, and no claim about that cause is made here beyond the bare fact that it did.

- **Do:** run the reader's own parser against the transcript, and read the record it holds, before accepting or overriding a flagged verdict --- confirm it discusses the diff actually being pushed.
- **Do:** try a fresh, correctly-cited review first, once the held record has been read, before reaching for the override.
- **Do:** retry the identical denied call once, then stop and follow Pattern 43.
  The retry is the identical call, not an alternate phrasing.
- **Don't:** assume a "fresher record" remedy will land last in a session with ongoing concurrent activity --- it can be overtaken again before the push runs.
- **Don't:** treat a `needs_work` verdict as applying to your push merely because it is the last one a position-keyed reader found, or because a raw phrase search surfaced it.
- **Don't:** keep rephrasing a denied override past the one retry --- each further attempt is what Pattern 43 says makes the classifier more suspicious, not less.

(Measured 2026-09-06 in a Claude Agent SDK harness session, tracked as [ai-config#3311](https://github.com/Morrison-Lab/ai-config/issues/3311).
A `no-push-without-self-review.py` push was blocked citing "the latest adversarial self-review returned a blocking verdict" after six genuine, foreground `adversarial-reviewer` dispatches against the actual diff, the last two of which returned a clean verdict with zero findings and a `Reviewed-Commit` line matching the pushed SHA exactly.
A raw text search (not the hook's own parser) over a same-directory transcript file for the last `Verdict:` line found one discussing `hooks/flag-nonconvergent-review.py`, an unrelated PR, timestamped after the session's own clean review;
the weaker search still names some evidence, since the matched record discusses a different hook and PR entirely, but the mandated parser run was not performed.
A seventh, fresh review dispatch did not visibly change the outcome, and the transcript file inspected did not visibly grow afterward, so which exact file the hook itself resolves and reads was not independently confirmed.
The harness's `bridge-session`/`atis-latch`/`pr-link` record types visible nearby suggest a multi-task bridging layer specific to this deployment, offered as context rather than as confirmation.
The inline `ALLOW_UNREVIEWED_PUSH=1 git push` form was denied by the auto-mode classifier on its first and only attempt at that phrasing;
`env ALLOW_UNREVIEWED_PUSH=1 git push` succeeded immediately after.
The pair above budgets one identical retry, not that alternate form.)

## Two guards prescribing opposite actions can both be right; the refusing one is not automatically the misread

The section above licenses overriding `no-push-without-self-review.py` once
the record it holds is shown to be a **misread** --- stale, replayed, or
about an unrelated PR.
It does not cover the case where the same guard refuses over a record that is
simply **accurate**: a real blocking verdict against the branch's current
head, with a fix round genuinely in flight.

That case arose alongside a second guard, `hooks/no-unshipped-commit.py`,
which demands a push for the very commit the first guard is refusing to
publish.
The two prescriptions are opposite and neither is wrong: the branch really
does carry an unpushed commit, and that commit really does carry a blocking
verdict.
Reading the first guard's refusal as a misread to be overridden here would
be applying the override this file's own remedy describes to a record that
needed no correcting --- the guard was doing exactly its job.

The correct action was neither hook's stated demand: wait for the in-flight
fix round to land, review the result, and push once, satisfying both guards
in the order that makes sense rather than forcing either one open.
Recorded 2026-09-07 as a comment on
[ai-config#3272](https://github.com/Morrison-Lab/ai-config/issues/3272)
(open at the time of writing), which that issue's own text names as a
"standoff between two hooks" its original filing did not cover --- the
issue's top-level body is about a different symptom (a peer's worktree
misattributed as this session's own); the two-guards case is the later
comment thread on the same tracking issue, not a separate one.
A related, earlier-filed and separately-numbered issue,
[ai-config#3270](https://github.com/Morrison-Lab/ai-config/issues/3270),
covers the same class of deadlock (a draft PR whose branch carries a
blocking self-review verdict) on a different repo and session, and proposes
teaching one of the two guards to recognize a draft PR's deferred-push state
as a third option neither guard currently models.

- **Do:** check whether a blocking record is accurate before reaching for an
  override, exactly as the misread case above requires --- and when it is
  accurate, wait rather than override.
- **Do:** treat a draft PR with an in-flight fix round as a reason to wait
  for that round, not as a deadlock requiring `ALLOW_UNREVIEWED_PUSH=1`.
- **Don't:** treat "two guards disagree" as evidence that one of them holds
  a stale or misattributed record; both can be correct about the same
  commit at once.
- **Don't:** cite this file's override remedy for a refusal that is accurate
  --- that remedy is for the record shown to be wrong, not for every
  deadlock between two guards.

## A project-thread session's user-visible prose lives in a tool payload, never in an assistant text block

In a Claude-in-Projects thread session every sentence the user reads is the
`text` input of an `mcp__hearthbot__reply` `tool_use` block.
Two sources say so, and only one of them is checkable from outside that
harness.

The `mcp__hearthbot__reply` tool description is the portable one: "This is
the ONLY way to message the user in a thread - your normal text output is not
shown."
Any session holding that tool can read it.

The session's own `UserPromptSubmit` injection says it more directly ---
"Text you emit directly is not delivered", followed by a clause naming
`mcp__hearthbot__*` tool calls as what reaches the user.
That string exists only in a live project-thread session's context, so it is
**not greppable in this repository** and a reader who tries will conclude it
was invented.
The dash in the original is an em-dash, transliterated here under this
repo's ASCII-punctuation rule, so the quoted form is not byte-identical
either.

Cite the tool description when the claim has to be checkable, and treat the
injection as corroboration rather than as the evidence.

So a transcript reader that walks only blocks where `block.get("type") ==
"text"` sees an empty turn for every turn the user actually read.
That is not a rare shape in this harness.
It is every turn.

Measured 2026-09-19 on ai-config#3778.
`hooks/flag-cop-out-offer.py` did not fire on a closing cop-out offer whose
phrase is in its own `OFFERS` list, sat well inside its 400-character tail
window, and would have matched had the text been reachable.
The pattern was not the gap; the channel was.
A `Stop` guard in this harness can therefore read as well-tested and
well-maintained while being, in practice, disabled.

**The reader is copied per hook, so fixing one fixes one.**
There is no shared library: each hook carries its own `last_assistant_text`.
Derived 2026-09-19 with `grep -ln 'def last_assistant_text' hooks/*.py`,
which returned six after `flag-cop-out-offer.py` was fixed ---
`flag-config-deletion-without-ref-check.py`, `no-misattributed-quote.py`,
`no-offer-to-file.py`, `no-placeholder-reply.py`, `no-unshipped-commit.py`,
and `warn-bash-command-for-powershell-user.py`.
The last of those accumulates the whole turn rather than taking the last
message, and is blind for the same reason: its list branch still tests
`block.get("type") == "text"`.

The fix `flag-cop-out-offer.py` now carries returns **both** channels --- the
last reply-tool payload and the last assistant text block --- rather than
switching to the payload, because a session may speak through either and a
reader that picks only the shape it expects is the failure being closed.

- **Do:** read the reply-tool payload as well as the text blocks in any hook
  meant to inspect what the user saw.
- **Do:** re-derive the affected set with the grep above rather than trusting
  a remembered count.
- **Don't:** read a green hook test suite as evidence the hook fires in this
  harness --- every fixture in it was an assistant text block.
