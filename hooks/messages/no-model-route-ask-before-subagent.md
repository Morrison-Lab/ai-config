[hook: no-model-route-ask-before-subagent] Denied: this asks the user for an outside model route: "{sentence}".
No `Agent` call with `model` set appears in this session (ai-config#6938).
Claude is a model you can already run, with no key, credit or network change (Ezra, 2026-12-19: "why not use claude as a big model?").
Run the task as a subagent with `model` set, and give it the prompts without the answer key.
If the work needs a model Claude cannot stand in for, such as a small model under test, say in the message why a Claude subagent will not do, and post it again.
See shared/workflow/research-before-asking.md, "Count Claude among the models you can run".
ALLOW_MODEL_ROUTE_ASK=1 overrides.
