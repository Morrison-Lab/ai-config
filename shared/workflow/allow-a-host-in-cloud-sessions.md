# Get a host allowed in cloud sessions

A cloud session's network follows its environment's allow list.
A refusal reading "no rule or network setting allows this host" is that list, not a fault in the tool.
Ezra, 2026-12-15: a blocked host is "not a valid excuse; ask for access",
and he asked that this procedure be remembered.

## Procedure

1. Name the blocked host from the `[agent-proxy]` line, and call `get_environment` with no argument to see which environment the session runs in.
2. If it is the built-in environment (`scope: built-in`, `editable_by_you: false`), nobody can edit it, and `update_environment` refuses it.
   Switch the project to an editable personal environment:
   [Project settings](https://claude.ai/code) then the Cloud environment menu, or ask Ezra to pick it there.
   Sessions cannot change environment while running, so the new environment applies to sessions started after the switch.
3. Call `get_environment` with the candidate's `environment_id` and read its `allowed_hosts` before proposing anything.
   "R with ai-config" (`env_01FsTeprQaVKBbsBxkWtNWMR`, checked 2026-12-15) already allows `github.io` and `*.github.io`, so GitHub Pages previews need no edit there.
4. If the host is missing and the session runs on an editable environment, call `update_environment` with `add_allowed_hosts` and one exact host.
   The call is the permission request: Ezra approves it on a card, so do not ask in chat first.
   Ezra prefers the exact host over a wildcard (2026-12-15: `morrison-lab.github.io`, not all of `*.github.io`).
5. If the session cannot be edited or moved, open `claude.ai/code` in the built-in browser on Ezra's computer, request his approval for the site, and edit the environment's network settings there.
6. Until the host is reachable, read the page another way (the built-in browser, `gh-pages`) and report that.

- **Do:** check which environment the session runs on first, then request the smallest allow-list change through the tool.
- **Don't:** tell Ezra the host "can't be reached from here" and stop, or ask in chat for permission the approval card already asks for.

Related: [`check-the-renders`](check-the-renders.md) for the preview check this unblocks.
