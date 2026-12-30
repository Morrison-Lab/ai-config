"""Find cross-reference ids that a pull request and its base branch break together.

gha#3230: rme#2173 renamed `exm-exp-survfn` while rme#2169 added a citation of
the old id. The edits were in different files, so git reported no conflict and
both pull requests were green, but the site build failed once both had merged.

`base_clashes` compares two diffs that start at the same merge base:
what the base branch gained since then, and what the pull request changes.
Each diff is a list of GitHub file entries (`filename`, `changes` and `patch`).
A diff removes an id when it deletes its definition and adds no other one,
so a moved div, or an old id kept in `aliases="..."`, counts as neither.
When each side adds one id or moves it, and to different files, the merge holds it twice.

An id in a code span or a code block is an example, not a definition or a citation.
A diff shows only part of a file, so a block counts as code only when its opening
line, with the language, is in the hunk: a bare fence there may be a closing one.
In a chunk that runs, only a `label:` option defines an id.

Only Quarto and R Markdown sources are read. A `.md` file is often
documentation, where `{#def-x}` is an example rather than a definition.
Only ids with one of Quarto's own prefixes, listed in `_ID`, are read.
"""

import re
from typing import Any, Dict, Iterator, List, NamedTuple, Set, Tuple

from fences import strip_code_spans

SOURCE_SUFFIXES = (".qmd", ".rmd")

_ID = r"(?:fig|tbl|lst|eq|sec|thm|lem|cor|prp|cnj|def|exm|exr|sol|rem|alg)-[\w:.-]*\w"
_ATTRIBUTE_ID_RE = re.compile(r"\{[^{}]*?#(" + _ID + ")")
_ALIASES_RE = re.compile(r"\{[^{}]*?\baliases=[\"']([^\"']*)[\"']")
_CHUNK_LABEL_RE = re.compile(r"^\s*(?:#\||%%\||//\|)\s*(?:lst-)?label:\s*[\"']?(" + _ID + ")")
_CITATION_RE = re.compile(r"(?:(?<![\w@.\\/])@|\]\([\w./-]*#)(" + _ID + ")")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*(.*?)\s*$")


class IdChanges(NamedTuple):
    """The ids one diff adds, removes, and newly cites, and the sources it could not read."""

    added: Set[str]
    removed: Set[str]
    cited: Set[str]
    unread: List[str]
    landed: Dict[str, Set[str]]  # each added or moved id -> the files it is new to


def is_source(name: Any) -> bool:
    """True for a file whose cross-references are read."""
    return isinstance(name, str) and name.lower().endswith(SOURCE_SUFFIXES)


def _label(text: str) -> Set[str]:
    """The id a chunk option line defines."""
    label = _CHUNK_LABEL_RE.match(text)
    return {label.group(1)} if label else set()


def _defined(text: str) -> Set[str]:
    """The ids one line of prose defines."""
    ids = _label(text) | set(_ATTRIBUTE_ID_RE.findall(text))
    for names in _ALIASES_RE.findall(text):
        ids.update(names.replace(",", " ").split())
    return ids


def _changed_lines(patch: str, sign: str) -> Iterator[Tuple[str, bool]]:
    """The lines *patch* adds (`+`) or deletes (`-`), each with whether it is inside a code block.

    Reads one side of the diff: the context and the lines with *sign*. So a
    deleted opening fence does not count when the added lines are read.
    """
    fence = ""
    for line in patch.splitlines():
        if line.startswith("@@"):
            fence = ""
            continue
        if line[:1] not in (sign, " "):
            continue
        text = line[1:]
        marker = _FENCE_RE.match(text)
        in_code = bool(fence)
        if marker and fence:
            closes = marker.group(1).startswith(fence) and not marker.group(2)
            fence = "" if closes else fence
        elif marker and marker.group(2) and "`" not in marker.group(2):
            fence = marker.group(1)
        if line[0] == sign:
            yield text, in_code


def id_changes(entries: List[dict]) -> IdChanges:
    """What the diff in *entries* does to cross-reference ids."""
    before: Dict[str, Set[str]] = {}
    after: Dict[str, Set[str]] = {}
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
        for sign, files in (("-", before), ("+", after)):
            for text, in_code in _changed_lines(patch, sign):
                prose = strip_code_spans(text)
                for found in _label(text) if in_code else _defined(prose):
                    files.setdefault(found, set()).add(name)
                if sign == "+" and not in_code:
                    cited.update(_CITATION_RE.findall(prose))
    landed = {i: files - before.get(i, set()) for i, files in after.items()}
    landed = {i: files for i, files in landed.items() if files}
    return IdChanges(after.keys() - before.keys(), before.keys() - after.keys(), cited, unread, landed)


def base_clashes(theirs: IdChanges, mine: IdChanges, base: str) -> List[str]:
    """One sentence for each kind of clash between the base's changes and the pull request's."""
    # Two moves of one div to the same file are the same edit, so they define it once.
    twice = {i for i in mine.landed.keys() & theirs.landed.keys()
             if i in mine.added & theirs.added or mine.landed[i] != theirs.landed[i]}
    kinds = (
        ((theirs.removed & mine.cited) - mine.added,
         f"{base} removed or renamed {{}}, which this pull request cites"),
        ((mine.removed & theirs.cited) - theirs.added,
         f"this pull request removes or renames {{}}, which {base} now cites"),
        (twice, f"this pull request and {base} both define {{}}"),
    )
    return [words.format(", ".join(f"`{i}`" for i in sorted(ids))) for ids, words in kinds if ids]
