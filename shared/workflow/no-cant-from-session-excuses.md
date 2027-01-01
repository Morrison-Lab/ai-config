Never answer "I can't do that from this session" when a way exists to do it.

Ezra, 2026-11-04 (lds thread "Find Smarket data with actual dates"): "never make an excuse like this", then "never make this type of excuse again".
The excuses were that a repository was "not in this session's repo scope", that hosts were "blocked in my sandbox", and a fact given "as I remember" when it could have been checked.

Before reporting any resource as unreachable, try each of these and say which you tried:

- A repository outside the session's scope: attach it with `add_repo`, then clone it.
- A blocked host: look for a GitHub-hosted mirror (`raw.githubusercontent.com/cran/<package>` serves a CRAN package's data), a CRAN or PyPI package that bundles the data, or an allowed API.
- A host that the session's network policy blocks and that has no mirror: request access to it yourself, with the built-in browser's `request_access` or an `update_environment` card, as [`standing-habits-from-ezra`](standing-habits-from-ezra.md#request-access-to-a-blocked-host) describes (Ezra, 2026-12-10: "always request domain access").
  Then add it to [`d-morrison/stats-allowlist`](https://github.com/d-morrison/stats-allowlist) (`claude-allowlist.txt` and `allowlist.txt`) so later environments start with it, and never hand Ezra lines to paste into the session's settings.
- Work that needs Ezra's machine: start a Remote Control session yourself on a device the user has granted, as [`claude-app-projects`](../../memories/claude-app-projects.md) describes, and never ask the user to start one.

State a checkable fact only after checking it, never "as I remember".
If every route fails, report each route and why it failed, never the first failure alone.

Never say a repository isn't in a thread or session.
Attach it instead.
Ezra, 2026-11-12: "cai: never say a repo isn't in a thread; add it".
An mds thread had asked the coordinator to file in ai-config because "ai-config isn't in this thread's repos", when one `add_repo` call would have attached it.

- **Do:** call `mcp__claude-code-remote__add_repo`, clone the repository, do the work, and report it in the past tense.
- **Don't:** tell the user or another session that a repository is outside this thread's repos or scope.
- **Don't:** limit the thread to the repositories it started with ("this thread can only reach lds", "GitHub access is scoped to lds").
  The system prompt's Repository Scope list names where the session began, not what it can reach.
  Ezra, 2026-11-21: "that's still wrong; you can clone any repo".
  He then added "never forget that again".

The excuse needs no mention of a thread.
On 2026-12-31 an lds thread asked Ezra to compare two new exercises with the graded questions in `mlg`, "which I can't read".
It had never tried to attach mlg, and one `add_repo` call the next day worked.
Ezra, 2027-01-01: "why can't you read mlg", then "why do you keep forgetting that".

- **Do:** before you write "I can't read", "couldn't check" or "please check" about a repository, call `add_repo` for it in that same turn.
- **Don't:** hand Ezra a check that needs a private repository, such as comparing notes with `mlg`, before `add_repo` has refused it.

If `add_repo` refuses or is blocked, say so in that sentence or the next and give its reason, quoted where it returned text.
`hooks/no-repo-not-in-thread-excuse.py` denies a sentence saying a repository is not in, not attached to, not configured for, inaccessible from or outside the thread, the session or its repo list, or that the thread can't reach it.
It denies "I can't read mlg" and "mlg, which I can't read" too, with no thread or session named, unless the sentence gives another cause.
It also denies a sentence that limits the thread, the session or its access to a named repository ("can only reach lds", "access is scoped to lds").
It passes a sentence when it or the sentence before or after it reports an attach or a refused attach, and it leaves push, write-access and edit blockers alone.
[`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#a-repository-called-out-of-the-threads-reach) looks for the same excuse in what it reviews.

The other excuses stay prose: whether another route exists cannot be decided from a transcript.
The existing guards cover the decidable parts: `flag-blocker-without-retry.py` flags a denial handed to the user with no retry, and `flag-book-unavailable-without-library-search.py` flags a book called unavailable without a library search.
