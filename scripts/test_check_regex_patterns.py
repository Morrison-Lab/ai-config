#!/usr/bin/env python3
"""Regression test suite for scripts/check_regex_patterns.py.

Verifies that:
  1. Static AST analysis catches nested quantifiers (e.g. `(a+)+`, `(a*)*`).
  2. Static AST analysis catches self-ambiguous alternatives under repetition (e.g. `={3,}`).
  3. Static AST analysis catches nullable alternatives in repeated groups (e.g. `\\s*`, `a?`).
  4. Static AST analysis catches overlapping alternation branches under repetition.
  5. Dynamic probe execution detects exponential backtracking timeouts on crafted payloads.
  6. Safe, disjoint, and bounded regex patterns pass cleanly with zero findings.
  7. AST regex extraction correctly extracts calls (`re.compile`, `re.search`, `re.sub`, etc.) and flags.
  8. CLI arguments (`--json`, `--timeout`, `--no-dynamic`) behave as expected.
  9. Success output encodes on a cp1252 stdout stream (ai-config#2038).
 10. `regex-safe:` markers silence a pattern only with a measured reason, and the
     repo's own baseline is zero (ai-config#3989).
 11. A scan with no flags fails on any finding (ai-config#7042).
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check_regex_patterns.py"

passes = 0
failures = 0


def check(name: str, condition: bool, extra: str = "") -> None:
    global passes, failures
    if condition:
        print(f"PASS: {name}")
        passes += 1
    else:
        print(f"FAIL: {name} {extra}")
        failures += 1


# --- Load module for direct unit testing ---
spec = importlib.util.spec_from_file_location("check_regex_patterns", SCRIPT)
assert spec is not None and spec.loader is not None
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


# --- 1. Static AST analysis of dangerous patterns ---

def test_static_dangerous_patterns() -> None:
    # Nested quantifier: (a+)+
    f1 = mod.check_static_ast(r"(a+)+")
    check(
        "static check catches nested quantifier `(a+)+`",
        any(f.kind == "nested_quantifier" for f in f1),
        f"findings: {f1!r}",
    )

    # Nested quantifier: (a*)*
    f2 = mod.check_static_ast(r"(a*)*")
    check(
        "static check catches nested quantifier `(a*)*`",
        any(f.kind == "nested_quantifier" for f in f2),
        f"findings: {f2!r}",
    )

    # Self-ambiguous alternative: (?:[A-Za-z]+|={3,}|\s*)*
    f3 = mod.check_static_ast(r"(?:[A-Za-z]+|={3,}|\s*)*")
    check(
        "static check catches self-ambiguous alternative `={3,}` under repetition",
        any(f.kind == "self_ambiguous_alternative" for f in f3),
        f"findings: {f3!r}",
    )
    check(
        "static check catches nullable branch `\\s*` under repetition",
        any(f.kind == "nullable_branch_under_repetition" for f in f3),
        f"findings: {f3!r}",
    )

    # Overlapping alternation branches: ([a-z]+|\w+)*
    f4 = mod.check_static_ast(r"([a-z]+|\w+)*")
    check(
        "static check catches overlapping branches under repetition",
        any(f.kind in ("overlapping_alternation_branches", "self_ambiguous_alternative") for f in f4),
        f"findings: {f4!r}",
    )


test_static_dangerous_patterns()


# --- 2. Static AST analysis of safe patterns ---

def test_static_safe_patterns() -> None:
    safe_patterns = [
        r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$",
        r"'[^']*'|\"(?:\\[\s\S]|[^\"\\])*\"",
        r"^\s*#{1,6}[\s#]",
        r"\A---\r?\n(.*?)\r?\n---\r?\n",
        r"^\d+(?:\.\d+)+$",
        r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@",
        r"\bpython3?\s+[^\n]*\btest\b",
    ]
    for pat in safe_patterns:
        findings = mod.check_static_ast(pat)
        check(
            f"safe pattern has no static findings: {pat!r}",
            len(findings) == 0,
            f"unexpected findings: {findings!r}",
        )


test_static_safe_patterns()


# --- 3. Dynamic probe execution ---

def test_dynamic_probes() -> None:
    # Catastrophic backtracking pattern from pitfalls doc
    dangerous_pat = r"Reviewed-Commit:\s*[a-f0-9A-F]+(?:\s*(?:[A-Za-z]+|={3,}|\s*))*\Z"
    findings = mod.check_dynamic_probes(dangerous_pat, timeout=0.15)
    check(
        "dynamic probe detects catastrophic backtracking timeout",
        any(f.kind == "dynamic_backtracking_timeout" for f in findings),
        f"findings: {findings!r}",
    )

    # Catastrophic backtracking pattern in copy-pasted _GIT_FLAGS (Issue #3172)
    git_flags_vulnerable = (
        r"(?:^|[;&|\n])\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*git\s+"
        r"(?:-(?:C\s*\S+|c\s*\S+|[a-zA-Z0-9_-]+(?:=\S*)?)\s+|--[a-zA-Z0-9_-]+(?:=\S*)?\s+)*"
        r"commit(?![\w-])"
    )
    git_flags_findings = mod.check_dynamic_probes(git_flags_vulnerable, timeout=0.15)
    check(
        "dynamic probe detects catastrophic backtracking in unanchored _GIT_FLAGS alternatives",
        any(f.kind == "dynamic_backtracking_timeout" for f in git_flags_findings),
        f"findings: {git_flags_findings!r}",
    )

    # Safe pattern passes dynamic probe quickly
    safe_pat = r"Reviewed-Commit:\s*[a-f0-9A-F]+"
    safe_findings = mod.check_dynamic_probes(safe_pat, timeout=0.15)
    check(
        "dynamic probe passes safe pattern with zero findings",
        len(safe_findings) == 0,
        f"findings: {safe_findings!r}",
    )


test_dynamic_probes()


# Each case runs in its own Python under subprocess's timeout, because a
# regression that holds the GIL would also stop any watchdog thread here.
_OFF_MAIN = r"""
import sys, threading
sys.path.insert(0, sys.argv[1])
import check_regex_patterns as m
out = []
t = threading.Thread(target=lambda: out.append(m.test_dynamic_probe(sys.argv[2], 0, sys.argv[3], 0.15)))
t.start()
t.join()
print(repr(out[0]))
"""

_WORKER_DEATH = r"""
import sys, threading, time
sys.path.insert(0, sys.argv[1])
import regex_probe
from regex_probe import ProbeWorker
w = ProbeWorker()
assert w.search("abc", 0, "abc", 5.0)[0] is True
w._proc.kill()
w._proc.wait()
between = w.search("abc", 0, "abc", 5.0)
print("between", between[0], between[2])
debug = w.search("(ab+)+c", 128, "abab", 5.0)
after = w.search("x+", 0, "xxx", 5.0)
print("debug", debug[0], after[0], after[2])
child = w._proc
slow = w.search("(a+)+$", 0, "a" * 18 + "!", 0.001)  # about 0.02 s: answered, then failed
print("slow", slow[0], w._proc is child, "timed out" in slow[2])
timer = threading.Timer(0.5, lambda: w._proc.kill())
timer.start()
try:
    w.search("(a+)+$", 0, "a" * 40 + "!", 20.0)
    print("mid no-error")
except RuntimeError as exc:
    print("mid RuntimeError", "exited" in str(exc))
w.close()
for name, worker in [
        ("nostart", "import sys; sys.exit(3)"),
        ("garbage", "import sys\nprint('ready', flush=True)\nfor _ in sys.stdin: print('garbage', flush=True)")]:
    regex_probe._WORKER = worker
    w = ProbeWorker()
    try:
        w.search("abc", 0, "abc", 5.0)
        print(name, "no-error")
    except RuntimeError:
        print(name, "RuntimeError", w._proc is None)
"""


def _run_case(script: str, *args: str) -> str:
    """Run a case; after 30 s kill it and the probe worker it started."""
    with tempfile.TemporaryFile() as out:
        # Output goes to a file, not a pipe: the worker inherits it, and on
        # Windows subprocess.run would wait for every holder of a pipe to exit.
        proc = subprocess.Popen(
            [sys.executable, "-I", "-c", script, *args],
            stdout=out, stderr=subprocess.STDOUT, start_new_session=os.name != "nt")
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                               capture_output=True, check=True)
            else:
                os.killpg(proc.pid, 9)
            proc.wait(timeout=30)
            return "hung for 30 s"
        out.seek(0)
        return out.read().decode("utf-8", "replace")


def test_dynamic_probe_off_the_main_thread() -> None:
    """Off the main thread there is no SIGALRM, as on Windows (ai-config#5503).

    The probe must still time out: before the child-process fallback, a
    thread running the match held the GIL and this hung indefinitely.
    """
    scripts = str(ROOT / "scripts")
    out = _run_case(_OFF_MAIN, scripts, r"(a+)+$", "a" * 40 + "!")
    check(
        "a catastrophic probe off the main thread reports a timeout within 30 s",
        out.startswith("(False,") and "timed out" in out,
        out,
    )
    out = _run_case(_OFF_MAIN, scripts, "abc", "x" * 1000)
    check(
        "a safe probe off the main thread passes",
        out.startswith("(True,") and out.rstrip().endswith("None)"),
        out,
    )


test_dynamic_probe_off_the_main_thread()


def test_probe_worker_death() -> None:
    """A dead child is replaced between probes, and a death mid-probe is an error, not a timeout."""
    out = _run_case(_WORKER_DEATH, str(ROOT / "scripts" / "lib"))
    check("a child that died between probes is replaced", "between True None" in out, out)
    check("re.DEBUG output does not break this or the next probe", "debug True True None" in out, out)
    check("a search that answers after its timeout fails, without a kill", "slow False True True" in out, out)
    check("a child that never starts raises RuntimeError", "nostart RuntimeError True" in out, out)
    check("an undecodable answer raises RuntimeError and drops the child", "garbage RuntimeError True" in out, out)
    check("a child that dies mid-probe raises RuntimeError", "mid RuntimeError True" in out, out)


test_probe_worker_death()


# --- 4. Subprocess execution against synthetic Python files ---

def run_script(args: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT)] + args,
        capture_output=True,
        text=True,
        cwd=str(cwd or ROOT),
        env=env,
    )
    return proc.returncode, proc.stdout, proc.stderr


def test_synthetic_files() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp_path = Path(td)
        clean_file = tmp_path / "clean.py"
        clean_file.write_text(
            'import re\n'
            'RX_VALID = re.compile(r"^[a-zA-Z0-9_-]+$")\n'
            'def match_it(text):\n'
            '    local_pat = r"\\bhello\\s+world\\b"\n'
            '    parts = re.split(r"\\s+", text, 1, re.IGNORECASE)\n'
            '    return re.search(local_pat, text, flags=re.I)\n',
            encoding="utf-8",
        )

        vuln_file = tmp_path / "vuln.py"
        vuln_file.write_text(
            'import re\n'
            'def bad():\n'
            '    local_vuln = r"(a+)+"\n'
            '    return re.search(local_vuln, "text")\n',
            encoding="utf-8",
        )

        # Test clean file
        rc, out, err = run_script(["--paths", str(clean_file)])
        check(
            "clean file exits 0",
            rc == 0 and "OK: Checked regex patterns" in out,
            f"rc={rc} out={out!r} err={err!r}",
        )

        # Test clean file with --json
        rc, out, err = run_script(["--paths", str(clean_file), "--json"])
        check(
            "clean file with --json emits status 'clean'",
            rc == 0 and '"status": "clean"' in out,
            f"out={out!r}",
        )

        # Test a scanned re.DEBUG written as its number, 128 (ai-config#5514)
        debug_file = tmp_path / "debug.py"
        debug_file.write_text('import re\nRX = re.compile(r"a+b", 128 | re.I)\n', encoding="utf-8")
        rc, out, err = run_script(["--paths", str(debug_file), "--json"])
        check(
            "a scanned DEBUG flag prints no parse tree into --json",
            rc == 0 and out.startswith("{") and '"status": "clean"' in out,
            f"rc={rc} out={out!r} err={err!r}",
        )

        # Test vulnerable file with scoped pattern
        rc, out, err = run_script(["--paths", str(vuln_file)])
        check(
            "vulnerable file with scoped pattern exits 1",
            rc == 1 and "FAILED: Found" in err,
            f"rc={rc} out={out!r} err={err!r}",
        )

        # Test vulnerable file with --json
        rc, out, err = run_script(["--paths", str(vuln_file), "--json"])
        check(
            "vulnerable file with --json emits status 'vulnerabilities_found'",
            rc == 1 and '"status": "vulnerabilities_found"' in out,
            f"out={out!r}",
        )

        # Test lexical scope isolation between functions
        scope_file = Path(td) / "test_scopes.py"
        scope_code = (
            "import re\n\n"
            "def func_safe():\n"
            "    pat = r'^[a-z]+$'\n"
            "    return re.search(pat, 'test')\n\n"
            "def func_danger():\n"
            "    pat = r'(a+)+'\n"
            "    return re.search(pat, 'test')\n"
        )
        scope_file.write_text(scope_code, encoding="utf-8")
        rc, out, err = run_script(["--paths", str(scope_file), "--json"])
        data = json.loads(out)
        reports = data.get("reports", [])
        check(
            "lexical scope correctly attributes vulnerability to func_danger line 9",
            len(reports) == 1 and reports[0]["line_number"] == 9,
            f"reports={reports!r}",
        )

        # Test module-level forward reference (pattern defined below function)
        fwd_file = Path(td) / "test_fwd.py"
        fwd_code = (
            "import re\n\n"
            "def func():\n"
            "    return re.search(PATTERN, 'test')\n\n"
            "PATTERN = r'(a+)+'\n"
        )
        fwd_file.write_text(fwd_code, encoding="utf-8")
        rc, out, err = run_script(["--paths", str(fwd_file), "--json"])
        data = json.loads(out)
        reports = data.get("reports", [])
        check(
            "module constant forward reference detected in func call line 4",
            len(reports) == 1 and reports[0]["line_number"] == 4,
            f"reports={reports!r}",
        )


test_synthetic_files()


def test_default_scan_fails_on_a_finding() -> None:
    # ai-config#7042: with no flags, findings were listed, then "OK" and exit 0.
    out, err = io.StringIO(), io.StringIO()
    original_root = mod.ROOT
    with tempfile.TemporaryDirectory() as td:
        hooks = Path(td) / "hooks"
        hooks.mkdir()
        (hooks / "bad.py").write_text('import re\nRX = re.compile(r"(a+)+")\n', encoding="utf-8")
        mod.ROOT = Path(td)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = mod.main(["--no-dynamic"])
        finally:
            mod.ROOT = original_root
    check(
        "default scan with a finding exits 1 and prints no OK line",
        rc == 1 and "FAILED: Found" in err.getvalue() and "OK:" not in out.getvalue(),
        f"rc={rc} out={out.getvalue()!r} err={err.getvalue()!r}",
    )


test_default_scan_fails_on_a_finding()


# --- 5. Missing / invalid paths exit with usage code 2 ---

def test_missing_paths() -> None:
    rc, out, err = run_script(["--paths", "/nonexistent/directory/path/12345"])
    check(
        "nonexistent path exits 2 with error diagnostic",
        rc == 2 and ("ERROR" in err or "error" in out),
        f"rc={rc} out={out!r} err={err!r}",
    )


test_missing_paths()


# --- 6. cp1252 stdout compatibility (ai-config#2038) ---

def test_cp1252_encoding() -> None:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "cp1252"
    with tempfile.TemporaryDirectory() as td:
        tmp_file = Path(td) / "test_clean.py"
        tmp_file.write_text('import re\nRX = re.compile(r"^abc$")\n', encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--paths", str(tmp_file)],
            capture_output=True,
            env=env,
        )
        check(
            "script succeeds on cp1252 stdout without UnicodeEncodeError",
            proc.returncode == 0,
            f"rc={proc.returncode} stderr={proc.stderr!r}",
        )
        try:
            ascii_text = proc.stdout.decode("ascii")
            is_ascii = True
        except UnicodeDecodeError:
            ascii_text = ""
            is_ascii = False
        check(
            "success output contains only ASCII characters",
            is_ascii and "OK: Checked" in ascii_text,
            f"ascii={is_ascii} out={proc.stdout!r}",
        )


test_cp1252_encoding()


# --- 7. Recorded-safe markers (ai-config#3989) ---

BAD_CALL = 'import re\nRX = re.compile(r"(a+)+")\n'
DIGEST = hashlib.sha256(b"(a+)+").hexdigest()[:8]
MARKER = f"# regex-safe[{DIGEST}]: worst case 1k-char run of a 0.001s, hook timeout 10s"


def scan_text(text: str, *extra: str) -> tuple[int, dict]:
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "marked.py"
        f.write_text(text, encoding="utf-8")
        rc, out, err = run_script(["--paths", str(f), "--json", *extra])
        return rc, json.loads(out)


def test_safe_markers() -> None:
    # Negative control: the unmarked known-bad pattern is still reported.
    rc, data = scan_text(BAD_CALL)
    check(
        "negative control: unmarked `(a+)+` is still reported",
        rc == 1 and data["vulnerabilities_count"] > 0,
        f"rc={rc} data={data!r}",
    )

    # Marker on the line above, with a measurement, silences it.
    rc, data = scan_text(f"import re\n{MARKER}\nRX = re.compile(r\"(a+)+\")\n")
    check(
        "measured marker on the line above silences the finding",
        rc == 0 and data["status"] == "clean",
        f"rc={rc} data={data!r}",
    )

    # Marker as a trailing comment on the reported line also silences it.
    rc, data = scan_text(f"import re\nRX = re.compile(r\"(a+)+\")  {MARKER}\n")
    check(
        "measured marker on the reported line silences the finding",
        rc == 0 and data["status"] == "clean",
        f"rc={rc} data={data!r}",
    )

    # Marker inside the unbroken comment block above also counts.
    rc, data = scan_text(f"import re\n{MARKER}\n# more prose about it\nRX = re.compile(r\"(a+)+\")\n")
    check(
        "measured marker earlier in the comment block above silences the finding",
        rc == 0 and data["status"] == "clean",
        f"rc={rc} data={data!r}",
    )

    # A marker separated by code does not reach the pattern.
    rc, data = scan_text(f"import re\n{MARKER}\nX = 1\nRX = re.compile(r\"(a+)+\")\n")
    check(
        "marker separated from the pattern by code does not silence it",
        rc == 1 and data["vulnerabilities_count"] > 0,
        f"rc={rc} data={data!r}",
    )

    # A marker with no reason is itself an error and silences nothing.
    rc, data = scan_text("import re\n# regex-safe:\nRX = re.compile(r\"(a+)+\")\n")
    kinds = {f["kind"] for r in data["reports"] for f in r["findings"]}
    check(
        "marker with no reason is an error and does not silence the pattern",
        rc == 1 and "marker_without_measurement" in kinds and "nested_quantifier" in kinds,
        f"rc={rc} kinds={kinds!r}",
    )

    # A reason with prose but no timing figure is rejected the same way.
    rc, data = scan_text("import re\n# regex-safe: it is fine\nRX = re.compile(r\"(a+)+\")\n")
    kinds = {f["kind"] for r in data["reports"] for f in r["findings"]}
    check(
        "marker whose reason has no measured time is an error",
        rc == 1 and "marker_without_measurement" in kinds,
        f"rc={rc} kinds={kinds!r}",
    )

    # Each part of the measurement is required: a time alone is not enough.
    weak_reasons = {
        "time only": "tested 1s",
        "no timeout": "worst case 1k-char run of a 0.001s",
        "timeout without a figure": "worst case 1k-char run of a 0.001s, timeout ok",
        "no worst case": "1k-char run of a 0.001s, hook timeout 10s",
        "no measured time (only the timeout's)": "worst case 1k-char run, hook timeout 10s",
    }
    for label, reason in weak_reasons.items():
        rc, data = scan_text(f"import re\n# regex-safe[{DIGEST}]: {reason}\nRX = re.compile(r\"(a+)+\")\n")
        kinds = {f["kind"] for r in data["reports"] for f in r["findings"]}
        check(
            f"marker reason with {label} is a marker_without_measurement finding",
            rc == 1 and "marker_without_measurement" in kinds and "nested_quantifier" in kinds,
            f"rc={rc} kinds={kinds!r}",
        )

    # `timeout none` and the hyphenated phrase are accepted.
    rc, data = scan_text(
        f"import re\n# regex-safe[{DIGEST}]: worst-case 1k-char run of a 0.001s; timeout none (CLI)\n"
        "RX = re.compile(r\"(a+)+\")\n"
    )
    check(
        "worst-case spelling and `timeout none` are accepted",
        rc == 0 and data["status"] == "clean",
        f"rc={rc} data={data!r}",
    )

    # A valid marker above a pattern with no finding is an unused_marker finding.
    rc, data = scan_text(f"import re\n{MARKER}\nRX = re.compile(\"a\")\n")
    kinds = {f["kind"] for r in data["reports"] for f in r["findings"]}
    check(
        "valid marker above a clean pattern is an unused_marker finding",
        rc == 1 and kinds == {"unused_marker"},
        f"rc={rc} kinds={kinds!r}",
    )

    # A used marker is not reported as unused.
    rc, data = scan_text(f"import re\n{MARKER}\nRX = re.compile(r\"(a+)+\")\n")
    check(
        "a marker that silences a finding is not reported as unused",
        data["vulnerabilities_count"] == 0,
        f"data={data!r}",
    )

    # A bare marker on a safe pattern is still reported (stray marker).
    rc, data = scan_text("import re\n# regex-safe:\nRX = re.compile(r\"^abc$\")\n")
    check(
        "bare marker is reported even when the pattern is clean",
        rc == 1 and data["vulnerabilities_count"] == 1,
        f"rc={rc} data={data!r}",
    )

    # Marker text inside a string or docstring is not a marker.
    rc, data = scan_text('import re\n"""# regex-safe:"""\nRX = re.compile(r"^abc$")\n')
    check(
        "marker text inside a docstring is not treated as a marker",
        rc == 0 and data["status"] == "clean",
        f"rc={rc} data={data!r}",
    )

    # --no-markers ignores a valid marker (the control for the repo-wide run).
    rc, data = scan_text(f"import re\n{MARKER}\nRX = re.compile(r\"(a+)+\")\n", "--no-markers")
    check(
        "--no-markers reports a pattern a valid marker would silence",
        rc == 1 and data["vulnerabilities_count"] > 0,
        f"rc={rc} data={data!r}",
    )

    # The marker belongs to one pattern's text (ai-config#4194).
    changed = hashlib.sha256(b"(b+)+").hexdigest()[:8]
    for label, marker in {"another pattern's digest": MARKER,
                          "no digest": MARKER.replace(f"[{DIGEST}]", "")}.items():
        rc, data = scan_text(f"import re\n{marker}\nRX = re.compile(r\"(b+)+\")\n")
        found = {f["kind"]: f["details"] for r in data["reports"] for f in r["findings"]}
        check(
            f"a marker with {label} silences nothing and is told the right one",
            rc == 1 and "nested_quantifier" in found and "unused_marker" not in found
            and f"regex-safe[{changed}]:" in found.get("marker_pattern_changed", ""),
            f"rc={rc} found={found!r}",
        )


test_safe_markers()


# --- 7b. Records for vendored files, which cannot carry a marker (ai-config#5492) ---

def test_vendored_records() -> None:
    subject = mod
    bad = "(a+)+"
    digest = hashlib.sha256(bad.encode("utf-8")).hexdigest()
    reason = "worst case 10k-char line 0.01s, timeout none"
    saved = subject.ROOT, subject.VENDORED_SAFE
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        target = root / "copied.py"
        subject.ROOT = root

        def kinds(pattern: str, records: dict, **kwargs) -> set[str]:
            target.write_text(f"import re\nRX = re.compile(r\"{pattern}\")\n", encoding="utf-8")
            subject.VENDORED_SAFE = records
            reports = subject.scan_file(target, enable_dynamic=False, **kwargs)
            return {f.kind for r in reports for f in r.findings}

        try:
            mine = {"copied.py": {digest: reason}}
            check("a vendored record silences its exact pattern", kinds(bad, mine) == set())
            check("without a record the pattern is reported", "nested_quantifier" in kinds(bad, {}))
            check("a record for another file silences nothing",
                  "nested_quantifier" in kinds(bad, {"other.py": {digest: reason}}))
            check("a changed pattern is reported, and its old record as unused",
                  {"nested_quantifier", "unused_marker"} <= kinds("(b+)+", mine))
            check("a record with no measurement is an error and silences nothing",
                  {"nested_quantifier", "marker_without_measurement"}
                  <= kinds(bad, {"copied.py": {digest: "looks fine"}}))
            check("--no-markers ignores vendored records",
                  "nested_quantifier" in kinds(bad, mine, use_markers=False))
        finally:
            subject.ROOT, subject.VENDORED_SAFE = saved


test_vendored_records()


# --- 8. The repo's own baseline is zero (ai-config#3989) ---

def test_repo_baseline_is_zero() -> None:
    rc, out, err = run_script(["--json"])
    data = json.loads(out)
    check(
        "repo scan reports zero findings",
        rc == 0 and data["vulnerabilities_count"] == 0,
        f"count={data['vulnerabilities_count']} "
        f"first={[(r['file_path'], r['line_number']) for r in data['reports'][:5]]}",
    )
    rc, out, err = run_script(["--json", "--no-markers"])
    data = json.loads(out)
    check(
        "negative control: --no-markers still finds the annotated patterns",
        data["vulnerabilities_count"] > 0,
        f"count={data['vulnerabilities_count']}",
    )


test_repo_baseline_is_zero()


# --- Final summary ---

print(f"\n{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
