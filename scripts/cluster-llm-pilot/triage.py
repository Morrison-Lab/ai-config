#!/usr/bin/env python3
"""Ask a llama.cpp server on localhost to assign P1/P2/P3 to each issue."""

import collections
import json
import os
import sys
import time
import urllib.request

PRIORITIES = ["P1", "P2", "P3"]
SYSTEM = (
    "You triage issues for a repository of AI coding agent instructions and hooks. "
    "P1 is urgent: active harm, lost work, or blocked merges. "
    "P2 is a real defect or improvement worth doing soon. "
    "P3 is minor or nice to have. "
    'Reply with JSON: {"priority": "P1"}.'
)
SCHEMA = {
    "type": "object",
    "properties": {"priority": {"type": "string", "enum": PRIORITIES}},
    "required": ["priority"],
}


def classify(base, row):
    payload = {
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"{row['title']}\n\n{row['body']}"},
        ],
        "temperature": 0,
        "max_tokens": 50,
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "triage", "strict": True, "schema": SCHEMA},
        },
    }
    request = urllib.request.Request(
        base + "/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + os.environ["LLAMA_API_KEY"],
        },
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        reply = response.read()
    try:
        content = json.loads(reply)["choices"][0]["message"]["content"]
        priority = json.loads(content)["priority"]
    except (ValueError, KeyError, IndexError, TypeError):
        priority = None
    if priority not in PRIORITIES:
        sys.exit(f"issue {row['number']}: unexpected model reply: {reply[:500]!r}")
    return priority


def main(base, issues_path, results_path):
    with open(issues_path, encoding="utf-8") as handle:
        rows = [json.loads(line) for line in handle]
    if not rows:
        sys.exit(f"no issues in {issues_path}")
    start = time.time()
    predictions = [
        {"number": r["number"], "label": r["label"], "predicted": classify(base, r)}
        for r in rows
    ]
    labels = collections.Counter(r["label"] for r in rows)
    summary = {
        "n": len(rows),
        "agreement": sum(p["label"] == p["predicted"] for p in predictions) / len(rows),
        "majority_baseline": max(labels.values()) / len(rows),
        "seconds": round(time.time() - start, 1),
        "predictions": predictions,
    }
    with open(results_path, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=1)


if __name__ == "__main__":
    main(*sys.argv[1:4])
