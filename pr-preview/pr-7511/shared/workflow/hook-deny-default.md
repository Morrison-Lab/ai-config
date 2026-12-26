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
