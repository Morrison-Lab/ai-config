#!/usr/bin/env python3
"""Regression tests for check-prose-citations.py (ai-config#3660).

Each check gets a negative control: a fixture carrying a KNOWN bad citation,
asserted to produce a finding, beside the same shape done right, asserted not
to.  Until the checker has been seen to produce a non-zero, a zero from it on a
real diff is not evidence of anything (shared/principles/fail-fast.md).

Fixtures are throwaway git repositories in a tmpdir, so nothing lands where a
corpus scan would read it.
"""
import contextlib
import importlib.util
import io
import json
import subprocess
import tempfile
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "cpc", Path(__file__).parent / "check-prose-citations.py"
)
cpc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cpc)

passes = 0
failures = 0


def check(name, condition):
    global passes, failures
    if condition:
        print(f"PASS: {name}")
        passes += 1
    else:
        print(f"FAIL: {name}")
        failures += 1


def git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def run(prose: str, extra: dict[str, str] | None = None, raw: bytes = b""):
    """Commit a base, then add `prose` (then `raw` bytes) in doc.md; return results."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        git(root, "init", "-q", "-b", "main")
        git(root, "config", "user.email", "t@example.invalid")
        git(root, "config", "user.name", "t")
        (root / "hooks").mkdir()
        (root / "hooks" / "guard.py").write_text(
            "# The guard refuses every push while blocking.\n" + "x = 1\n" * 9, encoding="utf-8"
        )
        (root / "doc.md").write_text("# Doc\n\nOld line about `hooks/guard.py:99`.\n", encoding="utf-8")
        for name, body in (extra or {}).items():
            (root / name).write_text(body, encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "base")
        git(root, "checkout", "-q", "-b", "feat")
        with open(root / "doc.md", "a", encoding="utf-8") as fh:
            fh.write(prose)
        with open(root / "doc.md", "ab") as fh:
            fh.write(raw)
        git(root, "commit", "-q", "-am", "prose")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cpc.main(["--root", str(root), "--base", "main", "--json"])
        data = json.loads(out.getvalue())
        data["rc"] = rc
        return data


def kinds(data):
    return [f["kind"] for f in data["findings"]]


# path-line: past the end, missing file, and an in-range control.
d = run("A cite to `hooks/guard.py:40` here.\n")
check("path-line past the end is reported", kinds(d) == ["path-line"])
check("finding names the added line", d["findings"][0]["line"] == 4)
check("advisory: exit 0 on a finding", d["rc"] == 0)
d = run("See `hooks/missing.py:3` here.\n")
check("path-line to a missing file is reported", kinds(d) == ["path-line"])
d = run("See `hooks/guard.py:2-10` here.\n")
check("in-range path-line range is not reported", kinds(d) == [])
d = run("See `hooks/guard.py:2-11` here.\n")
check("range end past the file is reported", kinds(d) == ["path-line"])
d = run("See `hooks/guard.py:0` here.\n")
check("line 0 is reported", kinds(d) == ["path-line"])
d = run("See `hooks/guard.py:0-3` here.\n")
check("a range starting at 0 is named in full",
      "`hooks/guard.py:0-3`" in d["findings"][0]["detail"])
d = run('`hooks/guard.py:1` says "refuses every pull while blocking".\n')
check("quote whose source is cited as path:N is checked",
      kinds(d) == ["quote-in-file"])
d = run("See `hooks/guard.py:40-2` here.\n")
check("inverted range starting past the file is reported", kinds(d) == ["path-line"])
d = run("Visit https://example.com:8080/x for more.\n")
check("a URL port is not a path-line citation", kinds(d) == [])
d = run("Connect to example.com:443 or host.local:8080 directly.\n")
check("a bare host:port is not a path-line citation", kinds(d) == [])

# The possessive form carries no verb of quotation (ai-config#1196).
d = run("See `hooks/guard.py`'s \"refuses every pull while blocking\" line.\n")
check("possessive misquote is reported", kinds(d) == ["quote-in-file"])
d = run("See [`guard.py`](hooks/guard.py)'s \"refuses every pull while blocking\".\n")
check("linked possessive misquote resolves through the link",
      kinds(d) == ["quote-in-file"])
d = run("See `hooks/guard.py`'s \"refuses every push while blocking\" line.\n")
check("possessive quote that is present is not reported", kinds(d) == [])
d = run("See `hooks/guard.py`'s \"Refuses every push while blocking\" line.\n")
check("possessive quote differing only in case is not reported", kinds(d) == [])
d = run("`hooks/guard.py`'s docstring says \"refuses every pull while blocking\".\n")
check("possessive plus verb reports once", kinds(d) == ["quote-in-file"])
d = run("`hooks/guard.py`'s output is \"refuses every pull while blocking\".\n")
check("a quote not adjacent to the possessive is left alone", kinds(d) == [])
d = run("See `hooks/guard.py`'s \"refuses every pull\nwhile blocking\" line.\n")
check("a possessive quote that wraps is still checked", kinds(d) == ["quote-in-file"])
d = run("See `hooks/guard.py`'s\n> \"refuses every pull while blocking\" line.\n")
check("a quote on the line after the possessive is checked",
      kinds(d) == ["quote-in-file"])
d = run("See `hooks/guard.py`'s own *\"refuses every pull while blocking\"*.\n")
check("'own' and emphasis do not hide a possessive misquote",
      kinds(d) == ["quote-in-file"])
FORMATTED = {"fmt.md": "> The guard's **output** is `final` \u2014 see\n"
                       "> [the list](x.md) of rules.\n"}
d = run("`fmt.md`'s \u201cguard\u2019s output is final --- see the list,\u201d\n", FORMATTED)
check("markup, curly quotes, em-dash and end punctuation are ignored", kinds(d) == [])
d = run("`fmt.md`'s \"The guard's output ... list of rules.\"\n", FORMATTED)
check("an elided quote whose pieces are in order is not reported", kinds(d) == [])
d = run("`fmt.md`'s \"list of rules ... The guard's output\"\n", FORMATTED)
check("an elided quote with pieces out of order is reported",
      kinds(d) == ["quote-in-file"])
d = run("pre\x0cpost\n\nSee `hooks/guard.py`'s\n\"refuses every pull while blocking\".\n")
check("a form feed does not shift the wrapped line", kinds(d) == ["quote-in-file"])
d = run("`fmt.md`'s \"guard\u2019s output is\" and `hooks/guard.py` says "
        "\"guard\u2019s output is\".\n", FORMATTED)
check("a possessive match does not excuse the same words said of another file",
      kinds(d) == ["quote-in-file"])
d = run("`hooks/guard.py`'s \"refuses every pull while\n```\"blocking\"\nx\n```\n")
check("a fence opener is not joined to the line above", kinds(d) == [])
d = run("`hooks/guard.py`'s ***\"refuses every pull while blocking\"***.\n")
check("bold italic does not hide a possessive misquote", kinds(d) == ["quote-in-file"])
d = run("See `ff.md:3` here.\n", {"ff.md": "one\x0cstill one\ntwo\n"})
check("a form feed does not count as a line of the cited file",
      kinds(d) == ["path-line"])
d = run("`hooks/guard.py`'s \"short one\" is fine.\n")
check("a possessive quote under the length floor is skipped", kinds(d) == [])
SUB = {"README.md": "Root text is here only.\n"}
(sub_text) = "Nested text is here only."
d = run("[`README.md`](hooks/README.md)'s \"Nested text is here only\".\n",
        {**SUB, "hooks/README.md": sub_text})
check("the linked file wins over a root file of the same name", kinds(d) == [])
d = run("[`guard.py`](https://example.com/o/guard.py)'s \"text from another repository\".\n")
check("a quote of a file linked by URL is left alone", kinds(d) == [])
d = run("`../outside.py`'s \"text from outside the repository\".\n")
check("a possessive outside the repository is left alone", kinds(d) == [])
d = run(f"[`guard.py`]({'x' * 300}.py)'s \"refuses every push while blocking\".\n")
check("an over-long link does not crash", d["rc"] == 0 and kinds(d) == [])


# The default (non-JSON) output: one ::warning:: per finding, then a summary.
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.invalid")
    git(root, "config", "user.name", "t")
    (root / "a.txt").write_text("one\n", encoding="utf-8")
    (root / "doc.md").write_text("# Doc\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    git(root, "checkout", "-q", "-b", "feat")
    with open(root / "doc.md", "a", encoding="utf-8") as fh:
        fh.write("See `a.txt:5` here.\n")
    git(root, "commit", "-q", "-am", "prose")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        cpc.main(["--root", str(root), "--base", "main"])
    text = out.getvalue()
    check("plain output carries a workflow warning for the finding",
          "::warning file=doc.md,line=2::[path-line]" in text)
    check("plain output summarizes what was examined",
          "examined 1 added line(s) in 1 file(s)" in text)

# Pre-existing lines are out of scope: doc.md's base line cites :99.
d = run("Nothing to see.\n")
check("unchanged lines are not examined", kinds(d) == [] and d["examined_lines"] == 1)

# quote-in-file: absent phrase reported, present phrase (rewrapped) not.
d = run('`hooks/guard.py` says "refuses every pull while blocking" plainly.\n')
check("misquote attributed to a file is reported", kinds(d) == ["quote-in-file"])
d = run('Its comment in `hooks/guard.py` says "refuses every  push while blocking".\n')
check("accurate quote (whitespace differs) is not reported", kinds(d) == [])
d = run('`hooks/guard.py` is short; "a phrase nobody attributed" stands alone.\n')
check("a quote with no quotation verb is not attributed", kinds(d) == [])

# The colon form carries no verb either (ai-config#5465).
RULE = '- **Canonical Rule**: `hooks/guard.py` ("Pushes", "Refusal" bullet): '
d = run(RULE + '"refuses every pull while blocking"\n')
check("a misquote after a file name, a section and a colon is reported", kinds(d) == ["quote-in-file"])
d = run(RULE + '"refuses every push while blocking"\n')
check("an accurate quote after a colon is not reported", kinds(d) == [])
d = run('Its rule is in [`hooks/guard.py`](hooks/guard.py): "refuses every pull while blocking".\n')
check("a linked file before the colon is checked", kinds(d) == ["quote-in-file"])
d = run('`hooks/guard.py`: it says "refuses every pull while blocking".\n')
check("a colon plus a verb reports once", kinds(d) == ["quote-in-file"])
d = run('`hooks/guard.py` has two rules: "refuses every pull while blocking" is not one.\n')
check("a colon that does not follow the file name is left alone", kinds(d) == [])
d = run('`hooks/guard.py`: "refuses every push while blocking" but it says '
        '"refuses every pull while blocking".\n')
check("an accurate colon quote does not hide a misquote of the same file", kinds(d) == ["quote-in-file"])

# A quoted Markdown label loses its marks and its colon (ai-config#7085).
d = run('`rules.md` says "Don\'t reach for the relay tool first".\n',
        {"rules.md": "- **Don't:** reach for the relay tool first.\n"})
check("a quoted label without its bold and colon is not reported", kinds(d) == [])

d = run("`hooks/guard.py` says \u201crefuses every pull while blocking\u201d.\n")
check("curly-quoted misquote is reported", kinds(d) == ["quote-in-file"])

# A quote is checked against the named files together, not each one.
d = run('`hooks/guard.py` and `other.txt` compare: the first says '
        '"refuses every push while blocking" plainly.\n', {"other.txt": "unrelated text\n"})
check("quote found in one of two named files is not reported", kinds(d) == [])
d = run('`hooks/guard.py` and `other.txt` compare: the first says '
        '"refuses every pull while blocking" plainly.\n', {"other.txt": "unrelated text\n"})
check("quote in neither named file is reported once", kinds(d) == ["quote-in-file"])

# A short quote consumes its own marks, so the prose between two quotes is
# never read as a third quote.
d = run('`hooks/guard.py` says "short" and then, much later in the line, "x".\n')
check("prose between two quotes is not a quote", kinds(d) == [])

# A non-UTF-8 added line is examined, not a crash.
d = run("", raw=b"Caf\xe9 cites `hooks/guard.py:40` here.\n")
check("non-UTF-8 line is examined and reported", kinds(d) == ["path-line"])

# An added line beginning "++ " is content, not a file header, and the
# lines after it in the same hunk are still examined.
d = run("++ not a header\nSee `hooks/guard.py:40` here.\n")
check("'++ ' content line keeps the hunk", kinds(d) == ["path-line"]
      and d["findings"][0]["line"] == 5)

# corpus-state: reported unless the derivation is on the line.
d = run("This rule is already recorded above.\n")
check("corpus-state claim is reported", kinds(d) == ["corpus-state"])
d = run("This is already recorded above (`grep -n rule doc.md`).\n")
check("corpus-state claim with its query is not reported", kinds(d) == [])

d = run("The [style guide](https://example.invalid/g) already covered the case.\n")
check("corpus-state claim that links its evidence is not reported", kinds(d) == [])
d = run('Inline comments in `hooks/guard.py` compare "a login nobody quoted here".\n')
check("'comments' is not a quotation verb", kinds(d) == [])

# Fenced code is not prose.
d = run("```\nsee hooks/guard.py:400 and already recorded\n```\n")
check("fenced lines are skipped", kinds(d) == [] and d["examined_lines"] == 0)

# A bare name that resolves neither from the root nor beside doc.md.
d = run("Cite `guard.py:3`.\n")
check("unresolvable relative path is reported", kinds(d) == ["path-line"])

# A `../` citation never reads outside the repository.
with tempfile.TemporaryDirectory() as tmp:
    outside = Path(tmp)
    (outside / "secret.txt").write_text("x\n" * 50, encoding="utf-8")
    (outside / "repo").mkdir()
    check("a citation escaping the repository does not resolve",
          cpc.resolve(outside / "repo", "doc.md", "../secret.txt") is None)
    (outside / "repo" / "in.txt").write_text("x\n", encoding="utf-8")
    check("a citation inside the repository resolves",
          cpc.resolve(outside / "repo", "doc.md", "in.txt") is not None)

# The file count names only files actually examined.
d = run("See `hooks/guard.py:2` here.\n")
check("file count is the examined files", d["files"] == 1)

# quote-in-issue, with the network call replaced by a canned body.
import os  # noqa: E402

# Before stubbing: with gh absent, the real lookup reports, never raises.
_path = os.environ.get("PATH", "")
os.environ["PATH"] = ""
try:
    check("missing gh reads as an unreadable issue",
          cpc.issue_body("5", "o/r", {}) is None)
except OSError:
    check("missing gh reads as an unreadable issue", False)
finally:
    os.environ["PATH"] = _path

cpc.issue_body = lambda num, repo, cache: {
    "42": "The proposal keeps the hook advisory.",
    "44": "An unrelated issue body.",
}.get(num)
_main = cpc.main
cpc.main = lambda argv: _main(argv + ["--issues"])
d = run('#42 proposes "keeps the hook advisory" as the scope.\n')
check("accurate issue quote is not reported", kinds(d) == [])
d = run('#42 proposes "makes the hook blocking" as the scope.\n')
check("issue misquote is reported", kinds(d) == ["quote-in-issue"])
d = run('#42 and #44 compare: the first proposes "keeps the hook advisory".\n')
check("issue quote found in one of two issues is not reported", kinds(d) == [])
d = run('Per `hooks/guard.py` and #44, it says "refuses every push while blocking".\n')
check("quote found in a named file is not reported against #N", kinds(d) == [])
d = run('#43 says "an unreadable issue body here" in full.\n')
check("unreadable issue is reported", kinds(d) == ["quote-in-issue"])
cpc.main = _main
d = run('#42 proposes "makes the hook blocking" as the scope.\n')
check("without --issues, issue quotes are not checked", kinds(d) == [])

print(f"\n{passes} passed, {failures} failed")
raise SystemExit(1 if failures else 0)
