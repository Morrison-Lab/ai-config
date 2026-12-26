# Isolate unattended sessions, and split commands that need approval

Agents have deleted whole projects and gone around a refused `sudo` ([ai-config#2055](https://github.com/Morrison-Lab/ai-config/issues/2055) links the reports, which are forum posts and not verified).
Guards refuse the commands they recognize ([`destructive-actions-catalog`](destructive-actions-catalog.md)).
This fragment covers what is left: how much a session can reach, and what a person sees when asked to approve a command.

## What each kind of isolation limits

| Setup | What it limits |
| --- | --- |
| Git worktree | Nothing about access. It keeps sessions from overwriting each other's files ([`shared-git-state`](shared-git-state.md)). |
| Bash sandbox | Shell commands and the programs they start. File tools, hooks and MCP servers run outside it. |
| Sandbox runtime, dev container, or your own container or virtual machine | The whole Claude Code process. |
| Cloud session | Shell commands and file edits, which run in a hosted virtual machine by default. |

The last three rows follow the Claude Code page [Choose a sandbox environment](https://code.claude.com/docs/en/sandbox-environments), read 2026-12-26.
[Another page](https://code.claude.com/docs/en/sandboxing) says that the Bash sandbox "isn't a security boundary", because Claude can rerun a command outside it.

No setup protects what is inside it.
A session with network access can send out any file it can read, and a session that can write to the project can change its code.

## Running unattended

- **Do:** run a session that skips permission prompts inside a container, a virtual machine or the sandbox runtime.
  The same page says to always do this.
- **Do:** prefer a cloud session for long unattended work that needs nothing from a person's own machine.
- **Do:** give the session only the credentials its task needs, limited to one repository or short-lived where possible.
- **Don't:** mount `~/.ssh` or a cloud credential file into a container.
- **Don't:** call a worktree, or the Bash sandbox alone, protection against a harmful command.

## Asking a person to approve a command

A person who approves a long chained command approves every part of it, and a deletion in the middle is easy to miss.

- **Do:** put a command that deletes, overwrites, changes permissions or needs `sudo` in a call of its own, with literal paths.
- **Do:** say in the request what the command destroys or changes, and whether it can be undone.
- **Don't:** join such a command to harmless ones with `&&`, `;` or a pipe, or hide it in `bash -c`, `eval`, an encoded string or a script the person has not seen.
- **Don't:** reach the refused result another way, such as starting a root shell after `sudo` was refused.
  Follow [`ask-for-manual-approval`](ask-for-manual-approval.md).

One safe exception is a cleanup of a directory that the same command created with `mktemp -d`.

No hook decides this.
A chained command is normal, and whether a request states its risk plainly takes judgment.
The base guard already reads each command for the destructive forms it knows, and [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#isolation-and-bundled-approvals) looks for the rest.
