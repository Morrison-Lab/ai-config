# Avoid rabbit holes

A rabbit hole is a loop of fixes where each round closes one instance of a problem and the next round finds another instance of the same family.
Every fix is correct, every round makes progress on its own terms, and the work never ends, because the family has no last member.
Stop the loop early, change the approach, and tell the user (Ezra, 2026-12-16: "are we going down an endless rabbit hole", then "cai: avoid rabbit holes").

## The tell

The second round whose findings are **new members of the same open-ended family** is the trigger.
The family is open-ended when its members come from a grammar or an environment you do not control:
the ways bash can build a word, the ways a free-form command can name a target, the ways a user can phrase a request, the ways a tool can be configured.

Ask one question at that point:
could any finite list of fixes end this family?
If the honest answer is no, more rounds only find more members of the same family.

This differs from the questions in [`adversarial-self-review`](adversarial-self-review.md#ask-it-whether-another-round-earns-its-place-which-is-a-different-question).
That section asks whether another round is worth its risk once the findings are about the previous round's fix.
This one fires earlier and asks whether the approach itself can converge, whatever each round's findings are about.

## What to do instead

Reframe the problem so the open family no longer matters:

- **Narrow the input instead of reading it.**
  Accept one exact, plain form and refuse everything else, rather than parsing every form a caller could send.
  A fixed form leaves nothing to expand or reinterpret, so a reviewer has nothing left to find.
- **Move the enforcement to where the family is closed.**
  A server-side rule, a typed tool input or a permission sees the action itself, not one of its spellings.
- **Accept the residue and say so.**
  When neither fits, name the part no fix can reach, file it once, and stop.

Before sinking rounds into a gap, also check whether it has ever been hit.
A gap that only a reviewer has exercised is a different priority from one that real work has fallen through.

## Several findings in one place are about its design

The findings can share a place instead of a family.
On [ai-config#3469](https://github.com/Morrison-Lab/ai-config/pull/3469), the last six findings of twelve review rounds were all in one function ([ai-config#3565](https://github.com/Morrison-Lab/ai-config/issues/3565)).
It read the same text twice, once to record the quoted parts and once to use that record, and each fix left the two readings out of step in a new way.
Every fix was correct, and the suite grew from 120 to 182 cases without a failure.

At the third finding in one function, stop fixing the cases and ask what in the design produces them.
Put the question to the reviewer too: is this sound, or does it need another structure?
There, the reviewer named the replacement as soon as the brief asked.

## Tell the user before the third round

Once the tell fires, post a decision card before starting another round.
Say how many rounds have run, that the family is open-ended, the reframe you recommend, and what stopping would leave uncovered.
Keep working on the recommended reframe while the card waits, as with any recommendation.

`scripts/check-pr-fully-clean.py` counts the rounds for you: it prints a note once reviews have refused three commits of a pull request and the latest review is still not clean ([ai-config#3285](https://github.com/Morrison-Lab/ai-config/issues/3285)).
Whether those findings are one family stays your judgment, since the checker cannot read that.

## Do and Don't

- **Do:** after the second round that finds a new member of the same family, ask whether a finite list of fixes can end it, and if not, switch to a fixed form, move the check, or stop.
- **Do:** check whether the gap has ever actually been used before treating it as urgent.
- **Do:** before you write a hook that reads free prose, ask what it must read.
  If the answer is any sentence that makes a claim, use a short fixed list of phrases, and name in the docstring what it leaves out.
- **Don't:** answer each round's finding with the next patch, nine rounds running.
  On [ai-config#6814](https://github.com/Morrison-Lab/ai-config/pull/6814) (2026-12-16) a merge guard that read free-form bash took nine review rounds, each finding a new way to build `--auto` or another PR number, until Ezra asked whether it was a rabbit hole.
  Switching the grants to one exact REST command ended it in one round.
- **Don't:** widen a prose hook's grammar one reviewer example at a time.
  (2026-12-30, [#7811](https://github.com/Morrison-Lab/ai-config/pull/7811): four review rounds each found more wordings, and the pull request was closed unmerged.)
