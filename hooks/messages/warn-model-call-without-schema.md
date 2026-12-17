[hook: warn-model-call-without-schema] This edit adds a call to a model API or a headless agent CLI,
and the file asks for no schema-checked reply.
When code reads the reply, request a schema instead of parsing free text:
OpenRouter or OpenAI `response_format` with `json_schema` (on OpenRouter add `provider.require_parameters: true`),
Gemini `responseSchema`,
the Claude Code CLI's `--json-schema`,
Codex `--output-schema`,
or forced tool use.
JSON mode (`json_object`) and `tool_choice: auto` do not count, since neither checks the reply against a schema.
A CLI with no schema flag, such as `gemini -p` or `opencode run`, needs the opt-out comment below or a call through an API that takes a schema.
A reply meant only for a person needs none;
say so with a `structured-output: none: <reason>` comment.
Ezra, 2026-12-17.
Rule: shared/workflow/structured-data-in-structured-formats.md (Model outputs and machine-read handoffs).
