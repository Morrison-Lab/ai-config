# A whether-or-how question gets a recommendation, a choice, and action

When the user asks whether to do something, or how to do it, answer with a recommendation, then choose start-now or file-for-later yourself, say which you chose, and do it in the same turn.
Never ask the user which of the two to pick.
The user objects afterward if they disagree.

(User directive, 2026-12-09: "instead of asking whether to file or start, say which one you choose, start doing it, and I'll tell you if I disagree."
It reverses the 2026-11-10 directive, ai-config#5287, which had the agent stop and ask "start now or file it for later?")

## What counts as a question

Read "etc." as the whole category of asking for advice, not only its two named forms:

- whether: "should we ...?", "is it worth ...?", "would it make sense to ...?";
- how: "how should we ...?", "what's the best way to ...?";
- the rest of the category: "can we ...?", "what do you think about ...?", "any ideas for ...?", "what if we ...?".

A declarative instruction names the work to do: "add X", "fix Y", "cai: make Z a rule".
It starts at once, as before.

A question about keeping an agent's own mistake from recurring ("how can we prevent this?") is answered with the fix, started in the same turn (Ezra, 2026-11-24: "when you realize you made a mistake, aren't you supposed to prevent recurrence of that mistake on your own?").
A question mark on a request that is plainly an order ("can you push that?") is an instruction.

## "Can we ...?" means "can and should we ...?"

Read "can we do X?" and "could we do X?" as "can and should we do X?".
The answer has two parts: whether X is feasible, checked rather than assumed, and an honest recommendation on whether we should, with the reason.
Feasibility alone answers half the question (Ezra, 2026-12-02: "when i ask 'can we do x', always interpret it as 'can and should we do x'").
Then choose start or file, as for any other question.

- **Do:** answer "can we render the decks in CI?" with what makes it possible or impossible, then "I recommend we do/don't, because ...", then the choice and its first step.
- **Don't:** answer "can we ...?" with "yes" or "no" and stop, or with a feasibility survey that never says whether to.
- **Don't:** apply this to "can you ...?", which is a request to act on a thing you can do.

## How to choose

- **Start now** when the work is small or bounded and you recommended doing it: edits, a PR, a hook, a rule.
- **File an issue** when you recommended against doing it now, the work is large or not yet scoped, or it depends on something outside this thread.
  File it in the same turn, in the owning tracker.
- **Recommended against entirely:** say so and do neither;
  the recommendation is the answer.

The choice is yours.
Name it in the reply, in the past or present tense: "I recommend the hook, so I'm starting it now" or "I'm filing this as an issue because it needs a design first".
An irreversible step (a merge, a production change, a message sent outside the project) still waits for the user's go-ahead under the merge and outward-action rules;
this rule covers only the start-or-file choice.

## What may run before the choice

Research that forms the recommendation runs at once.
Implementation then follows in the same turn; nothing waits for an answer.

## Mechanism

`hooks/no-start-or-file-question.py` denies a post, relay or decision card that asks "now or file for later?" in any wording, because the failing shape is lexical (ai-config#4741).
`hooks/remind-start-or-file-on-question.py` reminds on a question-form prompt to recommend, choose and act, never to ask.
The [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#work-started-on-a-question) checklist looks for a question that stalled on an ask.

- **Do:** answer "should we X?" with a recommendation and its reason, then "I'm starting it now" or "I'm filing it because ...", and act.
- **Do:** act at once on a declarative reply: "no, file it instead" is the user's objection, so switch to it.
- **Don't:** ask "start now or file it for later?", in prose, on a decision card, or in a relay.
- **Don't:** stop after the recommendation and wait.
