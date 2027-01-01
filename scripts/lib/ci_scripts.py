"""Which of a PR's changed files decide what its own CI checks (ai-config#5981).

`mwr` merges a PR on green CI with no review, so a PR must not be able to turn
that CI green by itself. `check-pr-fully-clean.py --mwr` blocks a change under
`.github/`, and uses this module for the files that the workflows run from
elsewhere, such as `scripts/validate-skills.py`.

A changed file is CI's own when a workflow on the base branch:

- names a script or a JSON file in the file's folder or in a folder above it,
  since scripts load their neighbors and read data files beside them;
- uses the file's folder, or one above it, as a local action (`uses: ./name`);
- names the file itself, by path or by its bare name;
- calls `make`, `npm` or `pytest`, and the file is one that tool reads.

`INDIRECT` adds the folders a repository's CI reaches only through another
script.

Prose files count only inside such a folder.

Not seen: a script that a named script runs from an unrelated folder that
`INDIRECT` does not list, a path
built from a variable in the middle, and the tests of a tool that finds them by
itself, such as `devtools::test()`.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import re
import tarfile
import time
from typing import Dict, Iterable, List, Set

PATH_WORD = re.compile(r"[\w.${}*/-]+")
SCRIPT_ENDINGS = (".py", ".sh", ".bash", ".ps1", ".r", ".js", ".cjs", ".mjs", ".ts", ".rb", ".pl", ".jl", ".lua",
                  ".json")
LOCAL_ACTION = re.compile(r"\buses:\s*[\"']?\./([\w./-]+)")
# ai-config: `validate.yml` runs `scripts/test_hooks.py`, which runs `hooks/test-*.py`.
INDIRECT = {"morrison-lab/ai-config": {"hooks/"}}
PROSE = (".md", ".qmd", ".rmd", ".txt", ".html")
# What each tool reads without being told.
TOOL_FILES = {
    r"\bmake\b": {"makefile", "gnumakefile"},
    r"\b(?:npm|npx|yarn|pnpm)\b": {"package.json"},
    r"\bpytest\b": {"conftest.py", "pytest.ini", "pyproject.toml", "tox.ini", "setup.cfg"},
}


def workflow_entries(tree: dict) -> List[dict]:
    """The workflow files in a recursive git tree, or ValueError when it is cut short."""
    if tree.get("truncated") or not isinstance(tree.get("tree"), list):
        raise ValueError("the repository's file list is incomplete")
    return [e for e in tree["tree"] if e.get("type") == "blob"
            and re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", e.get("path", ""))]


class _Timed:
    """A gzip stream that stops with TimeoutError once DEADLINE has passed, so
    an archive that unpacks to a huge size cannot hold up its reader."""

    def __init__(self, raw: bytes, deadline: float):
        self.stream = gzip.GzipFile(fileobj=io.BytesIO(raw))
        self.deadline = deadline

    def read(self, size: int) -> bytes:
        if time.monotonic() > self.deadline:
            raise TimeoutError("unpacking the repository archive took too long")
        return self.stream.read(size)


def archive_blobs(raw: bytes, entries: List[dict], deadline: float) -> Dict[str, bytes]:
    """Path to content for the ENTRIES found unchanged in RAW, a `tarball` download.

    Git attributes can leave a file out of an archive or rewrite it, so a file
    counts only when its content hashes to the blob sha in the git tree. The
    caller reads the others by themselves. DEADLINE is a `time.monotonic()` value.
    """
    shas = {e["path"]: e["sha"] for e in entries}
    found = {}
    with tarfile.open(fileobj=_Timed(raw, deadline), mode="r|", bufsize=1 << 16) as archive:
        for member in archive:
            path = member.name.partition("/")[2]  # drop the `owner-repo-sha` folder
            if path not in shas or not member.isfile():
                continue
            content = archive.extractfile(member).read()
            blob = b"blob %d\0" % len(content) + content
            if hashlib.sha1(blob).hexdigest() == shas[path]:
                found[path] = content
    return found


def _live(text: str) -> str:
    """A workflow without its comment lines, which run nothing."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def _folder(parts: List[str]) -> str:
    """The folder PARTS name from the repository's root, or "" when that is unclear."""
    # A leading `.`, or a variable that holds the checkout's path, is the root.
    while parts and (parts[0] in ("", ".") or re.search(r"[${}]", parts[0])):
        parts = parts[1:]
    return "" if not parts or parts[0].startswith("*") else "/".join(parts) + "/"


def script_folders(text: str) -> Set[str]:
    """Folders a workflow runs code from, each with a trailing slash."""
    folders = {_folder(word.split("/")[:-1]) for word in PATH_WORD.findall(text)
               if word.lower().endswith(SCRIPT_ENDINGS)}
    folders |= {_folder(folder.strip("/").split("/")) for folder in LOCAL_ACTION.findall(text)}
    return folders - {""}


def ci_files(names: Iterable[str], workflows: Dict[str, str], repo: str = "") -> List[str]:
    """The changed NAMES that REPO's WORKFLOWS (path to text) run, load or name."""
    text = "\n".join(_live(body) for body in workflows.values())
    folders = script_folders(text) | INDIRECT.get(repo.lower(), set())
    words = set(re.findall(r"[\w.-]+", text))
    read = {name for tool, files in TOOL_FILES.items() if re.search(tool, text) for name in files}
    found = set()
    for name in names:
        base = name.rsplit("/", 1)[-1]
        # `hooks/test-*/` in a workflow covers every folder it may match.
        in_folder = any(name.startswith(f) if "*" not in f
                        else name.startswith(f.split("*", 1)[0]) for f in folders)
        if in_folder or base.lower() in read or (base in words and not base.lower().endswith(PROSE)):
            found.add(name)
    return sorted(found)
