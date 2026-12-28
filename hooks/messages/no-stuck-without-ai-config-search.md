[hook: no-stuck-without-ai-config-search] This message says you are stuck, lack an access, or hand a step back to the user ({quote!r}),
but nothing since the user's last message searched ai-config.
Ezra, 2026-12-07: "always check ai-config before saying you're stuck" (ai-config#6542).
Search its skills/, shared/ and memories/ for the blocked action
(Grep with a path under the ai-config clone or ~/.claude/plugins/cache,
or `gh api -X GET search/code -f q='repo:Morrison-Lab/ai-config <words>'` where there is no clone),
read the access page of the repo the job is in (such as `CANVAS.md`, `README.md` or `CLAUDE.md`) when a token or login seems missing,
list the tools that could show the thing when you say it is not visible to you (`get_session` shows a thread's model, for example),
try the route you find, then report.
Listing a folder or reading one file does not count as a search.
