Before asking the human user a question, try to answer it yourself first ---
web search, documentation, codebase search (`Grep`/`Glob`/`Read`), an `Explore`
or general-purpose subagent, an MCP tool, or any other AI-assisted lookup
available in the session. Only escalate to the human once that research is
exhausted and the answer is still missing.

Reserve human questions for what's genuinely theirs to supply:

- **Their preference or subjective judgment** --- which of several reasonable
  designs they want, a naming/style call with no objectively right answer.
- **Authorization** --- a destructive, high-stakes, or irreversible action; a
  decision the repo's own policy marks as needing a human call (see
  `fully-clean.md`'s deadlock-escalation and `ardi.md`'s merge-gating cases).
  `AskUserQuestion`'s own tool description states this directly: use it "only
  when you are blocked on a decision that is genuinely the user's to make."
- **Information only they have** --- credentials, private context, something
  not written down anywhere a tool can reach.
- **A genuinely ambiguous or architecturally significant decision** ---
  research narrows ambiguity but doesn't always resolve it.

A question that research *could* have answered --- "what does this error
mean," "does this library support X," "what's the current API for Y" --- is a
research task, not a question for the human. Asking it anyway costs them a
context-switch and a wait for something the session could have resolved on
its own.
Similarly, when asked whether a policy, standing grant, or permission exists,
search the full policy corpus (`AGENTS.md`, `CLAUDE.md`, `memories/`, `shared/`,
and open issues) before answering "no" --- never falsely deny an existing policy
because of a partial search (see [`grep-is-not-coverage`](grep-is-not-coverage.md)).

This is the question-asking-specific instance of
[`growth-mindset`](growth-mindset.md)'s broader "go get the resource instead
of accepting the limitation" bias: there, the resource is a tool, package, or
upstream fix; here, the resource is the answer itself, and the tool to get it
is research rather than an interruption.

Don't over-apply this: it narrows *when* to ask, not whether to ask at all.
A genuine blocker is still a genuine blocker --- see the top-level system
guidance on `AskUserQuestion`. Research first; ask when research runs out.

## Check ai-config before saying you are stuck

Before telling the user a step is blocked, or handing it back for them to do, search ai-config's `skills/`, `shared/` and `memories/` for the blocked action and try the route it documents (Ezra, 2026-12-07: "always check ai-config before saying you're stuck").
A route found by trial in the session is not the whole list: ai-config records routes earlier sessions worked out, such as the `slide-tag` skill's repository workflow for creating a tag where a cloud proxy refuses tag pushes.
`hooks/no-stuck-without-ai-config-search.py` denies a stuck or hand-off message with no ai-config search since the user's last message ([ai-config#6542](https://github.com/Morrison-Lab/ai-config/issues/6542)).

- **Do:** grep ai-config for the blocked action (a tag, a merge, a push) and try what it documents, then report what you tried, the documented routes included.
- **Don't:** list "every route I tried" from session trial and error alone.
