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
A route found by trial in the session is not the whole list: ai-config records routes earlier sessions worked out, such as the [routes for a tag](../../memories/git-tags.md#create-or-move-a-tag-from-a-cloud-session) where a cloud proxy refuses tag pushes.
`hooks/no-stuck-without-ai-config-search.py` denies a stuck, hand-off or missing-access message with no ai-config search since the user's last message ([ai-config#6542](https://github.com/Morrison-Lab/ai-config/issues/6542)).

- **Do:** grep ai-config for the blocked action (a tag, a merge, a push) and try what it documents, then report what you tried, the documented routes included.
- **Don't:** list "every route I tried" from session trial and error alone.

The same search comes before saying that an access is missing.
On 2026-12-02 a thread told Ezra "there's no Canvas token on this machine", and the grading repository's `CANVAS.md` said where on that machine the token was ([ai-config#6411](https://github.com/Morrison-Lab/ai-config/issues/6411)).
On 2026-11-12 a coordinator said that it could not see each thread's live model, and `get_session` returned it ([ai-config#5526](https://github.com/Morrison-Lab/ai-config/issues/5526)).

- **Do:** read the access page of the repository the job is in, such as `CANVAS.md`, `README.md` or `CLAUDE.md`, and search memory for the service's name.
- **Do:** list the tools that could show the thing before saying it is not visible to you.
- **Don't:** search the home folder for tokens and passwords.
  A documented access has a page, and the permission check refuses the broad search.
- **Don't:** name one computer's route in a brief.
  Cite the access page, which covers each computer.

## Search before saying that a feature does not exist

Before telling the user that an API, a flag or a feature does not exist, or that you know of none, search online for it, and say what you searched.
On 2026-11-03 a session told Ezra "I know of no REST call for it" about GitHub's "relates to" link between issues.
Ezra asked "did you search online?", and one search found the GraphQL `addRelatesTo` mutation in GitHub's docs ([ai-config#4917](https://github.com/Morrison-Lab/ai-config/issues/4917)).
`hooks/no-stuck-without-ai-config-search.py` denies such a message with no web search, docs fetch or `--help` since the user's last message.
It leaves "not supported" and "cannot be done" to you and the reviewer, since ordinary reports use both.

- **Do:** write "GitHub's REST docs list no call for this, and its GraphQL docs have `addRelatesTo`".
- **Do:** when a route is blocked here, such as GraphQL in a cloud session, say that it is blocked, and find a session that has it.
- **Don't:** read a blocked route, or your own memory, as proof that the feature is missing.

## Count Claude among the models you can run

When a task needs a model to answer, compare against or grade with, the session's own model is already available: an `Agent` call with `model` set runs Claude with no key, credit or network change.
Try it before asking the user for an external route such as an OpenRouter key, provider credit or a new allowed host (Ezra, 2026-12-19: "why not use claude as a big model?").
For a comparison, brief the subagent with the prompts only, never the answer key, so its answers are blind.
An external route is still the right ask when the task needs a model Claude cannot stand in for, such as the small model under test.
Say in the message why a Claude subagent will not do.
`hooks/no-model-route-ask-before-subagent.py` denies an ask with neither that reason nor an `Agent` call with `model` set in the session ([ai-config#6938](https://github.com/Morrison-Lab/ai-config/issues/6938));
the reviewer layer is "Outside model route asked for when a Claude subagent would do" in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#outside-model-route-asked-for-when-a-claude-subagent-would-do).

- **Do:** run the "big model" baseline as a Claude subagent with `model` set and no answer key, then report it beside the external models.
- **Don't:** ask the user to add a key or buy credit for a frontier model when a Claude subagent answers the same prompts.
