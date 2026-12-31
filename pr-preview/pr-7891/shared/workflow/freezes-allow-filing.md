# A freeze stops new work, not issue filing or your own urgent fixes

Ezra, 2026-11-12: "a freeze shouldn't prevent you from filing issues" ([ai-config#5574](https://github.com/Morrison-Lab/ai-config/issues/5574)).

A freeze is any instruction that stops new work.
Examples are his scope freeze of 2026-11-11 ([ai-config#5530](https://github.com/Morrison-Lab/ai-config/issues/5530)), [`finish-wave`](../../skills/finish-wave/SKILL.md), and a "don't start anything new" in a thread.
It stops grabbing, claiming, assigning and working issues.
It never stops filing them.

Under that scope freeze, the course project's coordinator found an issue and held back filing it, reading "no new issues" as "no new filings".
Ezra corrected that the next day with the words above.
An unfiled finding is lost when the session ends, which is the failure [`issue-first`](issue-first.md) and [`report-mistakes-proactively`](report-mistakes-proactively.md) exist to prevent.
A freeze is when findings pile up fastest, because nobody is clearing them.

- **Do:** file what you find, or what Ezra suggests, in the same turn, with its usual labels and duplicate search, during any freeze.
- **Do:** leave it unclaimed: no claim comment, no branch, no PR, no assignment to yourself or another thread.
  Say in the reply that it is filed and waits for the freeze to lift.
  The one exception is an urgent issue of your own, below.
- **Don't:** hold a finding back, keep it only in project memory, or list it as an "open item" in a reply because a freeze is on.
- **Do:** work an urgent issue you filed yourself, even under a freeze.
  Ezra, 2026-11-12: "you can handle urgent issues that you file yourself, even under the freeze".
  Urgent means the defect is making the work you already own go wrong now, such as a merge gate that lets a PR you are merging through unchecked (the case was [ai-config#4893](https://github.com/Morrison-Lab/ai-config/issues/4893)).
  Say in the reply that you are working it, and why it is urgent, so Ezra can stop it.
  An issue someone else filed stays unclaimed until he says otherwise.
- **Don't:** treat filing as permission to start anything else: [`/defer-issue`](../../skills/defer-issue/SKILL.md) is the shape, file and stop.

## Start the filed work when its blocker clears

A filed issue is not the work Ezra asked for, and a blocker is a reason to wait, not to stop.
Ezra, 2026-12-02: after lds#3523 waited on lds#3507, the coordinator asked "Want me to start it now?" once #3507 merged, and he replied "why haven't you already?".
When Ezra asked for work and its issue waits on a blocker (another PR, a freeze), start the work the moment the blocker clears.

- **Do:** re-check the blocker each time you act or wake, and start the work in that turn.
- **Do:** report it in the past tense: "lds#3507 merged, so I started lds#3523".
- **Don't:** leave his ask filed-only after the blocker is gone.
  An issue labeled `file-only` is different: he asked only for the filing, so it waits for his word ([`start-or-file`](start-or-file.md#file-it-means-file-only)).
- **Don't:** ask "want me to start?", which [`no-cop-out-offers`](no-cop-out-offers.md) and "Default to action without asking" in `AGENTS.md` already rule out.

This section is prose because no hook can see from a transcript that a blocker cleared.
Your own wake or watcher on the blocker is the mechanism, per "No empty promises" in `AGENTS.md`.

`scripts/find-unstarted-unblocked-asks.py` is the audit that catches a miss after the fact (ai-config#6333).
It lists each open issue whose body says Ezra asked for it, whose blockers have all closed, and which no PR in its own repository has started.
A PR has started the work if it cross-references the issue and is open, or merged after the last blocker closed;
a PR merged earlier only mentions the issue, as the blocker PR or the PR it was filed after does.
It also lists an issue whose blocker it cannot read, or whose blocker PR closed without merging, so neither is ever treated as cleared.
The `status` skill runs it.
A finding is a lead, not proof that the work is missing, since work can land without naming its issue.
On its first run it reported lds#2313, whose dataset div was already on main from a PR that never named the issue (2026-12-02).
So it marks an issue "verify" when other PRs or commits mention its number, and either way you check main for the work before starting it.

- **Do:** search main for the change the issue describes, then start the work or close the issue as already done, with the commit that did it.
- **Don't:** relay a finding as unstarted work without that check.

It can see only a blocker that is written down, so file such an issue with both:

- a line saying Ezra asked for it, such as "Ezra asked for this on 2026-12-02";
- the blocker in GitHub's relationships field, or after "Blocked by" in the body when the blocker is a PR, which the field does not accept.

A plan held for Ezra's word is never listed when its body says "Nothing here starts work" or "Don't execute the plan", the phrases the script recognizes (`--hold-rx` replaces them, so a custom pattern must include them).
So write one of them in such a plan, since other wording, such as "nothing here moves content until Ezra picks a phase", is read as an ask.

## Why the filing rule is prose

This is prose because no hook can see an issue that was not filed.
The failure is an absent tool call, and nothing in a transcript marks which findings deserved one.
