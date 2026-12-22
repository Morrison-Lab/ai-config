#!/usr/bin/env python3
"""Tests for check-hook-deny-default.py (ai-config#6966)."""
import contextlib
import importlib.util
import io
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("chdd", HERE / "check-hook-deny-default.py")
chdd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(chdd)

FAILURES = []


def expect(name, got, want):
    if got != want:
        FAILURES.append(f"{name}: got {got!r}, want {want!r}")


def make_repo(hooks, baseline=""):
    root = Path(tempfile.mkdtemp())
    (root / "hooks").mkdir()
    (root / "scripts").mkdir()
    for name, body in hooks.items():
        (root / "hooks" / name).write_text(body, encoding="utf-8")
    (root / chdd.BASELINE_NAME).write_text(baseline, encoding="utf-8")
    return root


DENY = 'print(json.dumps({"permissionDecision": "deny"}))\n'
BLOCK = "out = {'decision': 'block'}\n"
EXIT2 = "sys.exit(2)\n"
WARN = 'print(json.dumps({"additionalContext": "careful"}))\n'
WHY_OK = '"""Hook.\n\nWhy not deny: 14 of 20 hits were false (#4741).\n"""\n' + WARN
WHY_NO_EVIDENCE = '"""Hook.\n\nWhy not deny: the nearby hooks warn.\n"""\n' + WARN

expect("deny string refuses", chdd.passes(DENY), True)
expect("block string refuses", chdd.passes(BLOCK), True)
expect("exit 2 refuses", chdd.passes(EXIT2), True)
expect("bare warn fails", chdd.passes(WARN), False)
expect("reason with evidence passes", chdd.passes(WHY_OK), True)
expect("reason without evidence fails", chdd.passes(WHY_NO_EVIDENCE), False)
expect("url counts as evidence",
       chdd.passes('"""Hook.\n\nWhy not deny: see https://example.org/run/1\n"""\n' + WARN), True)
expect("reason in a comment outside the docstring fails",
       chdd.passes('"""Hook."""\n# Why not deny: 14 of 20 hits were false (#4741).\n' + WARN), False)
expect("evidence elsewhere in the docstring does not count",
       chdd.passes('"""Hook for #1234.\n\nWhy not deny: the nearby hooks warn.\n"""\n' + WARN), False)
expect("word deny alone is not a refusal", chdd.passes("# we never deny here\n" + WARN), False)
expect("quoted deny with no decision key is not a refusal",
       chdd.passes('MSG = "would you rather " + "deny" + "?"\n' + WARN), False)
expect("assigned decision key refuses",
       chdd.passes('out["hookSpecificOutput"]["permissionDecision"] = "deny"\n'), True)
expect("docstring naming the key and deny is not a refusal",
       chdd.passes('"""Warns. Never emits "decision": "deny" here."""\n' + WARN), False)
expect("function docstring naming the key and block is not a refusal",
       chdd.passes('def f():\n    """Not "decision": "block"."""\n    return 1\n' + WARN), False)
expect("calling a refusing helper refuses",
       chdd.passes("print(stop_notice(payload, msg, 'h'))\n", frozenset({"stop_notice"})), True)
expect("calling it as an attribute refuses",
       chdd.passes("print(agent_notice.stop_notice(p, m, 'h'))\n", frozenset({"stop_notice"})), True)
expect("calling a non-refusing helper does not refuse",
       chdd.passes("print(context_notice(msg))\n", frozenset({"stop_notice"})), False)
expect("exit(2) in a comment is not a refusal", chdd.passes("# then exit(2) to deny\n" + WARN), False)
expect("exit(2) in a message string is not a refusal",
       chdd.passes('MSG = "a deny hook would call sys.exit(2)"\n' + WARN), False)
expect("exit(2) in the docstring is not a refusal",
       chdd.passes('"""Never calls sys.exit(2)."""\n' + WARN), False)
expect("raise SystemExit(2) refuses", chdd.passes("raise SystemExit(2)\n"), True)
expect("os._exit(2) refuses", chdd.passes("os._exit(2)\n"), True)
expect("sys.exit(1) is not a refusal", chdd.passes("sys.exit(1)\n"), False)
expect("unparsable source with exit(2) falls back to the text", chdd.passes("def (:\nsys.exit(2)\n"), True)
expect("unparsable source has no docstring", chdd.module_docstring("def (:\n"), "")
expect("unparsable warn-only source fails",
       chdd.passes('"""Hook.\n\nWhy not deny: see #4741.\n"""\ndef (:\n'), False)

repo = make_repo({"new-warn.py": WARN, "test-new-warn.py": WARN, "_lib.py": WARN})
expect("new warn-only hook is a violation", chdd.check(repo)[:2], (["new-warn.py"], []))
expect("tests and helpers are not hooks", chdd.check(repo)[2], 1)

repo = make_repo({"old-warn.py": WARN}, "# legacy\nold-warn.py\n")
expect("baselined warn hook passes", chdd.check(repo)[:2], ([], []))

repo = make_repo({"old-warn.py": DENY}, "old-warn.py\n")
expect("fixed hook leaves a stale entry", chdd.check(repo)[:2], ([], ["old-warn.py"]))

repo = make_repo({"a.py": DENY}, "gone.py\n")
expect("missing hook leaves a stale entry", chdd.check(repo)[:2], ([], ["gone.py"]))

repo = make_repo({"stop.py": "print(stop_notice(p, m, 'h'))\n",
                  "ctx.py": "print(context_notice(m))\n"})
(repo / "scripts" / "lib").mkdir()
(repo / "scripts" / "lib" / "notice.py").write_text(
    'def stop_notice(p, m, h):\n    """Emit "decision": "deny" in prose only."""\n'
    '    return {"decision": "block"}\n\n'
    'def context_notice(m):\n    """Says "decision" and "deny" in prose only."""\n'
    '    return {"additionalContext": m}\n',
    encoding="utf-8")
expect("helpers derived from scripts/lib code, not docstrings",
       chdd.refusing_helpers(repo), {"stop_notice"})
expect("hook calling a derived refusing helper passes", chdd.check(repo)[:2], (["ctx.py"], []))
(repo / "scripts" / "lib" / "notice_test_support.py").write_text(
    'def blocked(out):\n    return out.get("decision") == "block"\n', encoding="utf-8")
expect("test-support fixtures are not refusing helpers",
       chdd.refusing_helpers(repo), {"stop_notice"})



def run_main(repo):
    """Exit code of main() with REPO pointed at a fixture, its output muted.

    Muted because main() prints ::error:: lines, which CI would show as annotations.
    """
    saved = chdd.REPO
    chdd.REPO = repo
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return chdd.main()
    finally:
        chdd.REPO = saved


expect("main exits 0 when clean", run_main(make_repo({"a.py": DENY})), 0)
expect("main exits 1 on a violation", run_main(make_repo({"a.py": WARN})), 1)
expect("main exits 1 on a stale entry", run_main(make_repo({"a.py": DENY}, "a.py\n")), 1)
expect("main exits 2 when no hooks exist", run_main(make_repo({})), 2)

if FAILURES:
    print("\n".join(FAILURES))
    sys.exit(1)
print("all check-hook-deny-default tests passed")
