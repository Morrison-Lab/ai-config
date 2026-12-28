#!/usr/bin/env python3
"""Test the warn-generated-file-stale guard.

Builds a throwaway git repo carrying a fake source/generated pair and a
generator with a --check mode, so the test exercises the real subprocess and
diff paths rather than a mocked stand-in.

Run: python3 hooks/test-warn-generated-file-stale.py hooks/warn-generated-file-stale.py
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

HOOK = os.path.realpath(sys.argv[1])

GENERATOR = '''#!/usr/bin/env python3
import sys
src = open("src/in.json").read()
out = open("out.json").read() if __import__("os").path.exists("out.json") else ""
if "--check" in sys.argv:
    sys.exit(0 if src == out else 1)
open("out.json", "w").write(src)
'''


def build_repo(source_edited, regenerated, only_output_edited=False, no_generator=False):
    d = tempfile.mkdtemp()
    run = lambda *a: subprocess.run(a, cwd=d, capture_output=True)
    run("git", "init", "-q", "-b", "main")
    run("git", "config", "user.email", "t@example.com")
    run("git", "config", "user.name", "t")
    os.makedirs(os.path.join(d, "scripts"), exist_ok=True)
    os.makedirs(os.path.join(d, "src"), exist_ok=True)
    if not no_generator:
        with open(os.path.join(d, "scripts", "gen.py"), "w", encoding="utf-8") as fh:
            fh.write(GENERATOR)
    for name in (os.path.join("src", "in.json"), "out.json"):
        with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
            fh.write('{"a": 1}')
    run("git", "add", "-A")
    run("git", "commit", "-qm", "base")
    run("git", "branch", "-q", "feature")
    run("git", "checkout", "-q", "feature")
    if only_output_edited:
        # The generated file drifts without its source being touched, so
        # --check fails while this push changes nothing that caused it.
        with open(os.path.join(d, "out.json"), "w", encoding="utf-8") as fh:
            fh.write('{"a": 99}')
        run("git", "add", "-A")
        run("git", "commit", "-qm", "drift")
        return d
    if source_edited:
        with open(os.path.join(d, "src", "in.json"), "w", encoding="utf-8") as fh:
            fh.write('{"a": 2}')
        if regenerated:
            with open(os.path.join(d, "out.json"), "w", encoding="utf-8") as fh:
                fh.write('{"a": 2}')
        run("git", "add", "-A")
        run("git", "commit", "-qm", "edit")
    return d


def warned(d, command):
    # The copy runs outside the repo, so point it at scripts/lib for the
    # agent_notice import (ai-config#4796).
    env = dict(os.environ, PYTHONPATH=os.path.join(
        os.path.dirname(os.path.dirname(os.path.realpath(HOOK))), "scripts", "lib"))
    patched = open(HOOK, encoding="utf-8").read().replace(
        "GENERATED = [\n",
        'GENERATED = [\n    (r"src/.*", [sys.executable, "scripts/gen.py", "--check"]),\n',
    ).replace('"origin/HEAD", "origin/main"', '"main", "main"'
    ).replace('"@{upstream}", ', '')
    hook_copy = os.path.join(d, "hook.py")
    with open(hook_copy, "w", encoding="utf-8") as fh:
        fh.write(patched)
    out = subprocess.run(
        [sys.executable, hook_copy],
        input=json.dumps({"tool_input": {"command": command}}),
        capture_output=True, text=True, cwd=d, env=env,
    ).stdout
    if not out.strip():
        return False
    # The warning reaches the agent through additionalContext (ai-config#4796).
    data = json.loads(out)
    return bool((data.get("hookSpecificOutput") or {}).get("additionalContext"))


CASES = [
    (True, False, "git push", True, "source edited, generator not run -> warns"),
    (True, True, "git push", False, "source edited and regenerated -> silent"),
    (False, False, "git push", False, "source untouched -> silent"),
    (True, False, "git status", False, "not a push -> silent"),
    # Without the "is this push's diff touching the source" check, the
    # hook would warn here about drift the push did not cause.
    ("only-output", False, "git push", False,
     "generated file stale but source untouched by this push -> silent"),
    # This plugin's hooks run in EVERY repo. A repo with a file at the same
    # path but no such generator must not be told to run one.
    ("no-generator", False, "git push", False,
     "source edited but the generator does not exist -> silent"),
]


def main():
    passes = failures = 0
    for edited, regen, cmd, expected, label in CASES:
        if edited == "only-output":
            d = build_repo(False, False, only_output_edited=True)
        elif edited == "no-generator":
            d = build_repo(True, False, no_generator=True)
        else:
            d = build_repo(edited, regen)
        got = warned(d, cmd)
        if got == expected:
            print(f"PASS: {label}")
            passes += 1
        else:
            print(f"FAIL: {label} (expected warn={expected}, got {got})")
            failures += 1
    # The live entry must name a generator that exists and the files it reads.
    root = os.path.dirname(os.path.dirname(HOOK))
    spec = importlib.util.spec_from_file_location("stale_hook", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sources, argv = module.GENERATED[0]
    live = [(argv[1], os.path.isfile(os.path.join(root, argv[1])), True)] + [
        (path, bool(re.fullmatch(sources, path)), want) for path, want in (
            ("skills/ums/SKILL.md", True), ("shared/workflow/ardi.md", True),
            (".gitmodules", True), ("skills/ums/references/x.md", False),
            ("shared/workflow/ardi.cases.md", False), ("shared/x.rationale.md", False),
            ("docs/topic-map.md", False))]
    for path, got, want in live:
        print(f"{'PASS' if got == want else 'FAIL'}: live entry, {path}: {want}")
        failures += got != want
        passes += got == want
    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
