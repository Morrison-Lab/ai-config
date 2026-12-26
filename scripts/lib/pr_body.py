"""Read the pull request body as it is now, not as the event recorded it.

The event payload freezes the body, so an opt-out added to the body after a
check failed is invisible to a re-run (ai-config#6841, #6767). validate.yml sets
PR_BODY_TOKEN to the job token; with it, current_body() asks the API. The same
module as Morrison-Lab/gha's check-common/prbody.py: carry a fix to both.
"""

import http.client
import json
import os
import urllib.request

TIMEOUT_SECONDS = 15


def _event_pr_number() -> int:
    """The pull request number in the event payload; 0 when there is none.

    A dispatched run names the pull request in its `pr_number` input (ai-config#6428).
    """
    try:
        with open(os.environ.get("GITHUB_EVENT_PATH", ""), encoding="utf-8") as handle:
            event = json.load(handle)
        if "pull_request" in event:
            return int(event["pull_request"]["number"])
        return int(event["inputs"]["pr_number"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def current_body(payload_body: str) -> str:
    """The pull request's current body, or payload_body when it cannot be read.

    Without PR_BODY_TOKEN, or in a run that names no pull request, there is no request
    and payload_body comes back. A failed request (such as a private
    repository, whose job token would need pull-requests: read) is reported in
    the log and falls back too.
    """
    token = os.environ.get("PR_BODY_TOKEN", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    number = _event_pr_number() if token and repo else 0
    if not number:
        return payload_body
    api = os.environ.get("GITHUB_API_URL") or "https://api.github.com"
    request = urllib.request.Request(
        f"{api}/repos/{repo}/pulls/{number}",
        headers={"Accept": "application/vnd.github+json"})
    # Unredirected, so a redirect to another host never carries the token.
    request.add_unredirected_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)["body"] or ""
    except (OSError, http.client.HTTPException, ValueError, KeyError,
            TypeError) as err:
        print(f"Could not read the current pull request body ({err}); "
              "using the one from the event, which a later edit does not change.")
        return payload_body
