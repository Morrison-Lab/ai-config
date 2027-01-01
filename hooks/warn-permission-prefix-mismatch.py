#!/usr/bin/env python3
"""PreToolUse warn-only guard: a git global option likely defeats an allow-rule prefix.

Claude Code appears to match a `Bash(<prefix>:*)` allow rule against the
literal start of the command (one observation, cause not isolated). `ALLOW_UNREVIEWED_PUSH=1 git -C /repo push` does not start
with `ALLOW_UNREVIEWED_PUSH=1 git push`, so the rule the user already has most likely
does not cover it, the auto-mode classifier may deny the override, and the agent asks
the user for a rule that exists (measured 2026-10-07, Morrison-Lab/mlr;
memories/claude-code-hooks.md, "A `git -C` probably defeats a permission
allow-rule's prefix match (one observation)").

Trigger: the command starts with one or more `VAR=val` assignments, then
`git`, then at least one global option (`-C <path>`, `-c k=v`, `--git-dir`,
`--work-tree`, `--no-pager`, ...) before the subcommand.
The env-assignment requirement is a deliberate narrowing (the override-push
shape that was measured); plain `git -C /r push` is left alone.
Check: no allow rule in the user/project settings matches the command as
written, but one would match it with the global options removed.
Output: additionalContext (plus systemMessage outside Antigravity) suggesting
the cwd form. Never blocks. Fails open on any trouble.

Limits (silent, never a false warning): only `Bash(<prefix>:*)` and
`Bash(<prefix> *)` rules are read; exact-match and deny/ask rules are not.
Prefixes are shell-split, so quoted assignment values compare as one token.

Test hook: WARN_PREFIX_SETTINGS_FILES (os.pathsep-separated) replaces the
default settings-file search.
"""
import glob
import itertools
import json
import os
import re
import shlex
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.realpath(__file__))), "scripts", "lib"))
try:
    from shellcmd import GIT_VALUE_OPTS, shell_tokens
except Exception as exc:
    print(f"warn-permission-prefix-mismatch: cannot load scripts/lib/shellcmd.py "
          f"({exc}); nothing is checked", file=sys.stderr)
    shell_tokens = None

_ASSIGN = re.compile(r"\A[A-Za-z_][A-Za-z0-9_]*=")
_FLAG_OPTS = {"--no-pager", "-P", "-p", "--paginate", "--bare",
              "--no-replace-objects", "--literal-pathspecs",
              "--no-optional-locks", "--no-lazy-fetch"}
_RULE = re.compile(r"\ABash\((.*?)(?::\*| \*)\)\Z", re.DOTALL)

NOTE = (
    "Permission-rule prefix mismatch (likely cause, not proven): `{orig}` "
    "carries a git global option before the subcommand, so it does not "
    "start with the prefix of the allow rule `Bash({rule}:*)` in {src}, "
    "which the option-free form does match. Allow rules appear to match the "
    "literal command prefix, so this command may "
    "prompt or be classifier-denied although the rule exists. {remedy}"
)

# Only `-C <dir>` has a behavior-preserving rewrite (run from <dir>);
# dropping `-c`, `--git-dir` and the rest changes what git does.
REMEDY_C = ("Drop `-C <dir>` so the command starts with `{rule}`, and run it "
            "with <dir> as the cwd, instead of asking the user to add a rule.")
REMEDY_OTHER = ("Dropping this option would change what git does, so do not "
                "just delete it: keep the command as-is and expect a prompt, "
                "or confirm with the user that the rule should cover it.")


def parse(toks):
    """Return (assignments, option_tokens, rest) or None if not the shape."""
    i = 0
    while i < len(toks) and _ASSIGN.match(toks[i]):
        i += 1
    if i == 0 or i >= len(toks) or toks[i] != "git":
        return None
    assigns, j = toks[:i], i + 1
    start = j
    while j < len(toks) and toks[j].startswith("-"):
        t = toks[j]
        if t in GIT_VALUE_OPTS:
            j += 2
        elif t in _FLAG_OPTS or re.match(
                r"\A(--git-dir|--work-tree|--namespace|--exec-path|"
                r"--config-env)=", t):
            j += 1
        else:
            return None  # unknown option: do not guess
    if j == start or j >= len(toks):
        return None
    return assigns, toks[start:j], toks[j:]


def settings_files():
    override = os.environ.get("WARN_PREFIX_SETTINGS_FILES")
    if override is not None:
        return [p for p in override.split(os.pathsep) if p]
    home = os.path.expanduser("~/.claude")
    files = [os.path.join(home, "settings.json"),
             os.path.join(home, "settings.local.json")]
    files += sorted(glob.glob(os.path.join(os.getcwd(), ".claude",
                                           "settings*.json")))
    return files


def allow_prefixes():
    out = []
    for path in settings_files():
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            allow = data.get("permissions", {}).get("allow", [])
        except Exception:
            continue
        for rule in allow if isinstance(allow, list) else []:
            m = _RULE.match(rule) if isinstance(rule, str) else None
            if m:
                out.append((m.group(1), path))
    return out


def matches(prefix, toks):
    try:
        ptoks = shlex.split(prefix)
    except ValueError:
        return False
    return bool(ptoks) and toks[:len(ptoks)] == ptoks


def find_mismatch(command):
    toks = shell_tokens(command) if shell_tokens else None
    # A blank line or a comment before the command leaves only `;` tokens.
    parsed = parse(list(itertools.dropwhile(lambda t: not t.strip(";"), toks or [])))
    if not parsed:
        return None
    assigns, opts, rest = parsed
    full = assigns + ["git"] + opts + rest
    stripped = assigns + ["git"] + rest
    rules = allow_prefixes()
    if any(matches(p, full) for p, _ in rules):
        return None
    for prefix, src in rules:
        if matches(prefix, stripped):
            # exactly one `-C <dir>`: repeated -C composes paths, so there
            # is no single directory to run from
            only_c = len(opts) == 2 and opts[0] == "-C"
            remedy = REMEDY_C if only_c else REMEDY_OTHER
            return {"orig": shlex.join(full[:len(assigns) + 1 + len(opts)]),
                    "rule": prefix, "src": src, "only_c": only_c,
                    "remedy": remedy.format(rule=prefix)}
    return None


def main():
    try:
        payload = json.load(sys.stdin)
        if payload.get("tool_name") not in ("Bash", "bash"):
            return 0
        command = (payload.get("tool_input") or {}).get("command")
        if not isinstance(command, str):
            return 0
        hit = find_mismatch(command)
    except Exception as exc:  # fail open
        print(f"warn-permission-prefix-mismatch: skipped ({exc})",
              file=sys.stderr)
        return 0
    if not hit:
        return 0
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                  "additionalContext": NOTE.format(**hit)}}
    if not os.environ.get("ANTIGRAVITY_AGENT"):
        out["systemMessage"] = (
            f"Allow rule `Bash({hit['rule']}:*)` likely will not match this "
            "command because of the git global option. " + (
                "Run it from the -C directory without `-C`."
                if hit["only_c"] else
                "Dropping the option would change what git does."))
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
