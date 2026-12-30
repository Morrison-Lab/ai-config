# Do not state a claim and then retract it

Lead with what is true, and do not present a model or claim that a later sentence retracts or replaces.
This repository calls such a passage a "rug-pull".

psw holds the rule: [Lead with what is true](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#lead-with-what-is-true).
Read that section for the common forms, the fix by reordering, and the one case where a wrong model comes first.
Treat its common forms as a prompt to check the structure, not as banned strings.

This file holds only what an agent needs in addition.

## Why it passes every check this corpus has

A fact-check confirms each sentence is accurate.
A read-through confirms the paragraph flows.
Neither inspects the thing the rug-pull actually costs: the model the reader
built while reading the first half, and had to discard reading the second.
No existing check in this corpus --- [`fact-check-prose`](fact-check-prose.md),
[`ai-tells`](ai-tells.md), [`plain-prose`](plain-prose.md) --- looks at
*order* across sentences the way this rule has to.

## Why it survives self-review

An agent often learns the simple version first and the correction second, and its draft retraces that path.
The draft is autobiography, not exposition: an honest account of the author's path, so it reads as complete to its author.
Ask whose model the first sentence states.
When the reader already holds it and the passage exists to correct it, stating it first is right.
When it is only your own first draft, reorder the passage.

## What to write instead

- **Do:** lead with what the software, method, or system actually does or
  is, in full, before presenting an idealization, a prior approach, or
  planned work as an alternative.
- **Do:** write the alternative as an extension or as future work, not as a
  correction to something just asserted.
- **Do:** present a wrong model first when the **reader** is known to hold
  it already and the passage exists to correct that belief.
- **Don't:** narrate the order facts were discovered in as though it were
  the right order to present them --- the reader did not make that journey
  and does not need to retrace it.
- **Don't:** soften a rug-pull's retraction sentence; reorder instead, so
  there is nothing left to soften.

## Give a proposal the right tense at its first mention

A plan told in the past tense ("extracted into a shared module") reads as finished work.
Saying three paragraphs later that it is only proposed does not repair that, because the reader has already used the wrong fact ([#3644](https://github.com/Morrison-Lab/ai-config/issues/3644)).

- **Do:** write "would extract" or "proposed" in the first sentence that mentions the change.
- **Don't:** keep the past tense and add a note further down.

## Put a prerequisite before the steps it gates

This is the same defect as a rug-pull: the order of the text follows the order the author learned the facts in, not the order the reader uses them.
psw holds the rule: [Put a list of three or more phrases in bullet points](https://morrison-lab.github.io/psw/chapters/conciseness.html#put-lists-in-bullet-points), which says to write a step that must come first above the list, and to reorder a relayed report's steps.
Read that section for the rule and its example.

The case that prompted it: Ezra, 2026-12-07, on a reply that listed PRs to merge and then said to merge another PR first, in a paragraph below the list:
"why didn't you put this paragraph before the previous one?"

- **Do:** write the prerequisite above the list, as in "Merge the macros PR first, then:" followed by the list.
- **Don't:** add "merge X first" or "before any of these" as a note under a list, or copy a relayed report's order unchanged.

[`hooks/no-trailing-prerequisite-in-chat.py`](../../hooks/no-trailing-prerequisite-in-chat.py) denies a chat post whose prose after its last list item states a prerequisite.

## The same failure stretched across revisions: a persisted comment narrating its own edit history

psw's "Lead with what is true" section ends with the rule for a revised comment.
This section gives the reasons and the cases.

Everything above is about order **within one passage**, read once.
The identical failure recurs across **revisions of one persisted artifact**
--- a Word review comment, a PR reply --- edited in place over successive
builds, where each rewrite narrates what changed instead of stating what is
now true: "Confirmed by the author: the manuscript's intervals use the
naive variance, and this comment no longer asks a question," or
"Withdrawing part of an earlier note here, which claimed..."

The diagnosis is the same one this fragment already gives for the
single-passage case: it is autobiography, not exposition.
The rewrite narrates the comment's own path from question to resolution,
which reads as a complete and honest account to whoever wrote it and is
exactly the wrong content for whoever reads the comment now.
A reader opening a comment thread wants its current state, not a changelog
of the comment itself --- the intervening builds are not information they
need to retrace.

This is the third site this exact principle has landed on, and naming the
other two is more useful than restating the argument a third time.
[`verify-comparisons`](../workflow/verify-comparisons.md)'s
paragraph on re-reading a description each round gives the same remedy for a
PR body: organize around invariants and an append-only history rather than
around how the change currently works, because a body describing the
mechanism goes stale on every round while one recording present state does
not.
[`ums`](../../skills/ums/SKILL.md)'s anti-patterns list the mirror case for
a memory entry: "patching a sentence the entry's point does not need, round
after round," where the fix is to delete the narrating prose rather than
repair it.
A Word comment and a PR reply are the same shape again --- a persisted
artifact edited across time --- so the remedy carries over unchanged.

Two forms discharge it, matching what each surface allows.
Where the surface supports a reply (a PR comment thread, a review-comment
reply chain), **reply to the earlier comment as a new one** rather than
overwriting it --- the append-only form, which is what the PR-body section
above recommends where restructuring is possible at all.
Where the surface has no reply and only an editable body (a Word comment
tied to a document range), **overwrite it with the present fact and drop
the history** --- state what is now true, with no sentence describing what
the comment used to say or how it changed.

- **Do:** reply to an existing comment as a new comment when the surface
  supports it, rather than rewriting the original in place.
- **Do:** when only in-place editing is available, replace the comment's
  text with the present fact and nothing else.
- **Don't:** write a rewritten comment that narrates its own edit history
  ("no longer asks a question," "withdrawing part of an earlier note") ---
  that is this fragment's rug-pull, persisted across revisions instead of
  compressed into one passage.
- **Don't:** treat this as specific to Word comments; the same rule covers
  a PR review reply and any other persisted, editable annotation.

(User directive, 2026-09-09, reviewing a manuscript supplement: "please stop
including unnecessary past-version-referential comments like 'Confirmed by
the author: the manuscript's intervals use the naive variance, and this
comment no longer asks a question.'
either reply to the previous comment instead of overwriting it, or just
forget the past and just focus on the present and future."
The comments being edited in place, across successive builds, each carried a
line narrating what had just changed in the comment itself.)

(User directive, 2026-09-09, reviewing a manuscript supplement: "apply this
principle throughout your edits to the manuscript files; minimize
'rug-pulls' like the one you had written."
The specific instance: a section on multiple-biomarker likelihoods presented
the idealized joint factorization first, with its equation, and only then
said the released software (v1.4.1) computes something else --- a composite
likelihood.
Every sentence was accurate; the structure still built a model for the
reader to discard, and buried what the software does behind what it does
not do.
The user's diagnosis named the general failure directly: "what you did was
an example of not keeping the prose as simple and straightforward as
possible."
The fix led with v1.4.1's actual composite likelihood, written out in full,
and presented the joint estimator afterward as development-version,
in-progress work.)
