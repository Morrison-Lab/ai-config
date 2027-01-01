#!/usr/bin/env python3
"""PreToolUse deny: proposed wording that fails gha's prose checks.

On 2026-11-12 a session proposed "Let sigma be the [expit](...)" to Ezra, who had
to point out psw's rule to add the word "function" (ai-config#5585): "why didn't
you catch that yourself?" gha's checks know that rule, but they ran only on a pull
request's lines, after the wording had been read and approved.

So this runs the checks in `CHECKS` on wording that a project post or decision card
proposes, and denies when one of them has a finding. A warning counts, since the
notes repositories fail CI on one. Proposed wording is one of these:

  - each block quote in a card's `to_approve`, which holds the exact words that the
    person would approve;
  - a block quote, or one quoted passage that ends the line, after a line whose last
    sentence is "Proposed wording:" or "Proposed wording for <anything>:".

Deliberate limits:
  - Any other form is not seen: another lead-in, a code block, a quoted passage that
    holds quotation marks or starts its own line. The lead-in is one exact form, since
    looser ones also matched lines above old text ("I suggest rewording this sentence:").
  - Wording in a GitHub issue or pull request is not seen. Of the newest 3,200
    comments and issues of ai-config and gha on 2026-12-31, only 5 held a proposal.
  - Only checks that can judge a passage by itself run. `check-definite-antecedents`
    and `check-term-links` need the text around it.
  - A post with the comment `prose-checked: <reason>`, a reason of three words or more, passes.
  - Any trouble passes the call and prints the reason to stderr.

Writer rule: shared/writing/plain-prose.md.
"""
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
MESSAGE = os.path.join(ROOT, "hooks", "messages", "no-unchecked-proposed-wording.md")
CHECKS = ("check-avoided-words check-bare-yes-no check-hybrid-sentences check-joined-clauses "
          "check-serial-comma check-unexplained-choices check-unexplained-contrasts")
GHA_REF = "v3"
TIMEOUT = 30
LEAD = re.compile(r"(?:^|[.!?]\s)\W*proposed wording(?:\s+for\s(?:(?![.!?]\s).)*)?:\W*$", re.IGNORECASE)
INLINE = re.compile(r"(.*:)[*_]*\s+[\"\u201c]([^\"\u201c\u201d]+)[\"\u201d][.]?")
REASON = re.compile(r"<!--\s*prose-checked:(.*?)-->", re.DOTALL)
FINDING = re.compile(r"^::(?:error|warning)\b[^\n]*?::(?!Skipping\b)([^\n]+)", re.MULTILINE)
sys.path.insert(0, os.path.join(ROOT, "scripts", "lib"))


def quotes(text):
    """[(the last line with text before the quote, the quoted text)] of each block quote in TEXT."""
    found, before, block = [], "", []
    for line in [*text.splitlines(), ""]:
        if line.lstrip().startswith(">"):
            block.append(re.sub(r"^\s*> ?", "", line))
            continue
        if block:
            found.append((before, "\n".join(block)))
            before, block = "", []
        before = line.strip() or before
    return found


def introduces(line):
    """Whether LINE says that what follows it is proposed wording."""
    return LEAD.search(line) is not None


def proposals(given):
    """The wording that a call with the input GIVEN proposes."""
    found = []
    for field in ("text", "context", "see_more", "to_approve"):
        text = given.get(field)
        if not isinstance(text, str):
            continue
        found += [quote for before, quote in quotes(text) if field == "to_approve" or introduces(before)]
        inline = [INLINE.fullmatch(line.strip()) for line in text.splitlines() if not line.lstrip().startswith(">")]
        found += [match[2] for match in inline if match and introduces(match[1])]
    return found


def findings(wordings, gha_dir):
    """Each finding of CHECKS on WORDINGS, as "check: message", once."""
    from content_checks_bundle import run_bundle
    with tempfile.TemporaryDirectory() as folder:
        def git(*args):
            subprocess.run(["git", "-C", folder, "-c", "user.name=x", "-c", "user.email=x", "-c", "commit.gpgsign=false",
                            "-c", f"core.hooksPath={os.devnull}", *args], check=True, capture_output=True, timeout=10)
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "base")
        for number, wording in enumerate(wordings):
            with open(os.path.join(folder, f"wording-{number}.qmd"), "w", encoding="utf-8") as fh:
                fh.write(f"---\ntitle: Wording\n---\n\n{wording}\n")
        git("add", ".")
        git("commit", "-q", "-m", "wording")
        results = run_bundle(folder, gha_dir, "HEAD~1", {"only": CHECKS}, set(), timeout=TIMEOUT)
    for name, status, output in results:
        if status in ("error", "fail") and not FINDING.search(output):
            print(f"no-unchecked-proposed-wording: {name} did not run: {output[-500:]}", file=sys.stderr)
    return list(dict.fromkeys(f"- `{name}`: {message}" for name, _, output in results
                              for message in FINDING.findall(output)))


def main() -> int:
    try:
        given = json.load(sys.stdin)["tool_input"]
        reasons = [reason for text in given.values() if isinstance(text, str) for reason in REASON.findall(text)]
        if any(len(reason.split()) >= 3 and "<why" not in reason for reason in reasons):
            return 0
        wordings = proposals(given)
        if not wordings:
            return 0
        from git_config_env import drop_caller_checkout
        from sibling import load_sibling
        drop_caller_checkout(os.environ, tempfile.gettempdir())
        gha_dir = load_sibling(__file__, "no-push-with-failing-notes-checks.py", required=True).ensure_gha(GHA_REF)
        if not gha_dir:
            raise RuntimeError("gha's checks could not be fetched")
        rows = findings(wordings, gha_dir)
        if not rows:
            return 0
        with open(MESSAGE, encoding="utf-8") as fh:
            text = fh.read().strip().replace("{findings}", "\n".join(rows))
    except Exception as exc:
        print(f"no-unchecked-proposed-wording: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                      "permissionDecision": "deny",
                                      "permissionDecisionReason": text}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
