#!/usr/bin/env python3
"""Tests for scripts/run-local-validation.py (Morrison-Lab/ai-config#1940, #1262)."""
import importlib.util
import io
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).parent / "run-local-validation.py"
spec = importlib.util.spec_from_file_location("run_local_validation", SCRIPT)
rlv = importlib.util.module_from_spec(spec)
# Registered before exec: the script uses dataclasses under
# `from __future__ import annotations`, and dataclasses resolves the
# module's namespace through sys.modules.
sys.modules[spec.name] = rlv
spec.loader.exec_module(rlv)

passes = 0
failures = 0


def check(name, cond):
    global passes, failures
    if cond:
        passes += 1
        print(f"PASS: {name}")
    else:
        failures += 1
        print(f"FAIL: {name}")


FIXTURE = """
name: validate
on: [push]
jobs:
  validate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@abc
      - name: Install dependencies
        run: pip install pyyaml
      - name: Passing step
        run: exit 0
      - name: Failing step
        env:
          RC: "3"
        run: exit 3
      - name: Multi-line step
        run: |
          echo one
          echo two > touched
      - name: Runner-only step
        run: echo "${{ github.event.pull_request.number }}"
      - name: Sub-directory step
        working-directory: sub
        run: test "$(basename "$PWD")" = sub
      - name: Token-env step
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        run: echo "$GITHUB_TOKEN"
      - name: Base-ref step
        run: |
          BASE="${{ github.base_ref || github.event.repository.default_branch }}"
          echo "$BASE"
  new-line-breaks:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@abc
      - name: Check new markdown lines
        uses: Morrison-Lab/gha/check-new-line-breaks@deadbeef
        with:
          globs: '*.md *.qmd'
          paths-ignore: 'codex-skills/**,docs/**'
          fail: 'true'
      - name: Check added punctuation
        run: python3 punct.py --base "${{ github.event.pull_request.base.sha }}"
      - name: Check the description
        env:
          PR_BODY: ${{ github.event.pull_request.body }}
          PR_BODY_TOKEN: ${{ github.token }}
          MODE: strict
          BASE: ${{ github.event.pull_request.base.sha }}
        run: test "$PR_BODY" = "from the caller"
      - name: Needs a token
        env:
          GH_TOKEN: ${{ github.token }}
        run: gh api user
      - name: Needs the event
        run: echo "${{ github.event.pull_request.number }}"
  lint-markdown:
    uses: Morrison-Lab/gha/.github/workflows/lint-markdown.yml@v2
    with:
      config-file: '.markdownlint-cli2.jsonc'
  lint-qmd:
    uses: Morrison-Lab/gha/.github/workflows/lint-qmd.yml@v2
  unknown-uses:
    uses: Morrison-Lab/gha/unknown.yml@v2
  workflow:
    uses: Morrison-Lab/gha/.github/workflows/lint-qmd.yml@v2
"""


def _write_fixture(tmp):
    wf = Path(tmp) / "validate.yml"
    wf.write_text(FIXTURE, encoding="utf-8")
    (Path(tmp) / "sub").mkdir()
    return wf


SIBLING = """
name: review
on:
  pull_request:
    types: [opened, synchronize]
  workflow_dispatch:
jobs:
  review:
    uses: Morrison-Lab/gha/.github/workflows/claude-review.yml@v2
"""


def test_other_workflow_files():
    """#1881: every other workflow file beside the target is listed as NOT RUN
    with its triggers, so a check living outside validate.yml is visible in
    the denominator rather than silently absent from it."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = _write_fixture(tmp)
        (Path(tmp) / "review.yml").write_text(SIBLING, encoding="utf-8")
        (Path(tmp) / "broken.yaml").write_text("jobs: [unclosed", encoding="utf-8")
        sib = rlv.other_workflow_files(wf)
        names = [s.name for s in sib]
        check("other_workflow_files lists every other workflow file and never the target",
              names == ["broken.yaml", "review.yml"])
        check("every other file is NOT RUN, sourced as [workflow], kind workflow-file",
              all(not s.runnable and s.source == "workflow" and s.kind == "workflow-file" for s in sib))
        review = next(s for s in sib if s.name == "review.yml")
        check("an other file's note names its on: triggers",
              "pull_request" in review.note and "workflow_dispatch" in review.note)
        broken = next(s for s in sib if s.name == "broken.yaml")
        check("an unparseable other file is listed with the parse error rather than dropped",
              "could not be parsed" in broken.note and broken.broken)
        # PyYAML reads a bare `on:` key as True; the trigger reader must see it.
        check("_triggers reads the YAML-1.1 True spelling of on:",
              rlv._triggers({True: ["push", "pull_request"]}) == "push, pull_request")
        out = io.StringIO()
        with redirect_stdout(out):
            rc = rlv.main(["--workflow", str(wf), "--list", "--root", tmp])
        text = out.getvalue()
        check("--list prints the other file as NOT RUN [workflow]",
              rc == 0 and "NOT RUN  [workflow] review.yml: other workflow file, not derived (on: pull_request, workflow_dispatch)" in text)
        check("--list tally counts the listed and the broken files apart from the derived steps",
              "plus 1 other workflow file(s) listed as NOT RUN, plus 1 other workflow file(s) BROKEN" in text
              and "step(s) derived from" in text)
        check("--list tags an unparseable other file BROKEN", "BROKEN   [workflow] broken.yaml" in text)
        out = io.StringIO()
        with redirect_stdout(out):
            rlv.main(["--workflow", str(wf), "--list", "--no-other-workflows", "--root", tmp])
        check("--no-other-workflows drops them and the tally has no plus clause",
              "review.yml" not in out.getvalue() and "plus" not in out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            rlv.main(["--workflow", str(wf), "--list", "--only", "workflow", "--root", tmp])
        only_text = out.getvalue()
        check("a job whose ID is literally `workflow` is filtered like any derived step, not as a file notice",
              "PARTIAL  [workflow] workflow:" in only_text and "plus 1 other workflow file(s) listed" in only_text
              and "BROKEN   [workflow] broken.yaml" in only_text)
        check("_denominator with no other files is the plain derived count",
              rlv._denominator(5, 0, "w.yml") == "5 step(s) derived from w.yml")
        out = io.StringIO()
        with redirect_stdout(out):
            rlv.main(["--workflow", str(wf), "--list", "--only", "Passing", "--skip", "review", "--root", tmp])
        text = out.getvalue()
        check("--only keeps the other-workflow notices in the denominator",
              "NOT RUN  [workflow] review.yml" in text and "plus 1 other workflow file(s) listed" in text)
        check("--skip never marks an other-workflow notice SKIP",
              "SKIP     [workflow]" not in text)
        # Run mode builds its tally separately from --list, so pin it too.
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            rc = rlv.main(["--workflow", str(wf), "--only", "Passing", "--root", tmp])
        text = out.getvalue()
        check("run-mode tally counts the other files apart from the derived steps",
              "plus 1 other workflow file(s) listed as NOT RUN, plus 1 other workflow file(s) BROKEN" in text
              and "1 step(s) derived from" in text)
        check("run mode exits 1 while an other workflow file is unparseable, and names it",
              rc == 1 and "broken: broken.yaml" in text)
        check("a broken file is not also reported on a FAILED: line",
              "FAILED: broken.yaml" not in text)
        check("run-mode not-run report names the other files",
              "not run: review.yml (other workflow file, not derived (on: pull_request, workflow_dispatch))" in text)


def test_derive_steps():
    import yaml
    steps = rlv.derive_steps(yaml.safe_load(FIXTURE), "validate", "origin/main")
    names = [s.name for s in steps]
    check("run: steps derived in file order, uses:-only checkout dropped",
          names[:7] == ["Install dependencies", "Passing step", "Failing step", "Multi-line step",
                        "Runner-only step", "Sub-directory step", "Token-env step"])
    by = {s.name: s for s in steps}
    check("step env carried", by["Failing step"].env == {"RC": "3"})
    check("multi-line run kept whole", by["Multi-line step"].command == 'echo one\necho two > touched')
    check("working-directory carried", by["Sub-directory step"].cwd == "sub")
    check("a ${{ ... }} step is not runnable and the note names the expression that matched",
          not by["Runner-only step"].runnable
          and "${{ github.event.pull_request.number }}" in by["Runner-only step"].note)
    check("new-line-breaks job maps to the vendored script with the job's globs and the base ref",
          by["new-line-breaks"].command.endswith("gha-check-new-line-breaks.py")
          and by["new-line-breaks"].env["NLB_GLOBS"] == "*.md *.qmd"
          and by["new-line-breaks"].env["NLB_BASE_REF"] == "origin/main")
    check("an env value carrying ${{ secrets.* }} is not runnable and the note names that expression, not github.*",
          not by["Token-env step"].runnable and "${{ secrets.GITHUB_TOKEN }}" in by["Token-env step"].note)
    check("new-line-breaks forwards the job's paths-ignore input",
          by["new-line-breaks"].env.get("NLB_PATHS_IGNORE") == "codex-skills/**,docs/**")
    check("lint-markdown is PARTIAL: names the checks it misses",
          by["lint-markdown"].partial == rlv.MARKDOWNLINT_UNCOVERED)
    check("a uses: job with no local equivalent is listed as not runnable",
          not by["unknown-uses"].runnable and "unknown.yml" in by["unknown-uses"].note)
    check("ai-config#4015: a github.base_ref||default_branch expression is substituted "
          "with the local --base (stripped of its remote prefix) and the step runs",
          by["Base-ref step"].runnable
          and 'BASE="main"' in by["Base-ref step"].command
          and "${{" not in by["Base-ref step"].command)


def test_sibling_job_run_steps():
    """ai-config#5656: the run: steps beside the vendored action are derived too."""
    import yaml
    by = {s.name: s for s in rlv.derive_steps(yaml.safe_load(FIXTURE), "validate", "origin/main")}
    punct = by["new-line-breaks: Check added punctuation"]
    check("a sibling job's run: step gets --base for the PR base SHA",
          punct.runnable and punct.command == 'python3 punct.py --base "origin/main"')
    check("a sibling job's run: step is always selected, whatever changed",
          punct.globs == ["*"] and punct.source == "new-line-breaks")
    body = by["new-line-breaks: Check the description"]
    check("the PR description and token leave the step env, and the base there is --base",
          body.runnable and body.env == {"MODE": "strict", "BASE": "origin/main"})
    check("another event expression or token in a sibling step is still NOT RUN",
          not by["new-line-breaks: Needs the event"].runnable
          and not by["new-line-breaks: Needs a token"].runnable)
    doc = yaml.safe_load(FIXTURE)
    doc["jobs"]["spell"] = {"runs-on": "ubuntu-latest", "steps": [{"run": "python3 spell.py"}]}
    names = [s.name for s in rlv.derive_steps(doc, "validate", "origin/main") if s.source == "spell"]
    check("a sibling job with no action still lists its run: steps", names == ["spell: python3 spell.py"])
    own = {s.name: s for s in rlv.derive_steps(yaml.safe_load(FIXTURE), "new-line-breaks", "origin/main")}
    check("--job on that job itself replaces the base too",
          own["Check added punctuation"].command == punct.command)
    os.environ["PR_BODY"] = "from the caller"
    try:
        rc = rlv.run_step(body, Path(__file__).parent, None)
    finally:
        del os.environ["PR_BODY"]
    check("a step that reads PR_BODY sees the caller's", rc == 0)


def test_live_sibling_steps_all_derived():
    """Dogfood: every run: step of the live new-line-breaks job is in the plan and runs."""
    live = Path(__file__).parent.parent / ".github" / "workflows" / "validate.yml"
    doc = rlv.load_workflow(live)
    # A step gated on `inputs.pr_number` runs only in a dispatched run (ai-config#6428).
    want = [s["name"] for s in doc["jobs"]["new-line-breaks"]["steps"]
            if s.get("run") and s.get("if") != "inputs.pr_number"]
    own = [s for s in rlv.derive_steps(doc, "validate", "origin/main")
           if s.source == "new-line-breaks" and s.runnable and ": " in s.name]
    got = [s.name.split(": ", 1)[1] for s in own]
    check("no live step keeps a CI-only base",
          not any("HEAD^" in s.command or "${{" in s.command for s in own)
          and sum("--base" in s.command and "origin/main" in s.command for s in own) >= 6)
    check(f"every run: step of new-line-breaks is derived and runnable ({len(want)} steps)",
          want != [] and got == want)


def test_expression_regex_edge_cases():
    rx = rlv.GITHUB_EXPRESSION
    nested = "echo ${{ toJSON(fromJSON('{\"a\":1}')) }}"
    m = rx.search(nested)
    check("an expression whose body contains a literal } is still detected",
          m is not None and m.group(0).startswith("${{ toJSON(") and m.group(0).endswith("}}"))
    two = "${{ github.actor }} ${{ secrets.GITHUB_TOKEN }}"
    check("two expressions on one line: the first is named", rx.search(two).group(0) == "${{ github.actor }}")
    check("a plain shell brace expansion is not an expression", rx.search("echo ${HOME} {a,b}") is None)


def test_missing_job_is_exit_2():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = _write_fixture(tmp)
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            rc = rlv.main(["--workflow", str(wf), "--job", "nope", "--root", tmp])
        check("an unknown job exits 2 and names the jobs that exist", rc == 2 and "validate" in err.getvalue())
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            rc = rlv.main(["--workflow", str(Path(tmp) / "absent.yml"), "--root", tmp])
        check("a missing workflow exits 2", rc == 2)
        bad = Path(tmp) / "bad.yml"
        bad.write_text("jobs:\n  validate:\n    steps: [\n", encoding="utf-8")
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            rc = rlv.main(["--workflow", str(bad), "--root", tmp])
        check("a malformed workflow exits 2 with the parse error named", rc == 2 and "cannot parse" in err.getvalue())


def test_list_does_not_execute():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = _write_fixture(tmp)
        out_file = Path(tmp) / "touched"
        os.environ["OUT_FILE"] = str(out_file)
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                rc = rlv.main(["--workflow", str(wf), "--root", tmp, "--list"])
        finally:
            del os.environ["OUT_FILE"]
        text = out.getvalue()
        check("--list exits 0 and prints the plan with the denominator", rc == 0 and "step(s) derived" in text)
        check("--list runs nothing", not out_file.exists())
        check("--list marks the install step SKIP and the runner-only step NOT RUN",
              "SKIP     [validate] Install dependencies" in text and "NOT RUN  [validate] Runner-only step" in text)


def test_run_reports_each_rc_and_fails_overall():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = _write_fixture(tmp)
        out_file = Path(tmp) / "touched"
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            rc = rlv.main(["--workflow", str(wf), "--root", tmp, "--only", "step$"])
        text = out.getvalue()
        check("overall exit is 1 when a step fails", rc == 1)
        check("the failing step's own exit code appears in the table", "Failing step" in text and " 3 " in text.replace("\n", " "))
        check("the multi-line step ran under bash and executed its second line", out_file.read_text(encoding="utf-8") == "two\n")
        check("working-directory is honoured", "Sub-directory step" in text)
        check("the summary carries the denominator", "of 7 step(s) derived" in text and "2 not runnable" in text)
        summary = text[text.index(" passed, "):]
        check("the summary names each failed step and its exit code",
              "  FAILED: Failing step (rc 3)" in summary)

        def timed_out(*_args, **_kwargs):
            raise subprocess.TimeoutExpired("step", 1)

        real_run_step = rlv.run_step
        rlv.run_step = timed_out
        try:
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                rc = rlv.main(["--workflow", str(wf), "--root", tmp, "--only", "Failing step"])
        finally:
            rlv.run_step = real_run_step
        check("a timed-out step is named on a FAILED: line",
              rc == 1 and "  FAILED: Failing step (rc timeout)" in out.getvalue())


def test_only_and_skip_filters():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = _write_fixture(tmp)
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            rc = rlv.main(["--workflow", str(wf), "--root", tmp, "--only", "Passing"])
        check("--only restricts to matching steps and passes", rc == 0 and "1 passed, 0 failed" in out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            rc = rlv.main(["--workflow", str(wf), "--root", tmp, "--only", "Passing|Failing", "--skip", "Failing"])
        check("--skip removes a step from execution and counts it", rc == 0 and "1 skipped" in out.getvalue())


def test_require_clean_on_dirty_tree():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = _write_fixture(tmp)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp, check=True)
        (Path(tmp) / "dirty.txt").write_text("x", encoding="utf-8")
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            rc = rlv.main(["--workflow", str(wf), "--root", tmp, "--only", "Passing", "--require-clean"])
        check("--require-clean exits 2 on a dirty tree and says so", rc == 2 and "uncommitted" in err.getvalue())
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            rc = rlv.main(["--workflow", str(wf), "--root", tmp, "--only", "Passing"])
        check("without --require-clean a dirty tree only warns", rc == 0 and "warning" in err.getvalue())
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = _write_fixture(tmp)
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            rc = rlv.main(["--workflow", str(wf), "--root", tmp, "--only", "Passing"])
        check("a root that is not a git repo is reported, not silently read as clean",
              rc == 0 and "could not read git status" in err.getvalue())


def test_live_workflow_derives_every_python_test_suite():
    """Dogfood: the derived plan names every scripts/test_*.py the live workflow runs."""
    live = Path(__file__).parent.parent / ".github" / "workflows" / "validate.yml"
    steps = rlv.derive_steps(rlv.load_workflow(live), "validate", "origin/main")
    commands = "\n".join(s.command for s in steps)
    suites = sorted(p.name for p in (Path(__file__).parent).glob("test_*.py"))
    missing = [s for s in suites if s not in commands]
    check(f"every test suite in scripts/ appears in the derived plan ({len(suites)} suites)", missing == [])
    if missing:
        print("    missing:", missing)


def test_equivalents_table_covers_all_uses_jobs():
    workflows_dir = Path(__file__).parent.parent / ".github" / "workflows"
    missing = []
    wfs = list(workflows_dir.glob("*.yml"))
    check("workflow files exist", len(wfs) > 0)
    for path in wfs:
        wf = path.name
        doc = rlv.load_workflow(path)
        for job_name, job in (doc.get("jobs") or {}).items():
            uses = rlv._uses_of(job)
            if uses:
                covered = any(k in uses for k in rlv.LOCAL_EQUIVALENTS)
                if not covered:
                    missing.append(f"{wf} ({job_name}): {uses}")
    check("the local equivalents table covers every uses: job in the live workflows", missing == [])
    if missing:
        print("    missing:", missing)


def test_empty_changed_list_selects_all():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = _write_fixture(tmp)
        out = io.StringIO()
        err = io.StringIO()
        old_cf = rlv.changed_files
        try:
            rlv.changed_files = lambda root, base: []
            with redirect_stdout(out), redirect_stderr(err):
                rc = rlv.main(["--workflow", str(wf), "--root", tmp, "--changed", "--list"])
        finally:
            rlv.changed_files = old_cf
        text_out = out.getvalue()
        text_err = err.getvalue()
        check("info printed when changed list is empty", "no files changed against" in text_err)
        check("no scoped files changed skip reason is absent", "no scoped files changed" not in text_out)

def test_missing_tool_skips():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = _write_fixture(tmp)
        old_run = subprocess.run
        def mock_run(*args, **kwargs):
            if args[0] == ["bash", "-c", "npx --no-install markdownlint-cli2 --help"]:
                class MockProc:
                    returncode = 1
                    stdout = ""
                    stderr = "markdownlint-cli2 missing"
                return MockProc()
            return old_run(*args, **kwargs)
        try:
            subprocess.run = mock_run
            rlv._REQUIRES_CACHE.clear()
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                rc = rlv.main(["--workflow", str(wf), "--root", tmp, "--only", "lint-markdown"])
        finally:
            subprocess.run = old_run
            rlv._REQUIRES_CACHE.clear()

        text_out = out.getvalue()
        check("gate skipped when requires exits 1", "skipped: lint-markdown (missing tool; fix:" in text_out)

def test_missing_pytest_is_not_a_failure():
    """ai-config#5524: a pytest step that cannot start is not run, and leaves no stamp."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = Path(tmp) / "wf.yml"
        wf.write_text("jobs:\n  validate:\n    steps:\n      - name: Suites\n"
                      "        run: python3 -m pytest no-such-dir\n", encoding="utf-8")
        repo = Path(tmp) / "repo"
        repo.mkdir()
        for cmd in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git", *cmd], cwd=repo, check=True, env={**os.environ, **GIT_IDENTITY})

        def run(importable):
            rlv._REQUIRES_CACHE.clear()
            rlv._REQUIRES_CACHE["python3 -c 'import pytest'"] = importable
            out, err = io.StringIO(), io.StringIO()
            try:
                with redirect_stdout(out), redirect_stderr(err):
                    rc = rlv.main(["--workflow", str(wf), "--root", str(repo), "--no-other-workflows"])
            finally:
                rlv._REQUIRES_CACHE.clear()
            return rc, out.getvalue(), err.getvalue()

        rc, out, err = run(False)
        check("a step that needs a missing pytest is not run, not FAILED",
              rc == 0 and "not run: Suites (python3 cannot import pytest" in out and "FAILED" not in out)
        check("a run without its pytest steps leaves no stamp, and says so",
              not rlv.validation_stamp.covers_head(repo) and "leaves no stamp" in err)
        rc, out, _ = run(True)
        check("a pytest step that fails with pytest installed is still FAILED",
              rc == 1 and "FAILED: Suites" in out)

        wf.write_text("jobs:\n  validate:\n    steps:\n      - name: Suites\n"
                      "        run: python3 -m pytest ${{ matrix.dir }}\n", encoding="utf-8")
        rc, out, err = run(False)
        check("a step that cannot run for another reason keeps that reason",
              "not run: Suites" in out and "cannot import pytest" not in out
              and "leaves no stamp" not in err)


def test_list_shows_availability_note():
    """Under --list a step with a requires probe says availability is unchecked."""
    with tempfile.TemporaryDirectory() as tmp:
        wf = Path(tmp) / "validate.yml"
        wf.write_text(FIXTURE, encoding="utf-8")
        rlv._REQUIRES_CACHE.clear()
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            rlv.main(["--workflow", str(wf), "--root", tmp, "--only", "lint-markdown", "--list"])
        check("--list renders the availability note on the PARTIAL step",
              "(availability checked at run time)" in out.getvalue())


def test_scope_matching():
    import yaml
    wf_doc = yaml.safe_load(FIXTURE)

    # Check job_scope
    job_md = wf_doc["jobs"]["lint-markdown"]
    globs, ignore = rlv.job_scope(job_md)
    check("job_scope parses lint-markdown globs from default", globs == ["*.md"])

    job_qmd = wf_doc["jobs"]["lint-qmd"]
    globs_qmd, ignore_qmd = rlv.job_scope(job_qmd)
    check("job_scope parses lint-qmd globs from default", globs_qmd == ["*.qmd"])

    # Unit tests for matches_scope
    check("matches_scope matches md file for lint-markdown", rlv.matches_scope("file.md", globs, ignore))
    check("matches_scope does not match qmd file for lint-markdown", not rlv.matches_scope("file.qmd", globs, ignore))

    check("matches_scope matches qmd file for lint-qmd", rlv.matches_scope("file.qmd", globs_qmd, ignore_qmd))
    check("matches_scope does not match md file for lint-qmd", not rlv.matches_scope("file.md", globs_qmd, ignore_qmd))

    # A markdown-only change set must select lint-markdown and new-line-breaks and not lint-qmd
    steps = rlv.derive_steps(wf_doc, "validate", "origin/main")
    def is_selected(step, changed_files):
        if not step.globs:
            return True
        return any(rlv.matches_scope(f, step.globs, step.paths_ignore) for f in changed_files)

    md_step = next(s for s in steps if s.name == "lint-markdown")
    nlb_step = next(s for s in steps if s.name == "new-line-breaks")
    qmd_step = next(s for s in steps if s.name == "lint-qmd")

    check("md change selects lint-markdown", is_selected(md_step, ["test.md"]))
    check("md change selects new-line-breaks", is_selected(nlb_step, ["test.md"]))
    check("md change does not select lint-qmd", not is_selected(qmd_step, ["test.md"]))

    check("qmd change selects lint-qmd", is_selected(qmd_step, ["test.qmd"]))
    check("qmd change does not select lint-markdown", not is_selected(md_step, ["test.qmd"]))

# A fresh CI runner configures no git identity, so a fixture repo's commits
# have to carry their own or `git commit` refuses (CI review of e75d3c59).
GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "ai-config tests",
    "GIT_AUTHOR_EMAIL": "tests@example.invalid",
    "GIT_COMMITTER_NAME": "ai-config tests",
    "GIT_COMMITTER_EMAIL": "tests@example.invalid",
}


def test_slow_steps_run_last_and_each_step_reports():
    """ai-config#5085: the slow hooks stage must not precede cheap steps."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = Path(tmp) / "wf.yml"
        wf.write_text(
            "name: t\non: push\njobs:\n  validate:\n    runs-on: x\n    steps:\n"
            "      - name: Slow\n        run: python3 scripts/test_hooks.py\n"
            "      - name: Fast\n        run: 'true'\n",
            encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            rlv.main(["--workflow", str(wf), "--root", tmp, "--list", "--no-other-workflows"])
        text = out.getvalue()
        check("the slow step is listed after the fast one",
              text.index("Fast") < text.index("Slow"))
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            rlv.main(["--workflow", str(wf), "--root", tmp, "--only", "Fast", "--no-other-workflows"])
        check("each finished step prints its own result line before the summary",
              "<== [validate] Fast: rc 0 in " in out.getvalue())


def test_changed_end_to_end():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = _write_fixture(tmp)
        env = {**os.environ, **GIT_IDENTITY}
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp, check=True,
                       env=env)
        # Create a file and commit it
        (Path(tmp) / "test.md").write_text("x", encoding="utf-8")
        (Path(tmp) / "keep.md").write_text("".join(f"line {i}\n" for i in range(40)), encoding="utf-8")
        subprocess.run(["git", "add", "test.md", "keep.md"], cwd=tmp, check=True,
                       env=env)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=tmp, check=True,
                       env=env)
        # Create a new branch
        subprocess.run(["git", "checkout", "-q", "-b", "feature"], cwd=tmp, check=True,
                       env=env)
        # Modify the file and commit
        (Path(tmp) / "test.md").write_text("y", encoding="utf-8")
        subprocess.run(["git", "commit", "-q", "-am", "mod"], cwd=tmp, check=True,
                       env=env)

        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            # base is main
            rc = rlv.main(["--workflow", str(wf), "--root", tmp, "--changed", "--base", "main", "--list"])

        text = out.getvalue()
        # md file changed, lint-markdown should be RUN/PARTIAL/NOT RUN, not skipped
        check("lint-markdown is not skipped by file scope", "SKIP     [validate] lint-markdown: no scoped files changed" not in text)
        check("lint-qmd is skipped because no qmd file changed", "SKIP     [lint-qmd] lint-qmd: no scoped files changed" in text)
        # ai-config#5087: a rename lists both sides, so a suite reading the old path is still selected.
        subprocess.run(["git", "mv", "keep.md", "renamed.md"], cwd=tmp, check=True, env=env)
        subprocess.run(["git", "commit", "-q", "-m", "rename"], cwd=tmp, check=True, env=env)
        check("a rename lists both the old and the new path",
              {"keep.md", "renamed.md"} <= set(rlv.changed_files(Path(tmp), "main") or []))


SUITES_FIXTURE = """
jobs:
  validate:
    steps:
      - name: Reads the changed script
        run: python3 scripts/test_reader.py
      - name: Reads another script
        run: python3 scripts/test_other.py
      - name: Lists a directory
        run: python3 scripts/test_lister.py
      - name: Runs a test and more
        run: python3 scripts/test_other.py && true
      - name: Is a check, not a test
        run: python3 scripts/check-other.py
"""


def test_changed_selects_affected_suites():
    """ai-config#6413: --changed runs each suite that reads a changed file."""
    files = {
        "scripts/changed-tool.py": "x = 1\n",
        "scripts/check-other.py": "\n",
        "scripts/test_reader.py": "NAME = 'changed-tool'\n",
        "scripts/test_other.py": "NAME = 'check-other.py'\n",
        "scripts/test_lister.py": "from pathlib import Path\nprint(list(Path('.').glob('*')))\n",
        "wf.yml": SUITES_FIXTURE,
    }
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        env = {**os.environ, **GIT_IDENTITY}
        for rel, text in files.items():
            (Path(tmp) / rel).parent.mkdir(parents=True, exist_ok=True)
            (Path(tmp) / rel).write_text(text, encoding="utf-8")

        def git(*args):
            subprocess.run(["git", *args], cwd=tmp, check=True, env=env)

        git("init", "-q", "-b", "main")
        git("add", "-A")
        git("commit", "-q", "-m", "init")
        git("checkout", "-q", "-b", "feature")
        (Path(tmp) / "scripts/changed-tool.py").write_text("x = 2\n", encoding="utf-8")
        git("commit", "-q", "-am", "mod")

        def listed(*extra):
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                rlv.main(["--workflow", str(Path(tmp) / "wf.yml"), "--root", tmp, "--list",
                          "--no-other-workflows", *extra])
            return {line.split("] ", 1)[1].split(":")[0]: line.split()[0]
                    for line in out.getvalue().splitlines() if "[validate]" in line}

        picked = listed("--changed", "--base", "main")
        check("a suite naming the changed script runs", picked["Reads the changed script"] == "RUN")
        check("a suite naming no changed file is skipped", picked["Reads another script"] == "SKIP")
        check("a suite that lists a directory always runs", picked["Lists a directory"] == "RUN")
        check("a step that does more than run a suite always runs", picked["Runs a test and more"] == "RUN")
        check("a check step always runs", picked["Is a check, not a test"] == "RUN")
        check("without --changed every suite runs", set(listed().values()) == {"RUN"})


SNAPSHOT_FIXTURE = """
jobs:
  validate:
    steps:
      - name: Sees the new file
        run: test -n "$(git ls-files new.py)"
      - name: Starts with an empty TMPDIR
        run: test -z "$(ls -A "$TMPDIR")" && touch "$TMPDIR/sentinel"
      - name: Shares the TMPDIR across steps, as a CI job does
        run: test -e "$TMPDIR/sentinel"
      - name: Runs at the root it was given
        run: test "$(git rev-parse --show-prefix)" = "$EXPECT_PREFIX"
"""


def test_snapshot_sees_untracked_files():
    """ai-config#4910: a checker listing `git ls-files` must see a new file, as CI does."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        env = {**os.environ, **GIT_IDENTITY}
        wf = Path(tmp) / "wf.yml"
        wf.write_text(SNAPSHOT_FIXTURE, encoding="utf-8")
        repo = Path(tmp) / "repo"
        repo.mkdir()
        (repo / "README.md").write_text("x\n", encoding="utf-8")
        for cmd in (["init", "-q", "-b", "main"], ["add", "README.md"], ["commit", "-q", "-m", "init"]):
            subprocess.run(["git", *cmd], cwd=repo, check=True, env=env)
        (repo / "new.py").write_text("print(1)\n", encoding="utf-8")
        args = ["--workflow", str(wf), "--root", str(repo), "--no-other-workflows"]
        os.environ["EXPECT_PREFIX"] = ""
        try:
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                rc = rlv.main(args)
            check("the snapshot run sees an untracked new file and passes",
                  rc == 0 and "4 passed, 0 failed" in out.getvalue())
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                rc = rlv.main(args + ["--in-place"])
            check("--in-place misses the untracked file (the #4910 false pass, negative control), "
                  "and a second run starts with an empty TMPDIR",
                  rc == 1 and "3 passed, 1 failed" in out.getvalue()
                  and "FAILED: Sees the new file" in out.getvalue())
            (repo / "sub").mkdir()
            (repo / "sub" / "new.py").write_text("print(2)\n", encoding="utf-8")
            os.environ["EXPECT_PREFIX"] = "sub/"
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                rc = rlv.main(["--workflow", str(wf), "--root", str(repo / "sub"), "--no-other-workflows"])
            check("a subdirectory root runs at that subdirectory inside the snapshot",
                  rc == 0 and "4 passed, 0 failed" in out.getvalue())
        finally:
            del os.environ["EXPECT_PREFIX"]
            (repo / "sub" / "new.py").unlink(missing_ok=True)
            if (repo / "sub").is_dir():
                (repo / "sub").rmdir()
        status = subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True,
                                text=True, check=True, env=env).stdout
        worktrees = subprocess.run(["git", "worktree", "list"], cwd=repo, capture_output=True,
                                   text=True, check=True, env=env).stdout
        check("the snapshot leaves the index untouched and removes its worktree",
              status == "?? new.py\n" and len(worktrees.splitlines()) == 1)
        changed = rlv.changed_files(repo, "main")
        check("--changed counts an untracked file as changed", changed == ["new.py"])

        real_git = rlv._git

        def failing_git(root, *git_args, env=None):
            if git_args[:1] == ("write-tree",):
                raise subprocess.CalledProcessError(128, ["git", *git_args], stderr="planted failure")
            return real_git(root, *git_args, env=env)

        before = set(Path(tempfile.gettempdir()).glob("rlv-snapshot-*"))
        rlv._git = failing_git
        try:
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                rc = rlv.main(args)
        finally:
            rlv._git = real_git
        after = set(Path(tempfile.gettempdir()).glob("rlv-snapshot-*"))
        check("a git failure building the snapshot exits 2 with the reason and leaves no temp dir",
              rc == 2 and "planted failure" in err.getvalue() and after == before)


WAIT_FIXTURE = """
jobs:
  validate:
    steps:
      - name: Waits to be stopped
        run: echo $$ > "$STARTED_FILE"; exec sleep 60
"""


def process_exists(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_termination_removes_the_snapshot():
    """ai-config#6822: `timeout` and a stopped background task send SIGTERM."""
    if os.name == "nt":
        print("SKIP: Windows ends a process without delivering SIGTERM")
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        env = {**os.environ, **GIT_IDENTITY, "TMPDIR": str(Path(tmp) / "temp")}
        (Path(tmp) / "temp").mkdir()
        wf = Path(tmp) / "wf.yml"
        wf.write_text(WAIT_FIXTURE, encoding="utf-8")
        repo = Path(tmp) / "repo"
        repo.mkdir()
        for cmd in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git", *cmd], cwd=repo, check=True, env=env)

        def worktrees():
            return subprocess.run(["git", "worktree", "list"], cwd=repo, capture_output=True,
                                  text=True, check=True, env=env).stdout.splitlines()

        for signum in (signal.SIGTERM, signal.SIGHUP):
            started = Path(tmp) / f"started-{signum.name}"
            proc = subprocess.Popen(
                [sys.executable, str(SCRIPT), "--workflow", str(wf), "--root", str(repo), "--no-other-workflows"],
                env={**env, "STARTED_FILE": str(started)},
                # A caller under nohup would pass on an ignored SIGHUP.
                preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_DFL),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = time.monotonic() + 60
            step_pid = ""
            while not step_pid.endswith("\n") and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
                step_pid = started.read_text(encoding="utf-8") if started.exists() else ""
            during = len(worktrees())
            # As `git worktree add` leaves the tree when a signal stops it midway.
            tree = next(line.split()[0] for line in worktrees() if "rlv-snapshot-" in line)
            subprocess.run(["git", "worktree", "lock", tree], cwd=repo, check=True, env=env)
            proc.send_signal(signum)
            rc = proc.wait(timeout=60)
            check(f"{signum.name} during a step exits {128 + signum} and removes the snapshot worktree "
                  f"(rc {rc}, {during} worktrees during, {len(worktrees())} after)",
                  rc == 128 + signum and during == 2 and len(worktrees()) == 1
                  and not list((Path(tmp) / "temp").glob("rlv-*")))
            check(f"{signum.name} during a step leaves no step process running (pid {step_pid.strip()})",
                  step_pid.strip().isdigit() and not process_exists(int(step_pid)))


HANDOFF_FIXTURE = """
jobs:
  validate:
    steps:
      - name: Reads the changed list
        run: grep -qx new.md "$RLV_CHANGED_FILES"
"""

NO_LIST_FIXTURE = """
jobs:
  validate:
    steps:
      - name: Gets no changed list
        run: test -z "${RLV_CHANGED_FILES:-}"
"""


def test_changed_list_handoff():
    """ai-config#5087: --changed hands each step its list; a plain run hands none."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        env = {**os.environ, **GIT_IDENTITY}
        repo = Path(tmp) / "repo"
        repo.mkdir()
        (repo / "README.md").write_text("x\n", encoding="utf-8")
        for cmd in (["init", "-q", "-b", "main"], ["add", "README.md"], ["commit", "-q", "-m", "init"],
                    ["checkout", "-q", "-b", "feature"]):
            subprocess.run(["git", *cmd], cwd=repo, check=True, env=env)
        (repo / "new.md").write_text("y\n", encoding="utf-8")
        reads, none = Path(tmp) / "reads.yml", Path(tmp) / "none.yml"
        reads.write_text(HANDOFF_FIXTURE, encoding="utf-8")
        none.write_text(NO_LIST_FIXTURE, encoding="utf-8")

        def run(wf, *extra):
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                return rlv.main(["--workflow", str(wf), "--root", str(repo), "--no-other-workflows", *extra])

        check("--changed hands a step the changed list", run(reads, "--changed", "--base", "main") == 0)
        check("a plain run hands it no list (negative control)", run(reads) == 1)
        old = os.environ.get("RLV_CHANGED_FILES")
        os.environ["RLV_CHANGED_FILES"] = str(Path(tmp) / "inherited.txt")
        try:
            check("a plain run drops an inherited list", run(none) == 0)
        finally:
            os.environ.pop("RLV_CHANGED_FILES")
            if old is not None:
                os.environ["RLV_CHANGED_FILES"] = old


def test_step_sees_the_runner_variable():
    """ai-config#7921: a suite that fails only under GITHUB_ACTIONS must fail locally."""
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
        for name in ("GITHUB_ACTIONS", "RLV_LOCAL_RUN"):
            os.environ.pop(name, None)
        probe = 'test "$GITHUB_ACTIONS/$RLV_LOCAL_RUN" = '
        step = rlv.Step(name="probe", command=probe + "true/1")
        check("a step sees GITHUB_ACTIONS=true, and that the run is local", rlv.run_step(step, Path(tmp), 30) == 0)
        step = rlv.Step(name="probe", command=probe + "/1", env={"GITHUB_ACTIONS": ""})
        check("a step's own env wins", rlv.run_step(step, Path(tmp), 30) == 0)


def test_bash_needs_a_shell_that_sees_this_checkout():
    """bash() keeps only a shell that sees the checkout's own paths (ai-config#3724).

    Every stand-in here runs on any runner: a Python interpreter fails the
    probe as the WSL launcher with no distribution does, and the real bash
    run with the path moved under /mnt shows the probe depends on the path,
    which is what a WSL launcher with a distribution would see.
    """
    findbash = sys.modules["findbash"]
    saved = (rlv._BASH, os.environ.get("AI_SESSION_BASH"), findbash.CANDIDATES,
             findbash.shutil.which)
    try:
        os.environ["AI_SESSION_BASH"] = sys.executable
        rlv._BASH = None
        chosen = rlv.bash()
        check("a shell that fails the probe is passed over", chosen != sys.executable)

        probes = []
        real_probe = rlv.probe_bash
        rlv.probe_bash = lambda args: probes.append(args) or chosen
        try:
            rlv._BASH = None
            rlv.bash()
        finally:
            rlv.probe_bash = real_probe
        args = list(probes[0])
        check("the probe is handed this checkout's own script path",
              args[-1] == Path(rlv.__file__).resolve().as_posix())
        seen = subprocess.run([chosen, *args], capture_output=True).returncode
        args[-1] = "/mnt/x" + args[-1]
        moved = subprocess.run([chosen, *args], capture_output=True).returncode
        check("the probe passes on this checkout's own path", seen == 0)
        check("the probe fails when the checkout sits elsewhere", moved != 0)

        findbash.CANDIDATES = ()
        findbash.shutil.which = lambda name: None
        rlv._BASH = None
        try:
            rlv.bash()
            message = None
        except SystemExit as exc:
            message = str(exc.code)
        check("no usable bash stops the run with an error",
              message is not None and "AI_SESSION_BASH" in message)
    finally:
        rlv._BASH = saved[0]
        if saved[1] is None:
            os.environ.pop("AI_SESSION_BASH", None)
        else:
            os.environ["AI_SESSION_BASH"] = saved[1]
        findbash.CANDIDATES = saved[2]
        findbash.shutil.which = saved[3]


def test_snapshot_steps_fetch_without_submodule_recursion():
    """ai-config#5494: git 2.50+ refuses to fetch into a symlinked submodule path."""
    env = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.pager", "GIT_CONFIG_VALUE_0": "cat"}
    rlv.add_git_config(env, "fetch.recurseSubmodules", "false")
    check("add_git_config appends after a pair the caller already set",
          env["GIT_CONFIG_COUNT"] == "2" and env["GIT_CONFIG_KEY_0"] == "core.pager"
          and env["GIT_CONFIG_KEY_1"] == "fetch.recurseSubmodules"
          and env["GIT_CONFIG_VALUE_1"] == "false")
    # When this suite itself runs as a snapshot step (the cross-platform
    # workflow runs every validate step through this runner), it inherits
    # the parent's GIT_CONFIG_* pairs, and the in-place probe would read the
    # parent's `false`. Probe from a clean slate, then restore.
    inherited = {k: os.environ.pop(k) for k in list(os.environ)
                 if k == "GIT_CONFIG_COUNT" or k.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))}
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            seen = {}
            for in_snapshot in (True, False):
                out = Path(tmp) / f"out-{in_snapshot}"
                step = rlv.Step(name="probe", command="(git config --get fetch.recurseSubmodules"
                                f" || echo unset) > {shlex.quote(out.as_posix())}")
                rlv.run_step(step, Path(tmp), 30, in_snapshot=in_snapshot)
                seen[in_snapshot] = out.read_text(encoding="utf-8").strip()
    finally:
        os.environ.update(inherited)
    check("a snapshot step sees fetch.recurseSubmodules=false, and an in-place step does not"
          f" (saw {seen})", seen == {True: "false", False: "unset"})


def test_steps_pin_signing_off():
    """ai-config#5789: a step's git must not inherit a global commit.gpgsign=true."""
    inherited = {k: os.environ.pop(k) for k in list(os.environ)
                 if k == "GIT_CONFIG_COUNT" or k.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))}
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            # A global config that signs, so only the pin can make this pass.
            global_cfg = Path(tmp) / "gitconfig"
            global_cfg.write_text("[commit]\n\tgpgsign = true\n[tag]\n\tgpgsign = true\n",
                                  encoding="utf-8")
            out = Path(tmp) / "out"
            step = rlv.Step(name="probe", command="(git config --get commit.gpgsign;"
                            f" git config --get tag.gpgsign) > {shlex.quote(out.as_posix())}",
                            env={"GIT_CONFIG_GLOBAL": global_cfg.as_posix()})
            rlv.run_step(step, Path(tmp), 30, in_snapshot=True)
            seen = out.read_text(encoding="utf-8").split()
    finally:
        os.environ.update(inherited)
    check(f"a step sees commit.gpgsign=false and tag.gpgsign=false (saw {seen})",
          seen == ["false", "false"])


MOVING_FIXTURE = """
jobs:
  validate:
    runs-on: ubuntu-latest
    steps:
      - name: Quiet step
        run: test "$OLDPWD" != "$CALLER" && test -z "${GIT_DIR:-}${GIT_INDEX_FILE:-}"
      - name: Committing step
        run: cd "$CALLER" && git commit -q --allow-empty -m fix
"""


def test_a_step_that_moves_the_checkout_fails_the_run():
    """ai-config#6363: a step committed the caller's work tree as "fix"."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = Path(tmp) / "wf.yml"
        wf.write_text(MOVING_FIXTURE, encoding="utf-8")
        repo = Path(tmp) / "repo"
        repo.mkdir()
        env = {**os.environ, **GIT_IDENTITY}
        for cmd in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git", *cmd], cwd=repo, check=True, env=env)
        inherited = {**GIT_IDENTITY, "CALLER": repo.as_posix(), "OLDPWD": repo.as_posix()}
        saved = {k: os.environ.get(k) for k in inherited}
        os.environ.update(inherited)

        def run(step):
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                rc = rlv.main(["--workflow", str(wf), "--root", str(repo),
                               "--no-other-workflows", "--only", step])
            return rc, out.getvalue()

        real_run_step = rlv.run_step

        def with_git_dir(*args, **kwargs):
            # Set only here: the runner's own git must still find the repo.
            os.environ["GIT_DIR"] = "/nonexistent"
            try:
                return real_run_step(*args, **kwargs)
            finally:
                del os.environ["GIT_DIR"]

        try:
            rlv.run_step = with_git_dir
            rc, text = run("Quiet step")
            check("a step inherits neither the caller's OLDPWD nor its GIT_DIR, "
                  "and an unmoved checkout passes", rc == 0 and "moved during" not in text)
            rlv.run_step = real_run_step
            rc, text = run("Committing step")
            check("a run whose step commits in the caller's checkout fails, though the step passed",
                  rc == 1 and "1 passed, 0 failed" in text and "this checkout moved" in text)
        finally:
            rlv.run_step = real_run_step
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def test_a_clean_full_run_leaves_a_stamp():
    """ai-config#6320: only a passing, unnarrowed run says that HEAD was validated."""
    covers = rlv.validation_stamp.covers_head
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wf = Path(tmp) / "wf.yml"
        wf.write_text("jobs:\n  validate:\n    steps:\n      - name: Has no bad file\n"
                      "        run: test ! -e bad\n", encoding="utf-8")
        repo = Path(tmp) / "repo"
        repo.mkdir()

        def git(*cmd):
            subprocess.run(["git", *cmd], cwd=repo, check=True, env={**os.environ, **GIT_IDENTITY})

        def run(*extra):
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                return rlv.main(["--workflow", str(wf), "--root", str(repo), "--no-other-workflows", *extra])

        git("init", "-q", "-b", "main")
        git("commit", "-q", "--allow-empty", "-m", "init")
        for narrowing in (["--only", "bad"], ["--skip", "nothing"], ["--in-place"]):
            run(*narrowing)
            check(f"a run with {narrowing[0]} leaves no stamp", not covers(repo))
        (repo / "new").write_text("x", encoding="utf-8")
        run()
        check("the stamp names the content checked, not HEAD", not covers(repo))
        git("add", "new")
        git("commit", "-q", "-m", "new")
        check("committing exactly that content is covered", covers(repo))
        stamp = rlv.validation_stamp.path(repo)
        stamp.write_bytes(b"\xff{")
        check("a stamp that holds something else covers nothing", not covers(repo))
        stamp.unlink()
        stamp.mkdir()
        check("a stamp that cannot be written does not fail a passing run", run() == 0)
        stamp.rmdir()
        (repo / "bad").write_text("x", encoding="utf-8")
        git("add", "bad")
        git("commit", "-q", "-m", "bad")
        run()
        check("a failing run does not cover HEAD", not covers(repo))
        failed = rlv.validation_stamp.failed_steps_at_head
        check("a failing run records the step that failed (ai-config#7783)",
              failed(repo) == ["Has no bad file"])
        rlv.validation_stamp.path(repo, rlv.validation_stamp.FAILURE_NAME).unlink()
        (repo / "scratch").write_text("x", encoding="utf-8")
        run()
        check("an untracked file does not hide a failure of HEAD", failed(repo) == ["Has no bad file"])
        (repo / "scratch").unlink()
        run("--skip", "Has no bad file")
        check("a passing run that skipped the step keeps the failure", bool(failed(repo)))
        git("rm", "-q", "bad")
        git("commit", "-q", "-m", "fix")
        check("the failure is not held against later content", failed(repo) == [])
        for how in ([], ["--only", "Has no bad file"]):
            rlv.validation_stamp.write_outcomes(
                repo, rlv.validation_stamp.tree(repo), {"Has no bad file": False})
            run(*how)
            check(f"a run {how} that passes the step clears its failure", failed(repo) == [])
        (repo / "bad").write_text("x", encoding="utf-8")
        run("--in-place")
        check("a failing --in-place run is not held against HEAD", failed(repo) == [])
        (repo / "bad").unlink()
        (repo / "new").unlink()
        (repo / "bad").mkdir()
        (repo / "bad" / "file").write_text("x", encoding="utf-8")
        check("the edited checkout fails", run() == 1)
        check("a failing run with a tracked file edited is not held against HEAD", failed(repo) == [])
        git("reset", "-q", "--hard")
        real_step = rlv.run_step

        def commit_during_step(*_args, **_kwargs):
            (repo / "late").write_text("x", encoding="utf-8")
            git("add", "late")
            git("commit", "-q", "-m", "late")
            return 1

        rlv.run_step = commit_during_step
        try:
            run()
        finally:
            rlv.run_step = real_step
        check("a commit made during a failing run does not inherit the failure",
              (repo / "late").exists() and failed(repo) == [])


def main():
    print('running test_a_clean_full_run_leaves_a_stamp()', flush=True)
    test_a_clean_full_run_leaves_a_stamp()
    print('running test_a_step_that_moves_the_checkout_fails_the_run()', flush=True)
    test_a_step_that_moves_the_checkout_fails_the_run()
    print('running test_steps_pin_signing_off()', flush=True)
    test_steps_pin_signing_off()
    print('running test_snapshot_steps_fetch_without_submodule_recursion()', flush=True)
    test_snapshot_steps_fetch_without_submodule_recursion()
    print('running test_changed_list_handoff()', flush=True)
    test_changed_list_handoff()
    print('running test_step_sees_the_runner_variable()', flush=True)
    test_step_sees_the_runner_variable()
    print('running test_snapshot_sees_untracked_files()', flush=True)
    test_snapshot_sees_untracked_files()
    print('running test_termination_removes_the_snapshot()', flush=True)
    test_termination_removes_the_snapshot()
    print('running test_sibling_job_run_steps()', flush=True)
    test_sibling_job_run_steps()
    print('running test_live_sibling_steps_all_derived()', flush=True)
    test_live_sibling_steps_all_derived()
    print('running test_expression_regex_edge_cases()', flush=True)
    test_expression_regex_edge_cases()
    print('running test_other_workflow_files()', flush=True)
    test_other_workflow_files()
    print('running test_derive_steps()', flush=True)
    test_derive_steps()
    print('running test_missing_job_is_exit_2()', flush=True)
    test_missing_job_is_exit_2()
    print('running test_list_does_not_execute()', flush=True)
    test_list_does_not_execute()
    print('running test_run_reports_each_rc_and_fails_overall()', flush=True)
    test_run_reports_each_rc_and_fails_overall()
    print('running test_only_and_skip_filters()', flush=True)
    test_only_and_skip_filters()
    print('running test_require_clean_on_dirty_tree()', flush=True)
    test_require_clean_on_dirty_tree()
    print('running test_empty_changed_list_selects_all()', flush=True)
    test_empty_changed_list_selects_all()
    print('running test_missing_tool_skips()', flush=True)
    test_missing_tool_skips()
    print('running test_scope_matching()', flush=True)
    test_scope_matching()
    print('running test_missing_pytest_is_not_a_failure()', flush=True)
    test_missing_pytest_is_not_a_failure()
    print('running test_list_shows_availability_note()', flush=True)
    test_list_shows_availability_note()
    print('running test_slow_steps_run_last_and_each_step_reports()', flush=True)
    test_slow_steps_run_last_and_each_step_reports()
    print('running test_changed_end_to_end()', flush=True)
    test_changed_end_to_end()
    print('running test_changed_selects_affected_suites()', flush=True)
    test_changed_selects_affected_suites()
    print('running test_live_workflow_derives_every_python_test_suite()', flush=True)
    test_live_workflow_derives_every_python_test_suite()
    print('running test_equivalents_table_covers_all_uses_jobs()', flush=True)
    test_equivalents_table_covers_all_uses_jobs()
    print('running test_bash_needs_a_shell_that_sees_this_checkout()', flush=True)
    test_bash_needs_a_shell_that_sees_this_checkout()
    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
