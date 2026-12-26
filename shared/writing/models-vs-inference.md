# Name the model and the fitting method separately

Keep a model's structure and the method that fits it separate, in wording and in the exposition itself: a model is never "Bayesian", only how it is fitted is (Ezra, 2026-09-28).
psw holds the rule: [Name the model and the fitting method separately](https://morrison-lab.github.io/psw/chapters/word-choice.html#name-the-model-and-the-fitting-method-separately).
Read that section for what counts as structure, where a prior belongs, how to name a hierarchical model, and which phrases are fine.
This file holds only what an agent needs in addition.

## Judge the claim, not the phrase

No list of banned phrases decides this rule, per [`no-gameable-rules`](../principles/no-gameable-rules.md).
Ask whether the passage credits the method with a property of the model.
A search for the usual forms only finds places to read:

- "Bayesian model", "Bayesian regression", "Bayesian regression model"
- "frequentist model", "likelihood model", "MLE model"

"Bayesian model averaging" and "Bayesian model comparison" name what is done across models, so leave them.

- **Do:** after rewording such a phrase, check that each property the sentence gives the model comes from the model's own structure.
- **Do:** say once that a prior belongs to the inference, then move on, rather than repeating the point at each mention of a prior.
- **Don't:** give a paradigm-prefixed name, such as "Bayesian regression", as an example of a kind of model.
- **Don't:** build a prior into the definition of a model's structure.

## Cases

- [pds#12](https://github.com/Morrison-Lab/pds/pull/12) took two rounds.
  The first removed the phrase "Bayesian regression model" and still said that the model is probabilistic because Bayesian inference fits it.
  The second gave the reason in the model itself: Gaussian errors assign the outcome a distribution for each covariate value, however the model is fitted.
- [sds#6](https://github.com/Morrison-Lab/sds/pull/6) fixed a definition of a hierarchical model that had the prior built into its stages, which made the structure Bayesian by definition.

## Related

- [`math-derivation-steps`](math-derivation-steps.md): how to write a derivation's steps once the model and the method are chosen.
- [`informal-definitions`](informal-definitions.md): a concept that never got a definition div of its own.
