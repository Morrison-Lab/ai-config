# Say whether you should have asked the question yourself

Every answer to a user's question says whether you should have asked it yourself and, if so, what will make you ask that kind from now on.
A message that reports a failure gives its cause before the user has to ask.

Ezra, 2026-12-28 ([#7723](https://github.com/Morrison-Lab/ai-config/issues/7723)):

> Anytime I ask you a question, your response should include whether you should have thought of that question yourself, and if so, how you will ask yourself those kinds of questions in the future.

A question from the user can show a check that you skipped.
Answering it fixes one case.
Finding what should have raised it fixes the ones that follow.

The rule covers every question, in every project, not only questions about a mistake.
A polite request worded as a question ("can you push that?") is an instruction and needs no check.
A polite request for an answer ("can you tell me why it failed?") is a question.

## What to write

Answer the question first ([`answer-questions-directly`](answer-questions-directly.md)).
Then add one of these to the same reply, with each sentence on its own line ([`semantic-line-breaks`](../writing/semantic-line-breaks.md)):

```text
Should I have asked myself this?
No: <the reason>.
```

```text
Should I have asked myself this?
Yes: <the sign I missed>.
Next time <when>, I ask <the general question>, in [<the rule, check or issue>](<link>).
```

Keep it to one or two sentences.

## How to decide

Answer Yes when something you had already seen, or could have looked up, raised the question before the user did: a refused call, a claim with no source, a state that had changed, a step with no owner, or a result the user would have to go and find.
Answer No when only the user could raise it: a preference, a new idea, a fact only they hold, or a lookup they asked for out of interest.
Say Partly when one half of the question was yours to ask, and write the rest as for a Yes, with its link.

## How to ask it yourself from now on

A new session does not remember a promise, so a Yes needs something that will raise the question without you ([`no-empty-promises`](no-empty-promises.md)).

1. Write the general question, not this instance of it.
   "Why was the thread start refused?" becomes "What does this call need before I make it?".
2. Name the moment to ask it: before a call, before a post, or after a merge.
3. Put it where the agent will meet it at that moment, which is a rule, a skill step, a reviewer item or a hook, or file an issue for it, in the same turn.
   When the question was about a mistake, [`layer-every-correction`](layer-every-correction.md#when-a-mistake-is-caught) gives the rest of the work.
4. Link that change in the reply.
   When a rule already asks the question, link it, and say why you did not follow it and what you changed so that the next session will.

- **Do:** answer, then write the check, as in this reply:

  ```text
  I started the thread before reading what a start needs.
  Should I have asked myself this?
  Yes: the refusal was the sign.
  Next time I make a kind of call for the first time in a session, I ask what it requires, in [the session-start rules](https://github.com/Morrison-Lab/ai-config/issues/7724).
  ```

- **Don't:** answer Yes with "I will be more careful", which changes nothing.
- **Don't:** answer No to avoid the work, or Yes to sound humble.
- **Don't:** put the check before the answer.

## Ask before you post, so that the user does not have to

The check above comes after the user has already had to ask.
Before you send a message that reports a refusal, a failure, a delay or a mistake, answer three questions in it:

1. What caused it?
2. Why was it not prevented?
3. What prevents it now?

If you do not know the cause yet, say so and say what you are doing to find it.

On 2026-12-28 a post told Ezra that the first attempt to start a thread had been refused, and gave no cause.
Ezra asked three questions in 16 minutes: why the first try was turned down, "Why didn't you get it right the first time?", and "what are you going to do about not thinking of that question yourself".
A message with the three answers would have needed none of them.

- **Do:** "My first start was refused because it lacked the lines that a start needs.
  I had not read the rules for a start, and the session-start text did not list them.
  It lists them now ([#7724](https://github.com/Morrison-Lab/ai-config/issues/7724))."
- **Don't:** "My first try was refused, so I started it again."

[`layer-every-correction`](layer-every-correction.md#never-make-ezra-ask-the-next-question) and [`report-mistakes-proactively`](report-mistakes-proactively.md) say what else a mistake owes.

## What enforces it

`hooks/require-self-question-check.py` reminds the agent when the user's message asks a question.
It reads wording, and no list of wordings is complete, so it misses some questions ("can you confirm whether CI passed?") and takes some instructions for questions ("can you fix why it fails?").
The rule still covers the ones it misses, and an instruction it catches costs one unneeded No.
In a project thread it then denies each post until one holds a complete check, and a Yes needs its link in the same paragraph.
Two kinds of post pass meanwhile, and the check stays owed: one marked `update_type: progress`, and one marked `needs_you` that asks the user something back.
A terminal reply is not a tool call, so there only the reminder and the [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#an-answer-without-the-self-question-check) apply.
The same hook denies a post, or an edit of one, that says the agent's own attempt was refused or failed and gives no sign of a cause, such as "because", "I had not", or a colon after the failure.
It reads only that narrow wording, since a failure can be reported in many ways, and most sentences with "failed" in them describe a check or someone else's work.
It cannot tell whether the cause is right, or whether the message says why nothing prevented the failure and what does now, so the reviewer checks those.
A question that a project's coordinator passes on to a thread is not recorded for that thread, since the coordinator owes the user that answer.
No hook can tell an honest No from a convenient one, so the reviewer judges that too.
