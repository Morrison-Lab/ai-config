[hook: no-wait-for-hosted-minutes] This text puts work off until GitHub-hosted minutes or billing come back.
Ezra, 2026-12-25: "never wait for github minutes".
Move the refused job in this turn, then say where it runs.
R checks, tests and renders go to the WWU cluster through gha's `condor-batch` action.
Small API jobs and AI reviews in a private repository go to `private-runner`.
A macOS or Windows job becomes manual (`workflow_dispatch`) and blocks nothing.
A reminder he asked for passes with `initiation: human_request`
(shared/workflow/lab-operating-rules.md#actions-budget).
