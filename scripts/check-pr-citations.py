#!/usr/bin/env python3
"""Compare PR-number citations in added prose against each PR's live state.

ai-config#1445.  A citation and the PR it names can disagree in two ways, and
both are decidable from one API field per citation:

* ``unhedged-open`` -- the sentence asserts the PR's effect ("which is what
  #1413 then did") while the PR is open or was closed without merging.
* ``stale-hedge`` -- the sentence hedges ("not yet merged", "still open",
  "once it merges") while the PR has merged.

`shared/workflow/ardi.md`'s `main`-merge sweep greps for hedge forms, so it
sees only the second direction; the first has no hedge to match.

It also reports a third kind, ``missing``: added prose cites an issue or PR
number that does not exist, as when a number is written down before the issue is
filed (ai-config#3452).  This kind reads issue links and the short form
``ai-config#12`` too, and it is the only finding here that exits 1.

Two whole-tree modes cover the hedge in a file nobody is editing, which goes
false when somebody else's PR merges (ai-config#3672):

* On a PR, every tracked file is searched for a hedge about that PR itself, and
  each is reported as ``expires-on-merge``: this PR's merge makes it false, so
  the PR is the place to update it.  No API call is needed.
* ``--all`` reads every tracked file and reports a hedge on a PR that has merged
  or was closed unmerged.  It exits 1 on a finding, and on an unresolved state.
  A citation of a private repository the token cannot read gets the same 404 as
  an issue, so both are counted together.

These modes use the narrower ``OPEN_NOW_RE``, near the citation, and pass a
sentence that dates itself ("at the time this entry was written").

Otherwise, only the ADDED lines of Markdown and Quarto files in `git diff <base>...HEAD`
are read, outside fenced code and inline code spans (a quoted citation is not
a claim).  Consecutive added lines form one paragraph and each paragraph is
split into sentences after whitespace is collapsed, so a citation and its hedge
may straddle a semantic line break.

A citation is `#N`, `owner/repo#N`, or a github.com `/pull/N` or `/issues/N` URL;
``missing`` also reads the short `repo#N`, with the default owner.  `#N` means
`--repo` (default Morrison-Lab/ai-config).  `--self N` excludes the PR's own
number.  A number that is an issue, not a PR, is skipped and counted.

Exits 1 when a cited number does not exist, or on a finding with ``--all``.
Every other finding only warns, since the wording rules are heuristics over
prose.  It reports `N citations examined, M resolved, K flagged` so a run that
resolved nothing reads differently from a clean one
(shared/principles/fail-fast.md).  `--self-test` is the negative control: it
runs the classifier over known cases in both directions and exits 1 if any is
wrong.

Usage:
    python3 scripts/check-pr-citations.py --self-test
    python3 scripts/check-pr-citations.py --base origin/main --self 7102
    python3 scripts/check-pr-citations.py --base origin/main --states-file s.json
    python3 scripts/check-pr-citations.py --all
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

DEFAULT_REPO = "Morrison-Lab/ai-config"
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
CODE_SPAN_RE = re.compile(r"(`+)(?:(?!\1).)+?\1", re.DOTALL)
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
QUOTED_RE = re.compile("\"[^\"]*\"|\u201c[^\u201c\u201d]*\u201d")
PR_LINK_RE = re.compile(
    r"\[[^\]]*\]\(https://github\.com/([\w.-]+/[\w.-]+)/(?:pull|issues)/(\d+)[^)]*\)")
URL_RE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/(?:pull|issues)/(\d+)\S*")
CITE_RE = re.compile(r"(?<![\w/&])(?:(?P<repo>[\w.-]+/[\w.-]+))?#(?P<num>\d{1,6})\b")
ANY_LINK_RE = re.compile(
    r"(?:\[[^\]]*\]\()?https://github\.com/([\w.-]+/[\w.-]+)/(?:pull|issues)/(\d+)[^\s)]*\)?")
SHORT_CITE_RE = re.compile(r"(?<![\w./&-])(?P<repo>[\w-]+(?:/[\w.-]+)?)?#(?P<num>\d{1,6})\b")
BRACKETED_RE = re.compile(r"\[[^\[\]]*\]")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z#`\[(*_\"'])")

# What a sentence says when it treats the PR's change as having happened.
CLAIM_RE = re.compile(
    r"\b(merged|landed|shipped|delivered|did|added|introduced|fixed|fixes|"
    r"removed|replaced|renamed|moved|made|now (?:has|carries|says|reads)|"
    r"already|since|after|then)\b",
    re.IGNORECASE,
)
# Any hedge: the sentence already says the PR may not have merged.
HEDGE_RE = re.compile(
    r"\b(not yet|still open|still pending|pending|awaiting|unmerged|in flight|"
    r"in review|being reviewed|once\b.{0,60}\bmerges?|until\b.{0,60}\bmerges?|"
    r"if\b.{0,60}\bmerges?|will (?:live|land|merge|be)|would (?:land|merge)|"
    r"proposed|proposes|proposing|open (?:PR|pull)|is open|as of|draft)\b",
    re.IGNORECASE,
)
# Hedges that are false once the PR has merged ("proposed in" stays true).
STALE_RE = re.compile(
    r"\b(not yet merged|not merged yet|still open|still pending|pending|"
    r"awaiting (?:review|merge)|unmerged|once\b.{0,60}\bmerges?|"
    r"until\b.{0,60}\bmerges?|will (?:live|land|merge)|in flight|"
    r"as of this writing|open (?:PR|pull))\b",
    re.IGNORECASE,
)

# Present-tense wording that says a PR is open now.  Narrower than STALE_RE,
# because a whole-tree read has no author at hand to judge each hit.
OPEN_NOW_RE = re.compile(
    r"\b(not yet (?:merged|on)|not merged yet|"
    r"(?:is|are|stays?|remains?)(?: still)? (?:open|unmerged)|"
    r"(?<!was )(?<!were )(?<!still )open as of|"
    r"(?:once|until) (?:that PR|this PR|it|[^.;]{0,50}#\d+\)?) (?:merges|lands))\b",
    re.IGNORECASE,
)
# Wording that dates the claim to when it was written, so it stays true.
SELF_DATED_RE = re.compile(
    r"\bat (?:the|that) (?:time|moment|point)\b|\bwhen (?:this|it) was (?:written|filed)\b",
    re.IGNORECASE,
)
NEAR = 90  # characters between a citation and the hedge that is about it


def load_added_lines():
    path = Path(__file__).resolve().parent / "check-prose-citations.py"
    spec = importlib.util.spec_from_file_location("check_prose_citations", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.added_lines


def prose_paragraphs(root: Path, rel: str, added: list[tuple[int, str]]):
    """Yield (first_line, text) for each run of consecutive added prose lines,
    skipping lines inside fences (tracked from the top of the file at HEAD)."""
    wanted = {n for n, _ in added}
    try:
        lines = (root / rel).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    fence = None
    run: list[tuple[int, str]] = []
    for n, text in enumerate(lines, 1):
        m = FENCE_RE.match(text)
        if m:
            mark = m.group(1)[0]
            if fence is None:
                fence = mark
            elif fence == mark:
                fence = None
            skip = True
        else:
            skip = fence is not None
        if n in wanted and not skip and text.strip():
            run.append((n, text))
            continue
        if run:
            yield run[0][0], " ".join(t for _, t in run)
            run = []
    if run:
        yield run[0][0], " ".join(t for _, t in run)


def citations(paragraph: str, default_repo: str):
    """Yield (sentence, repo, number) for each citation outside code."""
    text = CODE_SPAN_RE.sub(" ", paragraph)
    text = QUOTED_RE.sub(" ", text)  # a quoted citation is discussed, not claimed
    text = PR_LINK_RE.sub(lambda m: f"{m.group(1)}#{m.group(2)}", text)
    text = LINK_RE.sub(lambda m: m.group(1) or " ", text)
    text = URL_RE.sub(lambda m: f"{m.group(1)}#{m.group(2)}", text)
    text = re.sub(r"\s+", " ", text)
    for sentence in SENTENCE_RE.split(text):
        for m in CITE_RE.finditer(sentence):
            yield sentence, m.group("repo") or default_repo, int(m.group("num"))


def cited_numbers(paragraph: str, default_repo: str) -> set[tuple[str, int]]:
    """Every issue or PR the paragraph cites outside code and quotes, in any form.

    A link counts by its address alone.  Bracketed text is dropped whatever
    follows it, so no Markdown link form can leave its label behind to be read
    as a number in the default repository.
    """
    text = QUOTED_RE.sub(" ", CODE_SPAN_RE.sub(" ", paragraph))
    found = {(repo, int(number)) for repo, number in ANY_LINK_RE.findall(text)}
    text = BRACKETED_RE.sub(" ", LINK_RE.sub(" ", ANY_LINK_RE.sub(" ", text)))
    owner = default_repo.split("/")[0]
    for m in SHORT_CITE_RE.finditer(text):
        repo = m.group("repo") or default_repo
        found.add((repo if "/" in repo else f"{owner}/{repo}", int(m.group("num"))))
    return found


def classify(sentence: str, state: str) -> str | None:
    """`state` is open, closed, merged, issue, or missing.  Returns a finding kind."""
    if state in ("issue", "missing"):
        return None
    hedged = HEDGE_RE.search(sentence)
    if state == "merged":
        return "stale-hedge" if STALE_RE.search(sentence) else None
    if CLAIM_RE.search(sentence) and not hedged:
        return "unhedged-open" if state == "open" else "unhedged-closed"
    return None


def claims_open(sentence: str, repo: str, number: int, default_repo: str) -> bool:
    """Whether `sentence` says, near a citation of this PR, that it is open now."""
    if SELF_DATED_RE.search(sentence):
        return False
    sentence = sentence.replace("*", "")
    hedges = [m.span() for m in OPEN_NOW_RE.finditer(sentence)]
    for cite in CITE_RE.finditer(sentence):
        if ((cite.group("repo") or default_repo).lower(), int(cite.group("num"))) != (
                repo.lower(), number):
            continue
        for start, end in hedges:
            if start - cite.end() <= NEAR and cite.start() - end <= NEAR:
                return True
    return False


def open_claims(root: Path, default_repo: str):
    """Yield (file, line, sentence, repo, number) over every tracked prose file."""
    listing = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "*.md", "*.qmd"],
        capture_output=True, text=True, encoding="utf-8", check=True).stdout
    for rel in filter(None, listing.split("\0")):
        path = root / rel
        if path.is_symlink() or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if not OPEN_NOW_RE.search(" ".join(text.replace("*", "").split())):
            continue
        lines = list(enumerate(text.splitlines(), 1))
        for first, paragraph in prose_paragraphs(root, rel, lines):
            seen = set()
            for sentence, repo, number in citations(paragraph, default_repo):
                key = (sentence, repo, number)
                if key not in seen and claims_open(sentence, repo, number, default_repo):
                    seen.add(key)
                    yield rel, first, sentence, repo, number


def check_all(root: Path, default_repo: str, states: dict | None) -> int:
    """Report each whole-tree hedge on a PR that is no longer open."""
    cache: dict[str, str] = {}
    found = examined = unread = 0
    for rel, line, sentence, repo, number in open_claims(root, default_repo):
        examined += 1
        key = f"{repo}#{number}"
        if key not in cache:
            cache[key] = states.get(key, "error") if states is not None else live_state(repo, number)
        if cache[key] in ("merged", "closed"):
            found += 1
            print(f"{rel}:{line}: {key} is {cache[key]}, but the text says it is open: {sentence[:200]}")
        unread += cache[key] == "error"
    not_prs = sum(state == "issue" for state in cache.values())
    print(f"{examined} open-PR hedges examined, {found} stale, {unread} unresolved, "
          f"{not_prs} cited numbers are issues or in a repository this token cannot read.")
    return 1 if found or unread else 0


def gh_read(path: str, jq: str) -> tuple[str, str]:
    """(output, "") of one `gh api` read, or ("", the error text)."""
    proc = subprocess.run(["gh", "api", path, "--jq", jq], capture_output=True,
                          text=True, encoding="utf-8", check=False)
    if proc.returncode == 0:
        return proc.stdout.strip(), ""
    return "", proc.stderr.strip() or f"exit {proc.returncode}"


def live_state(repo: str, number: int) -> str:
    """open, closed, merged, issue, missing, or error.

    The issues route answers for both kinds.  A repository the token cannot read
    gives the same 404 as a number that does not exist, so `missing` needs a
    second read that shows the repository itself can be read.
    """
    state, error = gh_read(
        f"repos/{repo}/issues/{number}",
        'if .pull_request then (if .pull_request.merged_at then "merged" else .state end)'
        ' else "issue" end')
    if not error:
        return state
    if "HTTP 410" in error and "deleted" in error:
        return "missing"
    if "HTTP 410" in error:  # Issues is turned off, so only the pulls route answers
        state, error = gh_read(f"repos/{repo}/pulls/{number}",
                               'if .merged_at then "merged" else .state end')
        return state or ("issue" if "HTTP 404" in error else "error")
    if "HTTP 404" not in error:
        return "error"
    _, repo_error = gh_read(f"repos/{repo}", ".full_name")
    if not repo_error:
        return "missing"
    unreadable = "HTTP 404" in repo_error or "HTTP 403" in repo_error
    return "issue" if unreadable and "rate limit" not in repo_error else "error"


SELF_TEST_CASES = [
    # (sentence, state, expected)
    ("This is what #1413 then did.", "open", "unhedged-open"),
    ("This is what #1413 then did.", "closed", "unhedged-closed"),
    ("Proposed in #1413, not yet merged as of this writing.", "merged", "stale-hedge"),
    ("The fix lands once #1413 merges.", "merged", "stale-hedge"),
    ("The fix lands once #1413 merges.", "open", None),
    ("Proposed in #1413, not yet merged.", "open", None),
    ("#1413 added the check.", "merged", None),
    ("#1413 added the check.", "issue", None),
    ("Proposed in #1413.", "merged", None),
]


def self_test() -> int:
    bad = 0
    for sentence, state, want in SELF_TEST_CASES:
        got = classify(sentence, state)
        if got != want:
            bad += 1
            print(f"SELF-TEST FAIL: {sentence!r} [{state}] -> {got}, want {want}")
    quoted = list(citations("See `#1413 then did` for the form.", DEFAULT_REPO))
    linked = list(citations("[#7](https://github.com/o/r/pull/7) did it.", DEFAULT_REPO))
    if quoted or [(r, n) for _, r, n in linked] != [("o/r", 7)]:
        bad += 1
        print(f"SELF-TEST FAIL: extraction quoted={quoted} linked={linked}")
    total = len(SELF_TEST_CASES) + 2
    print(f"self-test: {total - bad} of {total} cases passed")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--root", default=".")
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument(
        "--self", dest="self_number", type=int, default=None,
        help="this PR's number; defaults to the one in GITHUB_REF (refs/pull/N/merge)",
    )
    ap.add_argument("--states-file", help="JSON {'owner/repo#N': state}; skips the API")
    ap.add_argument("--all", action="store_true",
                    help="read every tracked prose file for hedges that have expired")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()

    if os.environ.get("PR_BODY_TOKEN") and not os.environ.get("GH_TOKEN"):
        os.environ["GH_TOKEN"] = os.environ["PR_BODY_TOKEN"]
    if args.self_number is None:
        ref = re.fullmatch(r"refs/pull/(\d+)/merge", os.environ.get("GITHUB_REF", ""))
        args.self_number = int(ref.group(1)) if ref else None
    root = Path(args.root).resolve()
    states = json.loads(Path(args.states_file).read_text(encoding="utf-8")) if args.states_file else None
    if args.all:
        return check_all(root, args.repo, states)
    if args.self_number is not None:
        for rel, line, sentence, repo, number in open_claims(root, args.repo):
            if (repo.lower(), number) == (args.repo.lower(), args.self_number):
                print(f"::warning file={rel},line={line}::expires-on-merge: merging "
                      f"this PR makes this false, so update it here -- {sentence[:140]}")
    try:
        added = load_added_lines()(root, args.base)
    except subprocess.CalledProcessError as exc:
        print(f"::warning::check-pr-citations: git diff against {args.base} "
              f"failed, so nothing was examined: {(exc.stderr or '').strip()}")
        return 0
    cache: dict[str, str] = {}

    def state_of(repo: str, number: int) -> str:
        key = f"{repo}#{number}"
        if key not in cache:
            cache[key] = (states.get(key, "error") if states is not None
                          else live_state(repo, number))
        return cache[key]

    examined = resolved = skipped_self = 0
    looked_up: set[tuple[str, int]] = set()
    findings: list[tuple[str, int, str, str, str]] = []
    missing: list[tuple[str, int, str]] = []
    errors: list[str] = []
    for rel, lines in sorted(added.items()):
        for first, paragraph in prose_paragraphs(root, rel, lines):
            for repo, number in sorted(cited_numbers(paragraph, args.repo)):
                looked_up.add((repo, number))
                state = state_of(repo, number)
                if state == "missing":
                    missing.append((rel, first, f"{repo}#{number}"))
                elif state == "error":
                    errors.append(f"{repo}#{number}")
            for sentence, repo, number in citations(paragraph, args.repo):
                if repo == args.repo and number == args.self_number:
                    skipped_self += 1
                    continue
                examined += 1
                key = f"{repo}#{number}"
                state = state_of(repo, number)
                if state == "error":
                    errors.append(key)
                    continue
                resolved += 1
                kind = classify(sentence, state)
                if kind:
                    findings.append((rel, first, kind, key, sentence))
    for rel, line, kind, key, sentence in findings:
        print(f"::warning file={rel},line={line}::{kind}: {key} -- {sentence[:140]}")
    for rel, line, key in missing:
        print(f"::error file={rel},line={line}::missing: {key} does not exist. Cite the "
              "number that filing returned, or put an example number in backticks.")
    unresolved = sorted(set(errors))
    print(f"{examined} citations examined, {resolved} resolved, "
          f"{len(findings)} flagged ({skipped_self} self-citations skipped, "
          f"{len(unresolved)} unresolved{': ' + ', '.join(unresolved) if unresolved else ''}), "
          f"{len(looked_up)} numbers looked up, {len(missing)} cited that do not exist.")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
