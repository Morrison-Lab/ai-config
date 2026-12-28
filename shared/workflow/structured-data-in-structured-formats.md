# Store structured data in structured formats

Ezra (d-morrison), 2026-10-13 (DATA 571 project, "Track every course resource" thread):
store structured data in structured formats where feasible,
and render it into documents from the data file,
instead of keeping it as hand-written tables or lists in prose.

## Why

A hand-edited Markdown table cannot be counted, filtered, sorted or reused by another page.
Each added row is a prose diff that review has to read as text,
and two copies of the same list drift apart.
A data file (CSV, YAML or JSON) gives one source of truth that the page, a checker and a script can all read.

## How

- A list or table of like items (courses, resources, channels, glossary terms, datasets) goes in a CSV, YAML or JSON file in the repository's data folder, one record per item.
- The page reads the file and builds the table or list with a small function.
  Model: the DATA 571 notes' `chapters/data/channels.csv`, read by `chapters/channels.qmd`.
- List the file under the page's `resources:` when the site publishes it, and keep the old rendered output as the test:
  render before and after and compare the output text, so a conversion changes nothing the reader sees.
- Convert an existing hand-written table in its own PR, verbatim, apart from any content change.
- Markdown inside a cell (links, footnote markers, citations) is fine;
  keep a column for each distinct kind of value so it can be filtered.

## One home per fact, and generate every other copy

Ezra asked on 2026-12-10, in the CSCI 201 project,
"should we have cai and psc rules for maintaining a single source of truth?"
([#6610](https://github.com/Morrison-Lab/ai-config/issues/6610)).
A fact the project itself owns, such as a date, a weight, a course's structure or a setting, gets one home: a data file.
Every other place the fact appears is written from that file by a script, or links to it.
Nobody types the fact a second time, in a page, a config file or another repository.

- **The data file is the only place to edit.**
  A page shows the fact through a generated include, a Quarto variable (`{{< var dates.midterm-1.long >}}`) or a table built from the file.
- **The generator writes every view,** and the views are committed or rendered from it, never hand-edited.
  Mark committed views as generated (a header comment, `linguist-generated` in `.gitattributes`).
- **CI fails when a view is stale.**
  Run the generator in CI and fail when the tree changes.
  A generator's own `--check` mode does this,
  and so does gha's reusable `check-generated-files` ([gha#2382](https://github.com/Morrison-Lab/gha/pull/2382)), which runs any generator command.
  Call it rather than writing another `--check` mode ([`dont-copy-decompose`](../principles/dont-copy-decompose.md)).
  For a local guard before the commit, add the
  [pre-commit hook pattern](generated-artifact-precommit-hook.md).
- **Where the fact has a recognizable shape, CI also fails on a hand-typed copy,** such as a date typed into a page instead of a variable.
  Such a check is repository-specific, because only the repository knows the fact's shape.
- **Another repository reads the file;** it never keeps a copy.
  When it cannot read it at run time, a sync workflow writes the copy, as [`dont-copy-decompose`](../principles/dont-copy-decompose.md) allows.

Cases from 2026-12-09:

- CSCI 201's dates are written once, in csci201's `data/calendar.yml`.
  `tools/calendar.py` writes the calendar table, `data/dates.yml` (which the Canvas setup reads) and `_variables.yml` (which the syllabus prose uses), and its `--check` mode fails on stale output ([csci201#96](https://github.com/Morrison-Lab/csci201/pull/96)).
  Before it, the calendar page, the syllabus and the Canvas setup each held a typed copy of the dates, and nothing said whether they agreed.
- The CSCI 201 Canvas courses' modules, groups and placeholders are written once, in mcsg's `canvas-setup.yml`, and a rerunnable script applies them, so a change is an edit to the file and a rerun, not clicks in two course shells.
- The site landing page is one gha action, `landing-page`, which replaced a `create_landing_page.sh` that each course repository carried.
  That is the component form of the same rule ([`dont-copy-decompose`](../principles/dont-copy-decompose.md)).

The difference from [`avoid-hardcoding-external-data`](../coding/avoid-hardcoding-external-data.md): there the source of truth is outside the repository (a lockfile, an API), so the rule is to read it.
Here the repository is the source, so the rule is to give the fact one home inside it and generate the rest.

No hook enforces this,
because an agent's edit cannot show whether a typed value repeats a fact held elsewhere.
The CI checks above are the mechanism.
The prose rule for code is psc's DRY section ([psc#205](https://github.com/Morrison-Lab/psc/pull/205)).

## Model outputs and machine-read handoffs

Ezra asked on 2026-12-17, in the Infra project,
"should we put a rule into ai-config to prefer structured data over unstructured wherever possible?",
after asking whether to use OpenRouter's structured outputs ([gha#2494](https://github.com/Morrison-Lab/gha/issues/2494), [ai-config#6847](https://github.com/Morrison-Lab/ai-config/issues/6847)).
The rule above covers data at rest.
The same reasoning covers data in motion:
a value one program hands to another is read by code, so it should arrive in a form code can check.

- **When code reads a model's reply, ask for a schema-checked reply** whenever the API or CLI supports one:
  OpenRouter and OpenAI `response_format` with `type: json_schema`
  (on OpenRouter also send `provider.require_parameters: true`, so a provider that cannot honour the schema is skipped rather than ignoring it),
  Gemini `responseSchema` with `responseMimeType: application/json`,
  the Claude Code CLI's `--json-schema` (claude-code-action's `structured_output` output),
  Codex `--output-schema`,
  or forced tool use where none of those exists.
  Validate the parsed reply against the same schema before acting on it.
  The `structured-verdict` input of gha's `claude-code-review.yml` ([gha#2495](https://github.com/Morrison-Lab/gha/pull/2495)) is a worked example, and this repository's own Claude review uses it.
- **JSON mode is not a schema.**
  `response_format: {type: json_object}` only promises valid JSON, and `tool_choice: auto` lets the model skip the tool,
  so neither counts.
  A CLI with no schema flag (as of 2026-12-17, `gemini -p` and `opencode run`) needs the opt-out comment below, or a call through an API that takes one.
- **A schema-checked value may not loosen a check that free text already decided.**
  When a checked value and the prose disagree, take the stricter one;
  the model can still put a wrong value in a valid shape.
- **Pass data between tools, scripts and agents as JSON (or YAML, CSV) with a stated schema,**
  not as prose that the next program scrapes with a regular expression.
  This covers:

  - a script's output that another script reads;
  - a hook's ledger;
  - a subagent's report that a caller parses;
  - a workflow step's output.

  Prose stays right for anything only a person reads.
- **Prefer a form over free text for input a program will read,**
  such as a GitHub issue form (`.github/ISSUE_TEMPLATE/*.yml`) for issues a script triages.

A reply or report meant only for a person needs no schema.
Mark such a call with a `structured-output: none: <reason>` comment, so the hook below and a reviewer can see the choice was made.

The gate is `hooks/warn-model-call-without-schema.py`:
it warns when a Write or Edit adds a model API, SDK or headless agent CLI call to a code or workflow file that asks for no schema and has no such comment.
It cannot see a handoff between tools, since nothing lexical marks text that another program will parse;
the [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md) checklist covers that.

- **Do:** send `response_format` with a JSON schema (or the CLI's schema flag) on a model call whose reply code reads, and validate the result.
- **Don't:** ask a model for JSON in the prompt alone and parse its reply with a regular expression.
- **Do:** emit a handoff between scripts as JSON and read it with a JSON parser.
- **Don't:** have one script print prose that another script greps for a verdict.

## Exceptions

A one-off list of a few items that no other page will read can stay as prose.
Do not force tabular data into a format that hides it from review, such as a binary spreadsheet.

## Summary

- **Do:** put like records in a data file and render from it.
- **Don't:** add rows to a hand-written table when a data file for it exists or would serve.
- **Do:** give each fact the project owns one home in a data file, generate every other copy, and fail CI on stale output.
- **Don't:** type a date, weight or setting into a page or config file when a data file already holds it.
  Use its variable or generated include.
- **Do:** request a schema-checked reply from any model whose reply code reads, and pass data between programs as JSON with a schema.
- **Don't:** parse a model's free-text reply, or another script's prose, for a value a schema could have carried.
