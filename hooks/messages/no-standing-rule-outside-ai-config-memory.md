[hook: no-standing-rule-outside-ai-config] This memory write records a rule from Ezra
and names no home for it outside project memory.
Project memory is read only by this project,
so a rule kept there never reaches other projects, repositories or agents
(shared/workflow/global-by-default.md).
Ezra, 2026-12-07, after two rules were saved only to a project's memory index:
"why do you keep doing that?" and "stop making this mistake".

Record the rule in Morrison-Lab/ai-config first
(a hook, with its prose in a shared/ fragment),
or in psw for a prose rule and gha for a check,
then write the memory line with its home:
`ai-config#<PR>`, `ai-config/<path>`, or a psw, psc or gha issue or PR.
When Ezra scoped the rule to this one project,
add `project-only: <his words>` to the line instead.
