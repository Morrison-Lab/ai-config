#!/usr/bin/env python3
"""Find where the lab's notes define a technical term (ai-config#7906).

Reads the published `anchor-index.json` of each notes site and lists the
definitions whose title or id holds every word of the term, each with its link.
When there is none, it lists the definitions that hold a longer word of the
term, since one of them may be the same thing under another name.
A regular plural matches its singular, and accents and capitals make no
difference. Try the singular of an irregular plural such as `indices`.

It sees only definition blocks (ids that start with `def-`) on published pages.
A term that a page explains in prose is not found, and neither is one on a site
that publishes no index. The sites it could not search are named. When an index
gives no titles, as rme's does, the titles are read from the pages.
The rule: shared/workflow/ask-it-yourself-first.md, "Check that the notes define
the term you use".

    python3 scripts/find-definition.py "plug-in estimator"
    python3 scripts/find-definition.py --site sds "standard error"

Exit 0 when a definition holds the whole term, 1 when none does, 2 when no site
could be searched.
"""
import argparse
import html
import http.client
import json
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from notes_repos import NOTES_REPOS, OLD_NAMES  # noqa: E402

BASE = "https://morrison-lab.github.io"
MAX_NEAR = 15
# A definition block's id, and the name in parentheses after its number.
TITLE = re.compile(r'<div id="(def-[^"]+)"[^>]*>\s*<p><span class="theorem-title"><strong>Definition [\d.]+ \((.*?)\)</strong>', re.S)


def forms(word):
    """WORD and what it is the regular plural of, if it is one: `analyses` gives `analysis` too."""
    if word.endswith("ies"):
        return {word, word[:-1], word[:-3] + "y"}
    if word.endswith("es"):
        return {word, word[:-1], word[:-2], word[:-2] + "is"}
    if word.endswith("s") and not word.endswith("ss"):
        return {word, word[:-1]}
    return {word}


def words(text):
    """The words of TEXT, in lower case and without accents."""
    plain = "".join(char for char in unicodedata.normalize("NFKD", text) if not unicodedata.combining(char))
    return set(re.findall(r"[a-z0-9]+", plain.lower()))


def all_forms(some_words):
    """The forms of every one of SOME_WORDS."""
    return set().union(*map(forms, some_words))


def get(url):
    """The text at URL."""
    with urllib.request.urlopen(url, timeout=30) as reply:
        return reply.read().decode("utf-8")


def page_titles(site, pages, fetch):
    """`{id: title}` read from PAGES of SITE, for an index that gives no titles."""
    titles = {}
    for page in pages:
        try:
            text = fetch(f"{BASE}/{site}/{page}")
        # No connection or an HTTP error, a cut-off reply, and a bad address or text that is not UTF-8.
        except (OSError, http.client.HTTPException, ValueError) as error:
            print(f"{site}/{page}: {str(error) or type(error).__name__}, so its definitions match by id only", file=sys.stderr)
            continue
        headings = TITLE.findall(text)
        if not headings:
            print(f"{site}/{page}: no titles found, so its definitions match by id only", file=sys.stderr)
        for ident, heading in headings:
            titles[ident] = html.unescape(re.sub(r"<[^>]+>", "", heading))
    return titles


def definitions(site, fetch=get):
    """`(title, link, forms of its words)` for each definition that SITE publishes."""
    index = json.loads(fetch(f"{BASE}/{site}/anchor-index.json"))
    # An id that several pages hold gives a list of pages.
    places = [(ident, page) for ident, held in index["ids"].items() if ident.startswith("def-")
              for page in ([held] if isinstance(held, str) else held)]
    if "xrefs" in index:
        titles = {ident: entry.get("title") for ident, entry in index["xrefs"].items()}
    else:
        titles = page_titles(site, sorted({page for _, page in places}), fetch)
    found = []
    for ident, page in places:
        slug = ident[len("def-"):]
        title = titles.get(ident) or slug
        found.append((title, f"{BASE}/{site}/{page}#{ident}", all_forms(words(title) | words(slug))))
    return found


def read(site, fetch=get):
    """`(definitions, '')` for SITE, or `(None, why not)`."""
    try:
        return definitions(site, fetch), ""
    except urllib.error.HTTPError as error:
        return None, "no index" if error.code == 404 else f"HTTP {error.code}"
    except (OSError, http.client.HTTPException, ValueError, KeyError, AttributeError, TypeError) as error:
        return None, f"{type(error).__name__}: {error}"


def search(term, found):
    """The definitions in FOUND that hold every word of TERM, and those that hold only some.

    The closest title comes first. A word of three letters or fewer, such as the
    "in" of "plug-in", brings in no partial match unless the term has no longer one.
    """
    wanted = words(term)
    telling = {word for word in wanted if len(word) > 3} or wanted
    whole, some = [], []
    for item in found:
        held = {word for word in wanted if forms(word) & item[2]}
        if held == wanted:
            whole.append((0, len(item[0]), item))
        elif held & telling:
            some.append((-len(held), len(item[0]), item))
    return [[ranked[2] for ranked in sorted(group, key=lambda ranked: ranked[:2])] for group in (whole, some)]


def show(items):
    """Print one line per definition."""
    for title, link, _ in items:
        print(f"  {title}: {link}")


def main(argv=None, fetch=get):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("term")
    parser.add_argument("--site", action="append", help="search only this site; repeat for more")
    args = parser.parse_args(argv)
    if not words(args.term):
        parser.error("the term holds no word")
    sites = args.site or sorted(NOTES_REPOS - set(OLD_NAMES))
    with ThreadPoolExecutor(8) as pool:
        results = dict(zip(sites, pool.map(lambda site: read(site, fetch), sites)))
    skipped = [f"{site} ({why})" for site, (got, why) in results.items() if got is None]
    if len(skipped) == len(sites):
        print("Could not search any site: " + ", ".join(skipped), file=sys.stderr)
        return 2
    whole, some = search(args.term, [item for got, _ in results.values() for item in got or []])
    if whole:
        print(f"{len(whole)} definition(s) of \"{args.term}\":")
        show(whole)
    else:
        print(f"No definition block holds \"{args.term}\".")
        if some:
            print(f"Definitions that share a word with it (first {min(MAX_NEAR, len(some))} of {len(some)}):")
            show(some[:MAX_NEAR])
    if skipped:
        print("Not searched: " + ", ".join(skipped))
    return 0 if whole else 1


if __name__ == "__main__":
    sys.exit(main())
