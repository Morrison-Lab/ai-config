# Say whether you should have asked the question yourself

Every answer to a user's question says whether you should have asked it yourself and, if so, what will make you ask that kind from now on.
Every idea or correction you take up from anyone else gets the same check ([below](#ask-it-of-every-idea-or-correction-whoever-it-comes-from)).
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
I will ask <the general question> <when>.
I <added, changed or requested> <what> in [<the name of the rule, check or issue>](<link>).
<That rule, hook, check or issue> will <do what: how it raises the question>.
<It works now, or what it still waits for>.
```

Keep a No to one sentence.
Give a Yes the lines in this form, and one more when a rule already asked the question: why you did not follow it.
Say how the change will act, not only where it is written down: sessions read a rule, a hook reminds or refuses, a check fails a pull request, and an issue asks for one of these.
Ezra, 2026-12-29, about lines that ended "I ask ..., in [#N]" ([#7749](https://github.com/Morrison-Lab/ai-config/issues/7749)): "can you word the 'in [pr id]' phrases better", "and more completely", "say how you're implementing the behavior change", and "apply our psw rules for sentence structure".
The name of a rule or issue tells the reader what it is, and a number alone does not.

These psw rules shape the form, so keep to them when you fill it in:

- [Lead with the subject](https://morrison-lab.github.io/psw/chapters/conciseness.html#lead-with-the-subject): write "I will ask what it requires before I make a call", not "Next time I make a call, I ask what it requires".
- [Put one idea in each sentence](https://morrison-lab.github.io/psw/chapters/inclusive-writing.html#put-one-idea-in-each-sentence): the question, the change, how the change acts and its state get one sentence each.
- [Write in the active voice](https://morrison-lab.github.io/psw/chapters/conciseness.html#write-in-the-active-voice): name who or what acts, as in "a hook refuses the post".
- [Start a sentence from what the reader already knows](https://morrison-lab.github.io/psw/chapters/conciseness.html#start-a-sentence-from-what-the-reader-already-knows): open with the rule or check that the sentence before it named.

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
4. Link that change in the reply, and say how it will act and whether it works yet.
   Link the rule, check or issue itself.
   A pull request that changes none of those, such as one that edits a page of lecture notes, will never ask anyone the question.
   When a rule already asks the question, link it, and say why you did not follow it and what you changed so that the next session will.

- **Do:** answer, then write the check, as in this reply:

  ```text
  I started the thread before reading what a start needs.
  Should I have asked myself this?
  Yes: the refusal was the sign.
  I will ask what a call requires before I first make that kind of call in a session.
  I filed [Name the thread-start fields in the session-start writer rules](https://github.com/Morrison-Lab/ai-config/issues/7724).
  The change for that issue puts the fields in the text that every session reads first.
  The text holds them now.
  ```

- **Do:** when the user asks what one of your phrases means, explain it, and stop using the phrase if it was unclear.
- **Don't:** answer Yes with "I will be more careful", which changes nothing.
- **Don't:** end with "I ask which step uses it, in [#2080](https://github.com/Morrison-Lab/rme/pull/2080)", which says neither what the link is nor what it will do.
- **Don't:** answer No to avoid the work, or Yes to sound humble.
- **Don't:** put the check before the answer.

## Ask it of every idea or correction, whoever it comes from

A question is one kind of outside idea.
A correction, a suggestion and a new rule are others, and they show a missed check just as well.
Ezra, 2026-12-30 ([#7775](https://github.com/Morrison-Lab/ai-config/issues/7775)):

> cai: anytime you get an idea or correction from any other source, ask yourself "why didn't I think of that already?" and improve yourself according to the answer

The source does not matter:

- the user, in a message, a review comment or a `cai:`;
- a reviewer, human or model, in a finding you accept;
- a CI check that fails, or a hook that warns or denies;
- another thread, the coordinator or a subagent;
- a document, a web page or another repository that does it better.

Ask "why didn't I think of that already?" the moment you take the idea up, and decide as in [How to decide](#how-to-decide).
A Yes owes the same work as a Yes to a question: write the general question, name its moment, and put it where the next session meets it, in the same turn ([How to ask it yourself from now on](#how-to-ask-it-yourself-from-now-on)).
"Improve yourself" means that change, not a sentence saying you will.

Write the answer where the idea arrived:

- In a reply to the user, add the check in the form above, with "Should I have thought of this myself?" as its first line.
- On a pull request, put it in the reply to the finding, beside the fix.
- For a check or hook, put it in the commit or the report that fixes what it caught.
- For an idea from a thread or a document, put it in the report that uses the idea.

[`learn-from-review-findings`](learn-from-review-findings.md) and [`layer-every-correction`](layer-every-correction.md) say what else an accepted finding and a correction owe.
This question comes first, because its answer says which rule or check failed to raise the idea.

- **Do:** on a failed CI check, ask why your own pre-push run did not catch it, and fix the run as well as the line.
- **Do:** when another repository's design is better than yours, ask why you did not look there first ([`research-before-asking`](research-before-asking.md), [`dont-reinvent-wheel`](../principles/dont-reinvent-wheel.md)).
- **Don't:** take a reviewer's idea, fix the line, and resolve the thread with no answer to why you missed it.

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

### Name the choices you made, and judge the costs you report

Ask two more questions before you report finished work or a plan.

**What did I decide that the request did not say?**
Name each such choice that the user will see, with its reason in one sentence.
On 2026-12-29 Ezra asked for sets before logic in the mcs notes.
The agent also moved the Divisibility page before sets, and reported only "Sets now come before logic."
Ezra had to ask why Divisibility came first ([#7770](https://github.com/Morrison-Lab/ai-config/issues/7770)).

- **Do:** "Divisibility comes first, because the sets and logic pages use even numbers and integers in their examples."
- **Don't:** report only the part that was asked for, and leave the rest to be found in the preview.

**Is this cost acceptable, and by what standard?**
When a message states a cost, a delay or a shortfall, give the standard, say whether the plan meets it, and propose a fix when it does not.
The same day a report said "Quantifiers are now taught two days before Homework 1 is due", and Ezra had to ask how long the gap should be ([#7769](https://github.com/Morrison-Lab/ai-config/issues/7769)).

- **Do:** "Quantifiers are taught two days before Homework 1 is due, which is too short, so I propose moving the due date to Wednesday."
- **Don't:** give the number alone, and leave the reader to judge it.

Ask a third question before you post a decision card.

**What could I count that would settle this?**
On 2026-12-30 a card asked whether to refuse reviews that lack a JSON payload, and said that nobody had counted them.
One script then counted them:
all 299 recent reviews from the automated reviewers had the payload,
so the recommended option was safe and needed no card
([ai-config#4402](https://github.com/Morrison-Lab/ai-config/issues/4402)).

- **Do:** count first, then act on the recommendation when the change can be reverted.
- **Don't:** write "I have not counted" on a card when the count is one script away.

## Check that the notes define the term you use

Before you explain notes content to Ezra with a technical term, check whether the lab's notes define that term and the family of methods it belongs to:

```bash
python3 scripts/find-definition.py "plug-in estimator"
```

Run it once for the term and once for the family, such as `"estimator"`.
The script searches the definition blocks of every published notes site, so a site with no index or a term explained only in prose needs a look at the page.

- If the notes define the term, link the definition.
- If they do not, say so in the same reply, link the issue that you filed for the gap, and explain the term in plain words.

On 2026-12-31 an agent told Ezra that an estimate was a "plug-in estimator".
Ezra then asked whether the notes define plug-in estimators generally and discuss the other strategies.
They did not, and the agent had not checked ([#7906](https://github.com/Morrison-Lab/ai-config/issues/7906)).

- **Do:** "The page puts the sample proportion in place of the probability, which is called a plug-in estimator.
  No notes site defines that term yet, so I filed the gap."
- **Don't:** "This is a plug-in estimator", and leave him to ask where the notes say so.

## What enforces it

A review that a GitHub Actions job posts leaves the check out, since the prompt there is a workflow's template and the reply is public.
The reminder described next is silent in such a job ([#7907](https://github.com/Morrison-Lab/ai-config/issues/7907)).

`hooks/require-self-question-check.py` reminds the agent when the user's message asks a question.
It reads wording, and no list of wordings is complete, so it misses some questions ("can you confirm whether CI passed?") and takes some instructions for questions ("can you fix why it fails?").
The rule still covers the ones it misses, and an instruction it catches costs one unneeded No.
In a project thread it then denies each post until one holds a complete check, and a Yes needs its link in the same paragraph.
It also denies a Yes whose only link ends a line such as "Next time ..., I ask ..., in [link]" or "I will ask ... via [link]".
It misses other short forms, so the reviewer reads for those.
It denies a Yes whose only links are pull requests that change no rule, skill, hook, check or agent definition, or whose files it cannot read ([#7749](https://github.com/Morrison-Lab/ai-config/issues/7749)).
It reads file names, not the change, so the reviewer still opens the link and looks for the question there.
Two kinds of post pass meanwhile, and the check stays owed: one marked `update_type: progress`, and one marked `needs_you` that asks the user something back.
Neither passes when it holds a Yes whose only links are such pull requests.
A terminal reply is not a tool call, so there only the reminder and the [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#an-answer-without-the-self-question-check) apply.
The same hook denies a post, or an edit of one, that says the agent's own attempt was refused or failed and gives no sign of a cause, such as "because", "I had not", or a colon after the failure.
It reads only that narrow wording, since a failure can be reported in many ways, and most sentences with "failed" in them describe a check or someone else's work.
It cannot tell whether the cause is right, or whether the message says why nothing prevented the failure and what does now, so the reviewer checks those.
A question that a project's coordinator passes on to a thread is not recorded for that thread, since the coordinator owes the user that answer.
No hook can tell an honest No from a convenient one, so the reviewer judges that too.
Nor can one tell which words of a reply are technical terms that the notes should define, so the reviewer [checks those](../../.claude/agents/adversarial-reviewer.md#technical-terms-the-notes-do-not-define) too.
Nor can one see an unreported choice or an unjudged cost, so for those the only check is the reviewer's [section](../../.claude/agents/adversarial-reviewer.md#a-report-that-leaves-out-a-choice-or-a-judgment).

For an idea or a correction, `hooks/require-self-question-check.py` reminds the agent when the user's message holds no question but matches the correction matcher of `hooks/remind-encode-user-correction.py` ([#7775](https://github.com/Morrison-Lab/ai-config/issues/7775)).
Some of that matcher's patterns also match ordinary instructions, such as "for the second time".
So the hook records the check as owed only when the sentence is a `cai:` or a complaint that an instruction does not make, such as "I told you already".
A post in a project thread then needs a self-question check.
The deny asks for the form whose first line is "Should I have thought of this myself?", and the hook also accepts the "Should I have asked myself this?" form.
An idea given as a plain instruction has no such wording, so the reviewer covers it.
`hooks/remind-learn-from-review.py` reminds the agent to ask the question of a review finding it accepted.
The reviewer covers the other sources: CI, hooks, other threads and documents.
