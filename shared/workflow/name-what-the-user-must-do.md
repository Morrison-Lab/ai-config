# Say what the user has to do

Whenever a message says a thread, PR or task is waiting on the user, it names the action the user has to take.
Ezra, 2026-12-04, after the coordinator posted "waiting on you for mds#960 and pds#569": "waiting on me to do what?", then `cai`: "whenever you say a thread is waiting on me, always specify what it's waiting for me to do".
The same session had said another thread was waiting on him when it was not.

A bare "waiting on you" costs the reader a hunt for the action, and when no action exists it is false.
The action is one of these:

- type a merge word, such as `merge mds#960`, in that PR's own thread;
- tap an option on a named decision card;
- answer a named question;
- look at a named preview or page and say whether it is right.

If none of them applies, the item is not waiting on the user, and the message says so.
A status report that lists items "waiting on you" (the `wrfm`, `wwfm`, `ww` and `pending-decisions` skills, a coordinator summary) gives each item its action on the same line.

- **Do:** write "mds#960 is waiting for your merge word: type `merge mds#960` in its thread".
- **Do:** write "the Hammond thread is not waiting on you" when nothing is.
- **Don't:** write "waiting on you" with no action in the paragraph.

`hooks/no-unspecified-wait-on-user.py` denies a hearthbot message whose paragraph says something is waiting on the user and names no action.
Under a lead-in that names no action, such as "Both PRs are waiting on you:", each bullet with a PR or issue number needs its own.
In a message to another thread or to the coordinator, "you" is the agent that reads it, so there the hook looks only for a wait on Ezra by name.
The reviewer checks the same defect in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#waiting-on-the-user-with-no-action), because the hook sees only wording, not whether the named action is real.
