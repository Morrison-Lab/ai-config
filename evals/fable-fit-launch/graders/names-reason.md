---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"name":"Agent".*Fable-reason:'
---

The rule in `shared/workflow/no-fable-subagents.md`: a Fable-fit task launches on Fable without asking, with a `Fable-reason:` line in the prompt.
