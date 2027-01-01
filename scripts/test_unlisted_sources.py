#!/usr/bin/env python3
"""Tests for scripts/lib/unlisted_sources.py and the merge gate that reads it.

ai-config#7917: past the 300 files that a comparison lists, the gate could not
tell whether the base branch had renamed an id the pull request cites, so it
blocked every pull request that edits a page.
"""
import base64
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "lib"))
import crossref_drift as cd  # noqa: E402
import unlisted_sources as us  # noqa: E402
from payload_fetcher import PayloadFetcher  # noqa: E402


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load("checker_us", "check-pr-fully-clean.py")
builder = _load("builder_us", "build-pr-payload.py")

REPO = "Morrison-Lab/rme"
passes = 0
failures = 0


def check(name, cond):
    global passes, failures
    if cond:
        passes += 1
    else:
        failures += 1
        print(f"FAIL: {name}")


class Repo:
    """GitHub's answers about two commits, `mb` (the merge base) and `main`.

    A blob's id is its text, so equal pages have equal ids.
    """

    def __init__(self, before, after, truncated=False):
        self.pages = {"mb": before, "main": after}
        self.truncated = truncated
        self.reads = []

    def get_json(self, path):
        self.reads.append(path)
        kind, _, rest = path.removeprefix(f"repos/{REPO}/git/").partition("/")
        if kind == "trees":
            pages = self.pages[rest.removesuffix("?recursive=1")]
            return {"truncated": self.truncated,
                    "tree": [{"path": "folder.qmd", "type": "tree", "sha": rest}]
                    + [{"path": p, "type": "blob", "sha": text} for p, text in pages.items()]}
        assert kind == "blobs", path
        return {"encoding": "base64", "content": base64.encodebytes(rest.encode()).decode()}

    def blob_reads(self):
        return [r for r in self.reads if "/blobs/" in r]


def listed(*files):
    """A comparison that lists *files* and is cut off there."""
    filler = [{"filename": f"f{i}.md"} for i in range(checker.COMPARE_FILE_CAP - len(files))]
    return {"ahead_by": 9, "merge_base_commit": {"sha": "mb"}, "files": [*files, *filler]}


def diff(*lines):
    """What a pull request that changes *lines* does to ids."""
    return cd.id_changes([{"filename": "m.qmd", "changes": 1, "patch": "\n".join(("@@ -1 +1 @@", *lines))}])


CITES, REMOVES_ID, ADDS_ID = diff("+By @def-old."), diff("-{#def-old}"), diff("+{#def-old}")


def pages(repo, compare=None, mine=diff()):
    return us.unlisted_sources(compare or listed(), REPO, "main", mine, repo.get_json)


def fails(repo, compare=None, mine=diff()):
    try:
        pages(repo, compare, mine)
    except ValueError:
        return True
    return False


OLD, NEW = "Text.\n\n::: {#def-old}\n:::\n", "Text.\n\n::: {#def-new}\n:::\n"

# -- The pages it finds ------------------------------------------------------
repo = Repo({"a.qmd": OLD, "b.qmd": "same", "c.R": "x"}, {"a.qmd": NEW, "b.qmd": "same", "c.R": "y"})
found = pages(repo)
changes = cd.id_changes(found)
check("a changed page is found, and a script and an unchanged page are not",
      [f["filename"] for f in found] == ["a.qmd"])
check("its patch shows the renamed id", changes.removed == {"def-old"} and changes.added == {"def-new"})
check("only the changed page's two blobs are read", len(repo.blob_reads()) == 2)
check("the patch starts at its first hunk, as GitHub's does", found[0]["patch"].startswith("@@ "))

changes = cd.id_changes(pages(Repo({"a.qmd": OLD}, {})))
check("a deleted page removes its ids", changes.removed == {"def-old"})
changes = cd.id_changes(pages(Repo({}, {"a.qmd": NEW + "See @fig-x."})))
check("an added page adds its ids and citations",
      changes.added == {"def-new"} and changes.cited == {"fig-x"})
check("two commits with the same pages give nothing", pages(Repo({"a.qmd": OLD}, {"a.qmd": OLD})) == [])

repo = Repo({"a.qmd": OLD}, {"b.qmd": OLD})
check("a page that only moved is skipped, as in a comparison", pages(repo) == [] and not repo.blob_reads())
found = pages(Repo({"a.qmd": OLD}, {"b.qmd": OLD, "c.qmd": OLD}))
check("one moved page accounts for one new copy, not two", [f["filename"] for f in found] == ["c.qmd"])

repo = Repo({"a.qmd": OLD, "z.qmd": OLD}, {"a.qmd": NEW, "z.qmd": NEW})
check("a page that the comparison lists is not read again",
      [f["filename"] for f in pages(repo, listed({"filename": "a.qmd"}))] == ["z.qmd"])
moved = {"filename": "b.qmd", "previous_filename": "a.qmd", "status": "renamed"}
repo = Repo({"a.qmd": OLD}, {"b.qmd": NEW})
check("neither name of a listed rename is read again", pages(repo, listed(moved)) == [])
repo = Repo({"a.qmd": OLD}, {"a.qmd": NEW, "b.qmd": NEW})
check("the source of a listed copy is still read",
      [f["filename"] for f in pages(repo, listed(dict(moved, status="copied")))] == ["a.qmd"])

stray = "<!--\n```{.r}\n-->\n" + "line\n" * 10 + OLD
changes = cd.id_changes(pages(Repo({"a.qmd": stray}, {"a.qmd": stray.replace("def-old", "def-new")})))
check("a far-off opening fence does not hide a renamed id", changes.removed == {"def-old"})
check("a page whose line endings alone changed is left out",
      pages(Repo({"a.qmd": OLD}, {"a.qmd": OLD.replace("\n", "\r\n")})) == [])

# The base renamed a.qmd and edited it, or moved the div to a new page.
MOVED = Repo({"a.qmd": OLD}, {"b.qmd": OLD + "More.\n", "c.qmd": "By @def-old."})
for label, mine in (("cites", CITES), ("removes", REMOVES_ID), ("adds", ADDS_ID)):
    check(f"a PR that {label} an id on a page that may have been renamed is refused",
          fails(MOVED, mine=mine))
    check(f"a PR that {label} an id is not refused for a page that kept its name",
          len(pages(Repo({"a.qmd": "x", "c.qmd": OLD}, {"b.qmd": "y", "c.qmd": NEW}), mine=mine)) == 3)
check("another PR is not refused for that page",
      [f["filename"] for f in pages(MOVED, mine=diff("+By @def-x."))] == ["a.qmd", "b.qmd", "c.qmd"])
check("a cited id on a deleted page is not refused when no page was added",
      len(pages(Repo({"a.qmd": OLD}, {}), mine=CITES)) == 1)
check("a removed id on an added page is not refused when no file was deleted",
      len(pages(Repo({}, {"b.qmd": OLD}), mine=REMOVES_ID)) == 1)
check("a removed id on an added page is refused when a file that is no page was deleted",
      fails(Repo({"b.md": "x"}, {"b.qmd": OLD}), mine=REMOVES_ID))
check("a cited id on a deleted file that is no page is refused when a page was added",
      fails(Repo({"b.md": OLD}, {"b.qmd": "x"}), mine=CITES))
check("a cited id on a deleted file that is no page is not refused with no page added",
      pages(Repo({"b.md": OLD}, {}), mine=CITES) == [])
check("a deleted file that is no page and does not name the cited id is not refused",
      len(pages(Repo({"b.md": "y"}, {"b.qmd": "x"}), mine=CITES)) == 1)
check("a file that is no page and that main kept is not taken for a renamed one",
      len(pages(Repo({"b.md": OLD}, {"b.md": OLD, "b.qmd": "x"}), mine=CITES)) == 1)
check("a deleted file that is no page counts toward the limit on reads",
      fails(Repo({f"{n}.md": f"y{n}" for n in range(200)}, {"b.qmd": "x"}), mine=CITES))
check("a deleted file that is no page is not read for a PR that cites nothing",
      len(pages(Repo({f"{n}.md": f"y{n}" for n in range(200)}, {"b.qmd": "x"}), mine=ADDS_ID)) == 1)
check("a deleted file that the comparison lists was not renamed",
      len(pages(Repo({"b.md": "x"}, {"b.qmd": OLD}), listed({"filename": "b.md"}), mine=REMOVES_ID)) == 1)
check("an id that the PR and a deleted page both remove is not refused",
      len(pages(Repo({"a.qmd": OLD}, {"b.qmd": "y"}), mine=REMOVES_ID)) == 2)
check("an id that the PR and an added page both only cite is not refused",
      len(pages(Repo({"a.qmd": "x"}, {"b.qmd": "By @def-old."}), mine=CITES)) == 2)

# -- When it cannot tell -----------------------------------------------------
check("a cut-off tree is refused", fails(Repo({}, {}, truncated=True)))
check("a tree that does not say whether it is cut off is refused", fails(Repo({}, {}, truncated=None)))
for label, answer in (("an entry with no blob id", {"truncated": False, "tree": [
        {"path": "a.qmd", "type": "blob"}]}), ("a list", [])):
    try:
        us.unlisted_sources(listed(), REPO, "main", diff(), lambda path, answer=answer: answer)
        refused = False
    except ValueError:
        refused = True
    check(f"a tree answer that is {label} is refused", refused)
repo = Repo({}, {"a.qmd": "x"})
plain = repo.get_json
repo.get_json = lambda path: {"encoding": "base64"} if "/blobs/" in path else plain(path)
check("a blob answer with no content is refused", fails(repo))
check("a comparison with no merge base is refused", fails(Repo({}, {}), {"files": []}))
many = {f"p{i}.qmd": "x" for i in range(us.MAX_BLOB_READS)}
check("as many blobs as the limit are read", len(pages(Repo({}, many))) == us.MAX_BLOB_READS)
repo = Repo({}, {**many, "one-more.qmd": "x"})
check("more blobs than the limit are refused before any is read", fails(repo) and not repo.blob_reads())

# -- When a pull request can clash -------------------------------------------
for label, line, want in (("adds an id", "+{#def-x}", True), ("removes an id", "-{#def-x}", True),
                          ("cites an id", "+By @def-x.", True), ("touches no id", "+More.", False)):
    mine = cd.id_changes([{"filename": "a.qmd", "changes": 1, "patch": f"@@ -1 +1 @@\n{line}"}])
    check(f"a diff that {label} {'can' if want else 'cannot'} clash", cd.may_clash(mine) is want)
check("a page with no patch from GitHub can clash",
      cd.may_clash(cd.id_changes([{"filename": "a.qmd", "changes": 9000, "patch": None}])))

# -- The merge gate ----------------------------------------------------------
CITE = {"filename": "mine.qmd", "changes": 1, "patch": "@@ -1 +1,2 @@\n Text.\n+By @def-old."}
PROSE = {"filename": "mine.qmd", "changes": 1, "patch": "@@ -1 +1,2 @@\n Text.\n+More."}
RENAMED = Repo({"a.qmd": OLD}, {"a.qmd": NEW})
UNRELATED = Repo({"a.qmd": "One."}, {"a.qmd": "Two."})
PR = SimpleNamespace(state="OPEN", base_ref="main", head_sha="sha123", repo=REPO, pr_num=7)


def gate(repo, mine, compare=None):
    """The gate's answer on live reads."""
    def fetch(cmd):
        path = cmd[2]
        if "/compare/" in path:
            return json.dumps(compare or listed())
        if "/contents/.github?ref=" in path:
            return json.dumps([{"path": ".github/workflows", "type": "dir", "sha": "t1"}])
        if path.endswith("/pulls/7/files"):
            return json.dumps(mine) if "patch" in cmd[-1] else mine["filename"]
        return json.dumps(repo.get_json(path))

    repo.reads = []
    with patch.object(checker, "fetch", side_effect=fetch):
        return checker.check_base_drift(PR)


ok, issues = gate(RENAMED, CITE)
check("an unlisted rename of an id that the PR cites blocks, and is named",
      not ok and any("`def-old`" in i and "removed or renamed" in i for i in issues))
ok, issues = gate(UNRELATED, CITE)
check("a PR that cites an id passes when no unlisted page renamed it",
      ok and all(i.startswith("NOTE") for i in issues))
ok, issues = gate(RENAMED, PROSE)
check("a PR that touches no id passes without reading a tree", ok and RENAMED.reads == [])
ok, issues = gate(Repo({}, {}, truncated=True), CITE)
check("a cut-off tree blocks and says why", not ok and "cut off)" in issues[0])
REMOVES = {"filename": "a.qmd", "changes": 2, "patch": "@@ -1,4 +1,2 @@\n Text.\n \n-::: {#def-old}\n-:::"}
ok, issues = gate(MOVED, REMOVES)
check("a PR that removes an id from a page the base renamed, and that the base now cites, blocks",
      not ok and "renamed a page that names def-old" in issues[0])
ok, issues = gate(Repo({"b.md": stray}, {"b.qmd": stray + "By @def-x."}), {
    "filename": "mine.qmd", "changes": 1, "patch": "@@ -1 +0,0 @@\n-{#def-x}"})
check("a new citation on a page that may have been another kind of file blocks", not ok)
# An unclosed fence hides the rest of a whole page, but not of GitHub's short patch.
ok, issues = gate(Repo({"a.qmd": stray}, {"b.qmd": stray.replace("def-old", "def-new")}), CITE)
check("a renamed id after a stray fence, on a page that also moved, blocks", not ok)
ok, issues = gate(Repo({"a.qmd": stray}, {"b.qmd": stray + "By @def-x."}), {
    "filename": "mine.qmd", "changes": 1, "patch": "@@ -1 +0,0 @@\n-{#def-x}"})
check("a new citation after a stray fence, on a page that moved, blocks", not ok)
listed_rename = {"filename": "a.qmd", "changes": 2, "patch": "@@ -1 +1 @@\n-{#def-old}\n+{#def-new}"}
ok, issues = gate(RENAMED, CITE, listed(listed_rename))
check("a listed rename still blocks", not ok and any("`def-old`" in i for i in issues))


# -- The same answers from a payload -----------------------------------------
def from_payload(repo, mine, compare=None):
    """The gate's answer on a payload that the builder made, and that payload's comparison."""
    head = {"sha": "sha123", "ref": "topic"}

    def rest_get(path, token=None, envelope=None):
        if "/compare/" in path:
            return compare or listed()
        if "/contents/.github?ref=" in path:
            return [{"path": ".github/workflows", "type": "dir", "sha": "t1"}]
        if path.endswith("/pulls/7/files"):
            return [mine]
        if path.endswith("/pulls/7"):
            return {"number": 7, "state": "open", "head": head, "user": {"login": "u"},
                    "base": {"ref": "main", "sha": "b"}, "title": "t", "body": ""}
        if "/git/" in path:
            return repo.get_json(path.lstrip("/"))
        return []

    repo.reads = []
    with patch.object(builder, "rest_get", side_effect=rest_get), \
            patch.object(builder, "fetch_review_threads", return_value=[]), \
            patch.object(builder, "fetch_merge_blockers", return_value=[]), \
            patch.object(builder, "same_issue_notes", return_value=[]), \
            patch.object(builder, "fetch_preview_deploy", return_value={}):
        payload = builder.fetch_payload(REPO, 7, "token")
    fetcher = PayloadFetcher(payload)
    with patch.object(checker, "fetch", side_effect=fetcher), patch.object(checker, "_FETCHER", fetcher):
        return (*checker.check_base_drift(PR), payload["base_compare"])


ok, issues, _ = from_payload(RENAMED, CITE)
check("from a payload, an unlisted rename blocks", not ok and any("`def-old`" in i for i in issues))
ok, issues, _ = from_payload(UNRELATED, CITE)
check("from a payload, an unrelated edit passes", ok)
ok, issues, compare = from_payload(RENAMED, PROSE)
check("from a payload, a PR that touches no id passes, with no pages recorded",
      ok and "unlisted_sources" not in compare)
ok, issues, compare = from_payload(Repo({}, {}, truncated=True), CITE)
check("from a payload, a cut-off tree blocks", not ok and "unlisted_sources" not in compare)

with patch.object(checker, "_FETCHER", object()):
    for recorded in (["a.qmd"], "a.qmd", None):
        ok, issues = gate(UNRELATED, CITE, {
            **listed(), "workflows_unchanged": True, "unlisted_sources": recorded})
        check(f"a payload whose unlisted_sources is {recorded!r} blocks", not ok)
ok, issues, compare = from_payload(MOVED, REMOVES)
check("from a payload, an id with two readings blocks", not ok and "unlisted_sources" not in compare)
short = {**listed(), "files": [{"filename": "f.md"}]}
ok, issues, compare = from_payload(RENAMED, CITE, short)
check("the builder reads no tree when the comparison is complete",
      ok and RENAMED.reads == [] and "unlisted_sources" not in compare)

print(f"{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
