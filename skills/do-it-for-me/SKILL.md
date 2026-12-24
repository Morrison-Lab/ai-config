---
name: do-it-for-me
description: "Do the step yourself; retry blocks, then lift auto mode. Aliases: difm."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
  - Grep
  - Glob
  - mcp__ccd_session_mgmt__get_session
  - mcp__ccd_session_mgmt__set_session_permission_mode
---

# do-it-for-me (difm)

The user is telling you to stop handing a step back and do it yourself.
It usually fires right after you reported a block ("denied", "needs your approval")
or offered a command for the user to run.

## When this fires

- The keyword `difm` or `do it for me`, bare or slashed.
- Close variants aimed at a step you just reported blocked or handed back:
  "you run it", "run it yourself".

## What it grants

Authority to run the specific step that was just blocked or handed back.
Each new blocked step needs its own `difm`.
It does not lift the prohibited-action rules.

## Procedure

1. **Name the step** in one clause: the exact command or action.
   When the step is a fetch that the session's network policy blocked (the agent proxy's 403 names the policy), a retry cannot pass and a mode switch does not lift it: request access to the host instead, with the built-in browser's `request_access` or an `update_environment` card, then retry the fetch ([`standing-habits-from-ezra`](../../shared/workflow/standing-habits-from-ezra.md#request-access-to-a-blocked-host);
   Ezra, 2026-12-10: "always request domain access").
   When GitHub refused the step from a cloud session (a 403 on a ruleset, Pages or repository-settings call) or it needs Ezra's own credentials, a retry here cannot pass either:
   run it on his computer instead, by starting Remote Control yourself with a brief that names the exact call, its target and the read-back to report
   ([`lab-operating-rules`](../../shared/workflow/lab-operating-rules.md#remote-control);
   Ezra, 2026-12-17: "do it for me, using local if needed").
   If the session could start on a cluster head (login) node, the brief also says to submit the work to the queue there and run nothing else on the node.
   Hand him settings steps only after every computer was tried or he declined the approval card.
2. **Run it as one command, exactly as before.**
   A classifier denial is a sample, not a wall.
   The mechanics and limits are in
   [`ask-for-manual-approval`](../../shared/workflow/ask-for-manual-approval.md):
   retry the identical command once, never rephrased.
3. **If it is denied again, turn auto mode off for this step, when the switch conditions hold.**
   Check the switch conditions in `ask-for-manual-approval`'s "When to switch or ask" first:
   a dispatched subagent reports up its dispatch chain instead,
   and in an `away` session, or a CI or `@claude` run, record a pending decision instead.
   For a merge, an action any allow route in that section covers, or one where the settings files and hooks that apply do not let you tell, never switch yourself:
   ask the user to switch out of auto mode.
   Otherwise, when `mcp__ccd_session_mgmt__set_session_permission_mode` is available,
   read the original mode with `mcp__ccd_session_mgmt__get_session`,
   switch the session to `default`, and run the command once.
   Restore the original mode right after that one step,
   even if a command failed or timed out:
   `difm` covers one step, so the stretch that `ask-for-manual-approval`'s "Say when it is over" ends is that step alone.
   When that tool is not available, ask the user to switch out of auto mode,
   naming the refused command and its stated reason.
   When you asked the user to switch, tell them right after the step that they can switch back.
   The self-switch, the stop conditions, and the managed-settings exception
   are in `ask-for-manual-approval`.
   How a standing grant interacts with a denial is in
   [`default-to-action-grants`](../../shared/workflow/default-to-action-grants.md).
4. **Verify and report in the past tense**:
   what ran, the read-back or exit status, and, when you switched modes yourself, that the original mode was restored.
   Count attempts honestly: "denied N times, succeeded on run N+1", never "cannot".

## What it does not grant

- A standing change to permission mode: auto mode is off for one step only.
- A wider step: same command, same target, nothing extra.
- Edits to settings files or allow rules: ask the user to add one if it would help.

## Relationship to other skills

- **[`dmmhyh`](../dmmhyh/SKILL.md)** makes you ask less.
  `difm` carries out a step already blocked or handed back.
- **[`daytb`](../daytb/SKILL.md)** decides a pending question.
  `difm` carries out a pending action.

## Anti-patterns

- Rephrasing the denied command instead of re-running it identically.
- Leaving auto mode off after the step.
- Offering a one-liner for the user to run when you can run it.
