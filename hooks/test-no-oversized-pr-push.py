#!/usr/bin/env python3
"""Tests for hooks/no-oversized-pr-push.py (ai-config#4698).

Run: python3 hooks/test-no-oversized-pr-push.py [hooks/no-oversized-pr-push.py]
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shell_fixtures import sh_path  # noqa: E402

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-oversized-pr-push.py")
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=ENV)


def make_repo(files, attrs=None):
    """A repo with origin/main at a base commit and a branch adding `files` ({path: lines}).

    `attrs`, when given, is the base commit's `.gitattributes`.
    """
    d = tempfile.mkdtemp()
    git(d, "init", "-q", "-b", "main")
    with open(os.path.join(d, "base.txt"), "w", encoding="utf-8") as f:
        f.write("base\n")
    if attrs is not None:
        with open(os.path.join(d, ".gitattributes"), "w", encoding="utf-8") as f:
            f.write(attrs)
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "base")
    git(d, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(d, "switch", "-q", "-c", "feature")
    for path, n in files.items():
        p = os.path.join(d, path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write("".join(f"l{i}\n" for i in range(n)))
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "change")
    return d


def run(command, cwd, raw=None, pr=None):
    """Run the hook; `pr` is the open PR the API would return (None for none)."""
    payload = raw if raw is not None else json.dumps(
        {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd})
    env = {**os.environ, "NO_OVERSIZED_PR_PUSH_PR_JSON": json.dumps(pr)}
    p = subprocess.run([sys.executable, HOOK], input=payload, capture_output=True,
                       text=True, env=env)
    denied = False
    if p.stdout.strip():
        denied = json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
    return p.returncode, denied


def load_hook():
    import importlib.util
    spec = importlib.util.spec_from_file_location("hook", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def new_path_cases():
    mod = load_hook()
    return [
        ("rename: plain arrow", mod.new_path("a.qmd => _freeze/b.json"), "_freeze/b.json"),
        ("rename: brace form", mod.new_path("chapters/{old => _freeze}/x.json"), "chapters/_freeze/x.json"),
        ("rename: brace with empty new side", mod.new_path("a/{old => }/x.qmd"), "a/x.qmd"),
        ("rename: no rename", mod.new_path("a/b.qmd"), "a/b.qmd"),
    ]


def check(label, ok):
    print(("  ok      " if ok else "  FAIL    ") + label)
    return 0 if ok else 1


def main():
    fails = 0
    # Fixtures are sized from the hook's own caps, so a cap change needs no
    # fixture edits (Ezra, 2026-11-28, doubled them to 40 files and 1200 lines).
    caps = load_hook()
    F, L = caps.MAX_FILES, caps.MAX_LINES
    sweep = make_repo({f"chapters/c{i}.qmd": 2 for i in range(F + 5)})  # pds#244 shape
    big = make_repo({"big.qmd": L + 100})
    small = make_repo({"a.qmd": 20, "b.qmd": 20})
    edge = make_repo({f"f{i}.qmd": L // F for i in range(F)})
    over = make_repo({f"f{i}.qmd": 1 for i in range(F + 1)})
    ignored = make_repo({**{f"_freeze/p{i}/x.json": 100 for i in range(30)}, "renv.lock": 900, "a.qmd": 5})

    figs = make_repo({"c/_fig-a-3d.qmd": 250, "c/_fig-b-3d.qmd": 250, "c/x.qmd": 10})
    many_figs = make_repo({f"c/_fig-{i}.qmd": 5 for i in range(F + 1)})

    # lds#2355 shape: two committed generator outputs plus a small hand edit.
    by_module = {"c/_sub/definitions/_by-module.qmd": L // 2 + 100,
                 "c/_sub/results/_by-module.qmd": L // 2 + 100, "c/x.qmd": 10}
    gen_marked = make_repo(by_module, attrs="**/_by-module.qmd linguist-generated\n")
    gen_true = make_repo(by_module, attrs="**/_by-module.qmd linguist-generated=true\n")
    gen_false = make_repo(by_module, attrs="**/_by-module.qmd linguist-generated=false\n")
    gen_unmarked = make_repo(by_module)

    renames = make_repo({f"old/r{i}.qmd": 5 for i in range(F + 2)})
    git(renames, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(renames, "mv", "old", "new")
    git(renames, "commit", "-q", "-m", "move")

    # gha#2082 shape: a new capability plus the registration lists gha CI requires.
    capability = {"check-x/action.yml": 10, "check-x/check-x.py": 100,
                  "check-x/tests/test_check_x.py": 80,
                  ".github/workflows/check-x.yml": 20, "examples/check-x.yml": 10,
                  "website/reference/check-x.qmd": 20, "website/_quarto.yml": 1,
                  "README.md": 3, "CLAUDE.md": 2, "changelog.d/add-check-x.added.md": 2,
                  ".github/workflows/_selftest.yml": 20, "check-x/README.md": 1,
                  **{f"check-x/p{i}.py": 1 for i in range(F - 10)}}
    new_cap = make_repo(capability)
    no_workflow = make_repo({k: v for k, v in capability.items()
                             if k != ".github/workflows/check-x.yml"})
    big_cap = make_repo({**capability, "check-x/check-x.py": L + 100})
    big_readme = make_repo({**capability, "README.md": L - 100})
    other_fragments = make_repo({**capability, **{f"changelog.d/other-{i}.md": 1
                                                  for i in range(8)}})

    def push_tip(d):
        """Publish the branch to a bare origin, as an earlier approved push did."""
        bare = tempfile.mkdtemp()
        git(bare, "init", "-q", "--bare", "-b", "main")
        git(d, "remote", "add", "origin", bare)
        git(d, "push", "-q", "origin", "feature")
        git(d, "update-ref", "refs/remotes/origin/feature", "HEAD")
        return bare

    def add_files(d, names, message):
        for name in names:
            with open(os.path.join(d, name), "a", encoding="utf-8") as f:
                f.write("x\n")
        git(d, "add", "-A")
        git(d, "commit", "-qm", message)

    def merge_main(d, names):
        """Advance origin/main by a commit adding `names`, then merge it into feature."""
        git(d, "switch", "-q", "main")
        add_files(d, names, "main moves on")
        git(d, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(d, "switch", "-q", "feature")
        git(d, "merge", "-q", "--no-edit", "origin/main")

    # Pushed over the cap, then main (F new files) merged in: the PR diff is
    # unchanged, but origin/feature..HEAD holds all of main's files (#5721).
    synced = make_repo({f"f{i}.qmd": 1 for i in range(F + 2)})
    push_tip(synced)
    merge_main(synced, [f"m{i}.qmd" for i in range(F)])
    # A single-branch clone: `git fetch origin feature` wrote only FETCH_HEAD,
    # so there is no origin/feature tracking ref (gha#2158).
    no_tracking = make_repo({f"f{i}.qmd": 1 for i in range(F + 2)})
    push_tip(no_tracking)
    git(no_tracking, "update-ref", "-d", "refs/remotes/origin/feature")
    add_files(no_tracking, ["f0.qmd"], "small fix")
    # The same merge, then a commit that grows the PR diff over the cap.
    synced_grown = make_repo({f"f{i}.qmd": 1 for i in range(F + 2)})
    push_tip(synced_grown)
    merge_main(synced_grown, [f"m{i}.qmd" for i in range(F)])
    add_files(synced_grown, [f"g{i}.qmd" for i in range(F + 1)], "more")
    # Rebased onto a moved main: the commits are new, the PR diff is not.
    rebased = make_repo({f"f{i}.qmd": 1 for i in range(F + 2)})
    push_tip(rebased)
    git(rebased, "switch", "-q", "main")
    add_files(rebased, [f"m{i}.qmd" for i in range(F)], "main moves on")
    git(rebased, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(rebased, "switch", "-q", "feature")
    git(rebased, "rebase", "-q", "origin/main")

    # A branch pushed over the cap, then a small fix on top of it.
    pushed = make_repo({f"f{i}.qmd": 1 for i in range(F + 2)})
    push_tip(pushed)
    add_files(pushed, ["f0.qmd"], "fix")
    pushed_big = make_repo({f"f{i}.qmd": 1 for i in range(F + 2)})
    push_tip(pushed_big)
    add_files(pushed_big, [f"g{i}.qmd" for i in range(F + 1)], "more")
    # The same small fix in a clone that fetches only main, so it has no
    # tracking ref for the pushed branch (ai-config#5884).
    untracked = make_repo({f"f{i}.qmd": 1 for i in range(F + 2)})
    push_tip(untracked)
    git(untracked, "update-ref", "-d", "refs/remotes/origin/feature")
    add_files(untracked, ["f0.qmd"], "fix")
    # Pushed under the cap, then pushed over it by a small commit.
    crossing = make_repo({f"f{i}.qmd": 1 for i in range(F)})
    push_tip(crossing)
    add_files(crossing, [f"f{F}.qmd"], "cross")
    # The tracking ref says over-cap, but the server's branch is not that tip.
    stale = make_repo({f"f{i}.qmd": 1 for i in range(F + 2)})
    stale_bare = push_tip(stale)
    git(stale_bare, "update-ref", "refs/heads/feature",
        subprocess.run(["git", "rev-parse", "HEAD~1"], cwd=stale, capture_output=True,
                       text=True, check=True).stdout.strip())
    add_files(stale, ["f0.qmd"], "fix")

    # lds#2885 shape: one page over the line cap split into 20-line subfiles,
    # no wording change.
    def split_repo(edit=0, blanks=False):
        n = L + 100
        d = make_repo({"page.qmd": n})
        text = [f"Sentence {j} of the page.\n" for j in range(n)]
        if blanks:
            # A real page: blank lines and div fences between the sentences.
            text = [t if j % 2 else ("\n" if j % 4 else ":::\n") for j, t in enumerate(text)]
        with open(os.path.join(d, "page.qmd"), "w", encoding="utf-8") as f:
            f.write("".join(text))
        git(d, "commit", "-q", "-a", "--amend", "-m", "page")
        git(d, "update-ref", "refs/remotes/origin/main", "HEAD")
        os.remove(os.path.join(d, "page.qmd"))
        for i in range(n // 20):
            with open(os.path.join(d, f"_s{i}.qmd"), "w", encoding="utf-8") as f:
                f.write("".join(text[i * 20:i * 20 + 20]))
        for i in range(edit):
            with open(os.path.join(d, f"new{i}.qmd"), "w", encoding="utf-8") as f:
                f.write("".join(f"new{i}-{j}\n" for j in range(40)))
        git(d, "add", "-A")
        git(d, "commit", "-q", "-m", "split")
        return d

    split = split_repo()
    split_blanks = split_repo(blanks=True)
    split_edited = split_repo(edit=F + 1)

    # An ignored path's deleted lines must not pay for a counted file's added lines.
    def ignored_source_repo():
        n = L + 100
        d = make_repo({"docs/page.md": n})
        text = [f"Sentence {j} of the page.\n" for j in range(n)]
        with open(os.path.join(d, "docs/page.md"), "w", encoding="utf-8") as f:
            f.write("".join(text))
        git(d, "commit", "-q", "-a", "--amend", "-m", "page")
        git(d, "update-ref", "refs/remotes/origin/main", "HEAD")
        os.remove(os.path.join(d, "docs/page.md"))
        # Four parts, so no part is detected as a rename of the whole page.
        for i in range(4):
            with open(os.path.join(d, f"part{i}.qmd"), "w", encoding="utf-8") as f:
                f.write("".join(text[i * (n // 4):(i + 1) * (n // 4)]))
        git(d, "add", "-A")
        git(d, "commit", "-q", "-m", "copy out of docs")
        return d

    ignored_source = ignored_source_repo()

    # lds#2896 shape: two layers, each under the file cap and together over it.
    layer = F * 3 // 4

    def stack_repo():
        d = make_repo({f"a{i}.qmd": 20 for i in range(layer)})
        git(d, "update-ref", "refs/remotes/origin/claude/lower", "HEAD")
        git(d, "switch", "-q", "-c", "upper")
        add_files(d, [f"b{i}.qmd" for i in range(layer)], "upper layer")
        return d

    stacked = stack_repo()
    stacked_pr = stack_repo()
    git(stacked_pr, "update-ref", "-d", "refs/remotes/origin/claude/lower")
    git(stacked_pr, "update-ref", "refs/remotes/origin/lower-renamed", "HEAD~1")
    unstacked = stack_repo()
    git(unstacked, "update-ref", "-d", "refs/remotes/origin/claude/lower")

    def single_branch_stack():
        """A cloud clone: the parent is on the server, with no tracking ref here."""
        d = stack_repo()
        git(d, "update-ref", "-d", "refs/remotes/origin/claude/lower")
        bare = tempfile.mkdtemp()
        git(bare, "init", "-q", "--bare", "-b", "main")
        git(d, "remote", "add", "origin", bare)
        git(d, "push", "-q", "origin", "HEAD~1:refs/heads/claude/lower", "main:main")
        # The push wrote a tracking ref, which a single-branch clone lacks.
        git(d, "update-ref", "-d", "refs/remotes/origin/claude/lower")
        return d

    server_stack = single_branch_stack()

    def untrack_repo(ignore, partial=False):
        """methods_manuscript#22 shape: delete committed render output, with
        `ignore` written to `.gitignore` on the branch (ai-config#6914)."""
        render = {"paper.html": L + 100, "abstract_files/libs/quarto.js": 200,
                  **{f"abstract_files/libs/x{i}.css": 1 for i in range(F)}}
        d = make_repo(render)
        git(d, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(d, "rm", "-q", "-r", "paper.html", "abstract_files")
        if partial:  # a partial edit of an ignored file is not a deletion
            git(d, "reset", "-q", "HEAD", "paper.html")
            git(d, "checkout", "-q", "HEAD", "paper.html")
            with open(os.path.join(d, "paper.html"), "w", encoding="utf-8") as f:
                f.write("short\n")
            git(d, "add", "-f", "paper.html")
        with open(os.path.join(d, ".gitignore"), "w", encoding="utf-8") as f:
            f.write(ignore)
        git(d, "add", ".gitignore")
        git(d, "commit", "-q", "-m", "untrack render output")
        return d

    untracked_render = untrack_repo("*.html\n*_files/\n")
    unignored_delete = untrack_repo("*.docx\n")
    partly_ignored = untrack_repo("*.html\n*_files/\n", partial=True)

    cases = [
        ("deleting git-ignored render output is not counted (ai-config#6914)",
         run("git push", untracked_render), False),
        ("deleting files that stay unignored still counts",
         run("git push", unignored_delete), True),
        ("a partial edit of an ignored file still counts its lines",
         run("git push", partly_ignored), True),
        ("a split of one page into subfiles is not counted (lds#2885)",
         run("git push", split), False),
        ("a split's blank lines and fences move with it",
         run("git push", split_blanks), False),
        ("a split plus over-cap new files is denied", run("git push", split_edited), True),
        ("lines moved out of an ignored path still count",
         run("git push", ignored_source), True),
        ("a stacked layer is measured against its pushed parent (lds#2896)",
         run("git push", stacked), False),
        ("a stacked layer is measured against its open PR's base",
         run("git push", stacked_pr, pr={"labels": [], "body": "",
                                          "base": {"ref": "lower-renamed"}}), False),
        ("a single-branch clone finds its parent on the server",
         run("git push", server_stack), False),
        ("a stack whose parent is not on the remote is measured against main",
         run("git push", unstacked), True),
        ("a new gha capability's registration files are not counted (gha#2082)",
         run("git push", new_cap), False),
        ("registration files count without the new reusable workflow",
         run("git push", no_workflow), True),
        ("a new capability's own lines still count", run("git push", big_cap), True),
        ("a registration file's lines still count", run("git push", big_readme), True),
        ("changelog fragments not naming the capability still count",
         run("git push", other_fragments), True),
        ("a merge from main that leaves an over-cap PR diff unchanged passes (#5721)",
         run("git push", synced), False),
        ("a small fix on an over-cap pushed tip passes with no tracking ref",
         run("git push", no_tracking), False),
        ("a merge from main plus an over-cap addition is denied",
         run("git push", synced_grown), True),
        ("a rebase that leaves the PR diff unchanged passes",
         run("git push --force-with-lease", rebased), False),
        ("a stale tracking ref does not stand in for the server's tip",
         run("git push", stale), True),
        ("an open PR labelled size-exempt passes",
         run("git push", sweep, pr={"labels": [{"name": "size-exempt"}], "body": ""}), False),
        ("an open PR saying mechanical, content-identical passes",
         run("git push", sweep, pr={"labels": [], "body": "A mechanical, content-identical move."}),
         False),
        ("an open PR with neither exemption is still measured",
         run("git push", sweep, pr={"labels": [{"name": "P1"}], "body": "A sweep."}), True),
        ("a small fix on top of an already-pushed over-cap tip passes",
         run("git push", pushed), False),
        ("the same fix passes with no tracking ref, fetched from the server (#5884)",
         run("git push", untracked), False),
        ("an over-cap addition on top of an over-cap tip is denied",
         run("git push", pushed_big), True),
        ("a small push that takes an under-cap tip over the cap is denied",
         run("git push", crossing), True),
        (f"{F + 2} pure renames are not counted", run("git push", renames), False),
        ("new figure subfiles' lines are free", run("git push", figs), False),
        ("new figure subfiles still count as files", run("git push", many_figs), True),
        (f"sweep of {F + 5} files is denied", run("git push -u origin feature", sweep), True),
        (f"{L + 100}-line change is denied", run("git push", big), True),
        ("small branch passes", run("git push", small), False),
        ("exactly at the cap passes", run("git push", edge), False),
        ("one file over the cap is denied", run("git push", over), True),
        ("frozen and lock files are not counted", run("git push", ignored), False),
        ("linguist-generated paths are not counted", run("git push", gen_marked), False),
        ("linguist-generated=true paths are not counted", run("git push", gen_true), False),
        ("linguist-generated=false paths still count", run("git push", gen_false), True),
        ("unmarked generator output still counts", run("git push", gen_unmarked), True),
        ("ALLOW_LARGE_PR=1 prefix passes", run("ALLOW_LARGE_PR=1 git push", sweep), False),
        ("chained push is still measured", run("git fetch && git push origin feature", sweep), True),
        ("git -C path push is measured at that path", run(f"git -C {sh_path(sweep)} push", small), True),
        ("cd into the big repo then push is measured there (#5101)",
         run(f"cd {sh_path(sweep)} && git push", small), True),
        ("cd into the small repo then push passes (#5101)",
         run(f"cd {sh_path(small)} && git push", sweep), False),
        ("a cd in a closed subshell does not move the later push (#5101)",
         run(f"(cd {sh_path(sweep)}) && git push", small), False),
        ("cd then git -C . push is measured in the cd target (#5101)",
         run(f"cd {sh_path(sweep)} && git -C . push", small), True),
        ("a non-push command passes", run("git status", sweep), False),
        ("the word push in prose passes", run("echo 'git pushing is fun'", sweep), False),
        ("not a Bash call passes", run("", sweep, raw=json.dumps(
            {"tool_name": "Read", "tool_input": {"command": "git push"}, "cwd": sweep})), False),
        ("garbage stdin fails open", run("", sweep, raw="not json"), False),
        ("a directory that is not a repo fails open", run("git push", "/tmp"), False),
    ]
    for label, (rc, denied), want in cases:
        fails += check(label, rc == 0 and denied == want)
    for label, got, want in new_path_cases():
        fails += check(label, got == want)
    # On the default branch itself there is no PR to measure.
    git(sweep, "switch", "-q", "main")
    rc, denied = run("git push", sweep)
    fails += check("push from the default branch passes", rc == 0 and not denied)
    # The open PR's base wins over a nearer remote branch in HEAD's history.
    git(stacked_pr, "update-ref", "refs/remotes/origin/nearer", "HEAD")
    mod = load_hook()
    got = mod.stacked_parents(stacked_pr, "upper", "origin/main",
                              {"base": {"ref": "lower-renamed"}})
    fails += check("the PR base is preferred to the nearest remote branch",
                   got == ["origin/lower-renamed"])
    got = mod.stacked_parents(stacked_pr, "upper", "origin/main",
                              {"base": {"ref": "main"}})
    fails += check("a PR based on the default branch has no stacked parent",
                   got == [])
    got = mod.stacked_parents(stacked_pr, "upper", "origin/main",
                              {"base": {"ref": "not-on-server"}})
    fails += check("a PR base found nowhere is no parent, not the nearest branch",
                   got == [])
    got = mod.stacked_parents(stacked_pr, "upper", "origin/main", None)
    fails += check("with no PR the nearest remote branch is the parent",
                   got == ["origin/nearer"])
    budget = mod.move_budget({"a": (["}", ":::", "x = compute(y)"], []),
                              "b": ([], ["}", ":::", "x = compute(y)"])})
    fails += check("braces and fences never count as moved",
                   dict(budget) == {"x = compute(y)": 1})
    counts = mod.unmoved_counts({
        "src.qmd": ([], ["a moved sentence.", ""]),
        "dst.qmd": (["a moved sentence.", ""], []),
        "edit.qmd": (["a sentence nobody wrote.", ""], [""]),
        "blank.qmd": ([""], [""]),
    })
    fails += check("short lines count outside a moving file",
                   counts == {"src.qmd": 0, "dst.qmd": 0, "edit.qmd": 3, "blank.qmd": 2})
    total = len(cases) + 7 + len(new_path_cases())
    print(f"\n{total - fails}/{total} correct")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
