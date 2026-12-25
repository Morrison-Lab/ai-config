#!/usr/bin/env python3
"""PreToolUse guard: warn on a non-global in-place `perl`/`sed` substitution.

## The incident

Mutation-testing deliberately breaks a construct, then confirms the test that
should defend it turns red -- see `shared/workflow/algorithmatize-checks.md`.
Four measured instances, 2026-08-21, where the MUTATION itself silently
failed to apply to the intended construct, and the still-green test then
read as "the mutation survived, my test is weak" or worse "verified":

  1. `perl -0pi -e 's/OLD/NEW/'` -- non-global -- rewrote the FIRST
     occurrence of the string. That string also appeared in a nearby prose
     comment, so the comment changed and the code did not. A `diff -q`
     guard confirmed the file changed, and that was not enough to catch it.
  2. A `python3 -c` replace whose target string had 4 occurrences; an
     `assert count == 1` aborted, and the mutation silently never ran inside
     a loop that continued past the failure. A different bug shape -- see
     "What this deliberately does NOT match" below.
  3. A property enforced by TWO regexes; mutating one left the other still
     enforcing it.
  4. Same shape as 1, again.

## The check

`sed -i` and `perl -i` (any bundled form: `-pi`, `-0pi`, `-i.bak`, ...)
against an `s<delim>PATTERN<delim>REPLACEMENT<delim>FLAGS` expression whose
FLAGS carry no `g` and no digit -- the shape that changes only the first
occurrence, silently, with no error and no indication anything was skipped.

## Why this warns rather than blocks

A non-global substitution is frequently exactly what is wanted -- fixing one
known instance, or a numeric `N` flag targeting a specific occurrence on
purpose. This hook cannot tell "I meant only the first occurrence" from "I
forgot the `g`", so it only ever adds context, per README's "A hook that
misfires is worse than a missing one" -- no `permissionDecision`, ever.

## What this deliberately does NOT match, and why

  - A substitution carrying the `g` flag (already global).
  - A substitution carrying a digit flag (`s/a/b/2`) -- that targets a
    specific occurrence on purpose, and warning "only the first occurrence
    changed" would be a FALSE claim about what the command does.
  - Any command with no `-i`/`--in-place` -- a read-only scan piping to
    stdout is common and safe; this hook only cares about a WRITE.
  - `git` and every other non-`perl`/`sed` command. The leading command
    word of each shell segment must itself be `perl` or `sed`, so a
    `git commit` or `gh pr comment` whose message happens to mention
    `s/a/b/` stays silent -- the same false-positive shape
    `require-gh-repo-flag.py` avoids for `gh`.
  - A Python `str.replace(a, b)` with no `count` argument. Left out
    deliberately, and not merely because it is hard to detect cleanly:
    Python's `.replace()` with no `count` already replaces ALL occurrences
    by default, the OPPOSITE of the perl/sed bug this hook exists for.
    Incident 2 above was a different failure entirely (a swallowed
    assertion inside a loop), which no non-global-substitution check would
    catch. Warning about `.replace()` under this hook's own rationale would
    be a false claim, so it stays out rather than being force-fit in.
  - A bundled perl short-flag cluster that is actually an argument-taking
    flag with an attached value, e.g. `-Ilib` (`-I`, include path) or
    `-e'...'`/`-Fpattern`. Perl's `-i` (in-place) is recognized only among
    the no-argument flag letters `{0, n, p, i}` in a bundled short cluster
    (optionally followed by a `.SUFFIX` backup extension), which covers the
    common one-liner shapes (`-pi`, `-0pi`, `-npi`, `-i.bak`, ...) without
    mistaking a lowercase `i` inside an unrelated argument (`-Ilib`,
    `lib` itself carries an `i`) for the flag.

## What it reaches through

A `sed -i` run by `find -exec` (`-execdir`, `-ok`, `-okdir`) or by `xargs`
is judged like a bare one (ai-config#1912), since a bulk in-place edit is
where a non-global substitution does the most damage.  Other wrappers
(`parallel`, `watch`, ...) are still not followed: each has its own argument
shape, and a warn-only hook that over-reaches gets switched off.

Fails OPEN on any parse trouble, same as every guard here.
"""
import json
import os
import re
import sys


ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
LEAD_WORDS = {"then", "do", "else", "!", "time", "sudo", "command", "exec",
              "nohup", "env"}



try:
    _LIB = os.path.join(os.path.dirname(os.path.dirname(
        os.path.realpath(__file__))), "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from shellcmd import simple_commands as _simple_commands
    from shellcmd import shell_c_expansions
except Exception as _exc:  # broken install: degrade, never block
    print(f"warn-nonglobal-substitution: cannot load "
          f"scripts/lib/shellcmd.py ({_exc}); "
          "no command will be checked", file=sys.stderr)

    def _simple_commands(_cmd):
        """Parse nothing when the shared splitter is missing."""
        return None

    def shell_c_expansions(command):
        """No shell -c descent when the shared module is missing."""
        return [command]


# Perl's -i (in-place), bundled only among these NO-ARGUMENT flag letters, so
# an argument-taking flag's ATTACHED value (`-Ilib`, `-e'...'`) is never
# mistaken for the flag itself. See "What this deliberately does NOT match".
# `-0` takes an optional OCTAL argument attached to it (`-0777` is the
# standard slurp-mode idiom), so a digit run after a `0` belongs to that
# flag rather than being a separate letter. Accepting only a bare `0`
# missed `perl -0777pi -e 's/a/b/'` entirely -- slurp mode plus a
# non-global substitution being the worst-case form of the bug this hook
# exists to catch.
# regex-safe[19122e27]: worst case 100k-char flag token of 0s 0.001s vs hook timeout 20s; was exponential, >20s at 1k (ai-config#3989)
_PERL_INPLACE_CLUSTER = re.compile(
    r"^-(?:[np]|0[0-7]*(?![0-7]))*i(?:[npi]|0[0-7]*(?![0-7]))*(\.\S*)?$"
)

# sed's -i, optionally bundled with -n (quiet). BSD sed's mandatory backup-
# extension argument, when given as a separate empty-string token
# (`sed -i '' ...`), needs no special handling here -- the bare `-i` token
# alone already carries the flag.
_SED_INPLACE_CLUSTER = re.compile(r"^-[n]*i[n]*(\.\S*)?$")
_SED_INPLACE_LONG = re.compile(r"^--in-place(=.*)?$")


def _has_inplace_flag(cmd_word, args):
    if cmd_word == "perl":
        return any(_PERL_INPLACE_CLUSTER.match(a) for a in args)
    if cmd_word == "sed":
        return any(_SED_INPLACE_CLUSTER.match(a) or _SED_INPLACE_LONG.match(a)
                    for a in args)
    return False


# Common substitution delimiters. `/` covers the vast majority of real
# one-liners; the rest are the other conventional choices (used to avoid
# escaping a literal `/`, e.g. in a path). Deliberately NOT exhaustive --
# under-matching an exotic delimiter is far cheaper than a false positive.
_DELIMS = "/|#,~^!@"
# The two alternatives below must stay DISJOINT. Written as
# `(?:\\.|(?!(?P=delim)).)*`, a backslash matches either branch -- once as
# `\\.` and once as the any-character branch -- so an unterminated
# substitution with a run of backslashes backtracks exponentially. Measured
# 2026-08-21 on the ambiguous form: 0.004s at 22 backslashes, 0.049s at 26,
# 0.357s at 30, and no completion in 120s at 50,000. Excluding the backslash
# from the second branch removes the ambiguity and makes it linear.
#
# The lookahead stays keyed to the ACTUAL delimiter rather than excluding
# every delimiter character. `s/a#b/c/` is a real substitution whose pattern
# contains a `#`, and a blanket `[^` + _DELIMS + `\\]` would stop matching it.
# `\b` was too weak on the left: between a digit and `s` there is no word
# boundary, so a line-addressed `sed -i '1s/a/b/'` was missed while the
# regex-addressed `/foo/s/a/b/` warned -- inconsistent coverage of the same
# construct. An explicit "not preceded by an identifier character" refuses
# the same things `\b` did (`pass/a/b/` is not a substitution) and accepts a
# numeric address.
_SUBST_RE = re.compile(
    r"(?<![A-Za-z_])s(?P<delim>[" + _DELIMS + r"])"
    r"(?:\\.|(?!(?P=delim))[^\\])*"
    r"(?P=delim)"
    r"(?:\\.|(?!(?P=delim))[^\\])*"
    r"(?P=delim)"
    r"(?P<flags>[A-Za-z0-9]*)",
    re.S,
)


def _non_global_matches(text):
    """Every substitution in TEXT whose flags carry neither `g` nor a digit
    -- the shape that silently changes only the first occurrence.

    Returns a list of (matched_text, flags).
    """
    out = []
    for m in _SUBST_RE.finditer(text):
        flags = m.group("flags")
        if "g" not in flags and not any(c.isdigit() for c in flags):
            out.append((m.group(0), flags))
    return out


def _script_args(args):
    """The tokens of ARGS that are sed/perl SCRIPT text, never filenames.

    Scanning the whole joined argv fabricates substitutions out of paths: a
    file named `lib/s/x/y/z.pm` contains the literal `s/x/y/z`, so
    `perl -pi -e 's/OLD/NEW/g' lib/s/x/y/z.pm` -- whose only real
    substitution IS global -- was reported as carrying a non-global one.
    Warning about a substitution the command does not contain is the exact
    false claim this hook's own contract rules out, so the scan is narrowed
    to where a script can actually appear:

      * the argument to `-e` / `-E` / `--expression`, attached or separate;
      * failing any of those, the first remaining non-flag token, which is
        how `sed -i 's/a/b/' file.txt` supplies its script.

    Under-reading is the safe direction here, matching the rest of the file:
    a missed exotic invocation costs a warning, a fabricated one costs
    trust in every warning.
    """
    script, saw_e_flag, i = [], False, 0
    while i < len(args):
        arg = args[i]
        if arg in ("-e", "-E", "--expression"):
            saw_e_flag = True
            if i + 1 < len(args):
                script.append(args[i + 1])
            i += 2
            continue
        for prefix in ("-e", "-E", "--expression="):
            if arg.startswith(prefix) and len(arg) > len(prefix):
                saw_e_flag = True
                script.append(arg[len(prefix):])
                break
        i += 1
    if script or saw_e_flag:
        return script
    for arg in args:
        if not arg.startswith("-"):
            return [arg]
    return []


def find_offenses(command):
    """[(cmd_word, segment_text, matched_subst, flags), ...] for every
    perl/sed -i invocation in COMMAND carrying a non-global substitution.

    Each command line a shell's `-c` reaches is scanned too, on its own, so
    `bash -c "sed -i 's/a/b/' f"` warns like the bare `sed` (ai-config#3641).
    The verdict reads only the command text, so it is sound for a nested
    piece, whose working directory is unknown."""
    out = []
    for piece in shell_c_expansions(command):
        out.extend(_piece_offenses(piece))
    return out


_FIND_EXEC = {"-exec", "-execdir", "-ok", "-okdir"}
# xargs options that take a separate value; an attached value (`-n1`,
# `-I{}`) is one token and needs no entry.  GNU `-i` and `-l` take only an
# attached optional value, so they are absent; so are long options with `=`.
_XARGS_VALUE_FLAGS = {"-I", "-n", "-P", "-L", "-s", "-d", "-E", "-a", "-J",
                      "--max-args", "--max-procs", "--max-lines",
                      "--max-chars", "--delimiter", "--arg-file"}


def _nested_commands(rest):
    """The argv a `find -exec` or `xargs` runs, so a `sed -i` reached through
    either is judged like a bare one (ai-config#1912).

    A `find` command's `;` terminator already ends the segment, since the
    shared splitter cuts on it, and a `+` terminator is dropped here.
    Following only these two wrappers is deliberate: each further wrapper
    has its own argument shape, and the issue asks to widen only if the
    miss shows up in practice.  Only the first `-exec` of a `find` is read:
    a later one sits after a `;` terminator the splitter already cut on."""
    word = rest[0].split("/")[-1]
    if word == "find":
        for k, arg in enumerate(rest):
            if arg in _FIND_EXEC:
                nested = rest[k + 1:]
                if nested and nested[-1] == "+":
                    nested = nested[:-1]
                return [nested] if nested else []
    elif word == "xargs":
        k = 1
        while k < len(rest) and rest[k].startswith("-"):
            k += 2 if rest[k] in _XARGS_VALUE_FLAGS else 1
        return [rest[k:]] if k < len(rest) else []
    return []


def _strip_lead(argv):
    """ARGV without its assignments and lead words (`env`, `sudo`, ...)."""
    i = 0
    while i < len(argv) and (ASSIGNMENT.match(argv[i])
                              or argv[i] in LEAD_WORDS):
        i += 1
    return argv[i:]


def _piece_offenses(command):
    """`find_offenses` for one shell's command line, following `find -exec`
    and `xargs` into the command they run (no other descent)."""
    cmds = _simple_commands(command)
    if cmds is None:
        return []
    out = []
    queue = [argv for argv in cmds]
    while queue:
        rest = _strip_lead(queue.pop(0))
        if not rest:
            continue
        queue.extend(_nested_commands(rest))
        cmd_word = rest[0].split("/")[-1]
        if not _has_inplace_flag(cmd_word, rest[1:]):
            continue
        segment_text = " ".join(_script_args(rest[1:]))
        if not segment_text:
            continue
        for matched, flags in _non_global_matches(segment_text):
            out.append((cmd_word, segment_text, matched, flags))
    return out


NOTE = (
    "This `{cmd_word} -i` command runs a NON-GLOBAL substitution:\n\n"
    "    {matched}\n\n"
    "(flags: {flags_display})\n\n"
    "A substitution with no `g` flag changes only the FIRST occurrence per "
    "line (sed) or in the target text (perl) -- which may not be the "
    "occurrence you meant, especially when the same string also appears in "
    "a nearby comment or an unrelated line.\n\n"
    "This bites hardest in MUTATION TESTING: a mutation that silently "
    "failed to apply reads as a surviving mutation, or worse as a verified "
    "one -- the test stays green because nothing changed, not because the "
    "code is correct.\n\n"
    "Confirm the intended CONSTRUCT changed, not merely that the file "
    "changed: print back the specific line or function you meant to "
    "mutate, rather than trusting a byte count or `diff -q`.\n\n"
    "If every occurrence should change, add `g`. If only one specific "
    "occurrence should, scope the pattern so it can only match there, and "
    "confirm which one changed.\n\n"
    "    command:  {cmd_word} -i ...\n"
    "    segment:  {segment}"
)


def _read_payload() -> tuple[dict, bool]:
    """Parse payload from sys.argv (--dry-run / --simulate) or sys.stdin."""
    args = sys.argv[1:]
    is_dry_run = "--dry-run" in args or "--simulate" in args
    if is_dry_run:
        positional = [a for a in args if not a.startswith("-")]
        if positional:
            raw_cmd = positional[0].strip()
            if raw_cmd.startswith("{") and raw_cmd.endswith("}"):
                try:
                    return json.loads(raw_cmd), True
                except Exception:
                    pass
            return {"tool_name": "Bash", "tool_input": {"command": raw_cmd}}, True

    try:
        payload = json.load(sys.stdin)
        return (payload if isinstance(payload, dict) else {}), is_dry_run
    except Exception as exc:
        print(f"warn-nonglobal-substitution: unreadable hook input ({exc})",

              file=sys.stderr)
        return {}, is_dry_run


def main() -> int:
    payload, is_dry_run = _read_payload()
    if not payload:
        return 0

    if not isinstance(payload, dict) or payload.get("tool_name") not in ("Bash", "bash", "run_command", "execute_command", "terminal", "shell"):
        if is_dry_run:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}))
        return 0

    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        if is_dry_run:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}))
        return 0
    command = tool_input.get("command") or tool_input.get("CommandLine") or tool_input.get("cmd") or tool_input.get("script")
    if not isinstance(command, str) or not command.strip():
        if is_dry_run:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}))
        return 0

    try:
        offenses = find_offenses(command)
    except Exception as exc:  # fail open on any parse trouble
        print(f"warn-nonglobal-substitution: could not parse command "
              f"({exc})", file=sys.stderr)
        return 0

    if not offenses:
        return 0

    cmd_word, segment, matched, flags = offenses[0]
    flags_display = flags if flags else "(none)"

    out = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": NOTE.format(
                cmd_word=cmd_word, matched=matched,
                flags_display=flags_display, segment=segment,
            ),
        },
    }
    if not os.environ.get("ANTIGRAVITY_AGENT"):
        out["systemMessage"] = (
            f"`{cmd_word} -i` runs a non-global substitution ({matched}); "
            "it changes only the first occurrence -- confirm that is what "
            "you meant, and print back the changed construct rather than "
            "trusting the file diff alone."
        )
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
