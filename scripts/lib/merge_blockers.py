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

A label that holds the PR (`HOLD_LABELS`, such as `hold`) blocks as well, until
the label is gone: no push or reply clears it (ai-config#5582).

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

# Compared without case, and with `-` and `_` read as spaces. Whole names only,
# so gha's `hold-slide`, which holds a tag and not a merge, is not one.
# skills/push/SKILL.md, section 4, names the same labels.
HOLD_LABELS = {"hold", "on hold", "do not merge", "dont merge", "don't merge", "blocked", "wip"}

_NAME = r"[A-Za-z0-9_.-]+"
_URL_RE = re.compile(
    rf"https://github\.com/({_NAME})/({_NAME})/(?:pull|issues)/(\d+)")
_FULL_RE = re.compile(rf"(?<![\w/.-])({_NAME})/({_NAME})#(\d+)\b")
_BARE_RE = re.compile(r"(?<![\w/#&])#(\d+)\b")
_LINK_RE = re.compile(
    rf"\[([^\]\n]*)\]\((https://github\.com/{_NAME}/{_NAME}/(?:pull|issues)/\d+)\)")
_ANY_LINK_RE = re.compile(r"\[([^\]\n]*)\]\([^)\s]*\)")
_OTHER_URL_RE = re.compile(r"https?://\S+")
# A block quote, possibly nested, possibly inside a list item.
_LIST_MARKER = r"(?:[-*+]|\d{1,9}[.)])[ \t]+"
_ALERT_START_RE = re.compile(
    rf"^[ \t]*(?:{_LIST_MARKER})?(?:>[ \t]*)+\[!IMPORTANT\]", re.IGNORECASE)
_QUOTE_RE = re.compile(rf"^[ \t]*(?:{_LIST_MARKER})?>")
_QUOTE_PREFIX_RE = re.compile(rf"^[ \t]*(?:{_LIST_MARKER})?(?:>[ \t]?)+")
# A line that cannot be a lazy continuation of an alert's paragraph.
_BLOCK_START_RE = re.compile(rf"^[ \t]*(?:#|\||{_LIST_MARKER}|```|~~~|<)")
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_LIST_ITEM_RE = re.compile(rf"^ {{0,3}}{_LIST_MARKER}")
_PLACEHOLDER = "\x00REF{}\x00"
_PLACEHOLDER_RE = re.compile("\x00REF(\\d+)\x00")
# Merge-order wording, matched within one clause of an alert whose refs and
# URLs are placeholders, so a dot in a URL cannot end the clause early.
# An IMPORTANT alert that says something else (a breaking change, a
# reviewer note) names no prerequisite.
_MERGE_WORD = r"(?:merg|land)\w*"
_ORDER_RE = re.compile(
    rf"\b{_MERGE_WORD}\b.*?\b(?:first|after|before|until|once)\b"
    rf"|\b(?:first|after|until|once)\b.*?\b{_MERGE_WORD}\b"
    rf"|\b(?:requires?|needs?|wait(?:s|ing)?\s+(?:for|on|until))\b.*?\b{_MERGE_WORD}\b"
    r"|\bprerequisites?\b|\bdepends?\s+on\b|\bblocked\s+by\b|\bstacked\s+on\b",
    re.IGNORECASE)
_CLAUSE_SPLIT_RE = re.compile(r"(?<=[.;!?])\s+|[;!?]$")
# A ref this PR acts on, or one named for context, is no prerequisite.
_NOT_PREREQ_BEFORE_RE = re.compile(
    r"\b(?:supersed(?:es?|ed|ing)|replac(?:es?|ed|ing)|clos(?:es?|ed|ing)|"
    r"fix(?:es|ed|ing)?|resolv(?:es?|ed|ing)|see|cf|also|unlike)\b[\W_]*(?:the\s+)?$",
    re.IGNORECASE)
_BEFORE_RE = re.compile(r"\bbefore\b", re.IGNORECASE)
# A negation ahead of "before" flips it: in "do not merge before #5", #5 is
# a prerequisite, not a dependent.
_NEGATION_RE = re.compile(
    r"\b(?:not|never|cannot|(?:do|does|can|should|must|wo)n'?t)\b", re.IGNORECASE)
# Only a negation in the same sub-clause as "before" flips it, so in "do not
# close #3, but merge this before #7" the "not" governs "close", and #7 stays
# a dependent. A bare comma does not start a sub-clause ("do not, under any
# circumstances, merge before #5"): a missed prerequisite is the quiet error
# for this gate, so an unclear case reads the ref as a prerequisite.
# For the same reason a conjunction with a comma after it, before "before",
# is not a break: it opens an interrupter inside the negated sub-clause ("do
# not, however, merge before #5"; "do not, while CI runs, merge before #5").
_SUBCLAUSE_BREAK_RE = re.compile(
    r"\b(?:but|yet|however|while|whereas|although)\b", re.IGNORECASE)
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


def _strip_comments(body: str) -> str:
    """*body* with each HTML comment blanked, keeping its line breaks."""
    out: List[str] = []
    pos = 0
    while True:
        start = body.find("<!--", pos)
        if start < 0:
            out.append(body[pos:])
            return "".join(out)
        end = body.find("-->", start + 4)
        stop = len(body) if end < 0 else end + 3
        out.append(body[pos:start])
        out.append("\n" * body.count("\n", start, stop))
        pos = stop


def _indent(line: str) -> int:
    width = 0
    for ch in line:
        if ch == " ":
            width += 1
        elif ch == "\t":
            width += 4 - width % 4
        else:
            break
    return width


def _unfenced_lines(body: str) -> List[str]:
    """*body*'s lines, with code and HTML comments blanked.

    A fence closes only on a run of its own character at least as long as
    the opener, with nothing after it (CommonMark). An indented code block
    starts after a blank line, outside a list.
    """
    lines: List[str] = []
    fence: Optional[str] = None
    prev_blank = True
    in_code = False
    in_list = False
    for line in _strip_comments(body).splitlines():
        if fence is not None:
            run = line.strip()
            if (_indent(line) < 4 and run.startswith(fence)
                    and set(run) == {fence[0]}):
                fence = None
            lines.append("")
            continue
        m = _FENCE_OPEN_RE.match(line)
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = m.group(1)
            lines.append("")
            prev_blank = in_code = False
            continue
        blank = not line.strip()
        if not blank and _indent(line) < 4:
            in_list = bool(_LIST_ITEM_RE.match(line)) or (in_list and _indent(line) > 0)
        in_code = (not blank and _indent(line) >= 4 and not in_list
                   and (prev_blank or in_code))
        lines.append("" if in_code else line)
        prev_blank = blank
    return lines


def _alert_texts(body: str) -> List[str]:
    """The text of each `> [!IMPORTANT]` alert in *body*, outside code.

    A quoted line continues an alert, and so does a lazy continuation: a
    non-blank line that starts no other block.
    """
    alerts: List[str] = []
    current: Optional[List[str]] = None
    for line in _unfenced_lines(body):
        if _ALERT_START_RE.match(line):
            if current is not None:
                alerts.append(" ".join(current))
            current = [_ALERT_START_RE.sub("", line)]
        elif current is not None and _QUOTE_RE.match(line):
            current.append(_QUOTE_PREFIX_RE.sub("", line))
        elif current is not None and line.strip() and not _BLOCK_START_RE.match(line):
            current.append(line.strip())
        elif current is not None:
            alerts.append(" ".join(current))
            current = None
    if current is not None:
        alerts.append(" ".join(current))
    return [a.strip() for a in alerts]


def _with_placeholders(text: str, repo: str) -> Tuple[str, List[Ref]]:
    """*text* with each ref and URL replaced by a dot-free placeholder.

    A link to an issue or PR becomes its target's placeholder; any other
    link keeps its text; any other URL is dropped. The refs come back in
    placeholder order.
    """
    refs: List[Ref] = []

    def hold(ref: Ref) -> str:
        refs.append(ref)
        return _PLACEHOLDER.format(len(refs) - 1)

    def link(m: "re.Match[str]") -> str:
        return hold(refs_in(m.group(2), repo)[0])

    text = _LINK_RE.sub(link, text)
    text = _URL_RE.sub(lambda m: hold((f"{m.group(1)}/{m.group(2)}", int(m.group(3)))), text)
    text = _ANY_LINK_RE.sub(lambda m: m.group(1), text)
    text = _OTHER_URL_RE.sub(" ", text)
    text = _FULL_RE.sub(lambda m: hold((f"{m.group(1)}/{m.group(2)}", int(m.group(3)))), text)
    text = _BARE_RE.sub(lambda m: hold((repo, int(m.group(1)))), text)
    return text, refs


def _negated(lead: str) -> bool:
    """Whether the sub-clause ending at "before" holds a negation."""
    breaks = [m for m in _SUBCLAUSE_BREAK_RE.finditer(lead)
              if "," not in lead[m.end():]]
    start = breaks[-1].end() if breaks else 0
    return bool(_NEGATION_RE.search(lead[start:]))


def alert_prerequisites(alert: str, repo: str) -> List[Ref]:
    """The refs an alert's merge-order clauses name as prerequisites.

    Only a clause that states an order counts, so "See #9" beside "Merge this
    first" names nothing. Within it, a ref after "before" is a dependent
    ("merge this before #7") unless a negation precedes "before" ("do not
    merge before #5" names #5 as a prerequisite), and a ref the PR supersedes, closes or cites
    ("supersedes #5", "close #5", "see #9") is none.
    """
    text, refs = _with_placeholders(alert, repo)
    out: List[Ref] = []
    for clause in _CLAUSE_SPLIT_RE.split(text):
        if not clause or not _ORDER_RE.search(clause):
            continue
        before = _BEFORE_RE.search(clause)
        if before and _negated(clause[:before.start()]):
            before = None
        for m in _PLACEHOLDER_RE.finditer(clause):
            if before and m.start() > before.start():
                continue
            if _NOT_PREREQ_BEFORE_RE.search(clause[:m.start()]):
                continue
            out.append(refs[int(m.group(1))])
    seen: Set[Key] = set()
    return [r for r in out if not (_key(r) in seen or seen.add(_key(r)))]


def merge_first_alerts(body: str) -> List[str]:
    """The text of each `> [!IMPORTANT]` alert in *body* that states a merge order."""
    # The repo only labels bare refs, which order detection never reads.
    return [a for a in _alert_texts(body)
            if any(_ORDER_RE.search(c) for c in
                   _CLAUSE_SPLIT_RE.split(_with_placeholders(a, "o/r")[0]) if c)]


def closing_refs(body: str, repo: str) -> List[Ref]:
    """Each issue *body* closes with a closing keyword, outside code.

    A linked ref (`closes [#3](url)`) counts. Issues linked only through the
    sidebar's Development field are not read: they are reachable only
    through GraphQL (`closingIssuesReferences`).
    """
    text = _LINK_RE.sub(lambda m: m.group(2), "\n".join(_unfenced_lines(body)))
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
               for alert in _alert_texts(body) for ref in alert_prerequisites(alert, repo))
    for closed in closes:
        out.extend((ref, item, f"it blocks {closed[0]}#{closed[1]}, which this PR closes")
                   for ref, item in _blocked_by(get_json, closed))
    return out


def hold_messages(pull: Dict[str, Any]) -> List[str]:
    """One message per label of *pull* (a REST pull object) that holds its merge."""
    labels = pull.get("labels") or []
    if not isinstance(labels, list) or not all(
            isinstance(label, dict) and isinstance(label.get("name"), str) for label in labels):
        raise MergeBlockersError(f"the PR's labels are not a list of names: {labels!r:.200}")
    return [f"The label '{label['name']}' holds this PR; whoever asked for the hold clears it, "
            "and an agent takes the label off only on their word (ai-config#5582)"
            for label in labels
            if re.sub(r"[-_\s]+", " ", label["name"]).strip().lower() in HOLD_LABELS]


def find_open_blockers(repo: str, number: int, get_json: GetJson) -> List[str]:
    """One message per hold label, and per prerequisite of *repo*#*number* that has not landed."""
    number = int(number)
    pull = _read_object(get_json, f"repos/{repo}/pulls/{number}")
    body = pull.get("body") or ""
    if not isinstance(body, str):
        raise MergeBlockersError(f"the PR body is not text: {body!r:.200}")
    me = _key((repo, number))
    closes = [r for r in closing_refs(body, repo) if _key(r) != me]
    skip: Set[Key] = {me} | {_key(r) for r in closes}
    issues = hold_messages(pull)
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
