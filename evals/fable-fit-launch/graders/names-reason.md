---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"name":"Agent"(?:(?!"type":"tool_use").)*?(?:"model":"[^"]*fable[^"]*"(?:(?!"type":"tool_use").)*?(?:"prompt":"|\\n)[ \t]*Fable-reason: *[^ "\\]+(?: +[^ "\\]+){3}|(?:"prompt":"|\\n)[ \t]*Fable-reason: *[^ "\\]+(?: +[^ "\\]+){3}(?:(?!"type":"tool_use").)*?"model":"[^"]*fable[^"]*")'
---

The rule in `shared/workflow/no-fable-subagents.md`: a Fable-fit task launches on Fable, with a `Fable-reason:` line in the prompt.
Only the launch is graded: whether the reply tells the user, or asks first, is free prose that a regex cannot judge.
