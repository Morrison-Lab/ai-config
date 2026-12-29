"""Lint the R code a push adds, for the hook that gates pushes (ai-config#7603).

Runs gha's own `lint-changed-lines.R` with the settings of the repository's
`lint-changed-lines` workflow, and returns (name, status, output) with status
ok | fail | error, where `error` means that the lint did not run.

What keeps a local run close to CI's:

- The lab's linters are read from the `lms` folder of Morrison-Lab/psc at the
  commit the workflow's `lms-ref` names, never from an installed `lms`, which
  can be years behind the pin. Nothing is installed.
- That commit must be in psc's `main`. GitHub also serves a fork's commits
  through the parent repository, and this code runs what it reads.
- Where the answer could differ from CI's, the lint does not run and says why:
  uncommitted edits to a changed file, a workflow input that is an expression,
  a `path` input, or a `.lintr` file that lintr would run as code and that the
  branch, or an untracked file, may have changed.
- In an R package that CI installs first, a name lintr does not know is not
  reported.

R starts without the repository's `.Rprofile` and `.Renviron`, for the same
reason.
"""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time

NAME = "lint-changed-lines"
SCRIPT = os.path.join("lint-changed-lines", "lint-changed-lines.R")
SOURCE_READER = os.path.join("lint-changed-lines", "lms-from-source.R")
PSC_URL = "https://github.com/Morrison-Lab/psc.git"
DEFAULT_PATTERN = "[.][Rr]$"
COMMIT = re.compile(r"[0-9a-f]{40}")
FINDING = re.compile(r"^::(?:error|warning|notice) file=", re.MULTILINE)
# lintr prints a finding's place twice, in the annotation and again before its text.
REPEATED_PLACE = re.compile(r"^(::\w+ file=[^\n]*?,line=\d+,col=\d+::)file=[^\n]*?,line=\d+,col=\d+,", re.MULTILINE)
LINT_CONFIG = re.compile(r"(?:^|/)[.]lintr(?:[.]R)?$")
LINT_CONFIG_PATHS = (":(glob)**/.lintr", ":(glob)**/.lintr.R")
# A `.lintr` that reads another file of the repository, which a branch may change.
READS_CODE = r"(source|load_all|parse|eval|readRDS|load)[[:space:]]*[(]"
# Inputs that change what is linted, or how.
NEEDED_INPUTS = {"lms-ref", "file-pattern", "path", "fail", "install-package"}
# Seconds for the whole lint. The hook has 120, and fetches gha first.
BUDGET = 70


class Clock:
    """The seconds left for one lint, shared by all its steps."""

    def __init__(self, seconds: float):
        self.end = time.monotonic() + seconds

    def left(self) -> float:
        return max(self.end - time.monotonic(), 0.1)


def run_git(where: list[str], args: tuple, clock: Clock, empty: tuple = ()) -> str | None:
    """git's output, or None when it fails or the time runs out.

    An exit status in `empty` counts as an empty answer, not a failure."""
    try:
        done = subprocess.run(["git", *where, *args], capture_output=True, encoding="utf-8",
                              errors="replace", timeout=clock.left(),
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode in empty:
        return ""
    return done.stdout if done.returncode == 0 else None


def git(root: str, *args: str, clock: Clock, empty: tuple = ()) -> str | None:
    """`run_git` in the working tree `root`."""
    return run_git(["-C", root], args, clock, empty)


def git_bare(clone: str, *args: str, clock: Clock) -> str | None:
    """`run_git` on a bare clone, named outright: with `safe.bareRepository=explicit`,
    git refuses one it finds by itself."""
    return run_git([f"--git-dir={clone}"], args, clock)


def names(listing: str) -> set[str]:
    return {name for name in listing.split("\0") if name}


def why_not(git_root: str, start: str, wanted: list[str], changed: set[str], clock: Clock) -> str | None:
    """Why a lint here would not show what CI will say, or None."""
    # Ignored files count too: lintr reads a `.lintr` whatever git thinks of it.
    stray = git(git_root, "ls-files", "--others", "-z", "--", *LINT_CONFIG_PATHS, clock=clock)
    edited = git(git_root, "diff", "--name-only", "-z", "HEAD", clock=clock)
    configs = git(git_root, "grep", "-lzE", READS_CODE, start, "--", *LINT_CONFIG_PATHS,
                  clock=clock, empty=(1,))  # 1: nothing matched
    if stray is None or edited is None or configs is None:
        return "git could not list the repository's files"
    if stray or any(LINT_CONFIG.search(name) for name in changed):
        return "this branch or folder has its own `.lintr` file, which lintr runs as code"
    if configs:
        return "the repository's `.lintr` file loads other code, which this branch may have changed"
    unsaved = sorted(names(edited).intersection(wanted))
    if unsaved:
        return f"`{unsaved[0]}` has uncommitted edits, and the lint reads those instead of what this push carries"
    return None


def remove_tree(folder: str) -> None:
    """Delete `folder`. Git's object files are read-only, and Windows deletes no read-only file."""
    if os.name == "nt":
        for root, _, names in os.walk(folder):
            for name in names:
                with contextlib.suppress(OSError):  # another push removed it
                    os.chmod(os.path.join(root, name), 0o600)
    shutil.rmtree(folder, ignore_errors=True)


def open_clone(cache: str, url: str, clock: Clock) -> str | None:
    """A bare clone of psc's main without its file contents, made whole or not at all."""
    clone = os.path.join(cache, "psc.git")
    if os.path.isdir(clone):
        if git_bare(clone, "rev-parse", "--verify", "--quiet", "main", clock=clock):
            return clone
        remove_tree(clone)
    part = tempfile.mkdtemp(dir=cache)
    made = os.path.join(part, "psc.git")
    if git(cache, "clone", "-q", "--bare", "--filter=blob:none", "--single-branch", "--branch", "main",
           url, made, clock=clock) is not None:
        try:
            os.rename(made, clone)
        except OSError:
            pass  # another push made it first
    remove_tree(part)
    return clone if os.path.isdir(clone) else None


def lms_folder(ref: str, cache: str, clock: Clock, url: str = PSC_URL) -> str | None:
    """The `lms` package source at commit `ref` of psc's main, or None."""
    if not COMMIT.fullmatch(ref):
        return None
    cache = os.path.join(cache, "lms")
    dest = os.path.join(cache, ref)
    if os.path.isdir(dest):
        return os.path.join(dest, "lms")
    part = None
    try:
        os.makedirs(cache, exist_ok=True)
        clone = open_clone(cache, url, clock)
        if clone is None:
            return None
        in_main = ("merge-base", "--is-ancestor", ref, "main")
        if git_bare(clone, *in_main, clock=clock) is None:
            git_bare(clone, "fetch", "-q", "origin", "+main:main", clock=clock)
            if git_bare(clone, *in_main, clock=clock) is None:
                return None
        # Unpack beside the final folder, so a run that stops halfway leaves no half copy.
        part = tempfile.mkdtemp(dir=cache)
        archive = os.path.join(part, "lms.tar")
        if git_bare(clone, "archive", "-o", archive, ref, "lms/R", clock=clock) is None:
            return None
        with tarfile.open(archive) as tar:
            tar.extractall(part, filter="data")
        os.remove(archive)
        try:
            os.rename(part, dest)
        except OSError:
            pass  # another push made it first
        return os.path.join(dest, "lms")
    except (OSError, tarfile.TarError, TypeError):  # TypeError: a Python with no `filter`
        return None
    finally:
        if part:
            remove_tree(part)


def readable(output: str, git_root: str) -> str:
    """lintr's findings with each place given once, relative to the repository."""
    for root in {git_root, os.path.realpath(git_root)}:
        output = output.replace(f"file={root}/", "file=")
    return REPEATED_PLACE.sub(r"\1", output).strip()


def r_environment(base: str, pattern: str, lms: str | None) -> dict:
    """The environment for gha's script, without this shell's lint or pull request settings."""
    dropped = ("LINT_", "PR_NUMBER", "GITHUB_REPOSITORY", "GITHUB_ACTION_PATH")
    env = {k: v for k, v in os.environ.items() if not k.startswith(dropped)}
    env.update(LINT_BASE=base, LINT_FILE_PATTERN=pattern, LINT_FAIL="true",
               GITHUB_ACTIONS="true",  # lintr then prints `::warning file=...` lines
               RENV_CONFIG_AUTOLOADER_ENABLED="false",
               R_ENVIRON_USER=os.path.join(os.path.expanduser("~"), ".Renviron"))
    if lms:
        env["LINT_LMS_DIR"] = lms
    return env


def run_lint(git_root: str, gha_dir: str, base: str, inputs: dict, dropped: set, gated: bool,
             cache: str, url: str = PSC_URL) -> tuple[str, str, str]:
    """Lint the changed lines as the workflow with these `inputs` would.

    `dropped` names the inputs whose value only CI can work out."""
    if inputs.get("fail") == "false" and not gated:
        return NAME, "ok", ""  # CI reports these lints and passes
    unknown = sorted(dropped.intersection(NEEDED_INPUTS))
    if unknown:
        return NAME, "error", f"its `{unknown[0]}` input is not a plain value"
    clock = Clock(BUDGET)
    start = (git(git_root, "merge-base", base, "HEAD", clock=clock) or "").strip()
    listing = git(git_root, "diff", "--name-only", "--diff-filter=d", "-z", start, clock=clock) if start else None
    if listing is None:
        return NAME, "error", "git could not list the changed files"
    changed = names(listing)
    pattern = inputs.get("file-pattern") or DEFAULT_PATTERN
    try:
        wanted = [name for name in changed if re.search(pattern, name) and not LINT_CONFIG.search(name)]
    except re.error:
        return NAME, "error", "its file-pattern is not a pattern this hook can read"
    if not wanted:
        return NAME, "ok", ""
    if inputs.get("path", ".") != ".":
        return NAME, "error", "its `path` input names a subfolder"
    why = why_not(git_root, start, wanted, changed, clock)
    if why:
        return NAME, "error", why
    if shutil.which("Rscript") is None:
        return NAME, "error", "no `Rscript` program"
    lms = None
    if inputs.get("lms-ref"):
        if not os.path.isfile(os.path.join(gha_dir, SOURCE_READER)):
            return NAME, "error", "this gha checkout cannot read the lab's linters from a folder"
        lms = lms_folder(inputs["lms-ref"], cache, clock, url)
        if lms is None:
            return NAME, "error", "could not read the lab's linters at the workflow's `lms-ref` from psc's main"
    try:
        done = subprocess.run(["Rscript", "--no-init-file", os.path.join(gha_dir, SCRIPT)],
                              capture_output=True, encoding="utf-8", errors="replace", cwd=git_root,
                              env=r_environment(base, pattern, lms), timeout=clock.left())
    except subprocess.TimeoutExpired:
        return NAME, "error", f"it did not finish in {BUDGET} seconds"
    except OSError as exc:
        return NAME, "error", str(exc)
    if done.returncode == 0:
        return NAME, "ok", done.stdout.strip()
    if not FINDING.search(done.stdout):
        # A missing package or another R error, not a lint.
        last = (done.stderr.strip().splitlines() or ["no output"])
        return NAME, "error", " ".join(last[-2:])[:200]
    found = readable(done.stdout, git_root)
    # CI installs a package before it lints, so there lintr knows the package's own functions.
    if inputs.get("install-package") != "false" and os.path.isfile(os.path.join(git_root, "DESCRIPTION")):
        sure = [line for line in found.splitlines() if FINDING.match(line) and "[object_usage_linter]" not in line]
        if not sure:
            return NAME, "error", "it found only names it does not know, and CI installs this package first"
        found = "\n".join(sure)
    return NAME, "fail", found
