"""Find git worktrees whose commits are on no remote (ai-config#5902).

Read only. It never fetches, so "on no remote" means on no remote-tracking ref
in this clone as of its last fetch.
"""
import os
import subprocess
import time

# These override `git -C`, so an inherited value would read another repository.
LOCATION_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")


def git(repo, *args, timeout=None, stdin=None):
    """(exit code, stripped stdout) of `git -C repo args`."""
    env = {k: v for k, v in os.environ.items() if k not in LOCATION_VARS}
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, check=False,
                       text=True, encoding="utf-8", errors="replace", env=env,
                       timeout=timeout, input=stdin)
    return r.returncode, r.stdout.strip()


def must(repo, *args, timeout=None, stdin=None):
    code, out = git(repo, *args, timeout=timeout, stdin=stdin)
    if code != 0:
        raise RuntimeError(f"git {' '.join(args)} failed in {repo}")
    return out


def list_worktrees(repo, timeout=None):
    """The records of `git worktree list --porcelain`, main and locked included."""
    listing = must(repo, "worktree", "list", "--porcelain", timeout=timeout)
    return [
        {key: value for key, _, value in (line.partition(" ") for line in block.splitlines())}
        for block in listing.split("\n\n") if block.strip()
    ]


def patch_ids(repo, patch, timeout=None):
    """The patch ids of `patch`, the output of `git diff-tree -p`."""
    out = must(repo, "patch-id", "--stable", timeout=timeout, stdin=patch)
    return {line.split()[0] for line in out.splitlines()}


def landed(repo, main, head, timeout=None):
    """True when the work in `head` is already on `main`.

    A squash merge leaves the branch's own commits on no remote once the remote
    branch is deleted. So this asks whether merging `head` would change nothing,
    or, when `main` has since changed the same lines, whether one commit on
    `main` made the branch's whole change to the files it touches.
    """
    if not main:
        return False
    code, tree = git(repo, "merge-tree", "--write-tree", main, head, timeout=timeout)
    if code == 0 and tree == must(repo, "rev-parse", f"{main}^{{tree}}", timeout=timeout):
        return True
    code, base = git(repo, "merge-base", main, head, timeout=timeout)
    if code != 0:  # unrelated histories
        return False
    files = must(repo, "diff-tree", "-r", "--no-renames", "--name-only", "-z", base, head,
                 timeout=timeout).split("\0")
    files = [f":(top,literal){name}" for name in files if name]
    if not files:
        return True
    own = must(repo, "diff-tree", "-p", "--no-renames", base, head, timeout=timeout)
    if "\nBinary files " in own:  # a patch id does not cover their content
        return False
    commits = must(repo, "rev-list", "--no-merges", f"{base}..{main}", "--", *files,
                   timeout=timeout)
    onmain = must(repo, "diff-tree", "--stdin", "-p", "--no-renames", "--", *files,
                  timeout=timeout, stdin=commits + "\n")
    wanted = patch_ids(repo, own, timeout)
    return bool(wanted) and wanted <= patch_ids(repo, onmain, timeout)


def main_ref(repo, timeout=None):
    """The remote's default branch, or None when this clone does not have it."""
    for ref in ("refs/remotes/origin/HEAD", "refs/remotes/origin/main"):
        if git(repo, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}", timeout=timeout)[0] == 0:
            return ref
    return None


def find_unpushed(repo, min_age_days=0, timeout=None):
    """(number of worktrees examined, rows for those holding unpushed work).

    Work whose newest commit is younger than `min_age_days` is left out.

    Raises RuntimeError when the repository has no remote-tracking ref, since
    every commit would then count as unpushed.
    """
    now = time.time()
    if not must(repo, "for-each-ref", "--count=1", "refs/remotes", timeout=timeout):
        raise RuntimeError(f"{repo} has no remote-tracking refs, so nothing can be compared")
    main = main_ref(repo, timeout)
    trees = [t for t in list_worktrees(repo, timeout) if "HEAD" in t]  # a bare entry has none
    rows = []
    for tree in trees:
        head = tree["HEAD"]
        if not head.strip("0"):  # a branch with no commit yet
            continue
        count = int(must(repo, "rev-list", "--count", head, "--not", "--remotes", timeout=timeout))
        tip = int(must(repo, "log", "-1", "--no-show-signature", "--format=%ct", head,
                       timeout=timeout))
        age = max(0, int((now - tip) // 86400))
        if count == 0 or age < min_age_days or landed(repo, main, head, timeout):
            continue
        rows.append({
            "path": tree["worktree"],
            "branch": tree.get("branch", "").removeprefix("refs/heads/") or None,
            "head": head,
            "commits": count,
            "age_days": age,
            "locked": "locked" in tree,
            "lock_reason": tree.get("locked") or None,
            "missing": "prunable" in tree,
        })
    return len(trees), sorted(rows, key=lambda row: -row["age_days"])


def describe(row):
    """One line for a row."""
    where = f"branch {row['branch']}" if row["branch"] else f"detached at {row['head'][:12]}"
    text = (f"{row['path']}: {row['commits']} commit(s) on no remote, {where}, "
            f"newest {row['age_days']} day(s) old")
    if row["locked"]:
        text += f", locked ({row['lock_reason'] or 'no reason given'})"
    if row["missing"]:
        text += ", directory missing"
    return text
