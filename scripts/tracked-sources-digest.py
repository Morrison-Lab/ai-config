#!/usr/bin/env python3
"""Print a Markdown digest of new commits in tracked outside repositories.

ai-config#2231, #2067.  Lists the commits since each `github` row's `baseline`
(or the state marker of the `--previous` digest) and the manual rows.  A source that
cannot be read is named in the digest and in a warning, and keeps its starting point, so
it neither stops the others nor passes as quiet.  An input error, or no readable source
at all, exits 2.
"""

import argparse
import csv
import http.client
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = re.compile(r"<!-- tracked-sources-state: (\{.*\}) -->")
SHA = re.compile(r"[0-9a-f]{40}")


class DigestError(Exception):
    """An input or API error: for one source it is reported, for the run it exits 2."""


class NotFound(DigestError):
    """The API answered 404: the repository, branch or starting commit is gone."""


def http_fetch(api: str, token: str):
    def fetch(path: str) -> dict:
        req = urllib.request.Request(api.rstrip("/") + path)
        req.add_header("Accept", "application/vnd.github+json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        # OSError covers URLError and a timeout while reading the response.
        except (OSError, http.client.HTTPException, ValueError) as exc:
            kind = NotFound if getattr(exc, "code", None) == 404 else DigestError
            raise kind(f"GET {path} failed: {exc}") from exc
    return fetch


def footer_state(text: str) -> dict | None:
    """The state in a digest body's footer, its last non-blank line; a marker anywhere else
    could only come from outside text.  None when that line is not a marker."""
    lines = text.rstrip().splitlines()
    match = STATE.fullmatch(lines[-1].strip()) if lines else None
    # The pattern's braces make any valid JSON here an object.
    return json.loads(match[1]) if match else None


def read_sources(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for n, row in enumerate(rows, start=2):
        if None in row or None in row.values():
            raise DigestError(f"{path}:{n}: a row needs exactly the header's fields")
        if row["kind"] == "github" and not (row["branch"] and SHA.fullmatch(row["baseline"])):
            raise DigestError(f"{path}:{n}: a github row needs a branch and a full-sha baseline")
        if row["fetch"] != ("api" if row["kind"] == "github" else "manual"):
            raise DigestError(f"{path}:{n}: a github row is fetched (api); mark others manual")
    return rows


MAX_SUBJECT = 200
MAX_BODY = 60000  # GitHub refuses an issue body over 65536 characters.


MAX_ERROR = 1000  # Two compare paths and their reasons fit.


def inert(subject: str, limit: int = MAX_SUBJECT) -> str:
    """Render an outside commit subject for a code span, where GitHub links no @mention: a
    backtick, which could end the span, becomes a quote, and "<!--" cannot start a marker.
    A long subject is cut to *limit* characters plus "..." (main checks the body against
    MAX_BODY)."""
    if len(subject) > limit:
        subject = subject[:limit] + "..."
    return subject.replace("`", "'").replace("<!--", "< !--")


def review(row: dict, base: str, fetch, max_subjects: int) -> dict:
    """The source's commits since *base*.  Raises one of SOURCE_ERRORS when it cannot be read."""
    repo = row["source"]
    head = fetch(f"/repos/{repo}/commits/{row['branch']}")["sha"]
    if not (isinstance(head, str) and SHA.fullmatch(head)):
        raise DigestError(f"the API returned a non-sha head for {repo}")
    out = {"repo": repo, "head": head, "count": 0, "moved": head != base}
    if head != base:
        cmp = fetch(f"/repos/{repo}/compare/{base}...{head}")
        # An empty commit message has no first line; show it as an empty subject.
        subjects = [(c["commit"]["message"].splitlines() or [""])[0] for c in cmp["commits"]]
        if not isinstance(cmp["ahead_by"], int):
            raise DigestError(f"the API returned a non-integer ahead_by for {repo}")
        out.update(count=cmp["ahead_by"], status=cmp["status"], url=cmp["html_url"],
                   subjects=subjects[-max_subjects:] if max_subjects else [])
    return out


# What one unreadable source can raise: a failed request, or a response of the wrong shape.
SOURCE_ERRORS = (DigestError, LookupError, TypeError, ValueError, AttributeError)


def review_or_error(row: dict, state: dict, fetch, max_subjects: int) -> dict:
    """review() from the last sifted head or, when that is not found, from the row's baseline:
    a force-push can delete the sifted head, and the baseline is the one a person can correct.
    Any other error may pass by itself, so it never restarts a source.  A source that could
    not be read carries `error` and keeps its starting point as its head."""
    baseline = row["baseline"]
    start = state.get(row["source"], baseline)
    errors = []
    for base in dict.fromkeys((start, baseline)):
        try:
            return {**review(row, base, fetch, max_subjects), "restarted": base != start}
        except SOURCE_ERRORS as exc:
            errors.append(" ".join(f"{type(exc).__name__}: {exc}".split()))
            if not isinstance(exc, NotFound):
                break
    return {"repo": row["source"], "head": start, "count": 0, "moved": False,
            "error": "; ".join(dict.fromkeys(errors))}


def digest(rows: list[dict], state: dict, fetch, max_subjects: int) -> tuple[str, int, int, list[dict]]:
    repos = [r for r in rows if r["kind"] == "github"]
    manual = [r for r in rows if r["kind"] != "github"]
    results = [review_or_error(r, state, fetch, max_subjects) for r in repos]
    unread = [r for r in results if "error" in r]
    if unread and len(unread) == len(results):
        raise DigestError("no source could be read: " + "; ".join(r["error"] for r in unread))
    total = sum(r["count"] for r in results)
    moved = [r for r in results if r["moved"]]
    restarted = [r["repo"] for r in results if r.get("restarted")]
    lines = ["New commits in `memories/tracked-sources.csv`. Sift them into issues for ideas worth "
             "adopting, then close this issue as completed.", "",
             f"Repositories examined: {len(results) - len(unread)} (moved: {len(moved)}, new commits: {total}). "
             f"Repositories not read: {len(unread)}. Manual sources listed: {len(manual)}.", ""]
    if unread:
        lines.append("### Not read")
        lines += [f"- {r['repo']}: `{inert(r['error'], MAX_ERROR)}`" for r in unread]
        lines += ["", "Each keeps its starting point, so a later digest lists what this one missed. "
                  "If the same error repeats, the repository may have moved or rewritten its history: "
                  "correct its row in `memories/tracked-sources.csv`.", ""]
    if restarted:
        lines += ["Compared from the CSV baseline, since the last sifted head is gone: "
                  + ", ".join(restarted) + ".", ""]
    # A head that moved back (status "behind") has no new commits but is still listed.
    for r in moved:
        lines.append(f"### [{r['repo']}]({r['url']}): {r['status']}, new commits: {r['count']}")
        lines += [f"- `{inert(s)}`" for s in r["subjects"]]
        if r["count"] > len(r["subjects"]):
            lines.append(f"- ... and {r['count'] - len(r['subjects'])} more; see the compare link.")
        lines.append("")
    if manual:
        lines.append("### Manual sources (not fetched)")
        lines += [f"- {m['source']} ({m['fetch']}): {m['note']}" for m in manual] + [""]
    new_state = json.dumps({r["repo"]: r["head"] for r in results}, sort_keys=True)
    lines.append(f"<!-- tracked-sources-state: {new_state} -->")
    return "\n".join(lines) + "\n", total, len(moved), unread


def main(argv: list[str] | None = None, fetch=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sources", type=Path, default=ROOT / "memories" / "tracked-sources.csv")
    ap.add_argument("--previous", type=Path, help="body of the previous digest issue")
    ap.add_argument("--api", default="https://api.github.com")
    ap.add_argument("--token-env", default="GH_TOKEN", help="variable holding the API token")
    ap.add_argument("--max-subjects", type=int, default=20)
    ap.add_argument("--footer", type=Path,
                    help="print the footer state of this digest body as sorted JSON (empty if none) and exit")
    ap.add_argument("--github-output", type=Path,
                    help="append new_commits=<n>, moved=<number of repositories> and "
                         "unread=<JSON list of repositories not read> to this file")
    args = ap.parse_args(argv)
    if args.max_subjects < 0:
        ap.error("--max-subjects must be 0 or more")
    try:
        if args.footer:
            found = footer_state(args.footer.read_text(encoding="utf-8"))
            print("" if found is None else json.dumps(found, sort_keys=True))
            return 0
        rows = read_sources(args.sources)
        state = footer_state(args.previous.read_text(encoding="utf-8")) if args.previous else {}
        if state is None:
            raise DigestError("the previous digest has no tracked-sources-state marker")
        bad = sorted(k for k, v in state.items() if not (isinstance(v, str) and SHA.fullmatch(v)))
        if bad:
            raise DigestError(f"the previous digest's state has a non-sha head for {bad}")
        fetch = fetch or http_fetch(args.api, os.environ.get(args.token_env, ""))
        text, total, moved, unread = digest(rows, state, fetch, args.max_subjects)
        if len(text) > MAX_BODY:
            raise DigestError(f"the digest is {len(text)} characters, over {MAX_BODY}; "
                              "lower --max-subjects")
        if args.github_output:
            with args.github_output.open("a", encoding="utf-8") as fh:
                fh.write(f"new_commits={total}\nmoved={moved}\n"
                         f"unread={json.dumps([r['repo'] for r in unread])}\n")
    except (DigestError, OSError, LookupError, TypeError, ValueError, AttributeError, csv.Error) as exc:
        # Besides DigestError and OSError: a CSV row of the wrong shape, bad JSON,
        # a file that is not UTF-8, or a CSV field over the parser's limit.
        print(f"tracked-sources-digest: {exc!r}", file=sys.stderr)
        return 2
    for r in unread:  # stderr, since stdout is the digest; Actions reads commands from both
        print(f"::warning::tracked-sources-digest: {r['repo']} was not read: {r['error']}", file=sys.stderr)
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
