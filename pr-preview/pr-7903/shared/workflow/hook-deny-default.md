# A new hook denies by default

A new enforcement hook denies by default.
Give it an override such as `ALLOW_<NAME>=1` for the cases its pattern gets wrong.
The check below does not require one.
A warning is context a session reads past ([#4741](https://github.com/Morrison-Lab/ai-config/issues/4741)), so a hook that only warns has to earn it.

## The rule

A hook may only warn when its docstring carries a line

```text
Why not deny: <reason>
```

and the reason cites the evidence that a deny would misfire: an issue, a run, or a measured false-positive count, linked or numbered so a reviewer can open it and weigh it.
`scripts/check-hook-deny-default.py` fails a new warn-only hook without such a line ([#6966](https://github.com/Morrison-Lab/ai-config/issues/6966)).
Its baseline (`scripts/hook-deny-default-baseline.txt`) lists the warn-only hooks that predate it.
The check fails an entry whose hook now passes, so the list shrinks.
It cannot see the list's history, so a reviewer rejects any diff that adds a line to it.

## Name the fix, not the override

A refusal message says how to fix the call.
Before it names an override, ask who can use it.

- **Only the user can.**
  A call to a message, file or agent tool carries no environment, so `ALLOW_<NAME>=1` works there only in the environment the session starts with, which the user sets.
  Keep the override in the hook's docstring and out of the message, or say in the same sentence that the user sets it.
  `scripts/check-hook-override-text.py` fails a hook that offers it to the agent ([#5904](https://github.com/Morrison-Lab/ai-config/issues/5904)).
- **The agent can, as a prefix on a shell command.**
  Name it with the condition that makes it right, such as "for a read the user approved", never as a bare "to do it anyway".

- **Do:** end with the repair: "If this is a false positive, reword the line."
- **Don't:** end with "`ALLOW_<NAME>=1` overrides." on a hook that no shell command starts.

On 2026-12-31, 22 hooks told the agent to set a variable that it had no way to set.
The idea of keeping the escape out of a failure message comes from [cleat](https://github.com/svetdev/cleat).

## Decide; do not copy

The check exists because a plan for a hook (ai-config#6966) warned only because the hooks near it warned, and adopted their stated reason ("not lexically decidable") without weighing the evidence against it.
Ezra, 2026-12-21, to both: "never do this again".

- **Do:** decide each design choice on its own evidence, and write down the evidence on both sides.
  When you adopt a reason someone else gave, check it against this case before relying on it.
- **Don't:** take a choice from the shape of a neighbouring hook, file or PR.
  Existing code is not a source ([`ad-hoc-choices-are-not-conventions`](ad-hoc-choices-are-not-conventions.md)).

The check can only see the hook-shaped instance of this habit.
Copying a choice is not visible in a diff in general, so no deny can catch the rest;
reviewers flag a choice whose only support is "the code next to it does this".
