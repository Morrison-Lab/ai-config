#!/usr/bin/env python3
"""Tests for scripts/lib/crossref_drift.py and the base-drift gate that reads it.

gha#3230: rme#2173 renamed an id that rme#2169 newly cited, and both merged green.
"""
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "lib"))
import crossref_drift as cd  # noqa: E402
from payload_fetcher import PayloadFetcher  # noqa: E402


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load("checker_cd", "check-pr-fully-clean.py")
builder = _load("builder_cd", "build-pr-payload.py")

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


def entry(*lines, name="a.qmd"):
    return {"filename": name, "changes": len(lines),
            "patch": "\n".join(["@@ -1,2 +1,2 @@", *lines])}


RENAME = entry("-::: {#exm-exp-survfn}", "+::: {#exm-exp-survf}", " text")
CITE = entry("+- @exm-exp-survfn shows it.", name="b.qmd")

MOVED = [entry("-::: {#exm-a}"), entry("+::: {#exm-a}", name="b.qmd")]
MOVED_ELSEWHERE = [entry("-::: {#exm-a}"), entry("+::: {#exm-a}", name="c.qmd")]
got = cd.base_clashes(cd.id_changes(MOVED), cd.id_changes(MOVED_ELSEWHERE), "main")
check("one div moved to two files clashes", len(got) == 1 and "`exm-a`" in got[0])
check("one div moved to the same file does not",
      not cd.base_clashes(cd.id_changes(MOVED), cd.id_changes(MOVED), "main"))

# What one diff does to ids.
got = cd.id_changes([RENAME])
check("a renamed div removes the old id and adds the new",
      got.removed == {"exm-exp-survfn"} and got.added == {"exm-exp-survf"})
got = cd.id_changes([entry("-::: {#exm-a .c}"), entry("+::: {.c #exm-a}", name="b.qmd")])
check("a div moved to another file changes no id", not got.added and not got.removed)
got = cd.id_changes([entry("-::: {#def-a}", '+::: {#def-b aliases="def-a"}')])
check("an old id kept as an alias is not removed", not got.removed and got.added == {"def-b"})
got = cd.id_changes([entry("+Use ``@fig-a`` or `{#fig-b}` here.")])
check("a code span holds no id", not got.cited and not got.added)
got = cd.id_changes([entry("+```markdown", "+::: {#fig-a}", "+See @fig-b.", "+```", "+See @fig-c.")])
check("an example block holds no id, and prose after it does", not got.added and got.cited == {"fig-c"})
got = cd.id_changes([entry("+````markdown", "+```{r}", "+#| label: x", "+```", "+@fig-a", "+````")])
check("a shorter fence does not close an example block", not got.cited)
got = cd.id_changes([entry("+```{r}", "+#| label: fig-a", "+x <- c(@fig-b)", "+```")])
check("a chunk that runs defines only its label", got.added == {"fig-a"} and not got.cited)
got = cd.id_changes([entry("+```{#lst-a .python}", "+x = 1", "+```")])
check("an opening fence line can define an id", got.added == {"lst-a"})
got = cd.id_changes([entry("+```markdown", "+#| label: fig-a", "+```")])
check("a chunk label in an example block defines no id", not got.added)
got = cd.id_changes([entry("-```{.python}", "+```{#lst-a .python}", " x = 1", " ```", "+See @fig-a.")])
check("an id added to an opening fence is read, and so is the prose after the block",
      got.added == {"lst-a"} and got.cited == {"fig-a"})
got = cd.id_changes([entry(" ```", "+See @fig-a.", "+```{r}", "+x", "+```")])
check("a bare fence at the top of a hunk hides nothing", got.cited == {"fig-a"})
got = cd.id_changes([entry("-#| label: fig-a", '+#| label: "fig-b"')])
check("a chunk label defines an id", got.removed == {"fig-a"} and got.added == {"fig-b"})
got = cd.id_changes([entry("+See @thm-a, [b](#def-b), [c](page.qmd#eq-c), and [-@sec-d].")])
check("each form of citation is read", got.cited == {"thm-a", "def-b", "eq-c", "sec-d"})
got = cd.id_changes([entry("+Write `@thm-a` for `{#thm-a}`, @mds:def-x, or me@fig-b.org.",
                           " @thm-context", "-@thm-gone")])
check("code, other sites, email, context and deleted lines are not citations",
      not got.cited and not got.added and not got.removed)
got = cd.id_changes([entry(r"+&& \text{(\href{https://a.org/b.html#def-x}{definition})}",
                           r"+&& \text{(\href{#def-y}{see #def-w})}",
                           r"+&& \text{(\href{https://a.org}{see {#def-v}})}",
                           r"+&& \href{https://a.org}{\emph{\text{a}} \emph{b} {#def-u}} {#eq-z}")])
check("a link in math defines no id, and the equation's label does", got.added == {"eq-z"})
got = cd.id_changes([entry("+::: {#def-x} @def-y", name="NOTES.md")])
check("a .md file is not read", not got.added and not got.cited)
got = cd.id_changes([{"filename": "big.qmd", "status": "modified", "changes": 9000},
                     {"filename": "moved.qmd", "status": "renamed", "changes": 0},
                     {"filename": "moved-and-edited.qmd", "status": "renamed", "changes": 9000},
                     {"filename": "unknown.qmd"},
                     {"filename": "x.png", "status": "added", "changes": 0}])
check("a source with no patch is listed, a pure rename or a picture is not",
      got.unread == ["big.qmd", "moved-and-edited.qmd", "unknown.qmd"])


def drift(base_files, pr_files):
    """check_base_drift's answer for a base diff and the pull request's diff."""
    pr = SimpleNamespace(state="OPEN", base_ref="main", head_sha="sha123", repo=REPO, pr_num=7)
    calls = []

    def fake_fetch(cmd):
        calls.append(cmd)
        if "/files" not in cmd[2]:
            return json.dumps({"ahead_by": 1, "files": base_files})
        if pr_files is None:
            raise RuntimeError("HTTP 502")
        if "patch" in cmd[-1]:
            return "\n".join(json.dumps(f) for f in pr_files)
        return "\n".join(f["filename"] for f in pr_files)

    with patch.object(checker, "fetch", side_effect=fake_fetch):
        ok, issues = checker.check_base_drift(pr)
    return ok, [i for i in issues if "gha#3230" in i], calls


ok, issues, _ = drift([RENAME], [CITE])
check("the base renamed an id the PR cites: blocked, naming the id",
      not ok and len(issues) == 1 and "`exm-exp-survfn`, which this pull request cites" in issues[0]
      and not issues[0].startswith("NOTE"))
ok, issues, _ = drift([CITE], [RENAME])
check("the PR renames an id the base now cites: blocked, naming the id",
      not ok and len(issues) == 1 and "`exm-exp-survfn`, which main now cites" in issues[0])
ok, issues, _ = drift([entry("+::: {#def-a}")], [entry("+::: {#def-a}", name="b.qmd")])
check("both sides define one id: blocked", not ok and "both define `def-a`" in issues[0])
ok, issues, _ = drift(MOVED, MOVED_ELSEWHERE)
check("both sides move one div, to different files: blocked",
      not ok and "both define `exm-a`" in issues[0])
ok, issues, _ = drift(MOVED, [entry("+::: {#exm-a}", name="c.qmd")])
check("the base moves a div and the PR adds its id elsewhere: blocked",
      not ok and "both define `exm-a`" in issues[0])
ok, issues, _ = drift([entry("+::: {#exm-a}", name="c.qmd")], MOVED)
check("the PR moves a div and the base adds its id elsewhere: blocked",
      not ok and "both define `exm-a`" in issues[0])
DELETED = [entry("-::: {#exm-a}")]
MOVED_AND_CITED = MOVED + [entry("+See @exm-a.", name="d.qmd")]
for theirs, mine in ((DELETED, MOVED_AND_CITED), (MOVED_AND_CITED, DELETED)):
    ok, issues, _ = drift(theirs, mine)
    check("one side deletes a div that the other moves and cites: clean", ok and not issues)
ok, issues, _ = drift([RENAME], [entry("+See @exm-exp-survf.", name="b.qmd")])
check("the PR cites the new id: clean", ok and not issues)
ok, issues, _ = drift([RENAME], [CITE, entry("+::: {#exm-exp-survfn}", name="c.qmd")])
check("the PR defines the id it cites: clean", ok and not issues)
ok, issues, _ = drift([RENAME], None)
check("an unreadable PR diff says so and does not block",
      ok and len(issues) == 1 and issues[0].startswith("NOTE") and "not checked" in issues[0])
ok, issues, _ = drift([{"filename": "big.qmd", "changes": 9000}], [CITE])
check("a source with no patch is a NOTE", ok and issues[0].startswith("NOTE") and "big.qmd" in issues[0])
ok, issues, calls = drift([{"filename": "x.py", "status": "modified", "patch": "+x"}], [CITE])
check("a base diff with no ids costs no second read",
      ok and not issues and not any("patch" in c[-1] for c in calls))

# The payload route a cloud session uses keeps the patches the gate reads.
compact = builder.compact_compare({"ahead_by": 1, "files": [
    RENAME, {"filename": "x.py", "status": "modified", "patch": "+x"}]})
check("compact_compare keeps the patch of a source and drops a script's",
      compact["files"][0].get("patch") == RENAME["patch"] and "patch" not in compact["files"][1])
COMMAND = ["gh", "api", f"repos/{REPO}/pulls/7/files", "--paginate", "--jq",
           ".[] | {filename, changes, patch}"]
answer = PayloadFetcher({"pr_files": [CITE]})(COMMAND)
check("the payload answers the read of the patches", json.loads(answer) == CITE)
with patch.object(checker, "fetch", side_effect=PayloadFetcher(
        {"pr_files": ["b.qmd"], "base_compare": {"ahead_by": 1, "files": [RENAME]}})):
    ok, issues = checker.check_base_drift(SimpleNamespace(
        state="OPEN", base_ref="main", head_sha="sha123", repo=REPO, pr_num=7))
check("an older payload without patches says the ids were not checked",
      ok and any(i.startswith("NOTE") and "not checked" in i and "gha#3230" in i for i in issues))

print(f"{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
