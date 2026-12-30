#!/usr/bin/env python3
"""Test the no-push-with-failing-notes-checks guard.

Uses a stub gha checkout (GHA_CHECKS_DIR) whose scripts record their environment and
exit with the code in the repo's `.stub-exit` file, so the test pins the guard's
wiring (workflow parsing, env mapping, deny, bypass, fail-open) without network.
Set GHA_REAL_DIR to a real gha checkout to also run the two real scripts.

Run: python3 hooks/test-no-push-with-failing-notes-checks.py hooks/no-push-with-failing-notes-checks.py
"""
import json
import os
import subprocess
import sys
import tempfile
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402
from shell_fixtures import write_fake_exe  # noqa: E402

isolate_test_process()

HOOK = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath("hooks/no-push-with-failing-notes-checks.py")
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e.com"}
HOME = tempfile.mkdtemp(prefix="npc-home-")

WORKFLOW = """name: Check term links
on:
  pull_request:
jobs:
  check:
    uses: Morrison-Lab/gha/.github/workflows/check-term-links.yml@v3
    with:
      runs-on: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}
      paths-ignore: '_extensions/**,chapters/outtakes/**'
      whole-tree: ${{ github.event_name == 'workflow_dispatch' }}
"""
NLB = """name: nlb
on:
  pull_request:
jobs:
  check:
    uses: Morrison-Lab/gha/.github/workflows/check-new-line-breaks.yml@v3
    with:
      globs: '*.md *.qmd'
      fail: true
"""
STUB = """import json, os, sys
open(os.path.join(os.environ["STUB_LOG"], os.path.basename(__file__) + ".env"), "w", encoding="utf-8").write(
    json.dumps({k: v for k, v in os.environ.items() if k.startswith(("TERM_LINKS_", "NLB_", "CTR_", "RC_", "CRDL_", "CAW_", "QL_", "TYPOS_"))}))
code = int(open(".stub-exit", encoding="utf-8").read().strip()) if os.path.exists(".stub-exit") else 0
if code:
    print(os.environ.get("STUB_FINDINGS") or "::error file=chapters/a.qmd,line=3::unlinked-first-use: model")
sys.exit(code)
"""


TYPOS = """name: Check typos
on:
  pull_request:
jobs:
  check:
    uses: Morrison-Lab/gha/.github/workflows/check-typos.yml@v3
    with:
      globs: '*.md *.qmd'
      version: '6.6.6'
"""
TYPOS_ACTION = """inputs:
  version:
    description: >-
      The release to install.
    default: '1.49.0'
  checksums-sha256:
    description: The digest.
    default: 'abc123'
  fail:
    default: 'true'
runs:
  steps:
    - env:
        TYPOS_BASE_REF: ${{ inputs.base-ref }}
"""


def git(d, *a):
    return subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, env=ENV, check=True).stdout.strip()


def make_repo(workflows):
    d = tempfile.mkdtemp(prefix="npc-repo-")
    git(d, "init", "-q", "-b", "main")
    os.makedirs(os.path.join(d, ".github", "workflows"))
    for name, text in workflows.items():
        open(os.path.join(d, ".github", "workflows", name), "w", encoding="utf-8").write(text)
    open(os.path.join(d, "a.qmd"), "w", encoding="utf-8").write("x\n")
    git(d, "add", "-A"); git(d, "commit", "-qm", "init")
    git(d, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(d, "checkout", "-q", "-b", "feat")
    open(os.path.join(d, "a.qmd"), "w", encoding="utf-8").write("y\n")
    git(d, "commit", "-qam", "change")
    return d


def stub_dir():
    g = tempfile.mkdtemp(prefix="npc-gha-")
    for sub, name in (("check-term-links", "check-term-links.py"), ("check-new-line-breaks", "check-new-line-breaks.py"),
                      ("check-title-references", "check-title-references.py"),
                      ("check-self-credits", "check-self-credits.py"),
                      ("check-result-definition-links", "check-result-definition-links.py"),
                      ("check-typos", "check-typos.py"),
                      ("check-avoided-words", "check-avoided-words.py"),
                      ("check-quarto-links", "check-quarto-links.py")):
        os.makedirs(os.path.join(g, sub))
        open(os.path.join(g, sub, name), "w", encoding="utf-8").write(STUB)
    for sub, prefix in (("check-avoided-words", "CAW_"), ("check-new-line-breaks", "NLB_")):
        open(os.path.join(g, sub, "action.yml"), "w", encoding="utf-8").write(
            f"runs:\n  steps:\n    - env:\n        {prefix}BASE_REF: ${{{{ inputs.base-ref }}}}\n")
    open(os.path.join(g, "check-typos", "action.yml"), "w", encoding="utf-8").write(TYPOS_ACTION)
    open(os.path.join(g, "check-typos", "install-typos.sh"), "w", encoding="utf-8").write(
        'mkdir -p "$TYPOS_BIN_DIR" && echo "$TYPOS_VERSION $TYPOS_CHECKSUMS_SHA256" > "$TYPOS_BIN_DIR/typos"'
        ' && chmod 755 "$TYPOS_BIN_DIR/typos"\n')
    return g


# The arms of the `case` in gha's check-term-links.yml, as of v3 on 2026-12-27.
TERMS_CASE = """            case "$repo_lc" in
              morrison-lab/pds | morrison-lab/cds | morrison-lab/mcs) TERMS_FROM="Morrison-Lab/mds" ;;
              morrison-lab/sds | morrison-lab/ids) TERMS_FROM="Morrison-Lab/mds Morrison-Lab/pds" ;;
              morrison-lab/lds | morrison-lab/rme) TERMS_FROM="Morrison-Lab/mds Morrison-Lab/pds Morrison-Lab/sds" ;;
              # dds (deep learning) builds on lds
              morrison-lab/mlg | morrison-lab/dds) TERMS_FROM="Morrison-Lab/mds Morrison-Lab/pds Morrison-Lab/sds Morrison-Lab/lds" ;;
              *) TERMS_FROM="" ;;
            esac
"""
GHA = stub_dir()
os.makedirs(os.path.join(GHA, ".github", "workflows"))
TERMS_WORKFLOW = os.path.join(GHA, ".github", "workflows", "check-term-links.yml")
open(TERMS_WORKFLOW, "w", encoding="utf-8").write(TERMS_CASE)
LOG = tempfile.mkdtemp(prefix="npc-log-")
fails = []


def run(command, cwd, exit_code=0, gha=GHA, extra=None):
    open(os.path.join(cwd, ".stub-exit"), "w", encoding="utf-8").write(str(exit_code))
    env = {**os.environ, "HOME": HOME, "USERPROFILE": HOME, "STUB_LOG": LOG, **({"GHA_CHECKS_DIR": gha} if gha else {}), **(extra or {})}
    p = subprocess.run([sys.executable, HOOK], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}),
                       capture_output=True, text=True, cwd=cwd, env=env)
    if p.returncode != 0:
        sys.exit(f"FATAL exit {p.returncode}: {p.stderr}")
    if not p.stdout.strip():
        return "silent", {}
    out = json.loads(p.stdout)
    hso = out["hookSpecificOutput"]
    return ("DENY" if hso.get("permissionDecision") == "deny" else "NOTE"), out


def expect(label, got, want):
    if got != want:
        fails.append(f"{label}: got {got}, want {want}")
    print(("ok   " if got == want else "FAIL ") + label)


repo = make_repo({"check-term-links.yml": WORKFLOW, "check-new-line-breaks.yml": NLB})
verdict, out = run("git push -u origin feat", repo, 0)
expect("T1 passing checks stay silent", verdict, "silent")
env_tl = json.load(open(os.path.join(LOG, "check-term-links.py.env"), encoding="utf-8"))
expect("T2 term-links gets repo paths-ignore", env_tl.get("TERM_LINKS_PATHS_IGNORE"), "_extensions/**,chapters/outtakes/**")
expect("T3 expression inputs are skipped", "TERM_LINKS_WHOLE_TREE" in env_tl, False)
expect("T4 base ref is origin/main", env_tl.get("TERM_LINKS_BASE_REF"), "origin/main")
expect("T5 fail forced true", env_tl.get("TERM_LINKS_FAIL"), "true")
env_nlb = json.load(open(os.path.join(LOG, "check-new-line-breaks.py.env"), encoding="utf-8"))
expect("T6 nlb globs from repo", env_nlb.get("NLB_GLOBS"), "*.md *.qmd")
expect("T7 nlb scope committed", env_nlb.get("NLB_SCOPE"), "committed")

verdict, out = run("git push origin feat", repo, 1)
expect("T8 failing check denies", verdict, "DENY")
reason = out["hookSpecificOutput"]["permissionDecisionReason"]
expect("T9 reason names finding and bypass", ("unlinked-first-use" in reason, "AI_CONFIG_SKIP_PUSH_CHECKS" in reason), (True, True))

verdict, _ = run("git status", repo, 1)
expect("T10 non-push is silent", verdict, "silent")
verdict, _ = run("git push origin --delete feat", repo, 1)
expect("T11 branch delete is silent", verdict, "silent")

verdict, _ = run("AI_CONFIG_SKIP_PUSH_CHECKS=1 git push origin feat", repo, 1)
expect("T12 bare flag bypass is refused", verdict, "DENY")
verdict, out = run("AI_CONFIG_SKIP_PUSH_CHECKS='CI runner outage' git push origin feat", repo, 1)
expect("T13 reasoned bypass allows with a note", verdict, "NOTE")
logf = os.path.join(HOME, ".cache", "ai-config", "push-check-bypass.log")
entry = json.loads(open(logf, encoding="utf-8").read().splitlines()[-1])
expect("T14 bypass is logged with its reason", entry["reason"], "CI runner outage")

verdict, _ = run("git push origin feat", repo, 1, gha="/nonexistent-gha")
expect("T15 unreachable gha fails open with a note", verdict, "NOTE")

plain = make_repo({})
verdict, _ = run("git push origin feat", plain, 1)
expect("T16 repo without gha check callers is silent", verdict, "silent")

same = make_repo({"check-term-links.yml": WORKFLOW})
git(same, "reset", "-q", "--hard", "origin/main")
verdict, _ = run("git push origin feat", same, 1)
expect("T17 nothing ahead of origin/main is silent", verdict, "silent")

verdict, _ = run("git push origin :feat", repo, 1)
expect("T18 colon-refspec delete is silent", verdict, "silent")
verdict, _ = run("AI_CONFIG_SKIP_PUSH_CHECKS=\"'   '\" git push origin feat", repo, 1)
expect("T19 whitespace-only bypass is refused", verdict, "DENY")
verdict, _ = run("AI_CONFIG_SKIP_PUSH_CHECKS=false git push origin feat", repo, 1)
expect("T20 boolean-false bypass is refused", verdict, "DENY")

import importlib.util
spec = importlib.util.spec_from_file_location("hook", HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)
parsed = hook.parse_workflow(
    "jobs:\n  c:\n    uses: Morrison-Lab/gha/.github/workflows/check-term-links.yml@v3\n"
    "    with:\n      globs: '*.qmd # not a comment'\n      allow-file: # nothing here\n"
    "      terms-file: terms.txt # real comment\n"
)
expect("T21 quoted # kept, comment-only value skipped, trailing comment cut",
       parsed[0]["inputs"], {"globs": "*.qmd # not a comment", "terms-file": "terms.txt"})

verdict, out = run("git push origin main:feat2", repo, 1)
expect("T22 pushing a non-HEAD source skips with a note", verdict, "NOTE")
verdict, _ = run("git push origin HEAD:refs/heads/other", repo, 1)
expect("T23 HEAD:other is still checked", verdict, "DENY")
parsed = hook.parse_workflow(
    "jobs:\n  c:\n    uses: Morrison-Lab/gha/.github/workflows/check-term-links.yml@" + "a" * 40 + "\n"
    "    with:\n      globs: |\n        *.qmd\n      terms-file: terms.txt\n"
)
expect("T24 block scalar skipped, 40-hex pin parsed",
       (parsed[0]["ref"], parsed[0]["inputs"]), ("a" * 40, {"terms-file": "terms.txt"}))

verdict, _ = run(f"git -C {repo} push -o ci.skip origin HEAD", repo, 1)
expect("T25 options before push do not read as a refspec", verdict, "DENY")
other = hook.pushed_other_than_head(["git", "-C", repo, "push", "origin", "HEAD"], repo, git(repo, "rev-parse", "HEAD"))
expect("T26 -C dir and remote are not treated as sources", other, None)

verdict, _ = run("git push origin :old-branch HEAD:new-branch", repo, 1)
expect("T27 a mixed delete-and-ship push is still checked", verdict, "DENY")
verdict, _ = run("git push origin :old-branch", repo, 1)
expect("T28 a delete-only push is silent", verdict, "silent")
verdict, _ = run("git push origin feat", repo, 1, extra={"PUSH_CHECK_BASE_REF": "origin/nonexistent"})
expect("T29 an explicit base that does not resolve is a missing base", verdict, "NOTE")
parsed = hook.parse_workflow(
    "jobs:\n  c:\n    with:\n      globs: '*.md'\n    uses: Morrison-Lab/gha/.github/workflows/check-new-line-breaks.yml@v3\n"
    "  d:\n    uses: Morrison-Lab/gha/.github/workflows/check-term-links.yml@v3\n"
)
expect("T30 with: before uses: is read, and not shared with the next job",
       [(c["name"], c["inputs"]) for c in parsed],
       [("check-new-line-breaks", {"globs": "*.md"}), ("check-term-links", {})])

nonblocking = make_repo({"check-term-links.yml": WORKFLOW.replace("whole-tree:", "fail: false\n      whole-tree:")})
run("git push origin feat", nonblocking, 0)
env_tl = json.load(open(os.path.join(LOG, "check-term-links.py.env"), encoding="utf-8"))
expect("T31 a repo's fail: false is passed through", env_tl.get("TERM_LINKS_FAIL"), "false")

verdict, _ = run("git push --tags origin", repo, 1)
expect("T32 a tags-only push is silent", verdict, "silent")
expect("T33 a directory named push does not hide the refspecs",
       hook.refspecs(["git", "-C", "push", "push", "origin", "HEAD:x"]), ["HEAD:x"])
verdict, _ = run("git push origin feat", repo, 1, extra={"NLB_GLOBS": "*.nothing", "TERM_LINKS_GLOBS": "*.nothing"})
env_tl = json.load(open(os.path.join(LOG, "check-term-links.py.env"), encoding="utf-8"))
expect("T34 caller NLB_/TERM_LINKS_ variables do not leak into a check",
       env_tl.get("TERM_LINKS_GLOBS"), None)

terms_root = tempfile.mkdtemp(prefix="npc-terms-")
for site in ("mds", "pds", "sds", "lds"):
    os.makedirs(os.path.join(terms_root, site))
lds = make_repo({"check-term-links.yml": WORKFLOW})
git(lds, "remote", "add", "origin", "https://github.com/Morrison-Lab/lds.git")
run("git push origin feat", lds, 0, extra={"PUSH_CHECK_TERMS_ROOT": terms_root})
env_tl = json.load(open(os.path.join(LOG, "check-term-links.py.env"), encoding="utf-8"))
expect("T35 lds gets mds, pds and sds as terms dirs, as CI does",
       env_tl.get("TERM_LINKS_TERMS_DIRS"), " ".join(os.path.join(terms_root, s) for s in ("mds", "pds", "sds")))
verdict, _ = run("git push origin feat", lds, 0, extra={"PUSH_CHECK_TERMS_ROOT": "/nonexistent-terms"})
expect("T36 unfetchable terms repos fail open with a note", verdict, "NOTE")
# ai-config#5921: without a site's terms, the check calls a marker for one of them stale.
STALE = "[stale-allow] This opt-out pragma suppresses no finding on its line; delete it."
UNLINKED = "[unlinked-first-use] model"


def term_output(*found):
    """What gha's check-term-links.py prints for these findings: the count, then each one twice."""
    return "\n".join([f"check-term-links: {len(found)} finding(s); 212 known term(s).", "",
                      *(f"  a.qmd:{i}: {text}" for i, text in enumerate(found, 1)),
                      *(f"::error file=a.qmd,line={i}::{text}" for i, text in enumerate(found, 1))])


NO_TERMS = {"PUSH_CHECK_TERMS_ROOT": "/nonexistent-terms"}
verdict, out = run("git push origin feat", lds, 1, extra={**NO_TERMS, "STUB_FINDINGS": term_output(STALE)})
expect("T36b only stale markers and no terms: the push goes through, with a note to keep them",
       (verdict, "Keep every opt-out marker" in out.get("systemMessage", ""), "stale-allow" in str(out)),
       ("NOTE", True, False))
verdict, out = run("git push origin feat", lds, 1, extra={**NO_TERMS, "STUB_FINDINGS": term_output(STALE, UNLINKED)})
expect("T36c a real finding still denies, without the stale one",
       (verdict, "unlinked-first-use" in str(out), "stale-allow" in str(out)), ("DENY", True, False))
verdict, out = run("git push origin feat", lds, 1,
                   extra={"PUSH_CHECK_TERMS_ROOT": terms_root, "STUB_FINDINGS": term_output(STALE)})
expect("T36d with every site's terms, a stale marker denies", (verdict, "stale-allow" in str(out)), ("DENY", True))
verdict, _ = run("git push origin feat", lds, 1, extra={**NO_TERMS, "STUB_FINDINGS": "Traceback: broken"})
expect("T36e a failure with no finding still denies", verdict, "DENY")
CRASH = 'Traceback (most recent call last):\n  File "x.py", line 1\nKeyError: 1'
verdict, out = run("git push origin feat", lds, 1, extra={**NO_TERMS, "STUB_FINDINGS": f"{term_output(STALE)}\n{CRASH}"})
expect("T36f a crash after a stale marker still denies, and shows the crash",
       (verdict, "KeyError" in str(out), "stale-allow" in str(out)), ("DENY", True, False))
verdict, _ = run("git push origin feat", lds, 1, extra={**NO_TERMS, "STUB_FINDINGS": f"{term_output(STALE)}\nTraceback: broken"})
expect("T36g so does a crash line with no space after Traceback", verdict, "DENY")
verdict, out = run("git push origin feat", lds, 1, extra={**NO_TERMS, "STUB_FINDINGS": f"{term_output(STALE)}\nKeyError: 1"})
expect("T36h so does any other line the check does not normally print",
       (verdict, "KeyError" in str(out)), ("DENY", True))
verdict, _ = run("git push origin feat", lds, 1,
                 extra={**NO_TERMS, "STUB_FINDINGS": f"{term_output(STALE)}\n::notice::read 3 sites"})
expect("T36i a notice does not deny", verdict, "NOTE")
verdict, _ = run("git push origin feat", lds, 1, extra={**NO_TERMS, "STUB_FINDINGS": f"{term_output(STALE)}\nWARNING: 2 errors found"})
expect("T36j any other line that counts errors denies", verdict, "DENY")
with tempfile.TemporaryDirectory() as partial_root:
    os.makedirs(os.path.join(partial_root, "mds"))
    verdict, out = run("git push origin feat", lds, 1,
                       extra={"PUSH_CHECK_TERMS_ROOT": partial_root, "STUB_FINDINGS": term_output(STALE)})
expect("T36k one site's terms of three: the marker is kept",
       (verdict, "stale-allow" in str(out)), ("NOTE", False))
sds = make_repo({"check-term-links.yml": WORKFLOW})
git(sds, "remote", "add", "origin", "git@github.com:Morrison-Lab/sds.git")
run("git push origin feat", sds, 0, extra={"PUSH_CHECK_TERMS_ROOT": terms_root})
env_tl = json.load(open(os.path.join(LOG, "check-term-links.py.env"), encoding="utf-8"))
expect("T37 sds gets only mds and pds (ssh remote parsed)",
       env_tl.get("TERM_LINKS_TERMS_DIRS"), " ".join(os.path.join(terms_root, s) for s in ("mds", "pds")))
dds = make_repo({"check-term-links.yml": WORKFLOW})
git(dds, "remote", "add", "origin", "https://github.com/Morrison-Lab/dds.git")
run("git push origin feat", dds, 0, extra={"PUSH_CHECK_TERMS_ROOT": terms_root})
env_tl = json.load(open(os.path.join(LOG, "check-term-links.py.env"), encoding="utf-8"))
# ai-config#6173: gha gives dds the four sites it gives mlg.
expect("T37b dds gets mds, pds, sds and lds as terms dirs, as CI does",
       env_tl.get("TERM_LINKS_TERMS_DIRS"), " ".join(os.path.join(terms_root, s) for s in ("mds", "pds", "sds", "lds")))
# ai-config#6175: the sites come from gha's workflow, so a change there needs no edit here.
open(TERMS_WORKFLOW, "w", encoding="utf-8").write(TERMS_CASE.replace("morrison-lab/mlg | ", "").replace(
    'dds) TERMS_FROM="Morrison-Lab/mds ', 'dds) TERMS_FROM="'))
run("git push origin feat", dds, 0, extra={"PUSH_CHECK_TERMS_ROOT": terms_root})
env_tl = json.load(open(os.path.join(LOG, "check-term-links.py.env"), encoding="utf-8"))
expect("T37c a site gha drops is dropped here",
       env_tl.get("TERM_LINKS_TERMS_DIRS"), " ".join(os.path.join(terms_root, s) for s in ("pds", "sds", "lds")))
os.remove(TERMS_WORKFLOW)
verdict, out = run("git push origin feat", dds, 0, extra={"PUSH_CHECK_TERMS_ROOT": terms_root})
expect("T37d an unreadable list of sites is reported",
       (verdict, "could not read which sites" in str(out)), ("NOTE", True))
open(TERMS_WORKFLOW, "w", encoding="utf-8").write(TERMS_CASE)
none = make_repo({"check-term-links.yml": WORKFLOW.replace("whole-tree:", "terms-from: none\n      whole-tree:")})
git(none, "remote", "add", "origin", "https://github.com/Morrison-Lab/lds.git")
run("git push origin feat", none, 0, extra={"PUSH_CHECK_TERMS_ROOT": terms_root})
env_tl = json.load(open(os.path.join(LOG, "check-term-links.py.env"), encoding="utf-8"))
expect("T38 terms-from: none turns the default off", "TERM_LINKS_TERMS_DIRS" in env_tl, False)
explicit = make_repo({"check-term-links.yml": WORKFLOW.replace("whole-tree:", "terms-from: 'Morrison-Lab/pds'\n      whole-tree:")})
git(explicit, "remote", "add", "origin", "https://github.com/Morrison-Lab/lds.git")
run("git push origin feat", explicit, 0, extra={"PUSH_CHECK_TERMS_ROOT": terms_root})
env_tl = json.load(open(os.path.join(LOG, "check-term-links.py.env"), encoding="utf-8"))
expect("T39 a literal terms-from overrides the default",
       env_tl.get("TERM_LINKS_TERMS_DIRS"), os.path.join(terms_root, "pds"))


# gha#2397: sites whose multi-word terms alone count, in a second `case` of the same workflow.
PHRASES_CASE = 'case "$repo_lc" in\n  morrison-lab/pds | morrison-lab/lds) PHRASES_FROM="Morrison-Lab/lads Morrison-Lab/vcods" ;;\nesac\n'
open(TERMS_WORKFLOW, "w", encoding="utf-8").write(TERMS_CASE + PHRASES_CASE)
with tempfile.TemporaryDirectory() as phrases_root:
    for site in ("mds", "pds", "sds", "lads", "vcods"):
        os.makedirs(os.path.join(phrases_root, site))

    def phrase_env(cwd):
        run("git push origin feat", cwd, 0, extra={"PUSH_CHECK_TERMS_ROOT": phrases_root})
        env = json.load(open(os.path.join(LOG, "check-term-links.py.env"), encoding="utf-8"))
        return tuple(" ".join(os.path.basename(d) for d in env.get(f"TERM_LINKS_{which}_DIRS", "").split())
                     for which in ("TERMS", "PHRASES"))

    expect("T39b lds gets the phrases-only sites apart from its prerequisite sites",
           phrase_env(lds), ("mds pds sds", "lads vcods"))
    expect("T39c a site with no phrases default gets none", phrase_env(sds), ("mds pds", ""))
    expect("T39d terms-from: none turns both defaults off", phrase_env(none), ("", ""))
    expect("T39e a literal terms-from keeps the phrases default", phrase_env(explicit), ("pds", "lads vcods"))
    no_phrases = make_repo({"check-term-links.yml": WORKFLOW.replace("whole-tree:", "phrases-from: none\n      whole-tree:")})
    git(no_phrases, "remote", "add", "origin", "https://github.com/Morrison-Lab/lds.git")
    expect("T39f phrases-from: none keeps the prerequisite sites", phrase_env(no_phrases), ("mds pds sds", ""))
    only_phrases = make_repo({"check-term-links.yml": WORKFLOW.replace(
        "whole-tree:", "terms-from: none\n      phrases-from: Morrison-Lab/lads\n      whole-tree:")})
    git(only_phrases, "remote", "add", "origin", "https://github.com/Morrison-Lab/lds.git")
    expect("T39h a literal phrases-from counts beside terms-from: none", phrase_env(only_phrases), ("", "lads"))
    os.rmdir(os.path.join(phrases_root, "vcods"))
    verdict, out = run("git push origin feat", lds, 1,
                       extra={"PUSH_CHECK_TERMS_ROOT": phrases_root, "STUB_FINDINGS": term_output(STALE)})
    expect("T39g a phrases-only site that is not fetched keeps the opt-out markers",
           (verdict, "could not fetch Morrison-Lab/vcods" in str(out), "stale-allow" in str(out)), ("NOTE", True, False))
open(TERMS_WORKFLOW, "w", encoding="utf-8").write(TERMS_CASE)

# lds#2793 (2026-11-18): check-title-references is warn-only in lds (`fail: false`), but
# lds's annotation gate fails CI on its warnings, so the push was predicted clean and went red.
CTR = """name: Check title references
on:
  pull_request:
jobs:
  check:
    uses: Morrison-Lab/gha/.github/workflows/check-title-references.yml@v3
    with:
      fail: false
      whole-tree: ${{ github.event_name == 'workflow_dispatch' }}
      paths-ignore: '_extensions/**,**/outtakes/**'
"""
GATE = """name: Annotation gate
on:
  workflow_run:
    workflows: [x]
    types: [completed]
jobs:
  gate:
    uses: Morrison-Lab/gha/.github/workflows/annotation-gate-run.yml@v3
"""
ungated = make_repo({"check-title-references.yml": CTR})
verdict, _ = run("git push origin feat", ungated, 0)
env_ctr = json.load(open(os.path.join(LOG, "check-title-references.py.env"), encoding="utf-8"))
expect("T44 title-references runs with the repo's paths-ignore",
       env_ctr.get("CTR_PATHS_IGNORE"), "_extensions/**,**/outtakes/**")
expect("T45 without an annotation gate, fail: false is passed through", env_ctr.get("CTR_FAIL"), "false")
gated = make_repo({"check-title-references.yml": CTR, "annotation-gate.yml": GATE})
verdict, out = run("git push origin feat", gated, 0)
env_ctr = json.load(open(os.path.join(LOG, "check-title-references.py.env"), encoding="utf-8"))
expect("T46 an annotation gate makes a warn-only check blocking", env_ctr.get("CTR_FAIL"), "true")
verdict, out = run("git push origin feat", gated, 1)
expect("T47 a failing title-references check denies the push", verdict, "DENY")
expect("T48 the deny names title-references",
       "check-title-references failed" in out["hookSpecificOutput"]["permissionDecisionReason"], True)
verdict, _ = run("git push origin feat", gated, 0, extra={"CTR_GLOBS": "*.nothing"})
env_ctr = json.load(open(os.path.join(LOG, "check-title-references.py.env"), encoding="utf-8"))
expect("T49 caller CTR_ variables do not leak into a check", env_ctr.get("CTR_GLOBS"), None)

# psw#761: psw#755's first push failed CI on check-self-credits, which no local step ran.
SELF_CREDITS = """name: Check self-credits
on:
  pull_request:
jobs:
  check:
    uses: Morrison-Lab/gha/.github/workflows/check-self-credits.yml@v3
    with:
      config: '.github/works.yml'
      paths-ignore: '_extensions/**,latex-macros/**'
"""


def self_credits_env(workflows, extra=None):
    run("git push origin feat", make_repo(workflows), 0, extra=extra)
    return json.load(open(os.path.join(LOG, "check-self-credits.py.env"), encoding="utf-8"))


env_rc = self_credits_env({"c.yml": SELF_CREDITS}, extra={"RC_GLOBS": "*.nothing"})
expect("T92 self-credits runs with the repo's config and paths-ignore",
       (env_rc.get("RC_CONFIG"), env_rc.get("RC_PATHS_IGNORE")),
       (".github/works.yml", "_extensions/**,latex-macros/**"))
expect("T93 caller RC_ variables do not leak into a check", env_rc.get("RC_GLOBS"), None)
expect("T94 with no fail: input, self-credits keeps gha's warn-only default", env_rc.get("RC_FAIL"), "false")
env_rc = self_credits_env({"c.yml": SELF_CREDITS + "      fail: true\n"})
expect("T95 fail: true makes self-credits blocking", env_rc.get("RC_FAIL"), "true")
env_rc = self_credits_env({"c.yml": SELF_CREDITS, "annotation-gate.yml": GATE})
expect("T96 an annotation gate makes self-credits blocking", env_rc.get("RC_FAIL"), "true")
verdict, out = run("git push origin feat", make_repo({"c.yml": SELF_CREDITS + "      fail: true\n"}), 1)
expect("T97 a failing self-credits check denies the push and is named",
       (verdict, "check-self-credits failed" in json.dumps(out)), ("DENY", True))

# ai-config#5681: mds#819's result with no definition link passed CI and failed the merge gate.
RESULT_LINKS = SELF_CREDITS.replace("check-self-credits", "check-result-definition-links").replace(
    "      config: '.github/works.yml'\n", "")
for case, extra_files, fail, code, want in (
        ("a warn-only result-links finding passes where no gate reads warnings", {}, "false", 0, "silent"),
        ("a result-links finding denies a push to a repo with an annotation gate",
         {"annotation-gate.yml": GATE}, "true", 1, "DENY")):
    verdict, out = run("git push origin feat", make_repo({"c.yml": RESULT_LINKS, **extra_files}), code)
    env_crdl = json.load(open(os.path.join(LOG, "check-result-definition-links.py.env"), encoding="utf-8"))
    expect("T101 " + case, (verdict, env_crdl.get("CRDL_FAIL"), env_crdl.get("CRDL_PATHS_IGNORE")),
           (want, fail, "_extensions/**,latex-macros/**"))

# A tracked edit that the push does not carry must not deny it: CI never sees that edit.
# HEAD's a.qmd holds the one line "y", and the working copy adds a second, uncommitted line.
dirty = make_repo({})
os.symlink("a.qmd", os.path.join(dirty, "link.qmd"))
with open(os.path.join(dirty, "old.qmd"), "w", encoding="utf-8") as fh:
    fh.write("A committed line that is long enough to be found again.\n")
git(dirty, "add", "link.qmd", "old.qmd"); git(dirty, "commit", "-qm", "link")
git(dirty, "mv", "old.qmd", "renamed.qmd")
with open(os.path.join(dirty, "renamed.qmd"), "a", encoding="utf-8") as fh:
    fh.write("A new line.\n")
open(os.path.join(dirty, "a.qmd"), "w", encoding="utf-8").write("y\nuncommitted\n")
open(os.path.join(dirty, "new, file.qmd"), "w", encoding="utf-8").write("new\n")
git(dirty, "add", "new, file.qmd")
NEW_LINE, OLD_LINE = "::error file=a.qmd,line=2::bad", "::error file=a.qmd,line=1::bad"
for label, output, want in (
    ("T98 a finding on an uncommitted line", NEW_LINE, True),
    ("T98 a warning on an uncommitted line, with a title", "::warning title=t,file=a.qmd,line=2::bad", True),
    ("T98 a file that HEAD does not hold, with an escaped name", "::error file=new%2C file.qmd,line=1::bad", True),
    ("T98 a new line in a file renamed since", "::error file=renamed.qmd,line=2::bad", True),
    ("T99 a finding on a committed line", OLD_LINE, False),
    ("T99 one finding of each kind", NEW_LINE + "\n" + OLD_LINE, False),
    ("T99 a finding with no place beside an uncommitted one", NEW_LINE + "\n::error::bad config", False),
    ("T99 a place named only in the message", "::error title=t::see,file=a.qmd,line=2", False),
    ("T99 a crash with no finding", "Traceback (most recent call last):", False),
    ("T99 a line past the end of the file", "::error file=a.qmd,line=99::bad", False),
    ("T99 a committed symlink, which git shows as its target's path", "::error file=link.qmd,line=1::bad", False),
    ("T99 a committed line in a file renamed since", "::error file=renamed.qmd,line=1::bad", False),
    ("T99 a file that is not there", "::error file=gone.qmd,line=1::bad", False),
):
    expect(f"{label}: only uncommitted is {want}", hook.only_uncommitted(dirty, output), want)

# ai-config#4986: lds's cluster-checks.yml runs its diff-scoped checks as run-check.sh lines.
BUNDLED = """name: Cluster checks
on:
  pull_request:
jobs:
  checks:
    steps:
      - name: Check out gha
        uses: actions/checkout@v7
        with:
          repository: Morrison-Lab/gha
          ref: v3
          path: .gha
      - name: Run
        with:
          steps: |
            .gha/run-check/run-check.sh check-avoided-words CAW_BASE_REF='${{ github.event_name == 'pull_request' && 'HEAD^1' || '' }}' CAW_WHOLE_TREE='${{ github.event_name == 'workflow_dispatch' && 'true' || 'false' }}' CAW_GLOBS='*.qmd *.md' CAW_FAIL=false -- python3 -u .gha/check-avoided-words/check-avoided-words.py
            .gha/run-check/run-check.sh check-new-line-breaks NLB_BASE_REF='${{ github.event_name == 'pull_request' && 'HEAD^1' || '' }}' NLB_GLOBS='*.bundled' NLB_FAIL=true -- python3 -u .gha/check-new-line-breaks/check-new-line-breaks.py
            .gha/run-check/run-check.sh check-quarto-links QL_GLOBS='*.qmd' QL_FAIL=true -- python3 -u .gha/check-quarto-links/check-quarto-links.py
"""
for name in ("check-avoided-words.py.env", "check-quarto-links.py.env", "check-new-line-breaks.py.env"):
    if os.path.exists(os.path.join(LOG, name)):
        os.remove(os.path.join(LOG, name))
bundled = make_repo({"cluster-checks.yml": BUNDLED})
verdict, _ = run("git push origin feat", bundled, 0, extra={"CAW_PATHS_IGNORE": "stray"})
env_caw = json.load(open(os.path.join(LOG, "check-avoided-words.py.env"), encoding="utf-8"))
expect("T50 a bundled line runs with its own assignments",
       (env_caw.get("CAW_GLOBS"), env_caw.get("CAW_FAIL")), ("*.qmd *.md", "false"))
expect("T51 the pull-request expression becomes origin/main, the dispatch one false",
       (env_caw.get("CAW_BASE_REF"), env_caw.get("CAW_WHOLE_TREE")), ("origin/main", "false"))
expect("T52 a stray variable with the line's prefix does not leak", "CAW_PATHS_IGNORE" in env_caw, False)
expect("T53 a whole-tree line (no base ref) is not run", os.path.exists(os.path.join(LOG, "check-quarto-links.py.env")), False)
expect("T54 passing bundled checks stay silent", verdict, "silent")
verdict, out = run("git push origin feat", bundled, 1)
expect("T55 a failing bundled check denies, naming it",
       (verdict, "check-avoided-words failed" in out["hookSpecificOutput"].get("permissionDecisionReason", "")),
       ("DENY", True))
both = make_repo({"cluster-checks.yml": BUNDLED, "check-new-line-breaks.yml": NLB})
run("git push origin feat", both, 0)
env_nlb = json.load(open(os.path.join(LOG, "check-new-line-breaks.py.env"), encoding="utf-8"))
expect("T56 a check with its own caller runs from the caller, not the bundled line", env_nlb.get("NLB_GLOBS"), "*.md *.qmd")
bundled_gated = make_repo({"cluster-checks.yml": BUNDLED, "annotation-gate.yml": GATE})
run("git push origin feat", bundled_gated, 0)
env_caw = json.load(open(os.path.join(LOG, "check-avoided-words.py.env"), encoding="utf-8"))
expect("T57 an annotation gate makes a bundled warn-only check blocking", env_caw.get("CAW_FAIL"), "true")
expect("T60 the lds line form parses: name, ref, command",
       [(c["name"], c["ref"], c["command"][-1]) for c in hook.parse_run_check_lines(BUNDLED)],
       [(n, "v3", f".gha/{n}/{n}.py") for n in ("check-avoided-words", "check-new-line-breaks")])
SHORT = BUNDLED.replace("github.event_name == 'pull_request' && 'HEAD^1'", "github.event.pull_request && 'HEAD^1'")
expect("T89 the short base-ref form (lds#3490) parses like the long one",
       [c["unhandled"] for c in hook.parse_run_check_lines(SHORT)],
       [c["unhandled"] for c in hook.parse_run_check_lines(BUNDLED)])
expect("T89 the fixture holds the short form", SHORT != BUNDLED, True)
# lds#3559: the plan step fills in @BASE_REF@ and @WHOLE_TREE@, so a local run does the same.
PLACEHOLDERS = BUNDLED.replace("${{ github.event_name == 'pull_request' && 'HEAD^1' || '' }}", "@BASE_REF@")
PLACEHOLDERS = PLACEHOLDERS.replace("${{ github.event_name == 'workflow_dispatch' && 'true' || 'false' }}", "@WHOLE_TREE@")
expect("T90 the fixture holds the placeholder form", "${{" in PLACEHOLDERS, False)
expect("T90 the placeholder form parses like the expression form",
       [(c["unhandled"], c["assigns"]) for c in hook.parse_run_check_lines(PLACEHOLDERS)],
       [(c["unhandled"], c["assigns"]) for c in hook.parse_run_check_lines(BUNDLED)])
for name in ("check-avoided-words.py.env",):
    if os.path.exists(os.path.join(LOG, name)):
        os.remove(os.path.join(LOG, name))
run("git push origin feat", make_repo({"cluster-checks.yml": PLACEHOLDERS}), 0)
env_ph = json.load(open(os.path.join(LOG, "check-avoided-words.py.env"), encoding="utf-8"))
expect("T91 the placeholders become origin/main and false when the check runs",
       (env_ph.get("CAW_BASE_REF"), env_ph.get("CAW_WHOLE_TREE")), ("origin/main", "false"))
for case, before, after in (
        ("T58 an unknown expression", "CAW_WHOLE_TREE='${{ github.event_name == 'workflow_dispatch' && 'true' || 'false' }}'",
         "CAW_WHOLE_TREE='${{ inputs.whole }}'"),
        ("T61 an unquoted expression", "CAW_BASE_REF='${{ github.event_name == 'pull_request' && 'HEAD^1' || '' }}'",
         "CAW_BASE_REF=${{ github.base_ref }}"),
        ("T67 an unclosed quote", "CAW_WHOLE_TREE='${{", "CAW_WHOLE_TREE=\"'${{")):
    verdict, out = run("git push origin feat", make_repo({"cluster-checks.yml": BUNDLED.replace(before, after)}), 0)
    expect(f"{case} fails open with a note naming the check, never runs or skips silently",
           (verdict, "check-avoided-words could not run locally" in out.get("systemMessage", "")), ("NOTE", True))
UNRUN = BUNDLED.replace("CAW_WHOLE_TREE='${{ github.event_name == 'workflow_dispatch' && 'true' || 'false' }}'",
                        "CAW_WHOLE_TREE='${{ inputs.whole }}'")
_, out = run("git push origin feat", make_repo({"cluster-checks.yml": UNRUN}), 0)
msg = out.get("systemMessage", "")
expect("T87 a skipped check is summed up as unchecked, not clean (lds#3307)",
       ("did not run 1 check (check-avoided-words)" in msg, "not clean" in msg, "run_local_checks" in msg),
       (True, True, False))
with_runner = make_repo({"cluster-checks.yml": UNRUN})
os.makedirs(os.path.join(with_runner, "tools"))
open(os.path.join(with_runner, "tools", "run_local_checks.py"), "w", encoding="utf-8").write("")
_, out = run("git push origin feat", with_runner, 0)
expect("T88 the summary names the repo's own runner when it has one",
       "python3 tools/run_local_checks.py" in out.get("systemMessage", ""), True)
commented = hook.parse_run_check_lines(BUNDLED.replace(
    "check-avoided-words.py\n", "check-avoided-words.py # trailing note\n"))
expect("T62 a trailing shell comment is not passed as arguments",
       " ".join(commented[0]["command"]), "python3 -u .gha/check-avoided-words/check-avoided-words.py")
for case, before, after in (("T59 another repository", "repository: Morrison-Lab/gha", "repository: other/gha"),
                            ("T63 another path", "path: .gha", "path: tools/gha")):
    expect(f"{case} is not read as the .gha checkout", hook.parse_run_check_lines(BUNDLED.replace(before, after)), [])
for case, keys in (("T64 keys in another order", ["path: .gha", "ref: v3", "repository: Morrison-Lab/gha"]),
                   ("T66 comments on keys", ["repository: Morrison-Lab/gha # p", "ref: v3 # f", "path: .gha # h"])):
    expect(f"{case} still gives the ref", hook.gha_checkout_ref("      with:\n" + "".join(f"        {k}\n" for k in keys)), "v3")
CMD = "python3 -u .gha/check-avoided-words/check-avoided-words.py"
FAIL, OWN = "CAW_FAIL=false", "is not python on .gha/check-avoided-words/"
# (case, text replaced, replacement, expected substring of an `unhandled` entry)
REFUSED = [
    ("T69 nothing after --", " -- " + CMD, " --", "(empty)"),
    ("T70 not python", CMD, "bash -c true", OWN),
    ("T71 a .. path", CMD, "python3 .gha/../../evil.py", OWN),
    ("T77 another gha script", CMD, "python3 -u .gha/quarto-publish/render-per-file.py . out html", OWN),
    ("T73 PYTHONPATH", FAIL, FAIL + " PYTHONPATH=.", "PYTHONPATH"),
    *[(f"T75 a {p} key", FAIL, FAIL + f" {p}BASE_REF=m {p}LIBRARY=x", f"{p}BASE_REF does not") for p in ("LD_", "TCL_", "TK_")],
    ("T80 a GITHUB_ key", FAIL, FAIL + " GITHUB_BASE_REF=x GITHUB_STEP_SUMMARY=/tmp/x", "GITHUB_BASE_REF does not"),
    ("T79 two *_BASE_REF keys", FAIL, FAIL + " OI_BASE_REF=x", "not exactly one"),
    ("T81 a commit-pinned gha ref", "ref: v3", "ref: " + "a" * 40, "not a named tag"),
    ("T83 a .. gha ref", "ref: v3", "ref: ..", "not a named tag"),
    ("T82 a check's key that picks code to run", FAIL, FAIL + " CAW_BIN_DIR=tools", "CAW_BIN_DIR is not"),
]
for value in ("CAW_FAIL='${{ github.event_name == 'pull_request' && 'true' || 'false' }}'",
              "CAW_BASE_REF=--output=/tmp/x", "CAW_MACROS_FILE=/etc/passwd", "CAW_MACROS_FILE=' /etc/passwd'", "CAW_LIBRARY='x /root/.netrc'",
              "CAW_CONFIG=.github/../../x.yml", "CAW_CONFIG=/etc/passwd", "CAW_CONFIG=.git/config", "CAW_CONFIG='a.yml b.yml'",
              "CAW_LIBRARY=~/x", "CAW_GLOBS='*.qmd ../../etc/*'", "CAW_WHOLE_TREE=true", "CAW_FAIL=-x"):
    REFUSED.append(("T68/T85/T86 " + value, FAIL, FAIL + " " + value, value.split("=")[0] + "="))
for case, before, after, reason in REFUSED:
    refused = hook.parse_run_check_lines(BUNDLED.replace(before, after))
    expect(f"{case} is not run", any(reason in u for u in refused[0]["unhandled"]), True)
with_config = hook.parse_run_check_lines(BUNDLED.replace(FAIL, FAIL + " CAW_CONFIG='.github/own-works.yml'"))
expect("T100 a config file under .github/ is runnable, as lds passes to check-self-credits", with_config[0]["unhandled"], [])
expect("T72 interpreter flags are allowed, and any argument after the script is refused",
       [hook.gha_script_command(f"python3 -I -u .gha/check-x/check-x.py{a}".split(), "check-x") for a in ("", " -o x")], [True, False])
expect("T78 a check name not of the form check-<words> runs nothing",
       hook.gha_script_command("python3 .gha/quarto-publish/quarto-publish.py".split(), "quarto-publish"), False)
# ai-config#5955: read a bundled line as gha's run-check.sh does, and say so when it cannot run.
LINE = next(ln for ln in BUNDLED.splitlines(True) if "check-avoided-words" in ln)
for case, text, reason in (
        ("T101 another check's prefix", BUNDLED.replace("CAW_", "XYZ_"), "XYZ_BASE_REF is not a variable check-avoided-words/action.yml sets"),
        ("T102 a token before -- that is not VAR=value", BUNDLED.replace(FAIL, FAIL + " stray"), "stray is not VAR=value"),
        ("T103 a line with no --", BUNDLED.replace(" -- " + CMD, " " + CMD), "it has no '--' before its command"),
        ("T104 a # inside a word", BUNDLED.replace(CMD, CMD + "#x"), "check-avoided-words.py#x")):
    verdict, out = run("git push origin feat", make_repo({"cluster-checks.yml": text}), 0)
    expect(f"{case} gets a note, and does not run", (verdict, reason in out.get("systemMessage", "")), ("NOTE", True))
expect("T105 a line that starts ./.gha/ is read like one that starts .gha/",
       hook.parse_run_check_lines(BUNDLED.replace(" .gha/run-check", " ./.gha/run-check")), hook.parse_run_check_lines(BUNDLED))
_, out = run("git push origin feat", make_repo({"cluster-checks.yml": BUNDLED.replace(CMD, "bash -c `" + "z" * 5000)}), 0)
expect("T106 a note holds a short piece of the line's text, with no backtick from it",
       (len(out["systemMessage"]) < 1200, "bash -c 'zz" in out["systemMessage"]), (True, True))
# A check-term-links line that is refused before any gha fetch must still reach the notes.
ONE_LINE = BUNDLED[:BUNDLED.index(LINE)] + LINE.replace("check-avoided-words", "check-term-links").replace(FAIL, FAIL + " stray")
terms_line = make_repo({"cluster-checks.yml": ONE_LINE})
git(terms_line, "remote", "add", "origin", "https://github.com/Morrison-Lab/dds.git")
verdict, out = run("git push origin feat", terms_line, 0, extra=NO_TERMS)
expect("T106b a refused check-term-links line gets a note",
       (verdict, "check-term-links could not run locally" in out.get("systemMessage", "")), ("NOTE", True))
expect("T106c and no second note about its sites, since no gha checkout was read for it",
       "could not read which sites" in out.get("systemMessage", ""), False)
twice = make_repo({"cluster-checks.yml": BUNDLED.replace(LINE, LINE.replace(FAIL, FAIL + " stray") + LINE)})
verdict, out = run("git push origin feat", twice, 1)
expect("T107 a refused line does not hide a later runnable one with the same name",
       (verdict, "check-avoided-words failed" in out["hookSpecificOutput"].get("permissionDecisionReason", "")), ("DENY", True))
expect("T108 an exact repeat of a line runs once",
       [c["name"] for c in hook.find_calls(make_repo({"cluster-checks.yml": BUNDLED.replace(LINE, LINE * 2)}))],
       ["check-avoided-words", "check-new-line-breaks"])
no_fail = make_repo({"cluster-checks.yml": BUNDLED.replace(" CAW_FAIL=false", ""), "annotation-gate.yml": GATE})
run("git push origin feat", no_fail, 0)
env_caw = json.load(open(os.path.join(LOG, "check-avoided-words.py.env"), encoding="utf-8"))
expect("T65 under a gate, a line without its FAIL variable is made blocking", env_caw.get("CAW_FAIL"), "true")

# A moved tag (gha slides v3) must reach the cache on the next push, inside the daily window.
origin = tempfile.mkdtemp(prefix="npc-gha-origin-")
git(origin, "init", "-q", "-b", "main")
open(os.path.join(origin, "f"), "w", encoding="utf-8").write("a\n")
git(origin, "add", "-A"); git(origin, "commit", "-qm", "a"); git(origin, "tag", "v3")
hook.GHA_URL = origin
hook.CACHE_ROOT = tempfile.mkdtemp(prefix="npc-cache-")
first = hook.ensure_gha("v3")
old_sha = git(first, "rev-parse", "HEAD")
open(os.path.join(origin, "f"), "w", encoding="utf-8").write("b\n")
git(origin, "commit", "-qam", "b"); git(origin, "tag", "-f", "v3")
new_sha = git(origin, "rev-parse", "HEAD")
open(os.path.join(first, ".git", "refreshed"), "w", encoding="utf-8").write(str(__import__("time").time()))
expect("T40 the cache starts at the tag's first commit", old_sha != new_sha, True)
expect("T41 a tag moved after a fresh stamp is refetched", git(hook.ensure_gha("v3"), "rev-parse", "HEAD"), new_sha)
expect("T42 an unchanged tag reports not moved", hook.remote_moved(first, "v3"), False)
git(first, "remote", "set-url", "origin", "/nonexistent-origin")
expect("T43 an unreadable remote falls back to the stamp", hook.remote_moved(first, "v3"), None)
expect("T84 a .. ref is refused before any clone or cleanup",
       (hook.ensure_gha(".."), hook.ensure_gha("."), os.path.isdir(first)), (None, None, True))
stale = os.path.join(hook.CACHE_ROOT, "gha", old_sha)
os.makedirs(os.path.join(stale, ".git"))
expect("T87 a commit pin is refused, even one an older version cached (ai-config#5933)",
       (hook.ensure_gha(new_sha), hook.ensure_gha(old_sha), hook.ensure_gha(new_sha.upper())), (None, None, None))

# ai-config#5948: a check reads what a committed symlink points at.
outside = os.path.join(tempfile.mkdtemp(prefix="npc-outside-"), "secret")
open(outside, "w", encoding="utf-8").write("x\n")
for label, target, want in (
    ("T88 a symlink to a file outside the repository", outside, "NOTE"),
    ("T89 a relative one", os.path.relpath(outside, tempfile.gettempdir()).join(("../", "")), "NOTE"),
    ("T90 one into .git, whose config can hold a credential", ".git/config", "NOTE"),
    ("T91 one inside the repository", "a.qmd", "DENY"),
    ("T92 one to a missing file inside the repository", "gone.qmd", "DENY"),
):
    r = make_repo({"check-new-line-breaks.yml": NLB})
    os.symlink(target, os.path.join(r, "m.qmd"))
    git(r, "add", "m.qmd"); git(r, "commit", "-qm", "link")
    verdict, out = run("git push origin feat", r, 1)
    expect(label, (verdict, "`m.qmd`" in out.get("systemMessage", "")), (want, want == "NOTE"))

# ai-config#4760: check-typos, and where its program comes from.
if os.name == "posix":  # the installer is a shell script, and Windows names the program typos.exe
    typos_repo = make_repo({"check-typos.yml": TYPOS})
    on_path = tempfile.mkdtemp(prefix="npc-bin-")
    open(os.path.join(on_path, "typos"), "w", encoding="utf-8").write("")
    os.chmod(os.path.join(on_path, "typos"), 0o755)
    path = {"PATH": on_path + os.pathsep + os.environ["PATH"]}
    typos_log = os.path.join(LOG, "check-typos.py.env")
    verdict, _ = run("git push origin feat", typos_repo, 1, extra=path)
    expect("T109 a typo denies the push", verdict, "DENY")
    env_ty = json.load(open(typos_log, encoding="utf-8"))
    expect("T110 the repository's globs, the base and the root reach the check",
           (env_ty.get("TYPOS_GLOBS"), env_ty.get("TYPOS_BASE_REF"), env_ty.get("TYPOS_TARGET")),
           ("*.md *.qmd", "origin/main", "."))
    os.remove(typos_log)
    line = next(ln for ln in BUNDLED.splitlines(True) if "check-new-line-breaks" in ln)
    with_typos = BUNDLED.replace(line, line.replace("check-new-line-breaks", "check-typos").replace("NLB_", "TYPOS_"))
    run("git push origin feat", make_repo({"cluster-checks.yml": with_typos}), 0, extra=path)
    env_ty = json.load(open(typos_log, encoding="utf-8"))
    expect("T111 a bundled line gets the program and the root too",
           (env_ty.get("TYPOS_GLOBS"), bool(env_ty.get("TYPOS_BIN_DIR")), env_ty.get("TYPOS_TARGET")),
           ("*.bundled", True, "."))
    no_install = stub_dir()
    os.remove(os.path.join(no_install, "check-typos", "install-typos.sh"))
    with mock.patch.multiple(hook.platform, system=lambda: "Linux", machine=lambda: "x86_64"):
        with mock.patch.object(hook, "CACHE_ROOT", tempfile.mkdtemp(prefix="npc-typos-")):
            installed = hook.typos_dir(GHA)
            expect("T112 gha's pinned version is installed, not one the repository names",
                   (os.path.basename(installed or ""),
                    open(os.path.join(installed or "", "typos"), encoding="utf-8").read().strip()),
                   ("1.49.0", "1.49.0 abc123"))
            expect("T113 an installed version is reused", hook.typos_dir(no_install), installed)
        with mock.patch.object(hook, "CACHE_ROOT", tempfile.mkdtemp(prefix="npc-typos-")):
            with mock.patch.object(hook.shutil, "which", lambda name: "/opt/bin/typos"):
                expect("T114 a failed install falls back to PATH", hook.typos_dir(no_install), "/opt/bin")
            with mock.patch.object(hook.shutil, "which", lambda name: None):
                calls = [{"name": "check-typos", "ref": "v3", "inputs": {}}]
                calls += [c for c in hook.parse_run_check_lines(with_typos) if c["name"] == "check-typos"]
                expect("T115 no program at all is an error, not a finding",
                       [hook.run_check(typos_repo, no_install, call, "origin/main")[1:] for call in calls],
                       [("error", "no `typos` program; run `pip install typos`")] * 2)
expect("T116 the count after the findings does not make an uncommitted typo look committed",
       bool(hook.FINDING_COUNT.match("::error::check-typos: 1 typo(s) found.")), True)

# ai-config#4760: gha's bundle, which one `content-checks.yml` caller runs.
BUNDLE = """name: Content checks
on:
  pull_request:
jobs:
  check:
    uses: Morrison-Lab/gha/.github/workflows/content-checks.yml@v3
    with:
      config: .github/own.yml
      whole-tree: ${{ github.event_name == 'workflow_dispatch' }}
"""
BUNDLE_STUB = """import os, sys
assert sys.argv[sys.argv.index("--base-ref") + 1] == "origin/main"
assert sys.argv[sys.argv.index("--config") + 1] == ".github/own.yml"
rows = [r.split("=", 1) for r in os.environ["BUNDLE_ROWS"].split("|")]
if "--list" in sys.argv:
    sys.exit(print(*(name for name, _ in rows), sep="\\n"))
for name, line in rows:
    if name in sys.argv:
        print(f"::group::{name}", line, "::endgroup::",
              f"| {name} | {'FAIL' if line.startswith('::error') else 'pass'} | 0 |", sep="\\n")
"""
os.makedirs(os.path.join(GHA, "content-checks"))
open(os.path.join(GHA, "content-checks", "run-content-checks.py"), "w", encoding="utf-8").write(BUNDLE_STUB)
os.makedirs(os.path.join(GHA, "check-removed-content"))
open(os.path.join(GHA, "check-removed-content", "action.yml"), "w", encoding="utf-8").write("inputs:\n  pr-body:\n")


def push_bundle(rows, workflows=None):
    kind, answer = run("git push origin feat", make_repo({"content-checks.yml": BUNDLE, **(workflows or {})}), 0,
                       extra={"BUNDLE_ROWS": rows})
    return kind, answer.get("hookSpecificOutput", {}).get("permissionDecisionReason", "") + answer.get("systemMessage", "")


AT = "file=a.qmd,line=1::"
kind, text = push_bundle(f"check-a=fine|check-b=::error {AT}wrong")
expect("T100 a failing check of the bundle denies, naming it and not the others",
       (kind, "check-b failed" in text, "wrong" in text, "check-a" in text), ("DENY", True, True, False))
expect("T101 a passing bundle is silent", push_bundle("check-a=fine|check-b=fine")[0], "silent")
kind, text = push_bundle(f"check-removed-content=::error {AT}say why")
expect("T102 a check that the description can clear only notes", (kind, "say why" in text), ("NOTE", True))
expect("T103 a warning is silent without an annotation gate", push_bundle(f"check-a=::warning {AT}maybe")[0], "silent")
kind, text = push_bundle(f"check-a=::warning {AT}maybe", {"annotation-gate.yml": GATE})
expect("T104 a warning notes where the annotation gate would fail on it",
       (kind, "check-a warns" in text, "maybe" in text), ("NOTE", True, True))
kind, text = push_bundle(f"check-term-links=::error {AT}bundled copy|check-b=fine", {"check-term-links.yml": WORKFLOW})
expect("T105 a check with its own caller does not run from the bundle too", (kind, "bundled copy" in text), ("silent", False))
no_bundle = stub_dir()
kind, answer = run("git push origin feat", make_repo({"content-checks.yml": BUNDLE}), 0, gha=no_bundle)
expect("T106 a gha checkout with no bundle fails open with a note",
       (kind, "content-checks could not run locally" in answer.get("systemMessage", "")), ("NOTE", True))

real = os.environ.get("GHA_REAL_DIR")
if real:
    r = make_repo({"check-typos.yml": TYPOS})
    open(os.path.join(r, "bad.md"), "w", encoding="utf-8").write("# T\n\nWe recieve the data.\n")
    git(r, "add", "-A"); git(r, "commit", "-qm", "bad")
    verdict, _ = run("git push origin feat", r, 0, gha=real)
    expect("R7 real typos script denies a misspelling", verdict, "DENY")
    git(r, "reset", "-q", "--soft", "HEAD~1"); git(r, "reset", "-q")
    open(os.path.join(r, "a.qmd"), "w", encoding="utf-8").write("We receive the data.\n")
    git(r, "commit", "-qam", "good")
    open(os.path.join(r, "a.qmd"), "w", encoding="utf-8").write("We recieve the data.\n")
    verdict, out = run("git push origin feat", r, 0, gha=real)
    expect("R8 real typos script only notes a misspelling left uncommitted",
           (verdict, "check-typos reports only uncommitted text" in out.get("systemMessage", "")), ("NOTE", True))
    r = make_repo({"check-new-line-breaks.yml": NLB})
    open(os.path.join(r, "bad.md"), "w", encoding="utf-8").write("# T\n\nFirst sentence. Second sentence on the same line.\n")
    git(r, "add", "-A"); git(r, "commit", "-qm", "bad")
    verdict, _ = run("git push origin feat", r, 0, gha=real)
    expect("R1 real nlb script denies a packed line", verdict, "DENY")
    own_works = "urls:\n  - morrison-lab.github.io\n"
    lds = "[ethics chapter](https://morrison-lab.github.io/lds/chapters/ethics.html)"
    for label, line, want in (
        ("R2 real self-credits script denies a credit to a lab site", f"This section is adapted from the {lds}.", "DENY"),
        ("R3 real self-credits script passes further reading", f"For the first sentence, see the {lds}.", "silent"),
        ("R4 real self-credits script passes an outside credit", "This section is adapted from [Gelman](https://example.org/x).", "silent"),
    ):
        workflow = NLB.replace("check-new-line-breaks", "check-self-credits")
        r = make_repo({"check-self-credits.yml": workflow})
        open(os.path.join(r, ".github", "own-works.yml"), "w", encoding="utf-8").write(own_works)
        open(os.path.join(r, "page.md"), "w", encoding="utf-8").write(f"# T\n\n{line}\n")
        git(r, "add", "-A"); git(r, "commit", "-qm", "page")
        verdict, _ = run("git push origin feat", r, 0, gha=real)
        expect(label, verdict, want)
    open(os.path.join(r, "page.md"), "a", encoding="utf-8").write(f"\nThis section is adapted from the {lds}.\n")
    verdict, out = run("git push origin feat", r, 0, gha=real)
    expect("R5 real self-credits script only notes a credit left uncommitted",
           (verdict, "check-self-credits reports only uncommitted text" in out.get("systemMessage", "")), ("NOTE", True))
    git(r, "commit", "-qam", "credit")
    verdict, _ = run("git push origin feat", r, 0, gha=real)
    expect("R6 real self-credits script denies that credit once committed", verdict, "DENY")

# gha's changed-line R lint (ai-config#7603). scripts/test_changed_r_lint.py covers the module;
# this pins that the hook reads the workflow and passes on what the lint says.
R_LINT = """name: Lint changed lines
on:
  pull_request:
jobs:
  lint:
    uses: Morrison-Lab/gha/.github/workflows/lint-changed-lines.yml@v3
    with:
      file-pattern: '[.]([Rr]|[Rr]md|[Qq]md)$'
      install-package: false
"""
r_bin = tempfile.mkdtemp(prefix="npc-r-")
write_fake_exe(r_bin, "Rscript", """#!/bin/sh
case "$1 $2" in
  "--no-init-file "*lint-changed-lines.R) ;;
  *) echo "unexpected call: $*" >&2; exit 9 ;;
esac
if [ -n "$STUB_LINT" ]; then echo "$STUB_LINT"; exit 1; fi
""")
r_path = {"PATH": r_bin + os.pathsep + os.environ["PATH"]}
r_repo = make_repo({"lint-changed-lines.yaml": R_LINT})
verdict, _ = run("git push origin feat", r_repo, extra=r_path)
expect("R1 clean R code stays silent", verdict, "silent")
lint_line = "::warning file=a.qmd,line=1,col=1::[assignment_linter] Use <-."
verdict, out = run("git push origin feat", r_repo, extra={**r_path, "STUB_LINT": lint_line})
expect("R2 a lint on a changed line denies", verdict, "DENY")
expect("R3 the reason names the lint",
       "assignment_linter" in out["hookSpecificOutput"]["permissionDecisionReason"], True)
verdict, out = run("git push origin feat", r_repo, extra={**r_path, "STUB_LINT": "no package called lintr"})
expr_repo = make_repo({"lint-changed-lines.yaml": R_LINT.replace("'[.]([Rr]|[Rr]md|[Qq]md)$'", "${{ vars.PATTERN }}")})
_, expr_out = run("git push origin feat", expr_repo, extra={**r_path, "STUB_LINT": lint_line})
expect("R5 an input only CI knows is a note", "`file-pattern` input is not a plain value" in json.dumps(expr_out), True)
expect("R4 an R error is a note", (verdict, "lint-changed-lines could not run locally" in json.dumps(out)), ("NOTE", True))

if fails:
    sys.exit("FAILED:\n" + "\n".join(fails))
print("all passed")
