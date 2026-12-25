[hook: no-unread-repo-visibility-claim] This text calls {repo} public:
"{sentence}"
{state}

Read the field first:

    python3 {script} {repo}

It prints `private=false` for a public repository, and the claim then passes for 24 hours.
On `private=true`, correct the sentence.
A page that loads is not evidence, because a proxy or a signed-in browser can add credentials.
If the field cannot be read from this session,
say that the visibility was not checked,
or name another source and, for a shell command, prefix it with `ALLOW_REPO_PUBLIC_CLAIM=1`.
Rule: shared/writing/fact-check-prose.md, "An availability claim needs the live state". ai-config#7348.
