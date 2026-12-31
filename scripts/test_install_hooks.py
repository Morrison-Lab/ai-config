#!/usr/bin/env python3
"""Regression tests for `install-hooks.py --check` and `scripts/lib/hook_paths.py`.

The behaviour under test is the one whose absence caused ai-config#2392: a
settings.json that registers a hook at a path with no file behind it denies
every tool call its matcher names, because `python3` exits 2 on a file it
cannot open and exit 2 is the `PreToolUse` deny signal.

The known-positive case runs first, per `fail-fast.md`'s negative-control
rule: a checker whose every input is clean proves only that it stays quiet,
and quiet is also what a checker that examines nothing produces.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
INSTALLER = SCRIPTS / "install-hooks.py"
LIB = SCRIPTS / "lib" / "hook_paths.py"

# chr(10) rather than a literal escape: this file is written through a tool
# transport that collapses a doubled backslash (see CLAUDE.md).
NL = chr(10)

spec = importlib.util.spec_from_file_location("hook_paths", LIB)
hp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hp)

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


def run_check(home):
    """Run `install-hooks.py --check` with CLAUDE_HOME pointed at `home`."""
    env = dict(os.environ, CLAUDE_HOME=str(home), PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, str(INSTALLER), "--check"],
                          capture_output=True, text=True, env=env)


def settings_with(command, matcher="Bash", event="PreToolUse"):
    return {"hooks": {event: [{"matcher": matcher,
                               "hooks": [{"type": "command",
                                          "command": command}]}]}}


def write_settings(home, settings):
    home.mkdir(parents=True, exist_ok=True)
    (home / "settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")


# --- the library, known positive first ---------------------------------------

check("a python3 command naming an absent file classifies as missing",
      hp.classify_command('python3 "/nonexistent-dir/guard.py"')[0] == "missing")
check("a bare .sh command naming an absent file classifies as missing",
      hp.classify_command('"/nonexistent-dir/guard.sh"')[0] == "missing")
check("this very test file classifies as ok",
      hp.classify_command(f'python3 "{__file__}"')[0] == "ok")
check("an unexpandable plugin-root path is skipped, not missing",
      hp.classify_command(
          'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/guard.py"')[0] == "skipped")
check("a command naming no script at all is skipped",
      hp.classify_command("echo hello")[0] == "skipped")
check("an undefined variable in the path is missing, not skipped",
      hp.classify_command("python3 $NO_SUCH_VAR_2392/hooks/guard.py")[0] == "missing")
check("a POSIX path with an escaped space keeps its escape",
      hp.script_token("python3 /path/with\\ space/x.py") == "/path/with space/x.py")
check("an unquoted Windows path keeps its backslashes",
      hp.script_token(r"python3 C:\Users\me\.claude\hooks\x.py")
      == r"C:\Users\me\.claude\hooks\x.py")
check("a drive path elsewhere in the command leaves an escaped space alone",
      hp.script_token("python3 /path/with\\ space/x.py --root C:\\Users\\me")
      == "/path/with space/x.py")
check("a drive path glued to a flag by = keeps its backslashes",
      hp.script_token(r"python3 --file=C:\x\y.py") == r"--file=C:\x\y.py")
check("a mixed-separator drive path keeps its backslashes",
      hp.script_token(r"python3 C:/Users\me\x.py") == r"C:/Users\me\x.py")
check("script_token reads the script past its interpreter",
      hp.script_token('python3 "/a/b/guard.py"') == "/a/b/guard.py")
check("registered_hooks yields one row per bound command",
      list(hp.registered_hooks(settings_with("python3 /a/guard.py")))
      == [("PreToolUse", "Bash", "python3 /a/guard.py")])
check("registered_hooks tolerates a settings file with no hooks key",
      list(hp.registered_hooks({})) == [])


# --- the CLI ------------------------------------------------------------------

with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp) / "claude"
    absent = Path(tmp) / "no-such-hook.py"
    write_settings(home, settings_with(f'python3 "{absent}"'))
    result = run_check(home)
    check("--check exits non-zero over a registered path that does not resolve",
          result.returncode == 1)
    check("--check names the unresolvable path",
          str(absent) in result.stdout)
    check("--check names the event the broken hook is bound to",
          "PreToolUse" in result.stdout and "Bash" in result.stdout)
    check("--check reports how many commands it examined",
          "examined 1 registered hook command(s)" in result.stdout)

with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp) / "claude"
    present = Path(tmp) / "guard.py"
    present.write_text("import sys" + NL + "sys.exit(0)" + NL, encoding="utf-8")
    write_settings(home, settings_with(f'python3 "{present}"'))
    result = run_check(home)
    check("--check exits 0 when every registered path resolves",
          result.returncode == 0)
    check("--check says so explicitly rather than printing nothing",
          "Every registered hook path resolves." in result.stdout)

with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp) / "claude"
    home.mkdir(parents=True)
    result = run_check(home)
    check("--check exits non-zero when no settings file exists at all",
          result.returncode == 1)
    check("--check says the zero case is not a clean one",
          "zero case" in result.stdout)


with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp) / "claude"
    present = home / "guard.py"
    home.mkdir(parents=True)
    present.write_text("import sys" + NL + "sys.exit(0)" + NL, encoding="utf-8")

    # The resolution of a Windows-shaped path is OS-native (Path.is_file),
    # so these three run only on Windows; the token-level Windows cases
    # above run everywhere.
    if os.name == "nt":
        # Backslash Windows path
        windows_path = str(present).replace('/', '\\')
        write_settings(home, settings_with(f'python3 "{windows_path}"'))
        result = run_check(home)
        check("a backslash Windows path that exists is reported ok",
              result.returncode == 0 and "Every registered hook path resolves" in result.stdout)
        write_settings(home, settings_with(f'python3 {windows_path}'))
        result = run_check(home)
        check("an UNQUOTED backslash Windows path that exists is reported ok",
              result.returncode == 0 and "Every registered hook path resolves" in result.stdout)

        # Forward-slash Windows path (str(Path) might use backslashes on Windows, so force forward slash)
        forward_path = str(present).replace('\\', '/')
        write_settings(home, settings_with(f'python3 "{forward_path}"'))
        result = run_check(home)
        check("a forward-slash Windows path that exists is reported ok",
              result.returncode == 0 and "Every registered hook path resolves" in result.stdout)
    else:
        print("SKIP: Windows-path resolution checks (not on Windows)")

with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp) / "claude"
    write_settings(home, settings_with('echo hello'))
    result = run_check(home)
    check("--check prints a skipped row with its reason",
          "SKIPPED" in result.stdout and "no script token found" in result.stdout)
    check("--check exits 0 for skipped alone",
          result.returncode == 0)

# --- interpreter probe (ai-config#3624) -------------------------------------
#
# Every check above asks THIS process whether a path exists. That is the wrong
# process: the harness spawns the hook command, and the interpreter it resolves
# may not see the same filesystem. On Windows bare `python3` commonly resolves
# to the Store App Execution Alias, which cannot read %APPDATA%\Claude -- so
# every path above reports ok while every hook denies every tool call.
#
# Known-positive first, per this file's own negative-control rule: a probe that
# never returns "blind" is indistinguishable from one that never runs.

check("interpreter_token reads the interpreter out of a hook command",
      hp.interpreter_token('python3 "/x/y.py"') == "python3")
check("interpreter_token returns None for a script that runs itself",
      hp.interpreter_token('"/x/y.sh"') is None)
check("interpreter_token returns None for an empty command",
      hp.interpreter_token("") is None)

with tempfile.TemporaryDirectory() as tmp:
    present = Path(tmp) / "hook.py"
    present.write_text("", encoding="utf-8")
    absent = Path(tmp) / "no-such-hook.py"

    check("probe_interpreter reports ok when the interpreter can read the file",
          hp.probe_interpreter(sys.executable, str(present)) == "ok")
    # The known-positive. A real interpreter pointed at a file that is really
    # absent produces the same observation the Store alias produces for a file
    # that is present -- which is what makes the verdict meaningful.
    check("probe_interpreter reports blind when the interpreter cannot see it",
          hp.probe_interpreter(sys.executable, str(absent)) == "blind")
    check("probe_interpreter reports unlaunchable for a name that will not run",
          hp.probe_interpreter("python3-no-such-interpreter-xyz",
                               str(present)) == "unlaunchable")
    # `-c` is a Python flag. Handing it to sh or node would test the prober.
    check("probe_interpreter skips a non-Python interpreter",
          hp.probe_interpreter("node", str(present)) == "skipped")

    # End to end: --check runs the probe and says how many it probed, so a
    # silent pass cannot be mistaken for a clean one.
    home = Path(tmp) / "claude"
    write_settings(home, settings_with(f'"{sys.executable}" "{present}"'))
    result = run_check(home)
    check("--check reports how many interpreters it probed",
          "probed 1 interpreter(s)" in result.stdout)
    check("--check stays green when the interpreter can read its hook",
          result.returncode == 0)

    # An interpreter that did not resolve HERE is not a finding: the harness
    # spawns hooks through its own shell, and reading our PATH backwards would
    # be the same mistake #3624 is about, pointed the other way.
    write_settings(home, settings_with(
        f'python3-no-such-interpreter-xyz "{present}"'))
    result = run_check(home)
    check("--check names an interpreter it could not launch",
          "NO EXEC" in result.stdout)
    check("--check does not fail the install over an unlaunchable name",
          result.returncode == 0 and "Not findings" in result.stdout)
    # The count is the whole reason that line exists, so it must not credit a
    # probe that reached no answer.
    check("--check does not count an unlaunchable name as probed",
          "probed 0 interpreter(s)" in result.stdout)

    # The END-TO-END known positive. Without it, deleting the escalation
    # entirely leaves the suite green: every other case here is either a unit
    # call or a clean run.
    stub_dir = Path(tmp) / "stub"
    stub_dir.mkdir()

    def make_stub(name, exit_code):
        """An interpreter stub with a Python-shaped name and a fixed status.

        The name must start with `python` or `probe_interpreter` skips it, and
        `-c` is a Python flag so a real non-Python interpreter would be the
        wrong subject here.
        """
        if os.name == "nt":
            path = stub_dir / (name + ".bat")
            path.write_text("@exit /b " + str(exit_code) + NL, encoding="utf-8")
        else:
            path = stub_dir / name
            path.write_text("#!/bin/sh" + NL + "exit " + str(exit_code) + NL, encoding="utf-8")
            path.chmod(0o755)
        return path

    stub = make_stub("python3blind", 1)
    write_settings(home, settings_with(f'"{stub}" "{present}"'))
    result = run_check(home)
    check("--check names an interpreter that reported a present file absent",
          "BLIND" in result.stdout)
    check("--check counts the blind interpreter as probed",
          "probed 1 interpreter(s)" in result.stdout)
    check("--check fails the install on a blind interpreter",
          result.returncode == 1)
    check("--check gives the blind interpreter's remedy",
          "App execution aliases" in result.stdout)
    check("--check does not also print the all-clear sentence",
          "Every registered hook path resolves." not in result.stdout)

    # An interpreter that exits with neither 0 nor 1 reported nothing about
    # the file. Folding that into `blind` would make --check fail the install
    # with the Store-alias remedy over an interpreter that merely crashed --
    # the same "claim a cause nobody observed" error the six-verdict list
    # exists to prevent. Pinned in both directions, because without the
    # negative half the fold ships silently.
    odd = make_stub("python3odd", 7)
    check("probe_interpreter reports unknown for a status it does not model",
          hp.probe_interpreter(str(odd), str(present)) == "unknown")
    write_settings(home, settings_with(f'"{odd}" "{present}"'))
    result = run_check(home)
    check("--check names an interpreter that reached no verdict",
          "UNKNOWN" in result.stdout)
    check("--check does not count it as probed",
          "probed 0 interpreter(s)" in result.stdout)
    check("--check does not treat it as a finding",
          result.returncode == 0 and "BLIND" not in result.stdout
          and "App execution aliases" not in result.stdout)

    # A plugin-root command is `skipped` by the path check -- and it is the
    # exact registration shape #3624 was observed in, so dropping it silently
    # would end this check on an all-clear for the one case it is written for.
    write_settings(home, settings_with(
        'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/a.py"'))
    result = run_check(home)
    check("--check reports a plugin-root command as unprobed, not as clean",
          "UNPROBED" in result.stdout)
    check("--check says why the plugin-root command could not be probed",
          "expands only in the plugin loader" in result.stdout)
    check("--check does not claim to have probed it",
          "probed 0 interpreter(s)" in result.stdout)

    # `py` is the standard Windows launcher -- the platform this whole change
    # exists for -- and its name is not Python-shaped, so `-c` cannot ask it
    # anything. It must still be NAMED: a row that leaves this check
    # unmentioned while the closing line says everything resolves is the
    # failure #3624 is a case of.
    write_settings(home, settings_with(f'py -3 "{present}"'))
    result = run_check(home)
    check("--check names a non-Python interpreter rather than dropping it",
          "NOT PY" in result.stdout and "py" in result.stdout)
    check("--check does not count a non-Python interpreter as probed",
          "probed 0 interpreter(s)" in result.stdout)

    # Each unprobeable row carries ITS OWN reason. `skipped` has two causes,
    # and asserting the plugin-loader one for a command that simply names no
    # script is the same "claim a cause nobody observed" error in miniature.
    write_settings(home, settings_with("python3 -c 'import sys'"))
    result = run_check(home)
    check("--check gives a scriptless command its own reason",
          "names no script" in result.stdout)
    check("--check does not blame the plugin loader for a scriptless command",
          "expands only in the plugin loader" not in result.stdout)

    # The distribution line counts ROWS against rows. Counting per-interpreter
    # buckets against `len(rows)` reported "3 of 10" on a healthy install,
    # because every hook sharing one `python3` spelling collapses to one
    # interpreter -- so a genuinely dropped row was invisible against the
    # baseline shortfall. This case registers several rows on ONE interpreter,
    # which is exactly what made the old line wrong.
    write_settings(home, settings_with(f'python3 "{present}"'))
    with open(home / "settings.json", encoding="utf-8") as fh:
        blob = json.load(fh)
    blob["hooks"]["PreToolUse"][0]["hooks"] *= 4
    (home / "settings.json").write_text(json.dumps(blob), encoding="utf-8")
    result = run_check(home)
    check("the distribution line counts rows, not interpreters",
          "4 registered command(s): 4 probeable" in result.stdout)
    check("several rows sharing one interpreter still probe it once",
          "probed 1 interpreter(s)" in result.stdout)

    # Two skipped rows on the SAME interpreter with DIFFERENT causes: keying
    # the bucket by interpreter alone kept the first row's reason and printed
    # it over the second.
    write_settings(home, settings_with(
        'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/a.py"'))
    with open(home / "settings.json", encoding="utf-8") as fh:
        blob = json.load(fh)
    blob["hooks"]["PreToolUse"][0]["hooks"].append(
        {"type": "command", "command": "python3 -c 'import sys'"})
    (home / "settings.json").write_text(json.dumps(blob), encoding="utf-8")
    result = run_check(home)
    check("two unprobeable rows on one interpreter each keep their own reason",
          "expands only in the plugin loader" in result.stdout
          and "names no script" in result.stdout)
    check("the distribution line counts both unprobeable rows",
          "2 registered command(s): 0 probeable, 2 unprobeable" in result.stdout)

with tempfile.TemporaryDirectory() as tmp:
    present = Path(tmp) / "hook.py"
    present.write_text("", encoding="utf-8")
    # A leading assignment is part of the command, not the name of it.
    check("interpreter_token skips a leading environment assignment",
          hp.interpreter_token('PYTHONPATH=/x python3 "/y/a.py"') == "python3")
    check("interpreter_token skips several leading assignments",
          hp.interpreter_token('A=1 B=2 python3 "/y/a.py"') == "python3")
    check("interpreter_token does not mistake a path containing = for one",
          hp.interpreter_token('/opt/a=b/python3 "/y/a.py"') == "/opt/a=b/python3")
    # TimeoutExpired IS a SubprocessError, so folding them would report an
    # interpreter that launched and hung as one that never launched.
    check("probe_interpreter separates a hang from a failure to launch",
          hp.probe_interpreter(sys.executable,
                               str(present), timeout=0.0) == "timeout")

# --- drifted copies (ai-config#3094) ------------------------------------------
# A registered copy of a repo hook whose bytes differ is a stale guard firing.
REPO_HOOK = INSTALLER.resolve().parent.parent / "hooks" / "no-push-without-self-review.py"
with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp) / "claude"
    copy = home / "hooks" / REPO_HOOK.name
    copy.parent.mkdir(parents=True)
    copy.write_bytes(REPO_HOOK.read_bytes() + b"# stale" + NL.encode())
    write_settings(home, settings_with(f'python3 "{copy}"'))
    result = run_check(home)
    check("--check exits non-zero over a drifted copy of a repo hook",
          result.returncode == 1)
    check("--check names the drifted copy and counts it",
          f"DRIFTED  {copy}" in result.stdout and "drifted=1" in result.stdout)
    copy.write_bytes(REPO_HOOK.read_bytes())
    result = run_check(home)
    check("an identical copy is not drifted",
          result.returncode == 0 and "drifted=0" in result.stdout)
    write_settings(home, settings_with(f'python3 "{REPO_HOOK}"'))
    result = run_check(home)
    check("the repo's own hook file is not a drifted copy",
          result.returncode == 0 and "drifted=0" in result.stdout)
    # This hook is on disk but not in hooks.json, so a settings entry for it is
    # a leftover that still fires (ai-config#7466).
    check("--check names a hook the manifest retired, without failing",
          result.returncode == 0 and f"RETIRED  {REPO_HOOK}" in result.stdout
          and "retired=1" in result.stdout)
    write_settings(home, settings_with(f'python3 "{copy}"'))
    result = run_check(home)
    check("a copy of a retired hook in the user hooks dir is retired too",
          f"RETIRED  {copy}" in result.stdout and "retired=1" in result.stdout)
    live = REPO_HOOK.parent / "no-tight-github-polling.py"
    write_settings(home, settings_with(f'python3 "{live}"'))
    result = run_check(home)
    check("a hook the manifest registers is not retired",
          result.returncode == 0 and "ok=1" in result.stdout
          and "retired=0" in result.stdout)
    other = home / "hooks" / "my-own-guard.py"
    other.write_text("import sys" + NL, encoding="utf-8")
    write_settings(home, settings_with(f'python3 "{other}"'))
    result = run_check(home)
    check("a script no repo hook shares a name with is not drifted or retired",
          result.returncode == 0 and "drifted=0 retired=0" in result.stdout)
    elsewhere = Path(tmp) / "project" / "hooks" / REPO_HOOK.name
    elsewhere.parent.mkdir(parents=True)
    elsewhere.write_text("import sys" + NL, encoding="utf-8")
    write_settings(home, settings_with(f'python3 "{elsewhere}"'))
    result = run_check(home)
    check("a same-named script outside the user hooks dir is not drifted or retired",
          result.returncode == 0 and "drifted=0 retired=0" in result.stdout)

# --- entries written before the UTF-8 flag (ai-config#5468) --------------------

with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp) / "claude"
    (home / "hooks").mkdir(parents=True)
    for source in (INSTALLER.parent.parent / "hooks").iterdir():
        if source.is_file():
            (home / "hooks" / source.name).write_bytes(source.read_bytes())
    env = dict(os.environ, CLAUDE_HOME=str(home), PYTHONIOENCODING="utf-8")

    def install(*args):
        return subprocess.run([sys.executable, str(INSTALLER), *args],
                              capture_output=True, text=True, env=env)

    write_settings(home, {})
    fresh = install("--fix")
    settings_path = home / "settings.json"
    current = settings_path.read_text(encoding="utf-8")
    check("a fresh --fix registers flagged commands",
          fresh.returncode == 0 and "python3 -X utf8" in current)
    settings_path.write_text(current.replace("python3 -X utf8 ", "python3 "),
                             encoding="utf-8")
    report = install()
    check("a run without --fix reports the unflagged entries",
          report.returncode == 1 and "OUTDATED" in report.stdout)
    upgraded = install("--fix")
    check("--fix adds the flag in place and registers nothing twice",
          upgraded.returncode == 0
          and settings_path.read_text(encoding="utf-8") == current)
    check("a second run finds nothing outdated",
          install().returncode == 0)

    # --- a timeout hooks.json has since raised (ai-config#7496) ---------------
    def timeouts(change):
        settings = json.loads(current)
        for groups in settings["hooks"].values():
            for group in groups:
                for hook in group["hooks"]:
                    change(hook)
        write_settings(home, settings)

    timeouts(lambda hook: hook.update(timeout=1))
    report = install()
    check("a run without --fix reports the shorter timeouts",
          report.returncode == 1 and "OUTDATED" in report.stdout)
    raised = install("--fix")
    check("--fix restores the shorter timeouts and changes nothing else",
          raised.returncode == 0
          and settings_path.read_text(encoding="utf-8") == current)
    timeouts(lambda hook: hook.update(timeout=999))
    longer = settings_path.read_text(encoding="utf-8")
    kept = install("--fix")
    check("a longer timeout is the user's own and stays",
          kept.returncode == 0 and "outdated=0" in kept.stdout
          and settings_path.read_text(encoding="utf-8") == longer)
    timeouts(lambda hook: hook.pop("timeout", None))
    check("an entry with no timeout stays", install().returncode == 0)
    timeouts(lambda hook: hook.update(timeout="3"))
    worded = install()
    check("a timeout that is not a number stays, and does not crash the run",
          worded.returncode == 0 and "outdated=0" in worded.stdout)

    # Another hook whose file name ends in a registered script's name.
    for runner in ("node", "python3"):
        def rename(hook):
            if "/flag-dispatch-over-uncommitted.py" in hook["command"]:
                hook.update(timeout=1,
                            command=f'{runner} "/proj/hooks/my-flag-dispatch-over-uncommitted.py"')
        timeouts(rename)
        foreign = settings_path.read_text(encoding="utf-8")
        ran = install("--fix")
        check(f"the {runner} case holds another hook with a short timeout",
              "my-flag-dispatch" in foreign)
        check(f"--fix leaves another hook run by {runner} alone",
              "Traceback" not in ran.stderr
              and settings_path.read_text(encoding="utf-8") == foreign)

    # The same hook in front of ours must not hide that ours is outdated.
    shadowed = json.loads(current)
    group, guard = next(
        (group, hook) for groups in shadowed["hooks"].values() for group in groups
        for hook in group["hooks"] if "/flag-dispatch-over-uncommitted.py" in hook["command"])
    first = {"type": "command", "timeout": 1,
             "command": 'node "/proj/hooks/my-flag-dispatch-over-uncommitted.py"'}
    group["hooks"].insert(0, first)
    right = json.dumps(shadowed, sort_keys=True)
    guard["timeout"] = 1
    write_settings(home, shadowed)
    check("another hook in front does not hide our short timeout",
          "outdated=1" in install().stdout)
    install("--fix")
    check("--fix raises ours and leaves the one in front",
          json.dumps(json.loads(settings_path.read_text(encoding="utf-8")),
                     sort_keys=True) == right)
    write_settings(home, json.loads(current))

    # --- an install from before name lists were merged (ai-config#7232) --------
    def bindings(settings):
        return sorted((g.get("matcher", ""), h["command"])
                      for g in settings["hooks"]["PreToolUse"] for h in g["hooks"])

    NAMES = "Write|Edit|NotebookEdit"
    merged = json.loads(current)
    groups = merged["hooks"]["PreToolUse"]
    wide = next(g for g in groups if g.get("matcher") == NAMES)
    guard = next(h for h in wide["hooks"] if "warn-raw-math-notation.py" in h["command"])
    mine = {"type": "command", "command": f'python3 "{home}/hooks/warn-raw-math-notation.py" --mine'}

    def narrow(tool, hooks):
        group = next((g for g in groups if g.get("matcher") == tool), None)
        if group is None:
            groups.append({"matcher": tool, "hooks": hooks})
        else:
            group["hooks"] += hooks

    narrow("Write", [dict(guard), mine])
    narrow("Edit", [dict(guard, command=guard["command"].replace("python3 -X utf8 ", "python3 "))])
    narrow("NotebookEdit", [dict(guard)])
    expected = sorted(bindings(json.loads(current)) + [("Write", mine["command"])])

    write_settings(home, merged)
    report = install()
    check("a run without --fix reports each doubled binding",
          report.returncode == 1 and report.stdout.count("DOUBLED") == 3)
    fixed = install("--fix")
    after = json.loads(settings_path.read_text(encoding="utf-8"))
    check("--fix removes the doubled bindings and keeps the user's own",
          fixed.returncode == 0 and bindings(after) == expected)
    check("--fix leaves no empty group", all(g["hooks"] for g in after["hooks"]["PreToolUse"]))

    wide["hooks"].remove(guard)
    write_settings(home, merged)
    fixed = install("--fix")
    after = json.loads(settings_path.read_text(encoding="utf-8"))
    check("one --fix moves an old install to the merged binding",
          fixed.returncode == 0 and bindings(after) == expected)
    check("a run after that finds nothing doubled", install().returncode == 0)

# --- which bindings count as doubled (ai-config#7232) -------------------------
spec = importlib.util.spec_from_file_location("install_hooks", INSTALLER)
ih = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ih)


def declare(matcher, **extra):
    return {"script": "x.py", "event": "PreToolUse", "matcher": matcher, **extra}


def doubled(groups, *entries):
    """The matchers reported when `groups` is a list of (matcher, hook) pairs."""
    settings = {"hooks": {"PreToolUse": [{"matcher": m, "hooks": [h]} for m, h in groups]}}
    return [g["matcher"] for g, _, _ in ih.superseded_bindings(settings, list(entries))]


WIDE = declare("Write|Edit")
OURS = {"type": "command", "command": ih.command_for(WIDE)}
check("the old entry is doubled once the merged one is registered",
      doubled([("Write", OURS), ("Write|Edit", OURS)], WIDE) == ["Write"])
check("nothing is doubled before the merged one is registered",
      doubled([("Write", OURS)], WIDE) == [])
for label, hook in {
        "the user's own variant": {**OURS, "command": OURS["command"] + " --mine"},
        "a copy narrowed by if": {**OURS, "if": "Write(*.qmd)"},
        "a disabled stub": {**OURS, "command": "true # x.py disabled"},
        "a path into another clone": {**OURS, "command": 'python3 "/nonexistent/hooks/x.py"'},
}.items():
    check(f"{label} in the merged group removes nothing",
          doubled([("Write", OURS), ("Write|Edit", hook)], WIDE) == [])
    check(f"{label} in the old group is kept",
          doubled([("Write", hook), ("Write|Edit", OURS)], WIDE) == [])
check("an old entry with a timeout since raised is still this script's own (ai-config#7496)",
      doubled([("Write", {**ih.hook_for(declare("Write|Edit", timeout=10)), "timeout": 5}),
               ("Write|Edit", ih.hook_for(declare("Write|Edit", timeout=10)))],
              declare("Write|Edit", timeout=10)) == ["Write"])
check("an old matcher the manifest still declares is kept",
      doubled([("Write", OURS), ("Write|Edit", OURS)], WIDE, declare("Write")) == [])
check("a group for another tool, a regex or no matcher is kept",
      doubled([(m, OURS) for m in ("Bash", "Write|Bash", "Wri.*", "", "Write|Edit")], WIDE) == [])
check("a hook two merged entries cover is reported once",
      doubled([("Write", OURS), ("Write|Edit", OURS), ("Write|Read", OURS)],
              WIDE, declare("Write|Read")) == ["Write"])

# --- a user's own copy is reported, and never doubled or removed --------------
TIMED = declare("Write|Edit", timeout=10)
WROTE = ih.hook_for(TIMED)
for label, edit in {"timeout": {"timeout": 600}, "async": {"async": True}}.items():
    check(f"an old entry whose {label} the user changed is kept",
          doubled([("Write", {**WROTE, **edit}), ("Write|Edit", WROTE)], TIMED) == [])
    check(f"a merged entry whose {label} the user changed removes nothing",
          doubled([("Write", WROTE), ("Write|Edit", {**WROTE, **edit})], TIMED) == [])


def copies(groups, *entries):
    """(matchers of the user's copies reported, tools only they cover)."""
    settings = {"hooks": {"PreToolUse": [{"matcher": m, "hooks": [h]} for m, h in groups]}}
    own, alone = ih.user_copies(settings, entries[0], list(entries))
    return [g["matcher"] for _, g, _ in own], sorted(alone)


EDITED = {**OURS, "command": OURS["command"] + " --mine"}
check("a user's copy alone on a tool is reported",
      copies([("Write", EDITED), ("Edit", OURS)], WIDE) == (["Write"], ["Write"]))
check("a user's copy beside ours does not hold the merged entry",
      copies([("Write", EDITED), ("Write", OURS)], WIDE) == (["Write"], []))
check("a user's copy in the merged group is reported beside old entries",
      copies([("Write|Edit", EDITED), ("Write", OURS)], WIDE)[0] == ["Write|Edit"])
check("a user's copy that replaces the merged entry is not reported",
      copies([("Write|Edit", EDITED)], WIDE)[0] == [])
check("this script's own entries are not a user's copy",
      copies([("Write", OURS), ("Edit", OURS)], WIDE) == ([], []))
check("an entry written for another binding of the script is not a user's copy",
      copies([("Write", {**OURS, "if": "Write(*.md)"})], WIDE,
             declare("Write", **{"if": "Write(*.md)"})) == ([], []))
check("a copy on another tool is not reported",
      copies([("Bash", EDITED), ("", EDITED)], WIDE) == ([], []))

with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp) / "claude"
    shutil.copytree(REPO_HOOK.parent, home / "hooks", ignore=shutil.ignore_patterns("test-*", "__pycache__"))
    settings_path = home / "settings.json"
    MATH = "warn-raw-math-notation.py"

    def upgrade(tools):
        """Install, swap the merged math binding for `tools`, and run --fix."""
        env = dict(os.environ, CLAUDE_HOME=str(home), PYTHONIOENCODING="utf-8")

        def run():
            return subprocess.run([sys.executable, str(INSTALLER), "--fix"], env=env,
                                  capture_output=True, text=True, encoding="utf-8")
        settings_path.unlink(missing_ok=True)
        run()
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        groups = settings["hooks"]["PreToolUse"]
        wide = next(g for g in groups if g.get("matcher") == "Write|Edit|NotebookEdit")
        guard = next(h for h in wide["hooks"] if MATH in h["command"])
        wide["hooks"].remove(guard)
        groups += [{"matcher": tool, "hooks": [{**guard, **edit}]}
                   for tool, edit in tools.items()]
        settings_path.write_text(json.dumps(settings), encoding="utf-8")
        result = run()
        return result, json.loads(settings_path.read_text(encoding="utf-8")) == settings

    result, same = upgrade({"Write": {"if": "Write(*.qmd)"}, "Edit": {}, "NotebookEdit": {}})
    check("--fix leaves a narrowed copy and its siblings alone, and says so",
          same and result.returncode == 0 and "KEPT" in result.stdout
          and "is not added" in result.stdout)
    result, same = upgrade(dict.fromkeys(("Write", "Edit", "NotebookEdit"), {"timeout": 1}))
    check("--fix merges narrow entries that also have an older, shorter timeout",
          not same and result.returncode == 0 and "KEPT" not in result.stdout)
    result, same = upgrade({"Write": {"if": "Write(*.qmd)"}})
    check("--fix names the tools a held entry leaves bare, and exits 1",
          same and result.returncode == 1 and "nothing covers Edit, NotebookEdit" in result.stdout)

# --- --fix refuses while an ai-config plugin is enabled (ai-config#3145) ------
def run_fix(home, *extra):
    env = dict(os.environ, CLAUDE_HOME=str(home), PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, str(INSTALLER), "--fix", *extra],
                          capture_output=True, text=True, env=env)


with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp) / "claude"
    plugin_settings = {"enabledPlugins": {"ai-config@Morrison-Lab": True}}
    write_settings(home, plugin_settings)
    before = (home / "settings.json").read_bytes()
    result = run_fix(home)
    check("--fix exits non-zero while an ai-config plugin is enabled",
          result.returncode != 0 and "REFUSING" in result.stdout)
    check("--fix writes nothing when it refuses",
          (home / "settings.json").read_bytes() == before
          and not list(home.glob("settings.json.bak-*")))
    # Negative control: the override must reach the write path, or the refusal
    # above is indistinguishable from a script that always exits early.
    result = run_fix(home, "--force")
    check("--fix --force proceeds past the plugin check",
          "REFUSING" not in result.stdout and "backed up" in result.stdout)

# --- a hook list that cannot be read is named, with no traceback ---------------
with tempfile.TemporaryDirectory() as tmp:
    copy = Path(tmp)
    shutil.copytree(SCRIPTS / "lib", copy / "scripts" / "lib",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(INSTALLER, copy / "scripts")
    (copy / "hooks").mkdir()
    (copy / "hooks" / "hooks.json").write_text('{"hooks": {"Stop": []}}', encoding="utf-8")
    for name, text in (("run-all.json", "[]"), ("hooks.json", "{")):
        (copy / "hooks" / name).write_text(text, encoding="utf-8")
        result = subprocess.run([sys.executable, str(copy / "scripts" / INSTALLER.name)],
                                capture_output=True, text=True, encoding="utf-8",
                                env=dict(os.environ, CLAUDE_HOME=tmp))
        check(f"a malformed {name} ends with FATAL and no traceback",
              result.returncode == 1 and result.stderr.startswith("FATAL: the hook list"))

print(NL + f"{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
