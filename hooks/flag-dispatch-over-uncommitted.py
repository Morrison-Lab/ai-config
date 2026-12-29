#!/usr/bin/env python3
"""PreToolUse guard: dispatching a write-capable agent at a dirty worktree.

## The incident

2026-09-07. A round of review findings was fixed in the working tree,
verified, and not committed. An `adversarial-reviewer` was then dispatched
against that worktree, with a brief permitting it to mutate files provided
it restored them. It found the uncommitted changes, read them as stray, and
ran `git checkout -- .`.

The fixes were gone. The next round reported the same findings again, plus a
third: the commit message now claimed a fix its own tree no longer had.

The reviewer behaved reasonably. `git checkout -- .` is the obvious way to
undo scratch edits, and nothing distinguished the orchestrator's uncommitted
work from the agent's own.

## Why a hook rather than a rule

`CLAUDE.md`'s "Subagent worktrees are assigned" section governs which
worktree an agent gets, and `memories/git-worktrees.md` covers checking an
agent's liveness before touching its worktree. Neither covers the reverse:
handing a write-capable agent a tree that already holds your own uncommitted
work.

"Commit before dispatching" is also the shape a rule cannot reach. It is
read at some other moment, and broken at the moment of dispatch, when the
edits feel finished because they are verified.

## The match condition

  M1  the tool is `Agent` or `Task` -- the harness reports a subagent
      dispatch under either name, and registering for only one is a false
      negative that `remind-brief-premises.py` already had and fixed -- or
      `Workflow`, whose script starts agents this hook cannot see one by one.
      For a `Workflow` only the session cwd is checked, and a script that
      sets `isolation` anywhere is taken to set it for all (ai-config#3355)
  M2  the launch is write-capable: `isolation` is not `worktree` (which
      hands the agent a fresh tree of its own) and the prompt does not
      declare the agent read-only
  M3  a candidate path is dirty. Candidates are the session cwd and every
      absolute path named in the prompt -- the second matters because a
      cross-repo dispatch identifies its target that way, and the dispatch
      that lost work named a worktree in a DIFFERENT repository from the
      cwd, which a cwd-only check would have missed.

## The empty diff

Before M2, a prompt that names a diff against the remote (`git diff
origin/main...HEAD`) is checked: when that diff is empty in the target
repository, the agent has nothing to review and comes back clean. It happened
twice on 2026-09-03, both times because the work was not committed yet
(ai-config#3118). A read-only reviewer is the usual victim, so M2 does not
exempt it. An `isolation` value does, since that agent's tree is not this one.
The target is the prompt's `git -C` path, else the first candidate of M3.

## Why this warns rather than blocks

Handing an agent a dirty tree is legitimate and common: asking one to review
an uncommitted patch is exactly that, and this corpus's own `ardia` step 2
has workers emit uncommitted patch files by design. A blocking form would
refuse correct work and be switched off, per README's "A hook that misfires
is worse than a missing one". An empty diff can be the point too, as when a
review confirms a revert (ai-config#3118).
"""
import json
import os
import re
import subprocess
import sys

# An absolute POSIX or Windows path in the prompt. Trailing punctuation is trimmed so a
# path at the end of a sentence still resolves.
# regex-safe[bb8b9dd6]: worst case 100k-char prompt of `C:/` repeats 0.008s vs hook timeout 10s (ai-config#4194)
RX_ABS_PATH = re.compile(
    r"((?:/(?:[\w.@+-]+/)+[\w.@+-]*"
    # `~` too: a Windows short name (`C:\Users\RUNNER~1`) carries one.
    r"|[A-Za-z]:[/\\](?:[\w.@+~-]+[/\\])*[\w.@+~-]*))"
)

# A diff against the remote, as a brief writes it. A `<default-branch>`
# placeholder does not match, so a template quoted in a brief is not run.
RX_REMOTE_DIFF = re.compile(
    r"\bgit(?:[ \t]+-C[ \t]+(?P<repo>(?:[A-Za-z]:)?[/\\][^\s`'\"]+))?[ \t]+diff[ \t]+"
    r"(?:--[\w=-]+[ \t]+)*(?P<spec>origin/[\w./-]*\w)")

# Phrases by which a brief declares the agent must not write AT ALL. Matched
# on the prompt, because the tool input carries no capability field a hook
# can read.
#
# Every entry is UNSCOPEABLE on purpose. A bare `do not edit` was here and
# had to go: it matches "do not edit the tests, only the source", a common
# way to narrow what an agent may touch, and reading that as fully read-only
# silenced the guard on exactly the write-capable dispatch it exists for.
# The phrases kept carry their own universal object (`anything`, `any files`,
# `no changes`), or are a `read-only` that describes the agent or its task:
# one that stands as its own clause, follows "you" or an order to the agent
# ("work read-only"), or comes before a word for the task. "The staging DB is read-only"
# describes something else, and read as a brief it silenced the guard on a
# dispatch told to edit and commit (ai-config#3354). A wording this misses
# costs one spurious warning.
JOB = r"(?:agent|task|review|audit|job|dispatch|investigation|research|survey|brief)"
ADVERB = r"(?:(?:strictly|fully|entirely|completely|purely)\s+)?"
CLAUSE_START = r"(?:^|[.;:!?,]\s|\n)[\s>*_#-]*"
RX_READ_ONLY = re.compile(
    CLAUSE_START + ADVERB + r"read[- ]only\b(?=[\s*_]*(?:[.;:,!\n]|$|--))"
    r"|(?:" + CLAUSE_START + r"|\b(?:you|please)\s+(?:must\s+|should\s+)?)"
    r"(?:work|stay|remain|operate|act|be|are)\s+(?:in\s+)?" + ADVERB + r"read[- ]only\b"
    r"|\b(?:you're|(?:this|your)\s+(?:" + JOB + r"\s+)?is)\s+" + ADVERB + r"read[- ]only\b"
    r"|\bread[- ]only\s+(?:\w+\s+)?" + JOB + r"\b"
    r"|do(?:es)? not (?:edit|modify|write|change) any(?:thing| files?)?\b"
    r"|don't (?:edit|modify|write|change) any(?:thing| files?)?\b"
    r"|make no changes"
    r"|without editing any",
    re.I)


def _dirty(path):
    """TRACKED uncommitted changes in `path`, or None when it is not a repo.

    Untracked (`??`) entries are excluded, and the reason is the warning's
    own argument rather than noise-reduction alone: `git checkout -- .`, the
    command that caused the incident, does not touch untracked files at all.
    Warning about a stray `.DS_Store` or a log file would make a claim about
    a destructive command that cannot destroy the thing that triggered it,
    on a very large fraction of ordinary dispatches.

    A `git clean -fd` would destroy untracked work, so this is a real gap
    rather than a non-issue -- but it is a different command with a
    different narrative, and firing on every repo with a stray file is the
    reliable way to get a guard switched off.
    """
    if not os.path.isdir(path):
        return None
    try:
        r = subprocess.run(
            ["git", "-C", path, "status", "--porcelain"],
            capture_output=True, text=True, timeout=STATUS_TIMEOUT_S)
    except Exception:
        return None
    if r.returncode != 0:
        return None
    return [L for L in r.stdout.splitlines()
            if L.strip() and not L.startswith("??")]


# A prompt naming many real repositories would otherwise cost one `git
# status` each, and the hook's own registered budget in hooks.json is 10s.
# The product of these two must stay UNDER that: at 6 candidates x 3s the
# worst case was 18s, so the hook could be killed mid-check and warn about
# nothing -- reintroducing by timeout the silence the cap was added to
# prevent. 3 x 2 = 6s leaves headroom. Missing a warning because the hook
# died is strictly worse than missing the fourth candidate.
# The tool names a subagent dispatch arrives under. See main().
DISPATCH_TOOLS = {"Agent", "Task", "Workflow"}

MAX_CANDIDATES = 3
STATUS_TIMEOUT_S = 2


def candidates(prompt, cwd):
    """Directories this dispatch might hand the agent, nearest first.

    The prompt's paths come first: a cross-repo dispatch names its target
    there, and that is the case a cwd-only check misses.
    """
    out = []
    for m in RX_ABS_PATH.finditer(prompt or ""):
        p = m.group(1).rstrip("/\\.,;:)\"'`")
        if os.path.isdir(p) and p not in out:
            out.append(p)
    if cwd and os.path.isdir(cwd) and cwd not in out:
        out.append(cwd)
    return out[:MAX_CANDIDATES]


def _empty_diff(prompt, cwd):
    """(repository, diff spec) when the diff a brief names is empty, else None."""
    named = RX_REMOTE_DIFF.search(prompt)
    if not named:
        return None
    path = named.group("repo") or next(iter(candidates(prompt, cwd)), None)
    try:
        done = subprocess.run(
            ["git", "-C", path, "diff", "--quiet", named.group("spec"), "--"],
            capture_output=True, timeout=STATUS_TIMEOUT_S)
    except Exception:
        return None
    # 0 is an empty diff, 1 a diff, and anything else a spec git cannot read.
    return (path, named.group("spec")) if done.returncode == 0 else None


def _note(text):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "additionalContext": text}}))


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    # Both names, because the harness reports a subagent dispatch either
    # way. `no-fable-subagent.py` and `remind-brief-premises.py` register
    # for both for the same reason, and the latter's own source records
    # Agent-only as a bug it already had: "which meant the Task branch above
    # had never been reachable". Registering for one name is a false
    # negative on the very event this guards.
    if payload.get("tool_name") not in DISPATCH_TOOLS:
        return 0
    ti = payload.get("tool_input")
    if not isinstance(ti, dict):
        return 0

    # ANY isolation value exempts. `worktree` hands the agent a fresh tree
    # of its own and `remote` runs it elsewhere entirely, so in neither case
    # is the orchestrator's uncommitted work reachable. Keying on the
    # specific string `worktree` meant a remote launch drew a warning about
    # a local path it can never touch -- a spurious warning, which is how a
    # guard gets switched off.
    if str(ti.get("isolation") or "").strip():
        return 0

    prompt = str(ti.get("prompt") or "")
    cwd = payload.get("cwd") or os.getcwd()
    empty = _empty_diff(prompt, cwd)
    if empty:
        path, spec = empty
        _note(f"[flag-dispatch-over-uncommitted] `git diff {spec}` is empty in {path}, so this "
              "agent has nothing to read, and a review of nothing comes back clean "
              "(ai-config#3118). Commit the work, or name the right worktree, then send the "
              "brief. Disregard this if an empty diff is what the agent should confirm.")
        return 0
    if RX_READ_ONLY.search(prompt):
        return 0
    if payload["tool_name"] == "Workflow" and "isolation" in json.dumps(ti):
        return 0

    for path in candidates(prompt, cwd):
        lines = _dirty(path)
        if not lines:
            continue
        shown = "\n".join("      " + L for L in lines[:6])
        more = "" if len(lines) <= 6 else f"\n      ... and {len(lines) - 6} more"
        _note(
            "[flag-dispatch-over-uncommitted] This dispatch can write, "
            f"and {path} holds uncommitted work:\n\n{shown}{more}\n\n"
            "An agent told it may edit files cannot tell your "
            "uncommitted changes from its own scratch edits. A review "
            "agent that was permitted to mutate files 'provided it "
            "restores them' resolved that by running "
            "`git checkout -- .`, which destroyed a round of verified "
            "fixes; the next round then reported them as still "
            "outstanding, plus a commit message claiming a fix its "
            "tree no longer had.\n"
            "Commit first if this work should survive the dispatch. A "
            "commit is cheap and a lost tree is not.\n"
            "Disregard this when the dirty tree IS the subject -- "
            "asking an agent to review an uncommitted patch is exactly "
            "that, and is why this warns rather than blocks."
        )
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
