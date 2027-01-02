#!/usr/bin/env python3
"""Tests for hooks/no-stale-pin-macro-excuse.py; optional arg: hook path."""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shell_fixtures import run_without  # noqa: E402

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-stale-pin-macro-excuse.py")
POST = "mcp__hearthbot__post_message"
BS = chr(92)
EXCUSE = f"I kept {BS}tp{{X}} {BS}vx raw because the repo's latex-macros pin predates {BS}ccprod."


def run(tool, tool_input, env=None):
    p = subprocess.run([sys.executable, HOOK], input=json.dumps({"tool_name": tool, "tool_input": tool_input}),
                       capture_output=True, text=True, timeout=20, env={**os.environ, **(env or {})})
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out.get("permissionDecision") == "deny"


CASES = [
    ("the excuse in a reply denies", POST, {"text": EXCUSE}, True, {}),
    ("plain wording denies", POST,
     {"text": "The pinned macros copy does not have the macro yet, so the expression stays as it is."}, True, {}),
    ("a PR body denies", "mcp__github__create_pull_request",
     {"title": "t", "body": "Left the raw form for now: the submodule is missing the macro."}, True, {}),
    ("a gh pr body denies", "Bash",
     {"command": f"gh pr create --title t --body {json.dumps(EXCUSE)}"}, True, {}),
    ("a commit message denies", "Bash",
     {"command": "git commit -m 'Keep raw transpose until the macros pin includes it; pin lacks the macro'"},
     True, {}),
    ("a bumped pin passes", POST,
     {"text": f"The pin lacked {BS}ccprod, so I bumped it and used the macro instead."}, False, {}),
    ("the rule itself passes", POST,
     {"text": "Never skip a macro because the pinned copy lacks it."}, False, {}),
    ("a pin note without a skip passes", POST,
     {"text": "The latex-macros pin predates macros#317."}, False, {}),
    ("a macro note without the pin passes", POST,
     {"text": "The macro is missing, so I opened a macros PR."}, False, {}),
    ("a refusal to bump denies", POST,
     {"text": f"I didn't bump the pin, so {BS}ccprod stays raw for now."}, True, {}),
    ("a deferred advance denies", POST,
     {"text": f"Kept {BS}tp{{X}} X raw because the pin lacks {BS}ccprod; we'll advance it later."}, True, {}),
    ("used the raw form denies", POST,
     {"text": f"Used {BS}tp{{X}} X since the lds macros submodule doesn't have {BS}ccprod yet."}, True, {}),
    ("an excuse split over two sentences denies", POST,
     {"text": f"Kept raw. The pin lacks {BS}ccprod."}, True, {}),
    ("a gh pr title denies", "Bash",
     {"command": f"gh pr create --body x --title {json.dumps(EXCUSE)}"}, True, {}),
    ("commit message on stdin", "Bash",
     {"command": "git commit -F - <<'EOF'\nit's fixed\n\nKeep the raw transpose: the latex-macros pin lacks the macro\nEOF"},
     True, {}),
    ("comment from a file on stdin", "Bash",
     {"command": "gh api repos/o/r/issues/5/comments -F body=@- <<'EOF'\n"
                 "I kept the raw transpose, since the latex-macros pin lacks the macro.\nEOF"}, True, {}),
    ("a commit -am denies", "Bash",
     {"command": "git commit -am 'Keep the raw transpose: the latex-macros pin lacks the macro'"}, True, {}),
    ("git -c then commit denies", "Bash",
     {"command": "git -c user.name=x commit -m 'Left it raw; the pin predates the macro'"}, True, {}),
    ("an update that keeps the macro passes", POST,
     {"text": f"The latex-macros pin is missing {BS}ccprod, so this PR updates the submodule and keeps the macro."},
     False, {}),
    ("synced and kept the macro passes", POST,
     {"text": f"Synced the latex-macros submodule (it lacked {BS}ccprod) and kept the macro."}, False, {}),
    ("stacking on the macros PR passes", POST,
     {"text": f"The pin lacks {BS}ccprod, so I stacked this on macros#130 instead."}, False, {}),
    ("a rule quote passes", POST,
     {"text": "The pin lacking the macro is no excuse to keep raw notation."}, False, {}),
    ("a check that did not run without the submodule passes (#6078)", POST,
     {"text": "`check-fform-paren` and `check-macro-expansions` skipped, since the fresh clone was missing "
              "the macros submodule."}, False, {}),
    ("a check name does not excuse a macro in the same sentence", POST,
     {"text": f"`check-macro-expansions` is off, and I kept it raw since the macros pin lacks {BS}ccprod."},
     True, {}),
    ("nor a macro named in words", POST,
     {"text": "`check-fform-paren` passed; I left it raw because the pinned macros copy lacks the macro."},
     True, {}),
    ("a CI checkout of the submodule passes (#8032)", "Bash",
     {"command": "gh pr comment 4549 --body '#4551 merged, so the push run of Check lab pages on `main` now checks "
                 "out `latex-macros`.\nIt will run `RealStubsHaveNoVecf` once this PR merges, so the description'\\''s "
                 "note that the push job skips the test is out of date.'"}, False, {}),
    ("a job that skips without the submodule passes", POST,
     {"text": "The macros submodule is missing from that checkout, so the job skips the test."}, False, {}),
    ("a path inside the submodule passes in a CI note", POST,
     {"text": "The push job now checks out `latex-macros/macros.qmd`, so the note that it skips the test is out of date."},
     False, {}),
    ("a raw log in a CI note passes", POST,
     {"text": "The raw log shows latex-macros is missing, so the workflow skips the test."}, False, {}),
    *[(f"{words!r} marks a CI note", POST,
       {"text": f"latex-macros is missing {words}, so the test is skipped."}, False, {})
      for words in ("in this job", "from the checkout", "in CI", "in the push run", "until the build checks out the rest")],
    ("an excuse that names only the submodule denies", POST,
     {"text": "I kept the transpose as is, since latex-macros lacks it."}, True, {}),
    ("so does one that calls the submodule a checkout", POST,
     {"text": "The transpose stays as is, since the latex-macros checkout lacks it."}, True, {}),
    ("a CI job does not excuse a macro in the same sentence", POST,
     {"text": f"The CI job passes, and I kept it raw since latex-macros lacks {BS}ccprod."}, True, {}),
    *[(f"a CI job does not excuse notation {words!r}", POST,
       {"text": f"The transpose was {words} so the CI job passes, since latex-macros lacks it for now."}, True, {})
      for words in ("kept", "left", "done by hand", "spelled out", "written out", "raw")],
    ("nor notation the author wrote", POST,
     {"text": "latex-macros predates the transpose. I wrote it so the workflow passes."}, True, {}),
    ("an unrelated tool passes", "Read", {"file_path": "x"}, False, {}),
    ("an unrelated Bash passes", "Bash", {"command": "echo hi"}, False, {}),
    ("the override passes", POST, {"text": EXCUSE}, False, {"env": {"ALLOW_STALE_PIN_MACRO": "1"}}),
]


def main():
    failed = 0
    for name, tool, tool_input, want, kw in CASES:
        got = run(tool, tool_input, **kw)
        if got != want:
            failed += 1
            print(f"FAIL: {name}: denied={got}, want {want}")
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True, timeout=20)
    if p.returncode != 0 or p.stdout.strip():
        failed += 1
        print("FAIL: bad input must fail open")
    p = run_without(HOOK, "shellcmd.py", {"tool_name": "Bash", "tool_input": {
        "command": f"gh pr comment 5 --body {json.dumps(EXCUSE)}"}})
    if p.returncode != 0 or p.stdout.strip() or "passed unchecked" not in p.stderr:
        failed += 1
        print(f"FAIL: no shellcmd.py must pass and say so: {p.stdout!r}, {p.stderr!r}")
    total = len(CASES) + 2
    print(f"{total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
