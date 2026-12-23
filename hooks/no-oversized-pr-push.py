#!/usr/bin/env python3
"""PreToolUse guard: refuse a `git push` of a branch that is a massive PR.

Ezra, 2026-10-23: "don't allow massive sweep PRs like pds#244 anymore; do them
in minimal batches", and "every PR should be as small and focused as it can be
while completely solving its stated task" (ai-config#4698). The CI side is
gha's `check-pr-size` (gha#1188); this hook stops the push before CI is spent.

Measures the branch against the merge base with the remote default branch:
files changed and added plus deleted lines, not counting generated, lock,
image and data paths, nor a path `.gitattributes` marks `linguist-generated`
(a committed generator output, ai-config#5288), nor a file the branch deletes
whole whose path `.gitignore` ignores (untracked render output, ai-config#6914;
any other deletion counts), and not counting the lines of a newly added `_fig-*`
subfile (it still counts as a file), and not counting a pure rename (no line
changed). A line deleted in one place and added unchanged in another, in the
same file or another one (a move or split), does not count, and neither does a
file whose every changed line is such a move; the blank lines and fences of a
moved block move with it. So a pure movement PR passes at any size (Ezra,
2026-11-28: "pure movement prs are exempt from the cap"). Over 40 files or
1200 lines the push is denied (Ezra, 2026-11-28: "double the cap on pr size";
it was 20 and 600 from 2026-11-19, and 10 and 300 before that).

A stacked branch is measured against the branch it is stacked on, not only
the default branch: the open PR's base, or on a first push the nearest
remote branch in HEAD's history that the default branch lacks.

The hook agrees with CI, so a push CI would pass is not denied
(ai-config#5749; 2026-11-17, a follow-up fix to gha#2082 needed a typed
approval from Ezra although CI passed):

* An open PR for the branch that carries the `size-exempt` label, or whose
  body says "mechanical, content-identical", passes, as in gha's
  `check-pr-size`. The PR is read with `gh api`; when that fails the push is
  measured as before.
* A branch that adds a new gha capability (a new `<name>/action.yml` together
  with `.github/workflows/<name>.yml`) does not count, as files, the files gha
  CI requires it to register in (gha#1264): `README.md`, `CLAUDE.md`,
  `website/_quarto.yml`, `website/reference/<name>.qmd`,
  `examples/<name>.yml`, the reusable workflow, `_selftest.yml`,
  `.github/dependabot.yml` and its new `changelog.d/` fragment. Their lines
  still count, and so does the capability's own directory.
* A push to a branch whose pushed tip (checked against the server with
  `git ls-remote`) was already over the cap passes when the commits it adds
  are within the cap on their own: the earlier over-cap push was already
  approved, and a review fix on top of it should not need the approval again.
* A push that leaves the PR diff (merge base to tip) the same as on the
  server's tip passes, as after a merge from the base or a rebase
  (ai-config#5721; 2026-11-17, a merge of main into gha#2065 was denied, and
  the classifier then denied the override, so the branch could not sync).
  The diffs are compared by `git patch-id --stable`.

Escape hatch for a deliberate exception (a mechanical rename the maintainer
asked for in one PR, a stacked branch whose parent is not on the server):
prefix the command with `ALLOW_LARGE_PR=1` and say why in the reply.

Fails open on any parse trouble, outside a repo, with no remote default
branch, and on any git error: a guard that blocks on its own failure gets
disabled.
"""
import json
import os
import re
import subprocess
import sys
from collections import Counter

MAX_FILES = 40
MAX_LINES = 1200
# Keep in step with BUILTIN_IGNORE in gha's check-pr-size/check-pr-size.py.
IGNORE = [
    r"(?:.*/)?[^/]*\.lock", r"(?:.*/)?package-lock\.json",
    r"(?:.*/)?_freeze/.*", r"docs/.*",
    r"(?:.*/)?[^/]*\.(?:png|jpe?g|gif|svg|pdf|csv|rds|RData|min\.js)",
]
# Lines (not files) of a newly added figure subfile are free (ai-config#4928).
# Keep in step with NEW_FIGURE_LINES_FREE in gha's check-pr-size.
NEW_FIGURE_LINES_FREE = r"(?:.*/)?_fig-[^/]*"
# Files every new gha capability must be listed in (gha CLAUDE.md, "Adding a
# new check"; gha#1264). Keep in step with that list.
REGISTRATION_FILES = (
    "README.md", "CLAUDE.md", "website/_quarto.yml",
    ".github/workflows/_selftest.yml", ".github/dependabot.yml",
)
# Keep in step with gha's check-pr-size: MECHANICAL_RE and the reusable
# workflow's default `exempt-label`.
MECHANICAL = re.compile(r"mechanical,\s*content-identical", re.IGNORECASE)
EXEMPT_LABEL = "size-exempt"
# The shell's own `cd` is tracked with the in-repo tested parser, so
# `cd <repo> && git push` is measured in <repo> and not in the session's
# directory (ai-config#5101). A broken install fails OPEN to the old reading:
# the session directory is used, as before.
try:
    _LIB = os.path.join(
        os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
        "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from shellcmd import (native_path, resolve_cd_target, simple_commands_with_scope,
                          strip_env)
except Exception as _exc:  # broken install; fail open and say so
    print(f"no-oversized-pr-push: cannot load scripts/lib/shellcmd.py "
          f"({_exc}); not tracking `cd`", file=sys.stderr)
    native_path = resolve_cd_target = simple_commands_with_scope = strip_env = None

PUSH = re.compile(r"(?:^|[;&|(\s])git\s+(?:-C\s+(\S+)\s+)?push\b")
CD_WORD = re.compile(r"(?:^|[;&|(\s])(?:cd|pushd)\s")


def _scope_dir(dirs, scope, cur_dir):
    """The directory subshell `scope` stands in (it inherits its parent's)."""
    if scope not in dirs:
        dirs[scope] = (cur_dir if len(scope) == 1
                       else _scope_dir(dirs, scope[:-1], cur_dir))
    return dirs[scope]


def push_dir(command, cwd):
    """The directory the first `git push` in `command` runs in, or None.

    `None` means this scan cannot say (no `cd`, an unparseable command, a
    target it cannot resolve), and the caller keeps its old reading.
    """
    if simple_commands_with_scope is None or not CD_WORD.search(command):
        return None
    argvs = simple_commands_with_scope(command)
    if argvs is None:
        return None
    dirs = {}
    for scope, argv in argvs:
        here = _scope_dir(dirs, scope, cwd)
        _, rest = strip_env(argv)
        if not rest:
            continue
        if rest[0] in ("cd", "pushd", "popd"):
            target = resolve_cd_target(rest, here)
            if target and native_path is not None:
                target = native_path(target)
            dirs[scope] = target
        elif rest[0] == "git" and here:
            args = rest[1:]
            if len(args) >= 2 and args[0] == "-C":
                here = os.path.join(here, args[1])
                args = args[2:]
            if args and args[0] == "push":
                return here
    return None
ALLOW = re.compile(r"(?:^|[;&|\s])ALLOW_LARGE_PR=1\b")


def git(cwd, *args):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=15)
    return p.stdout.strip() if p.returncode == 0 else None


def default_base(cwd):
    head = git(cwd, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    for ref in (head, "origin/main", "origin/master"):
        if ref and git(cwd, "rev-parse", "--verify", "-q", ref + "^{commit}"):
            return ref
    return None


def new_path(name):
    """The post-rename path in a numstat name: `a => b` or `pre/{a => b}/post`."""
    name = re.sub(r"\{[^{}]* => ([^{}]*)\}", r"\1", name)
    return re.sub(r"/{2,}", "/", name.split(" => ")[-1])


def generated(cwd, paths):
    """The paths among `paths` that `.gitattributes` marks `linguist-generated`.

    A repo marks its committed generator outputs once, and GitHub folds them in
    review as well (ai-config#5288).
    """
    if not paths:
        return set()
    p = subprocess.run(["git", "check-attr", "-z", "--stdin", "linguist-generated"],
                       cwd=cwd, input="\0".join(paths) + "\0",
                       capture_output=True, text=True, timeout=15)
    if p.returncode != 0:
        return set()
    f = p.stdout.split("\0")
    return {f[i] for i in range(0, len(f) - 2, 3) if f[i + 2] in ("set", "true")}


def ignored_deletions(cwd, mb, tip):
    """Paths the diff deletes whole that `.gitignore` now ignores.

    Untracking render output, such as a Quarto `.html` and its `_files/libs`,
    deletes thousands of lines a reviewer need not read (Ezra, 2026-12-17,
    ai-config#6914; methods_manuscript#22 deleted about 5,300). Any other
    deletion still counts. The ignore rules are read from the working tree,
    with `--no-index` so the index does not hide a match. Keep in step with
    ignored_deletions in gha's check-pr-size.
    """
    out = git(cwd, "diff", "--name-only", "-z", "--diff-filter=D", "-M", mb, tip)
    paths = [p for p in (out or "").split("\0") if p]
    if not paths:
        return set()
    p = subprocess.run(["git", "check-ignore", "--no-index", "-z", "--stdin"],
                       cwd=cwd, input="\0".join(paths) + "\0",
                       capture_output=True, text=True, timeout=15)
    # Exit 1 means no path is ignored; anything else is an error.
    if p.returncode not in (0, 1):
        return set()
    return {q for q in p.stdout.split("\0") if q}


def registration_paths(added):
    """The registration files a new gha capability must touch (gha#1264).

    A capability is new when the diff adds both `<name>/action.yml` and
    `.github/workflows/<name>.yml`. With none, the set is empty. A
    `changelog.d/` fragment counts as registration only when it is new and
    names the capability.
    """
    names = {m.group(1) for p in added
             for m in [re.fullmatch(r"([^/]+)/action\.yml", p)] if m}
    names = {n for n in names if f".github/workflows/{n}.yml" in added}
    if not names:
        return set()
    paths = set(REGISTRATION_FILES)
    for n in names:
        paths |= {f".github/workflows/{n}.yml", f"examples/{n}.yml",
                  f"website/reference/{n}.qmd"}
        paths |= {p for p in added if p.startswith("changelog.d/") and n in p}
    return paths


def changed_lines(cwd, mb, tip):
    """{path: (added, deleted)} stripped line texts; headers are read only before
    a file's first hunk, so a deleted line starting `--` is content."""
    out = git(cwd, "diff", "-M", "--unified=0", "--no-color", "--no-ext-diff", mb, tip)
    if out is None:
        return None
    return parse_diff(out)


def parse_diff(out):
    """{path: (added, deleted)} stripped line texts of a unified diff's text.
    The merge guard's pure-move grant reads a PR diff with it (ai-config#6189)."""
    files, cur, old, header = {}, None, None, False
    for line in out.splitlines():
        if line.startswith("diff --git "):
            cur, old, header = None, None, True
        elif header and line.startswith("--- "):
            old = line[6:] if line.startswith("--- a/") else None
        elif header and line.startswith("+++ "):
            cur = line[6:] if line.startswith("+++ b/") else old
            files.setdefault(cur, ([], []))
        elif line.startswith("@@"):
            header = False
        elif cur is not None and not header and line[:1] in "+-":
            files[cur][0 if line[0] == "+" else 1].append(line[1:].strip())
    return files


def is_short(text):
    """A short or punctuation-only line: a brace, a fence, a blank."""
    return len(text) < 8 or not re.search(r"\w", text)


def move_budget(files):
    """How often each line text is both deleted and added: moved, as in a split
    (lds#2885, 38 files, needed an override).  Short or punctuation-only lines
    recur in any big edit, so they are not in this budget."""
    added, deleted = Counter(), Counter()
    for a, d in files.values():
        added.update(t for t in a if not is_short(t))
        deleted.update(d)
    return added & deleted


def unmoved_counts(files):
    """{path: changed lines not paid for as moves}, for each path in `files`.

    A substantive line is paid from `move_budget`. A short line is paid only in
    a moving file, one whose substantive changed lines all moved, and only from
    the short lines the moving files add and delete: the blank lines and fences
    of a moved block move with it. Elsewhere every short line counts. Keep in
    step with unmoved_counts in gha's check-pr-size.
    """
    plus, minus = move_budget(files), move_budget(files)
    left, short, moving = {}, {}, []
    for p, (a, d) in files.items():
        long_a = [t for t in a if not is_short(t)]
        long_d = [t for t in d if not is_short(t)]
        left[p] = unmoved(long_a, plus) + unmoved(long_d, minus)
        short[p] = ([t for t in a if is_short(t)], [t for t in d if is_short(t)])
        if left[p] == 0 and (long_a or long_d):
            moving.append(p)
    short_added, short_deleted = Counter(), Counter()
    for p in moving:
        short_added.update(short[p][0])
        short_deleted.update(short[p][1])
    short_plus = short_added & short_deleted
    short_minus = Counter(short_plus)
    counts = {}
    for p in files:
        a, d = short[p]
        if p in moving:
            counts[p] = unmoved(a, short_plus) + unmoved(d, short_minus)
        else:
            counts[p] = left[p] + len(a) + len(d)
    return counts


def unmoved(lines, budget):
    """The number of `lines` not paid for by `budget`, which it consumes."""
    n = 0
    for text in lines:
        if budget[text] > 0:
            budget[text] -= 1
        else:
            n += 1
    return n


def skipped(path, gen):
    """A path the cap never counts: generated, or on the IGNORE list."""
    return path in gen or any(re.fullmatch(p, path) for p in IGNORE)


def measure(cwd, base, tip="HEAD"):
    mb = git(cwd, "merge-base", base, tip)
    if not mb:
        return None
    out = git(cwd, "diff", "--numstat", "-M", mb, tip)
    if out is None:
        return None
    # A failed text diff only turns off move detection: numstat still counts.
    texts = changed_lines(cwd, mb, tip) or {}
    added = git(cwd, "diff", "--name-only", "--diff-filter=A", "-M", mb, tip)
    added = set((added or "").splitlines())
    registration = registration_paths(added)
    rows = [r.split("\t", 2) for r in out.splitlines()]
    rows = [r for r in rows if len(r) == 3]
    gen = generated(cwd, [new_path(r[2]) for r in rows])
    # A deleted file that is now git-ignored counts as neither a file nor lines.
    gen |= ignored_deletions(cwd, mb, tip)
    # Ignored and generated paths are not counted, so their lines must not
    # pay for a counted file's lines as moves either.
    rows = [r for r in rows if not skipped(new_path(r[2]), gen)]
    counted = {new_path(r[2]) for r in rows}
    texts = {path: t for path, t in texts.items() if path in counted}
    counts = unmoved_counts(texts)
    files = lines = 0
    for parts in rows:
        path = new_path(parts[2])
        # A pure rename (no line changed) is content-identical (ai-config#5128).
        if " => " in parts[2] and parts[:2] == ["0", "0"]:
            continue
        n = None
        if path in texts:
            a, d = texts[path]
            n = counts[path]
            # Every changed line was moved here from another file, or away.
            if n == 0 and (a or d):
                continue
        # A registration file does not count as a file, but its lines still
        # count, so a new capability cannot carry unrelated prose for free.
        if path not in registration:
            files += 1
        if path in added and re.fullmatch(NEW_FIGURE_LINES_FREE, path):
            continue
        if n is not None:
            lines += n
        elif parts[0] != "-":
            lines += int(parts[0]) + int(parts[1])
    return files, lines


def over_cap(result):
    return result is not None and (result[0] > MAX_FILES or result[1] > MAX_LINES)


def open_pr(cwd, branch):
    """The open PR for `branch` on origin as a dict, or None.

    `NO_OVERSIZED_PR_PUSH_PR_JSON` stands in for the API answer in the tests.
    """
    fake = os.environ.get("NO_OVERSIZED_PR_PUSH_PR_JSON")
    if fake is not None:
        return json.loads(fake) or None
    url = git(cwd, "remote", "get-url", "origin") or ""
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", url)
    if not m:
        return None
    owner, repo = m.groups()
    p = subprocess.run(
        ["gh", "api", f"repos/{owner}/{repo}/pulls?state=open&head={owner}:{branch}"],
        cwd=cwd, capture_output=True, text=True, timeout=15)
    if p.returncode != 0:
        return None
    prs = json.loads(p.stdout or "[]")
    return prs[0] if prs else None


def pr_exempt(pr):
    """True when CI's check-pr-size would pass the PR whatever its size."""
    if not pr:
        return False
    labels = {(lb.get("name") or "").lower() for lb in pr.get("labels") or []}
    return EXEMPT_LABEL in labels or bool(MECHANICAL.search(pr.get("body") or ""))


def live_remote(cwd, branch):
    """`origin/<branch>` when the tracking ref matches the server's tip, else None.

    The tracking ref can be stale after a force push elsewhere, so the server's
    tip must be the commit measured. A clone that fetches only `main`, as a
    cloud session's does, has no tracking ref at all, so a missing or stale
    one is fetched from the server before it is compared (ai-config#5884).
    The server is asked for `refs/heads/<branch>` in full, since a bare
    pattern also matches `<other>/<branch>` and could take its sha first.
    """
    remote = f"origin/{branch}"
    live = git(cwd, "ls-remote", "--heads", "origin", f"refs/heads/{branch}")
    if not live:
        return None
    tip = live.split()[0]
    local = git(cwd, "rev-parse", "--verify", "-q", remote + "^{commit}")
    if local != tip:
        git(cwd, "fetch", "-q", "--no-tags", "origin",
            f"+refs/heads/{branch}:refs/remotes/{remote}")
        local = git(cwd, "rev-parse", "--verify", "-q", remote + "^{commit}")
    if local != tip:
        return None
    return remote


def pr_patch_id(cwd, base, tip):
    """The stable patch id of `tip`'s PR diff against `base`, or None on error.

    The PR diff runs from the merge base to the tip, as GitHub shows it. A
    patch id ignores line numbers and whitespace, so a diff that only moved
    because the base changed keeps its id. An empty diff has id "".
    """
    mb = git(cwd, "merge-base", base, tip)
    if not mb:
        return None
    diff = subprocess.run(["git", "diff", "--binary", mb, tip], cwd=cwd,
                          capture_output=True, timeout=15)
    if diff.returncode != 0:
        return None
    pid = subprocess.run(["git", "patch-id", "--stable"], cwd=cwd, input=diff.stdout,
                         capture_output=True, timeout=15)
    if pid.returncode != 0:
        return None
    out = pid.stdout.decode("utf-8", "replace").split()
    return out[0] if out else ""


def pr_diff_unchanged(cwd, branch, base):
    """True when the push leaves the PR diff as the server's tip already had it.

    A merge from the base or a rebase changes the commits but not the diff a
    reviewer sees, so it adds nothing to the PR's size (ai-config#5721). The
    server's tip was already pushed, so its size was already allowed.
    """
    remote = live_remote(cwd, branch)
    if not remote:
        return False
    old = pr_patch_id(cwd, base, remote)
    return old is not None and old == pr_patch_id(cwd, base, "HEAD")


def delta_within_cap(cwd, branch):
    """True when the pushed tip was already over the cap and the new commits are not.

    The remote branch must be an ancestor of HEAD, so a rewrite is measured whole.
    """
    remote = live_remote(cwd, branch)
    if not remote:
        return False
    if git(cwd, "merge-base", "--is-ancestor", remote, "HEAD") is None:
        return False
    base = default_base(cwd)
    if not base or not over_cap(measure(cwd, base, remote)):
        return False
    delta = measure(cwd, remote)
    return delta is not None and not over_cap(delta)


def stacked_parents(cwd, branch, default, pr):
    """[the open PR's base], else [the nearest remote branch tip in HEAD's history
    that the default branch lacks], else []. Measuring a stack against main
    counted its lower layers too (lds#2896, 215 lines, needed an override)."""
    ref = ((pr or {}).get("base") or {}).get("ref")
    if ref:
        # CI measures against the PR's base and nothing else, so an open PR
        # settles the parent: the default branch means no stack at all.
        if f"origin/{ref}" == default:
            return []
        if git(cwd, "rev-parse", "--verify", "-q", f"origin/{ref}^{{commit}}"):
            return [f"origin/{ref}"]
        tip = server_tip(cwd, ref)
        return [tip] if tip else []
    out = git(cwd, "for-each-ref", "--merged", "HEAD", "--no-merged", default,
              "--format=%(refname:short)", "refs/remotes/origin/")
    skip = {default, "origin/HEAD", "origin", f"origin/{branch}"}
    refs = [r for r in (out or "").splitlines() if r not in skip]
    if not refs:
        refs = server_parents(cwd, branch, default)
    best = None
    for r in refs:
        n = git(cwd, "rev-list", "--count", f"{r}..HEAD")
        if n and (best is None or int(n) < best[0]):
            best = (int(n), r)
    return [best[1]] if best else []


def server_tip(cwd, ref):
    """The server's tip of branch `ref` when that commit is local (a
    single-branch clone has no origin/<ref>), else None."""
    line = git(cwd, "ls-remote", "--heads", "origin", f"refs/heads/{ref}")
    sha = (line or "").split()[0] if (line or "").split() else ""
    if sha and git(cwd, "rev-parse", "--verify", "-q", f"{sha}^{{commit}}"):
        return sha
    return None


def server_parents(cwd, branch, default):
    """Server branch tips in HEAD's history and not the default's, for a
    single-branch clone: the parent's tip is already local, so no fetch."""
    live = git(cwd, "ls-remote", "--heads", "origin")
    tips = {}
    for line in (live or "").splitlines():
        sha, _, ref = line.partition("\t")
        if ref != f"refs/heads/{branch}":
            tips.setdefault(sha, ref)
    if not tips:
        return []
    p = subprocess.run(["git", "cat-file", "--batch-check=%(objectname) %(objecttype)"],
                       cwd=cwd, input="\n".join(tips) + "\n",
                       capture_output=True, text=True, timeout=15)
    local = [ln.split()[0] for ln in p.stdout.splitlines() if ln.endswith(" commit")]
    return [s for s in local
            if git(cwd, "merge-base", "--is-ancestor", s, "HEAD") is not None
            and git(cwd, "merge-base", "--is-ancestor", s, default) is None]


def decide(command, cwd):
    """Return the denial reason, or None to allow."""
    m = PUSH.search(command)
    if not m or ALLOW.search(command):
        return None
    where = push_dir(command, cwd) or m.group(1) or cwd
    if not where or not os.path.isdir(where):
        return None
    base = default_base(where)
    if not base:
        return None
    branch = git(where, "rev-parse", "--abbrev-ref", "HEAD")
    if branch in (None, "HEAD", base.split("/", 1)[-1]):
        return None
    result = measure(where, base)
    if result is None or not over_cap(result):
        return None
    files, lines = result
    if delta_within_cap(where, branch) or pr_diff_unchanged(where, branch, base):
        return None
    try:
        pr = open_pr(where, branch)
    except (OSError, ValueError, subprocess.SubprocessError):
        pr = None
    if pr_exempt(pr):
        return None
    try:
        parents = stacked_parents(where, branch, base, pr)
    except (OSError, ValueError, subprocess.SubprocessError):
        parents = []  # no parent found: the base measurement stands
    for parent in parents:
        stacked = measure(where, parent)
        if stacked is not None and not over_cap(stacked):
            return None
    return (
        f"This branch changes {files} files and {lines} lines against {base} "
        f"(cap {MAX_FILES} files, {MAX_LINES} lines). Every PR should be as small and "
        "focused as it can be while completely solving its stated task, and a sweep goes "
        "out as minimal batches (Ezra, 2026-10-23, ai-config#4698). Split the work: one "
        "branch and PR per batch of one concern, each opened with its own issue, and "
        "push the first batch now. gha's check-pr-size fails the same PR in CI. "
        "This hook already passes what CI passes: an open PR labelled size-exempt or "
        "saying 'mechanical, content-identical', a new gha capability's registration "
        "files, a within-cap push on top of an already-pushed over-cap tip, and a merge "
        "from the base or a rebase that leaves the PR diff unchanged, lines moved "
        "between files, and a stacked branch measured against the branch it is "
        "stacked on. If this is a stacked branch whose "
        "parent is not on the server, or a mechanical, "
        "content-identical PR (a move or split with no wording change; the PR body "
        "must say so), rerun with the prefix ALLOW_LARGE_PR=1 and state why."
    )


def main():
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") not in (None, "Bash"):
            return 0
        command = (data.get("tool_input") or {}).get("command") or ""
        reason = decide(command, data.get("cwd") or os.getcwd())
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
