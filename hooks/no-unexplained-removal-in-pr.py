#!/usr/bin/env python3
"""PreToolUse: a PR that loses a file, a cross-reference id or a function says so.

Ezra, 2026-10-23: "general principle: never lose content or functionality;
only move it, consolidate it, or extend/improve it." (ai-config#4717).

Compares the branch with its merge base and lists what the branch had and no
longer has:

* a deleted file, unless git sees a rename, `.gitignore` ignores the path, or
  at least half of the file's lines of text were added elsewhere;
* a div or heading id (`{#def-x`) in a `.qmd`, `.Rmd` or `.md` file that no
  file on the branch holds any more;
* a public top-level function in a `.py` or `.R` file whose name nothing on
  the branch defines any more. A leading `_` or `.`, and a file with "test" in
  its path, are not read.

On `git push` it only adds a note, since the PR body is not written yet, and
stays quiet when a commit message on the branch already accounts for the item.
On a call that opens a PR it denies, until the body names each item (saying
where it went) or holds `removed-content-ok: <reason>`, the marker gha's
check-removed-content reads. So the refusal can always be met by writing one
line. A sentence removed from prose is that check's job, not this hook's.

Measured 2026-12-26 on the last 150 commits of ai-config's main and of gha's:
5 in each lost something their commit message did not name, all real removals.

A PR is compared with the checkout the call runs in. When that is no checkout
of the target repository, or the body cannot be read, the call passes; the
note at push time still covers it. Fails open on any trouble.

Writer rule: shared/principles/prefer-optionality-over-removal.md.
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
MESSAGE = os.path.join(ROOT, "hooks", "messages", "no-unexplained-removal-in-pr.md")
sys.path.insert(0, os.path.join(ROOT, "scripts", "lib"))

MARKER = re.compile(r"removed-content-ok:[ \t]*\S", re.IGNORECASE)
DIV_ID = re.compile(r"\{#([A-Za-z][\w-]*)")
PY_DEF = re.compile(r"^(?:async )?def ([A-Za-z]\w*)\(")
R_DEF = re.compile(r"^([A-Za-z][\w.]*) *(?:<-|=) *function *\(")
MARKUP = (".qmd", ".rmd", ".md")
SHOWN = 12


def git(cwd, *args):
    """git's output, or None when it fails."""
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True,
                          encoding="utf-8", errors="replace", timeout=20)
    return done.stdout if done.returncode == 0 else None


def changed_lines(diff):
    """({path: [removed lines]}, {added lines}) of a `-U0` diff."""
    removed, added, path, left = {}, set(), None, [0, 0]
    for line in diff.splitlines():
        if left[0] and line.startswith("-"):
            left[0] -= 1
            removed.setdefault(path, []).append(line[1:])
        elif left[1] and line.startswith("+"):
            left[1] -= 1
            added.add(line[1:].strip())
        elif line.startswith("--- "):
            path = line[6:].rstrip("\t") if line.startswith("--- a/") else None
        elif line.startswith("@@ "):
            counts = re.match(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@", line)
            left = [int(n) if n is not None else 1 for n in counts.groups()]
    return removed, added


def moved(lines, added):
    """Whether at least half of a deleted file's lines of text were added elsewhere."""
    text = [line.strip() for line in lines if len(line.split()) > 1]
    return bool(text) and 2 * sum(line in added for line in text) >= len(text)


def names_in(path, lines):
    """[(kind, name, pattern git grep finds it by)] for one file's removed lines."""
    lower = path.lower()
    if lower.endswith(MARKUP):
        found = [name for line in lines for name in DIV_ID.findall(line)]
        return [("id", name, r"\{#" + re.escape(name) + r"([^A-Za-z0-9_-]|$)")
                for name in found]
    if "test" in lower or not lower.endswith((".py", ".r")):
        return []
    python = lower.endswith(".py")
    found = [m.group(1) for line in lines if (m := (PY_DEF if python else R_DEF).match(line))]
    shape = r"def {}\(" if python else r"(^|[^A-Za-z0-9_.]){} *(<-|=) *function"
    return [("function", name, shape.replace("{}", re.escape(name))) for name in found]


def lost(cwd, base):
    """[(kind, name, file)] of what the branch no longer has."""
    fork = (git(cwd, "merge-base", base, "HEAD") or "").strip()
    if not fork:
        return []
    diff = git(cwd, "-c", "core.quotepath=false", "diff", "-U0", "-M", "--no-color",
               "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/", fork, "HEAD")
    gone = git(cwd, "diff", "--name-only", "-z", "--diff-filter=D", "-M", fork, "HEAD")
    if not diff or gone is None:
        return []
    removed, added = changed_lines(diff)
    items = []
    for path in filter(None, gone.split("\0")):
        ignored = git(cwd, "check-ignore", "--no-index", "-q", "--", path) is not None
        if not ignored and not moved(removed.get(path, []), added):
            items.append(("file", path, path))
    for path, lines in removed.items():
        for kind, name, pattern in names_in(path or "", lines):
            still = git(cwd, "grep", "-qE", "-e", pattern, "HEAD") is not None
            if not still and (kind, name, path) not in items:
                items.append((kind, name, path))
    return items


def unexplained(items, text):
    """The items `text` neither names nor covers with the marker."""
    if MARKER.search(text):
        return []

    def named(name):
        return re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", text)

    return [(kind, name, path) for kind, name, path in items
            if not named(name) and not (kind == "file" and named(os.path.basename(name)))]


def same_repo(cwd, target):
    """Whether the checkout at `cwd` is of the (owner, repo) a call names, if it names one."""
    if not target or not all(target):
        return True
    url = (git(cwd, "remote", "get-url", "origin") or "").strip().lower()
    # The separator keeps big-o/r from reading as o/r.
    name = re.escape("/".join(target).lower())
    return bool(re.search(r"[/:]" + name + r"(?:\.git)?/?$", url))


def pushed(command, cwd, size):
    """(decision key, items) for a `git push`."""
    match = size.PUSH.search(command)
    where = size.push_dir(command, cwd) or match.group(1) or cwd
    base = size.default_base(where)
    if not base:
        return None, []
    log = git(where, "log", "--format=%B", base + "..HEAD") or ""
    return "additionalContext", unexplained(lost(where, base), log)


def opened(payload, cwd, size, pr_create):
    """(decision key, items) for a call that opens a PR."""
    from sibling import load_sibling
    from tool_names import shell_command
    tool, args = payload.get("tool_name"), payload["tool_input"]
    bodies = load_sibling(__file__, "warn-github-math-macro.py").bodies_of(payload)
    target = (pr_create.created_pr_repo(shell_command(args) or "")
              or (args.get("owner"), args.get("repo")))
    if not bodies or not same_repo(cwd, target):
        return None, []
    name = pr_create.created_pr_targets(tool, args)[0][0]
    base = f"origin/{name}" if name else size.default_base(cwd)
    if not base:
        return None, []
    return "permissionDecisionReason", unexplained(lost(cwd, base), "\n".join(bodies))


def main() -> int:
    try:
        import pr_create
        from sibling import load_sibling
        from tool_names import is_shell_tool, shell_command
        payload = json.load(sys.stdin)
        tool, args = payload.get("tool_name"), payload.get("tool_input")
        if not isinstance(args, dict):
            return 0
        cwd = str(payload.get("cwd") or os.getcwd())
        size = load_sibling(__file__, "no-oversized-pr-push.py", required=True)
        key, items = None, []
        if pr_create.created_pr_targets(tool, args):
            key, items = opened(payload, cwd, size, pr_create)
        elif is_shell_tool(tool) and size.PUSH.search(shell_command(args) or ""):
            key, items = pushed(shell_command(args), cwd, size)
        if not items:
            return 0
        rows = [f"- {kind} `{name}`" + ("" if kind == "file" else f", from `{path}`")
                for kind, name, path in items[:SHOWN]]
        if len(items) > SHOWN:
            rows.append(f"- and {len(items) - SHOWN} more")
        with open(MESSAGE, encoding="utf-8") as fh:
            text = fh.read().strip().replace("{items}", "\n".join(rows))
    except Exception as exc:
        print(f"no-unexplained-removal-in-pr: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    out = {"hookEventName": "PreToolUse", key: text}
    if key == "permissionDecisionReason":
        out["permissionDecision"] = "deny"
    json.dump({"hookSpecificOutput": out}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
