Every algorithmic check has two companions: an instruction to the writer that prevents the defect, and an instruction to the reviewer agent that looks for it.
Ezra, 2026-11-09, on a check that flags content removed without landing anywhere else (gha#1791): "every algorithmic check should also have corresponding writer and reviewer instructions, to create defense in depth".

This is [defense in depth](https://morrison-lab.github.io/psc/chapters/coding-practices.html#sec-defense-in-depth) applied to the lab's own checks.
Each guarantee gets layers that fail for different reasons, and each layer works without the others:

- **The check** decides what a computation can decide, and fails the PR.
- **The writer instruction** names the rule where the author reads it before writing, so the defect is not introduced.
- **The reviewer instruction** names the rule in the reviewer agent's checklist, so a reviewer looks for it when the check is absent, skipped, misconfigured or blind to the case.

A check alone fails silently when it is not run, when its detector matches nothing, or when the defect has a shape it cannot see.
An instruction alone is context a session reads past ([ai-config#4741](https://github.com/Morrison-Lab/ai-config/issues/4741)).
Together a defect has to slip through three unrelated layers.

## What a new check ships with

A PR that adds an algorithmic check (a `gha` workflow or script, a hook, a `scripts/check-*.py`) also adds or updates:

- a writer instruction in the fragment that owns the rule, stated as a Do/Don't pair in the example format that document already uses (an ai-config fragment uses bold **Do:** and **Don't:** bullets, while a psw chapter uses a `> ❌` and `> ✅` blockquote pair, and [psw#553](https://github.com/Morrison-Lab/psw/pull/553) was flagged for the first inside the second);
- a reviewer instruction in the checklist of [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md), or of the reviewer agent that owns the domain (`prose-fact-checker`, `hallucination-detector` and the others in `.claude/agents/`);
- a link from each layer to the other two, so a reader who finds one finds all three.

The PR description names the three layers.

## Writing the layers so they are independent

- The reviewer instruction describes the defect, not the check's name, so it still applies when the check is off.
  "Content removed from a page appears elsewhere or the diff says why" is a defect.
  "Pass the content-preservation check" is not.
- The reviewer does not run the check's script and report its output as its own finding.
  It reads the diff, because a reviewer that repeats the check's verdict is the same layer twice.
- The writer instruction states the rule's reason, so an author can apply it to a case the check's pattern does not match.

## When a check catches you

A check that denies, fails or warns on your own work has shown that its writer instruction did not stop you.
Ezra, 2026-12-08: "any time you catch a mistake with an automated check or hook, revise your skillset to avoid making that mistake again in the first place".

Fixing the call and resending it discharges the call.
It does not discharge the lesson, because the next session reads the same instruction and makes the same first draft.
So, in the same turn as the fix, strengthen the writer layer:

1. Find the writer instruction the check names (its deny text, its docstring, or the fragment that links it).
2. Ask why it did not fire while you wrote.
   Usually it lives somewhere you do not read before this kind of action, or it states the rule without the form to write.
3. Move or sharpen it: put the rule where the writer reads it before writing (the skill for that action, the fragment the task loads, or, for a rule every session needs, the always-on header that `hooks/inject-core-rules.py` injects), and give the exact form as a **Do** example.
4. If the instruction was already in front of you and clear, say so and record why you read past it, rather than adding a second copy.

`hooks/remind-ums-on-trigger-events.py` names this step whenever the previous tool result is a hook denial.
The `ums` skill's checklist asks whether a check caught you during the session.
A warning that does not block leaves no error in the transcript, so no hook sees it: treat a warning that fired on you the same way by hand.

The 2026-12-08 coordinator posts are the case that prompted this.
One post was denied by `hooks/no-unlinked-session-mention.py` for "PR 226" with no link, the resend was denied again for an unlinked "the thread", and `hooks/warn-pr-without-thread-link.py` warned on a third point.
All three rules were already in [`link-forge-artifacts`](../writing/link-forge-artifacts.md), which a coordinator does not read before posting, so [ai-config#6555](https://github.com/Morrison-Lab/ai-config/issues/6555) added the link forms to the always-on header every session starts with.
The thread that wrote this section was denied twice by `hooks/no-interpreter-heredoc.py` for a `python3 - <<EOF` patch script holding a backtick.
That rule was in `CLAUDE.md` and in front of it, but the harness's own tool description suggests heredocs for file edits, and the suggestion won.
So the same PR put that rule in the always-on header too, with a line saying the harness note does not override it.

- **Do:** after a hook denies a call, fix the call and also strengthen the writer instruction for its rule, in the place you read before writing.
- **Do:** treat a warning that fired on your own work as a catch too.
- **Don't:** resend the corrected call and move on, leaving the instruction that failed to prevent the mistake unchanged.
- **Don't:** copy the rule into a second file when the first one was already in front of you.
  Fix why it was read past instead.

## Existing checks

A check that lacks a writer or reviewer layer gets one issue naming the check and the missing layer, labeled `ai-authored` with its model and priority labels.
Do not fix them in one sweep.

- **Do:** ship the writer and reviewer instruction in the PR that adds the check.
- **Do:** write the reviewer instruction against the defect.
- **Don't:** treat a passing check as the reviewer's answer.
- **Don't:** add the instruction to one agent and call the check covered.

## The check for this rule

`scripts/check-check-has-instructions.py` ([ai-config#5174](https://github.com/Morrison-Lab/ai-config/issues/5174)) fails a PR that adds a `scripts/check-*.py` script or a hook without also changing a writer instruction (a `.md` under `shared/`, `AGENTS.md`, `CLAUDE.md` or a `SKILL.md`) and a reviewer instruction (`.claude/agents/*.md`).
A PR that cannot supply a layer puts `check-instructions: exempt - <reason>` in its body.
It sees only added files, so a check added as a workflow in another repository, or a layer that is present but vacuous, still needs the reviewer's checklist item.
Every new `hooks/<name>.py` counts as a check, a maintenance hook that enforces nothing included.
The job reads the body from the push's event payload, and `validate.yml` does not run on `edited`, so a line added to the body later takes effect only at the next push;
a re-run reuses the old payload.

- **Do:** write the exemption line into the PR body when you create the PR.
- **Don't:** add it after a red run and wait for a re-run to pass (ai-config#6060, 2026-11-21).
