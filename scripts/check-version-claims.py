#!/usr/bin/env python3
"""Look up each version that a review says does not exist or is not the latest.

A reviewer's knowledge ends at its training cutoff, so a newer release looks
invented to it (ai-config#5911). Run this on a review before you post it, or on
one you received before you act on it.

The script reads a line only when it holds both of these:

* a version in a code span, in one of three forms:
  `owner/repo@v4` (a Git tag or branch on GitHub), `name==1.2.3` (PyPI), or
  `name@1.2.3` and `@scope/name@1.2.3` (npm);
* words that deny that version: "does not exist", "was never published", "is
  outdated", "is not the latest" and the like right after the code span, or "no
  such version as" right before it.

A denial of anything else on the line is not read, so "in `acme/tool@v4`, the
`token` input does not exist" looks nothing up. The denial must also end its
clause: "`tool==1.2` does not exist in the lockfile" or "... before 2020" says
something narrower, which no registry can refute.

It looks each denied version up and prints one of these:

* REFUTED: the version exists, or is the newest one. Drop the finding.
* CONFIRMED: quote the printed answer in the finding.
* UNKNOWN: the lookup failed, so look it up another way.

A claim written any other way is not read, so a clean run does not say that a
review denies no version. Look those up by hand, a model id included.
The pattern comes from `suppressions.json` in
https://github.com/tag1consulting/claude-comprehensive-review (MIT).

Usage:
    python3 scripts/check-version-claims.py REPORT

Exits 1 when a lookup refutes a claim, and 2 when it cannot read the report or
a lookup fails.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TIMEOUT_SECONDS = 30

VERSION = r"v?\d[\w.+-]*"
SPAN = (
    r"(?P<span>`(?:"
    rf"(?P<repo>[\w-]+/[\w.-]+)(?:/[\w./-]+)?@(?P<tag>{VERSION})"
    rf"|(?P<pypi>[\w.-]+)==(?P<release>{VERSION})"
    rf"|(?P<npm>(?:@[\w.-]+/)?[\w.-]+)@(?P<package>{VERSION})"
    r")`)")
ABSENT = (
    r"(?:do(?:es)?|did)\s*(?:not|n't)\s+(?:yet\s+)?exist"
    r"|non-?existent"
    r"|no\s+such\s+(?:version|release|tag)"
    r"|not\s+a\s+(?:real|valid|published)\s+(?:version|release|tag)"
    r"|(?:not|never)\s+(?:been\s+)?(?:released|published)")
STALE = (
    r"not\s+the\s+(?:latest|newest)|not\s+the\s+current\s+(?:version|release|tag)"
    r"|out-?dated")
# What may follow a denial: a noun, "yet", and then the end of the clause.
CLAUSE_END = (
    r"(?:\s+(?:version|release|tag|one|yet))*"
    r"(?=\s*(?:$|[^\w\s`(]|(?:and|but|so)\b))")
DENIALS = (
    re.compile(
        rf"{SPAN}:?(?:\s+(?:version|release|tag|is|was|has))*\s+"
        rf"(?:(?P<absent>{ABSENT})|{STALE})\b{CLAUSE_END}", re.I),
    re.compile(
        rf"\b(?P<absent>no\s+such\s+(?:version|release|tag))\s+(?:as\s+)?{SPAN}", re.I),
)
RELEASE = re.compile(r"v?(\d+(?:\.\d+)*)")


class LookupFailed(Exception):
    """The registry gave no usable answer."""


def newest(names) -> str:
    """The highest plain version number among names, or "" when there is none."""
    releases = [name for name in names if RELEASE.fullmatch(name)]
    return max(releases, default="", key=lambda name: [
        int(part) for part in RELEASE.fullmatch(name)[1].split(".")])


def fetch_json(url: str) -> dict | None:
    """The JSON at url, or None when the registry has no such page."""
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise LookupFailed(f"{url}: {error}") from error
    except (OSError, ValueError) as error:
        raise LookupFailed(f"{url}: {error}") from error


def github_versions(repo: str) -> tuple[dict[str, str], str]:
    """Each tag and branch with its commit, and the newest tag."""
    url = f"https://github.com/{repo}"
    try:
        listed = subprocess.run(
            ["git", "-c", "credential.helper=", "ls-remote", "--tags", "--heads", url],
            capture_output=True, check=True, encoding="utf-8", errors="replace",
            timeout=TIMEOUT_SECONDS, env=os.environ | {"GIT_TERMINAL_PROMPT": "0"}).stdout
    except subprocess.CalledProcessError as error:
        raise LookupFailed(f"{url}: {error.stderr.strip()}") from error
    except (OSError, subprocess.TimeoutExpired) as error:
        raise LookupFailed(f"{url}: {error}") from error
    commits, tags = {}, set()
    for line in listed.splitlines():
        commit, ref = line.split("\t", 1)
        kind, name = ref.removeprefix("refs/").split("/", 1)
        # `^{}` is the commit an annotated tag points at. It follows the tag.
        name = name.removesuffix("^{}")
        commits[name] = commit
        if kind == "tags":
            tags.add(name)
    return commits, newest(tags)


def pypi_versions(name: str) -> tuple[dict[str, str], str]:
    page = fetch_json(f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json") or {}
    return {version: version for version in page.get("releases", {})}, \
        page.get("info", {}).get("version", "")


def npm_versions(name: str) -> tuple[dict[str, str], str]:
    page = fetch_json(f"https://registry.npmjs.org/{urllib.parse.quote(name, safe='@')}") or {}
    return {version: version for version in page.get("versions", {})}, \
        page.get("dist-tags", {}).get("latest", "")


def look_up(claim: re.Match) -> tuple[str, dict[str, str], str]:
    """The cited version, every version its registry lists, and the newest."""
    if claim["repo"]:
        return claim["tag"], *github_versions(claim["repo"])
    if claim["pypi"]:
        return claim["release"], *pypi_versions(claim["pypi"])
    return claim["package"], *npm_versions(claim["npm"])


def judge(claim: re.Match, says_absent: bool) -> tuple[str, str]:
    """The verdict on one denied version, and the registry's answer."""
    try:
        version, listed, latest = look_up(claim)
    except LookupFailed as error:
        return "UNKNOWN", str(error)
    except (AttributeError, TypeError, ValueError) as error:
        # A crash would exit 1, which reads as "refuted".
        return "UNKNOWN", f"the registry's answer has an unexpected shape: {error}"
    if version not in listed:
        return "CONFIRMED", f"not listed; the newest is {latest or 'unknown'}"
    if says_absent:
        return "REFUTED", f"it exists; the newest is {latest or 'unknown'}"
    if not latest:
        return "UNKNOWN", "it exists, but the registry names no newest version"
    # A moving tag such as v4 is the newest when it points at the newest release.
    if listed[version] == listed.get(latest):
        return "REFUTED", f"it is the newest version ({latest})"
    return "CONFIRMED", f"the newest is {latest}"


def denied(line: str) -> list[re.Match]:
    """Each denial of a version on the line; group "absent" holds "does not exist"."""
    claims = [claim for pattern in DENIALS for claim in pattern.finditer(line)]
    # "No such version as X does not exist" matches both patterns.
    return list({claim.start("span"): claim for claim in claims}.values())


def check(report: str):
    """Yield (line number, code span, verdict, answer) for each denied version."""
    for number, line in enumerate(report.splitlines(), start=1):
        for claim in denied(line):
            yield number, claim["span"], *judge(claim, bool(claim["absent"]))


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        report = args.report.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        print(f"check-version-claims: cannot read the report: {error}")
        return 2
    verdicts = []
    for number, span, verdict, answer in check(report):
        verdicts.append(verdict)
        print(f"{args.report}:{number}: {verdict} {span}: {answer}")
    print(f"looked up {len(verdicts)} denied version(s): "
          f"{verdicts.count('REFUTED')} refuted, {verdicts.count('UNKNOWN')} unknown")
    if "REFUTED" in verdicts:
        return 1
    return 2 if "UNKNOWN" in verdicts else 0


if __name__ == "__main__":
    sys.exit(main())
