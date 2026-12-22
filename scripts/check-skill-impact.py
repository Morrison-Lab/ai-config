#!/usr/bin/env python3
"""Fail when a PR changes a rule or a check without updating a skill.

ai-config#6583.  Ezra, 2026-12-09: "should we find ways to encourage or
require agents to update relevant skills when they add or edit agent notes or
checks?"  The rule is in shared/workflow/write-know-how-into-skills.md
("When you add or edit a rule or a check"); this is its mechanical half,
decided from the diff alone.

A PR *changes a rule or a check* when it adds, modifies or renames into
(status A, M or R) one of:

- a rule: a `.md` under `shared/` or `memories/`, `AGENTS.md` or `CLAUDE.md`;
- a check: a `scripts/check-*.py` or `scripts/gha-check-*.py` script, or a
  hook `hooks/<name>.py` that is not a test (`test-*`) or a helper (`_*`).

Such a PR must also change a `skills/<name>/SKILL.md`, or say why none
applies in its body, on a line `skill-impact: none - <reason>`.  An empty
reason does not count.  The body arrives in the PR_BODY environment variable
or `--body-file`; with PR_BODY_TOKEN set, the current one is read from the API,
so a re-run after a body edit sees the edit.

The check cannot judge whether the skills changed are the ones that run the
governed task, or whether a `none` reason holds; the adversarial reviewer's
"Rule or check changed with no skill updated" section does.

Usage:
  check-skill-impact.py [--base REF] [--body-file FILE]
  check-skill-impact.py --self-test

Exit codes: 0 clean, 1 a rule or check changed with no skill, 2 the diff
could not be read.
"""
import argparse
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from pr_body import current_body  # noqa: E402

RULE = re.compile(r"^(?:(?:shared|memories)/.+\.md|AGENTS\.md|CLAUDE\.md)$")
CHECK = re.compile(
    r"^(?:scripts/(?:gha-)?check-[^/]+\.py|hooks/(?!test-|_)[^/]+\.py)$")
SKILL = re.compile(r"^skills/[^/]+/SKILL\.md$")
NONE_LINE = re.compile(r"^\s*skill-impact:\s*none\s*-\s*(\S.*)$", re.M | re.I)


def governed(changes):
    """Rule and check paths this diff adds, modifies or renames into."""
    return sorted(p for s, p in changes
                  if s[:1] in ("A", "M", "R") and (RULE.match(p) or CHECK.match(p)))


def evaluate(changes, body):
    """(exit code, message) for one diff and PR body."""
    paths = governed(changes)
    if not paths:
        return 0, "no rule or check changed"
    skills = sorted(p for s, p in changes if s[:1] != "D" and SKILL.match(p))
    if skills:
        return 0, "rule or check changed; skill(s) updated: %s" % ", ".join(skills)
    m = NONE_LINE.search(body or "")
    if m:
        return 0, "no skill applies: " + m.group(1).strip()
    shown = ", ".join(paths[:8]) + (" and %d more" % (len(paths) - 8) if len(paths) > 8 else "")
    return 1, ("changed rule or check file(s) %s without updating a "
               "skills/*/SKILL.md. Update the skill that runs the task the rule "
               "or check governs (shared/workflow/write-know-how-into-skills.md, "
               "\"When you add or edit a rule or a check\"), or put "
               "`skill-impact: none - <reason>` in the PR body." % shown)


def diff_changes(base):
    out = subprocess.run(
        ["git", "diff", "--name-status", "-M", "%s...HEAD" % base],
        capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "git diff failed")
    changes = []
    for line in out.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            changes.append((parts[0], parts[-1]))
    return changes


def self_test():
    bad = 0

    def check(name, got, want):
        nonlocal bad
        ok = got == want
        bad += not ok
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else " got %r" % (got,)))

    frag = ("M", "shared/workflow/foo.md")
    skill = ("M", "skills/ardi/SKILL.md")
    code = lambda ch, body="": evaluate(ch, body)[0]
    check("negative control: empty diff passes only as 'no rule or check changed'",
          evaluate([], ""), (0, "no rule or check changed"))
    check("unrelated change passes", code([("M", "README.md")]), 0)
    check("edited fragment alone fails", code([frag]), 1)
    check("edited fragment plus skill passes", code([frag, skill]), 0)
    check("added fragment alone fails", code([("A", "shared/writing/x.md")]), 1)
    check("AGENTS.md alone fails", code([("M", "AGENTS.md")]), 1)
    check("CLAUDE.md alone fails", code([("M", "CLAUDE.md")]), 1)
    check("memory note alone fails", code([("M", "memories/tools.md")]), 1)
    check("memory csv is not a rule file", code([("M", "memories/correction-layers.csv")]), 0)
    check("edited hook alone fails", code([("M", "hooks/no-foo.py")]), 1)
    check("hook test alone passes", code([("M", "hooks/test-no-foo.py")]), 0)
    check("hook helper alone passes", code([("A", "hooks/_lib.py")]), 0)
    check("check script alone fails", code([("A", "scripts/check-x.py")]), 1)
    check("gha-check script alone fails", code([("M", "scripts/gha-check-x.py")]), 1)
    check("other script passes", code([("M", "scripts/gen-hooks-plugin.py")]), 0)
    check("deleted fragment alone passes", code([("D", "shared/workflow/old.md")]), 0)
    check("rename into a fragment counts", code([("R090", "shared/workflow/new.md")]), 1)
    check("deleted skill is not an update", code([frag, ("D", "skills/old/SKILL.md")]), 1)
    check("skill reference file is not SKILL.md", code([frag, ("M", "skills/ardi/notes.md")]), 1)
    check("none line with reason passes",
          code([frag], "x\nskill-impact: none - typo fix only\n"), 0)
    check("none line without reason fails", code([frag], "skill-impact: none - "), 1)
    check("other skill-impact text fails", code([frag], "skill-impact: n/a"), 1)
    msg = evaluate([frag], "")[1]
    check("message names the file and the escape line",
          "shared/workflow/foo.md" in msg and "skill-impact: none" in msg, True)
    print("ok" if not bad else "%d failure(s)" % bad)
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--body-file")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    body = current_body(os.environ.get("PR_BODY", ""))
    if args.body_file:
        with open(args.body_file, encoding="utf-8") as f:
            body = f.read()
    try:
        changes = diff_changes(args.base)
    except (RuntimeError, OSError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    code, msg = evaluate(changes, body)
    print(("ok: " if code == 0 else "FAIL: ") + msg)
    return code


if __name__ == "__main__":
    sys.exit(main())
