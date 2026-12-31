# GitHub API routes in remote sessions: gates, identities, and reads that fail

Satellite of [`github-mcp-tools.md`](github-mcp-tools.md), split when that file reached its 1,250-line limit ([#1306](https://github.com/Morrison-Lab/ai-config/issues/1306)).
[`github-remote-sessions.md`](github-remote-sessions.md) covers GitHub access from bash.

- **The raw REST API and the `mcp__github__*` tools can be gated
  independently, per ORG --- so a REST `403` is not evidence the repo is
  unreachable.** <!-- dynamic-note: allow -->
  [`github-remote-sessions.md`](github-remote-sessions.md)'s
  "GitHub access from bash in remote/web sessions"
  section is right that REST from bash can be scope-limited rather than
  absent, and it used to add that switching to the MCP tools "does not get
  around a `403`" because they share one repo list.
  That held in the session that wrote it and does not hold generally.
  Measured 2026-08-16, three calls in one command from one session:

  | call | result |
  | --- | --- |
  | `GET /repos/Lacaedemon/sparta/pulls/1303` | `200` |
  | `GET /repos/Morrison-Lab/ai-config/pulls/1538` | `403` |
  | `GET /user` | `200`, `login: dem-extra1` |

  The MCP tools reached `Morrison-Lab/ai-config` throughout the same minutes
  --- reading its checks, its review threads, and merging a PR there --- so
  the two surfaces genuinely disagreed about one org rather than one being
  stale.

  **Read the `403` body, because the two denials have different remedies and
  only one of them is `add_repo`.**
  The per-repo denial that section documents says "Use add_repo to request
  access".
  This one says "GitHub access is not enabled for this session.
  An org admin must connect the Claude GitHub App for this organization",
  which is an org-level app connection --- nothing a session can grant
  itself, and nothing `add_repo` addresses.
  So a session can hold full MCP access to an org whose REST path is closed,
  which is exactly the shape that makes "the API is unreachable" the wrong
  conclusion to draw from a single `curl`.

  The practical consequence is which client to build a workflow on.
  Anything that must edit a PR body from the raw API --- the marker-preserving
  PATCH that `Lacaedemon/sparta`'s own memory prescribes, since the MCP read
  strips HTML comments --- works only where REST is open for that org, and
  has to be re-checked per org rather than per session.

  Note also that `GET /user` answered `dem-extra1` here, where sparta's entry
  records `the repository owner` for that same raw-API read.
  Read that against the table carefully: the table's rows are WRITES, so its
  raw-API row is `claude[bot]`, and the `the repository owner` figure for a raw-API read
  lives in that entry's prose instead --- which is the disagreement it cites
  as its reason for ruling `GET /user` out as an identity signal at all.
  That is the entry behaving as its own caveat says: the measurements are
  per-session, so re-measure rather than carrying one across.

  - **Do:** try the MCP tool after a raw-REST `403`, and read the `403` body
    before deciding what the denial is.
  - **Do:** treat "which client can reach this org" as a per-org question you
    measure, not a session-wide property.
  - **Don't:** read a REST `403` as the repo being out of scope; the MCP
    tools may have it, and `add_repo` may be the wrong remedy entirely.
  - **Don't:** commit a workflow to the raw-API path for an org without
    checking that path answers for that org first.
- **A per-client identity table is a CONTAINER measurement, so its rows do not
  travel --- and the row that disagrees is the WRITE row, which is the one the
  table itself says to trust.**
  `Lacaedemon/sparta`'s `.claude/memories/sparta.md` carries an identity table
  under "A session writes under TWO identities here", mapping each client to
  the login its writes are attributed to: MCP tools to `the repository owner`, the raw
  API to `claude[bot]`, and the `gh` CLI to `dem-extra1`.
  Its framing is already careful --- "the client makes the identity, not the
  session", and do not generalize a row to a client you did not measure.
  What it lacks is a second data point showing which axis actually varies.

  The entry above notes that `GET /user` answered `dem-extra1` rather than the
  table's raw-API row, and correctly declines to make much of it, because that
  same sparta entry rules a `GET /user` probe out as an identity signal.
  The measurement below is not rulable out on those grounds, because it is
  exactly the signal that entry names as the reliable one: **the attributed
  author of a write you actually made.**

  Measured 2026-08-16, in this container:

  | write | client | `user.login` |
  | --- | --- | --- |
  | `Morrison-Lab/ai-config#1539` opened | `mcp__github__create_pull_request` | `dem-extra1` |

  The table predicts `the repository owner` for that client and got `dem-extra1`, on the
  one surface the sparta entry names as reliable.
  So the varying axis is the **container**, not only the client, and a row
  read out of that table is a measurement with an expiry rather than a lookup.

  **The practical cost is a skipped reviewer request, which is why this is
  worth more than a footnote.**
  That same sparta entry records, correctly for its own container, that
  requesting `the repository owner` on a `the repository owner`-authored PR returns `422`, since
  GitHub rejects a review request naming the PR's own author --- and tells you
  not to spend a round diagnosing it.
  Carried into a container where MCP writes as `dem-extra1`, that reads as
  "the reviewer request will be rejected", and the natural response is to skip
  it.
  Measured instead, on `Lacaedemon/sparta#1303` (author `dem-extra1`):
  `POST .../pulls/1303/requested_reviewers` with `the repository owner` returned **201**.
  The `422` is a fact about the author-equals-reviewer collision, not about the
  client --- so it fires only when the container's own MCP identity happens to
  be the reviewer you are requesting.

  - **Do:** re-derive the identity by reading `user.login` on a write you just
    made, per that entry's own rule, rather than reading its table.
  - **Do:** attempt the reviewer request and read the status; a `201` and a
    `422` are one call apart and the wrong guess costs a review.
  - **Don't:** carry an identity row from another repo's memory, or from
    another container, into a claim about this one.
  - **Don't:** read the `422` as a property of the MCP client --- it is the
    author-equals-reviewer collision, and it does not arise when the two
    logins differ.

- **Recurrence of the raw-REST no-review trap, with the rule loaded, and
  what the recurrence added (2026-09-04).**
  [`github-remote-sessions.md`](github-remote-sessions.md)'s "Two
  consequences follow" bullet already records, from the day before, that a
  PR created by `POST /pulls` sends `pull_request.opened` as the bot, gets
  no automatic review, shows a green run with every `review /` job
  skipped, and that a bot comment's `author_association` is `CONTRIBUTOR`;
  [`claude-bot-workflows.md`](claude-bot-workflows.md)'s "A bot-sender push
  never triggers the ai-config review workflow" bullet carries the same
  run-green-jobs-skipped shape.
  Ten PRs (ai-config#3220 through #3229) were opened by `POST /pulls`
  anyway, for the convenience of a loop, and the claim comments posted the
  same way.
  Three things those entries do not say.

  Each workflow declines on its own `if:`.
  `jules-review.yml` requires `github.event.issue.pull_request`, an
  `@jules` mention, and an `author_association` of OWNER, MEMBER, or
  COLLABORATOR;
  its ten runs on the bot's claim comments failed the association alone,
  and eleven more on the bot's issue comments (ten link-backs and one
  wave summary) failed the pull-request and mention conjuncts as well.
  `antigravity-review.yml` accepts a `workflow_dispatch` outright and
  otherwise requires the same pull-request and association conjuncts plus
  an `@agy` or `@antigravity` mention, so on the mention it skipped under
  every sender, the user's included.
  `jules-review.yml` declares only `issue_comment`, so it has no dispatch
  route and needed the re-posted mention where `claude-review.yml` and
  `antigravity-review.yml` could be dispatched.
  Read the `on:` and the `if:` before naming the gate.

  The MCP tools write where the raw route fails for two different
  reasons: GitHub refuses the raw `POST .../dispatches` outright (the
  App token lacks `actions: write`), while a raw mention comment is
  accepted and then ignored by the association gate.
  `mcp__github__actions_run_trigger` with `inputs.pr_number`
  queued `claude-review.yml` for nine PRs under `d-morrison` in one batch
  (eight verdicts; #3220's run was cancelled by the push that followed
  it), and `mcp__github__add_issue_comment` re-posted the mention so Jules
  started on all ten within a minute.
  The MCP writes carried `d-morrison` in this container on 2026-09-04;
  re-derive that per the entry above rather than carrying it.
  `github-remote-sessions.md`'s "Don't reach for `workflow_dispatch` or an
  `@claude review` comment" bullet covers the raw-API route and points
  here for the MCP route.

  Where a dispatched run's check-runs land depends on the `ref` the
  dispatch passed, not on its being a dispatch.
  The nine runs above were dispatched on `main` with the PR named only by
  `inputs.pr_number`, so their check-runs attached to `main`'s tip and
  the PR heads kept the bot-sender run's `skipped` rows;
  a run dispatched on the PR's own branch as `ref` (#3239, run
  33925727681, 2026-09-04) attached its check-runs to that PR head.
  #3228 merged with the head's `require-clean-verdict` reading `skipped`
  while the dispatch run's copy had failed on `verdict: unrecognized`
  (ai-config#3233).
  For a review dispatched on another ref, read that run's jobs, not the
  head's check-runs.

  - **Do:** open PRs and post reviewer mentions through the client whose
    writes carry the user's login.
  - **Do:** dispatch on the PR's branch as `ref`, and read the dispatch
    run's jobs when a review was dispatched on any other ref.
  - **Do:** read each review workflow's `on:` and `if:` before naming
    why it skipped.
  - **Don't:** attribute a skip to the sender's association alone, or
    assume every review workflow has a dispatch route.
  - **Don't:** open PRs by raw REST for the convenience of a loop; the
    entry from the day before already said what that costs.
  - **Don't:** read a head check-run row after a dispatch as that
    dispatch's verdict gate.

- **The REST-backed reads can 404 while the GraphQL-backed ones succeed in the
  same container, against the same PR --- so a review verdict can be
  unreachable by every API route the session has and still arrive by webhook.**
  Measured 2026-08-17 against `Morrison-Lab/ai-config#1580`, all in one
  session, minutes apart:

  | call | backing | result |
  | --- | --- | --- |
  | `pull_request_read` `get_comments` | REST | **404** |
  | `pull_request_read` `get_reviews` | REST | **404** |
  | `issue_read` `get_comments` | REST | **404** |
  | `pull_request_read` `get_review_comments` | GraphQL | 200, `totalCount: 0` |
  | `pull_request_read` `get` | --- | 200 |
  | `pull_request_read` `get_check_runs` | --- | 200, 8 runs |
  | `get_job_logs` | --- | 200 |
  | raw `curl` to `api.github.com/.../issues/1580/comments` | REST | **403** |

  The 403 is the org-policy denial this file records elsewhere --- `GitHub
  access is not enabled for this session. An org admin must connect the Claude
  GitHub App for this organization.` --- so it is a policy refusal rather than a
  transient error, and retrying it is wasted.

  **Run the negative control before diagnosing the PR.**
  The first 404 reads as a fact about `#1580`: a permissions oddity, a
  transferred issue, a deleted comment.
  Repeating the identical call against a **different** PR is what converts it
  into a fact about the *route* --- `issue_read` `get_comments` on `#1578`
  returned the same 404, which is the reading that stopped the investigation
  going one PR deeper.
  This is
  [`validate-instruments`](../shared/workflow/validate-instruments.md)'s
  "A negative control must enter at the real input" rule with the polarity
  reversed: there a control establishes that a detector can report a finding,
  and here it establishes that a failure is not about the subject.

  **The consequence is a routing fact rather than a blocker.**
  `subscribe_pr_activity`'s webhook stream carried the full
  `**Claude finished review**` body, including the `### Verdict`, while no
  available read route would return it --- so on a PR you are subscribed to,
  the wake envelope is a first-class surface for the verdict, not merely a
  notification that one exists.
  `CLAUDE.md`'s standing instruction to subscribe to every PR you open is what
  made that surface available; a session that had skipped it would have had no
  route at all.

  - **Do:** re-run a 404-ing read against a second PR before concluding
    anything about the first.
  - **Do:** read the verdict out of the subscription wake when the comment
    routes refuse, rather than treating the PR as unreadable.
  - **Don't:** read a REST-route 404 as covering the GraphQL-backed reads ---
    `get_review_comments`, `get`, and `get_check_runs` answered normally in the
    same minute.
  - **Don't:** retry the raw-API 403; it names an org-admin action, so nothing
    this session does changes it.

- **`get_job_logs`' `tail_lines` defaults to 500, and both directions off that
  default fail differently.**
  Passing `tail_lines: 200` under-fetches --- *below* the tool's own default,
  which is the tell that the number was chosen rather than derived --- and on a
  `claude-review` job the trailing 200 lines are workflow plumbing, so the
  verdict text is not in them.
  Correcting to `tail_lines: 3000` then exceeded the response token limit
  outright: 171,956 characters, rejected and spilled to a scratch file whose
  single-line-per-record shape defeats `Read`'s `offset`/`limit` chunking, so
  recovering it needs character-range slicing rather than a re-read.

  So the two failures bracket a window rather than pointing the same way, and
  neither announces which side you are on.
  Read the default as the starting point and widen once, and treat a
  size-limit rejection as a prompt to find a different surface rather than to
  keep halving --- here the webhook above delivered the same content in full.

- **`pull_request_read` `get_files` is a fourth REST-backed route that 404s,
  and local git is the working fallback rather than another API call.**
  The REST-versus-GraphQL table above lists `get_comments`, `get_reviews`, and
  `issue_read` `get_comments`.
  `get_files` behaves identically: 404 for all four PRs tried (#1566, #1576,
  #1580, #1581) in the same container where the GraphQL-backed reads succeeded
  minutes earlier.
  Keep a number out of that list unless it is a PR --- `get_files` against an
  issue number 404s whatever the route does, so it cannot witness a route
  defect.

  That matters most for the merge-order check `CLAUDE.md` requires before
  asserting two PRs are disjoint, since deriving a PR's file set is exactly
  what `get_files` exists for.
  `scripts/pr-sweep.py` cannot stand in here either --- it shells out to `gh`,
  which is absent from this environment --- so derive the sets from sweep refs
  instead:

  ```bash
  git fetch origin "+refs/pull/*/head:refs/sweep/pr/*" -q
  git diff --name-only "$(git merge-base origin/main refs/sweep/pr/$PR)" refs/sweep/pr/$PR
  ```

  - **Do:** fall back to local sweep refs for a file set, and say in the PR
    body that the API route was unavailable.
  - **Don't:** read a `get_files` 404 as a fact about the PR; it is the same
    route defect the three reads above show.

- **A 503 is transient and worth retrying, unlike the 404 and the 403 ---
  three distinct failure classes that a single "the API is broken" reading
  conflates.**
  `503 No server is currently available to service your request` arrived twice
  in a row on `issue_read` `get` for #1547 and succeeded on the third attempt,
  and once on `merge_pull_request` for #1581, succeeding on an immediate
  identical retry.
  So it fires on reads and on writes alike, and a merge that 503s has not
  necessarily failed to merge --- re-read the PR's `merged` field before
  assuming either outcome.

  The other two are not retryable at all.
  A 404 on the REST-backed routes above is a route defect, so every retry
  returns it.
  The raw-REST 403 names an org-admin action, so nothing this session does
  changes it.

  - **Do:** retry a 503 immediately, and verify the resulting state rather
    than the call's status when the call was a write.
  - **Don't:** retry a 404 or a 403 --- one is a broken route and the other is
    a policy denial.

- **Two shapes to expect when reading workflow runs through the MCP tools.**
  `actions_list` `list_workflow_runs` exceeds the response token limit even at
  `per_page: 3` --- measured at 111,922 characters --- and spills to a scratch
  file whose single-line payload defeats `Read`'s `offset`/`limit`, so it needs
  character-range slicing to recover.
  And a `queued` run object carries no `conclusion` key at all, absent rather
  than null, so iterating runs needs `r.get('conclusion', '-')` rather than
  `r['conclusion']`.

  - **Do:** reach for `get_check_runs` on a specific head before listing runs,
    and use `.get()` on any field a non-terminal run may not carry.
  - **Don't:** lower `per_page` in the hope of fitting the response; three was
    already 111,922 characters.

- **The `tail_lines` window is narrower than the defaults-to-500 bullet above
  implies, and it excludes that default itself.**
  Measured against two `claude-review` jobs: `120` returns workflow plumbing
  only, while `300` returns 54,182 characters, `600` returns 77,823, and
  `3000` returns 171,956 --- each of the last three rejected by the response
  token limit.

  So the usable band sits somewhere between 120 and 300 for a log of that
  size, which puts the default of 500 outside it.
  That last step is a deduction rather than a measurement, and a safe one:
  `tail_lines` returns the last N lines, so a larger N yields a superset and
  cannot come back smaller than 300's 54,182 characters.
  A band that narrow is not worth aiming at either, since its upper edge moves
  with a log length you do not know before fetching.

  - **Do:** read a verdict from the webhook stream or a posted review comment,
    and keep `get_job_logs` for one step's error text once you know which step
    failed.
  - **Don't:** tune `tail_lines` toward the default hoping the response will
    fit --- 300 already overflows, so 500 cannot.

- **An issue read that answers HTTP 410 has two meanings.**
  The issue was deleted, or the repository has Issues turned off;
  in the second case a pull request with that number still exists,
  and only the pulls route answers for it
  ([ai-config#7826](https://github.com/Morrison-Lab/ai-config/pull/7826)).

  - **Do:** on a 410 from `repos/<owner>/<repo>/issues/<n>`, read `repos/<owner>/<repo>/pulls/<n>` before calling the number missing.
  - **Don't:** treat every 410 as a deleted issue.
