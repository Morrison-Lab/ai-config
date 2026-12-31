"""Find open pull requests on an issue this one closes that nobody has told about it.

ai-config#7863: on 2026-12-30, Morrison-Lab/csci201#339 closed an issue and
merged while three open pull requests from another session worked on the same
issue. Nobody had looked for them, no comment told their owner, and one of
them came to conflict with the merge.

An open pull request in the same repository is reported when

- its title or body names an issue that this one closes with a closing keyword,
- neither pull request's title or body names the other, and
- no comment on it names this one.

A mention shows only that somebody connected the two. Whether the comment says
what has to change is for a reader to judge (adversarial-reviewer.md).

Only issues this pull request closes count. Several pull requests that are all
"part of" one tracking issue are ordinary, and closing the issue is what says
the work is finished.

`get_json` is as in merge_blockers.py, and a failed read raises its error.
"""

from typing import Any, Dict, List

from merge_blockers import GetJson, MergeBlockersError, Ref, closing_refs, refs_in


def _keys(refs: List[Ref]) -> set:
    return {(name.lower(), number) for name, number in refs}


def _text(pull: Dict[str, Any]) -> str:
    return f"{pull.get('title') or ''}\n{pull.get('body') or ''}"


def _read(get_json: GetJson, path: str, kind: type) -> Any:
    try:
        data = get_json(path)
    except MergeBlockersError:
        raise
    except Exception as exc:  # noqa: BLE001 - every failure is a failed read
        raise MergeBlockersError(f"could not read {path}: {exc}") from exc
    if not isinstance(data, kind):
        raise MergeBlockersError(f"the read of {path} is not a {kind.__name__}: {data!r:.200}")
    return data


def _message(repo: str, number: int, other: int, shared: List[Ref]) -> str:
    issues = ", ".join(f"{name}#{n}" for name, n in shared)
    return (f"Open PR {repo}#{other} (https://github.com/{repo}/pull/{other}) also works on "
            f"{issues}, which this PR closes, and neither names the other. Read it, settle any "
            f"conflicting decision, and comment on it naming #{number} and what it needs to "
            "change (ai-config#7863)")


def find_untold_prs(repo: str, number: int, get_json: GetJson) -> List[str]:
    """One message per open PR on an issue *repo*#*number* closes that was not told of it."""
    me = (repo.lower(), number)
    mine = _read(get_json, f"repos/{repo}/pulls/{number}", dict)
    closes = closing_refs(mine.get("body") or "", repo)
    if not closes:
        return []
    named = _keys(refs_in(_text(mine), repo))
    messages: List[str] = []
    # GitHub lists only open pull requests here by default.
    for pull in _read(get_json, f"repos/{repo}/pulls?per_page=100", list):
        if not isinstance(pull, dict) or not isinstance(pull.get("number"), int):
            raise MergeBlockersError(f"a listed pull request has no number: {pull!r:.200}")
        other = pull["number"]
        theirs = _keys(refs_in(_text(pull), repo))
        shared = [ref for ref in closes if (ref[0].lower(), ref[1]) in theirs]
        if other == number or not shared or me in theirs or (me[0], other) in named:
            continue
        comments = _read(get_json, f"repos/{repo}/issues/{other}/comments?per_page=100", list)
        if any(me in _keys(refs_in(c.get("body") or "", repo)) for c in comments):
            continue
        messages.append(_message(repo, number, other, shared))
    return messages
