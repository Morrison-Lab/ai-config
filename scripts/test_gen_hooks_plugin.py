#!/usr/bin/env python3
"""Tests for gen-hooks-plugin.py (ai-config#2004)."""
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "gen", Path(__file__).parent / "gen-hooks-plugin.py"
)
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)

passes = 0
failures = 0


def check(name, condition):
    global passes, failures
    if condition:
        print(f"PASS: {name}")
        passes += 1
    else:
        print(f"FAIL: {name}")
        failures += 1


CATALOG = {
    "_comment": ["canonical"],
    "hooks": {
        "PreToolUse": [
            {
                "matcher": "Bash",
                "hooks": [
                    {"type": "command",
                     "command": 'python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/_live.py" a.py',
                     "timeout": 10, "script": "a.py"},
                    {"type": "command",
                     "command": 'X=1 python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/_live.py" b.py'},
                ],
            }
        ],
        "Stop": [
            {"hooks": [{"type": "command",
                        "command": '"${CLAUDE_PLUGIN_ROOT}/hooks/c.sh"'}]}
        ],
    },
}

out = gen.generate(CATALOG)
cmds = [h["command"] for g in out["hooks"].values() for grp in g
        for h in grp["hooks"]]

check("every event is carried over", set(out["hooks"]) == {"PreToolUse", "Stop"})
check("matcher survives", out["hooks"]["PreToolUse"][0]["matcher"] == "Bash")
check("metadata keys survive",
      out["hooks"]["PreToolUse"][0]["hooks"][0]["script"] == "a.py")
check("every command runs through run-hook.sh",
      all(c.startswith("${CLAUDE_PLUGIN_ROOT}/run-hook.sh '") for c in cmds))
check("every command points two levels up at the checkout's hooks/",
      all("${CLAUDE_PLUGIN_ROOT}/../../hooks/" in c for c in cmds)
      and not any("${CLAUDE_PLUGIN_ROOT}/hooks/" in c for c in cmds))
check("env-assignment form is preserved inside the quoted command",
      cmds[1] == "${CLAUDE_PLUGIN_ROOT}/run-hook.sh "
                 "'X=1 python3 -X utf8 \"${CLAUDE_PLUGIN_ROOT}/../../hooks/_live.py\" b.py'")
check("the generated comment says it is generated",
      any("GENERATED" in line for line in out["_comment"]))

try:
    gen.rewrite_command("python3 /abs/hooks/x.py")
    check("a command without ${CLAUDE_PLUGIN_ROOT}/hooks/ is rejected", False)
except ValueError:
    check("a command without ${CLAUDE_PLUGIN_ROOT}/hooks/ is rejected", True)

check("a shell hook named after python needs no flag",
      gen.rewrite_command('"${CLAUDE_PLUGIN_ROOT}/hooks/warn-python3-x.sh"'))

for bad in ('python3 "${CLAUDE_PLUGIN_ROOT}/hooks/x.py"',
            'X=1 python3 "${CLAUDE_PLUGIN_ROOT}/hooks/x.py"',
            'python "${CLAUDE_PLUGIN_ROOT}/hooks/x.py"',
            '/usr/bin/python3 "${CLAUDE_PLUGIN_ROOT}/hooks/x.py"',
            'py -3 "${CLAUDE_PLUGIN_ROOT}/hooks/x.py"',
            'python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/x.py"',
            'python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/_live.py"',
            'python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/_live.py" x.py && '
            'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/y.py"',
            'sh "${CLAUDE_PLUGIN_ROOT}/hooks/x.sh" a\npython3 y.py',
            'python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/_live.py" x.py a\npython3 y.py',
            'sh "${CLAUDE_PLUGIN_ROOT}/hooks/x.sh" && '
            'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/y.py"'):
    try:
        gen.rewrite_command(bad)
        check(f"rejected form: {bad}", False)
    except ValueError as err:
        check(f"rejected form: {bad}", "utf8" in str(err) and "_live.py" in str(err))

check("environment settings before the flagged interpreter are accepted",
      gen.rewrite_command(
          'X=1 python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/_live.py" x.py'))
check("a shell hook with a .py argument needs no flag",
      gen.rewrite_command('sh "${CLAUDE_PLUGIN_ROOT}/hooks/x.sh" y.py'))


def commands(node):
    """Yield every `command` string in a parsed hook manifest."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "command" and isinstance(value, str):
                yield value
            else:
                yield from commands(value)
    elif isinstance(node, list):
        for value in node:
            yield from commands(value)


# The generator reads hooks/hooks.json alone, so the other manifests are held
# to the flag here.
RX_FLAGGED = re.compile(r"(?:\w+=\S+ )*" + re.escape(gen.UTF8_FLAG))
check("the manifest pattern accepts environment settings, not a missing flag",
      RX_FLAGGED.match('X=1 python3 -X utf8 "x.py"')
      and not RX_FLAGGED.match('X=1 python3 "x.py"'))
for manifest in ("plugins/ai-config/codex-hooks.json",
                 "plugins/ai-config/hooks.json", ".cursor/hooks.json"):
    found = [c for c in commands(json.loads(
        (gen.ROOT / manifest).read_text(encoding="utf-8"))) if ".py" in c]
    check(f"every Python hook command in {manifest} has the flag",
          found and all(RX_FLAGGED.match(c) for c in found))

# The flag is what makes the payload readable where the console is not UTF-8.
# An ASCII locale stands in for Windows' cp1252, which Linux cannot select.
READER = "import json, sys; print(json.load(sys.stdin)['prompt'] == chr(0x201c))"
CURLY = json.dumps({"prompt": chr(0x201c)}, ensure_ascii=False).encode("utf-8")
ENV = {k: v for k, v in os.environ.items() if k != "PYTHONIOENCODING"}
ENV.update(LC_ALL="C", PYTHONCOERCECLOCALE="0", PYTHONUTF8="0")


def read_payload(*flags):
    done = subprocess.run([sys.executable, *flags, "-c", READER], input=CURLY,
                          env=ENV, capture_output=True)
    return done.stdout.strip()


check("negative control: a non-UTF-8 stdin misreads a curly quote",
      read_payload() == b"False")
check("-X utf8 reads the curly quote under the same locale",
      read_payload("-X", "utf8") == b"True")

try:
    gen.rewrite_command("python3 -X utf8 \"${CLAUDE_PLUGIN_ROOT}/hooks/x.py\" 'q'")
    check("a command containing a single quote is rejected", False)
except ValueError:
    check("a command containing a single quote is rejected", True)

# --check against a temp target: fresh output passes, any edit fails.
with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    src = tmp / "hooks.json"
    src.write_text(json.dumps(CATALOG), encoding="utf-8")
    target = tmp / "out" / "hooks.json"
    orig_source, orig_target, orig_root = gen.SOURCE, gen.TARGET, gen.ROOT
    gen.SOURCE, gen.TARGET, gen.ROOT = src, target, tmp
    try:
        # ai-config#4211: asking for usage, or a typo, must not write the file.
        for args, code in ((["--help"], 0), (["--chekc"], 2)):
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    gen.main(args)
                got = None
            except SystemExit as exc:
                got = exc.code
            check(f"{args[0]} exits {code} and writes nothing", got == code and not target.exists())
        check("--check fails when the target is missing", gen.main(["--check"]) == 1)
        check("generate writes the target", gen.main([]) == 0 and target.is_file())
        check("--check passes on fresh output", gen.main(["--check"]) == 0)
        target.write_text(target.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        check("--check fails after an edit", gen.main(["--check"]) == 1)
    finally:
        gen.SOURCE, gen.TARGET, gen.ROOT = orig_source, orig_target, orig_root

print(f"\n{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
