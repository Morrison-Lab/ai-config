#!/usr/bin/env python3
"""Fail when a Stop hook reads the final message but names no reply shape it skips.

ai-config#5055, layer 5 of the defense-in-depth rule (ai-config#5051).

WHY
---
`no-announced-start-without-starting.py` passed its own tests for months while
reading the wrong channel (ai-config#5050): Projects threads reply through
`mcp__hearthbot__post_message` tool calls, and the hook read only text blocks.
Its fixtures were text blocks too, so the suite could not see the gap.

WHAT IT CHECKS
--------------
A Stop hook (registered in hooks/hooks.json) *inspects the final message* when
its source mentions `transcript_path` and the string "assistant".  For each
transcript shape that hook can meet, it must either handle the shape or say it
does not:

- `post_message`: the source mentions `post_message` (or imports the shared
  `REPLY_TOOL_RX`), or declares `transcript-shapes-skip: post_message -- why`.
- `antigravity`: the source mentions `PLANNER_RESPONSE`, or declares
  `transcript-shapes-skip: antigravity -- why`.

A hook that does neither is a violation, unless it is on the baseline
(scripts/stop-hook-shapes-baseline.txt, one `hook shape` pair per line).  The
baseline is a ratchet: it lists the hooks that predate this check, an entry
whose hook now satisfies the check fails as stale (delete the line), and a new
hook can never be added to it.  Burn it down by handling or declaring a shape.

BLIND RUN (ai-config#7164)
--------------------------
Naming a shape does not prove the hook reads it.  `--blind` copies the
repository, renames `post_message` in every hook and in `scripts/lib/` so no
hook can recognise the tool, and runs each hook's own test there.  A test that
still passes never sent the hook a posted reply, so it could not notice a hook
that reads the wrong channel; that is a violation.  Each test first has to pass
in an unchanged copy, so a test that fails for another reason is an error and
not a pass.

LIMITS
------
The default run is a static check on declarations.  A hook that gets its
transcript text from a shared module is judged on its own source only; declare
the shape or mention the token to satisfy it.  The blind run covers
`post_message` only, and `--blind --base` covers only hooks whose script or
test changed, or every hook when `scripts/lib/tool_names.py`, which recognises
the posting tools for them, changed.  A change to another `scripts/lib/` module
alone needs a plain `--blind`.

Usage:
  check-stop-hook-shapes.py                      check the declarations
  check-stop-hook-shapes.py --blind              blind-run every hook's test (about 4 minutes)
  check-stop-hook-shapes.py --blind --base REF   only hooks changed since REF
Exit codes: 0 clean, 1 violations or stale baseline entries, 2 error.
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from hook_list import read_hook_list  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
BASELINE = REPO / "scripts" / "stop-hook-shapes-baseline.txt"

SHAPES = {
    "post_message": re.compile(r"post_message|REPLY_TOOL_RX"),
    "antigravity": re.compile(r"PLANNER_RESPONSE"),
}
SKIP = re.compile(r"transcript-shapes-skip:\s*(post_message|antigravity)\s*--\s*\S")


def stop_hooks(repo):
    """Hook script names registered under Stop in hooks/hooks.json."""
    data = read_hook_list(repo / "hooks" / "hooks.json")
    names = set()
    for group in data.get("hooks", {}).get("Stop", []):
        for entry in group.get("hooks", []):
            m = re.fullmatch(r"([\w.-]+\.py)", entry.get("script", ""))
            if m:
                names.add(m.group(1))
    return sorted(names)


def reads_final_message(source):
    return "transcript_path" in source and bool(re.search(r"[\"']assistant[\"']", source))


def missing_shapes(source):
    """Shapes the hook neither handles nor declares it skips."""
    skipped = set(SKIP.findall(source))
    # A declaration names the token, so strip those lines before looking for
    # handling; a malformed declaration then counts as nothing.
    body = "\n".join(l for l in source.splitlines() if "transcript-shapes-skip:" not in l)
    return [s for s, rx in SHAPES.items() if not rx.search(body) and s not in skipped]


def load_baseline(path):
    if not path.exists():
        return set()
    pairs = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            hook, shape = line.split()
            pairs.add((hook, shape))
    return pairs


def evaluate(repo, baseline):
    """(violations, stale, examined) for the repository at *repo*."""
    violations, current, examined = [], set(), 0
    for name in stop_hooks(repo):
        path = repo / "hooks" / name
        if not path.exists():
            continue
        source = path.read_text(encoding="utf-8", errors="ignore")
        if not reads_final_message(source):
            continue
        examined += 1
        for shape in missing_shapes(source):
            current.add((name, shape))
            if (name, shape) not in baseline:
                violations.append((name, shape))
    stale = sorted(baseline - current)
    return violations, stale, examined


def handles_post_message(source):
    """True when the hook reads the final message and claims to read posted replies."""
    skipped = set(SKIP.findall(source))
    return (reads_final_message(source) and "post_message" not in skipped
            and "post_message" not in missing_shapes(source))


# The module that tells the hooks which tools post a reply: a change here can
# blind any of them.
POSTING_MODULE = "scripts/lib/tool_names.py"


def changed_files(repo, base):
    """Paths changed between the merge base with *base* and the working tree."""
    def git(*args):
        return subprocess.run(["git", "-C", str(repo), *args], check=True,
                              capture_output=True, text=True, encoding="utf-8").stdout
    fork = git("merge-base", base, "HEAD").strip()
    return set(git("diff", "--name-only", fork).splitlines())


def blind_copy(repo, dest):
    """Copy *repo* to *dest* with the posted-reply tool renamed in hooks and libraries."""
    shutil.copytree(repo, dest, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
    renamed = 0
    for folder in ("hooks", "scripts/lib"):
        for path in (dest / folder).glob("*.py"):
            source = path.read_text(encoding="utf-8")
            if path.name.startswith("test") or "post_message" not in source:
                continue
            path.write_text(source.replace("post_message", "post_mxssage"), encoding="utf-8")
            renamed += 1
    if not renamed:
        raise ValueError("nothing to blind: no hook or library names post_message")


def passes(root, name):
    """Whether the test for hook *name* passes in the copy at *root*."""
    done = subprocess.run(
        [sys.executable, str(root / "hooks" / f"test-{name}"), str(root / "hooks" / name)],
        capture_output=True, cwd=root, timeout=900)
    return done.returncode == 0


def blind_run(repo, base=None):
    """(violations, examined): messages for hooks whose test misses a blinded hook."""
    changed = changed_files(repo, base) if base else None
    if changed is not None and POSTING_MODULE in changed:
        changed = None
    violations, todo = [], []
    for name in stop_hooks(repo):
        path = repo / "hooks" / name
        if changed is not None and not changed & {f"hooks/{name}", f"hooks/test-{name}"}:
            continue
        if not path.exists() or not handles_post_message(path.read_text(encoding="utf-8")):
            continue
        if (repo / "hooks" / f"test-{name}").exists():
            todo.append(name)
        else:
            violations.append(f"hooks/{name}: handles `post_message` but has no hooks/test-{name}")
    if not todo:
        return violations, len(violations)
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(4) as pool:
        plain, blind = Path(tmp) / "plain", Path(tmp) / "blind"
        shutil.copytree(repo, plain, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
        blind_copy(repo, blind)
        broken = [n for n, ok in zip(todo, pool.map(lambda n: passes(plain, n), todo)) if not ok]
        if broken:
            raise ValueError("these tests fail before blinding: " + ", ".join(broken))
        for name, ok in zip(todo, pool.map(lambda n: passes(blind, n), todo)):
            if ok:
                violations.append(
                    f"hooks/test-{name}: still passes when hooks/{name} cannot recognise "
                    "`post_message`; add a case whose text arrives in a "
                    "`mcp__hearthbot__post_message` tool call")
    return violations, len(todo)


def main_blind(base):
    try:
        violations, examined = blind_run(REPO, base)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if examined == 0 and not base:
        print("error: no Stop hook handles post_message; the search space is empty", file=sys.stderr)
        return 2
    for line in violations:
        print(line)
    if violations:
        return 1
    print(f"ok: blind run examined {examined} Stop hook test(s)"
          + (f" changed since {base}" if base else "") + ", each fails without posted replies")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check the transcript shapes Stop hooks read.")
    parser.add_argument("--blind", action="store_true",
                        help="run each hook's test with post_message made unrecognisable")
    parser.add_argument("--base", help="with --blind, only hooks changed since this ref")
    args = parser.parse_args(argv)
    if args.base and not args.blind:
        parser.error("--base needs --blind")
    if args.blind:
        return main_blind(args.base)
    try:
        violations, stale, examined = evaluate(REPO, load_baseline(BASELINE))
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if examined == 0:
        print("error: no Stop hook reads the final message; the search space is empty",
              file=sys.stderr)
        return 2
    for name, shape in violations:
        print(f"hooks/{name}: reads the final message but neither handles the "
              f"`{shape}` transcript shape nor declares `transcript-shapes-skip: {shape} -- why`")
    for name, shape in stale:
        print(f"{BASELINE.name}: stale entry `{name} {shape}`: the hook now satisfies the check, delete the line")
    if violations or stale:
        return 1
    print(f"ok: {examined} Stop hook(s) read the final message, each names its transcript shapes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
