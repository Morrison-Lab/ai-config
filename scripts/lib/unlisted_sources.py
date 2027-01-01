"""List the changed source pages that a cut-off comparison leaves out.

GitHub's compare endpoint lists at most 300 files, so past that a page whose
cross-reference id the base branch renamed may be missing (ai-config#7917).
The git trees of the two commits name every file with its blob id, so the pages
that differ are known in two reads. Only those the comparison did not list are
then read, one blob at a time.

Each result has the shape of a file entry of the comparison, so
`crossref_drift.id_changes` reads both alike.
"""

import base64
import difflib
from typing import Any, Callable, Dict, List

from crossref_drift import IdChanges, is_source

GetJson = Callable[[str], Any]

# Every session on the account shares one hourly budget of 5,000 requests.
MAX_BLOB_READS = 200


def _blobs(repo: str, ref: str, get_json: GetJson) -> Dict[str, str]:
    """Each file at *ref*, with its blob id."""
    data = get_json(f"repos/{repo}/git/trees/{ref}?recursive=1")
    tree = data.get("tree") if isinstance(data, dict) else None
    if not isinstance(tree, list) or data.get("truncated") is not False:
        raise ValueError(f"the file list of {ref} is missing or cut off")
    blobs = [e for e in tree if isinstance(e, dict) and e.get("type") == "blob"]
    if not all(e.get("path") and e.get("sha") for e in blobs):
        raise ValueError(f"the file list of {ref} has an entry with no path or blob id")
    return {e["path"]: e["sha"] for e in blobs}


def _drop_pure_renames(before: Dict[str, str], after: Dict[str, str]) -> None:
    """Forget each file that only moved, as GitHub gives no patch for one."""
    gone = {before[p]: p for p in before.keys() - after.keys()}
    for path in sorted(after.keys() - before.keys()):
        old = gone.pop(after[path], None)
        if old is not None:
            del before[old], after[path]


def _lines(repo: str, blob: str, get_json: GetJson) -> List[str]:
    """The lines of a blob, or none for a page that this side does not have."""
    if not blob:
        return []
    data = get_json(f"repos/{repo}/git/blobs/{blob}")
    if (not isinstance(data, dict) or data.get("encoding") != "base64"
            or not isinstance(data.get("content"), str)):
        raise ValueError(f"blob {blob} has no base64 content")
    return base64.b64decode(data["content"]).decode("utf-8", errors="replace").splitlines()


def _patch(before: List[str], after: List[str]) -> str:
    """The page's patch, with the three lines of context that GitHub gives."""
    diff = difflib.unified_diff(before, after, lineterm="", n=3)
    return "\n".join(list(diff)[2:])  # the first two lines name the files


def _ambiguous_ids(mine: IdChanges, gone: List[str], new: List[str], moved: bool) -> List[str]:
    """The pull request's ids that a renamed and edited page could hide a clash on.

    An added page may be a deleted file, renamed and edited. GitHub then shows
    one short patch, and otherwise two whole pages, by its own measure of
    likeness. The two can differ on which ids moved and on what is a code example.

    *gone* and *new* hold the text of the deleted files and added pages, and
    *moved* says whether any file was deleted. A cited id can clash only when a
    deleted file named it, and a defined or removed id only when an added page
    names it. Plain text decides both, so neither reading can hide one.
    """
    cited = {i for i in mine.cited if any(i in text for text in gone)}
    defined = {i for i in mine.landed.keys() | mine.removed
               if moved and any(i in text for text in new)}
    return sorted(cited | defined)


def unlisted_sources(compare: Any, repo: str, base_ref: str, mine: IdChanges,
                     get_json: GetJson) -> List[dict]:
    """An entry for each source page that changed and that *compare* does not list.

    *base_ref* is the base branch's name, percent-encoded, and *mine* is what the
    pull request does to ids. Raises ValueError when the pages cannot all be
    read, or when a page that bears on *mine* has two readings
    (`_ambiguous_ids`). Errors of *get_json* propagate.
    """
    merge_base = compare.get("merge_base_commit") if isinstance(compare, dict) else None
    sha = merge_base.get("sha") if isinstance(merge_base, dict) else None
    if not isinstance(sha, str) or not sha:
        raise ValueError("the comparison names no merge base")
    entries = [f for f in compare.get("files") or [] if isinstance(f, dict)]
    listed = {f.get("filename") for f in entries}
    # A copied file's source is still there, and may have changed on its own.
    listed |= {f.get("previous_filename") for f in entries if f.get("status") == "renamed"}
    before = _blobs(repo, sha, get_json)
    after = _blobs(repo, base_ref, get_json)
    _drop_pure_renames(before, after)
    changed = sorted(p for p in (before.keys() | after.keys()) - listed
                     if is_source(p) and before.get(p) != after.get(p))
    deleted = sorted(before.keys() - after.keys() - listed)
    added = any(p not in before for p in changed)
    # A deleted file of any kind may be what an added page was renamed from.
    others = [p for p in deleted if not is_source(p)] if added and mine.cited else []
    reads = sum((p in before) + (p in after) for p in changed) + len(others)
    if reads > MAX_BLOB_READS:
        raise ValueError(f"{len(changed) + len(others)} more files changed, too many to read")
    found = [{"filename": p, "patch": _patch(_lines(repo, before.get(p, ""), get_json),
                                             _lines(repo, after.get(p, ""), get_json))}
             for p in changed]
    found = [e for e in found if e["patch"]]  # no patch: only the line endings changed
    unclear = _ambiguous_ids(
        mine,
        gone=([e["patch"] for e in found if e["filename"] in deleted] if added else [])
        + ["\n".join(_lines(repo, before[p], get_json)) for p in others],
        new=[e["patch"] for e in found if e["filename"] not in before],
        moved=bool(deleted))
    if unclear:
        raise ValueError(f"{base_ref} may have renamed a page that names {', '.join(unclear)}")
    return found
