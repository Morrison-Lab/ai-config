#!/usr/bin/env python3
"""PreToolUse block: a project post names a CI job, check run or workflow run without linking it.

On 2026-12-15 (Machine Learning course project) a thread told Ezra a PR was
clean "except for one `validate` job that is just finishing". Two `validate`
jobs ran on that head, one per workflow run, so "one" did not say which, and
nothing linked it. Ezra: "cai: always say which one and link to it"
(ai-config#6781). shared/writing/link-forge-artifacts.md already says to link
every run and check; no hook enforced it for CI jobs.

Why a deny: the defect is lexically decidable (a job, check-run or
workflow-run noun in a paragraph with no Actions or checks URL), and the fix
is one resend, so a warning a session reads past is not enough
(ai-config#4741).

What counts, per paragraph or list item:
  - A NAMED mention ("one `validate` job", "the lint-markdown check", a code
    span followed by job, check or workflow) needs a github.com link to one
    run or job: `/actions/runs/N`, a check-run page `/runs/N`, or a PR checks
    page with `?check_run_id=N`. That is the "say which one" half.
  - A GENERAL mention ("check runs", "workflow run", "CI jobs", "all checks",
    "checks are ...", or a bare "job") may instead link the PR's or commit's
    checks page. A bare "job" after a word such as background, scheduled,
    cron or nice is not a CI job and passes.
  - Only github.com links count; a link to the PR itself does not.
  - A mention that names one of this repository's hooks ("the
    require-model-choice check", or its file name in backticks) or its
    `Model-fit:` line is about a hook, which has no run to link
    (ai-config#6913), so it is removed first.
  - A paragraph that names a cluster scheduler, one of its commands or a lab
    cluster (Slurm, `sbatch`, HTCondor, shiva) and holds no CI word is about a
    batch job, which has no run to link (ai-config#7782), so it passes.
  - Fenced code is removed first. Inline code is kept as a placeholder, so a
    backticked check name still counts.
  Known misses, left to the adversarial-reviewer audit: a job named with no
  noun ("validate is still running", "the lint step"), "CI is red", and a CI job
  that shares a paragraph with a cluster name and no CI word.
ALLOW_UNLINKED_CI_MENTION=1 overrides. Fails open on any parse trouble.
"""
import json
import os
import re
import sys
from pathlib import Path

REPLY_TOOL = re.compile(r"(^|__)(reply|post_message|update_message|edit_message)$")
FENCE = re.compile(
    r"^ {0,3}(```+|~~~+).*?(?:^ {0,3}\1[`~]*[ \t]*$|\Z)", re.M | re.S)
INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", re.S)
UNIT_BREAK = re.compile(r"\n[ \t]*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])")
CODE = "\x00CODE\x00"
# Words that make "the X job" or "a X check" not a CI job's name.
NOT_A_NAME = (r"(?:same|next|last|first|new|other|final|local|whole|one|each|every|this|that|"
              r"background|scheduled|cron|batch|side|good|nice|great|real|merge|fully)")
# A mention of one job by name: a code span, or a hyphenated or plain word after
# "one"/"the"/"a", followed by job, check or workflow ("one `validate` job",
# "the lint-markdown check"). It needs a link to that job itself.
# Before "check" only a hyphenated name counts ("the lint-markdown check"):
# "a quick check" and "a type check" are ordinary English.
NAMED = re.compile(
    rf"{CODE}\s+(?:jobs?|checks?|workflows?)\b|"
    rf"\b(?:one|the|a|an)\s+(?!{NOT_A_NAME}\b)[a-z][\w-]*\s+job\b|"
    r"\b(?:one|the|a|an)\s+[a-z]\w*-[\w-]+\s+check\b", re.I)
# A mention of CI in general: it may link the PR's checks page instead.
AGGREGATE = re.compile(
    r"\b(?:check|workflow)[- ]runs?\b|\bCI (?:jobs?|runs?|checks?)\b|"
    r"\b(?:all|\d+|two|three|four|five|remaining|required)\s+(?:CI\s+)?checks\b|"
    r"\bchecks\s+(?:are|were)\b", re.I)
# A bare "job" counts too, unless the word before it says it is not a CI job
# ("background job", "scheduled job", "nice job").
BARE_JOB = re.compile(rf"\b(\w+)\s+jobs?\b|^jobs?\b", re.I)
NOT_A_NAME_RE = re.compile(rf"{NOT_A_NAME}$", re.I)
GH = r"https?://(?:www\.)?github\.com/[\w.-]+/[\w.-]+"
# A page for one run or job: an Actions run or job, a check-run page, or a
# PR checks page pinned to one check run.
JOB_LINK = re.compile(
    rf"{GH}/(?:actions/runs/\d+|runs/\d+|pull/\d+/checks\?check_run_id=\d+)", re.I)
# A page listing all of a PR's or commit's checks: enough for a general mention.
CHECKS_PAGE = re.compile(rf"{GH}/(?:pull/\d+/checks|commit/[0-9a-f]+/checks)", re.I)

# Words that make a paragraph about a cluster batch job, unless it holds a CI word too.
CLUSTER = re.compile(
    r"\b(?:slurm|sbatch|srun|squeue|sacct|scancel|(?:ht)?condor|condor_\w+|shiva|mercury)\b", re.I)
CI_WORD = re.compile(r"\b(?:CI|workflows?|checks?|actions|github|gitlab|pull requests?|PRs?)\b", re.I)

URL = re.compile(r"https?://[^\s)>\]]+")

HOOK_DIR = Path(__file__).resolve().parent
# A code span or a hyphenated word followed by "check": the text a hook's name
# can sit in. is_hook() decides whether it does.
HOOK_CHECK = re.compile(r"(?<![\w`-])(`?)([a-z]\w*(?:-\w+)+)(?:\.py)?\1(?=\s+checks?\b)", re.I)

MESSAGE = (Path(__file__).resolve().parent / "messages"
           / "no-unlinked-ci-job-mention.md")


def is_hook(name: str) -> bool:
    """True for a hook's file stem, or the field a hook reads."""
    return name.lower() == "model-fit" or (HOOK_DIR / f"{name.lower()}.py").is_file()


def unlinked_mention(text: str):
    """The first CI job mention in a unit with no Actions or checks link, or None."""
    text = FENCE.sub(" ", text.replace("\r\n", "\n"))
    text = HOOK_CHECK.sub(lambda m: "hook" if is_hook(m.group(2)) else m.group(0), text)
    for unit in UNIT_BREAK.split(text):
        if CLUSTER.search(unit) and not CI_WORD.search(URL.sub("", unit)):
            continue
        masked = INLINE_CODE.sub(CODE, unit)
        named = NAMED.search(masked)
        if named and not JOB_LINK.search(unit):
            return named.group(0).replace(CODE, "`...`")
        if JOB_LINK.search(unit) or CHECKS_PAGE.search(unit):
            continue
        general = AGGREGATE.search(masked)
        if general:
            return general.group(0)
        for m in BARE_JOB.finditer(masked):
            before = m.group(1)
            if before is None or not NOT_A_NAME_RE.fullmatch(before):
                return m.group(0)
    return None


def main() -> int:
    if os.environ.get("ALLOW_UNLINKED_CI_MENTION") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict):
        return 0
    if not REPLY_TOOL.search(str(payload.get("tool_name") or "")):
        return 0
    tool_input = payload.get("tool_input")
    text = tool_input.get("text") if isinstance(tool_input, dict) else None
    if not isinstance(text, str):
        return 0
    try:
        phrase = unlinked_mention(text)
    except re.error:
        return 0
    if not phrase:
        return 0
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": MESSAGE.read_text(encoding="utf-8").format(phrase=phrase).strip(),
        }
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
