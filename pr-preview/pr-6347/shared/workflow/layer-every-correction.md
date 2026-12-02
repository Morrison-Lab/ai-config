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

A layer that is filed but not built counts as tracked, not as done.
The report names it as a gap.

- **Do:** ship the policy, the gate and the reviewer section in one PR when all three fit, and add the registry row in that PR.
- **Do:** file an issue for every missing layer (one issue may cover several layers of one correction), and put its reference in each registry cell it covers.
- **Don't:** record a correction as a memory line or a single hook and call it handled.
- **Don't:** count project memory as a layer.
  It is invisible to every other project ([`encode-reusable-feedback`](encode-reusable-feedback.md)).
- **Don't:** fill the audit cell with the gate again.
  An audit that reruns the gate's script is the same layer twice.
