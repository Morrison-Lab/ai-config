---
name: delegate-to-opencode
description: "Delegate sidecar work to OpenCode or OpenRouter models. Aliases: dto."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Write
  - Edit
---

# delegate-to-opencode --- run sidecar work on OpenCode or OpenRouter models

The `opencode` CLI reaches an active OpenCode Go ($10/mo subscription),
hosted free (`opencode Zen`), and OpenRouter tiers.
Use only hosted providers.
Never invoke an `ollama/*` model or another
local inference runtime because local inference can crash the user's computer.
That ban covers models run on the machine, and it covers every `ollama/*` id run through the `opencode` CLI.
It does not cover [batch jobs on the WWU CS cluster](../../memories/wwu-cs-it-instructions.md#llm-batch-jobs) (Ezra, 2026-12-22).
A `curl` call to Ollama Cloud's API (`api.ollama.com`) runs the model on Ollama's servers.
This skill reads the ban's crash-risk reason as not reaching that call (inferred;
the user has not ruled on Ollama Cloud).
"Ollama Cloud when Go is exhausted" below says when to use it.

Claude stays the orchestrator.
It writes the prompt, runs the delegate, validates what comes back, and does the synthesis.
This skill is the mechanism.
The budget preference it plugs into lives in `memories/delegation.md`.

## Why this is a shell-out and not a subagent

The `Agent` tool's `model` parameter is an enum of Claude aliases, and `.claude/agents/*.md` frontmatter takes the same aliases or `inherit`.
There is no per-agent hook for a third-party endpoint, so the only route to opencode is Bash --- the same shape [`delegate-to-codex`](../delegate-to-codex/SKILL.md) uses.

## When this fires

- "delegate to opencode", "use opencode", "run this on opencode", "use a free model", "dto"
- Proactively, before any **mechanical, bounded** read/extract/reformat pass --- a grep-and-summarize sweep, a bulk reformat, a first-pass triage of many files --- that would otherwise spend a metered budget.
- Do not use this skill when data must not leave the machine.
  Keep that work in
  the authoring session and use deterministic tools instead of model delegation.

## When NOT to delegate

- **The task needs strong reasoning, judgment, or long-context synthesis ---
  unless explicitly routed to a frontier model.**
  Free models hosted via Zen are small, unbenchmarked ids
  where a wrong answer costs more to detect than the quota saved.
  When delegating judgment-bearing work,
  route explicitly to OpenRouter stealth/frontier models or capable OpenCode Go tiers.
- **The work only needs a frontier model, and a Claude subagent would do.**
  An `Agent` call with `model` set runs Claude with no key or credit, so use it for a "big model" baseline or answer set before asking the user to fund an external route ([`research-before-asking`](../../shared/workflow/research-before-asking.md#count-claude-among-the-models-you-can-run)).
  Delegate here when the task needs a model Claude cannot stand in for, such as a small model under test.
- **The critical-path edit the rest of the work waits on.**
  Do it inline, in this session, so progress does not block on a round-trip.
- **The result must conform to a schema and you have no cheap validator.**
  `opencode run` has no schema flag, so conformance is asked for in the prompt and checked on the way back rather than enforced at the boundary.
  When code reads the result, call OpenRouter's API directly with `response_format` of type `json_schema` and `provider.require_parameters: true` instead
  ([`structured-data-in-structured-formats`](../../shared/workflow/structured-data-in-structured-formats.md#model-outputs-and-machine-read-handoffs)).
- **The destination tier is unavailable or exhausted.**
  OpenCode Go operates on **dollar** caps rather than request counts.
  As of 2026-10-15 each model has its own monthly dollar limit.
  Its 5-hour limit is 20% of that and its weekly limit 50% (vendor docs, <https://opencode.ai/docs/go>, fetched 2026-10-15).
  DeepSeek V4.1 Flash is $80 per month on Go and $160 on Go Plus;
  DeepSeek V4 Pro and Kimi K3 are $15 on Go.
  The vendor's page lists the other models' limits.
  Exhaustion shows as HTTP 429 `GoUsageLimitError` with `limitName` `weekly`, `5-hour` or `monthly`.
  On 2026-10-15 every model returned the weekly error at once, so the documented per-model limits did not isolate one model's exhaustion from another's.
  The response carries no reset time.
  When exhausted, fall back to Codex or OpenRouter per the ladder.
  In a cloud session, where neither is reachable, follow "Ollama Cloud when Go is exhausted" below.
  Zen free tier rate-limiting is an availability state rather than window exhaustion.

The first two transfer from `delegate-to-codex`, but for a reason that skill does not have.
There, work shape and model capability were independent.
Here they point the same way: authoring and judgment work is exactly what the free tier is worst at.

## Which work goes to a free-tier model

The two lists above say what a free tier must not carry.
This section says what it should carry, so a free model gets used for its fit rather than whenever quota is low.
A free tier here means an OpenRouter id ending in `:free` or an `opencode/*-free` id on OpenCode Zen.
Ezra handed this split to agent judgment with `daytb` on 2026-12-19 ([ai-config#6941](https://github.com/Morrison-Lab/ai-config/issues/6941)).

Send a task to a free tier when it is bulk, low-stakes, and cheap to check:

| Task kind | Example | How the result gets checked |
|---|---|---|
| Tagging and triage | Label a batch of issues, sort notes into folders, flag spam | Spot-check a sample, below |
| Field extraction | Pull dates, names or ids out of text into a fixed set of fields | Validate each record against the fields; spot-check values |
| Short summaries | One-paragraph summaries of many files or threads | Spot-check a sample against the source |
| First-pass or second-opinion review | A cheap review before Claude's own, as in [`adv`](../adv/SKILL.md) | Claude verifies each finding before acting on it |
| Drafts someone vets | Draft practice questions for a course | A person or Claude reviews every item before use |

Keep these on Claude:

- **Code changes.**
  The one exception is the measured one in the next section, where a mechanical test decides correctness.
- **Grading**, including [`grade-work`](../grade-work/SKILL.md).
  A wrong grade reaches a student, and no cheap check catches one.
- **Anything published or sent**: notes pages, PR comments, review verdicts of record, emails.
- **Work on a deadline.**
  Free routes hit rate limits and daily caps without warning, so they cannot promise a finish time.
- **Restricted data**, on any hosted route, per the "Hosted-only routing rule" below.
  The local-model ban in this skill's opening stands, so no local model fills this gap either.

### Spot-check every batch

A free model's output is a draft until a check accepts it.
Where a deterministic check exists (a field list, a label set, a byte comparison), run it on every item.
For the rest, check a random sample of at least 10 items, or 10% of the batch if that is larger, against the source.
If more than 1 sampled item in 10 is wrong, discard the batch and redo it on a Claude subagent.
These two numbers are a starting setting chosen on 2026-12-19, not a measurement, so revise them when a real batch shows they are too loose or too strict.

### Budget the caps before a batch

OpenRouter limits `:free` ids to 20 requests a minute.
Its daily limit is 50 requests for an account that has bought fewer than 10 credits, and 1,000 otherwise ([OpenRouter limits docs](https://openrouter.ai/docs/api/reference/limits), fetched 2026-12-19).
The lab's key had bought no credits and had a $0 credit limit on 2026-12-19, so only `:free` ids worked, at 50 requests a day.
Read the day's remaining count before a batch:

```bash
curl -s https://openrouter.ai/api/v1/key \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['data']['free_model_daily_requests'])"
```

At 50 requests a day, put many items in each request rather than one item per call.
The `:free` roster changes, so list it on each use (14 ids on 2026-12-19):

```bash
curl -s https://openrouter.ai/api/v1/models \
  | python3 -c "import json,sys; [print(m['id']) for m in json.load(sys.stdin)['data'] if m['id'].endswith(':free')]"
```

In a cloud session where the proxy injects the OpenRouter key, `curl` to `https://openrouter.ai/api/v1/chat/completions` needs no `Authorization` header.

### Fall back when a free route is capped

1. **HTTP 429 (rate limit or upstream busy):** wait as the `Retry-After` or `X-RateLimit-*` headers say, then retry the same id up to twice.
2. **Still 429, or an `UnknownError` from one id:** retry the identical prompt on a different free id, per Troubleshooting below.
3. **Daily cap reached, HTTP 402, or a Zen usage cap:** stop using free routes for this batch.
   Run the rest on a Claude subagent (Haiku for tagging and extraction, Sonnet for review), and say in the report that the free route was capped.

Never top up a balance or switch to a paid id to get past a cap.
The subscriptions-only rule in [`memories/delegation.md`](../../memories/delegation.md) still applies.

- **Do:** send bulk tagging, extraction, spot-checkable summaries, first-pass reviews and vetted drafts to a free tier, and spot-check the result.
- **Do:** read the remaining daily count before a batch, and batch items per request.
- **Don't:** send code changes, grading, published text or deadline work to a free tier because quota is short.
- **Don't:** retry a capped free route in a loop.
  Move the rest of the batch to a Claude subagent.

## The one measured exception: authoring work a mechanical test can accept

The "needs strong reasoning, judgment, or long-context synthesis" bullet above rests on two grounds at once.
The free tier is weakest at exactly that shape of work, and a wrong answer from it costs more to catch than the quota it saved.
Only the second ground stops binding once a deterministic check settles correctness without the returned diff having to be reviewed for it.
The first does not, so what the check buys is that a wrong answer is cheap rather than that it is unlikely --- expect to re-run or re-route on a failed check.
That is why this exception requires the check rather than merely permitting the dispatch.

One measurement bounds the exception rather than establishing a capability: one free-tier model id, on one R refactor, given a detailed brief and accepted because a mechanical suite passed rather than because the returned diff read well.
[`memories/delegation.md`](../../memories/delegation.md)'s "opencode free tier: a full authoring task, validated mechanically" section is that record, and carries the date, the model id, the acceptance test, and the two failures from the same session that qualify it.

The separate "result must conform to a schema and you have no cheap validator" bullet is untouched by any of this.
It never bound on that measurement, whose result was an R refactor with no schema to conform to, and it still binds on its own terms wherever a schema is required and no validator is cheap.

- **Do:** delegate authoring work to a free-tier model only when the brief carries literal paths, per [step 2, "Prepare the prompt"](#2-prepare-the-prompt),
  and the exact text each file the task creates should hold (the "exact new-file content" of the record cited above),
  *and* a mechanical acceptance test --- a test suite, a linter, a byte comparison --- decides correctness on its own.
- **Do:** settle the data question before the shape question --- a mechanical acceptance test does not license a hosted dispatch the consuming repo's data rules forbid.
- **Don't:** condition the dispatch on the acceptance test alone --- a vague brief with a passing check is a combination nobody measured.
- **Don't:** let your own reading of the returned diff stand in for the mechanical check.
- **Don't:** apply this exception to restricted data --- a data trigger forbids OpenCode, OpenRouter and Ollama Cloud dispatch, the free tier included, unless the consuming repository has explicitly approved that hosted destination.

## Hosted-only routing rule

[`delegate-to-codex`](../delegate-to-codex/SKILL.md)'s "Data sensitivity is a second trigger" section says a repo can route work to codex because of **what the work reads**, that this trigger overrides the shape exceptions, and that when codex is busy the work waits rather than falling back.

`opencode/*` (hosted Zen gateway) and `opencode-go/*` (OpenCode Go subscription)
are hosted destinations.
The payload leaves the machine exactly as it does for any other hosted model.
Free or subscription-covered pricing is a **billing** fact and says nothing about where bytes go.
OpenRouter is hosted too.
Ollama Cloud (`api.ollama.com`) is hosted too.
A data trigger therefore forbids all OpenCode, OpenRouter and Ollama Cloud model dispatch unless the consuming repository explicitly approves that hosted destination.

**The discriminator is the provider prefix, not the `-free` suffix.**
`opencode models` on 2026-08-19 listed `opencode/big-pickle` alongside six ids ending in `-free`, all under the same hosted provider.
The suffix answers a pricing question.
The prefix answers which hosted tier a job goes to, which is the routing question.

**That answers where bytes go, not what a given account can actually call.**
Measured 2026-09-04: on an account with no payment method on file, every non-`-free` `opencode/*` id returned `Error: No payment method.` immediately, before doing any work, while an `opencode/*-free` id and an `opencode-go/*` id both ran normally.
So the prefix/suffix split above is right about routing and silent about reachability --- check which ids actually run (a smoke test, per the Procedure below) before picking one for real work, rather than assuming every listed `opencode/*` id is callable.

As in the codex skill, do not infer a data trigger from a repo merely holding sensitive data.
It applies where the consuming repo has written the rule down, and that repo owns the path list.

- **Do:** keep data-triggered work in the authoring session and use deterministic tools when no hosted destination is approved.
- **Don't:** start or invoke a model on the machine: local Ollama, LM Studio, llama.cpp, or another local runtime.
- **Don't:** send data-triggered work to Ollama Cloud.
  Being allowed past the local-inference ban does not make it local, and the payload leaves the machine as it does for OpenCode.
- **Don't:** read a `-free` suffix, or its absence, as evidence about where the payload goes.

## A third destination: OpenRouter, for models neither tier carries

OpenRouter bills pay-as-you-go from a prepaid balance, so under the subscriptions-only rule in [`memories/delegation.md`](../../memories/delegation.md) (Ezra, 2026-10-13) dispatch only to models priced 0/0, such as the stealth previews below, and never spend the balance.

`opencode` reaches OpenRouter as an ordinary provider, and one class of model makes that worth configuring: OpenRouter's **stealth** previews --- anonymized frontier models trialled under codenames, free while they last.
`stealth/ox-alpha` ("Ox Alpha", a reasoning model for coding and agentic work, 1,048,576-token context, pricing 0/0) was the roster's one entry on 2026-08-23.

The provider is carried by the models.dev registry opencode resolves models from --- stealth ids included --- but it stays **inactive until the config or the auth store references it**, which is why a machine with no openrouter entry lists no `openrouter/*` ids at all.
Any reference activates it: adding the entry below to the existing `provider` block of `opencode.jsonc` took this machine's `opencode models` from zero `openrouter/*` ids to 360 --- the full registry roster, including `stealth/ox-alpha` (which the registry already carried) and 359 ids the entry never named (measured 2026-08-23 on opencode 1.18.21).
An empty `"openrouter": {}` therefore activates the same roster;
a `models` entry earns its lines only by setting a display name, or by reaching an id the registry does not carry yet:

```jsonc
// Insert inside the existing "provider" object in ~/.config/opencode/opencode.jsonc
// (add a comma after the preceding sibling entry):
"openrouter": {
  "models": {
    "stealth/ox-alpha": { "name": "Ox Alpha (stealth, 1M context)" }
  }
}
```

The unauthenticated smoke test failed cleanly with `OpenRouter API key is missing` (same measurement).
Auth is the `OPENROUTER_API_KEY` environment variable, and the key is the user's to enter, never the agent's.
The interactive route is `opencode auth login --provider openrouter`, which asks for the key.
`opencode auth login openrouter`, without the flag, fails with `Failed to load auth provider metadata ... fetch() URL is invalid`, because the command's bare argument is a URL and not a provider name.
Measured 2026-12-26 on 1.19.6 up to the key prompt, with no key entered.
On 1.18.21 only the form without the flag was tried ([ai-config#2058](https://github.com/Morrison-Lab/ai-config/issues/2058)).
Either have the user log in that way or set the environment variable (`setx OPENROUTER_API_KEY <key>` on Windows).
A rejected key answers `User not found`, and one measured cause (2026-08-23) is a paste that doubles the `sk-or-v1-` prefix --- the shape check that catches the paste error without exposing the value is length, 82 characters against a real key's 73 (`sk-or-v1-` is 9 characters plus 64 hex, matching OpenRouter's current key format).
The current stealth roster is one query, no key needed:

```bash
curl -s https://openrouter.ai/api/v1/models \
  | python3 -c "import json,sys; [print(m['id'], '|', m['name'], '| ctx:', m['context_length']) for m in json.load(sys.stdin)['data'] if m['id'].startswith('stealth/')]"
```

Two routing consequences:

- **The data-sensitivity rule extends to OpenRouter and Go on the split's own terms.**
  A hosted destination's payload leaves the machine, so a data trigger forbids `openrouter/*`, `opencode-go/*`, `opencode/*`, and Ollama Cloud alike --- and a stealth preview is the worse case, since the lab behind it is unnamed by construction.
- **A stealth model inverts the capability caveat rather than sharing it** --- the consequence the split cannot supply.
  The hosted-free ids are unbenchmarked *small* models, so the "no judgment work" exception binds them.
  A stealth id is an unbenchmarked *frontier preview*, so it can plausibly carry judgment-bearing work the free tier cannot --- but "plausibly" is the operative word: validate its output like any other delegate's, and timestamp any claim about a specific id.
  First probe rather than a benchmark: on 2026-08-23 `stealth/ox-alpha` scored 4/4 on a known-answer crash-diagnosis task with strict-JSON output, including a byte-level UTF-8 detail (0x9d as the tail of U+201D) --- one task, so it licenses trying such work, not trusting it unvalidated.

- **Do:** activate the provider with a config entry, and route to a stealth model as `openrouter/<model-id>`.
- **Do:** re-derive the stealth roster from the API on each use --- the ids expire without notice.
- **Don't:** read an empty `openrouter/*` listing as OpenRouter being unreachable --- an unreferenced provider is inactive, and one config entry activates the whole roster.
- **Don't:** send data-triggered work to `openrouter/*`, `opencode-go/*`, `opencode/*`, or Ollama Cloud --- free or subscription pricing is a billing fact, and bytes still leave the machine.

## Cloud sessions: OpenCode Go over HTTP, keyless where the proxy holds the key

A claude.ai cloud session has no `opencode` CLI preinstalled (`npm i -g opencode-ai` installs one), but its agent proxy injects the OpenCode credential for `opencode.ai`, so `curl` to the chat endpoint works without a key (verified 2026-10-09).
That holds only in an environment that allows `opencode.ai` and has the credential saved;
on 2026-11-17 the Default environment had neither, as the note on the key below records.
A GitHub Actions review job reported 401 `Missing API key` on the same call and no proxy variable (PR review run 37907648792, 2026-10-09), so do not assume it holds there.
Use the Go endpoint `https://opencode.ai/zen/go/v1`, which both Go and Go Plus plans serve.
Do not use the pay-as-you-go path `/zen/v1`, which has no funds and returns 402 ("Insufficient account funds" on 2026-11-05).

- `/chat/completions`: `glm-5.3`, `glm-5.3-flash`, `kimi-k3`, `deepseek-v4-pro`, and others.
  Use this endpoint in a cloud session.
  `qwen3.8-max` is documented under `/messages`, yet it returned a normal reply here on 2026-10-09, so it is usable on this endpoint.
- `/messages` (`claude-haiku-5-5`, `minimax-m3`) returned 401 `Missing API key` through the proxy on 2026-10-09, so it is not usable there.
- `/responses` and `/models` also exist; `/models` lists every id.
- Send a stable `x-opencode-session` UUID header for each conversation, or the request fails with 400 `MissingSessionID`.
  Make the UUID with `python3 -c 'import uuid; print(uuid.uuid4())'`, as the examples below do: a cloud container has no `uuidgen` (2026-11-19, [ai-config#5979](https://github.com/Morrison-Lab/ai-config/issues/5979)).
- Models seen on `/models` on 2026-10-15 include `deepseek-v4.1-flash` (the vendor estimates about 87,000 requests per week on Go at 410 input, 71,300 cached and 310 output tokens per request, with input at $0.15 per million tokens off-peak;
  a review that returns a longer answer gets fewer requests, and several smaller models list lower prices) and `gemini-4-argon-contributor` (the Argon model, 2x usage for a limited time).
  Treat `/models` as the authority, since the vendor says the list changes as models are added.
  Ids also leave the list: on 2026-11-29, `kimi-k2.6` returned 410 `ModelDeprecated` and `glm-5.2` returned 400 ("isn't included in OpenCode Go") on `/chat/completions` ([ai-config#6204](https://github.com/Morrison-Lab/ai-config/pull/6204)).
  Each `/models` entry also names its own `api.chat-completions.base_url`, such as `https://opencode.ai/inference/go/openai/v1` for `deepseek-v4.1-flash` that day.
  - **Do:** read `/models` before a merge-gate review and pick an id it lists.
  - **Don't:** reuse a model id from an earlier session's notes without checking that `/models` still lists it.
- **Build the request body with `jq`, not a script** (2026-12-03, reviewing [#6436](https://github.com/Morrison-Lab/ai-config/pull/6436)).
  A throwaway Python script is refused by `require-guide-rules`,
  and `python3 -` fed a heredoc is refused by the heredoc guard.
  `jq` needs no script file.
  - **Do:** a complete call; swap in an id `/models` lists now for `iceman-contributor-free`:

    ```bash
    python3 scripts/diff-with-context.py --repo <repo> > diff.txt   # run from ai-config; the diff plus the source around it
    jq -n --rawfile d diff.txt \
      '{model: "iceman-contributor-free", max_tokens: 20000,
        messages: [{role: "user", content: ("Review the diff below. The source after it is context, not part of the change. Reply CLEAN or NOT_CLEAN, then findings.\n\n" + $d)}]}' > req.json
    curl -sS --max-time 290 https://opencode.ai/zen/go/v1/chat/completions \
      -H 'Content-Type: application/json' -H "x-opencode-session: $SESSION_UUID" \
      -d @req.json -o resp.json
    jq -r 'if (.choices[0].message.content // "") == "" then . else .choices[0].message.content end' resp.json
    ```

  - **Don't:** write a throwaway Python script or feed `python3 -` a heredoc to build the JSON.
- **Send the source around a diff, not the diff alone** ([#5958](https://github.com/Morrison-Lab/ai-config/issues/5958)).
  A model with no tools guesses at what the hunks leave out.
  On [#5940](https://github.com/Morrison-Lab/ai-config/pull/5940) (2026-11-19) three free reads of a bare diff returned only false findings about code outside it, and the same model read the same head CLEAN once it had the functions' source.
  On [mlg#432](https://github.com/Morrison-Lab/mlg/pull/432) (2026-11-24) a free read invented the parameters that an exercise's key depends on, because the hunks left them out.
  `scripts/diff-with-context.py` prints the diff, then the full source of each Python function it touches with the functions in that file they call, and each other changed file.
  For a Markdown file over 60 KB it prints each section a hunk touches in full.
  [#5879](https://github.com/Morrison-Lab/ai-config/pull/5879) took nine reads to come back clean, mostly because the reviewer never saw the steps around the new text ([#5899](https://github.com/Morrison-Lab/ai-config/issues/5899)).
  - **Do:** build `diff.txt` with it for every read by a model without tools, and paste any function from another file that the change depends on.
  - **Do:** check any value or line a finding cites that the diff does not show before you act on the finding.
  - **Do:** write the brief's note of verified facts for the PR in hand.
  - **Do:** after a second round of findings on wording, stop and follow [`avoid-rabbit-holes`](../../shared/workflow/avoid-rabbit-holes.md) rather than spend the shared weekly quota on a third.
  - **Don't:** reuse a context note from another PR: the one sent with #5879 described #5880's step numbers.
  - **Don't:** send a bare `git diff`, or describe the missing code in your own words in the brief.
- `cat-jam-free` and `longcat-2.5-preview-free` answered through the proxy on 2026-10-15 while the Go quota was exhausted.
  On 2026-11-09 both returned "Upstream request failed: Model is unavailable".
  Those two ids were free for a limited time and reasoning models (a 16-token request returned only reasoning).
  Give any free reasoning id a generous `max_tokens`
  (a later measurement, 2026-12-03: unstreamed, `iceman-contributor-free` spent all of a 6,000-token budget on reasoning, `finish_reason` `length` with empty `content`, on a 123-line diff, and gave a reasoned verdict at 20,000).
  On 2026-11-09 `/models` listed the free ids `beam-free`, `iceman-contributor-free` and `longcat-2.5-free` instead.
  On 2026-11-11 every paid Go model returned the weekly `GoUsageLimitError`, and all three free ids answered a one-word probe.
  On PR-diff reviews that day ([ai-config#5397](https://github.com/Morrison-Lab/ai-config/pull/5397), [#5423](https://github.com/Morrison-Lab/ai-config/pull/5423), [#5426](https://github.com/Morrison-Lab/ai-config/pull/5426)), their record was mixed:
  - `beam-free` usually gave verdicts with quoted findings.
  - `iceman-contributor-free` gave a bare verdict on one review, and a reasoned one on another whose brief asked for reasons.
  - `longcat-2.5-free`'s one streamed review produced only reasoning and no answer.

  Later on 2026-11-11, reviewing [#5472](https://github.com/Morrison-Lab/ai-config/pull/5472) and [#5486](https://github.com/Morrison-Lab/ai-config/pull/5486), `beam-free` returned empty content both streamed and not, which counts as no verdict.
  `iceman-contributor-free`, not streamed, returned a bare `VERDICT: CLEAN` with no reasons.
  One HTTP 502 from it cleared on retry.
  The PR comments recording those merges ([#5472](https://github.com/Morrison-Lab/ai-config/pull/5472#issuecomment-6812712234), [#5486](https://github.com/Morrison-Lab/ai-config/pull/5486#issuecomment-6813363070)) relied on it only beside a reasoned Flash read and a clean Claude review.

  On 2026-11-12 the diff size decided whether `beam-free` answered ([gha#1944](https://github.com/Morrison-Lab/gha/pull/1944)).
  A streamed review of the whole 611-line diff spent the 32768 reasoning-token cap and returned no verdict twice.
  A review of only the newest commit's diff returned a reasoned verdict ([comment](https://github.com/Morrison-Lab/gha/pull/1944#issuecomment-6818796677)).
  Without a system message saying the reviewer has no tools, it tried to call tools and stopped with no verdict.
  So send the newest commit's diff when the whole diff is large, and say in the system message that no tools exist.

  On 2026-11-16 a non-streamed review of a 190-line or 360-line diff ([ai-config#5716](https://github.com/Morrison-Lab/ai-config/pull/5716), [#5717](https://github.com/Morrison-Lab/ai-config/pull/5717)) returned `upstream request failed` or timed out after 280 s, on both `deepseek-v4.1-flash` and `glm-5.3`.
  Streaming fixed it for `deepseek-v4.1-flash`: send `"stream": true` with `curl -N`, `"reasoning_effort": "low"` and `"max_tokens": 60000`, and read the answer from the SSE `delta.content` fields.
  With 24000 tokens the model spent the whole budget on reasoning and stopped with `finish_reason: length`.
  Streaming did not fix it for `glm-5.3`, which streams its reasoning under `delta.reasoning`: on one 190-line review it was still reasoning when a 570 s `--max-time` ran out, so prefer `deepseek-v4.1-flash`.

  On 2026-11-19 the Go plan hit its weekly `GoUsageLimitError` mid-afternoon, and `/models` listed the free ids `beam-free`, `iceman-contributor-free`, `longcat-2.5-free` and `hy4-flash-free`.
  Reviewing a 20-line diff, `beam-free` returned a bare `Verdict: CLEAN` with no reasons.
  `iceman-contributor-free` returned a reasoned verdict on each of four diffs of 20 to 180 lines ([#5877](https://github.com/Morrison-Lab/ai-config/pull/5877), [#5894](https://github.com/Morrison-Lab/ai-config/pull/5894), [#5898](https://github.com/Morrison-Lab/ai-config/pull/5898), [#5909](https://github.com/Morrison-Lab/ai-config/pull/5909)).
  Those requests were streamed, with a system message saying the reviewer has no tools, `"reasoning_effort": "low"`, `"max_tokens": 60000`, and a brief asking for one line of reasoning per changed line before the verdict.

  - **Do:** ask a free reviewer for a reason per changed line, so a verdict comes with the lines it checked.
  - **Do:** keep the brief's context to what the PR does and how the repo resolves links and includes.
  - **Do:** when a free reviewer flags something defined outside the diff (an import, a macro, an included page, a package's behaviour), check it in the repo, rebut it on the PR, and name the checked fact in the next brief.
    On 2026-12-02 four findings were of this kind: a `SimpleNamespace` import above the hunk ([#6326](https://github.com/Morrison-Lab/ai-config/pull/6326)), a subfile id that renders on its parent page ([psw#737](https://github.com/Morrison-Lab/psw/pull/737)), the `\truemean` macro, and ggplot2 4.x taking axis titles from variable labels ([lds#3535](https://github.com/Morrison-Lab/lds/pull/3535)).
  - **Don't:** state an invariant in the brief that you have not checked against the code.
    A free reviewer checks the diff against it and reports a false finding.
    On [lds#3536](https://github.com/Morrison-Lab/lds/pull/3536#issuecomment-7338623327) (2026-12-02) a brief claimed each redirect map lists only ids its old page held.
    `beam-contributor` then flagged ids an earlier split had already mapped, and the same model read CLEAN once the claim was dropped.
  - **Do:** build a prose diff with `scripts/diff-with-context.py` too, so a sentence that a hunk cuts off is complete in the file below it.
  - **Don't:** send a plain three-line-context diff of prose.
    On [#6286](https://github.com/Morrison-Lab/ai-config/pull/6286) (2026-12-02) a hunk's last context line was the first line of a two-line sentence,
    and `iceman-contributor-free` reported the sentence as cut off in the file.
  - **Don't:** turn on the Go plan's "Extra Usage" when the weekly limit hits: it is pay-as-you-go.
  - **Do:** post the model, the head sha and the verdict line as a PR comment when another session will merge the PR.
    The merge gate credits only a read made in the merging session, and the merge runner on [#5898](https://github.com/Morrison-Lab/ai-config/pull/5898) found no read on the PR and ran its own.

  On 2026-12-01 the old merge runner thread reported that `beam-free`, sent a long security diff without `"reasoning_effort": "low"`, spent its whole 30,000-token output on reasoning and gave no verdict (relayed by the project chat, not recorded on a PR).
  The same day, with `"reasoning_effort": "low"`, `"max_tokens": 60000` and streaming, `beam-free` gave a reasoned `VERDICT: CLEAN` on a 43-line diff ([mds#931](https://github.com/Morrison-Lab/mds/pull/931#issuecomment-7306863757)).

  - **Do:** send `"reasoning_effort": "low"` on every `beam-free` review, and on any free reasoning id given a long diff.
  - **Do:** say in the relayed verdict that it ran at low effort, as in "`beam-free`, reasoning_effort low", so the merge record shows how much reasoning stood behind it.
  - **Don't:** send a long diff to `beam-free` at its default effort and read the empty answer as anything but no verdict.

  Later on 2026-12-01, `beam-free` answered `ModelDeprecated`, saying to use `beam-contributor` instead.
  `/models` then listed `iceman-contributor-free`, `beam-contributor`, `muse-spark-1.2-contributor` and `muse-spark-1.3-contributor`.
  `beam-contributor`, at `"reasoning_effort": "low"`, broke a tie with a `VERDICT: CLEAN` ([mds#949](https://github.com/Morrison-Lab/mds/pull/949#issuecomment-7328415661)).
  Read the `beam-free` advice above as applying to `beam-contributor`.

  - **Do:** send `beam-contributor` where an older note says `beam-free`, and list `/models` when an id answers `ModelDeprecated`.
  - **Don't:** read a `ModelDeprecated` reply as a review verdict, or retry the deprecated id.

  On 2026-12-01 `beam-contributor`, sent the 37 KB diff of [gha#2257](https://github.com/Morrison-Lab/gha/pull/2257), streamed 266 reasoning tokens that planned to "list files" with tools it does not have, then stopped with `finish_reason: stop` and no `content` at all.
  `parse-sse.py` printed nothing, which reads like a hung call rather than a missing verdict.
  Since [ai-config#4514](https://github.com/Morrison-Lab/ai-config/issues/4514) it exits 1 there and prints the `finish_reason` on stderr.
  The same request with "You have no tools and cannot read the repository;
  judge from the diff alone and answer now" in the prompt returned `VERDICT: CLEAN` ([gha#2257 relay](https://github.com/Morrison-Lab/gha/pull/2257#issuecomment-7330697734)).

  - **Do:** tell a free reviewer in the prompt that it has no tools and must judge from the diff, and print `reasoning_content` when `content` comes back empty, to see why.
  - **Do:** build the diff with `git diff origin/main...HEAD`, over every file it names.
    A diff limited to the files of the PR's own non-merge commits left out subfiles that a merge commit had added, and the reviewer reported their text as lost ([mds#943](https://github.com/Morrison-Lab/mds/pull/943)).
  - **Do:** answer a false finding with evidence, such as a browser test, state that evidence in the prompt, and send the read again.
    That gave a clean second read on [mds#939](https://github.com/Morrison-Lab/mds/pull/939) and [mds#944](https://github.com/Morrison-Lab/mds/pull/944).
  - **Don't:** read an empty `parse-sse.py` output as a timeout and retry the same prompt unchanged.

  On 2026-12-02, in a cloud session reviewing [ai-config#6375](https://github.com/Morrison-Lab/ai-config/pull/6375), every paid Go model returned `GoUsageLimitError` with `limitName` `monthly` ("resets in 6d 3h").
  `/models` listed `iceman-contributor-free` and `beam-contributor` as free ids.
  `iceman-contributor-free`, streamed with `"reasoning_effort": "low"`, `"max_tokens": 60000`, a no-tools system message and a 21 KB hook diff, returned a per-function reasoned review in a few minutes.
  On head 94fa37ae it found two real regex bypasses that four rounds of Claude-subagent review had missed.
  One was Markdown emphasis inside a word: `ap*prov*ed` renders as "approved", but the filter read it as "ap prov ed".
  The other was a maintainer login hidden as an `owner/repo@<login>` action ref.
  On the next head it raised one finding that was a documented trade-off.
  A re-run with a rebuttal naming the checked docstring and policy text returned `VERDICT: CLEAN` ([read](https://github.com/Morrison-Lab/ai-config/pull/6375#issuecomment-7353114124)).

  - **Do:** run a different-family free read on a security filter even after several clean Claude reviews, since it found what they missed.
  - **Don't:** skip the free read because Claude reviewers already passed the head.

  Check `/models` for the current free ids and try them before relying on this route.
- **Make the request with `curl` itself if it is to satisfy the merge gate.**
  `hooks/warn-merge-without-cross-harness-review.py` counts a Bash command whose command word is `curl`, with a data flag (`-d`, `--data-binary`, `--json` and the like) and a literal `https://opencode.ai/zen/go/v1/chat/completions` URL, that exits without error after the last push.
  It never reads the response, and it does not see a request made from a script.
  In a command that also runs `git push`, a `curl` counts only when every push in that command runs before it, at the same level: both on the top-level command line, or both inside one `bash -c` string.
  A push in that same command at another level, such as `bash -c 'git push'; curl ...`, makes the review stale whichever runs first, because the hook cannot order the two.
  In the session that merged #5486 (author's own observation, not recorded on the PR), the hook refused the merge after a review sent from a Python script and allowed it once the same request was sent with `curl`.
- **A review through `cat-jam-free` and `longcat-2.5-preview-free` worked on 2026-10-16, while every Go model returned the weekly `GoUsageLimitError`** ([ai-config#4581](https://github.com/Morrison-Lab/ai-config/issues/4581)).
  Stream with `"stream": true` and `max_tokens` 30000, and assemble `delta.content`;
  the text comes only after 40,000 to 70,000 characters of `reasoning_content`, about five minutes.
  On [ai-config#4572](https://github.com/Morrison-Lab/ai-config/pull/4572), `longcat-2.5-preview-free` found three real defects in the first push and then returned no text on the fix commit in two attempts, while `cat-jam-free` returned a clean verdict on both heads.
  Run both, treat an empty answer as no verdict rather than clean, and address, rebut or defer every defect in a list as for any review.
  The user accepted a clean verdict from one of these free models as the non-Claude gate while Go is exhausted (relayed by the coordinator session, 2026-10-16), with the other model's empty answer counted as no verdict.
- **The free ids change, so read them from `/models` each time** rather than reusing the names above.
  On 2026-11-13, with Go at its weekly limit, `/models` listed `beam-free`, `iceman-contributor-free` and `longcat-2.5-free`, and `cat-jam-free` and `longcat-2.5-preview-free` returned `Upstream request failed: Model is unavailable`.
  All three listed ids answered the same streamed review request.
  `longcat-2.5-free` returned no text, so it gives no verdict ([ai-config#5603](https://github.com/Morrison-Lab/ai-config/issues/5603)).
- **In a cloud session on 2026-10-16 these other routes did not work, so use the streamed Go-endpoint recipe above instead.**
  The free ids on the pay-as-you-go path `https://opencode.ai/zen/v1` (not the Go path) return `FreeTierError` with the message that the free tier can only be used from within OpenCode, whereas the paid ids on that path return the 402 above.
  With the CLI installed by `npm i -g opencode-ai` and the opencode API-key environment variable set to any non-empty value (the proxy supplies the real key), `opencode run -m opencode/<free id>` printed only its banner and hit a 280 to 420 second timeout.
  That held for `deepseek-v4.1-flash-free` and `nemotron-3-ultra-free`, each with the brief passed as the argument and with the brief attached by `-f`.
  A message placed after `-f` is read as a file name, because `-f` takes several files, so put the message before `-f`.
  `codex` and `agy` are not installed in a cloud session, no OpenRouter, Databricks or Gemini key is set, and `openrouter.ai` and `api.openai.com` are refused by the network policy.
- On 2026-10-15 the Argon model was blocked by the same weekly limit as every other Go model.
  Route the review to `agy` on a device, per `memories/delegation.md`, when the session can reach one.
  Otherwise use Ollama Cloud below.

A non-streaming call works for short prompts (such as a smoke test):

```bash
curl -s https://opencode.ai/zen/go/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "x-opencode-session: $(python3 -c 'import uuid; print(uuid.uuid4())')" \
  -d '{"model": "glm-5.3", "messages": [{"role": "user", "content": "Reply with exactly the word: PONG"}]}'
```

**Non-streaming requests fail for review-sized or substantial prompts.**
Measured in a claude.ai cloud session on 2026-10-12, a non-streaming request with a ~22 KB diff failed: `glm-5.3` returned HTTP 502 after about 30 seconds, and `deepseek-v4-pro` returned an empty body with `upstream request failed` (while a `PONG` smoke test on the same endpoint returned 200 in 1.8 seconds).
The roughly 30-second gateway cutoff requires streaming for anything longer than a trivial prompt.
A 2026-11-17 measurement (below) saw a non-streaming request complete after more than 120 seconds, so the cutoff is not constant, but streaming stays the default.

**Always stream review-sized prompts and assemble `delta.content` chunks.**
Add `"stream": true` to the payload, pass a generous `--max-time` (e.g. 600 or 900 seconds), and pipe into `scripts/parse-sse.py` (or an inline Python extractor):

```bash
curl -N -s --max-time 900 https://opencode.ai/zen/go/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "x-opencode-session: $(python3 -c 'import uuid; print(uuid.uuid4())')" \
  -d '{"model": "deepseek-v4-pro", "stream": true, "messages": [{"role": "user", "content": "Review this diff:\n..."}]}' \
  | python3 skills/delegate-to-opencode/scripts/parse-sse.py
```

Inline extractor alternative if running without the helper script:

```bash
python3 -c '
import json, sys
for line in sys.stdin:
    line = line.strip()
    if line.startswith("data:"):
        chunk = line[5:].strip()
        if chunk == "[DONE]":
            break
        try:
            d = json.loads(chunk)
            c = d.get("choices", [{}])[0].get("delta", {}).get("content", "")
            if c:
                sys.stdout.write(c)
                sys.stdout.flush()
        except json.JSONDecodeError:
            pass
'
```

**Model reliability for large prompts in cloud sessions:**

- `deepseek-v4-pro`: Verified reliable on 2026-10-12 with `"stream": true` on review-sized prompts, returning complete reviews over several minutes.
  On 2026-11-17 a streamed ~25 KB prompt combining five PRs returned no `delta.content` (see below).
- `glm-5.3`: Unreliable on large prompts even when streaming.
  In testing, it sent ~4.8 MB of deltas in 290 seconds with no `delta.content` before timing out, or returned `upstream request failed`.
  Prefer `deepseek-v4-pro` for review-sized or multi-KB prompts, but see the 2026-11-17 measurement below, where `kimi-k3` succeeded more often.

**From a 2026-11-17 measurement in a claude.ai cloud session, the recommendation is to send one payload per PR, one at a time, through the model fallback loop, and to retry later when every model fails.**
This measurement qualifies the `deepseek-v4-pro` preference above: on that day no model handled the combined prompt, and only `kimi-k3` and `deepseek-v4-pro` are recorded handling a per-PR prompt, and each only some of the time.
The attempts, in order:

1. A streamed ~25 KB review prompt (five PRs' diffs in one payload) returned no `delta.content` from `deepseek-v4-pro`, `kimi-k3`, `qwen3.8-max` or `glm-5.3`, and a non-streaming `kimi-k3` retry of the same payload returned the bare body `upstream request failed`.
2. One PR's payload (0.7 KB) sent alone, non-streaming, got a full `kimi-k3` review after more than 120 seconds, so the roughly 30-second gateway cutoff in "Non-streaming requests fail" above did not stop it.
3. The other four per-PR payloads (1.6 to 12 KB), sent non-streaming in parallel, returned one review (its model was not recorded) and three empty bodies.
4. Those three, re-sent one at a time through a non-streaming version of the model fallback loop below, returned two reviews (`deepseek-v4-pro`, then `kimi-k3`).
   The third failed on every model, then succeeded on `kimi-k3` about 20 minutes later.

No per-PR payload was sent streamed that day, so these attempts do not show which mode suits per-PR prompts better.
Until that is measured, keep streaming as the first try for a per-PR payload, and fall back to a non-streaming send when the stream returns no `delta.content`.

**Python `urllib` returns 403 Forbidden; always use `curl`.**
In a claude.ai cloud session (as observed on 2026-10-13), HTTP requests made via Python's `urllib` (or `requests`) to `https://opencode.ai/zen/go/v1/chat/completions` fail with `403 Forbidden` from the cloud agent proxy, while `curl` with the identical body and headers returns `200 OK`.
Always invoke `curl` in shell commands rather than Python HTTP libraries when calling the OpenCode Go API in cloud sessions.

**The Default cloud environment carries a proxy-injected OpenCode Go key (since 2026-11-18).**
At about 04:50Z on 2026-11-18 a key was saved as a network secret for `opencode.ai` on Default, and a streamed `curl` to `https://opencode.ai/zen/go/v1/chat/completions` with `kimi-k3` returned a full review of #5795 at 06:41Z, after that PR had merged ([ai-config#5795 comment](https://github.com/Morrison-Lab/ai-config/pull/5795#issuecomment-6971219358)).
So the keyless `curl` route above has run from a Default cloud session since then (as observed on 2026-11-18), and the cross-model waiver applies there only when that route fails at run time.
Earlier on 2026-11-18, before the key was saved, every attempt that reached the API returned `authentication_error: OpenCode Go requires an API key`, and six merges between 01:05Z and 04:44Z that day ran under the waiver ([#5757](https://github.com/Morrison-Lab/ai-config/pull/5757), [#5781](https://github.com/Morrison-Lab/ai-config/pull/5781), [#5782](https://github.com/Morrison-Lab/ai-config/pull/5782), [#5788](https://github.com/Morrison-Lab/ai-config/pull/5788), [#5791](https://github.com/Morrison-Lab/ai-config/pull/5791), [#5795](https://github.com/Morrison-Lab/ai-config/pull/5795)).
Earlier still (as observed on 2026-11-17), the proxy refused `opencode.ai` until the user added it to Default's allowed hosts: `curl` printed `CONNECT tunnel failed, response 403`, and the proxy's failure note said `connect_rejected`.

- **Do:** probe with one `curl` to `opencode.ai` before planning a cross-model review in a cloud session, and read the "no key needed" claim as holding only where the proxy injects the credential.
- **Do:** run the cross-model review itself through that `curl` route, on the final head, before every [`mwc`](../mwc/SKILL.md) merge from a Default cloud session;
  a connectivity probe alone does not count.
- **Don't:** count on that claim in an environment where you have not seen the probe succeed, or apply the waiver from this section's history alone.

**Per-model 502 upstream errors and fallback loop:**
Both `glm-5.3` and `deepseek-v4-pro` can intermittently return `502 upstream request failed` (as observed on 2026-10-13) even on short diffs (e.g. 1 KB), while `kimi-k3` answers.
When dispatching a review in a cloud session, implement a fallback loop over candidate models (`deepseek-v4-pro`, `kimi-k3`, `qwen3.8-max`, `glm-5.3`) so a single model's transient 502 does not block the review:

```bash
set -o pipefail 2>/dev/null || true
PAYLOAD_FILE=$(mktemp)
trap 'rm -f "$PAYLOAD_FILE"' EXIT
for model in deepseek-v4-pro kimi-k3 qwen3.8-max glm-5.3; do
  echo "Attempting review with $model..."
  # Build payload into a file to avoid Linux MAX_ARG_STRLEN (128 KiB) limits on large diffs
  python3 -c "import json, sys; json.dump({'model': sys.argv[1], 'stream': True, 'messages': [{'role': 'user', 'content': 'Review this diff:\n' + sys.stdin.read()}]}, open(sys.argv[2], 'w'))" "$model" "$PAYLOAD_FILE" < diff.patch
  if curl -N -s --max-time 900 https://opencode.ai/zen/go/v1/chat/completions \
    -H "Content-Type: application/json" \
    -H "x-opencode-session: $(python3 -c 'import uuid; print(uuid.uuid4())')" \
    --data-binary "@$PAYLOAD_FILE" \
    | python3 skills/delegate-to-opencode/scripts/parse-sse.py > review.txt && [ -s review.txt ]; then
    break
  fi
done
rm -f "$PAYLOAD_FILE"
[ -s review.txt ] || { echo "Error: all candidate models failed" >&2; false; }
```

- **Do:** send `"stream": true` and assemble `delta.content` chunks for review-sized prompts.
- **Do:** run streaming requests with a generous `--max-time` (e.g. `--max-time 900`) in the background.
- **Do:** prefer `deepseek-v4-pro` over `glm-5.3` for large prompts or reviews in cloud sessions.
- **Do:** use `curl` rather than Python `urllib` in cloud sessions;
  the cloud agent proxy returns 403 Forbidden to `urllib`.
- **Do:** loop over candidate models (`deepseek-v4-pro`, `kimi-k3`, `qwen3.8-max`, `glm-5.3`) on 502 upstream failures.
- **Don't:** use Python `urllib` to call the OpenCode Go API in cloud sessions.
- **Don't:** send non-streaming requests for anything longer than a short prompt;
  the roughly 30-second gateway cutoff returns 502 or upstream request failure.
- **Don't:** rely on `glm-5.3` for large prompts;
  it can stream megabytes of empty deltas or fail upstream.

Measured in a claude.ai cloud session on 2026-11-12, while merging [ai-config#5482](https://github.com/Morrison-Lab/ai-config/pull/5482):

- `hooks/warn-merge-without-cross-harness-review.py` did not recognise an OpenCode Go review whose `curl` ran inside a Python wrapper script.
  The merge went through only after `curl -sS -N --max-time 1500 https://opencode.ai/zen/go/v1/chat/completions ... --data-binary @req.json -o out.sse` ran directly in a Bash call.
- The same hook counts only a cross-harness review run in the merging session's own transcript, so a Gemini Flash read that another session posted on the PR did not satisfy it.
- The merge gate that requires a `check-pr-fully-clean.py` pass did not accept a run whose output was filtered through `grep`, and accepted it once the output was unpiped.
- With every Go model at its weekly `GoUsageLimitError`, `iceman-contributor-free` returned a bare `VERDICT: CLEAN`, `beam-free` returned no text, and `longcat-2.5-free` spent all 30,000 `max_tokens` on reasoning with no text.
  Treat the bare verdict as weak evidence and the empty answers as no verdict.

- **Do:** run the OpenCode `curl` directly in Bash, and run `check-pr-fully-clean.py` unpiped, before a merge.
- **Don't:** wrap the `curl` in a script, or count another session's posted read, as the merge hook's cross-harness review.

Measured in a claude.ai cloud session on 2026-11-19, reviewing [ai-config#5881](https://github.com/Morrison-Lab/ai-config/pull/5881), [#5887](https://github.com/Morrison-Lab/ai-config/pull/5887) and [#5888](https://github.com/Morrison-Lab/ai-config/pull/5888):

- A request sent without the `x-opencode-session` header that the endpoint list above requires came back as a 206-byte `MissingSessionID` error body with curl exit 0, so the stream parser printed nothing.
- A `kimi-k3` stream stalled mid-reasoning with no content, and the same patch sent to `deepseek-v4-pro` with "keep reasoning brief" returned a full review.
- The Go reads found real defects on heads that the Claude CI review had already called CLEAN, among them a command allowlist that still ran arbitrary code.
- Later that day Go returned the weekly `GoUsageLimitError`.
  `deepseek-v4.1-flash-free` and `beam-free` both returned `FreeUsageLimitError` on a one-word probe.
  Neither tier could give a read, so the coordinator's router thread was asked for one instead.
- **Do:** when the parser prints nothing, read the raw body (`out.sse`) for an `error` object before retrying, and resend a stalled `kimi-k3` read to `deepseek-v4-pro`.
- **Don't:** read an empty parse, or curl exit 0, as an empty model answer, or skip the Go read because the Claude review is already clean.

Reuse one UUID across the turns of a conversation.
Prefer Go models for bulk and mechanical work while Claude quota is low.
The data rules above still apply: no student data (FERPA records) and no PHI to any hosted model.
Review work must also meet the model-and-harness independence rule in [`adversarial-self-review`](../../shared/workflow/adversarial-self-review.md).
When posting an OpenCode review result to a PR comment under a user login (e.g. from local or Remote Control sessions),
wrap the output in a standardized envelope:

```markdown
## Cross-harness review (OpenCode <model>) of <HEAD_SHA>

Reviewed-Commit: <HEAD_SHA>

<verbatim review output>

### Verdict

Verdict: <Clean or Needs more work>

_Posted by <Agent Name> (AI agent) --- not written by a human._
```

This ensures `check-pr-fully-clean.py` admits the review by construction and allows a clean verdict to supersede any earlier standing not-clean comments (#4425).
The "by construction" claim holds only for a review with no findings section of its own ([ai-config#5802](https://github.com/Morrison-Lab/ai-config/issues/5802)).
The envelope applies in a cloud thread too, since its comments also post under the user's login.
Without it, a quoted `NOT CLEAN` reads to the checker as the user's own verdict, and a later Claude CLEAN does not supersede it
(on ai-config#6436, 2026-12-03, only an enveloped follow-up review, given the findings and responses, cleared it).

- **Do:** post every OpenCode read in this envelope, with the head in its heading and a `Reviewed-Commit:` line.
- **Don't:** invent a title such as "### Free-model read (OpenCode `<model>`), head `<sha>`" over the standard agent footer.
  On [ai-config#6355](https://github.com/Morrison-Lab/ai-config/pull/6355) (2026-12-02), that form was dropped as an agent reply, so the model's earlier NOT CLEAN stood.
  [ai-config#6367](https://github.com/Morrison-Lab/ai-config/pull/6367) taught the checker to read that title, but the envelope is the form that `check-pr-fully-clean.py` is built to read.

- **Do:** post one model per comment, even when several models read the same head.
- **Don't:** relay two models under one plural header ("Cross-model reviews by OpenCode Go ..., from models `a` and `b`").
  On ai-config#6271 (2026-12-01) such a relay, ending in `VERDICT: NOT_CLEAN`, was not read at all.
  The checker now reads it but fails closed, so no single model's later clean releases it ([ai-config#6281](https://github.com/Morrison-Lab/ai-config/issues/6281)).

Post the full envelope from the first relay, and see the Do/Don't pair in [`adversarial-self-review`](../../shared/workflow/adversarial-self-review.md) for the re-review a findings section requires.
Never use Codex for this routing.

## When the CI OpenCode review hangs

A `review / review` job that prints only the session banner and ends with exit 124 is a hang, not a verdict on the diff (2026-12-22: [gha#2573](https://github.com/Morrison-Lab/gha/issues/2573), then [gha#2642](https://github.com/Morrison-Lab/gha/issues/2642), whose cause was the workspace's free usage limit, as [gha#2643](https://github.com/Morrison-Lab/gha/pull/2643) documents).
It turns `require-review` red on every PR the check covers, so the PR cannot show a non-Claude review of its own.
The coordinator asked for this routine on 2026-12-22, for [psw#868](https://github.com/Morrison-Lab/psw/pull/868).

- **Do:** run the Go review in the thread, on the final head, with the streamed `curl` recipe above, and post it in the envelope with `Reviewed-Commit:`.
- **Do:** search the gha tracker across all states for the hang before filing, and read the fix PR's merge time against the `v3` tag (`gh api repos/Morrison-Lab/gha/compare/<merge sha>...<tag sha>`), since a merged fix reaches consumers only when the tag slides.
- **Do:** after the tag slides, re-run all jobs on the PR.
  A failed-jobs re-run replays the old workflow.
- **Don't:** file a second issue for a hang an existing issue already covers, or treat the red check as a finding on the diff.

## Ollama Cloud when Go is exhausted

Ollama Cloud is a hosted route for a cross-model review in a cloud session ([ai-config#5197](https://github.com/Morrison-Lab/ai-config/issues/5197)).
Try the routes in this order:

1. Smoke-test a Go model.
   On 2026-11-05 every Go model returned `GoUsageLimitError` with `limitName` `monthly`.
   By 2026-11-09 `kimi-k3` answered on Go again.
   No cause for that recovery was measured, so test Go each time rather than assume it is still capped.
2. Try the current free ids on the Go endpoint, as described above.
3. Use `agy` on a device if the session can reach one.
4. Use Ollama Cloud.

Each fact below was measured in a claude.ai cloud session on the date given, so re-check it before relying on it.

- The proxy injects the Ollama credential for `https://api.ollama.com/api/chat`, so the request carries no key (2026-11-05).
  A request to `ollama.com` itself failed at CONNECT with 403 (2026-11-05).
  On 2026-12-03, `https://api.ollama.com/v1/models` answered with a 301 to `ollama.com`, which the proxy refuses, so the OpenAI-style `/v1/` paths do not work from a cloud session.
  - **Do:** call `https://api.ollama.com/api/chat` exactly, as in the loop below.
  - **Do:** use `curl`, or set a `User-Agent` header of your own.
    Python's default `urllib` one got HTTP 403 with Cloudflare error 1010 on 2026-12-04, which is a refusal of the client and not of the route ([ai-config#6521](https://github.com/Morrison-Lab/ai-config/issues/6521)).
  - **Don't:** record Ollama as blocked after a `/v1/` probe or an `ollama.com` request, as a gha#2323 waiver did.
- Outside a cloud session nothing injects the credential.
  In a Remote Control session on Ezra's Linux machine (2026-11-17) no key was set in the environment, and `/api/chat` answered `{"error":"Unauthorized"}`.
  Auto mode denied a search of config files and the keyring for a key.
  The key pair in `~/.ollama` works only through a local `ollama serve`, which the ban on local models forbids.
  - **Do:** use a key only from an environment variable Ezra set or a location he named, and otherwise run the review from a cloud session.
  - **Don't:** search a device's files or keyring for the key.
- On this account's free plan only `gpt-oss:120b` and `gemma4:31b-cloud` answered (2026-11-09).
  `/api/tags` lists `gemma4:31b`, but the id that answered was `gemma4:31b-cloud`.
  No review from `gemma4:31b-cloud` is recorded here, so the quality of its reviews has not been measured.
  `kimi-k3`, `glm-5.3` and `deepseek-v4-pro:0813` were refused as "not included in your free usage" (2026-11-09).
  On 2026-11-14 every model tried, `gpt-oss:120b` and `gemma4:31b-cloud` included, was refused with "Add usage credits or subscribe", so the free allowance can run out too ([gha#2004](https://github.com/Morrison-Lab/gha/pull/2004)).
  Try both free-plan ids before recording Ollama as unavailable in a waiver.
  A 200 from `/api/tags` says nothing about whether a review can run: on 2026-11-29 the tags probe returned 200 while a `kimi-k3` request to `/api/generate` returned 402 ([ai-config#6204](https://github.com/Morrison-Lab/ai-config/pull/6204)).
  - **Do:** send the review to `/api/chat` with `gpt-oss:120b`, then `gemma4:31b-cloud`.
  - **Don't:** record Ollama as unavailable after a 402 on a non-free id or on `/api/generate`, as that waiver did.
- Send `"stream": false` and read `message.content`.
  A non-streaming request with a diff of about 30 KB returned a full review on 2026-11-05.
  The Go gateway's 30-second cutoff above did not apply.
- `gpt-oss:120b` raised confident false positives in every first pass on [Morrison-Lab/swc#11](https://github.com/Morrison-Lab/swc/pull/11), [#13](https://github.com/Morrison-Lab/swc/pull/13) and [#14](https://github.com/Morrison-Lab/swc/pull/14) (2026-11-05 to 2026-11-09).
  It reported a "missing import" and an "undefined" function that were both present in unchanged context.
  It also said "Python 3.13 is not available on hosted runners".
  Verify every finding against the code before acting on it, as for any review.
  For each false positive, write a rebuttal that cites the evidence you checked yourself, such as the file and line that defines the name.
  Then re-run with the rebuttals in the prompt and count only the re-run's verdict.
  This is the same bar as persuading any reviewer with evidence, and the rebuttals must be facts you verified, not assertions.
  On those three PRs it accepted the rebuttals and returned CLEAN.
- The reviewer differs from Claude in model and harness, so it meets the independence rule in [`adversarial-self-review`](../../shared/workflow/adversarial-self-review.md).
  The data rules apply here as to any hosted model, so use it only for work no data trigger covers.
- When posting the result, use the envelope above with `(Ollama Cloud <model>)` in the heading.
- `hooks/warn-merge-without-cross-harness-review.py` counts a `curl` POST to `https://api.ollama.com/api/chat` as a cross-harness review call ([ai-config#4849](https://github.com/Morrison-Lab/ai-config/issues/4849)).

Write the brief and the diff to files in the scratchpad first, and set `BRIEF` and `DIFF` to their paths.
Build the diff file with `scripts/diff-with-context.py`, so the model also gets the source around each hunk.
The brief must ask the model to end with one line, `VERDICT: CLEAN` or `VERDICT: NOT_CLEAN`.
The loop tries each model and stops at the first reply that holds a `VERDICT:` line.

```bash
set -o pipefail
PAYLOAD=$(mktemp); REVIEW=$(mktemp); trap 'rm -f "$PAYLOAD"' EXIT
for model in gpt-oss:120b gemma4:31b-cloud; do
  python3 -I -c 'import json, sys; m, b, d, o = sys.argv[1:5]; json.dump({"model": m, "stream": False, "messages": [{"role": "user", "content": open(b).read() + chr(10) * 2 + open(d).read()}]}, open(o, "w"))' \
    "$model" "$BRIEF" "$DIFF" "$PAYLOAD" || break
  curl -sS --max-time 600 https://api.ollama.com/api/chat \
    -H "Content-Type: application/json" --data-binary "@$PAYLOAD" \
    | python3 -I -c 'import json, sys; r = json.load(sys.stdin); c = r.get("message", {}).get("content", ""); print(c) if c.strip() else sys.exit("no content: " + str(r)[:500])' \
    > "$REVIEW" && grep -q 'VERDICT:' "$REVIEW" && { echo "MODEL: $model (Ollama Cloud)" >> "$REVIEW"; break; }
  : > "$REVIEW"
done
[ -s "$REVIEW" ] || { echo "Error: no Ollama Cloud verdict" >&2; false; }
```

Any non-zero exit, an empty `$REVIEW`, or a reply without a `VERDICT:` line counts as no verdict.
The trap keeps `$REVIEW` so you can read it; delete it once the verdict is recorded.

## OpenCode 2.0

OpenCode 2.0 was first seen on 2026-10-15 (<https://opencode.ai/v2/docs>, <https://opencode.ai/v2/docs/migrate-v1/>).
Nothing in this skill was measured on it.
Every `opencode` measurement above is from 1.18.x.

- V2 reads the same config files as V1, including `~/.config/opencode/opencode.json(c)`, `<project>/opencode.json(c)` and `.opencode/`.
  Existing agent, command and skill definitions are documented to keep working.
- V1 plugin implementations do not run in V2.
  `docs/opencode-hook-mapping.md` depends on the oh-my-openagent plugin, so a V2 session would lose the hook bridge.
  Either stay on V1 until that plugin has a V2 port, or move to V2 and accept that the guards then run only under Claude Code.
- The V2 install commands are `curl -fsSL https://opencode.ai/v2/install | bash` and `npm install -g @opencode/cli`.
  The docs say `mise use -g opencode` installs V1 on a `mise` older than 2026.10.9.
  The migration guide says the V2 curl installer replaces the V1 binary, and says to remove a package-managed V1 install first.
  That is vendor-documented and untested here, so check `opencode --version` after any install.
  V1 and V2 share the config locations, so keep a copy of the V1 config before converting it.

## Where opencode sits in the budget ladder

`memories/delegation.md`'s "Delegate heavy work to another CLI first" section
holds the order across `codex`, `agy`, `opencode`, and `openrouter` ---
including where OpenCode's hosted cost tiers
(free Zen, the `opencode-go/*` subscription, and OpenRouter's prepaid
balance) sit relative to `codex` and `agy`'s usage windows.
Read it there rather than re-deriving it here.

## Procedure

### 1. Confirm opencode is available and pick a tier

```bash
opencode --version
opencode models
```

**On Windows, the OpenCode desktop app does not provide the CLI, so "installed" and "available" diverge.**
Measured 2026-08-23: `@opencode-aidesktop` was present under `AppData\Local\Programs` while `opencode` resolved in neither Git Bash nor PowerShell, and `%APPDATA%\npm` was absent from the User `Path`.
How this file's 2026-08-19 measurements ran on the same machine is unrecorded --- an install surface since removed is one explanation --- so treat CLI availability as a per-session check rather than a machine property.
The recovery is two steps, both durable: `npm install -g opencode-ai` (landed 1.18.21), then add `%APPDATA%\npm` to the User `Path` if absent.
A User `Path` edit reaches **new** shells only, so the session that made it still prefixes the directory onto its own `PATH` (or calls the binary by full path) --- retrying the bare name in the same session reproduces the exact symptom the fix just cured.

- **Do:** treat `command not found` as an install-surface gap and run the npm install, even when the desktop app is visibly present.
- **Do:** export the npm directory onto the current session's `PATH` after the User `Path` edit, before retrying.
- **Don't:** read the desktop app's presence as the CLI being installed --- they are separate artifacts with separate install routes.

`opencode models` prints ids as `provider/model`, which is the routing signal from the section above.
A malformed config fails here rather than mid-run --- see Troubleshooting.
Smoke-test the exact hosted tier you intend to use:

```bash
opencode run -m opencode/deepseek-v4-flash-free "Reply with exactly the word: PONG"
opencode run -m opencode-go/deepseek-v4-pro "Reply with exactly the word: PONG"
```

Measured 2026-08-19 on opencode 1.18.15, the hosted-free smoke test returned
`PONG` in 7.9s.
The OpenCode Go **subscription's activation** was verified 2026-08-25;
that check confirmed the subscription is active, not that the smoke test above ran ---
the `opencode-go/*` line is the recipe for that test,
and its output was not observed in this session.

**That gap is closed as of 2026-09-04.**
`opencode run -m opencode-go/gpt-5.6-luna "Reply with exactly the word: PONG"` returned `PONG`, and a subsequent real dispatch (an adversarial prose review of a small diff) to the same id completed and returned a usable verdict.
So `opencode-go/*` is a confirmed-working route for judgment-bearing sidecar work, not only an active-subscription claim --- prefer it there over a bare `opencode/*` id, per the reachability caveat in the section above.
That result did not reproduce on another machine on 2026-10-22, where `opencode models` listed no `opencode-go/*` ids, so run `opencode models` before choosing the tier.

### 2. Prepare the prompt

As of 2026-08-19, `opencode run` takes the message as positional arguments, and `-f/--file` attaches files.
Use `--dir` to point the run at a repo, and `--variant` for a provider-specific reasoning effort.
Fetch anything from the network yourself and embed it in the prompt.

**There is no schema flag.**
`opencode run --help` on 2026-08-19 offered `--format json`, which emits the raw event stream rather than a schema-constrained final message, and nothing equivalent to codex's `--output-schema`.
So ask for the structure in the prompt and validate it on return.
Expect that validation to fail sometimes, because emitting strict JSON is one of the things small models are worst at.

**Name every target file's literal path --- do not hand the delegate a glob and expect it to resolve one.**
Measured 2026-08-28 on opencode CLI 1.18.15 (macOS), during a Morrison-Lab/gha#682 delegated multi-file R refactor: under `opencode/nemotron-3-ultra-free`, the agent's Glob tool returned zero matches for globs anchored under dot-prefixed directories --- `**/test-description-version.R` and `.github/workflows/scripts/tests/*.R` both came back empty even though the files existed.
The model recovered only because the brief also carried the literal file paths, which it then reached via `find` and a direct `Read` instead.
A brief that described the file set only by pattern, with no literal fallback, would have had nothing to recover with.

- **Do:** enumerate every file the delegate must read or edit as a literal path in the brief, especially anything under `.github/` or another dot-prefixed directory.
- **Do:** treat a zero-match Glob under a dotted path as an expected gap on this model rather than a bug to debug mid-dispatch.
- **Don't:** describe a target file set to an opencode delegate by glob pattern alone and assume it will resolve --- a real, existing file under `.github/workflows/scripts/tests/` returned no matches on this model.

### 3. Run it

**`--agent plan` is now inert; the stall it was meant to work around still reproduces.**
Measured 2026-09-04: `opencode run --agent plan -m <id> "<prompt>"` prints `agent "plan" is a subagent, not a primary agent. Falling back to default agent` and runs the default agent anyway --- the exact remedy the paragraph below once prescribed no longer selects an agent at all, and the warning is easy to miss in a tail-trimmed transcript.
The underlying stall reproduced the same day on a fresh default-agent run: a ~250-word review prompt produced zero output across a 300s foreground timeout and had still written nothing when backgrounded and checked later.
So treat the section below as a historical account of a workaround that stopped working, not as a live instruction --- there is currently no known `opencode run` flag that avoids the stall, and a stalled dispatch should be killed and retried rather than trusted to eventually finish.

`opencode run` defaults to the `build` agent, which runs with tools enabled.
Measured 2026-08-23 on 1.18.21 with `openrouter/stealth/ox-alpha`: a ~350-word diagnosis prompt (a Python traceback plus a function body, JSON-only output requested) produced zero streamed output across two default-agent runs --- one killed at a 5-minute timeout, the other left running in the background and never observed to finish --- while `--agent plan` completed the identical prompt in 36 seconds, and the default agent answered trivial and medium prompts in 13-15 seconds throughout.
A candidate explanation is the prompt's file paths inducing tool use that goes nowhere headless, but that mechanism is unconfirmed.
The measurements above are what this section asserts, over the version where `--agent plan` still worked.

- **Do:** treat a silent, multi-minute `opencode run` as a stall to kill and retry --- `--agent plan` no longer selects an agent as of 2026-09-04, so it is not an escape from the stall.
  When the stalled run passed a long prompt as a positional argument, try the 2026-10-22 prompt-in-file recipe, since a change of model alone did not help in those runs.
- **Don't:** rely on `--agent plan` to avoid the default-agent stall.
  It now falls back to the default agent it was meant to replace.

**A recipe that returned output where long positional prompts did not, measured 2026-10-22 (Linux desktop, opencode 1.18.34).**
Whether this is the same default-agent stall described above is not established.
A long review prompt (~6.7 KB) passed as one positional argument to `opencode run -m opencode/<id>` hit a 600 s `timeout` with 0 bytes of output, not even the `> build ·` banner.
That happened four times, on `deepseek-v4.1-flash-free`, `nemotron-3-ultra-free` and `glm-5.3-flash-free`, from the repo root and from a scratchpad directory, with and without file paths in the prompt.
A trivial prompt (`cd /tmp && opencode run -m opencode/glm-5.3-flash-free "Reply with exactly the word: PONG"`) returned in about 3 s.
Putting the prompt in a file (7.6 KB), passing a short positional message before `-f <file>`, and running from `/tmp` completed with a full, usable review four times in a row, each within a few minutes, all on `glm-5.3-flash-free`:

```bash
cd /tmp && opencode run -m opencode/glm-5.3-flash-free \
  "Follow the instructions at the top of the attached file and review the two diffs it contains. Do not use any tools." \
  -f <prompt-file>
```

Several things changed at once between the failing and working runs:

- the prompt moved from the positional argument into an attached file;
- the positional message became short;
- the cwd became `/tmp`;
- the prompt size differed (about 6.7 KB against 7.6 KB);
- every working run used `glm-5.3-flash-free`, which had also stalled with a long positional prompt.

No run varied one of these alone, so which change mattered is unknown.

- **Do:** when a long positional prompt stalls, retry with the full recipe above (prompt in a file, short positional message before `-f <file>`, cwd `/tmp`), since that combination is the one measured to work.
- **Do:** write the `-f <prompt-file>` attachment directly under `/tmp/` (for example, `/tmp/opencode-review-<id>.txt`), keep it at or below 20 KB (`<=20 KB`) on `opencode/glm-5.3-flash-free`, and wrap `opencode run` in `timeout 90` (or `timeout 120`):
  `opencode`'s file resolver skips paths inside dot-prefixed directories (such as `~/.gemini/` or worktrees nested under it), and `glm-5.3-flash-free` streamed 0 bytes after `> build · glm-5.3-flash-free` on a 34 KB attachment while completing in ~42--55 s on 7--13 KB attachments in the same session (measured 2026-10-27 and 2026-10-28, Antigravity, [ai-config#4798](https://github.com/Morrison-Lab/ai-config/issues/4798)).
- **Don't:** credit any single part of the recipe with the fix, or treat the recipe as proven on models other than `glm-5.3-flash-free`.

On that machine and date, `opencode models` listed no `opencode-go/*` ids, so `opencode-go/deepseek-v4-pro` returned "Model not found".
Step 1's "confirmed-working" result for `opencode-go/*` (2026-09-04) did not reproduce there;
the cause (account, configuration, or version) was not determined.
The alternative delegation CLIs were also unusable there: agy returned HTTP 429 "Individual quota reached", and gemini and cursor-agent were unauthenticated ([ai-config#4688](https://github.com/Morrison-Lab/ai-config/issues/4688)).

On the lab's Linux workstation on 2026-11-16 (Remote Control session, opencode 1.18.34), `opencode` was not on the shell's `PATH`.
The npm global install put it at `~/.npm-global/bin/opencode`, so prefix that directory onto `PATH` before reading `command not found` as no install.
`opencode models` again listed no `opencode-go/*` ids, only eleven `opencode/*-free` ids.
The recipe above, on `glm-5.3-flash-free` with a 19,996-byte attachment under `timeout 300`, returned a reasoned review of [gha#2065](https://github.com/Morrison-Lab/gha/pull/2065) with a `VERDICT:` line.
Two of its six findings were false positives, disproved by running the claimed-missing command in the image.

`opencode run` has no sandbox flag.
`opencode run --help` on 2026-08-19 listed none, and permissions come from the `permission` block in the opencode config.
`--auto` auto-approves everything not explicitly denied, and its own help calls it dangerous, so scope the config rather than reaching for that flag.
The root `opencode.json` in this repo is intentionally unscoped
(`permission: allow` for all tools, `opencode.json:23-37`)
to avoid interactive prompts for routine `gh`/`sh` pipelines.
This is the config-scoped equivalent of `--auto`
and is documented as deliberate here.
Prefer this repo-level allow over per-invocation `--auto`.

A headless run has nobody to answer a prompt, so settle every permission before it starts.
`opencode run` rejects any permission left at `ask`, then exits 0 with empty output (measured 2026-12-22, OpenCode CLI 1.18.21, on [gha#2681](https://github.com/Morrison-Lab/gha/pull/2681)).
`external_directory`, a path outside the project, defaults to `ask`, so one such read ends the run.
An explicit `deny` returns a tool error instead, and the agent carries on.

- **Do:** set every permission the run might reach to `allow` or `deny`, for example `OPENCODE_CONFIG_CONTENT='{"permission":"deny"}'` when the prompt already holds the diff.
- **Do:** treat exit 0 with empty output as a failed run.
- **Don't:** rely on a permission's default in a headless run.

For a long or multi-item run, borrow the background-runner-plus-DONE-marker *shape* from [`delegate-to-codex`](../delegate-to-codex/SKILL.md) step 3 rather than making a foreground call that the tool timeout will kill.
Borrow the shape and not the body.
**Four things in that skill's `run_one()` do not transfer**, and the fourth fails silently rather than erroring:

- **`-o <file>`**, which opencode has no equivalent of, so there is no per-item JSON file to write.
- **`--output-schema`**, which it has no equivalent of either.
- **stdin `-`**, which is not how a prompt is passed here.
  `opencode run` took the message as positional arguments as of 2026-08-19, so a literal `-` becomes the prompt text.
- **The `bytes=0` success gate**, which reads the `-o` file that was never written.
  It therefore reports `bytes=0` for every item, misclassifying a run that fully succeeded as one that entirely failed.

Capture stdout and gate on the exit status instead, per step 4.

**`MAXPAR` is the fifth, and it needs a provider-aware bound.**
Hosted providers enforce their own rate and concurrency limits.
Start with the provider's documented limit and reduce parallelism when responses report throttling.

A local bound sits below the provider's.
On a Linux desktop whose home directory is on NFS, on 2026-11-17 (opencode 1.18.34), three `opencode run` processes started together under one user left two failing at once with `Error: Unexpected error` and `database is locked`, exit 1.
The third ran on.
opencode keeps its session state in the SQLite file `~/.local/share/opencode/opencode.db`, with `-wal` and `-shm` files beside it.
There the file sat on that NFS home.
So treat runs under one user's home as serial unless measured otherwise.

- **Do:** run one `opencode run` at a time per user, looping over models one after another.
- **Don't:** read `database is locked` as a model or provider failure.
  It is a local collision, and the same run alone is the retry.

The same day, a review prompt of about 18 KB (brief plus a whole PR diff, [gha#2074](https://github.com/Morrison-Lab/gha/pull/2074)) got no answer from any free model.
`glm-5.3-flash-free`, `deepseek-v4.1-flash-free`, `beam-free` and `iceman-free` each ran to its timeout of 300 to 600 s with no events, even under `--format json`.
`nemotron-3.5-lightning-free` ended with `step_finish` reason `length`, 32,000 reasoning tokens and no output.
A 20 KB prompt for another PR had worked on `glm-5.3-flash-free` the day before, so size alone does not predict it.
Cutting the diff to the action and its scripts (about 10 KB, tests and docs left out) got `glm-5.3-flash-free` to return a reasoned verdict in about 6 minutes.

- **Do:** when every free model stalls on a whole diff, send the core files alone and say in the review which files were left out.
- **Don't:** retry the same whole-diff prompt on another free model after a timeout, or read the silence as a model failure.

### 3a. Send the fix for an OpenCode mistake back to OpenCode, with its own UMS pass

Inferred from Ezra's `agy` directive (2026-09-02, [ai-config#3073](https://github.com/Morrison-Lab/ai-config/issues/3073)).
His wording named `agy` only.
When a checker, gate, test or reviewer finds a defect in OpenCode output, re-dispatch the fix to the same model, name the owning memory file in the brief, and ask for the fix and a dated entry (pattern to adopt, anti-pattern to stop) together.
Confirm the entry landed with `git diff -- <memory file>` before committing.
The full rule is in [`delegate-to-agy`](../delegate-to-agy/SKILL.md) step 4a.

### 4. Detect failure

With no `-o` capture file, key on the exit status and on empty stdout.
Then check something codex's step 4 does not have to: a small model's usual failure is a **fluent wrong answer** rather than an error, so output validation matters more here than exhaustion detection does.
Re-run only the items that actually failed.

### 5. Collect, validate, synthesize

Read the results, re-derive every count and citation, and integrate.
Claude owns this step.

## Troubleshooting

**Every invocation fails with a config error when a model declares `limit.context` without `limit.output`.**
Reported 2026-08-19 in [ai-config#1693](https://github.com/Morrison-Lab/ai-config/issues/1693): `~/.config/opencode/opencode.jsonc` had `gemma4:12b` and `granite4:7b-a1b-h` each carrying `limit.context` alone, and every `opencode` call failed until both were given an `output` value.
The schema wants the pair.

Two things make it a plausible first-run trap.
The failure is total rather than scoped to the offending model, so it looks like a broken install rather than a config typo.
And it fires on `opencode models` too, so the command you would reach for to diagnose it fails the same way.

The fix is to give every model that declares `limit.context` a `limit.output`, or to drop the `limit` block entirely --- as of 2026-08-19 the models in that file carrying no `limit` at all were unaffected.

**A total, immediate hosted-free-tier failure is per-model availability, not a tier-wide outage --- retry the identical prompt on a different `opencode/*-free` id before escalating.**
Measured 2026-08-28 on opencode CLI 1.18.15 (macOS), during a Morrison-Lab/gha#682 delegated multi-file R refactor: `opencode/deepseek-v4-flash-free` failed a dispatch with `UnknownError: "Unexpected server error. Check server logs for details."` (carrying an `err_...` reference), exit 1, before doing any work --- zero edits.
Retrying the exact same prompt on `opencode/nemotron-3-ultra-free`, a different id on the same hosted-free tier, completed the task.

This is a different failure from the config error above: it happens mid-dispatch on an otherwise-working config, and the fix is a same-tier model swap rather than an edit to `opencode.jsonc`.
This is a same-tier, cross-model retry among hosted providers.

- **Do:** on a total, immediate `UnknownError` from one `opencode/*-free` model, retry the identical prompt on a different free-tier model id before falling back to a metered CLI.
- **Do:** treat a per-model server error as availability noise for that model, not as proof the hosted-free tier itself is down.
- **Don't:** read one free-tier model's `UnknownError` as exhausting the hosted-free tier --- a sibling free model completed the identical prompt immediately afterward.
- **Don't:** use this retry rule for restricted data unless the repository
  explicitly approves the hosted destination.

## Relationship to other skills

- **[`delegate-to-codex`](../delegate-to-codex/SKILL.md)** --- the same shell-out shape aimed at a metered frontier CLI.
  Read its steps 2 to 5 for the background runner and DONE-marker poll rather than duplicating them here.
  What does not carry over is its data-sensitivity trigger, which splits into the routing rule above.
- **[`select-model`](../select-model/SKILL.md)** --- picks *which Claude model* runs a task.
  This skill decides whether the task runs on Claude at all.
- **[`agent-builder`](../agent-builder/SKILL.md)** --- an opencode model is a different model family from both Claude and codex, so it is a cheap cross-family second reader for that skill's "paranoid reviewer" role.
  How much its agreement is worth is governed by [`self-review-fallback`](../../shared/workflow/self-review-fallback.md)'s cross-vendor section.
- **[`ums`](../ums/SKILL.md)** --- record new opencode mechanics here as they are measured, since the model list and the version above will go stale.

## Anti-patterns

- ❌ Sending data-triggered work to an `opencode/*`, `opencode-go/*`, or `openrouter/*` model
  because it is free or subscription-covered ---
  billing facts say nothing about data leaving the machine.
- ❌ Passing `--auto` to widen a delegate's permissions instead of scoping the config (repo root `opencode.json` uses a blanket-allow config intentionally as the scoped equivalent --- see above --- prefer that over `--auto` per-run).
- ❌ Quoting a count, a line number, or a citation a free model returned without re-deriving it.
- ❌ Skipping OpenCode's hosted-free tier for small mechanical work because Codex is stronger ---
  Codex has a window to conserve while OpenCode Zen consumes no quota.
- ❌ Handing a free hosted model the authoring or judgment task that needed Claude's own context.
