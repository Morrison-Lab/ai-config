"""Find cross-reference ids that a pull request and its base branch break together.

gha#3230: rme#2173 renamed `exm-exp-survfn` while rme#2169 added a citation of
the old id. The edits were in different files, so git reported no conflict and
both pull requests were green, but the site build failed once both had merged.

`base_clashes` compares two diffs that start at the same merge base:
what the base branch gained since then, and what the pull request changes.
Each diff is a list of GitHub file entries (`filename`, `changes` and `patch`).
A diff removes an id when it deletes its definition and adds no other one,
so a moved div, or an old id kept in `aliases="..."`, counts as neither.

Only Quarto and R Markdown sources are read. A `.md` file is often
documentation, where `{#def-x}` is an example rather than a definition.
Only ids with one of Quarto's own prefixes, listed in `_ID`, are read.
"""

import re
from typing import Any, List, NamedTuple, Set

SOURCE_SUFFIXES = (".qmd", ".rmd")

_ID = r"(?:fig|tbl|lst|eq|sec|thm|lem|cor|prp|cnj|def|exm|exr|sol|rem|alg)-[\w:.-]*\w"
_ATTRIBUTE_ID_RE = re.compile(r"\{[^{}]*?#(" + _ID + ")")
_ALIASES_RE = re.compile(r"\{[^{}]*?\baliases=[\"']([^\"']*)[\"']")
_CHUNK_LABEL_RE = re.compile(r"^\s*(?:#\||%%\||//\|)\s*(?:lst-)?label:\s*[\"']?(" + _ID + ")")
_CITATION_RE = re.compile(r"(?:(?<![\w@.\\/])@|\]\([\w./-]*#)(" + _ID + ")")
_CODE_SPAN_RE = re.compile(r"`[^`]*`")


class IdChanges(NamedTuple):
    """The ids one diff adds, removes, and newly cites, and the sources it could not read."""

    added: Set[str]
    removed: Set[str]
    cited: Set[str]
    unread: List[str]


def is_source(name: Any) -> bool:
    """True for a file whose cross-references are read."""
    return isinstance(name, str) and name.lower().endswith(SOURCE_SUFFIXES)


def _defined(text: str) -> Set[str]:
    """The ids one source line defines."""
    label = _CHUNK_LABEL_RE.match(text)
    ids = {label.group(1)} if label else set()
    ids.update(_ATTRIBUTE_ID_RE.findall(text))
    for names in _ALIASES_RE.findall(text):
        ids.update(names.replace(",", " ").split())
    return ids


def id_changes(entries: List[dict]) -> IdChanges:
    """What the diff in *entries* does to cross-reference ids."""
    before: Set[str] = set()
    after: Set[str] = set()
    cited: Set[str] = set()
    unread: List[str] = []
    for entry in entries:
        name = entry.get("filename")
        if not is_source(name):
            continue
        patch = entry.get("patch")
        if not patch:
            # GitHub gives no patch when no line changed, as in a pure rename,
            # or when the diff is very large. Only `changes: 0` tells them apart.
            if entry.get("changes") != 0:
                unread.append(name)
            continue
        for line in patch.splitlines():
            text = _CODE_SPAN_RE.sub("", line[1:])
            if line.startswith("-"):
                before |= _defined(text)
            elif line.startswith("+"):
                after |= _defined(text)
                cited.update(_CITATION_RE.findall(text))
    return IdChanges(after - before, before - after, cited, unread)


def base_clashes(theirs: IdChanges, mine: IdChanges, base: str) -> List[str]:
    """One sentence for each kind of clash between the base's changes and the pull request's."""
    kinds = (
        ((theirs.removed & mine.cited) - mine.added,
         f"{base} removed or renamed {{}}, which this pull request cites"),
        ((mine.removed & theirs.cited) - theirs.added,
         f"this pull request removes or renames {{}}, which {base} now cites"),
        (mine.added & theirs.added,
         f"this pull request and {base} both define {{}}"),
    )
    return [words.format(", ".join(f"`{i}`" for i in sorted(ids))) for ids, words in kinds if ids]
