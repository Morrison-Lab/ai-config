#!/usr/bin/env python3
"""List links into a lab notes site whose target has moved to another page (ai-config#7477).

When a site splits or dissolves a page, links in other repositories keep naming
the old page. A site that publishes `anchor-index.json` says which page holds
each id now, so this script compares every
`https://morrison-lab.github.io/<site>/<page>.html#<id>` link in the tracked
files of a repository with that index.

It reports, one per line:
  moved     the id is on another page now, which the line names
  gone      no page holds the id, or several do, so a person must choose
  no page   the site no longer has the page, or keeps it only as a redirect
With `--page PAGE`, also:
  whole     a link to PAGE with no id, which may mean a section that moved

With `--base REF` in place of `--site`, it reads only the lines added since REF,
and checks their links to every lab site (ai-config#6391). A link built from
the path of a file that another page includes is the usual `no page`. A site
with no index is judged by its pages alone. Files named `test_*` or `test-*`
are left out, since their links are made up.

It reads the published site, so run it after the site's own change has
deployed. Without `--base` it is not a CI step: a page can move on the site
while a pull request here is open. It exits 1 when it reports something, and 2
when it cannot read a site. With `--base`, a site it cannot reach is named and
passed over, so an outage does not fail a pull request.

    python3 scripts/check-site-links.py --site psw --page chapters/notation.html
    python3 scripts/check-site-links.py --base origin/main
"""
import argparse
import collections
import html
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "lib"))
from one_repo import added_lines  # noqa: E402

BASE = "https://morrison-lab.github.io"
LINK = re.compile(
    r"https?://morrison-lab\.github\.io/([\w-]+)/(?!pr-preview/)([\w./-]*)(?:#([\w:.-]*[\w-]))?",
    re.I)


def fetch(url):
    """The text at URL, or None when the site answers that there is no such page."""
    try:
        with urllib.request.urlopen(url, timeout=60) as reply:
            return reply.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def links(text, site):
    """`(line, page, id or '')` for each link in TEXT to a page of SITE."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        for name, page, ident in LINK.findall(line):
            if name.lower() != site:
                continue
            # A sentence can end right after the address.
            page = page.rstrip(".") or "index.html"
            if page.endswith(".html") and not page.endswith("-slides.html"):
                found.append((number, page, ident))
    return found


def judge(page, ident, index, read_page):
    """`(kind, note)` for a link that needs a person or an edit, else None.

    INDEX is None for a site that publishes none.
    READ_PAGE returns a page's HTML. The index leaves out an id that several
    pages hold, so an id it lacks is looked up on the linked page itself."""
    if index is None:
        text = read_page(page)
        if text is None:
            return "no page", "the site has no such page"
        if ident and f'id="{html.escape(ident)}"' not in text:
            return "gone", "the page does not hold this id"
        return None
    if ident:
        holder = index["ids"].get(ident)
        if holder == page:
            return None
        if holder:
            return "moved", f"now {holder}#{ident}"
    if index["pages"].get(page, "Redirect") == "Redirect" and page != "index.html":
        return "no page", "the site has no such page, or only a redirect"
    if ident and f'id="{html.escape(ident)}"' not in (read_page(page) or ""):
        return "gone", "no page holds this id, or several do"
    return None


def scan(files, site, index, read_page, whole=()):
    """One `(path, line, kind, target, note)` per link that needs attention."""
    found = []
    for path, text in files:
        for number, page, ident in links(text, site):
            verdict = judge(page, ident, index, read_page)
            if not verdict and not ident and page in whole:
                verdict = "whole", "no id: check that its section is still on this page"
            if verdict:
                target = page + (f"#{ident}" if ident else "")
                found.append((path, number, verdict[0], target, verdict[1]))
    return found


def tracked_files(root):
    """`(path, text)` of each tracked file under ROOT that holds a lab site link."""
    done = subprocess.run(
        ["git", "-C", root, "grep", "-lIiz", "morrison-lab.github.io/"],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode > 1:
        raise OSError(done.stderr.strip())
    for path in filter(None, done.stdout.split("\0")):
        with open(os.path.join(root, path), encoding="utf-8", errors="replace") as handle:
            yield path, handle.read()


def page_reader(site):
    """A function that fetches each page of SITE once."""
    pages = {}

    def read_page(page):
        if page not in pages:
            pages[page] = fetch(f"{BASE}/{site}/{page}")
        return pages[page]

    return read_page


def added_text(files, root, base):
    """FILES with every line blanked that was there at BASE, and test files left out."""
    for path, text in files:
        if re.match(r"test[-_]", os.path.basename(path)):
            continue
        added = added_lines(root, base, path)
        yield path, "\n".join(line if number in added else ""
                              for number, line in enumerate(text.splitlines(), 1))


def check_added(root, base):
    """Check the links to any lab site on the lines added since BASE."""
    done = subprocess.run(["git", "-C", root, "merge-base", base, "HEAD"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        print(f"check-site-links: no merge base with {base}: {done.stderr.strip()}", file=sys.stderr)
        return 2
    files = list(added_text(tracked_files(root), root, done.stdout.strip()))
    sites = sorted({name.lower() for _, text in files for name, _, _ in LINK.findall(text)})
    found, total = [], 0
    for site in sites:
        try:
            index = json.loads(fetch(f"{BASE}/{site}/anchor-index.json") or "null")
            if not (isinstance(index, dict) and index.get("ids") and index.get("pages")):
                index = None
            found += [(site, *item) for item in scan(files, site, index, page_reader(site))]
        except (OSError, ValueError) as error:
            print(f"Not examined: links to {site} ({error}).")
            continue
        total += sum(len(links(text, site)) for _, text in files)
    for site, path, number, kind, target, note in found:
        print(f"{path}:{number}: {kind}: {site}/{target} ({note})")
    print(f"Examined {total} added link(s) to {len(sites)} lab site(s): "
          f"{len(found) or 'none'} to fix.")
    return 1 if found else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--site", help="the site's repository name, such as psw")
    what.add_argument("--base", help="check links to every site on lines added since this ref")
    parser.add_argument("--root", default=".", help="the repository to read (default: .)")
    parser.add_argument("--page", action="append", default=[],
                        help="also list links to this page that name no id (repeatable)")
    args = parser.parse_args(argv)
    if args.base:
        return check_added(args.root, args.base)
    site = args.site.lower()
    try:
        index = json.loads(fetch(f"{BASE}/{site}/anchor-index.json") or "null")
        if not (isinstance(index, dict)
                and all(index.get(key) and isinstance(index[key], dict) for key in ("ids", "pages"))):
            raise ValueError("the site publishes no anchor-index.json with ids and pages")
        files = list(tracked_files(args.root))
        found = scan(files, site, index, page_reader(site), args.page)
    except (OSError, ValueError) as error:
        print(f"check-site-links: {site}: {error}", file=sys.stderr)
        return 2
    for path, number, kind, target, note in found:
        print(f"{path}:{number}: {kind}: {target} ({note})")
    total = sum(len(links(text, site)) for _, text in files)
    kinds = collections.Counter(kind for _, _, kind, _, _ in found)
    print(f"Examined {total} link(s) to {site} in {len(files)} file(s): "
          + (", ".join(f"{n} {kind}" for kind, n in kinds.items()) or "all current") + ".")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
