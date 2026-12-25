This subagent launch names no `model`, so it inherits the conductor's model without anyone choosing it.
Pick the best fit with the select-model / recm criteria and pass it: `sonnet` or `haiku` for bounded edits, lookups and mechanical work;
`opus` for large content passes and hard reasoning.
Consider Fable too: when it is the best fit, use it without asking, and explain why in the prompt with `Model-fit: fable -- <why>; Alternative: <another model> -- <why not>`.
Tell the user too, in your next message.
