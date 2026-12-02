#!/usr/bin/env python3
"""Check that a notes-repo PR description links every changed section.

A PR in a notes repo links, in its description, the start of every section of
its PR preview that the diff changes (Ezra, 2026-12-01, ai-config#6291; rule
in shared/workflow/check-the-renders.md). This script derives those links from
the diff and the head's source, with includes expanded so a subfile maps to
its page, and reports the ones the description lacks.

Usage:

    # Check an open PR through the REST API (cloud and local alike)
    python3 scripts/check-pr-section-links.py 3504 -R Morrison-Lab/lds

    # Print the links to paste into the description
    python3 scripts/check-pr-section-links.py 3504 -R Morrison-Lab/lds --print

    # Before the PR exists: from a checkout, against a base ref
    python3 scripts/check-pr-section-links.py --repo-dir ../lds --base origin/main --print

A body line `section-links: exempt - <reason>` waives the check, for a PR whose
preview cannot show its change. A PR opened before the rule took effect
(section_links.RULE_START) is reported but passes. A repository outside the
notes set passes.

Exit codes: 0 every changed section is linked (or nothing owes a link, or the
PR is exempt); 1 links are missing; 2 called wrong, or a fetch failed.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import section_links as sl  # noqa: E402

USAGE_EXIT = 2


def _local(args) -> int:
    root = Path(args.repo_dir).resolve()
    proc = subprocess.run(
        ["git", "-C", str(root), "diff", "--unified=0", f"{args.base}...HEAD"],
        capture_output=True, text=True)
    if proc.returncode != 0:
        print(f"git diff failed: {proc.stderr.strip()}", file=sys.stderr)
        return USAGE_EXIT
    changed = {path: sl.changed_new_lines(patch)
               for path, patch in sl.split_git_diff(proc.stdout).items()}
    names = subprocess.run(
        ["git", "-C", str(root), "diff", "--diff-filter=A", "--name-only", "-z", f"{args.base}...HEAD"],
        capture_output=True, text=True)
    if names.returncode != 0:
        print(f"git diff --name-only failed: {names.stderr.strip()}", file=sys.stderr)
        return USAGE_EXIT
    added = {name for name in names.stdout.split("\0") if name}
    reqs, notes = sl.requirements(root, changed, added)
    site = sl.site_url(args.repo or f"Morrison-Lab/{root.name}")
    number = args.pr or "<N>"
    for note in notes:
        print(f"NOTE: {note}", file=sys.stderr)
    if args.print or not args.body_file:
        print(sl.markdown_list(reqs, site, number))
        return 0
    body = Path(args.body_file).read_text(encoding="utf-8")
    return _report(reqs, sl.missing(reqs, body, number, site), site, number, sl.exempt_reason(body))


def _report(reqs, gaps, site, number, exempt) -> int:
    if not reqs:
        print("No changed line is on a rendered page, so no section link is owed.")
        return 0
    if not gaps:
        print(f"All {len(reqs)} changed section(s) are linked in the description.")
        return 0
    if exempt:
        print(f"{len(gaps)} of {len(reqs)} changed section(s) unlinked; not blocking, since {exempt}. Suggested:")
        print(sl.markdown_list(gaps, site, number))
        return 0
    print(f"The description links {len(reqs) - len(gaps)} of {len(reqs)} changed section(s). Add:")
    print(sl.markdown_list(gaps, site, number))
    return 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("pr", nargs="?", help="PR number")
    p.add_argument("-R", "--repo", help="OWNER/REPO")
    p.add_argument("--print", action="store_true", help="print the links instead of checking the body")
    p.add_argument("--repo-dir", help="read a local checkout instead of the API")
    p.add_argument("--base", default="origin/main", help="base ref for --repo-dir (default origin/main)")
    p.add_argument("--body-file", help="with --repo-dir, the description to check")
    args = p.parse_args(argv)

    if args.repo_dir:
        return _local(args)
    if not (args.pr and args.repo):
        p.print_usage(sys.stderr)
        print("Give a PR number and -R OWNER/REPO, or --repo-dir.", file=sys.stderr)
        return USAGE_EXIT
    if not sl.is_notes_repo(args.repo):
        print(f"{args.repo} is not a notes repo, so no section link is owed.")
        return 0
    try:
        reqs, gaps, notes, site, exempt = sl.check_pr(args.repo, args.pr)
    except sl.SectionLinksError as exc:
        print(f"Could not derive the section links: {exc}", file=sys.stderr)
        return USAGE_EXIT
    for note in notes:
        print(f"NOTE: {note}")
    if args.print:
        print(sl.markdown_list(reqs, site, args.pr))
        return 0
    return _report(reqs, gaps, site, args.pr, exempt)


if __name__ == "__main__":
    sys.exit(main())
