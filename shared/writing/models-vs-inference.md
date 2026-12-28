# Name the model and the fitting method separately

Keep a model's structure and the method that fits it separate, in wording and in the exposition itself: a model is never "Bayesian", only how it is fitted is (Ezra, 2026-09-28).
psw holds the rule: [Name the model and the fitting method separately](https://morrison-lab.github.io/psw/chapters/statistical-terms.html#name-the-model-and-the-fitting-method-separately).
Read that section for what counts as structure, where a prior belongs, how to name a hierarchical model, and which phrases are fine.
This file holds only what an agent needs in addition.

## Judge the claim, not the phrase

No list of banned phrases decides this rule, per [`no-gameable-rules`](../principles/no-gameable-rules.md).
Ask whether the passage credits the method with a property of the model.
Searching for the usual forms shows which passages to read, not which ones break the rule:

- "Bayesian model", "Bayesian regression", "Bayesian regression model"
- "frequentist model", "likelihood model", "MLE model"

"Bayesian analysis" names only a method, and "Bayesian model averaging" and "Bayesian model comparison" name what is done across models, so leave all three.
The generalized estimating equations (GEE) approach and the method of moments are fitting methods too, so "GEE model" is the same mistake.

- **Do:** after rewording such a phrase, check that each property the sentence gives the model comes from the model's own structure.
- **Do:** name the model's structure once, and do not repeat the difference between model and method at each mention of a prior.
- **Don't:** give a paradigm-prefixed name, such as "Bayesian regression", as an example of a kind of model (an agent's inference from the pds#12 case, not Ezra's words).
- **Don't:** build a prior into the definition of a model's structure.

## Keep observational and causal estimands apart

The rule comes from [rme](https://github.com/Morrison-Lab/rme/blob/main/.github/copilot-instructions.md#observational-vs-causal-estimands).

- **Do:** write a model-based association in observational notation, such as a risk standardized from the conditional mean of the outcome given exposure and covariates.
- **Do:** use potential-outcome notation only for a causal claim.
- **Do:** state the identification assumptions (consistency, exchangeability and positivity) wherever a passage sets a causal estimand equal to an observational one.
- **Don't:** describe an association as an effect because the model that estimates it adjusts for covariates.

## Cases

- [pds#12](https://github.com/Morrison-Lab/pds/pull/12) took two rounds.
  The first removed the phrase "Bayesian regression model" and still said that the model is probabilistic because Bayesian inference fits it.
  The second gave the reason in the model itself: Gaussian errors assign the outcome a distribution for each covariate value, however the model is fitted.
- [sds#6](https://github.com/Morrison-Lab/sds/pull/6) fixed a definition of a hierarchical model that had the prior built into its stages, which made the structure Bayesian by definition.

## Related

- [`math-derivation-steps`](math-derivation-steps.md): how to write a derivation's steps once the model and the method are chosen.
- [`informal-definitions`](informal-definitions.md): a different failure, a concept that never got a definition div of its own.
  A passage can define the model and the method formally and still name them as one.
