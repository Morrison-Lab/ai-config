# Gemini Decision 2 pilot on `warn-hedged-checkable-claim`

Tracking issue: [#6795](https://github.com/Morrison-Lab/ai-config/issues/6795).
Background on the model: the Gemini Decision 2 section of wai's Coding Agents chapter ([wai#330](https://github.com/Morrison-Lab/wai/pull/330)).

## Question

[`warn-hedged-checkable-claim.py`](../../hooks/warn-hedged-checkable-claim.py) warns when one sentence holds a hedge word and a word that looks checkable.
It cannot block, because the lexical pairing cannot tell "#12 is probably merged" from "this should be fixed before merge".
The pilot asks whether Gemini Decision 2, given one yes/no question with written criteria, separates the two well enough to let the hook block at a high threshold.

## Files

- [`extract_firings.py`](extract_firings.py) rebuilds the hook's past firings.
  The hook keeps no log, so the script fetches issue and PR comments from a public repository, keeps those with the Claude Code footer, and runs the hook's own `hedged_claims()` over each.
- [`labeled-firings.jsonl`](labeled-firings.jsonl) holds every firing, hand-labeled.
  `label` is true when the hedge is about a state the agent could have read in one or two calls (a pull request, issue timeline, check run, job log, or file).
  `borderline` marks the labels a second reader might flip, and `note` gives the reason.
- [`evaluate.py`](evaluate.py) asks Decision 2 the question for each firing, saves the scores, and prints precision and recall at several thresholds.
  [`test_evaluate.py`](test_evaluate.py) checks the metrics with stub scores.

## Data (2026-12-16)

The replay read the 20,000 most recent comments in ai-config, 10,029 in gha and 1,393 in wai.
Of the 7,452 agent comments among them, 46 sentences fired the hook: 33 in ai-config, 13 in gha and none in wai.
10 of the 46 are labeled checkable, so the hook's own precision is 0.22.
Of the 36 false hits, 14 are a normative "should" and 3 are quoted tool output.
The rest are diagnoses, predictions, opinions and general claims.
5 labels are borderline.

Only 3 firings fall in the most recent 3,000 ai-config comments.
The rule and its warning landed in #4417, and agents have hedged less since, so the set is small and old.

## Decision rule

Set before any scores exist:

- The hook may block at a threshold only if, on this set, that threshold makes no wrong block among the 36 negatives and catches at least half of the 10 positives, with and without the borderline rows.
  If the two tables disagree, the threshold fails.
- Because 10 positives cannot pin precision near 1, a pass makes blocking a candidate, not a decision.
  The hook should then log its firings with the score for a month and block only if no wrong block shows up there either.
- Otherwise the hook stays warn-only.

The labels were made with the whole comment in view, so a sentence alone can lack the antecedent a label rested on.
Run the evaluation twice, with and without `--with-context`, so low recall from missing context is not read as the model's limit.
The rule must hold in the run whose input matches what the hook would send at the time it fires.

## Running it

```bash
pip install 'google-genai>=3.2'
export GEMINI_API_KEY=...   # a free-tier key is fine: the inputs are public comments
python3 scripts/gemini-decision-pilot/evaluate.py \
  --labels scripts/gemini-decision-pilot/labeled-firings.jsonl \
  --scores scores.json --model <Decision 2 model id from AI Studio>
```

Send nothing but public text to the free tier.
Restricted data and student records do not go to this API at all.
