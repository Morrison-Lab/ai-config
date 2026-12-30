#!/usr/bin/env python3
"""PreToolUse guard: deny `git push` when the repo's own doc checks fail locally.

The incident: lds#1409, lds#1422 and lds#1424 each failed CI's `check-term-links`
or `check-new-line-breaks` within one hour (2026-10-26), though lds
`.claude/project-memory.md` tells every session to run both before pushing prose.
A prose rule that costs a CI round and a reset review on every miss is the case
for a mechanism (`shared/workflow/algorithmatize-checks.md`).

What it does, for each `git push` in the command:

  1. Reads the repo's own caller workflows (`.github/workflows/*.yml`) for jobs
     that `uses:` Morrison-Lab/gha's `check-term-links.yml`,
     `check-new-line-breaks.yml`, `check-title-references.yml` (added after
     lds#2793 failed CI on it, 2026-11-18), `check-typos.yml` (ai-config#4760),
     `check-self-credits.yml` (added after psw#755 failed CI on it, psw#761) or
     `check-result-definition-links.yml` (ai-config#5681), and takes their literal `with:` inputs (globs,
     paths-ignore, terms-file, allow-file, clause settings, config). The repo's CI
     configuration stays the single source; nothing is hard-coded per repo, so
     every repo that calls those workflows is covered (as of 2026-10-26: lds,
     sds, pds, mds and rme; psw and itds once they adopt the two checks).
     It also runs each diff-scoped `.gha/run-check/run-check.sh` line of a
     bundled-checks workflow such as lds's `cluster-checks.yml` (ai-config#4986).
     Such a line runs only when the named check's own `action.yml` sets the line's
     `<prefix>BASE_REF`, and a line the wrapper itself would refuse gets a note
     instead of running or being skipped silently (ai-config#5955).
     And it runs gha's bundle of content checks when the repo calls `content-checks.yml`
     (`scripts/lib/content_checks_bundle.py`, ai-config#4760), with the repo's own
     `.github/content-checks.yml`. A failure that the pull request's description or a label
     can clear is a note, since a push can come before either.
     It also lints the R code the branch adds, when the repo calls gha's
     `lint-changed-lines.yml` (`scripts/lib/changed_r_lint.py`, ai-config#7603), with the
     lab's linters at the commit the workflow pins and nothing installed. It needs R with
     `lintr`, `cyclocomp`, `rex` and `xml2`, and gives a note where one is missing.
  2. Runs gha's own scripts at the ref the workflow pins (`@v3`) from a cached
     shallow clone in `~/.cache/ai-config/gha/` (refetched whenever `git ls-remote`
     shows the tag or branch moved, since `v3` slides; the daily stamp is the
     offline fallback; override with `GHA_CHECKS_DIR` for a checkout), against
     `origin/main`.
  3. DENIES the push when any check exits non-zero, naming the findings.
     A check whose every finding is on uncommitted text gives a note instead,
     since this push does not carry that text.
     A check's `fail: false` is honored, except in a repo that also calls gha's
     annotation gate, which fails CI on the warnings a non-failing check emits.

`check-typos` needs the `typos` program. The hook installs the version gha pins with gha's own
checksum-verified script into `~/.cache/ai-config/typos/`, and falls back to a `typos` on PATH.
It ignores a `version` the repository names, since the repository would supply its checksum too.

`check-term-links` also learns terms from the prerequisite sites (mds, pds, sds, ...),
as CI does through its `terms-dirs` input. The hook reads each repository's sites from gha's
own `check-term-links.yml`, in the checkout it runs the checks from (ai-config#6175; a literal
`terms-from` in the caller workflow overrides it), shallow-clones them into
`~/.cache/ai-config/terms-from/`, and passes them as `TERM_LINKS_TERMS_DIRS`. The sites
whose multi-word terms alone count (gha's `phrases-from`, gha#2397) are read the same way
and passed as `TERM_LINKS_PHRASES_DIRS`. Without
them the hook knew 823 terms to CI's 1909 and passed pushes CI then failed (ai-config#5022).
When a site cannot be fetched, the check also calls an opt-out marker stale if the term it
covers is defined there. Deleting nine such markers made CI fail (ai-config#5921), so those
findings are dropped then.

Bypass: prefix the command with `AI_CONFIG_SKIP_PUSH_CHECKS='<reason>'`. The
reason must be real text (not `1`/`true`); every bypass is appended to
`~/.cache/ai-config/push-check-bypass.log` as one JSON line.

Runs no check when a tracked symlink leads out of the repository's files, since a check
would read and print what the link points at (ai-config#5948).

Fails OPEN, with a visible systemMessage, when the checker cannot be fetched,
times out, the base ref is missing, or such a symlink exists: an unverifiable check
must not wedge a push, but it must not pass silently either.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote

GHA_URL = "https://github.com/Morrison-Lab/gha.git"
CACHE_ROOT = os.path.join(os.path.expanduser("~"), ".cache", "ai-config")
BYPASS_VAR = "AI_CONFIG_SKIP_PUSH_CHECKS"
BYPASS_LOG = os.path.join(CACHE_ROOT, "push-check-bypass.log")
REFRESH_SECONDS = 24 * 3600
CHECK_TIMEOUT = 60
CLONE_TIMEOUT = 40
SHELL_TOOLS = ("Bash", "bash", "run_command", "execute_command", "terminal", "shell")

# workflow file name -> (script path within gha, env prefix, input -> env suffix)
CHECKS = {
    "check-term-links": {
        "script": "check-term-links/check-term-links.py",
        "prefix": "TERM_LINKS_",
        "inputs": {"globs": "GLOBS", "paths-ignore": "PATHS_IGNORE",
                   "terms-file": "TERMS_FILE", "allow-file": "ALLOW_FILE"},
        "base": "BASE_REF",
        "fail": "FAIL",
    },
    "check-new-line-breaks": {
        "script": "check-new-line-breaks/check-new-line-breaks.py",
        "prefix": "NLB_",
        "inputs": {"globs": "GLOBS", "paths-ignore": "PATHS_IGNORE",
                   "clause-breaks": "CLAUSE_BREAKS",
                   "clause-min-length": "CLAUSE_MIN_LENGTH"},
        "base": "BASE_REF",
        "fail": "FAIL",
        "extra": {"NLB_SCOPE": "committed"},
    },
    "check-title-references": {
        "script": "check-title-references/check-title-references.py",
        "prefix": "CTR_",
        "inputs": {"globs": "GLOBS", "paths-ignore": "PATHS_IGNORE"},
        "base": "BASE_REF",
        "fail": "FAIL",
    },
    "check-typos": {
        "script": "check-typos/check-typos.py",
        "prefix": "TYPOS_",
        "inputs": {"globs": "GLOBS", "paths-ignore": "PATHS_IGNORE", "config": "CONFIG"},
        "base": "BASE_REF",
        "fail": "FAIL",
    },
    "check-self-credits": {
        "script": "check-self-credits/check-self-credits.py",
        "prefix": "RC_",
        "inputs": {"globs": "GLOBS", "paths-ignore": "PATHS_IGNORE", "config": "CONFIG"},
        "base": "BASE_REF",
        "fail": "FAIL",
        # Unlike the other checks, gha's workflow only warns unless the caller sets `fail: true`.
        "fail_default": "false",
    },
    "check-result-definition-links": {
        "script": "check-result-definition-links/check-result-definition-links.py",
        "prefix": "CRDL_",
        "inputs": {"globs": "GLOBS", "paths-ignore": "PATHS_IGNORE"},
        "base": "BASE_REF",
        "fail": "FAIL",
        "fail_default": "false",  # warn-only in gha, as check-self-credits is
    },
}
CHECK_PREFIXES = tuple(spec["prefix"] for spec in CHECKS.values())

# gha's annotation gate fails a run on any warning or error annotation, so in a repo
# that calls it a check's `fail: false` still turns CI red (lds#2793, 2026-11-18:
# check-title-references is warn-only there, and the gate failed the PR on its warnings).
ANNOTATION_GATE = re.compile(
    r"^\s*uses:\s*Morrison-Lab/gha/\.github/workflows/annotation-gate[\w-]*\.yml@",
    re.IGNORECASE | re.MULTILINE,
)

# One arm of the `case` in gha's check-term-links.yml that gives each course repository
# the sites before it: `morrison-lab/sds | morrison-lab/ids) TERMS_FROM="..." ;;`.
SITES_ARM = re.compile(
    r"""^\s*(?P<repos>[\w.-]+/[\w.-]+(?:\s*\|\s*[\w.-]+/[\w.-]+)*)\)\s*(?P<list>[A-Z]+_FROM)="(?P<sites>[^"]*)\"""",
    re.MULTILINE,
)
# Each workflow input that names sites, with the variable the check reads their directories from.
SITE_INPUTS = {"terms-from": "TERM_LINKS_TERMS_DIRS", "phrases-from": "TERM_LINKS_PHRASES_DIRS"}
TERMS_CACHE = os.path.join(CACHE_ROOT, "terms-from")
REMOTE_SLUG = re.compile(r"github\.com[:/]+([^/\s]+/[^/\s]+?)(?:\.git)?/?$")

USES = re.compile(
    r"^\s*uses:\s*Morrison-Lab/gha/\.github/workflows/(?P<name>[\w-]+)\.yml@(?P<ref>[\w.\-/]+)",
    re.IGNORECASE,
)
KEY_VALUE = re.compile(r"^(?P<indent>\s*)(?P<key>[\w-]+):\s*(?P<value>.*?)\s*$")
RUN_CHECK = re.compile(r"^\s*(?:\./)?\.gha/run-check/run-check\.sh\s+(?P<rest>\S.*)$")
GHA_REPOSITORY = re.compile(r"^(?P<indent>\s*)repository:\s*['\"]?Morrison-Lab/gha['\"]?\s*(?:#.*)?$", re.IGNORECASE)
EXPR = re.compile(r"'\$\{\{.*?\}\}'")
BASE_PLACEHOLDER = "@@PUSH_CHECK_BASE@@"


_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from sibling import load_sibling
    from shellcmd import _comment_free
    from content_checks_bundle import NAME as BUNDLE, run_bundle
    from changed_r_lint import NAME as R_LINT, run_lint
except ImportError as _exc:
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/sibling.py "
          f"({_exc}); running without its sibling hooks", file=sys.stderr)
    load_sibling = _comment_free = run_bundle = run_lint = None  # evaluate() stops early without the sibling
    BUNDLE, R_LINT = "content-checks", "lint-changed-lines"


def _load_sibling():
    """`no-push-without-self-review.py`, whose `iter_pushes` decides what a
    push is, or None (scripts/lib/sibling.py)."""
    if load_sibling is None:
        return None
    return load_sibling(__file__, "no-push-without-self-review.py", "no_push_without_self_review")


_SIBLING = _load_sibling()
if _SIBLING is None:
    print(f"{os.path.basename(__file__)}: cannot load "
          "no-push-without-self-review.py; not gating", file=sys.stderr)


def _git(args, cwd=None, timeout=10):
    try:
        res = subprocess.run(["git"] + args, capture_output=True, encoding="utf-8", errors="replace",
                             cwd=cwd, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout.strip() if res.returncode == 0 else None


def parse_workflow(text: str) -> list[dict]:
    """Return [{name, ref, inputs}] for each gha check call in a workflow file.

    A minimal line parser, not YAML: it reads `uses:` and the literal scalar
    `with:` entries beneath it, and skips any value containing an expression
    (`${{ ... }}`), whose value only CI can know.
    """
    calls = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = USES.match(line)
        if not m or m.group("name") not in (*CHECKS, BUNDLE, R_LINT):
            continue
        uses_indent = len(line) - len(line.lstrip())
        inputs: dict[str, str] = {}
        dropped: set[str] = set()
        # The job mapping is every contiguous line indented at least as far as `uses:`,
        # on either side of it, since YAML puts `with:` before or after `uses:`.
        start = i
        while start > 0 and (not lines[start - 1].strip()
                             or len(lines[start - 1]) - len(lines[start - 1].lstrip()) >= uses_indent):
            start -= 1
        in_with = False
        with_indent = -1
        for nxt in lines[start:]:
            if not nxt.strip() or nxt.lstrip().startswith("#"):
                continue
            indent = len(nxt) - len(nxt.lstrip())
            if indent < uses_indent:
                break
            kv = KEY_VALUE.match(nxt)
            if not kv:
                continue
            if in_with and indent <= with_indent:
                in_with = False
            if not in_with:
                if indent == uses_indent and kv.group("key") == "with":
                    in_with, with_indent = True, indent
                continue
            value = kv.group("value")
            if "${{" in value or not value or value[0] in "|>":
                dropped.add(kv.group("key"))
                continue
            quoted = re.match(r"""^(['"])(.*?)\1(?:\s+#.*)?$""", value)
            if quoted:
                value = quoted.group(2)
            else:
                value = re.sub(r"(?:^|\s+)#.*$", "", value).strip()
            if not value:
                continue
            inputs[kv.group("key")] = value
        calls.append({"name": m.group("name"), "ref": m.group("ref"), "inputs": inputs, "dropped": dropped})
    return calls


def find_calls(git_root: str) -> list[dict]:
    wf_dir = os.path.join(git_root, ".github", "workflows")
    if not os.path.isdir(wf_dir):
        return []
    calls: list[dict] = []
    bundled: list[dict] = []
    gated = False
    for name in sorted(os.listdir(wf_dir)):
        if not name.endswith((".yml", ".yaml")):
            continue
        try:
            with open(os.path.join(wf_dir, name), encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            continue
        calls.extend(parse_workflow(text))
        bundled.extend(parse_run_check_lines(text))
        gated = gated or bool(ANNOTATION_GATE.search(text))
    # A check that has its own caller workflow runs from that caller's inputs, once.
    named = {c["name"] for c in calls}
    for call in bundled:  # CI runs every bundled line, so only an exact repeat is dropped (#5955)
        if call["name"] not in named and call not in calls:
            calls.append(call)
    for call in calls:
        call["gated"] = gated
        if call["name"] == BUNDLE:
            call["elsewhere"] = {c["name"] for c in calls} - {BUNDLE}
    return calls


def gha_checkout_ref(text: str) -> str | None:
    """The `ref:` of the step that checks Morrison-Lab/gha out at `path: .gha`, or None,
    read from the sibling keys of each `repository: Morrison-Lab/gha` line, in any order."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = GHA_REPOSITORY.match(line)
        if not m:
            continue
        indent = len(m.group("indent"))
        siblings: dict[str, str] = {}
        for step in (-1, 1):
            j = i + step
            while 0 <= j < len(lines):
                cur = lines[j]
                if cur.strip() and not cur.lstrip().startswith("#"):
                    if len(cur) - len(cur.lstrip()) != indent:
                        break
                    kv = KEY_VALUE.match(cur)
                    if kv:
                        value = re.sub(r"(?:^|\s+)#.*$", "", kv.group("value")).strip()
                        siblings[kv.group("key")] = value.strip("'\"")
                j += step
        if siblings.get("path", "").rstrip("/") in (".gha", "./.gha") and siblings.get("ref"):
            return siblings["ref"]
    return None


def clip(text: str, limit: int = 200) -> str:
    """Text from the pushed repo, cut to one short line before it enters a note."""
    text = " ".join(text.replace("`", "'").split())
    return text if len(text) <= limit else text[:limit] + "..."


def unread_line(rest: str, ref: str, why: str) -> dict:
    """The call for a line that cannot be parsed: it runs nothing, and a note says why."""
    return {"name": clip(rest.split()[0], 60), "ref": ref, "kind": "bundled", "inputs": {},
            "assigns": {}, "command": [], "unhandled": [why]}


def parse_run_check_lines(text: str) -> list[dict]:
    """Return [{name, ref, kind: "bundled", assigns, command, unhandled}] for each
    `.gha/run-check/run-check.sh <name> VAR=value ... -- <command>` line (lds#1839).
    Only diff-scoped lines (with a `*_BASE_REF=`) are kept: a whole-tree check can
    read files a local render left behind, which CI never sees."""
    ref = gha_checkout_ref(text)
    if not ref:
        return []
    calls = []
    for line in text.splitlines():
        m = RUN_CHECK.match(line)
        if not m:
            continue
        unhandled: list[str] = []

        def placeholder(expr: re.Match) -> str:
            body = expr.group(0)
            # lds#3490 shortened the base ref to github.event.pull_request && 'HEAD^1' to fit
            # GitHub's 21,000-character expression cap; both forms stand for the base.
            if "'pull_request'" in body or "github.event.pull_request && 'HEAD^1'" in body:
                return BASE_PLACEHOLDER
            if "'workflow_dispatch'" in body:
                return "false"  # a local run stands in for a pull request, never a manual run
            unhandled.append(body)
            return "''"

        # lds#3559 writes '@BASE_REF@' and '@WHOLE_TREE@', which the workflow's plan step fills in;
        # a local run stands in for a pull request. The ${{ }} form above stays for older workflows.
        rest = m.group("rest")
        rest = rest.replace("@BASE_REF@", BASE_PLACEHOLDER)
        rest = rest.replace("@WHOLE_TREE@", "false")
        diff_scoped = "_BASE_REF=" in rest
        try:
            # shlex's own comments=True would also cut at a mid-word '#', which bash keeps (#5955).
            argv = shlex.split(_comment_free(EXPR.sub(placeholder, rest)))
        except ValueError as exc:  # an unclosed quote: note a diff-scoped line (#5955)
            if diff_scoped:
                calls.append(unread_line(rest, ref, f"shell words do not split: {exc}"))
            continue
        if not argv or "--" not in argv:
            if argv and diff_scoped:
                calls.append(unread_line(rest, ref, "it has no '--' before its command"))
            continue
        name, split = argv[0], argv.index("--")
        assigns = {}
        for token in argv[1:split]:
            key, sep, value = token.partition("=")
            if sep and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
                assigns[key] = value
            else:  # run-check.sh exits 64 on most of these, so CI fails where a dropped token passed
                unhandled.append(f"{token} is not VAR=value")
        if not any(k.endswith("_BASE_REF") for k in assigns):
            continue
        command = argv[split + 1:]
        # The pushed repo writes this line: run only .gha/<name>/<name>.py from a named
        # gha ref, with no arguments, one prefix and only the VALUE_SAFE_KEYS under it.
        if not SAFE_REF.fullmatch(ref or "") or COMMIT_PIN.fullmatch(ref or ""):
            unhandled.append(f"gha ref {ref} is not a named tag or branch")
        prefixes = check_prefixes(assigns)
        if len(prefixes) != 1:
            unhandled.append(f"{len(prefixes)} *_BASE_REF keys, not exactly one")
        unhandled.extend(f"{p}BASE_REF does not name a check's variables" for p in prefixes
                         if not re.fullmatch(r"[A-Z][A-Z0-9]*_(?:[A-Z0-9]+_)*", p)
                         or p.startswith(RESERVED_PREFIXES))
        unhandled.extend(f"{k} is not the line's prefix with a value-safe suffix"
                         for k in assigns if not any(k == p + s for p in prefixes for s in VALUE_SAFE_KEYS))
        unhandled.extend(f"{k}={v}" for k, v in assigns.items() if unsafe_value(k, v))
        # Run only what the wrapper is for: python on this check's own script.
        if not gha_script_command(command, name):
            unhandled.append(f"command is not python on .gha/{name}/{name}.py: "
                             + (" ".join(command) or "(empty)"))
        calls.append({"name": clip(name, 60), "ref": ref, "kind": "bundled", "inputs": {},
                      "assigns": assigns, "command": command, "unhandled": unhandled})
    return calls


SAFE_PYTHON_FLAGS = ("-u", "-I", "-B")
# The pushed line chooses the check, so a key such as TYPOS_BIN_DIR would choose code to run:
# only these suffixes, which select files to read or how to report, may follow the prefix.
VALUE_SAFE_KEYS = ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL", "CLAUSE_BREAKS",
                   "CLAUSE_MIN_LENGTH", "LIBRARY", "MACROS_FILE", "CONFIG")
COMMIT_PIN = re.compile(r"[0-9a-fA-F]{40}")
# A ref that names a cache directory inside CACHE_ROOT/gha: no "..", no leading "." or "-".
SAFE_REF = re.compile(r"(?!.*\.\.)[A-Za-z0-9][\w.\-/]*")
# Prefixes whose variables change how a loader, interpreter or git behaves.
# A check's own prefix is never one of these.
RESERVED_PREFIXES = ("LD_", "DYLD_", "GIT_", "GITHUB_", "RUNNER_", "ACTIONS_", "PYTHON", "BASH",
                     "XDG_", "SSH_", "GCONV_", "MALLOC_", "PERL", "RUBY", "NODE_", "JAVA_", "TCL_", "TK_")
# A piece of a path or glob value: relative, with no "..", and no leading "-", "." or "~".
SAFE_PIECE = re.compile(r"(?!.*\.\.)[\w*?][\w.*?/\-]*")
# The one hidden directory a _CONFIG value may sit in, as in `.github/own-works.yml`.
CONFIG_DIR = ".github/"


def unsafe_value(key: str, value: str) -> bool:
    """False only for a value that fits its key's suffix, matched as the checks read it: the
    pull-request base, WHOLE_TREE "false", a bare word for a switch, or in-repo path pieces."""
    if key.endswith("_BASE_REF"):
        return value != BASE_PLACEHOLDER
    if key.endswith("_WHOLE_TREE"):
        return value != "false"
    if key.endswith(("_FAIL", "_CLAUSE_BREAKS", "_CLAUSE_MIN_LENGTH")):
        return not re.fullmatch(r"\w*", value)
    if key.endswith("_CONFIG"):
        return not SAFE_PIECE.fullmatch(value.removeprefix(CONFIG_DIR))
    pieces = re.split(r"[\s,]+", value.strip()) if value.strip() else []  # split as the checks do
    return key.endswith("_MACROS_FILE") and len(pieces) != 1 or not all(map(SAFE_PIECE.fullmatch, pieces))


def check_prefixes(assigns: dict) -> tuple:
    """The prefixes of a line's *_BASE_REF keys; run_bundled ties the one to the named check."""
    return tuple(k[:-len("BASE_REF")] for k in assigns if k.endswith("_BASE_REF"))


def gha_script_command(command: list, name: str) -> bool:
    """True only for `python3 [-u|-I|-B ...] .gha/<name>/<name>.py`, with `<name>` the line's
    own `check-<words>` name: no other script, `-c`, `-m`, or argument such as `--output-json`."""
    if not re.fullmatch(r"check-[a-z0-9]+(?:-[a-z0-9]+)*", name):
        return False
    if not command or command[0] not in ("python3", "python"):
        return False
    rest = command[1:]
    while rest and rest[0] in SAFE_PYTHON_FLAGS:
        rest = rest[1:]
    return rest == [f".gha/{name}/{name}.py"]


def remote_moved(dest: str, ref: str) -> bool | None:
    """True when origin's `ref` is a different commit from the cached HEAD, False when
    it is the same, None when the remote cannot be read (the caller then falls back
    to the daily stamp). A peeled `^{}` line, present for an annotated tag, wins."""
    try:
        listed = subprocess.run(["git", "-C", dest, "ls-remote", "origin", f"refs/tags/{ref}", f"refs/heads/{ref}"],
                                capture_output=True, text=True, timeout=15)
        head = subprocess.run(["git", "-C", dest, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if listed.returncode != 0 or head.returncode != 0 or not listed.stdout.strip():
        return None
    shas = {}
    for line in listed.stdout.splitlines():
        sha, _, name = line.partition(chr(9))
        shas[name] = sha
    tag = f"refs/tags/{ref}"
    remote = shas.get(tag + "^{}") or shas.get(tag) or shas.get(f"refs/heads/{ref}")
    return remote is not None and remote != head.stdout.strip()


def ensure_gha(ref: str) -> str | None:
    """Return a gha checkout at `ref`, cloning or refreshing a cache; None on failure."""
    override = os.environ.get("GHA_CHECKS_DIR")
    if override:
        return override if os.path.isdir(override) else None
    # GitHub serves a fork's commits through the parent repository, so a commit pin
    # could name a fork's scripts, and this hook would run them (ai-config#5933).
    if not SAFE_REF.fullmatch(ref) or COMMIT_PIN.fullmatch(ref):
        return None
    dest = os.path.join(CACHE_ROOT, "gha", re.sub(r"[^\w.\-]", "_", ref))
    stamp = os.path.join(dest, ".git", "refreshed")
    try:
        if os.path.isdir(os.path.join(dest, ".git")):
            last = os.path.getmtime(stamp) if os.path.exists(stamp) else 0
            # A tag such as v3 moves when gha slides it, so the remote's sha is read on
            # every push; the daily stamp is only the fallback when the remote is unreachable.
            moved = remote_moved(dest, ref)
            if moved is None:
                moved = time.time() - last > REFRESH_SECONDS
            if moved:
                # Stamp first, so an offline machine retries once a day, not on every push.
                with open(stamp, "w", encoding="utf-8") as fh:
                    fh.write(str(time.time()))
                fetched = subprocess.run(["git", "-C", dest, "fetch", "--depth", "1", "origin", ref],
                                         capture_output=True, timeout=30)
                if fetched.returncode == 0:
                    subprocess.run(["git", "-C", dest, "reset", "--hard", "FETCH_HEAD"],
                                   capture_output=True, timeout=30)
            return dest
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        clone = ["git", "clone", "-q", "--depth", "1", "--branch", ref, GHA_URL, dest]
        try:
            if subprocess.run(clone, capture_output=True, timeout=CLONE_TIMEOUT).returncode != 0:
                raise OSError("git clone failed")
        except (OSError, subprocess.SubprocessError):
            # Never leave a half-built checkout behind: the next run would treat it as a cache.
            shutil.rmtree(dest, ignore_errors=True)
            return None
        return dest
    except (OSError, subprocess.SubprocessError):
        # A failed refresh keeps the stale cache usable.
        return dest if os.path.isdir(os.path.join(dest, ".git")) else None


def repo_slug(git_root: str) -> str:
    """Lower-cased `owner/repo` of origin, or "" when it is not a GitHub remote."""
    url = _git(["remote", "get-url", "origin"], cwd=git_root) or ""
    m = REMOTE_SLUG.search(url)
    return m.group(1).lower() if m else ""


def site_defaults(gha_dir: str, name: str = "terms-from") -> dict[str, list[str]]:
    """Lower-cased `owner/repo` to the sites gha's workflow gives the input `name` for it; {} if unreadable."""
    if not gha_dir:  # never the calling repository's own file
        return {}
    path = os.path.join(gha_dir, ".github", "workflows", "check-term-links.yml")
    try:
        with open(path, encoding="utf-8") as fh:
            arms = [arm for arm in SITES_ARM.finditer(fh.read())
                    if arm["list"] == name.upper().replace("-", "_")]
            return {repo.strip().lower(): arm["sites"].split() for arm in arms for repo in arm["repos"].split("|")}
    except (OSError, UnicodeDecodeError):
        return {}


def sites_from(git_root: str, call: dict, gha_dir: str) -> dict[str, list[str]]:
    """The sites CI would clone for this call, by the variable they go in: the caller's literal
    input, else gha's course-sequence default for the repository. `terms-from: none` turns
    both defaults off, and a `phrases-from` the caller writes beside it still counts, as in gha."""
    found = {}
    for name, variable in SITE_INPUTS.items():
        explicit = call["inputs"].get(name, "").strip()
        if explicit:
            found[variable] = [] if explicit == "none" else explicit.split()
        elif call["inputs"].get("terms-from", "").strip() == "none":
            found[variable] = []
        else:
            found[variable] = site_defaults(gha_dir, name).get(repo_slug(git_root), [])
    return found


def all_sites(git_root: str, call: dict, gha_dir: str) -> set[str]:
    """Every site CI would clone for this call."""
    return {site for sites in sites_from(git_root, call, gha_dir).values() for site in sites}


def ensure_terms_repo(slug: str) -> str | None:
    """A shallow checkout of a prerequisite site, refreshed daily; None on failure."""
    override = os.environ.get("PUSH_CHECK_TERMS_ROOT")  # a directory holding one checkout per repo name
    if override:
        local = os.path.join(override, slug.split("/")[-1])
        return local if os.path.isdir(local) else None
    dest = os.path.join(TERMS_CACHE, slug.replace("/", "__"))
    stamp = os.path.join(dest, ".git", "refreshed")
    try:
        if os.path.isdir(os.path.join(dest, ".git")):
            last = os.path.getmtime(stamp) if os.path.exists(stamp) else 0
            if time.time() - last > REFRESH_SECONDS:
                # Stamp first, so an offline machine retries once a day, not on every push.
                with open(stamp, "w", encoding="utf-8") as fh:
                    fh.write(str(time.time()))
                fetched = subprocess.run(["git", "-C", dest, "fetch", "--depth", "1", "origin", "HEAD"],
                                         capture_output=True, timeout=30)
                if fetched.returncode == 0:
                    subprocess.run(["git", "-C", dest, "reset", "--hard", "FETCH_HEAD"],
                                   capture_output=True, timeout=30)
            return dest
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        cloned = subprocess.run(["git", "clone", "-q", "--depth", "1", f"https://github.com/{slug}.git", dest],
                                capture_output=True, timeout=CLONE_TIMEOUT,
                                env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        if cloned.returncode != 0:
            shutil.rmtree(dest, ignore_errors=True)
            return None
        return dest
    except (OSError, subprocess.SubprocessError):
        if os.path.isdir(os.path.join(dest, ".git")):
            return dest
        shutil.rmtree(dest, ignore_errors=True)
        return None


def resolve_base(git_root: str) -> str | None:
    base = os.environ.get("PUSH_CHECK_BASE_REF", "").strip()
    if base:  # An explicit base that does not resolve is a missing base, not a cue to guess.
        found = _git(["rev-parse", "--verify", "--quiet", base + "^{commit}"], cwd=git_root)
        return base if found else None
    for cand in ("origin/main", "origin/master"):
        if _git(["rev-parse", "--verify", "--quiet", cand + "^{commit}"], cwd=git_root):
            return cand
    return None


TYPOS_PIN = re.compile(r"^  (?P<key>version|checksums-sha256):.*?^    default: '(?P<value>[0-9a-f.]+)'",
                       re.DOTALL | re.MULTILINE)
TYPOS_INSTALL_TIMEOUT = 40


def typos_dir(gha_dir: str) -> str | None:
    """The directory of a `typos` program: the version gha pins, else the one on PATH, else None."""
    check = os.path.join(gha_dir, "check-typos")
    try:
        with open(os.path.join(check, "action.yml"), encoding="utf-8") as fh:
            pin = {m["key"]: m["value"] for m in TYPOS_PIN.finditer(fh.read())}
    except OSError:
        pin = {}
    # gha pins the checksum of the Linux x86_64 build only.
    pinned = len(pin) == 2 and (platform.system(), platform.machine()) == ("Linux", "x86_64")
    if pinned:
        cached = os.path.join(CACHE_ROOT, "typos", pin["version"])
        if not os.access(os.path.join(cached, "typos"), os.X_OK):
            env = {**os.environ, "TYPOS_VERSION": pin["version"], "TYPOS_BIN_DIR": cached,
                   "TYPOS_CHECKSUMS_SHA256": pin["checksums-sha256"]}
            try:
                subprocess.run(["bash", os.path.join(check, "install-typos.sh")], capture_output=True,
                               env=env, timeout=TYPOS_INSTALL_TIMEOUT)
            except (OSError, subprocess.TimeoutExpired):
                pass  # the program on PATH is the fallback, and its absence is reported
        if os.access(os.path.join(cached, "typos"), os.X_OK):
            return cached
    found = shutil.which("typos")
    # gha's script looks for a file named exactly `typos`, so `typos.exe` does not serve.
    return os.path.dirname(found) if found and os.path.basename(found) == "typos" else None


def add_typos(env: dict, gha_dir: str) -> str | None:
    """Point a check-typos run at its program; return why it cannot run, or None."""
    bin_dir = typos_dir(gha_dir)
    if bin_dir is None:
        return "no `typos` program; run `pip install typos`"
    env.update(TYPOS_BIN_DIR=bin_dir)
    env.setdefault("TYPOS_TARGET", ".")
    return None


def run_call(git_root: str, gha_dir: str, call: dict, base: str, site_dirs: dict[str, str]) -> list:
    """Run one call's checks; return a list of (name, status, output), one for each check."""
    if call["name"] == BUNDLE:
        return run_bundle(git_root, gha_dir, base, call["inputs"], call["elsewhere"])
    if call["name"] == R_LINT:
        return [run_lint(git_root, gha_dir, base, call["inputs"], call["dropped"], call["gated"], CACHE_ROOT)]
    return [run_check(git_root, gha_dir, call, base, site_dirs)]


def run_check(git_root: str, gha_dir: str, call: dict, base: str, site_dirs: dict[str, str] | None = None):
    """Run one check; return (name, status, output) with status ok|fail|error."""
    if call.get("kind") == "bundled":
        return run_bundled(git_root, gha_dir, call, base)
    spec = CHECKS[call["name"]]
    script = os.path.join(gha_dir, spec["script"])
    if not os.path.isfile(script):
        return call["name"], "error", f"{spec['script']} not found in gha checkout"
    # Start from a clean slate: a stray TERM_LINKS_*, NLB_* or other check variable in the caller's shell is not CI.
    env = {k: v for k, v in os.environ.items() if not k.startswith(CHECK_PREFIXES)}
    for k, v in call["inputs"].items():
        suffix = spec["inputs"].get(k)
        if suffix:
            env[spec["prefix"] + suffix] = v
    env[spec["prefix"] + spec["base"]] = base
    # Use the workflow's own default (blocking unless `fail_default` says otherwise). A check that
    # only warns is not predicted to fail, so honor that, unless the repo runs the annotation gate,
    # which fails CI on the check's warnings anyway.
    fail = "true" if call.get("gated") else call["inputs"].get("fail", spec.get("fail_default", "true"))
    env[spec["prefix"] + spec["fail"]] = fail
    env.update(spec.get("extra", {}))
    if call["name"] == "check-term-links":
        env.update({variable: dirs for variable, dirs in (site_dirs or {}).items() if dirs})
    if call["name"] == "check-typos":
        missing = add_typos(env, gha_dir)
        if missing:
            return call["name"], "error", missing
    try:
        proc = subprocess.run([sys.executable, script], capture_output=True, text=True,
                              cwd=git_root, env=env, timeout=CHECK_TIMEOUT)
    except subprocess.TimeoutExpired:
        return call["name"], "error", f"timed out after {CHECK_TIMEOUT}s"
    except OSError as exc:
        return call["name"], "error", str(exc)
    out = (proc.stdout + proc.stderr).strip()
    return call["name"], ("ok" if proc.returncode == 0 else "fail"), out


def sets_variable(action_yml: str, key: str) -> bool:
    """True when the check's action.yml sets `key` in a step's `env:`."""
    try:
        with open(action_yml, encoding="utf-8") as fh:
            return bool(re.search(rf"^\s+{re.escape(key)}:", fh.read(), re.MULTILINE))
    except OSError:
        return False


def run_bundled(git_root: str, gha_dir: str, call: dict, base: str):
    """Run one `run-check.sh` line's command with its assignments, as the wrapper does,
    against the cached gha checkout in place of `.gha/`."""
    if call["unhandled"]:
        return call["name"], "error", "line not runnable locally: " + clip(call["unhandled"][0])
    name, (prefix,) = call["name"], check_prefixes(call["assigns"])
    assigns = {k: v.replace(BASE_PLACEHOLDER, base) for k, v in call["assigns"].items()}
    if call.get("gated"):
        # The annotation gate fails CI on a warn-only check's warnings, even with FAIL left unset.
        assigns[prefix + "FAIL"] = "true"
    script = os.path.join(gha_dir, name, name + ".py")
    if not os.path.isfile(script):
        return name, "error", f"{name}/{name}.py not found in gha checkout"
    # The check's action.yml sets its real variables, so another prefix is another program's (#5955).
    if not sets_variable(os.path.join(gha_dir, name, "action.yml"), prefix + "BASE_REF"):
        return name, "error", f"{clip(prefix)}BASE_REF is not a variable {name}/action.yml sets"
    # Inherited variables with the check's own prefix are dropped; nothing else is touched.
    env = {k: v for k, v in os.environ.items() if not k.startswith(prefix)}
    env.update(assigns)
    if name == "check-typos":
        missing = add_typos(env, gha_dir)
        if missing:
            return name, "error", missing
    command = [sys.executable] + [os.path.join(gha_dir, a[len(".gha/"):]) if a.startswith(".gha/") else a
                                  for a in call["command"][1:]]
    try:
        proc = subprocess.run(command, capture_output=True, text=True,
                              cwd=git_root, env=env, timeout=CHECK_TIMEOUT)
    except subprocess.TimeoutExpired:
        return name, "error", f"timed out after {CHECK_TIMEOUT}s"
    except OSError as exc:
        return name, "error", str(exc)
    out = (proc.stdout + proc.stderr).strip()
    return name, ("ok" if proc.returncode == 0 else "fail"), out


# The count gha's check-typos adds after its findings.
FINDING_COUNT = re.compile(r"^::(?:error|warning)::[\w-]+: \d+ typo\(s\) found")
FINDING_AT = re.compile(r"^::(?:error|warning) (?:[^:]*?,)?file=([^,:]+),(?:[^:]*?,)?line=(\d+)")


def only_uncommitted(git_root: str, output: str) -> bool:
    """True when every finding sits on a line of text that HEAD's copy of the file does not hold.

    Most of gha's scripts read the working tree, so they also report an edit this push does not
    carry, which CI never sees. A finding with no file and line, or in a file with no uncommitted
    edit, counts as committed. A renamed file is compared with the text under its old name.
    One case is let through for CI to catch: a committed violation that an uncommitted edit
    hides, by changing or moving its line or by giving the check an earlier finding."""
    reported = [ln for ln in output.splitlines()
                if ln.startswith(("::error", "::warning")) and not FINDING_COUNT.match(ln)]
    places = [FINDING_AT.match(ln) for ln in reported]
    if not places or not all(places):
        return False
    status = _git(["-c", "core.quotepath=false", "diff", "--name-status", "-M", "HEAD"], cwd=git_root) or ""
    rows = [row.split("\t") for row in status.splitlines()]
    committed_as = {row[-1]: None if row[0] == "A" else row[1] for row in rows}
    try:
        for place in places:
            path, number = unquote(place[1]), int(place[2])
            if path not in committed_as:
                return False
            if committed_as[path] is None:
                continue
            committed = _git(["show", f"HEAD:{committed_as[path]}"], cwd=git_root)
            if committed is None:
                return False
            with open(os.path.join(git_root, path), encoding="utf-8") as handle:
                line = handle.read().split("\n")[number - 1].strip()
            if line in {ln.strip() for ln in committed.split("\n")}:
                return False
    except (OSError, ValueError, IndexError):
        return False
    return True


STALE_FINDING = re.compile(r"(?:::(?:error|warning)\b[^\n]*::| +[^\n]+:\d+: )\[stale-allow\]")


def without_stale_allow(output: str) -> str:
    """`output` without the findings that call an opt-out marker stale.

    gha's script prints each finding twice: a `  path:line: [rule] text` line and an
    annotation."""
    return "\n".join(ln for ln in output.split("\n") if not STALE_FINDING.match(ln))


# What a run whose only findings were stale markers may still print: blank lines,
# workflow commands that report nothing, and the check's own count of its findings.
ROUTINE = re.compile(r"\s*$|::(?:notice|group|endgroup|debug)\b"
                     r"|check-term-links: \d+ finding\(s\); \d+ known term\(s\)\.$")


def findings(output: str, limit: int = 25) -> str:
    lines = [ln for ln in output.splitlines() if ln.startswith("::error") or ln.startswith("::warning")]
    lines = lines or output.splitlines()[-limit:]
    shown = [f"  {ln}" for ln in lines[:limit]]
    if len(lines) > limit:
        shown.append(f"  ... and {len(lines) - limit} more")
    return "\n".join(shown)


def bypass_reason(env_assignments, command: str) -> str | None:
    value = None
    for assignment in env_assignments or []:
        key, sep, val = assignment.partition("=")
        if sep and key == BYPASS_VAR:
            value = val
    if value is None:
        value = os.environ.get(BYPASS_VAR)
    if value is None:
        return None
    value = value.strip("'\" \t")
    return value if value and value.lower() not in {"1", "0", "true", "false", "yes", "no", "y", "n", "on", "off"} else ""


def log_bypass(git_root: str, reason: str) -> None:
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "repo": git_root,
        "branch": _git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=git_root),
        "head": _git(["rev-parse", "HEAD"], cwd=git_root),
        "reason": reason,
    }
    try:
        os.makedirs(os.path.dirname(BYPASS_LOG), exist_ok=True)
        with open(BYPASS_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
    except OSError:
        pass


def push_args(argv) -> list[str]:
    """Return the arguments after the `push` subcommand, skipping git's own options.

    `-C dir` and `-c k=v` take a value, so a directory literally named `push` is
    not mistaken for the subcommand.
    """
    args = list(argv or [])
    i = 1 if args[:1] == ["git"] else 0
    while i < len(args) and args[i] != "push":
        i += 2 if args[i] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else 1
    return args[i + 1:]


def refspecs(argv) -> list[str]:
    """Return the refspec words of a push: the arguments after the remote."""
    args = push_args(argv)
    words = []
    skip = False
    for a in args:
        if skip:
            skip = False
        elif a in ("--repo", "-o", "--push-option", "--receive-pack", "--exec"):
            skip = True
        elif not a.startswith("-"):
            words.append(a)
    return words[1:]  # words[0] is the remote


def deletes_only(argv) -> bool:
    """True when the push deletes refs and ships nothing: `--delete`, or only `:ref` specs."""
    args = push_args(argv)
    if any(a in ("--delete", "-d") for a in args):
        return True
    specs = refspecs(argv)
    if not specs and "--tags" in args:  # tags only: nothing from HEAD's history is pushed
        return True
    return bool(specs) and all(s.lstrip("+").startswith(":") for s in specs)


def pushed_other_than_head(argv, git_root: str, head: str | None) -> str | None:
    """Return the first pushed refspec source that resolves to a commit other than HEAD."""
    for spec in refspecs(argv):
        src = spec.lstrip("+").split(":", 1)[0]
        if src in ("", "HEAD"):
            continue
        sha = _git(["rev-parse", "--verify", "--quiet", src + "^{commit}"], cwd=git_root)
        if sha and sha != head:
            return src
    return None


def links_leaving(git_root: str) -> list[str] | None:
    """The tracked symlinks that resolve outside the repository's files, or None when git
    cannot list them (ai-config#5948).

    The checks read whatever a path leads to and print lines from it, so a committed
    `m.qmd -> ~/.netrc` would show a private file. `.git` counts as outside: its config can
    hold a credential."""
    listed = _git(["ls-files", "-s", "-z"], cwd=git_root)
    if listed is None:
        return None
    root = os.path.realpath(git_root)
    leaving = []
    for entry in listed.split("\0"):
        meta, _, path = entry.partition("\t")
        if not meta.startswith("120000 "):
            continue
        target = os.path.relpath(os.path.realpath(os.path.join(root, path)), root)
        if target.split(os.sep)[0] in (os.pardir, ".git"):
            leaving.append(path)
    return leaving


def evaluate(command: str):
    """Return ("deny", reason) | ("note", message) | None."""
    if _SIBLING is None:
        return None
    try:
        pushes = list(_SIBLING.iter_pushes(command))
    except Exception:
        return None
    redirected = getattr(_SIBLING, "REDIRECTED", object())
    notes: list[str] = []
    for env_assign, argv, directory in pushes:
        if directory is redirected:
            continue
        if deletes_only(argv):
            continue
        git_root = _git(["rev-parse", "--show-toplevel"], cwd=directory or os.getcwd())
        if not git_root:
            continue
        calls = find_calls(git_root)
        if not calls:
            continue
        reason = bypass_reason(env_assign, command)
        if reason is not None:
            if not reason:
                return "deny", (
                    f"{BYPASS_VAR} needs a reason, not a flag: "
                    f"{BYPASS_VAR}='why the doc checks cannot run here' git push ..."
                )
            log_bypass(git_root, reason)
            notes.append(f"Doc checks bypassed for this push ({reason}); logged to {BYPASS_LOG}.")
            continue
        base = resolve_base(git_root)
        if not base:
            notes.append("Doc checks skipped: no origin/main to diff against (fetch it, then push).")
            continue
        head = _git(["rev-parse", "HEAD"], cwd=git_root)
        other = pushed_other_than_head(argv, git_root, head)
        if other:
            notes.append(f"Doc checks skipped: this push ships `{other}`, not HEAD, and the checks read HEAD.")
            continue
        if head and head == _git(["rev-parse", base + "^{commit}"], cwd=git_root):
            continue
        links = links_leaving(git_root)
        if links != []:
            why = (f"the tracked symlink `{links[0]}` points outside the repository's files" if links
                   else "git could not list the tracked symlinks")
            notes.append(f"Doc checks skipped: {why}, and a check would read what it points at. "
                         + unrun_summary(git_root, [c["name"] for c in calls]))
            continue
        by_ref: dict[str, str | None] = {}
        runnable = []
        for call in calls:
            if call.get("unhandled"):  # refused before any fetch; run_bundled says why
                runnable.append((call, ""))
                continue
            if call["ref"] not in by_ref:
                by_ref[call["ref"]] = ensure_gha(call["ref"])
            if by_ref[call["ref"]]:
                runnable.append((call, by_ref[call["ref"]]))
            else:
                why = ("a commit pin is not fetched, since it can name a fork's commit"
                       if COMMIT_PIN.fullmatch(call["ref"]) else "could not fetch it")
                notes.append(f"{call['name']} skipped, gha@{call['ref']}: {why}.")
        # Only calls with a gha checkout: a refused line has none, and already has its own note.
        term_calls = [(c, g) for c, g in runnable if g and c["name"] == "check-term-links"]
        wanted = sorted({r for c, g in term_calls for r in all_sites(git_root, c, g)})
        if any(not c["inputs"].get("terms-from", "").strip() and not site_defaults(g) for c, g in term_calls):
            notes.append("check-term-links: could not read which sites gha gives this repository for its terms, "
                         "so it may know fewer terms than CI.")
        with ThreadPoolExecutor(max_workers=max(1, len(runnable), len(wanted))) as pool:
            fetched = dict(zip(wanted, pool.map(ensure_terms_repo, wanted)))
            unfetched = {slug for slug in wanted if not fetched[slug]}
            for slug in sorted(unfetched):
                notes.append(f"check-term-links: could not fetch {slug} for its terms, "
                             "so it knows fewer terms than CI. Keep every opt-out marker: this run "
                             "cannot tell a stale one.")
            per_call = list(pool.map(
                lambda cg: run_call(
                    git_root, cg[1], cg[0], base,
                    {variable: " ".join(fetched[r] for r in sites if fetched.get(r))
                     for variable, sites in sites_from(git_root, *cg).items()}),
                runnable))
        results = [(call, *result) for (call, _), found in zip(runnable, per_call) for result in found]
        failed = []
        for call, n, status, out in results:
            if n == "check-term-links" and unfetched.intersection(all_sites(git_root, call, by_ref.get(call["ref"]) or "")):
                kept = without_stale_allow(out)
                if kept != out and all(ROUTINE.match(line) for line in kept.split("\n")):
                    continue  # nothing else was reported, and the note above says why
                out = kept
            if status == "fail" and only_uncommitted(git_root, out):
                notes.append(f"{n} reports only uncommitted text, which this push does not carry. Fix it before "
                             f"you commit it; CI still checks the committed text:\n{findings(out)}")
            elif status == "fail":
                failed.append((n, out))
            elif status == "body":
                notes.append(f"{n} will fail CI unless the pull request's description or a label clears it, "
                             f"as its message says:\n{findings(out)}\n")
            elif status == "warn" and call.get("gated"):
                notes.append(f"{n} warns, and this repo's annotation gate fails CI on a warning:\n"
                             f"{findings(out, 5)}\n")
        unrun = [n for _, n, status, _ in results if status == "error"]
        for _, n, status, out in results:
            if status == "error":
                notes.append(f"{n} could not run locally ({out}); CI will still run it.")
        if unrun:
            notes.append(unrun_summary(git_root, unrun))
        if failed:
            body = "\n\n".join(f"{n} failed against {base}:\n{findings(out)}" for n, out in failed)
            return "deny", (
                f"This push would fail CI. The repo's own doc checks fail locally:\n\n{body}\n\n"
                "Fix every finding, commit, and push once. To run them again by hand, use the "
                "inputs in the repo's `.github/workflows/check-*.yml` with gha's scripts "
                f"(cached under {os.path.join(CACHE_ROOT, 'gha')}). If a check cannot run here, "
                f"prefix the push with {BYPASS_VAR}='<reason>' (logged)."
            )
    return ("note", " ".join(notes)) if notes else None


LOCAL_RUNNER = "tools/run_local_checks.py"  # also typed in a command, so `/` on Windows too


def unrun_summary(git_root: str, unrun: list[str]) -> str:
    """Say that the checks this hook skipped are unchecked, not passed (lds#3307).

    The per-check notes end "CI will still run it", which read as a pass: on lds#3302 a
    clean push-hook run was taken for the repo's own pre-push runner, and CI then failed
    check-term-links, one of the 13 lines this hook refuses to run. The hook still fails
    open (a check it cannot run must not wedge a push), so the remedy is a summary that
    names the count and the repo's runner when it has one.
    """
    count = f"{len(unrun)} check{'s' if len(unrun) != 1 else ''}"
    head = (f"This hook did not run {count} ({', '.join(unrun)}), so a push it lets through "
            "is unchecked on them, not clean.")
    if os.path.isfile(os.path.join(git_root, LOCAL_RUNNER)):
        return head + f" Run `python3 {LOCAL_RUNNER}` before pushing: it runs them as CI does."
    return head + " Run them as the repo's CI workflow does before pushing."


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        print(f"no-push-with-failing-notes-checks: unreadable hook input ({exc})", file=sys.stderr)
        return 0
    if not isinstance(payload, dict) or payload.get("tool_name") not in SHELL_TOOLS:
        return 0
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    command = tool_input.get("command") or tool_input.get("CommandLine") or tool_input.get("cmd")
    if not isinstance(command, str) or "push" not in command:
        return 0
    try:
        verdict = evaluate(command)
    except Exception as exc:
        print(f"no-push-with-failing-notes-checks: evaluation failed ({exc})", file=sys.stderr)
        return 0
    if verdict is None:
        return 0
    kind, text = verdict
    hso = {"hookEventName": "PreToolUse"}
    if kind == "deny":
        hso["permissionDecision"] = "deny"
        hso["permissionDecisionReason"] = text
        print(json.dumps({"hookSpecificOutput": hso}))
    else:
        hso["additionalContext"] = text
        print(json.dumps({"hookSpecificOutput": hso, "systemMessage": text}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
