#!/usr/bin/env python3
"""Run the CI validators locally, deriving the list from .github/workflows/validate.yml.

Morrison-Lab/ai-config#1940 and #1262.

Before every push the same question comes up -- which local checks predict
CI? -- and the answer was assembled from memory, per PR, and was wrong three
times in one session (#1940: a wrapper sync missed, then semantic-line-breaks,
then a test suite whose dogfood assertion the production script never runs).
memories/preferences.md already says to take the list from validate.yml
"rather than from this bullet"; this script IS that derivation, so the list
cannot drift from CI and the ordering (#1262: every check after every edit,
in one block, with a visible denominator) cannot depend on anyone's memory.

What it runs, in order:

  1. Every `run:` step of the `validate` job (or the job named with --job),
     with the step's own `env:` and `working-directory:`. Multi-line `run: |`
     blocks execute under `bash -e -o pipefail`, the shell GitHub uses.
  2. A local equivalent for each sibling job that only `uses:` a reusable
     workflow or composite action, where one is known (the table below):
     the diff-scoped new-line-breaks check, whose script is vendored here. A
     `uses:` job with no vendored equivalent (lint-markdown and lint-qmd
     today) is listed as NOT RUN, and so is a `run:` step that reads a
     `${{ github.* }}` expression with no local value, so the denominator
     shows what CI checks that this run did not. Every sibling job's own
     `run:` steps are derived too, named `<job>: <step>`, with the pull
     request's base replaced by --base (ai-config#5656). A step that reads the PR description gets the caller's
     PR_BODY instead, or an empty one when that is unset.
  3. Every OTHER workflow FILE beside the one being derived (not a job
     inside it, which item 2 covers), listed as NOT RUN with its `on:`
     triggers (#1881). validate.yml is a plausible-looking complete list,
     and a check living in another workflow file is invisible to a runner
     that reads only validate.yml -- so the denominator names each other
     file, and a reader can see at a glance which of them fire on
     pull_request. --no-other-workflows drops them. A file that does not parse
     is BROKEN rather than NOT RUN, and fails the run, since CI would reject
     it too.

Which gates apply to which files is derived, not recalled (#3120). Each
`uses:` job declares its own file scope in the workflow (`with: globs` and
`with: paths-ignore`), so --changed intersects that scope with
`git diff --name-only <base>...HEAD` and reports every gate as SELECTED or
SKIPPED with the reason. The `validate` job declares no path filter in
validate.yml, so its checks are repo-wide and always selected. A gate is never
dropped silently: a run that selected two gates and a run that selected five
print different plans.

Test suites are the exception. Under --changed, a step that only runs
`python3 scripts/test_<name>.py` is skipped when that test neither names nor
loads a changed file (scripts/lib/changed_selection.py, #6413), and
scripts/test_hooks.py runs only the hook suites the change can affect, read
from RLV_CHANGED_FILES (#5087). A test that lists a directory always runs,
since what it reads cannot be told from its text. CI still runs every suite.

Each step sees GITHUB_ACTIONS=true, as on a runner, since hooks/_live.py keeps
some hooks quiet there and a suite can pass only without it (#7921). It also
sees RLV_LOCAL_RUN=1, for a test that must fail in CI where the machine cannot
run a case, and only say so here.

Steps whose name matches --skip (default: the dependency install, which needs
the network and is already satisfied locally) are skipped and counted. Where
pytest cannot be imported, the steps that call it are listed as not run, and
the run leaves no stamp for the push hook (ai-config#5524).

A dirty working tree is reported before anything runs: a check measured
against a tree an edit is about to change expires with the edit (#1262).
--require-clean turns that report into exit 2.

Steps run in a snapshot, not in the working tree (ai-config#4910). CI checks
out a commit, so a checker that lists `git ls-files` sees every file the PR
adds; run in place, the same checker never saw a new file that was not yet
`git add`ed, and passed a tree CI then failed. The snapshot is a detached
worktree at a throwaway commit holding the working tree as `git add -A` would
stage it (tracked edits plus untracked, non-ignored files), so a step sees
what CI will check out and nothing git ignores. Like CI's merge commit, HEAD
there is a commit no one authored. Checked-out submodules are linked in, not
copied. The index and refs are never written, and the worktree is removed
afterwards. --in-place runs in the working tree instead; a root with no git
commit runs in place and says so. The run also gets its own empty TMPDIR
(and TEMP, TMP), shared by its steps as a CI job's are, so a sentinel an
earlier run left behind cannot change a result (#4806).

Exit codes:
  0  every step that ran passed
  1  at least one step failed (its exit code, or "timeout", is in the table;
     the closing summary names it on a "FAILED:" line, or on a "broken:"
     line for an unparseable workflow file)
  2  the workflow could not be read or parsed, no job matched, --require-clean
     failed, or PyYAML is missing

Usage:
  python3 scripts/run-local-validation.py                  # run everything
  python3 scripts/run-local-validation.py --list           # show the derived plan
  python3 scripts/run-local-validation.py --only 'links|punctuation'
  python3 scripts/run-local-validation.py --base origin/main   # base for diff-scoped checks
  python3 scripts/run-local-validation.py --changed --list # gates the current diff selects
"""
from __future__ import annotations

import argparse
import contextlib
import fnmatch
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from changed_selection import Selector  # noqa: E402
from findbash import probe_bash  # noqa: E402
from git_config_env import add_git_config, disable_signing, drop_caller_checkout  # noqa: E402
import validation_stamp  # noqa: E402

_REQUIRES_CACHE = {}
PYTEST_STEP = re.compile(r"\bpython3 -m pytest\b")
PYTEST_MISSING = "python3 cannot import pytest, which the workflow installs; fix: python3 -m pip install pytest"

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WORKFLOW = ROOT / ".github" / "workflows" / "validate.yml"
DEFAULT_SKIP = r"^(?:[\w-]+: )?Install dependencies$"
# Steps whose command matches run after every other step (ai-config#5085).
# scripts/test_hooks.py runs all ~176 hooks/test-*.py suites and took over
# 500 s in a 4-CPU cloud container; run first, it used up a time-limited run
# before the cheap scripts/test_*.py steps got to report anything.
SLOW_COMMAND = re.compile(r"scripts/test_hooks\.py\b")
# A step that runs one test suite and nothing else.
TEST_COMMAND = re.compile(r"python3 (scripts/test_\w+\.py)")
LISTS_A_DIRECTORY = re.compile(r"glob\(|iterdir\(|os\.walk\(|os\.listdir\(|ls-files")
# Non-greedy to the closing `}}`, so a body carrying its own `}` (a fromJSON
# literal) still matches; `[^}]*` would silently pass such a step as runnable.
GITHUB_EXPRESSION = re.compile(r"\$\{\{.*?\}\}")

# ai-config#4015: this one expression resolves locally to the script's own
# --base, so substitute it before the unresolvable-expression check runs,
# rather than marking the whole step NOT RUN. `github.base_ref` is a bare
# branch name (no remote prefix), so strip one if `--base` carries it.
_BASE_REF_EXPRESSION = re.compile(
    r"\$\{\{\s*github\.base_ref\s*\|\|\s*github\.event\.repository\.default_branch\s*\}\}"
)

# ai-config#5656: the base of a step gated to pull_request events is --base here.
_PR_BASE = re.compile(r"\$\{\{\s*github\.event\.pull_request\.base\.sha\s*\}\}")
# The PR description and the token that re-reads it have no local value. The
# steps read these two variables as optional, so they are dropped from the
# step's `env:` and the caller's own environment shows through.
_PR_BODY_ENV = {"PR_BODY", "PR_BODY_TOKEN"}

# Local equivalents for jobs that only `uses:` a reusable workflow or a
# composite action. Keyed by a substring of the `uses:` reference; the value
# is a function of (job dict, args) returning (command, env) or None.
# `{base}` is the --base ref; `{globs}`, `{config}` come from the job's `with:`.


def _nlb_equivalent(job: Dict[str, Any], base: str) -> Optional[Dict[str, Any]]:
    step = next((s for s in job.get("steps", []) if "check-new-line-breaks" in str(s.get("uses", ""))), None)
    if step is None:
        return None
    with_ = step.get("with") or {}
    env = {
        "NLB_BASE_REF": base,
        "NLB_GLOBS": str(with_.get("globs") or "*.md"),
        "NLB_FAIL": str(with_.get("fail", "true")),
    }
    # Every input the composite action takes is forwarded; the vendored script
    # reads the same NLB_* names, so a job input this misses would make the
    # local run diverge from CI in one direction or the other (#1940 review
    # round 1 found paths-ignore missing: 201 generated codex-skills/*.md files
    # CI skips were being scanned locally).
    if with_.get("paths-ignore"):
        env["NLB_PATHS_IGNORE"] = str(with_["paths-ignore"])
    return {"command": "python3 scripts/vendor/gha-check-new-line-breaks.py", "env": env}


# A job that only `uses:` something gets a local equivalent when one can be
# run here. Two kinds:
#
#   FULL      the vendored script IS the pinned copy of what CI runs
#             (new-line-breaks; scripts/vendor/gha-check-new-line-breaks.py).
#   PARTIAL   the local command reproduces some of the action's checks and
#             not all of them. gha's lint-markdown action runs four
#             (markdownlint, code-block length, list-item splices, table
#             splits) and `markdownlint-cli2` is the first of them.
#
# A PARTIAL equivalent used to be refused outright, on the grounds that
# running one of four checks and printing a clean zero for the other three is
# the guessed-equivalent failure this runner exists to avoid. That reasoning
# holds for a SILENT partial and not for a labelled one -- and refusing it
# left the markdown gate absent from every markdown-only pre-push run, which
# is ai-config#3120 (CI then failed #3119 on MD046). So the partial runs, is
# tagged PARTIAL, and names the checks it does not cover, in the plan and in
# the summary.
DEFAULT_GLOBS = {
    # The action's own input default, used when the caller omits `globs:`.
    # Kept beside the equivalents so a job that declares no scope still has a
    # derived one rather than an implicit "everything".
    "check-new-line-breaks": "*.md",
    "lint-markdown": "*.md",
    "lint-qmd": "*.qmd",
}

# Checks the lint-markdown / lint-qmd actions run that `markdownlint-cli2`
# alone does not. Named in the output so the gap is visible rather than
# reported as a clean zero.
MARKDOWNLINT_UNCOVERED = (
    "code-block length, list-item splices, table splits"
)


def _markdownlint_equivalent(job: Dict[str, Any], base: str) -> Optional[Dict[str, Any]]:
    """A PARTIAL local stand-in for gha's lint-markdown / lint-qmd actions.

    The action selects files with `git ls-files -- <pathspec>`; markdownlint-cli2
    selects them with its own globber, where a git pathspec `*.md` (any depth)
    spells as `**/*.md` and a `paths-ignore` entry spells as a `!` negation."""
    globs, ignore = job_scope(job)
    config = str((_job_with(job) or {}).get("config-file") or "").strip()
    patterns = [f"'{_pathspec_to_glob(g)}'" for g in globs]
    patterns += [f"'!{i}'" for i in ignore]
    cmd = "npx --no-install markdownlint-cli2"
    if config:
        cmd += f" --config {config}"
    return {
        "command": cmd + " " + " ".join(patterns),
        "env": {},
        "partial": MARKDOWNLINT_UNCOVERED,
        "requires": "npx --no-install markdownlint-cli2 --help",
        "install_hint": "npm install --no-save markdownlint-cli2  (or: npm install -g markdownlint-cli2)",
    }


LOCAL_EQUIVALENTS = {
    "check-new-line-breaks": _nlb_equivalent,
    "lint-markdown": _markdownlint_equivalent,
    "lint-qmd": _markdownlint_equivalent,
    "antigravity-code-review": lambda j, b: None,
    "claude.yml": lambda j, b: None,
    "claude-code-review": lambda j, b: None,
    "detect-review-request": lambda j, b: None,
    # A model review run on GitHub; no local equivalent before a push.
    "opencode-code-review": lambda j, b: None,
    "check-caller-permissions": lambda j, b: None,
    # Dispatches missing PR runs on GitHub on a schedule; nothing to run before a push.
    "pr-ci-watchdog": lambda j, b: None,
    "cancel-superseded": lambda j, b: None,
    "cleanup-pr-previews": lambda j, b: None,
    "preview-deploy": lambda j, b: None,
    "preview.yml": lambda j, b: None,
    "quarto-publish": lambda j, b: None,
    "sync-shared-fragments": lambda j, b: None,
    # Labels issues on GitHub on a schedule; nothing to run before a push.
    "triage-backlog": lambda j, b: None,
    # Files an issue on GitHub when a scheduled run fails; nothing to run before a push.
    "open-failure-issue": lambda j, b: None,
    # Files an issue on GitHub when a run on main fails; nothing to run before a push.
    "report-main-failure": lambda j, b: None,
}


def _pathspec_to_glob(pathspec: str) -> str:
    """A git pathspec as a markdownlint-cli2 (fast-glob) pattern.

    `*.md` matches at any depth in git and only at the root in fast-glob, so
    it becomes `**/*.md`, which fast-glob matches at the root as well."""
    pathspec = pathspec.strip()
    if "/" not in pathspec and not pathspec.startswith("**"):
        return "**/" + pathspec
    return pathspec


def _job_with(job: Dict[str, Any]) -> Dict[str, Any]:
    """The `with:` of a reusable-workflow job, or of its non-`actions/` step."""
    if job.get("with"):
        return dict(job["with"])
    for step in job.get("steps", []) or []:
        uses = str(step.get("uses", ""))
        if uses and not uses.startswith("actions/") and step.get("with"):
            return dict(step["with"])
    return {}


def job_scope(job: Dict[str, Any]) -> tuple:
    """(globs, paths-ignore) for a `uses:` job, read out of the workflow.

    This is the derivation ai-config#3120 asks for: which files a gate covers
    is declared in validate.yml, so it is read from there rather than kept in
    a second copy anywhere -- including in the head of whoever is pushing."""
    with_ = _job_with(job)
    uses = _uses_of(job)
    raw = str(with_.get("globs") or "").strip()
    if not raw:
        raw = next((v for k, v in DEFAULT_GLOBS.items() if k in uses), "")
    globs = [g for g in raw.split() if g]
    ignore_raw = str(with_.get("paths-ignore") or "")
    ignore = [i.strip() for i in ignore_raw.replace("\n", ",").split(",") if i.strip()]
    return globs, ignore


def matches_scope(path: str, globs: List[str], paths_ignore: List[str]) -> bool:
    """Whether one repo-relative path falls inside a gate's declared scope.

    git pathspec semantics: a pattern with no `/` matches at any depth, so it
    is tested against the basename as well as the full path."""
    path = path.replace("\\", "/")
    for pattern in paths_ignore:
        if fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(path, pattern.rstrip("/*") + "/*"):
            return False
    for pattern in globs:
        if fnmatch.fnmatch(path, pattern):
            return True
        if "/" not in pattern and fnmatch.fnmatch(path.rsplit("/", 1)[-1], pattern):
            return True
    return False


def unaffected_test(step: "Step", root: Path, selector: Selector, changed: List[str]) -> bool:
    """Whether `step` only runs a test suite that no changed file can affect."""
    match = TEST_COMMAND.fullmatch(step.command.strip())
    if not match or SLOW_COMMAND.search(step.command):
        return False
    suite = root / match.group(1)
    if not suite.is_file() or LISTS_A_DIRECTORY.search(suite.read_text(encoding="utf-8")):
        return False
    return not selector.needed([match.group(1)], changed)


def changed_files(root: Path, base: str) -> Optional[List[str]]:
    """Files changed since the merge base with `base`, or None when unreadable.

    The working tree is compared, not HEAD, and untracked non-ignored files
    are added, so the set matches the snapshot the steps run in (#4910).

    None is not an empty diff. An empty list would select no scoped gate at
    all, which is the clean-verdict-over-an-empty-population failure
    (ai-config#3114); the caller reports the failure and selects everything."""
    try:
        merge_base = _git(root, "merge-base", base, "HEAD")
        # Both lists in repository-root terms, which the scope globs use.
        # --no-renames lists both sides of a rename, so the old path is not lost.
        out = _git(root, "diff", "--name-only", "--no-renames", merge_base) + "\n" + _git(
            root, "ls-files", "--others", "--exclude-standard", "--full-name", ":/")
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        print(f"warning: could not compute the changed-file list against {base} ({exc}); "
              "every gate is selected", file=sys.stderr)
        return None
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


@dataclass
class Step:
    name: str
    command: str
    env: Dict[str, str] = field(default_factory=dict)
    cwd: Optional[str] = None
    source: str = "validate"      # job the step was derived from
    runnable: bool = True          # False for a uses: job with no local equivalent
    note: str = ""
    kind: str = "step"            # "step" from the workflow, or "workflow-file" for another file's notice
    broken: bool = False           # a workflow-file notice whose file could not be parsed
    requires: Optional[str] = None
    install_hint: Optional[str] = None
    partial: Optional[str] = None
    globs: List[str] = field(default_factory=list)
    paths_ignore: List[str] = field(default_factory=list)


def _uses_of(job: Dict[str, Any]) -> str:
    if job.get("uses"):
        return str(job["uses"])
    for s in job.get("steps", []) or []:
        u = str(s.get("uses", ""))
        if u and not u.startswith("actions/"):
            return u
    return ""


def _run_step_of(s: Dict[str, Any], job_name: str, base: str) -> Step:
    """One `run:` step of a job, not runnable when an expression stays unresolved."""
    env = {k: str(v) for k, v in (s.get("env") or {}).items() if k not in _PR_BODY_ENV}
    local_base_ref = base.split("/", 1)[-1] if "/" in base else base

    def localize(text: str) -> str:
        return _PR_BASE.sub(lambda _: base, _BASE_REF_EXPRESSION.sub(local_base_ref, text))

    command = localize(str(s["run"]).rstrip("\n"))
    env = {k: localize(v) for k, v in env.items()}
    step = Step(
        name=str(s.get("name") or s["run"].strip().splitlines()[0]),
        command=command,
        env=env,
        cwd=s.get("working-directory"),
        source=job_name,
        globs=["*"],
        paths_ignore=[],
    )
    expression = GITHUB_EXPRESSION.search(step.command) or next(
        (m for m in (GITHUB_EXPRESSION.search(v) for v in env.values()) if m), None
    )
    if expression:
        # Name the expression that matched: `${{ secrets.GITHUB_TOKEN }}` is
        # something a user can supply locally, `${{ github.event.* }}` is not,
        # and a note that said `github.*` for both misdescribed the first.
        step.runnable = False
        step.note = f"reads `{expression.group(0)}`, which only a runner supplies"
    return step


def _action_step(job: Dict[str, Any], name: str, uses: str, base: str) -> Step:
    """A sibling job's action, as its local equivalent when one is known."""
    equivalent = next((fn(job, base) for key, fn in LOCAL_EQUIVALENTS.items() if key in uses), None)
    globs, paths_ignore = job_scope(job)
    if equivalent is None:
        return Step(name=name, command="", source=name, runnable=False,
                    note=f"no local equivalent for {uses}",
                    globs=globs, paths_ignore=paths_ignore)
    return Step(name=name, command=equivalent["command"], env=equivalent.get("env", {}), source=name,
                requires=equivalent.get("requires"), install_hint=equivalent.get("install_hint"),
                partial=equivalent.get("partial"),
                globs=globs, paths_ignore=paths_ignore)


def derive_steps(workflow: Dict[str, Any], job_name: str, base: str) -> List[Step]:
    """Derive the ordered step list from a parsed workflow document."""
    jobs = workflow.get("jobs") or {}
    if job_name not in jobs:
        raise KeyError(f"job {job_name!r} not found; jobs are: {', '.join(jobs) or '(none)'}")
    steps: List[Step] = []
    steps += [_run_step_of(s, job_name, base)
              for s in jobs[job_name].get("steps", []) or [] if s.get("run") is not None]
    for name, job in jobs.items():
        if name == job_name:
            continue
        uses = _uses_of(job)
        if uses:
            steps.append(_action_step(job, name, uses, base))
        # The job's own `run:` steps, with or without an action (ai-config#5656).
        for s in job.get("steps", []) or []:
            if s.get("run") is not None:
                step = _run_step_of(s, name, base)
                step.name = f"{name}: {step.name}"
                steps.append(step)
    return steps


def _triggers(doc: Dict[str, Any]) -> str:
    """The `on:` triggers of a parsed workflow, as text. PyYAML reads a bare
    `on:` key as the boolean True (YAML 1.1), so both spellings are checked."""
    on = doc.get("on", doc.get(True))
    if isinstance(on, (list, dict)):
        return ", ".join(str(k) for k in on)
    return str(on) if on is not None else "(none)"


def other_workflow_files(workflow_path: Path) -> List[Step]:
    """Every other workflow file beside `workflow_path`, as NOT RUN steps (#1881).

    Nothing in them is derived; the point is that the denominator names them,
    so a PR-blocking check that lives outside validate.yml cannot be silently
    absent from the plan."""
    out: List[Step] = []
    target = workflow_path.resolve()
    for path in sorted(list(workflow_path.parent.glob("*.yml")) + list(workflow_path.parent.glob("*.yaml"))):
        if path.resolve() == target:
            continue
        broken = False
        try:
            note = f"other workflow file, not derived (on: {_triggers(load_workflow(path))})"
        except RuntimeError as exc:
            # An unparseable workflow is a defect CI will reject, so it is a
            # failure here too, not a NOT RUN that run mode ignores.
            note = f"other workflow file could not be parsed: {exc}"
            broken = True
        out.append(Step(name=path.name, command="", source="workflow", runnable=False,
                        note=note, kind="workflow-file", broken=broken))
    return out


def _denominator(total: int, other_files: int, workflow: str, broken: int = 0) -> str:
    """The tally line. Steps from other workflow files are listed, not derived,
    so they are counted apart from the ones read out of `workflow`; a file that
    did not parse is counted as BROKEN rather than as listed."""
    derived = total - other_files
    line = f"{derived} step(s) derived from {workflow}"
    listed = other_files - broken
    if listed:
        line += f", plus {listed} other workflow file(s) listed as NOT RUN"
    if broken:
        line += f", plus {broken} other workflow file(s) BROKEN (could not be parsed)"
    return line


def load_workflow(path: Path) -> Dict[str, Any]:
    try:
        import yaml  # type: ignore
    except ImportError as exc:  # pragma: no cover - environment-dependent
        raise RuntimeError("PyYAML is required: pip install pyyaml") from exc
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise RuntimeError(f"cannot read {path}: {exc}") from exc
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise RuntimeError(f"cannot parse {path}: {exc}") from exc
    if not isinstance(doc, dict):
        raise RuntimeError(f"{path} did not parse to a mapping")
    return doc


_BASH: Optional[str] = None


def bash() -> str:
    """The bash that runs every step: one that sees this checkout's own paths.

    A bare "bash" on a Windows runner is the WSL launcher, which fails every
    step with "Windows Subsystem for Linux has no installed distributions",
    or, with a distribution installed, sees the checkout under /mnt/c
    (ai-config#3724). So probe: keep the first candidate that can find this
    script at its native path, and stop with an error when none can.
    """
    global _BASH
    if _BASH is None:
        found = probe_bash(("-c", 'test -f "$1"', "bash", Path(__file__).resolve().as_posix()))
        if found is None:
            sys.exit("error: no bash here can see this checkout's paths; "
                     "set AI_SESSION_BASH to one that can (Git Bash on Windows)")
        _BASH = found
    return _BASH


def run_step(step: Step, root: Path, timeout: Optional[float], tmpdir: Optional[str] = None,
             changed_listing: Optional[str] = None, in_snapshot: bool = False) -> int:
    env = dict(os.environ)
    # Steps run suites that commit in temp fixture repos, which must not
    # inherit a global commit.gpgsign=true (ai-config#5789).
    disable_signing(env)
    # snapshot() links each populated submodule into its worktree as a
    # symlink, and git 2.50 and later refuse to recurse into a submodule
    # whose path is a symlink, so a step's `git fetch` died with rc 128
    # (ai-config#5494). No check reads submodule history, so a snapshot run
    # fetches the superproject only; a step can still override this.
    if in_snapshot:
        add_git_config(env, "fetch.recurseSubmodules", "false")
    # The run's own empty temp directory, as a CI runner starts with one
    # (#4806); a step that sets TMPDIR, TEMP or TMP itself still wins.
    if tmpdir:
        for name in ("TMPDIR", "TEMP", "TMP"):
            env[name] = tmpdir
        # Hooks that a test starts must not write to this account's own records (ai-config#5307).
        env.update(AI_CONFIG_HOOK_LOG=os.path.join(tmpdir, "hook-log.jsonl"),
                   AI_CONFIG_LEDGER_DIR=os.path.join(tmpdir, "ledger"))
    # A step's git must reach only the tree the step runs in.
    drop_caller_checkout(env, tmpdir or tempfile.gettempdir())
    # --changed hands its file list to suites that select their own cases
    # (scripts/test_hooks.py); CI never sets it, so CI runs everything.
    env.pop("RLV_CHANGED_FILES", None)
    if changed_listing:
        env["RLV_CHANGED_FILES"] = changed_listing
    env.update(GITHUB_ACTIONS="true", RLV_LOCAL_RUN="1")
    env.update(step.env)
    cwd = root / step.cwd if step.cwd else root
    proc = subprocess.run(
        [bash(), "-e", "-o", "pipefail", "-c", step.command],
        cwd=str(cwd), env=env, timeout=timeout,
    )
    return proc.returncode


def _git(root: Path, *args: str, env: Optional[Dict[str, str]] = None) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          check=True, env=env).stdout.strip()


class SnapshotError(RuntimeError):
    """A git command building the snapshot failed; the run stops with exit 2."""


def _has_commit(root: Path) -> bool:
    try:
        _git(root, "rev-parse", "--verify", "-q", "HEAD")
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False
    return True


def checkout_head(root: Path) -> Optional[str]:
    """The checkout's branch and commit, or None when root has no commit."""
    if not _has_commit(root):
        return None
    return _git(root, "rev-parse", "--abbrev-ref", "HEAD") + " " + _git(root, "rev-parse", "HEAD")


def _populated_submodules(top: Path) -> List[str]:
    """Paths (relative to top) of the submodules checked out in the working tree."""
    gitmodules = top / ".gitmodules"
    if not gitmodules.is_file():
        return []
    proc = subprocess.run(["git", "-C", str(top), "config", "-f", str(gitmodules), "--get-regexp",
                           r"^submodule\..*\.path$"], capture_output=True, text=True)
    if proc.returncode == 1:  # no entry matched: a .gitmodules naming no submodule
        return []
    if proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, proc.args, proc.stdout, proc.stderr)
    paths = [line.split(" ", 1)[1] for line in proc.stdout.splitlines() if " " in line]
    return [p for p in paths if (top / p).is_dir() and any((top / p).iterdir())]


@contextlib.contextmanager
def snapshot(root: Path):
    """Yield where to run: root's place inside a detached worktree of the working tree.

    The worktree sits at a throwaway commit holding the working tree as
    `git add -A` would stage it, built under a temporary GIT_INDEX_FILE, so
    the real index and refs are never written (ai-config#4910). Its objects
    land in the repository's object store, unreferenced, for `git gc` to
    collect. Yields root itself, after saying why, when root has no commit to
    build on. Every git failure raises SnapshotError, and the worktree and
    its directory are removed on every exit path.
    """
    if not _has_commit(root):
        print(f"info: {root} has no git commit to snapshot; running in place", file=sys.stderr)
        yield root
        return
    holder = Path(tempfile.mkdtemp(prefix="rlv-snapshot-"))
    wt = holder / "tree"
    top = None
    try:
        try:
            top = Path(_git(root, "rev-parse", "--show-toplevel"))
            real_index = Path(_git(top, "rev-parse", "--git-path", "index"))
            if not real_index.is_absolute():
                real_index = top / real_index
            index = holder / "index"
            if real_index.is_file():
                shutil.copyfile(real_index, index)
            env = {**os.environ, "GIT_INDEX_FILE": str(index),
                   "GIT_AUTHOR_NAME": "rlv", "GIT_AUTHOR_EMAIL": "rlv@localhost",
                   "GIT_COMMITTER_NAME": "rlv", "GIT_COMMITTER_EMAIL": "rlv@localhost"}
            _git(top, "add", "-A", env=env)
            tree = _git(top, "write-tree", env=env)
            commit = _git(top, "commit-tree", tree, "-p", "HEAD", "-m", "run-local-validation snapshot", env=env)
            _git(top, "worktree", "add", "-q", "--detach", str(wt), commit)
            # A new worktree leaves each submodule empty; link the checked-out ones.
            for path in _populated_submodules(top):
                target = wt / path
                if not target.parent.is_dir():
                    continue  # the snapshot commit does not hold this submodule
                if target.is_dir():
                    target.rmdir()
                target.symlink_to(top / path, target_is_directory=True)
        except (subprocess.CalledProcessError, FileNotFoundError, OSError) as exc:
            detail = getattr(exc, "stderr", "") or ""
            raise SnapshotError(f"could not build the snapshot worktree: {exc} {detail.strip()}"
                                "; --in-place runs in the working tree instead") from exc
        yield wt / root.resolve().relative_to(top.resolve())
    finally:
        if top is not None and wt.exists():
            # Twice, since a `worktree add` stopped midway leaves the tree locked.
            proc = subprocess.run(["git", "-C", str(top), "worktree", "remove", "--force", "--force", str(wt)],
                                  capture_output=True, text=True)
            if proc.returncode != 0:
                print(f"warning: could not remove snapshot worktree {wt}: {proc.stderr.strip()}; "
                      "`git worktree prune` clears its record once the directory is gone",
                      file=sys.stderr)
        shutil.rmtree(holder, ignore_errors=True)


@contextlib.contextmanager
def exit_on_termination():
    """Turn SIGTERM and SIGHUP into SystemExit, so that snapshot() cleans up.

    Python's default action for both ends the process without running any
    `finally`, so a run stopped by `timeout` or by the harness left its
    snapshot worktree registered (ai-config#6822). The exit status stays
    128 plus the signal number. A signal the caller already ignores (nohup)
    stays ignored, and a second signal cannot interrupt the cleanup.
    """
    names = ("SIGTERM", "SIGHUP")  # Windows has no SIGHUP
    signals = [getattr(signal, name) for name in names if hasattr(signal, name)]
    previous = {s: signal.getsignal(s) for s in signals if signal.getsignal(s) != signal.SIG_IGN}

    def stop(signum, _frame):
        for s in previous:
            signal.signal(s, signal.SIG_IGN)
        raise SystemExit(128 + signum)

    for s in previous:
        signal.signal(s, stop)
    try:
        yield
    finally:
        for s, handler in previous.items():
            signal.signal(s, handler)


def dirty_tree(root: Path) -> List[str]:
    try:
        out = subprocess.run(["git", "status", "--porcelain"], cwd=str(root),
                             capture_output=True, text=True, check=True).stdout
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        # Observable, never silent: the caller's dirty-tree report is skipped,
        # and this line says so (shared/principles/fail-fast.md).
        print(f"warning: could not read git status in {root} ({exc}); "
              "skipping the dirty-tree check", file=sys.stderr)
        return []
    return [ln for ln in out.splitlines() if ln.strip()]


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("--workflow", default=str(DEFAULT_WORKFLOW))
    p.add_argument("--job", default="validate", help="job whose run: steps to execute (default: validate)")
    p.add_argument("--base", default="origin/main", help="base ref for diff-scoped checks (default: origin/main)")
    p.add_argument("--changed", action="store_true", help="gates the current diff selects")
    p.add_argument("--only", default=None, help="regex; run only derived steps whose name matches (other-workflow-file notices are always listed)")
    p.add_argument("--skip", default=DEFAULT_SKIP, help=f"regex; skip derived steps whose name matches (default: {DEFAULT_SKIP!r}; never an other-workflow-file notice)")
    p.add_argument("--list", action="store_true", help="print the derived plan and exit 0")
    p.add_argument("--no-other-workflows", action="store_true", help="do not list the other workflow files as NOT RUN (#1881)")
    p.add_argument("--require-clean", action="store_true", help="exit 2 instead of warning when the working tree is dirty")
    p.add_argument("--timeout", type=float, default=None, help="per-step timeout in seconds")
    p.add_argument("--in-place", action="store_true",
                   help="run in the working tree, not a snapshot of it (#4910); misses files git does not track")
    p.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    return p.parse_args(argv)



def probe_passes(command: str) -> bool:
    """Whether COMMAND exits 0 in the shell the steps use, asked once per run."""
    if command not in _REQUIRES_CACHE:
        proc = subprocess.run([bash(), "-c", command], capture_output=True, text=True)
        _REQUIRES_CACHE[command] = (proc.returncode == 0)
    return _REQUIRES_CACHE[command]


def availability_note(step):
    """The parenthetical a listed step carries when its tool was not probed."""
    if step.note == "availability checked at run time":
        return f" ({step.note})"
    return ""

def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    root = Path(args.root)
    try:
        workflow = load_workflow(Path(args.workflow))
        steps = derive_steps(workflow, args.job, args.base)
        if not args.no_other_workflows:
            steps += other_workflow_files(Path(args.workflow))
    except (RuntimeError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    only = re.compile(args.only) if args.only else None
    skip = re.compile(args.skip) if args.skip else None

    changed = changed_files(root, args.base) if args.changed else None
    if args.changed and changed is not None and not changed:
        print(f"info: no files changed against {args.base}; every gate is selected", file=sys.stderr)
        changed = None
    selector = Selector(root) if changed else None

    plan = []
    for s in steps:
        if s.kind == "workflow-file":
            plan.append((s, False, ""))
            continue
        if only and not only.search(s.name):
            continue

        skipped = False
        reason = ""

        if skip and skip.search(s.name):
            skipped = True
            reason = "matched --skip"
        elif args.changed and changed is not None:
            if s.globs and not any(matches_scope(f, s.globs, s.paths_ignore) for f in changed):
                skipped = True
                reason = "no scoped files changed"
            elif selector and unaffected_test(s, root, selector, changed):
                skipped = True
                reason = "names and loads no changed file"

        if not skipped and s.requires:
            if args.list:
                s.note = "availability checked at run time"
            elif not probe_passes(s.requires):
                skipped = True
                reason = f"missing tool; fix: {s.install_hint}"

        # The step that installs pytest is skipped here, and a step that cannot
        # start says nothing about the change under review (ai-config#5524).
        if (s.runnable and not skipped and not args.list and PYTEST_STEP.search(s.command)
                and not probe_passes("python3 -c 'import pytest'")):
            s.runnable = False
            s.note = PYTEST_MISSING

        plan.append((s, skipped, reason))

    # Stable: only the slow steps move, to the end (ai-config#5085).
    plan.sort(key=lambda item: bool(SLOW_COMMAND.search(item[0].command)))

    if args.list:
        for s, skipped, reason in plan:
            if skipped:
                tag = "SKIP"
                detail = reason
            elif s.broken:
                tag = "BROKEN"
                detail = s.note
            elif not s.runnable:
                tag = "NOT RUN"
                detail = s.note
            elif s.partial:
                tag = "PARTIAL"
                detail = s.command.splitlines()[0] + f" (misses {s.partial})"
                detail += availability_note(s)
            else:
                tag = "RUN"
                detail = s.command.splitlines()[0] + availability_note(s)
            print(f"{tag:8} [{s.source}] {s.name}: {detail}")
        print(_denominator(len(plan), sum(1 for s, _, _ in plan if s.kind == "workflow-file"), args.workflow,
                          broken=sum(1 for s, _, _ in plan if s.broken)))
        return 0

    dirty = dirty_tree(root)
    if dirty:
        msg = f"working tree has {len(dirty)} uncommitted change(s); a result measured now expires with the next edit (#1262)"
        if args.require_clean:
            print(f"error: {msg}", file=sys.stderr)
            return 2
        print(f"warning: {msg}", file=sys.stderr)

    before = checkout_head(root)
    rc = _run_plan(plan, root, changed, args)
    after = checkout_head(root)
    if after == before:
        return rc
    # A test once committed the caller's work tree as "fix" (ai-config#6363).
    print(f"FAIL: this checkout moved during the run, from {before} to {after}. "
          "A step ran git here instead of in its own fixture, or another session "
          "worked in this checkout meanwhile; `git reflog` shows which. "
          "`git reset --soft <old commit>` undoes a stray commit and keeps its changes.")
    return 1


def unnarrowed(args: argparse.Namespace) -> bool:
    """True when the run covered every step that CI's plan selects."""
    return (args.only is None and args.skip == DEFAULT_SKIP and not args.in_place
            and args.job == "validate")


def _pushed_tree(root: Path) -> Optional[str]:
    """HEAD's tree, or None when there is no commit or a tracked file has uncommitted edits."""
    if not _has_commit(root) or _git(root, "status", "--porcelain", "--untracked-files=no"):
        return None
    return validation_stamp.tree(root)


def _record_outcomes(root: Path, checked: str, head: Optional[str], outcomes: Dict[str, bool]) -> None:
    """Record the outcomes under the tree CHECKED, and the failures under HEAD's tree too.

    An untracked scratch file makes the checked tree differ from HEAD's, though
    a push sends HEAD. A pass is not carried over, since the file may have
    caused it. HEAD is read before the steps run, so a commit made meanwhile
    does not inherit their failures.
    """
    validation_stamp.write_outcomes(root, checked, outcomes)
    if head not in (None, checked):
        failures = {name: passed for name, passed in outcomes.items() if not passed}
        validation_stamp.write_outcomes(root, head, failures)


def _run_plan(plan, root: Path, changed: Optional[List[str]], args: argparse.Namespace) -> int:
    place = contextlib.nullcontext(root) if args.in_place else snapshot(root)
    try:
        with exit_on_termination(), place as run_root, \
                tempfile.TemporaryDirectory(prefix="rlv-tmp-", ignore_cleanup_errors=True) as tmpdir, \
                tempfile.TemporaryDirectory(prefix="rlv-changed-", ignore_cleanup_errors=True) as aside:
            listing = None
            if changed:
                listing = str(Path(aside) / "changed-files.txt")
                Path(listing).write_text("\n".join(changed) + "\n", encoding="utf-8")
            head = _pushed_tree(root)
            outcomes = _execute(plan, run_root, tmpdir, listing, args)
            rc = 0 if all(outcomes.values()) else 1
            if not args.in_place and _has_commit(run_root):
                # What failed, for the same hook (ai-config#7783).
                try:
                    _record_outcomes(root, validation_stamp.tree(run_root), head, outcomes)
                except (OSError, subprocess.CalledProcessError) as exc:
                    print(f"warning: the failure record for the push hook could not be "
                          f"written: {exc}", file=sys.stderr)
            if any(s.note == PYTEST_MISSING for s, _, _ in plan):
                print("warning: the pytest steps did not run, so this run leaves no stamp "
                      "for the push hook", file=sys.stderr)
            elif rc == 0 and unnarrowed(args) and _has_commit(run_root):
                # What passed, for hooks/no-unvalidated-hook-push.py (ai-config#6320).
                try:
                    validation_stamp.write(root, validation_stamp.tree(run_root))
                except (OSError, subprocess.CalledProcessError) as exc:
                    print(f"warning: every step passed, but the stamp for the push hook "
                          f"could not be written: {exc}", file=sys.stderr)
            return rc
    except SnapshotError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _execute(plan, root: Path, tmpdir: str, listing: Optional[str],
             args: argparse.Namespace) -> Dict[str, bool]:
    """Run the plan, print its summary, and map each step run to whether it passed."""
    print(f"info: running in {root}", file=sys.stderr)
    results = []
    for s, skipped, reason in plan:
        if skipped:
            results.append((s, "skip", 0.0, reason))
            continue
        if s.broken:
            results.append((s, "broken", 0.0, ""))
            continue
        if not s.runnable:
            results.append((s, "not run", 0.0, ""))
            continue
        print(f"==> [{s.source}] {s.name}", flush=True)
        t0 = time.monotonic()
        try:
            rc = run_step(s, root, args.timeout, tmpdir, listing, in_snapshot=not args.in_place)
        except subprocess.TimeoutExpired:
            rc = "timeout"
        secs = time.monotonic() - t0
        results.append((s, rc, secs, ""))
        # One line per finished step, so a run killed by an outer timeout
        # still shows which steps passed or failed (ai-config#5085).
        print(f"<== [{s.source}] {s.name}: rc {rc} in {secs:.1f}s", flush=True)

    print()
    print(f"{'step':60} {'rc':>8} {'seconds':>8}")
    for s, rc, secs, _ in results:
        print(f"{s.name[:60]:60} {str(rc):>8} {secs:8.1f}")
    failed = [r for r in results if r[1] not in (0, "skip", "not run")]
    skipped_n = sum(1 for r in results if r[1] == "skip")
    not_run = [r for r in results if r[1] == "not run"]
    ran = len(results) - skipped_n - len(not_run)
    print(f"\n{ran - len(failed)} passed, {len(failed)} failed, {skipped_n} skipped, "
          f"{len(not_run)} not runnable locally, of "
          + _denominator(len(results), sum(1 for s, _, _, _ in results if s.kind == "workflow-file"), args.workflow,
                         broken=sum(1 for s, _, _, _ in results if s.broken)))
    for s, rc, _, _ in failed:
        if rc != "broken":  # broken steps get their own line below
            print(f"  FAILED: {s.name} (rc {rc})")
    for s, rc, _, reason in results:
        if rc == "skip" and reason:
            print(f"  skipped: {s.name} ({reason})")
    for s, _, _, _ in not_run:
        print(f"  not run: {s.name} ({s.note})")
    for s, rc, _, _ in results:
        if rc == "broken":
            print(f"  broken: {s.name} ({s.note})")
    for s, rc, _, _ in results:
        if rc == 0 and s.partial:
            print(f"  partial: {s.name} (misses {s.partial})")
    outcomes: Dict[str, bool] = {}
    for s, rc, _, _ in results:
        if rc not in ("skip", "not run"):
            outcomes[s.name] = rc == 0 and outcomes.get(s.name, True)
    return outcomes


if __name__ == "__main__":
    sys.exit(main())
