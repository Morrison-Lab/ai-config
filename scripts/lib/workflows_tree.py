"""Tell whether the base branch changed a workflow when the comparison is cut off.

GitHub's compare endpoint lists at most 300 files, so past that a changed
workflow may be missing from the list. The git tree id of `.github/workflows`
settles it: two commits with the same tree id hold the same workflow files.
"""

from typing import Any, Callable, Optional

GetJson = Callable[[str], Any]


def _tree_id(repo: str, ref: str, get_json: GetJson) -> Optional[str]:
    """The tree id of `.github/workflows` at *ref*, or None when it has none."""
    entries = get_json(f"repos/{repo}/contents/.github?ref={ref}")
    if not isinstance(entries, list):
        return None
    ids = [e.get("sha") for e in entries
           if isinstance(e, dict) and e.get("path") == ".github/workflows" and e.get("type") == "dir"]
    return ids[0] if len(ids) == 1 and isinstance(ids[0], str) and ids[0] else None


def workflows_unchanged(compare: Any, repo: str, base_ref: str, get_json: GetJson) -> bool:
    """True only when both ends of *compare* have the same `.github/workflows` tree.

    *base_ref* is the base branch's name, percent-encoded. False also covers a
    comparison with no merge base and a commit with no such folder. Read
    errors propagate.
    """
    merge_base = compare.get("merge_base_commit") if isinstance(compare, dict) else None
    sha = merge_base.get("sha") if isinstance(merge_base, dict) else None
    if not isinstance(sha, str) or not sha:
        return False
    before = _tree_id(repo, sha, get_json)
    return before is not None and before == _tree_id(repo, base_ref, get_json)
