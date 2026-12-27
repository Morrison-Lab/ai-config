#!/usr/bin/env python3
"""Read-only dry-run classifier for `clean-git` (ai-config#4170).

Prints a JSON plan of a repository's (or each child repository's) worktrees,
local and remote branches, with a `status` and an `action` per row, by the
rules of `skills/clean-worktrees` and `skills/clean-branches`. It changes
nothing; run `git fetch --prune` first, after saving a ref snapshot.
Actions: `skip`, `flag` (a person decides), `prune` (stale worktree record),
`remove` (worktree), `remove-force` (worktree whose submodules git refuses to
remove without `--force`, every one checked clean and pushed), `delete-d`/`delete-D` (local) and `delete` (remote).
A branch an open PR comes from or targets is always `skip` (#3515).
Claim comments and remote PR authors are checked by `clean-git-execute.py`.
"""
import argparse
import json
import os
import subprocess
import sys
import time

WEEK = 7 * 86400
LIVE = 600  # a worktree directory touched this recently may have a live owner
PER_PAGE = 100  # GitHub's largest REST page
REMOVES = ("remove", "remove-force")
KEEP = {"main", "master", "HEAD", "develop", "gh-pages"}


def git(repo, *args):
    """stdout of `git -C repo args`, stripped, or None when git fails."""
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, check=False,
                       text=True, encoding="utf-8", errors="replace")
    return r.stdout.strip() if r.returncode == 0 else None


def load_prs_rest(slug):
    """Every PR of the repository over REST, in the shape `gh pr list` gives.
    Oldest first, so a PR opened meanwhile cannot shift one off a page."""
    prs, page = [], 1
    while True:
        r = subprocess.run(
            ["gh", "api", f"repos/{slug}/pulls?state=all&sort=created&direction=asc"
                          f"&per_page={PER_PAGE}&page={page}"],
            capture_output=True, check=False, text=True, encoding="utf-8")
        if r.returncode != 0:
            sys.exit(f"clean-git-plan: gh api pulls page {page} failed for {slug}: {r.stderr.strip()}")
        rows = json.loads(r.stdout)
        prs += [{"number": p["number"], "headRefName": p["head"]["ref"],
                 "headRefOid": p["head"]["sha"],
                 "baseRefName": p["base"]["ref"], "mergedAt": p["merged_at"],
                 "state": "MERGED" if p["merged_at"] else p["state"].upper(),
                 "isCrossRepository": ((p["head"]["repo"] or {}).get("full_name") or "").lower() != slug.lower(),
                 "author": {"login": (p["user"] or {}).get("login", "")}} for p in rows]
        if len(rows) < PER_PAGE:
            return prs
        page += 1


def load_prs(repo, prs_json, limit):
    """Every PR of the repository, from a file, `gh pr list`, or REST when
    that fails: GraphQL answers 503 on a big repository (ai-config#6118)."""
    if prs_json:
        with open(prs_json, encoding="utf-8") as fh:
            return json.load(fh)
    url = git(repo, "remote", "get-url", "origin") or ""
    slug = "/".join(url.removesuffix(".git").replace(":", "/").split("/")[-2:])
    r = subprocess.run(
        ["gh", "pr", "list", "-R", slug, "--state", "all", "--limit", str(limit),
         "--json", "number,headRefName,headRefOid,baseRefName,state,mergedAt,author,isCrossRepository"],
        capture_output=True, check=False, text=True, encoding="utf-8")
    if r.returncode != 0:
        print(f"clean-git-plan: gh pr list failed for {slug} ({r.stderr.strip()}); using REST",
              file=sys.stderr)
        return load_prs_rest(slug)
    prs = json.loads(r.stdout)
    if len(prs) >= limit:  # a truncated list would mark live branches as PR-less
        sys.exit(f"clean-git-plan: {slug} returned {len(prs)} PRs, the --limit; raise it")
    return prs


def submodule_blocker(path):
    """(has submodule repositories, why removing them would lose work or None).

    Git keeps a worktree's submodule repositories in its `modules` directory,
    and refuses to remove the worktree while that exists. A repository there
    is safe to lose when its work tree is clean and a remote-tracking branch
    holds every commit its HEAD, branches and stash reach."""
    modules = git(path, "rev-parse", "--path-format=absolute", "--git-path", "modules")
    if modules is None:
        return True, "submodules unreadable"
    found = False
    for gitdir, dirs, files in os.walk(modules):
        if "HEAD" not in files or "objects" not in dirs:
            continue
        found = True
        # A nested submodule's repository sits in this one's own `modules`.
        dirs[:] = [d for d in dirs if d == "modules"]
        name = os.path.relpath(gitdir, modules)
        if git(gitdir, "rev-list", "-n1", "HEAD", "--all", "--not", "--remotes") != "":
            return True, f"submodule {name} has unpushed or unreadable commits"
        tree = git(gitdir, "config", "core.worktree")
        tree = tree and os.path.join(gitdir, tree)
        if not tree or not os.path.isdir(tree):
            return True, f"submodule {name} has no work tree to check"
        if git(tree, "status", "--porcelain", "--ignore-submodules=none") != "":
            return True, f"submodule {name} has uncommitted changes"
    if not found and os.path.isdir(modules):
        return True, "its git directory has a modules folder with no repository to check"
    return found, None


class Repo:
    def __init__(self, path, prs, main, now):
        self.path, self.main, self.now = path, main, now
        self.heads, self.merged = {}, {}
        self.open = set()
        for p in prs:
            if p["state"] == "OPEN":
                self.open.update({p["headRefName"], p["baseRefName"]})
            elif p.get("isCrossRepository"):
                continue  # a fork's branch only shares the name of one here
            elif p["state"] == "MERGED":
                self.merged.setdefault(p["headRefName"], []).append(p)
            self.heads.setdefault(p["headRefName"], []).append(p)

    def ahead(self, ref):
        n = git(self.path, "rev-list", "--count", f"{self.main}..{ref}")
        return None if n is None else int(n)

    def tip_time(self, ref):
        """Commit time of the ref's tip, or None when git cannot read it."""
        t = git(self.path, "log", "-1", "--format=%ct", ref)
        return int(t) if t else None

    def merged_pr(self, branch, ref):
        """(number, tip is in it) for a merged PR from the branch.

        "In it" means that the tip is the PR's head commit or an ancestor of
        it. A tip merely older than the merge can be a commit nobody pushed,
        whose only copy a deletion would lose (ai-config#7629). A head
        commit this clone does not have proves nothing, so the row is flagged."""
        done = sorted(self.merged.get(branch, []), key=lambda p: p["mergedAt"], reverse=True)
        tip = git(self.path, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}")
        for p in done:
            head = p.get("headRefOid")
            if tip and head and (tip == head or git(
                    self.path, "merge-base", "--is-ancestor", tip, head) is not None):
                return p["number"], True
        return (done[0]["number"], False) if done else None

    def branch(self, name, ref, local):
        """(status, action) for a branch, local or remote."""
        if name in self.open:
            return "Active (an open PR comes from or targets it)", "skip"
        ahead = self.ahead(ref)
        landed = self.merged_pr(name, ref)
        if landed and landed[1]:
            return f"Dead (PR #{landed[0]} merged with its tip)", (
                "delete-D" if local else "delete")
        if landed and ahead != 0:
            return (f"Inspect (PR #{landed[0]} merged, but its head does not show this tip; "
                    f"git fetch origin refs/pull/{landed[0]}/head, then plan again)"), "flag"
        if ahead == 0:
            tip = self.tip_time(ref)
            young = tip is None or self.now - tip < WEEK  # unreadable: keep it
            if local:
                return "Merged into main", "delete-d"
            return ("New (0 ahead, <7d)", "skip") if young else ("Dead (0 ahead)", "delete")
        closed = [p["number"] for p in self.heads.get(name, []) if p["state"] == "CLOSED"]
        if closed:
            return f"Closed-unmerged PR #{closed[-1]} ({ahead} ahead)", "flag"
        return f"Unmerged ({ahead} ahead, no PR)", "flag"

    def worktrees(self):
        rows, cur = [], {}
        for line in (git(self.path, "worktree", "list", "--porcelain") or "").splitlines() + [""]:
            if line:
                key, _, val = line.partition(" ")
                cur[key] = val or True
                continue
            if cur:
                rows.append(cur)
            cur = {}
        return rows[1:]  # the first is the main worktree

    def classify_worktree(self, w):
        row = self.classify_checkout(w)
        if row["action"] != "remove":
            return row
        populated, blocker = submodule_blocker(row["path"])
        if blocker:
            return {**row, "status": f"{row['status']}, but {blocker}", "action": "flag"}
        return {**row, "action": "remove-force"} if populated else row

    def classify_checkout(self, w):
        path = w["worktree"]
        name = str(w.get("branch", "")).removeprefix("refs/heads/") or None
        row = {"path": path, "branch": name}
        if not os.path.isdir(path):
            if name is None and self.ahead(w["HEAD"]) != 0:
                # The record can be the only thing that still names this commit.
                return {**row, "status": f"Missing dir, detached at {w['HEAD'][:12]}, which main lacks",
                        "action": "flag"}
            return {**row, "status": "Missing dir", "action": "prune"}
        if w.get("locked"):
            return {**row, "status": "Locked", "action": "skip"}
        status = git(path, "status", "--porcelain")
        if status is None:  # dirtiness unknown, so never plan its removal
            return {**row, "status": "git status failed", "action": "flag"}
        if status:
            return {**row, "status": "Dirty (uncommitted)", "action": "flag"}
        if self.now - os.stat(path).st_mtime < LIVE:
            return {**row, "status": "Live? (touched <10 min ago)", "action": "skip"}
        if name is None:
            ahead = self.ahead(w["HEAD"])
            return {**row, **({"status": "Dead (detached, 0 ahead)", "action": "remove"}
                              if ahead == 0 else
                              {"status": f"Detached, {ahead} ahead", "action": "flag"})}
        if git(self.path, "rev-parse", "-q", "--verify", f"{name}@{{upstream}}") is None:
            unpushed = self.ahead(name)
        else:
            unpushed = int(git(self.path, "rev-list", "--count", f"{name}@{{upstream}}..{name}") or 0)
        status, action = self.branch(name, name, local=True)
        if action.startswith("delete") and unpushed and name not in self.merged:
            return {**row, "status": f"{unpushed} unpushed", "action": "flag"}
        return {**row, "status": status,
                "action": "remove" if action.startswith("delete") else action}

    def plan(self):
        worktrees = [self.classify_worktree(w) for w in self.worktrees()]
        held = {w["branch"] for w in worktrees if w["action"] not in REMOVES}
        current = git(self.path, "branch", "--show-current")
        local = []
        for name in (git(self.path, "for-each-ref", "--format=%(refname:short)",
                         "refs/heads") or "").splitlines():
            if name in KEEP or name == current or name in held:
                continue
            status, action = self.branch(name, name, local=True)
            local.append({"branch": name, "status": status, "action": action})
        remote = []
        for ref in (git(self.path, "for-each-ref", "--format=%(refname:short)",
                        "refs/remotes/origin") or "").splitlines():
            name = ref.removeprefix("origin/")
            if name in KEEP or ref == "origin":
                continue
            status, action = self.branch(name, ref, local=False)
            remote.append({"branch": name, "status": status, "action": action})
        return {"repo": self.path, "worktrees": worktrees, "local": local,
                "remote": remote, "notes": ["claim comments and remote PR authors are checked by clean-git-execute.py"]}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--prs-json", help="PR list JSON instead of calling gh")
    ap.add_argument("--limit", type=int, default=4000)
    ap.add_argument("--main", default="origin/main")
    args = ap.parse_args()
    root = os.path.abspath(args.repo)
    repos = [root] if git(root, "rev-parse", "--git-dir") else sorted(
        os.path.join(root, d) for d in os.listdir(root)
        if os.path.isdir(os.path.join(root, d, ".git")))  # a worktree's .git is a file
    if not repos:
        sys.exit(f"clean-git-plan: no git repository at or under {root}")
    if args.prs_json and len(repos) > 1:  # one PR list cannot describe two repositories
        sys.exit(f"clean-git-plan: --prs-json names one repository's PRs; {root} holds {len(repos)}")
    now = time.time()
    plans = [Repo(r, load_prs(r, args.prs_json, args.limit), args.main, now).plan()
             for r in repos]
    json.dump(plans, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
