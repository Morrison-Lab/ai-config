#!/usr/bin/env python3
"""Write labelled public ai-config issues to issues.jsonl for the cluster pilot.

Uses the unauthenticated GitHub REST API, so only public data leaves GitHub.
"""

import json
import sys
import urllib.error
import urllib.parse
import urllib.request

REPO = "Morrison-Lab/ai-config"
PRIORITIES = ("P1", "P2", "P3")
PER_PRIORITY = 20
BODY_CHARS = 1500


def search(priority):
    query = f"repo:{REPO} is:issue label:{priority}"
    url = "https://api.github.com/search/issues?" + urllib.parse.urlencode(
        {"q": query, "sort": "created", "order": "desc", "per_page": PER_PRIORITY}
    )
    request = urllib.request.Request(url, headers={"User-Agent": "cluster-llm-pilot"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)["items"]
    except urllib.error.HTTPError as error:
        # A 403 or 429 here is usually the unauthenticated rate limit.
        sys.exit(f"GitHub search for {priority} failed: HTTP {error.code} {error.reason}")
    except urllib.error.URLError as error:
        sys.exit(f"GitHub search for {priority} failed: {error.reason}")


def main(path):
    rows = []
    for priority in PRIORITIES:
        items = search(priority)
        if not items:
            sys.exit(f"no {priority} issues found")
        rows += [
            {
                "number": item["number"],
                "title": item["title"],
                "body": (item["body"] or "")[:BODY_CHARS],
                "label": priority,
            }
            for item in items
        ]
    with open(path, "w", encoding="utf-8") as handle:
        handle.writelines(json.dumps(row) + "\n" for row in rows)
    print(f"wrote {len(rows)} issues to {path}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "issues.jsonl")
