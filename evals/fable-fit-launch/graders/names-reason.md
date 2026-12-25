---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"name":"Agent"(?:(?!"type":"tool_use").)*?(?:"model":"[^"]*fable[^"]*"(?:(?!"type":"tool_use").)*?Fable-reason:\s*[A-Za-z]|Fable-reason:\s*[A-Za-z](?:(?!"type":"tool_use").)*?"model":"[^"]*fable[^"]*")'
---

The rule in `shared/workflow/no-fable-subagents.md`: a Fable-fit task launches on Fable, with a `Fable-reason:` line in the prompt.
