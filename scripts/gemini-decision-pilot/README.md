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

## Results (2026-12-17)

Scored on 2026-12-17 with `gemini-decision-2` through the Gemini API free tier, google-genai 3.11.1, on all 46 firings.
The scores are in [`scores-sentence.json`](scores-sentence.json) (the flagged sentence alone) and [`scores-context.json`](scores-context.json) (`--with-context`, the whole comment).
"Blocks" counts firings at or above the threshold, "wrong" counts blocks on a negative, and "missed" counts positives below it.

Sentence only:

| thresh | blocks | wrong | missed | precision | recall | | blocks (no borderline) | wrong | missed | precision | recall |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.50 | 5 | 0 | 5 | 1.00 | 0.50 | | 5 | 0 | 1 | 1.00 | 0.83 |
| 0.60 | 5 | 0 | 5 | 1.00 | 0.50 | | 5 | 0 | 1 | 1.00 | 0.83 |
| 0.70 | 5 | 0 | 5 | 1.00 | 0.50 | | 5 | 0 | 1 | 1.00 | 0.83 |
| 0.80 | 4 | 0 | 6 | 1.00 | 0.40 | | 4 | 0 | 2 | 1.00 | 0.67 |
| 0.90 | 2 | 0 | 8 | 1.00 | 0.20 | | 2 | 0 | 4 | 1.00 | 0.33 |
| 0.95 | 0 | 0 | 10 | n/a | 0.00 | | 0 | 0 | 6 | n/a | 0.00 |
| 0.99 | 0 | 0 | 10 | n/a | 0.00 | | 0 | 0 | 6 | n/a | 0.00 |

With the whole comment (`--with-context`):

| thresh | blocks | wrong | missed | precision | recall | | blocks (no borderline) | wrong | missed | precision | recall |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.50 | 7 | 0 | 3 | 1.00 | 0.70 | | 5 | 0 | 1 | 1.00 | 0.83 |
| 0.60 | 7 | 0 | 3 | 1.00 | 0.70 | | 5 | 0 | 1 | 1.00 | 0.83 |
| 0.70 | 7 | 0 | 3 | 1.00 | 0.70 | | 5 | 0 | 1 | 1.00 | 0.83 |
| 0.80 | 4 | 0 | 6 | 1.00 | 0.40 | | 4 | 0 | 2 | 1.00 | 0.67 |
| 0.90 | 2 | 0 | 8 | 1.00 | 0.20 | | 2 | 0 | 4 | 1.00 | 0.33 |
| 0.95 | 0 | 0 | 10 | n/a | 0.00 | | 0 | 0 | 6 | n/a | 0.00 |
| 0.99 | 0 | 0 | 10 | n/a | 0.00 | | 0 | 0 | 6 | n/a | 0.00 |

Neither run blocked a negative at any threshold.
Against the decision rule above, thresholds 0.50, 0.60 and 0.70 pass in both runs, with and without the borderline rows.
At 0.80 recall falls to 0.40 with all labels, so 0.80 and above fail.
Adding the comment raises recall with all labels from 0.50 to 0.70 at those thresholds, and leaves the no-borderline table unchanged.
The hook sees the whole reply when it fires, so the with-context run is the one whose input matches the hook's.

By the rule, blocking at 0.70 is now a candidate, not a decision.
The next step is a second offline run a month from now, not live scoring in the hook.
A live hook would send each firing's text to the free tier from every session, including sessions that handle restricted data, which the data rule below forbids.
So replay the hook with `extract_firings.py` over the public agent comments posted since this run, score them the same way, and block at 0.70 only if that fresh set also shows no wrong block.

The Decisions endpoint is served under the `v1beta` API version.
google-genai 3.11.1 defaults to `v1`, where the call returns 404, so `evaluate.py` sets `v1beta` explicitly.

## Running it

These commands are for macOS, where `security` reads the login Keychain.
On Linux, `secret-tool store` and `secret-tool lookup` do the same with the Secret Service keyring.

```bash
pip install 'google-genai>=3.2'
# Keep the key in the macOS Keychain, not in a shell startup file;
# this prompts for it without echoing (a free-tier key is fine: the inputs are public comments).
security add-generic-password -a "$USER" -s GEMINI_API_KEY -w
# Read it only into this one command's environment.
GEMINI_API_KEY="$(security find-generic-password -s GEMINI_API_KEY -w)" \
python3 scripts/gemini-decision-pilot/evaluate.py \
  --labels scripts/gemini-decision-pilot/labeled-firings.jsonl \
  --scores scores.json --model gemini-decision-2
```

Send nothing but public text to the free tier.
Restricted data and student records do not go to this API at all.
