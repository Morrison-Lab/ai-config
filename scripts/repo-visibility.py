#!/usr/bin/env python3
"""Print whether a GitHub repository is private, from the API's `private` field.

Usage: python3 scripts/repo-visibility.py OWNER/REPO [OWNER/REPO ...]

Prints `OWNER/REPO private=true` or `OWNER/REPO private=false`, and records the
read, which lets hooks/no-unread-repo-visibility-claim.py pass a sentence that
calls the repository public. A page that loads proves nothing, since a proxy or
a signed-in browser can add credentials (ai-config#5205, #7348).

Exit: 0 when every field was read, 1 when any could not be read, 2 on bad usage.
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import repo_visibility


def read_private(repo):
    """The live `private` value; raises RuntimeError when it cannot be read."""
    done = subprocess.run(["gh", "api", f"repos/{repo}", "--jq", ".private"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    answer = done.stdout.strip()
    if done.returncode or answer not in ("true", "false"):
        said = (done.stderr.strip() or answer or "no answer").splitlines()[0]
        raise RuntimeError(said[:200])
    return answer == "true"


def main(argv):
    argv = [a.removesuffix(".git") for a in argv]  # as a clone address ends
    if not argv or not all(repo_visibility.REPO.fullmatch(a) for a in argv):
        print("usage: repo-visibility.py OWNER/REPO [OWNER/REPO ...]", file=sys.stderr)
        return 2
    unread = 0
    for repo in argv:
        try:
            private = read_private(repo)
        except (OSError, RuntimeError) as exc:
            print(f"{repo} private field NOT READ: {exc}", file=sys.stderr)
            unread += 1
            continue
        repo_visibility.write(repo, private)
        print(f"{repo} private={str(private).lower()}")
    return 1 if unread else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
