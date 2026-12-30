# Give every correction three layers

Ezra, 2026-12-02: "why aren't you practicing defense in depth consistently?"

Every correction or new rule from Ezra gets at least three independent layers, in the same pass that records it:

- **Written policy**: the rule in its global home (an ai-config fragment, `AGENTS.md`, psw, psc or gha docs), in Ezra's words, with a **Do**/**Don't** pair ([`record-pattern-and-anti-pattern`](../writing/record-pattern-and-anti-pattern.md)).
- **An automated gate**: a hook that denies the miss, or a check that fails the PR, wherever a computation can see the miss ([`algorithmatize-checks`](algorithmatize-checks.md)).
  Where nothing can see it, the registry row below says why, and the gate cell is `none: <reason>`.
- **An audit that catches misses**: something that runs after the work and looks for the miss in what was produced, such as a section in the checklist of [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md) or another reviewer agent, a condition in `scripts/check-pr-fully-clean.py`, a Stop hook, or a periodic script.

This is [defense in depth](https://morrison-lab.github.io/psc/chapters/coding-practices.html#sec-defense-in-depth) applied to Ezra's corrections, as [`checks-need-writer-and-reviewer-instructions`](checks-need-writer-and-reviewer-instructions.md) applies it to checks.
Each layer fails for a different reason: prose is context a session reads past ([ai-config#4741](https://github.com/Morrison-Lab/ai-config/issues/4741)), a hook sees only the shapes its pattern matches, and an audit runs only after the work.
A miss has to slip through all three.

## When a mistake is caught

Ezra, 2026-12-26: "and how about how we respond when we catch a mistake".
Ezra had caught page-based links on one page.
The reply fixed that page and gave a wrong reason, so Ezra had to ask in turn about the rule, the check, the old content and the other repositories.

One catch sets off every step below, unasked, whoever caught it.
A mistake you catch yourself gets the same steps as one Ezra catches.

1. **Say it plainly.**
   State what was wrong, and correct anything false you already told Ezra.
2. **Contain it.**
   Stop the work that is still spreading it, and undo what you can ([`fixing-mistakes-is-top-priority`](fixing-mistakes-is-top-priority.md)).
3. **Look for siblings.**
   Name the general mistake, then list where else it could be: other pages, repositories, kinds of file, routes to the same result, and roles (writer, subagent, reviewer).
   Fix or file each one; existing content is filed, not swept ([`no-sweeps-by-default`](no-sweeps-by-default.md)).
4. **Find why every layer missed it,** not only why the writer did.
5. **Repair the layer that should have caught it first,** and show that it now stops the original mistake.
6. **Report once,** with a link to each part.

- **Do:** answer the first catch with the whole list, siblings included.
- **Don't:** fix the instance Ezra pointed at and wait for "and same with the check?".

### Never make Ezra ask the next question

Ezra, 2026-12-27: "cai: don't make me pull teeth".
On [mcs#532](https://github.com/Morrison-Lab/mcs/pull/532) Ezra asked why a repeated synonym was not caught, why a definition holding two concepts was not caught, why the review instructions had not changed, and why the rule had not been opened.
Each reply answered only the question asked, and named a missing check or rule without building it.

A "why" about a miss asks for the cause and the repair together.
Before you send the answer, write down the next question it invites, and do the work that answers it first.
If the work takes more than a few minutes, say in one line what you are doing, then send one reply with the finished links.

- **Do:** answer "why wasn't that caught?" with the cause, the pull request that closes the gap, the siblings checked, and any review suggestion you had declined on the same point.
- **Don't:** answer "no check looks for that" and stop, or say what could be built instead of building it.
- **Don't:** treat a second question about the same miss as a new question.
  It means the first answer was incomplete, so finish every step above before you reply again.

## Questions the fix has to answer

Ezra, 2026-12-26: "'make sure' means defense in depth and breadth", "breadth also means generality", "how about height", "how about defense in durability, density, and counter offensiveness", "how about defense in resilience and responsiveness", and "how about defense through organization, coordination, structure, dissemination, etc".

- **Depth:** what catches it when the first layer misses?
- **Breadth and generality:** what is the widest true statement of the mistake, and which other repositories, file types, routes and roles does it reach?
- **Height:** what is the highest level (case, rule, process, design) where a fix is still concrete and worth its cost?
- **Density:** which cases slip through every layer at once?
  Layers that miss the same case count as one layer, so list the routes each one covers and misses.
- **Thoroughness:** was each place on the breadth list really finished?
  Give the count checked and the count not checked.
- **Time:** does the fix cover what exists, what is in progress and what comes next?
- **Earliness:** what is the earliest moment the mistake can be seen?
- **Proof:** does the guard stop the real mistake, and does it pass good work?
- **Durability:** will anyone notice when the guard stops working?
  A hook that fails open looks the same broken as idle, so its test replays the original mistake, and the audit replays it again later:
  add a row to [`memories/past-mistakes.csv`](../../memories/past-mistakes.csv) for a mistake that a check in `gha`'s `content-checks` catches.
- **Counter-offense:** has someone tried to get past the guard, and has the cause that makes the mistake easy been removed?
  Threats deter nobody here, since a new agent remembers no earlier one being caught;
  what works is making the wrong way take more effort than the right one.
- **Cost:** how many false alarms, and how much friction for good work?
- **Follow-up:** who or what watches it after today?
- **Organization and dissemination:** who owns the fix, does everyone who needs it receive it, and how does a failure get reported back?

Resilience and responsiveness are about the steps above: carrying on after a guard has failed, and how soon someone notices and acts.

Four design principles, most of them from [Saltzer and Schroeder](https://en.wikipedia.org/wiki/Saltzer_and_Schroeder%27s_design_principles), decide between candidate guards:

- **Check every route:** put the gate where every change passes, which is the pull request.
  A hook sees one route, so it is an early warning.
- **Keep the mechanism small:** do not teach a hook every spelling of a command.
- **Keep it easy to live with:** a guard that stops good work gets switched off.
- **Keep one source of truth:** a rule or its code lives in one place, and the others link or call it.

[psc#248](https://github.com/Morrison-Lab/psc/issues/248) tracks the general version, with its sources.

Use the fewest layers that cover the real failures.
The PR description answers the questions that changed the design, not all of them.

- **Do:** tell the reviewer of a new guard to look for a route around it.
- **Don't:** add a layer that misses the same cases as the one before it.

## Why this rule exists

Before 2026-12-02, each correction was handled with one layer: a memory line, a fragment, or one hook.
No rule asked for more, so the layer chosen was whichever came to mind first, and a correction recorded only in project memory had no layer any other project could see.
Ezra's sentence-per-line chat style (2026-12-02) was one such case: it was in project memory and nowhere in ai-config.

## The registry

[`memories/correction-layers.csv`](../../memories/correction-layers.csv) lists each correction with its three layers, one row per correction.
A cell holds one of:

- a path in this repository, optionally with a `#anchor`, for a layer that exists;
- an issue or PR reference such as `ai-config#6324` or `Morrison-Lab/gha#2272`, for a layer that is filed or in review but not yet on `main`;
- in the gate column only, `none: <reason>`, for a miss no computation can see.

`scripts/check-correction-layers.py` fails `validate.yml` when a row has an empty cell, names a path that does not exist, or uses `none:` outside the gate column or without a reason.
The registry is also the audit for this rule itself: reading it shows which corrections still lean on an open issue.

## What the recording skills do

`ums`, `config-ai` (`cai`) and `learn` apply this rule whenever the learning is a correction or new rule from Ezra:

1. Write the policy.
2. Build the gate, or file an issue for it in the same pass, or write the reason none can exist.
3. Add the audit (a reviewer-agent section is the usual one), or file an issue for it.
4. Add the registry row, and name the three layers in the PR description and in the report to Ezra.
5. When the gate is a `gha` check that `content-checks` runs, and the mistake is in a public repository's history, add a row to `memories/past-mistakes.csv` once the check is in `v3`:
   the date, the mistake, the repository, the commit that held it and the one to compare it with (`commit`, `base`), the check, the `file` its finding names, and text that the finding's message holds (`says`).
   [`repeated-mistakes.yml`](../../.github/workflows/repeated-mistakes.yml) replays every row each Monday, and keeps one issue with
   the mistakes that would get through again, what those checks report on the last eight days of each public repository's default branch, and the repositories where no pull request workflow calls `content-checks`.

A layer that is filed but not built counts as tracked, not as done.
The report names it as a gap.

- **Do:** ship the policy, the gate and the reviewer section in one PR when all three fit, and add the registry row in that PR.
- **Do:** file an issue for every missing layer (one issue may cover several layers of one correction), and put its reference in each registry cell it covers.
- **Don't:** record a correction as a memory line or a single hook and call it handled.
- **Don't:** count project memory as a layer.
  It is invisible to every other project ([`encode-reusable-feedback`](encode-reusable-feedback.md)).
- **Don't:** fill the audit cell with the gate again.
  An audit that reruns the gate's script is the same layer twice.
