"""Find the other open pull requests that work on an issue this one closes.

ai-config#7863: csci201#339 closed csci201#335 and merged while three other
open pull requests worked on the same issue. Nobody looked for them before the
merge, and nobody told their authors after it.

A pull request works on the issue when its title or its body, outside code and
comments, names it in any way: a part of a larger issue says "Refs #N" rather
than "Closes #N". A mention made for context also matches, which is why the
gate prints these as a note and does not block on them.
"""

from typing import Any, Dict, List

from merge_blockers import (GetJson, MergeBlockersError, _key, _read, _unfenced_lines,
                            closing_refs, refs_in)


def _open_pulls(repo: str, get_json: GetJson) -> Dict[int, Dict[str, Any]]:
    """The open pull requests of *repo*, by number."""
    path = f"repos/{repo}/pulls?state=open&per_page=100"
    pulls = _read(get_json, path)
    if not isinstance(pulls, list) or not all(
            isinstance(p, dict) and isinstance(p.get("number"), int) for p in pulls):
        raise MergeBlockersError(f"the read of {path} is not a list of pull requests")
    return {pull["number"]: pull for pull in pulls}


def unread_note(why: str) -> str:
    return ("NOTE: other open PRs on the issues this PR closes were not looked for: "
            f"{why} (ai-config#7863)")


def same_issue_notes(repo: str, number: int, get_json: GetJson) -> List[str]:
    """One note per other open pull request in *repo* that names an issue *number* closes.

    A failed read returns a note that says so, since an empty list means
    every open pull request was read.
    """
    try:
        return _notes(repo, number, get_json)
    except MergeBlockersError as exc:
        return [unread_note(str(exc))]


def _notes(repo: str, number: int, get_json: GetJson) -> List[str]:
    pulls = _open_pulls(repo, get_json)
    if number not in pulls:
        raise MergeBlockersError(f"{repo}#{number} is not among the open pull requests")
    closes = closing_refs(pulls.pop(number).get("body") or "", repo)
    notes: List[str] = []
    for other, pull in sorted(pulls.items()):
        text = "\n".join([pull.get("title") or "", *_unfenced_lines(pull.get("body") or "")])
        named = {_key(ref) for ref in refs_in(text, repo)}
        shared = sorted({f"{ref[0]}#{ref[1]}" for ref in closes if _key(ref) in named})
        if shared:
            notes.append(
                f"NOTE: {repo}#{other} (https://github.com/{repo}/pull/{other}) is open and "
                f"names {', '.join(shared)}, which this PR closes. Read it before merging, and "
                "comment on it after the merge if its work is affected (ai-config#7863)")
    return notes
