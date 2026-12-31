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

from crossref_drift import is_source

GetJson = Callable[[str], Any]

# Every session on the account shares one hourly budget of 5,000 requests.
MAX_BLOB_READS = 200


def _source_blobs(repo: str, ref: str, get_json: GetJson) -> Dict[str, str]:
    """Each source page at *ref*, with its blob id."""
    data = get_json(f"repos/{repo}/git/trees/{ref}?recursive=1")
    tree = data.get("tree") if isinstance(data, dict) else None
    if not isinstance(tree, list) or data.get("truncated") is not False:
        raise ValueError(f"the file list of {ref} is missing or cut off")
    return {e["path"]: e["sha"] for e in tree if e.get("type") == "blob" and is_source(e.get("path"))}


def _drop_pure_renames(before: Dict[str, str], after: Dict[str, str]) -> None:
    """Forget each page that only moved, as GitHub gives no patch for one."""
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
    if not isinstance(data, dict) or data.get("encoding") != "base64":
        raise ValueError(f"blob {blob} has no base64 content")
    return base64.b64decode(data["content"]).decode("utf-8", errors="replace").splitlines()


def _patch(before: List[str], after: List[str]) -> str:
    """A patch with the whole page as context, so each code block shows its opening line."""
    diff = difflib.unified_diff(before, after, lineterm="", n=len(before) + len(after))
    return "\n".join(list(diff)[2:])  # the first two lines name the files


def unlisted_sources(compare: Any, repo: str, base_ref: str, get_json: GetJson) -> List[dict]:
    """An entry for each source page that changed and that *compare* does not list.

    *base_ref* is the base branch's name, percent-encoded. Raises ValueError
    when the pages cannot all be read. Errors of *get_json* propagate.
    """
    merge_base = compare.get("merge_base_commit") if isinstance(compare, dict) else None
    sha = merge_base.get("sha") if isinstance(merge_base, dict) else None
    if not isinstance(sha, str) or not sha:
        raise ValueError("the comparison names no merge base")
    entries = [f for f in compare.get("files") or [] if isinstance(f, dict)]
    listed = {f.get("filename") for f in entries}
    # A copied file's source is still there, and may have changed on its own.
    listed |= {f.get("previous_filename") for f in entries if f.get("status") == "renamed"}
    before = _source_blobs(repo, sha, get_json)
    after = _source_blobs(repo, base_ref, get_json)
    _drop_pure_renames(before, after)
    changed = sorted(p for p in (before.keys() | after.keys()) - listed
                     if before.get(p) != after.get(p))
    reads = sum((p in before) + (p in after) for p in changed)
    if reads > MAX_BLOB_READS:
        raise ValueError(f"{len(changed)} more pages changed, too many to read")
    return [{"filename": p, "changes": None,
             "patch": _patch(_lines(repo, before.get(p, ""), get_json),
                             _lines(repo, after.get(p, ""), get_json))}
            for p in changed]
