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

## "File it" means file only

An answer to a question authorizes the action that the question or the answer named, and nothing after it.
"File it", "yes, file it" and "file an issue" authorize the filing.
The work waits until Ezra says to start it.

On 2026-12-29 an agent asked whether figure files with their own theme should move to a shared one, and Ezra answered "yes, file it".
The coordinator relayed that as "filing now, with the work itself taken in priority order later", and later told the thread to count the 231 files "as open work".
Eight pull requests followed, each citing "yes, file it" as the decision.
Ezra: "let's stop sweeping after the current batch;
not sure how we got started", then "prevent this from happening again" ([ai-config#7767](https://github.com/Morrison-Lab/ai-config/issues/7767)).

- **Do:** put the label `file-only` on the issue in the call that creates it, and say in its body that it waits for Ezra to say start.
- **Do:** relay "file it" to a thread as "file it, and do not start it".
- **Do:** when Ezra says to start, remove the label and link those words in a comment on the issue.
- **Do:** label a sweep issue and each of its sub-issues too, whoever filed them, since a sweep waits for Ezra's word "sweep" ([`no-sweeps-by-default`](no-sweeps-by-default.md#file-every-sweep-you-identify-and-its-instances-as-sub-issues)).
- **Do:** create the label first in a repository that lacks it.
- **Don't:** read "always be working", an empty queue, a coordinator's note or the "yes" in "yes, file it" as leave to start.
- **Don't:** label any other issue that an agent filed on its own: that one joins the queue as before.

An answer that names the work too, such as "file it and start it", starts at once.

## What may run before the choice

Research that forms the recommendation runs at once.
Implementation then follows in the same turn; nothing waits for an answer.

## Mechanism

`hooks/no-start-or-file-question.py` denies a post, relay or decision card that asks "now or file for later?" in any wording, because the failing shape is lexical (ai-config#4741).
`hooks/remind-start-or-file-on-question.py` reminds on a question-form prompt to recommend, choose and act, never to ask.
The same hook reminds when Ezra's words say "file it", and names the label.
`hooks/no-start-on-file-only-issue.py` denies a pull request that names a `file-only` issue in any form but "Related to <issue>", and a thread start or message whose `Intake:` line hands that issue over (`backlog -- <issue>`, or `Filed: <issue>`).
It reads the label from GitHub, so it sees nothing when the label was never added.
The [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#work-started-on-a-question) checklist looks for a question that stalled on an ask, and for [work started on "file it"](../../.claude/agents/adversarial-reviewer.md#work-started-on-file-it).

- **Do:** answer "should we X?" with a recommendation and its reason, then "I'm starting it now" or "I'm filing it because ...", and act.
- **Do:** act at once on a declarative reply: "no, file it instead" is the user's objection, so switch to it.
- **Don't:** ask "start now or file it for later?", in prose, on a decision card, or in a relay.
- **Don't:** stop after the recommendation and wait.
