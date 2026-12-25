#!/usr/bin/env python3
"""PreToolUse: warn when math in a GitHub post uses a macro GitHub refuses.

GitHub renders math from a list of allowed macros. One macro that is not on
the list replaces the whole formula with "The following macros are not
allowed: operatorname". Measured 2026-09-08 on UCD-SERG/serocalculator#679 and
#687, where the notation had been copied from a Quarto macro (ai-config#3366).

Reads the body of an issue, pull request, comment or review, posted with `gh`
or a GitHub MCP tool, and looks only inside math: `$...$`, `$$...$$`,
GitHub's backticked inline form, and a fenced `math` block. Other code is
skipped, so a post that explains this rule passes.

REFUSED holds only macros seen to fail. GitHub publishes no list, so add a
name after you see it fail, never from a guess.

Why not deny: a deny would misfire once GitHub changes its list; see ai-config#3366.
The list is unpublished, and the one measurement here has a date.

A body this cannot read passes. Fails open on any parse trouble.

Writer rule: skills/use-math-macros/SKILL.md, "Math in a GitHub post".
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))

REFUSED = re.compile(r"\\operatorname(?![A-Za-z])")
FENCE_LINE = re.compile(r"[ \t]*(`{3,}|~{3,})([^`]*)$")
BACKTICKED = re.compile(r"\$`([^`\n]+)`\$")

MCP_POST = re.compile(r"^mcp__github__(?:issue_write|create_issue|update_issue"
                      r"|create_pull_request|update_pull_request)$")
GH_WRITE = {("issue", "create"), ("issue", "edit"), ("pr", "create"), ("pr", "edit")}
API_WRITE = re.compile(r"(?:^|/)repos/[^/]+/[^/]+/(?:pulls|issues)(?:/\d+)?/?$")


def split_fences(body):
    """The text of each `math` fence, and the body with every fence left out."""
    math, prose, run, is_math = [], [], None, False
    for line in body.splitlines():
        mark = FENCE_LINE.match(line)
        if run is None and mark:
            run, is_math = mark[1], mark[2].strip() == "math"
            if is_math:
                math.append("")
        elif run is None:
            prose.append(line)
        elif mark and mark[1].startswith(run) and not mark[2].strip():
            run = None
        elif is_math:
            math[-1] += line + "\n"
    return math, "\n".join(prose)


def math_in(body):
    """Each piece of math in a GitHub body, code left out."""
    from fences import (CODE_SPAN_RE, DISPLAY_MATH_RE, INLINE_MATH_RE, strip_code,
                        strip_display_math)
    math, prose = split_fences(body)
    yield from math
    # A longer run of backticks around the dollar signs makes them code.
    single = {span.start() for span in CODE_SPAN_RE.finditer(prose) if span[1] == "`"}
    yield from (hit[1] for hit in BACKTICKED.finditer(prose) if hit.start() + 1 in single)
    prose = strip_code(BACKTICKED.sub(" ", prose))
    yield from DISPLAY_MATH_RE.findall(prose)
    yield from INLINE_MATH_RE.findall(strip_display_math(prose))


def bodies_of(payload):
    """Each body the call would post to GitHub."""
    from sibling import load_sibling
    from tool_names import is_shell_tool, shell_command, standard_github_name
    posts = load_sibling(__file__, "no-unlinked-style-guide-citation.py")
    tool_input = payload.get("tool_input")
    if posts is None or not isinstance(tool_input, dict):
        return []
    tool = str(payload.get("tool_name") or "")
    if is_shell_tool(tool):
        return posts.bash_bodies(shell_command(tool_input),
                                 str(payload.get("cwd") or os.getcwd()),
                                 more_verbs=GH_WRITE, more_paths=API_WRITE)
    name = standard_github_name(tool) or tool
    if MCP_POST.match(name) or posts.MCP_TOOL.match(name):
        return list(posts.strings(tool_input))
    return []


def main() -> int:
    try:
        spans = [span.strip() for body in bodies_of(json.load(sys.stdin))
                 for span in math_in(body) if REFUSED.search(span)]
    except Exception as exc:
        print(f"warn-github-math-macro: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    if spans:
        json.dump({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": (
                "[hook: warn-github-math-macro] GitHub does not allow `\\operatorname` in math, and one "
                "such macro replaces the whole formula with an error (measured 2026-09-08):\n\n"
                f"    {spans[0][:200]}\n\n"
                "Write the name plainly, `p(...)`, or with `\\text{...}`. Then look at the page in a "
                "browser: the error is drawn there and is not in the served HTML. (ai-config#3366)")}},
            sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
