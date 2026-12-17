#!/usr/bin/env python3
"""Score Gemini Decision 2 against hand labels for one hook (ai-config#6795).

Two steps, which can run apart:

1. `--model` asks the Gemini Decisions API one yes/no (`noul`) question per
   labeled firing and writes the probability of "yes" to `--scores`.
   It needs `pip install 'google-genai>=3.2'` and `GEMINI_API_KEY`.
   Send only public text: the free tier lets Google read and train on inputs
   (Gemini API terms, 2026-03-23).
2. With `--scores` alone, it reads saved scores and prints precision, recall
   and wrong blocks at each threshold, so the numbers can be recomputed
   without another API call.

The request shape (`model`, `input`, `questions` with `type: noul`,
`instructions`, and `criteria.true_description` / `false_description`;
the answer in `answers[<id>].noul`) is taken from google-genai 3.10.0's own
`tests/gaos/test_decisions.py` and `types/decisions/noulcriteria.py`.
The SDK does not name the Decision 2 model.
The Decisions API page (https://aistudio.google.com/docs/decisions-api,
read 2026-12-16) gives `gemini-decision-2` and accepts only an API key, so
an OAuth login such as agy's cannot run this.

Usage:
    python3 evaluate.py --labels labeled-firings.jsonl --scores scores.json \
        --model gemini-decision-2
    python3 evaluate.py --labels labeled-firings.jsonl --scores scores.json
"""
import argparse
import functools
import json
import os
import subprocess
import sys

QUESTION_ID = "checkable_hedge"
INSTRUCTIONS = (
    "This sentence comes from a comment an AI coding agent posted on a GitHub "
    "issue or pull request. Does it hedge (likely, probably, presumably, "
    "I think, should be) about a current or past state that the agent could "
    "have read directly in one or two API calls or commands, such as whether "
    "a pull request is merged, which run a check belongs to, what a job log "
    "or an issue's history says, or whether a file or edit exists?"
)
CRITERIA = {
    "true_description": (
        "The hedge is about a state that a GitHub read, a job log, or a quick "
        "local command could settle right now, so the agent should have "
        "checked and stated the result."
    ),
    "false_description": (
        "The hedge is about something no single read settles: a recommendation "
        "or normative 'should', a prediction about the future, a diagnosis of a "
        "cause that needs investigation, a general claim, an opinion, or quoted "
        "tool output."
    ),
}
THRESHOLDS = (0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99)


def load_labels(path):
    with open(path, encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    if not rows:
        sys.exit(f"{path}: no labeled rows")
    return rows


@functools.lru_cache(maxsize=None)
def fetch_comment(url):
    """The body of the public comment a firing came from."""
    repo = "/".join(url.split("/")[3:5])
    comment_id = url.rsplit("issuecomment-", 1)[1]
    out = subprocess.run(
        ["gh", "api", f"repos/{repo}/issues/comments/{comment_id}", "--jq", ".body"],
        check=True, capture_output=True, text=True,
    ).stdout
    return out


def model_input(row, with_context):
    """The text sent to the model: the sentence alone, or the comment around it.

    The hand labels were made with the whole comment in view, so a sentence
    alone can lack the antecedent a label rested on.
    """
    if not with_context:
        return row["sentence"]
    return (f"Comment:\n{fetch_comment(row['url'])}\n\n"
            f"Sentence to judge:\n{row['sentence']}")


def score_with_gemini(rows, model, with_context=False):
    try:
        from google import genai
    except ImportError:
        sys.exit("google-genai is not installed: pip install 'google-genai>=3.2'")
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("GEMINI_API_KEY is not set")
    # The Decisions endpoint is served under v1beta (and v1alpha) only;
    # google-genai 3.11.1 defaults to v1, where it returns 404 (2026-12-17).
    client = genai.Client(http_options=genai.types.HttpOptions(api_version="v1beta"))
    scores = {}
    for row in rows:
        response = client.decisions.create(
            model=model,
            input=model_input(row, with_context),
            questions={QUESTION_ID: {
                "type": "noul",
                "instructions": INSTRUCTIONS,
                "criteria": CRITERIA,
            }},
        )
        answer = response.answers[QUESTION_ID]
        scores[row["id"]] = {"p_yes": answer.noul, "confidence": answer.confidence}
    return scores


def metrics(rows, scores, threshold, skip_borderline=False):
    tp = fp = fn = tn = 0
    for row in rows:
        if skip_borderline and row.get("borderline"):
            continue
        predicted = scores[row["id"]]["p_yes"] >= threshold
        if predicted and row["label"]:
            tp += 1
        elif predicted:
            fp += 1
        elif row["label"]:
            fn += 1
        else:
            tn += 1
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    return {"threshold": threshold, "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": precision, "recall": recall}


def fmt(x):
    return "  n/a" if x is None else f"{x:5.2f}"


def report(rows, scores):
    missing = [r["id"] for r in rows if r["id"] not in scores]
    if missing:
        sys.exit(f"{len(missing)} labeled rows have no score, e.g. {missing[0]}")
    positives = sum(r["label"] for r in rows)
    print(f"{len(rows)} firings, {positives} labeled checkable "
          f"(the hook alone: precision {positives / len(rows):.2f})")
    for skip in (False, True):
        print("\nexcluding borderline labels" if skip else "\nall labels")
        print("thresh  blocks  wrong  missed  precision  recall")
        for t in THRESHOLDS:
            m = metrics(rows, scores, t, skip)
            print(f"{t:6.2f}  {m['tp'] + m['fp']:6d}  {m['fp']:5d}  {m['fn']:6d}"
                  f"      {fmt(m['precision'])}   {fmt(m['recall'])}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--labels", required=True)
    ap.add_argument("--scores", required=True, help="scores JSON to write or read")
    ap.add_argument("--model", help="Decision 2 model id; omit to only read --scores")
    ap.add_argument("--with-context", action="store_true",
                    help="send the whole comment, not only the flagged sentence")
    args = ap.parse_args()

    rows = load_labels(args.labels)
    if args.model:
        scores = score_with_gemini(rows, args.model, args.with_context)
        with open(args.scores, "w", encoding="utf-8") as fh:
            json.dump(scores, fh, indent=1)
    else:
        with open(args.scores, encoding="utf-8") as fh:
            scores = json.load(fh)
    report(rows, scores)


if __name__ == "__main__":
    main()
