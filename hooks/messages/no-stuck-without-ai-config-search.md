[hook: no-stuck-without-ai-config-search] This message says you are stuck or hands a step back to the user ({quote!r}),
but nothing since the user's last message searched ai-config.
Ezra, 2026-12-07: "always check ai-config before saying you're stuck" (ai-config#6542).
Search its skills/, shared/ and memories/ for the blocked action
(Grep with a path under the ai-config clone or ~/.claude/plugins/cache),
try the route it documents, then report.
Set ALLOW_STUCK_WITHOUT_AICONFIG_SEARCH=1 only when ai-config cannot be read here, and say so.
