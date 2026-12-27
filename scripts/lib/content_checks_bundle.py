"""Run gha's bundle of content checks on a push, for the hook that gates pushes.

Morrison-Lab/gha's `content-checks.yml` runs every diff-scoped content check from one job,
with the settings in the repository's `.github/content-checks.yml`. This module runs the same
script, `content-checks/run-content-checks.py`, from a cached gha checkout
(ai-config#4760), and returns one result per check:

    (name, status, output)   status: ok | fail | warn | body | error

- `fail`: the check failed, so CI fails.
- `warn`: the check passed and printed a warning, which fails CI only where the
  repository runs gha's annotation gate.
- `body`: the check failed, and a line in the pull request's description or one of its
  labels can clear it. A push can come before either, so this is not a failure yet.
- `error`: the check did not run.

The bundle takes about 30 seconds one check at a time, so the checks run in shards.
"""
from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

NAME = "content-checks"
RUNNER = os.path.join("content-checks", "run-content-checks.py")
DEFAULT_CONFIG = ".github/content-checks.yml"
# Under the hook's 120 seconds, with time left to fetch gha.
TIMEOUT = 80
# Inputs that name a file to write or a server to ask, which no caller sets.
REFUSED_INPUTS = {"output-json", "output-markdown", "index-url"}
LEAVES_REPO = re.compile(r"(?:^|[\s,])(?:[/~]|[A-Za-z]:[/\\])|(?:^|[\s,/\\])\.\.(?:[/\\\s,]|$)")
# What run-check.sh prints around each check's output.
SECTION = re.compile(r"^::group::(?P<name>check-[\w.-]+)\n(?P<body>.*?)^::endgroup::\n\| (?P=name) \| (?P<result>\w+) \|",
                     re.DOTALL | re.MULTILINE)
WARNING = re.compile(r"^::warning\b")
# A check that had nothing to read warns that it skipped. CI, which checks out the submodules, may not.
SKIPPED = re.compile(r"^::warning\b[^:]*::Skipping\b")


def unsafe_config(path: str) -> str | None:
    """Why the repository's config must not be run here, or None.

    The checks read the files their inputs name, and their findings reach the transcript, so
    an input may only name a path inside the repository."""
    if not os.path.isfile(path):
        return None
    try:
        import yaml
    except ImportError:
        return "PyYAML is not installed; run `pip install pyyaml`"
    try:
        with open(path, encoding="utf-8") as handle:
            pending = [("", yaml.safe_load(handle))]
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return "its config cannot be read"
    while pending:
        key, value = pending.pop()
        if isinstance(value, dict):
            pending.extend((str(k), v) for k, v in value.items())
        elif isinstance(value, list):
            pending.extend((key, v) for v in value)
        elif key in REFUSED_INPUTS:
            return f"its config sets `{key}`"
        elif isinstance(value, str) and LEAVES_REPO.search(value):
            return "a value in its config can name a file outside the repository"
    return None


def takes_description(gha_dir: str, name: str) -> bool:
    """True when the check reads the pull request's description, or a label can lift it."""
    try:
        with open(os.path.join(gha_dir, name, "action.yml"), encoding="utf-8") as handle:
            return bool(re.search(r"^  (?:pr-body|exempt):", handle.read(), re.MULTILINE))
    except OSError:
        return False


def _stop(proc: subprocess.Popen) -> None:
    """Stop the runner and the check it started."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (AttributeError, OSError):  # Windows has no process groups to signal
        proc.kill()


def _run(command: list[str], git_root: str, env: dict, timeout: float) -> tuple[int | None, str]:
    """Return (exit code, output); the code is None after a timeout, and the output partial."""
    with tempfile.TemporaryFile() as sink:
        proc = subprocess.Popen(command, cwd=git_root, env=env, stdin=subprocess.DEVNULL,
                                stdout=sink, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code: int | None = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _stop(proc)
            proc.wait()
            code = None
        sink.seek(0)
        return code, sink.read().decode("utf-8", "replace").replace("\r\n", "\n")


def read_sections(output: str, gha_dir: str) -> list[tuple[str, str, str]]:
    """One (name, status, output) for each check whose section is complete."""
    results = []
    for match in SECTION.finditer(output):
        name, body = match["name"], match["body"].strip()
        warnings = [ln for ln in body.splitlines() if WARNING.match(ln) and not SKIPPED.match(ln)]
        if match["result"] == "FAIL":
            results.append((name, "body" if takes_description(gha_dir, name) else "fail", body))
        elif warnings:
            results.append((name, "warn", "\n".join(warnings)))
        else:
            results.append((name, "ok", body))
    return results


def run_bundle(git_root: str, gha_dir: str, base: str, inputs: dict[str, str],
               elsewhere: set[str], timeout: float = TIMEOUT) -> list[tuple[str, str, str]]:
    """Run the bundle's checks against `base`, and return a result for each.

    `inputs` are the calling workflow's own, and `elsewhere` names the checks that the hook
    already runs from a workflow of their own."""
    def not_run(why: str) -> list[tuple[str, str, str]]:
        return [(NAME, "error", why)]

    runner = os.path.join(gha_dir, RUNNER)
    if not os.path.isfile(runner):
        return not_run(f"{RUNNER} not found in gha checkout")
    config = inputs.get("config", DEFAULT_CONFIG)
    if LEAVES_REPO.search(config):
        return not_run("its config is outside the repository")
    unsafe = unsafe_config(os.path.join(git_root, config))
    if unsafe:
        return not_run(unsafe)
    # The runner writes its table to the job summary when one is set, and reads the
    # pull request with this token; neither belongs to a push.
    dropped = ("GITHUB_STEP_SUMMARY", "RUN_CHECK_SUMMARY", "PR_BODY_TOKEN")
    env = {k: v for k, v in os.environ.items() if k not in dropped}
    command = [sys.executable, "-u", runner, "--base-ref", base, "--config", config]
    try:
        code, listed = _run(command + ["--list"], git_root, env, 20)
        if code != 0:
            return not_run(" ".join(listed.split())[-300:] or "the bundle could not list its checks")
        only = set(inputs.get("only", "").split())
        names = [n for n in listed.split("\n") if re.fullmatch(r"check-[\w.-]+", n)
                 and n not in elsewhere and (not only or n in only)]
        if not names:
            return []
        count = min(len(names), max(2, os.cpu_count() or 2))
        shards = [names[i::count] for i in range(count)]
        with ThreadPoolExecutor(max_workers=count) as pool:
            outputs = list(pool.map(
                lambda shard: _run(command + [a for n in shard for a in ("--only", n)], git_root, env, timeout),
                shards))
    except OSError as exc:
        return not_run(str(exc))
    results = sorted(r for _, output in outputs for r in read_sections(output, gha_dir))
    unfinished = sorted(set(names) - {name for name, _, _ in results})
    if unfinished:
        late = any(code is None for code, _ in outputs)
        why = f"timed out after {timeout:g}s" if late else "stopped early"
        results.append((NAME, "error", f"{why} with {len(unfinished)} of {len(names)} checks left: "
                        + ", ".join(unfinished[:5]) + (", ..." if len(unfinished) > 5 else "")))
    return results
