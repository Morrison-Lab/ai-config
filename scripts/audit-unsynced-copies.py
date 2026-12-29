#!/usr/bin/env python3
"""List the files that two or more lab repositories hold with no sync route.

The audit half of ai-config#6964 (Ezra, 2026-12-20: "should we make it a rule
to never hand-sync files?"). gha's `check-synced-files` stops an edit to a copy
that the shared-file sync already maintains. This finds the copies that no sync
maintains, which is how the Racket engine and `watch-callouts.lua` drifted.

It reads each repository's file list and its sync manifest
(`.github/site-scaffolding.json`), and groups the files by path. A path is
listed when at least two repositories hold a copy that their manifest does not
name, not counting the file's home when some manifest names one.

It reads only code and style files (`SUFFIXES`), and skips:

  - `_extensions/`, which `quarto add` and the weekly sync maintain;
  - `.github/workflows/`, whose files are thin callers of gha's workflows, the
    form that `shared/principles/dont-copy-decompose.md` asks for;
  - files under `MIN_BYTES`, which are stubs.

Two files can share a path and nothing else, so read the pair before you act on
a row whose copies all differ. A renamed copy is not found.

Usage:
  python3 scripts/audit-unsynced-copies.py [REPO ...]

With no arguments it reads the repositories in macros' `data/consumers.csv`.
Each line gives the number of repositories, the number of distinct versions,
the path, the home when a manifest names one, and the repositories.

It exits 0 when it read every repository, and 2 when it could not, since a
short list from a partial read is not a clean one. The rows themselves are a
reading list, not a failure.
"""
import argparse
import csv
import json
import os
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

OWNER = "Morrison-Lab"
MANIFEST = ".github/site-scaffolding.json"
CONSUMERS = f"repos/{OWNER}/macros/contents/data/consumers.csv"
SUFFIXES = (".R", ".css", ".html", ".jl", ".js", ".lua", ".mjs", ".py", ".rkt", ".scss", ".sh")
SKIP = ("_extensions/", ".github/workflows/")
MIN_BYTES = 400


def fetch(path):
    """The body of a GitHub API path, raw for a file, or None when it cannot be read."""
    done = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github.raw+json", path],
                          capture_output=True, encoding="utf-8")
    if done.returncode == 0:
        return done.stdout
    if "HTTP 404" not in done.stderr:
        print(f"could not read {path}: {done.stderr.strip()[:200]}", file=sys.stderr)
    return None


def read_repo(repo):
    """A repository's `{path: blob sha}` and its manifest's records, or None when unread."""
    raw = fetch(f"repos/{OWNER}/{repo}/git/trees/HEAD?recursive=1")
    tree = json.loads(raw) if raw else {"truncated": True}
    if tree["truncated"]:
        return None
    blobs = {e["path"]: e["sha"] for e in tree["tree"]
             if e["type"] == "blob" and e["size"] >= MIN_BYTES
             and e["path"].endswith(SUFFIXES) and not e["path"].startswith(SKIP)}
    if MANIFEST not in {e["path"] for e in tree["tree"]}:
        return blobs, []
    manifest = fetch(f"repos/{OWNER}/{repo}/contents/{MANIFEST}")
    return None if manifest is None else (blobs, json.loads(manifest)["files"])


def unsynced(repos):
    """`(path, home, {repository: blob sha})` for each path held twice with no route."""
    homes = {}
    held = defaultdict(dict)
    for repo, (blobs, records) in repos.items():
        # An older manifest names no source repository: its one source is qwt.
        homes.update({r["path"]: r.get("source_repo", f"{OWNER}/qwt").split("/")[1] for r in records})
        received = {r["path"] for r in records}
        for path, sha in blobs.items():
            if path not in received:
                held[path][repo] = sha
    rows = []
    for path, copies in held.items():
        home = homes.get(path)
        copies.pop(home, None)
        if len(copies) >= 2:
            rows.append((path, home, copies))
    return sorted(rows, key=lambda row: (-len(row[2]), row[0]))


def default_repos():
    """The repositories that macros' list of consumers names."""
    raw = fetch(CONSUMERS)
    if raw is None:
        sys.exit(2)
    return [row["repository"].split("/")[1] for row in csv.DictReader(raw.splitlines())]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repos", nargs="*", metavar="REPO")
    names = parser.parse_args(argv).repos or default_repos()
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        read = dict(zip(names, pool.map(read_repo, names)))
    unread = [name for name, found in read.items() if found is None]
    rows = unsynced({name: found for name, found in read.items() if found is not None})
    for path, home, copies in rows:
        versions = len(set(copies.values()))
        source = f" (home: {home})" if home else ""
        print(f"{len(copies)} repos, {versions} version(s): {path}{source}: {' '.join(sorted(copies))}")
    print(f"{len(rows)} path(s) held by two or more of {len(names) - len(unread)} repositories with no sync route.")
    if unread:
        print(f"Not read: {' '.join(unread)}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
