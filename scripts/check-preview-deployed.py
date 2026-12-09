#!/usr/bin/env python3
"""Say whether a PR's preview is deployed for its current head (ai-config#6603).

    python3 scripts/check-preview-deployed.py N -R OWNER/REPO

Prints one stamp line and exits:

    0  PREVIEW DEPLOYED: OWNER/REPO#N head <sha7> <url>
    0  PREVIEW EXEMPT: OWNER/REPO#N head <sha7> (<reason>)
    1  PREVIEW NOT DEPLOYED: OWNER/REPO#N head <sha7> (<reason>)
    2  the state could not be read (a read failure is not a pass)

Run it, in the same turn, before handing Ezra a merge line:
hooks/no-ready-before-preview.py looks for the stamp. The logic and its one
residual gap are in scripts/lib/preview_deploy.py.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "lib"))

import preview_deploy  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pr_number")
    ap.add_argument("-R", "--repo", required=True, help="OWNER/REPO")
    args = ap.parse_args()
    try:
        result = preview_deploy.check(args.repo, args.pr_number)
    except (preview_deploy.PreviewError, AttributeError, KeyError, TypeError, ValueError) as exc:
        print(f"preview state of {args.repo}#{args.pr_number} could not be read: {exc}", file=sys.stderr)
        return 2
    print(result.stamp())
    return 1 if result.status == "missing" else 0


if __name__ == "__main__":
    sys.exit(main())
