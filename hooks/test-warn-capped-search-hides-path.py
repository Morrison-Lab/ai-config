#!/usr/bin/env python3
"""Tests for hooks/warn-capped-search-hides-path.py (ai-config#4804).

Run: python3 hooks/test-warn-capped-search-hides-path.py [hooks/warn-capped-search-hides-path.py]
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "warn-capped-search-hides-path.py")


def lines(prefix, count):
    return "".join(f"{prefix}{n}: hit\n" for n in range(1, count + 1))


YML = lines("origin/main:_quarto-website.yml:", 20)
SHARED = lines("shared/a.md:", 5)
# (command, its output, the paths the note must name as not shown); the shown path
# is `shared`, `_quarto-website.yml` or `a.md`, by the output.
WARN = [
    # The 2026-10-28 command.
    (r"git grep -niE '\bmodule[s]? ?[0-9]' origin/main -- chapters _quarto-website.yml | head -20",
     YML, "chapters"),
    # The 2026-09-18 command, with a smaller cap.
    ('grep -rn "x" shared/ memories/ skills/mwc/SKILL.md | head -5', SHARED,
     "memories, skills/mwc/SKILL.md"),
    ("git grep -n x HEAD~1 -- shared skills | head -5",
     lines("HEAD~1:shared/a.md:", 5), "skills"),
    ("git grep -n x HEAD^ -- shared skills | head -5",
     lines("HEAD^:shared/a.md:", 5), "skills"),
    ("git grep -n x -- shared skills ':!shared/old' | head -5", SHARED, "skills"),
    ("grep -rn x shared memories | head --lines 5", SHARED, "memories"),
    ("grep -rn x shared memories | head -5 2>/dev/null", SHARED, "memories"),
    ("grep --recursive --line-number x shared memories | head -5", SHARED, "memories"),
    ("grep -rn --include='*.md' x shared memories | head -5", SHARED, "memories"),
    ("grep -rn --regexp x shared memories | head -5", SHARED, "memories"),
    ("grep -rn -e x -- shared memories | head -5", SHARED, "memories"),
    ("grep -rn x shared memories | head -n 5", SHARED, "memories"),
    ("grep -rn x shared memories | head -n5", SHARED, "memories"),
    ("grep -rn x shared memories | head --lines=5", SHARED, "memories"),
    ("grep -rn x shared memories | head", lines("shared/a.md:", 10), "memories"),
    ("cd repo && grep -rn x shared memories | head -5", SHARED, "memories"),
    ("grep -rn x shared memories 2>/dev/null | head -5", SHARED, "memories"),
    ("grep -rn x shared memories | grep -v y | head -5", SHARED, "memories"),
    ("grep -rn -e x shared memories | head -5", SHARED, "memories"),
    ("grep -rnA 2 x shared memories | head -5", SHARED, "memories"),
    ("grep -rn x ./shared ./memories | head -5", lines("./shared/a.md:", 5), "memories"),
    ("grep -rn -- x shared memories | head -5", SHARED, "memories"),
    ("rg -n x shared memories | head -5", SHARED, "memories"),
    ("rg -t py x shared memories | head -5", SHARED, "memories"),
    ("rg -M 80 x shared memories | head -5", SHARED, "memories"),
    ("grep -nE x shared/a.md memories/b.md | head -5", SHARED, "memories/b.md"),
    ("grep -nr x shared memories | head -5", SHARED, "memories"),
    ("git grep -n x shared skills | head -5", SHARED, "skills"),
    ("git -C repo grep -n x -- shared skills | head -5", SHARED, "skills"),
    ("grep -n x a.md b.md | head -5", lines("a.md:", 5), "b.md"),
    ("grep -nC 9 x a.md b.md | head -5", "".join(f"a.md-{n}-y\n" for n in range(1, 6)), "b.md"),
    ("rg -n -L x shared memories | head -5", SHARED, "memories"),
    # A folder whose name starts with another one's name.
    ("grep -rn x shared-old shared | head -5", lines("shared-old/a.md:", 5), "shared"),
    # A sort can put a path that was read first after the others.
    ("grep -rn x memories shared | sort -r | head -5", SHARED, "memories"),
    # `rg` reads several paths at once.
    ("rg -n x memories shared | head -5", SHARED, "memories"),
]
QUIET = [
    ("grep -rn x shared memories | head -20", SHARED),  # not cut
    ("grep -rn x shared memories | head -2", "shared/a.md:1: x\nmemories/b.md:1: x\n"),
    ("grep -rn x shared | head -5", SHARED),
    # `memories` was searched to its end before `shared` began.
    ("grep -rn x memories shared | head -5", SHARED),
    ("git grep -n x -- shared memories | head -5", SHARED),
    ("grep -rn x shared memories | head -1", lines("shared/a.md:", 1)),
    ("git grep -n x -- shared ':!shared/old' | head -5", SHARED),
    # The word after an unlisted long option can be its value.
    ("rg --type py x shared | head -5", SHARED),
    ("rg -E utf8 x shared | head -5", SHARED),
    ("rg -r new x shared | head -5", SHARED),
    ("grep -rn --exclude-dir old x shared | head -5", SHARED),
    ("grep -rn x . | head -5", lines("./shared/a.md:", 5)),
    ("grep -rln x shared memories | head -5", SHARED),
    ("grep -rc x shared memories | head -5", SHARED),
    ("rg --files-with-matches x shared memories | head -5", SHARED),
    ("grep -rn x shared memories", SHARED),
    ("grep -rn x shared memories | tail -5", SHARED),
    ("grep -rn x shared memories | head -c 5", SHARED),
    ("grep -rnh x shared memories | head -5", lines("", 5)),  # no file names to read
    ("grep -rn x shared mem* | head -5", SHARED),
    ('grep -rn x shared "$dir" | head -5', SHARED),
    ("grep -rn x shared memories | head -5; echo end", SHARED),
    ("grep -rn 'x memories' shared | head -5", SHARED),
    ("grep -rn -e x -e memories shared | head -5", SHARED),
    ("ls shared memories | head -5", SHARED),
    ("git log --oneline -- shared memories | head -5", SHARED),
    ("grep -rn 'x shared memories | head -5", SHARED),  # an open quote does not parse
]


def run(payload):
    """`(exit status, stdout, stderr)` of the hook on PAYLOAD."""
    done = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                          capture_output=True, encoding="utf-8", check=False)
    return done.returncode, done.stdout, done.stderr


def call(command, output, tool="Bash"):
    return run({"tool_name": tool, "tool_input": {"command": command},
                "tool_response": {"stdout": output, "stderr": ""}})


def main():
    results = []

    def check(name, passed):
        results.append(passed)
        if not passed:
            print(f"FAIL: {name}")

    for command, output, missing in WARN:
        status, out, err = call(command, output)
        names = ("shared-old", "shared", "_quarto-website.yml", "a.md")
        shown = next(name for name in names if name in output)
        shown = "shared/a.md" if " shared/a.md " in command else shown
        want = f"The lines come from {shown}, and none come from {missing}. "
        check(f"warn {command!r} {out} {err}", status == 0 and want in out)
    for command, output in QUIET:
        check(f"quiet {command!r}", call(command, output) == (0, "", ""))
    command, output, _missing = WARN[0]
    text = run({"tool_name": "Bash", "tool_input": {"command": command},
                "tool_response": output})[1]
    check("a response that is plain text is read", "chapters" in text)
    check("other tools are not", call(command, output, "Grep") == (0, "", ""))
    check("a call with no output is quiet", run(
        {"tool_name": "Bash", "tool_input": {"command": command}}) == (0, "", ""))
    status, out, err = run([])
    check("trouble says so and prints nothing else",
          status == 0 and out == "" and "not checking" in err)
    print(f"{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
