"""Find the open prerequisites a pull request must not merge ahead of.

ai-config#6398: cross-repository merge order was tracked only in chat.
On 2026-12-02, Morrison-Lab/pds#565 had to merge before Morrison-Lab/lds#3538,
and Morrison-Lab/lds#3588 had to wait for Morrison-Lab/lds#3590, while
check-pr-fully-clean.py read neither dependency, so a PR could pass the
gate with its prerequisite still open.

Three sources name a prerequisite, read in this order:

1. the PR's own "blocked by" relationships
   (`github-relationships.md`), from
   `repos/{repo}/issues/{n}/dependencies/blocked_by`;
2. a `> [!IMPORTANT]` alert in the PR body that states a merge order
   ("merge #12 first", "lands after owner/repo#3"), the convention a stacked
   PR carries (`surface-merge-order.md`, lds CLAUDE.md "Stack a PR");
3. the "blocked by" relationships of each issue the body closes with a
   closing keyword, skipping blockers this PR closes too.

A prerequisite blocks while it is open, and also when it is a pull request
closed without merging, since its change then never landed.
A closed issue clears.

The reads go through *get_json*, a callable taking a REST path such as
`repos/o/r/issues/1` and returning parsed JSON, so the checker can pass `gh`
and build-pr-payload.py its token reader.
A read that fails raises MergeBlockersError rather than returning nothing:
a gate that cannot read its input has not checked it (fail-fast.md).
"""

import re
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

Ref = Tuple[str, int]
Key = Tuple[str, int]
GetJson = Callable[[str], Any]

_NAME = r"[A-Za-z0-9_.-]+"
_URL_RE = re.compile(
    rf"https://github\.com/({_NAME})/({_NAME})/(?:pull|issues)/(\d+)")
_FULL_RE = re.compile(rf"(?<![\w/.-])({_NAME})/({_NAME})#(\d+)\b")
_BARE_RE = re.compile(r"(?<![\w/#&])#(\d+)\b")
_LINK_RE = re.compile(
    rf"\[([^\]\n]*)\]\(https://github\.com/{_NAME}/{_NAME}/(?:pull|issues)/\d+\)")
_ALERT_START_RE = re.compile(r"^\s*>\s*\[!IMPORTANT\]", re.IGNORECASE)
_QUOTE_RE = re.compile(r"^\s*>")
_QUOTE_PREFIX_RE = re.compile(r"^\s*>\s?")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
# Merge-order wording: an IMPORTANT alert that says something else (a
# breaking change, a reviewer note) names no prerequisite.
_ORDER_RE = re.compile(
    r"\b(?:merge|land)(?:s|d|ed|ing)?\b[^.\n]*?\b(?:first|after|before|until)\b"
    r"|\b(?:first|after|until)\b[^.\n]*?\b(?:merges?|merged|lands?|landed)\b"
    r"|\bdepends? on\b|\bblocked by\b|\bstacked on\b",
    re.IGNORECASE)
_CLOSING_RE = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?\s+"
    rf"((?:https://github\.com/{_NAME}/{_NAME}/(?:pull|issues)/\d+)"
    rf"|(?:{_NAME}/{_NAME}#\d+)|(?:#\d+))",
    re.IGNORECASE)


class MergeBlockersError(Exception):
    """A read the merge-order check needs failed or returned a bad shape."""


def _key(ref: Ref) -> Key:
    return (ref[0].lower(), ref[1])


def _inside(pos: int, spans: List[Tuple[int, int]]) -> bool:
    return any(start <= pos < end for start, end in spans)


def refs_in(text: str, repo: str) -> List[Ref]:
    """Every issue or PR reference in *text*, in order, without repeats.

    A bare `#N` names *repo*. A markdown link `[#N](url)` yields one ref.
    """
    found: List[Tuple[int, Ref]] = []
    # The text of a link to an issue or PR names that link's target.
    spans: List[Tuple[int, int]] = [m.span(1) for m in _LINK_RE.finditer(text)]
    for m in _URL_RE.finditer(text):
        found.append((m.start(), (f"{m.group(1)}/{m.group(2)}", int(m.group(3)))))
        spans.append(m.span())
    for m in _FULL_RE.finditer(text):
        if not _inside(m.start(), spans):
            found.append((m.start(), (f"{m.group(1)}/{m.group(2)}", int(m.group(3)))))
            spans.append(m.span())
    found.extend((m.start(), (repo, int(m.group(1))))
                 for m in _BARE_RE.finditer(text) if not _inside(m.start(), spans))
    out: List[Ref] = []
    seen: Set[Key] = set()
    for _, ref in sorted(found, key=lambda pair: pair[0]):
        if _key(ref) not in seen:
            seen.add(_key(ref))
            out.append(ref)
    return out


def _unfenced_lines(body: str) -> List[str]:
    """*body*'s lines, with every line inside a code fence blanked."""
    lines: List[str] = []
    fence: Optional[str] = None
    for line in body.splitlines():
        m = _FENCE_RE.match(line)
        if m and fence is None:
            fence = m.group(1)
        elif m and m.group(1) == fence:
            fence = None
        lines.append("" if (m or fence) else line)
    return lines


def _alert_texts(body: str) -> List[str]:
    """The text of each `> [!IMPORTANT]` alert in *body*, outside fences."""
    alerts: List[str] = []
    current: Optional[List[str]] = None
    for line in _unfenced_lines(body):
        if _ALERT_START_RE.match(line):
            if current is not None:
                alerts.append(" ".join(current))
            current = []
        elif current is not None and _QUOTE_RE.match(line):
            current.append(_QUOTE_PREFIX_RE.sub("", line))
        elif current is not None:
            alerts.append(" ".join(current))
            current = None
    if current is not None:
        alerts.append(" ".join(current))
    return [a.strip() for a in alerts]


def merge_first_alerts(body: str) -> List[str]:
    """The text of each `> [!IMPORTANT]` alert in *body* that states a merge order."""
    return [a for a in _alert_texts(body) if _ORDER_RE.search(a)]


def closing_refs(body: str, repo: str) -> List[Ref]:
    """Each issue *body* closes with a closing keyword, outside code fences."""
    text = "\n".join(_unfenced_lines(body))
    refs: List[Ref] = []
    for m in _CLOSING_RE.finditer(text):
        refs.extend(refs_in(m.group(1), repo))
    return refs


def blocking_reason(item: Any) -> Optional[str]:
    """Why *item* (a REST issue object) still blocks, or None when it clears."""
    if not isinstance(item, dict) or not isinstance(item.get("state"), str):
        raise MergeBlockersError(f"an issue read has no state: {item!r:.200}")
    if item["state"] == "open":
        return "is open"
    pull = item.get("pull_request")
    if isinstance(pull, dict) and not pull.get("merged_at"):
        return "was closed without merging, so its change never landed"
    return None


def _read(get_json: GetJson, path: str) -> Any:
    try:
        return get_json(path)
    except MergeBlockersError:
        raise
    except Exception as exc:  # noqa: BLE001 - every failure is a failed read
        raise MergeBlockersError(f"could not read {path}: {exc}") from exc


def _read_object(get_json: GetJson, path: str) -> Dict[str, Any]:
    data = _read(get_json, path)
    if not isinstance(data, dict):
        raise MergeBlockersError(f"the read of {path} is not an object: {data!r:.200}")
    return data


def _blocked_by(get_json: GetJson, ref: Ref) -> List[Tuple[Ref, Dict[str, Any]]]:
    """Each issue or PR that *ref* is blocked by, with its REST object."""
    path = f"repos/{ref[0]}/issues/{ref[1]}/dependencies/blocked_by?per_page=100"
    data = _read(get_json, path)
    if not isinstance(data, list):
        raise MergeBlockersError(f"the read of {path} is not a list: {data!r:.200}")
    pairs = []
    for item in data:
        m = _URL_RE.search(item.get("html_url") or "") if isinstance(item, dict) else None
        if m is None:
            raise MergeBlockersError(f"a blocked-by entry has no html_url: {item!r:.200}")
        pairs.append(((f"{m.group(1)}/{m.group(2)}", int(m.group(3))), item))
    return pairs


def _message(ref: Ref, item: Dict[str, Any], reason: str, source: str) -> str:
    url = item.get("html_url") or f"https://github.com/{ref[0]}/issues/{ref[1]}"
    kind = "PR" if isinstance(item.get("pull_request"), dict) else "issue"
    return (f"Prerequisite {kind} {ref[0]}#{ref[1]} ({url}) {reason} ({source}); "
            "merge it first, or remove the stale relationship or alert (ai-config#6398)")


def _candidates(repo: str, number: int, body: str, closes: List[Ref],
                get_json: GetJson) -> List[Tuple[Ref, Optional[Dict[str, Any]], str]]:
    """Every named prerequisite with its source; an alert ref's object is read later."""
    out: List[Tuple[Ref, Optional[Dict[str, Any]], str]] = [
        (ref, item, "this PR is blocked by it in GitHub's relationships field")
        for ref, item in _blocked_by(get_json, (repo, number))]
    out.extend((ref, None, "named in the PR body's merge-order [!IMPORTANT] alert")
               for alert in merge_first_alerts(body) for ref in refs_in(alert, repo))
    for closed in closes:
        out.extend((ref, item, f"it blocks {closed[0]}#{closed[1]}, which this PR closes")
                   for ref, item in _blocked_by(get_json, closed))
    return out


def find_open_blockers(repo: str, number: int, get_json: GetJson) -> List[str]:
    """One message per prerequisite of *repo*#*number* that has not landed."""
    number = int(number)
    body = _read_object(get_json, f"repos/{repo}/pulls/{number}").get("body") or ""
    if not isinstance(body, str):
        raise MergeBlockersError(f"the PR body is not text: {body!r:.200}")
    me = _key((repo, number))
    closes = [r for r in closing_refs(body, repo) if _key(r) != me]
    skip: Set[Key] = {me} | {_key(r) for r in closes}
    issues: List[str] = []
    for ref, item, source in _candidates(repo, number, body, closes, get_json):
        if _key(ref) in skip:
            continue
        skip.add(_key(ref))
        if item is None:
            item = _read_object(get_json, f"repos/{ref[0]}/issues/{ref[1]}")
        reason = blocking_reason(item)
        if reason:
            issues.append(_message(ref, item, reason, source))
    return issues
