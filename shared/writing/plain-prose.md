# Write plain, direct prose

Write all prose in a plain, direct style.
This applies to everything that a person or another agent reads:

- published text, such as docs, READMEs, release notes, and emails;
- PR, issue, and commit text, reviews, and code comments;
- chat replies, progress posts, checklists, and decision cards;
- messages between threads, prompts for subagents, and rule files such as this one.

Apply it to your own drafts by default, not only when asked.
Ezra, 2026-12-29 ([#7750](https://github.com/Morrison-Lab/ai-config/issues/7750)): "should we make it a rule to always follow psw guidance even in internal communications".

psw, the lab's [Principles of Scientific Writing](https://morrison-lab.github.io/psw/), holds the rules, and it wins where this file disagrees with it.
Read these sections before you write or review prose:

- **Words:**
  [Prefer Old English words](https://morrison-lab.github.io/psw/chapters/word-choice.html#prefer-old-english-words),
  [Minimize unnecessary jargon](https://morrison-lab.github.io/psw/chapters/word-choice.html#minimize-unnecessary-jargon),
  [Avoid vague and metaphorical language](https://morrison-lab.github.io/psw/chapters/word-choice.html#avoid-vague-and-metaphorical-language) (idioms and money words),
  [Use literal language](https://morrison-lab.github.io/psw/chapters/inclusive-writing.html#use-literal-language) (a table of idioms with literal wordings),
  and [Say which thing](https://morrison-lab.github.io/psw/chapters/word-choice.html#say-which-thing).
- **Sentences:**
  [Common ways to improve conciseness](https://morrison-lab.github.io/psw/chapters/conciseness.html#common-ways-to-improve-conciseness) (filler),
  [Limit complex sentence structures](https://morrison-lab.github.io/psw/chapters/conciseness.html#limit-complex-sentence-structures) (subordinate clauses),
  [Write in the active voice](https://morrison-lab.github.io/psw/chapters/conciseness.html#write-in-the-active-voice),
  [Lead with the subject](https://morrison-lab.github.io/psw/chapters/conciseness.html#lead-with-the-subject),
  [Make the actor the subject, not a clause](https://morrison-lab.github.io/psw/chapters/conciseness.html#make-the-actor-the-subject-not-a-clause),
  [Put one idea in each sentence](https://morrison-lab.github.io/psw/chapters/inclusive-writing.html#put-one-idea-in-each-sentence),
  [Start a sentence from what the reader already knows](https://morrison-lab.github.io/psw/chapters/conciseness.html#start-a-sentence-from-what-the-reader-already-knows),
  [Demonstrative pronouns](https://morrison-lab.github.io/psw/chapters/grammar.html#demonstrative-pronouns),
  [Do not omit relative pronouns](https://morrison-lab.github.io/psw/chapters/grammar.html#do-not-omit-relative-pronouns),
  and [Avoid garden-path sentences](https://morrison-lab.github.io/psw/chapters/grammar.html#avoid-garden-path-sentences).
- **Passages:**
  [Follow an abstract statement with an example](https://morrison-lab.github.io/psw/chapters/word-choice.html#follow-an-abstract-statement-with-an-example),
  [Put lists in bullet points](https://morrison-lab.github.io/psw/chapters/conciseness.html#put-lists-in-bullet-points),
  [Settle each question you raise](https://morrison-lab.github.io/psw/chapters/software-text.html#settle-each-question-you-raise),
  and [Writing for every reader](https://morrison-lab.github.io/psw/chapters/inclusive-writing.html).

Proposed limits (the agent's, not Ezra's words):

- Quoted words stay as they were written.
- A line that a tool reads, such as an `Intake:` line, keeps the format that the tool needs.
- psw's sections about papers, figures, and theorems apply only to those.
- A more specific chat rule wins, such as [one sentence to a line](semantic-line-breaks.md#chat-replies).

This file holds only what an agent needs in addition.
See also [`no-rug-pulls`](no-rug-pulls.md): lead with what is actually the case, and do not build a model only to retract it.

## Never swap a technical term for a plain word to avoid defining it

Ezra, 2026-11-20: "never switch to a plain word to avoid needing to define a technical term".
When the idea needs a technical term, use the term and define it, or link its definition.
Write the definition first when none exists yet.

The plain-word preference is for words that carry no technical meaning, such as "utilize" for "use".
The jargon to cut is filler, not a defined term.
A plain stand-in reads easier and says less:
"a set" drops what "a finite set" required, and "a nice curve" says nothing that "a smooth function" does.
A word used in its everyday sense, such as "weight" for heaviness, is not a technical term and needs no definition.
Before you call a word everyday, search the notes sites for a definition of it and of its related forms:
"predict" is the verb for pds's defined term "prediction", so it links there.

[`hooks/no-delete-flagged-term.py`](../../hooks/no-delete-flagged-term.py) denies the case that a tool can see:
an edit that rewords a line where gha's `check-term-links` flags a term, and drops that term.
A term that no lab notes define yet is in no term list, so no check can tell it from a plain word, and that case rests on this rule alone.

- **Do:** keep "smooth function" and link it to its definition, writing one if the notes have none.
- **Don't:** write "a nice curve" because "smooth" has no definition yet, or caption a histogram "bars" because "histogram" would need a link.

## Keep to one subordinate clause per sentence, and join clauses with a conjunction

One dependent (subordinate) clause per sentence is plenty.
Prefer "and", "but", "so", or "or" between two complete thoughts over a subordinate construction.

- **Do:** write "X is fast, but Y is correct".
- **Do:** split a sentence that holds two or more subordinate clauses.
- **Don't:** write "While X is fast, Y is correct".

## Garden-path sentences that start with an "-ing" word

psw's section covers a missing "that" and a dangling opening phrase.
A third common cause is an "-ing" subject followed by a word that is both a plural noun and a verb, such as "needs", "uses", or "fits"
(Ezra, 2026-11-29, on an exam solution in Morrison-Lab/mlg#462).
No deterministic check can tell which of these words a reader will misparse, so this rule rests on review.

- **Do:** write "To compare the two models, we need data that neither model was trained on".
- **Don't:** write "Comparing the two needs data that neither model was trained on", which reads "the two needs" as one noun phrase until "data".

## Check proposed wording before you post it

A wording that you propose in chat or on a decision card is prose that a person is about to approve.
gha's prose checks read it only later, on the pull request.
On 2026-11-12, a thread proposed "the expit" to Ezra without the word "function", although a check knows that rule.
Ezra asked why the thread had not caught it ([#5585](https://github.com/Morrison-Lab/ai-config/issues/5585)).

[`hooks/no-unchecked-proposed-wording.py`](../../hooks/no-unchecked-proposed-wording.py) runs the checks that can judge a passage by itself,
on a block quote after a line that says "Proposed wording:" or "Proposed wording for the title:", and on each block quote in a card's `to_approve`.

- **Do:** put proposed wording in a block quote under "Proposed wording:", in those words, since the hook reads no other lead-in.
- **Don't:** copy older text of a page as a style model for the wording, since that text may break the rule too.

## Reviews and other posted text

The rules cover every text that an agent posts, reviews and review comments included (Ezra, 2026-12-02, on a review comment on Morrison-Lab/lds#3507).
psw's rule for a follow-up review names two states for each earlier finding, fixed and still open.
An agent's review also uses "rebutted".

[`hooks/no-unsettled-question-prose.py`](../../hooks/no-unsettled-question-prose.py) denies the two shapes of an unsettled question that a tool can see in posted text.
[gha#2271](https://github.com/Morrison-Lab/gha/pull/2271) makes gha's `classify-review-verdict.sh` read a CLEAN review that leaves earlier findings unsettled as not clean.
The adversarial reviewer's checklist names the same defect, under "Questions raised and left unsettled".

- **Do:** write "The two earlier findings are fixed: line 12 links its definition, and line 40 names its actor."
- **Don't:** write "Whether the earlier findings are still open is not settled by this review."

## Check every prose edit against psw before the push that carries it

Ezra and d-morrison, 2026-10-15, on [psc#39](https://github.com/Morrison-Lab/psc/pull/39):
a concision edit cut a relative pronoun, and a citation duplicated a link, both against psw pages that the editor had not read.
Read the psw sections that cover the edit, then check the edit against them.
One psw section to check is [Cite a source once per passage](https://morrison-lab.github.io/psw/chapters/citations-evidence.html#cite-once-per-passage).

- **Do:** write "the add-on packages that R Markdown needed".
- **Don't:** write "the add-on packages R Markdown needed" to save a word.

## Additions to psw's table of idioms

- "agree" for equality: "give the same result" also works.
- "vanish": "converge to $0$" or "cancel" also works.
- "recover": "equal" or "reduce to" also works.
- "the boundary decides", like "the derivative recommends a step", applies a verb of thought or speech to a mathematical object: state the constraint or condition under which the claim holds.
  gha's `check-ai-tells` warns only on certain nouns, such as "model" and "derivative", followed by certain verbs, such as "knows" and "recommends" ([gha#1326](https://github.com/Morrison-Lab/gha/issues/1326)).
- "use it as it stands" and "as is": write "without a further assumption", "without changes", or the specific condition (Ezra, 2026-12-14, on Morrison-Lab/lds#4033).
  gha's `check-quarto-prose` lists "as it stands", "use it as is", "use them as is", and "used as is" in its `banned-idioms.txt`, but not "as is" alone ([gha#2461](https://github.com/Morrison-Lab/gha/pull/2461)).
- "Say why": write "Explain why".

## Limits of these rules

These rules are defaults.
psw's [Common ways to improve conciseness](https://morrison-lab.github.io/psw/chapters/conciseness.html#common-ways-to-improve-conciseness) says when to keep a clause or a technical term, and never to trade an honest hedge for false confidence.
A simile or an as-though construction is a hedge too.
Swapping one for its "precise equivalent" can assert a mechanism that the original only likened, with no hedge word deleted
(see [`find-ai-tells`](../../skills/find-ai-tells/SKILL.md)'s anti-patterns).

In a document, a writing agent does not need to enforce every style rule on the first draft.
Write a first draft that is correct in substance, then hand it to the [`prose-editor`](../../.claude/agents/prose-editor.md) agent for revision.
Check a message yourself before you send it, such as a chat reply, a comment, or a subagent prompt.
See [`iterative-editing`](../workflow/iterative-editing.md).
