Refused: this posts a claim on {kind} {repo}#{number}, which another developer holds.

{signals}

Ezra, 2026-12-02: "always make sure to deconflict with other devs on prs and issues" (ai-config#6386).
Claiming over someone else's assignment, PR or stated claim duplicates their work or overwrites it.

Do instead:

  * leave it, pick other work, and tell the user who holds it; or
  * ask the user whether to coordinate with that person (a comment to an outside person is outward-facing, so it needs the user's go-ahead).

{override}=1 clears this refusal (env prefix, leading `export`, or the process environment) when the user named this item for you or the other developer handed it over.
Say which in the claim.
