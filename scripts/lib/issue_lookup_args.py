"""The arguments of `scripts/find-filed-issue.py`.

The script and `hooks/warn-pr-create-without-dupe-check.py` both parse with
this, so the hook counts exactly the runs that the script would carry out.
"""
import argparse
import re


def parse_args(argv=None, description=None):
    """The parsed arguments, with blank keywords dropped. A bad one exits 2, as argparse does."""
    parser = argparse.ArgumentParser(prog="find-filed-issue.py", description=description)
    parser.add_argument("-R", "--repo", required=True, metavar="OWNER/REPO")
    parser.add_argument("--newest", type=int, default=100, metavar="N",
                        help="how many of the newest issues to read (default 100)")
    parser.add_argument("--titles", type=int, default=30, metavar="N",
                        help="how many of their titles to print (default 30)")
    parser.add_argument("keywords", nargs="+", help="quote a phrase to keep its words together")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[^/\s]+/[^/\s]+", args.repo):
        parser.error("--repo must be OWNER/REPO")
    if args.newest < 1:
        parser.error("--newest must be at least 1")
    if args.titles < 0:
        parser.error("--titles must be at least 0")
    args.keywords = [k for k in (k.strip() for k in args.keywords) if k]
    if not args.keywords:
        parser.error("give at least one keyword that is not blank")
    return args
