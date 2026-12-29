#!/usr/bin/env python3
"""List the files that several lab repositories hold and at least one keeps without a sync.

The audit half of ai-config#6964 (Ezra, 2026-12-20: "should we make it a rule
to never hand-sync files?"). gha's `check-synced-files` stops an edit to a copy
that the shared-file sync already maintains. This finds the copies that no sync
maintains, which is how the Racket engine and `watch-callouts.lua` drifted.

It reads each repository's file list and its sync manifest
(`.github/site-scaffolding.json`), and groups the files by path. A path is
listed when at least two repositories hold a copy that their manifest does not
name. When some repository's manifest names the path, the file has a home and a
sync already, so one other repository that holds it unsynced is enough.

It reads only code and style files (`SUFFIXES`), and skips:

  - `_extensions/`, which `quarto add` and the weekly sync maintain;
  - `vendor/`, `node_modules/` and `shared/vendored/`, which other tools and
    gha's fragment sync write, as in `hooks/no-cross-repo-copy.py`;
  - `.github/workflows/`, whose files are thin callers of gha's workflows, the
    form that `shared/principles/dont-copy-decompose.md` asks for;
  - files under `MIN_BYTES`, which are stubs.

Two files can share a path and nothing else, so read the pair before you act on
a row whose copies all differ. A renamed copy is not found.

Usage:
  python3 scripts/audit-unsynced-copies.py [REPO ...]

With no arguments it reads the repositories in macros' `data/consumers.csv`.
Each line gives the number of repositories with an unsynced copy, the number of
distinct versions among them, the path, the home when a manifest names one, and
the repositories.

It exits 0 when it read every repository, and 2 when it could not or had none
to read, since a short list from a partial read is not a clean one. The rows
themselves are a reading list, not a failure.
"""
import argparse
import csv
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

OWNER = "Morrison-Lab"
MANIFEST = ".github/site-scaffolding.json"
CONSUMERS = f"repos/{OWNER}/macros/contents/data/consumers.csv"
SUFFIXES = (".R", ".css", ".html", ".jl", ".js", ".lua", ".mjs", ".py", ".rkt", ".scss", ".sh")
SKIP = re.compile(r"^\.github/workflows/|(?:^|/)(?:_extensions|vendor|node_modules|shared/vendored)/")
MIN_BYTES = 400
TIMEOUT_SECONDS = 60


def fetch(path):
    """The body of a GitHub API path, raw for a file, or None when it cannot be read."""
    try:
        done = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github.raw+json", path],
                              capture_output=True, encoding="utf-8", timeout=TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        print(f"could not read {path}: no answer in {TIMEOUT_SECONDS} seconds", file=sys.stderr)
        return None
    if done.returncode == 0:
        return done.stdout
    if "HTTP 404" not in done.stderr:
        print(f"could not read {path}: {done.stderr.strip()[:200]}", file=sys.stderr)
    return None


def home_of(record):
    """The repository that a manifest record's file comes from."""
    # An older manifest names no source repository: its one source is qwt.
    return (record.get("source_repo") or f"{OWNER}/qwt").rpartition("/")[2]


def read_repo(repo):
    """A repository's `{path: blob sha}` and its manifest's `{path: home}`, or None when unread."""
    try:
        return parse_repo(repo)
    except (OSError, ValueError, LookupError, TypeError, AttributeError) as err:
        print(f"could not read {repo}: {type(err).__name__}: {err}", file=sys.stderr)
        return None


def parse_repo(repo):
    """What `read_repo` returns, or an error when GitHub's answer or the manifest is malformed."""
    raw = fetch(f"repos/{OWNER}/{repo}/git/trees/HEAD?recursive=1")
    tree = json.loads(raw) if raw else {"truncated": True}
    if tree["truncated"]:
        return None
    blobs = {e["path"]: e["sha"] for e in tree["tree"]
             if e["type"] == "blob" and e["size"] >= MIN_BYTES
             and e["path"].endswith(SUFFIXES) and not SKIP.search(e["path"])}
    if MANIFEST not in {e["path"] for e in tree["tree"]}:
        return blobs, {}
    manifest = fetch(f"repos/{OWNER}/{repo}/contents/{MANIFEST}")
    if manifest is None:
        return None
    return blobs, {r["path"]: home_of(r) for r in json.loads(manifest)["files"]}


def unsynced(repos):
    """`(path, homes, {repository: blob sha})` for each path with a copy that has no route."""
    homes = defaultdict(set)
    held = defaultdict(dict)
    for repo, (blobs, received) in repos.items():
        for path, home in received.items():
            homes[path].add(home)
        for path, sha in blobs.items():
            if path not in received:
                held[path][repo] = sha
    rows = []
    for path, found in held.items():
        known = homes.get(path, set())
        copies = {repo: sha for repo, sha in found.items() if repo not in known}
        if len(copies) >= (1 if known else 2):
            rows.append((path, sorted(known), copies))
    return sorted(rows, key=lambda row: (-len(row[2]), row[0]))


def default_repos():
    """The repositories that macros' list of consumers names, none when it cannot be read."""
    try:
        rows = csv.DictReader((fetch(CONSUMERS) or "").splitlines())
        return [row["repository"].rpartition("/")[2] for row in rows if row["repository"]]
    except (OSError, ValueError, LookupError, csv.Error) as err:
        print(f"could not read {CONSUMERS}: {type(err).__name__}: {err}", file=sys.stderr)
        return []


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repos", nargs="*", metavar="REPO")
    names = list(dict.fromkeys(parser.parse_args(argv).repos or default_repos()))
    if not names:
        print("Read no repository: the list of consumers is empty or unreadable.")
        return 2
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        read = dict(zip(names, pool.map(read_repo, names)))
    unread = [name for name, found in read.items() if found is None]
    rows = unsynced({name: found for name, found in read.items() if found is not None})
    for path, homes, copies in rows:
        versions = len(set(copies.values()))
        source = f" (home: {', '.join(homes)})" if homes else ""
        print(f"{len(copies)} repos, {versions} version(s): {path}{source}: {' '.join(sorted(copies))}")
    print(f"{len(rows)} path(s) with copies that no sync maintains, in {len(names) - len(unread)} repositories read.")
    if unread:
        print(f"Not read: {' '.join(unread)}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
