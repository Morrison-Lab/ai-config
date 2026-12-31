#!/usr/bin/env python3
"""PostToolUse guard: `head` cut a search before it reached every path it was given.

Rule: `shared/workflow/grep-is-not-coverage.md`, "`head -N` on a multi-directory
grep deletes whole directories, not whole lines". On 2026-10-28 a session ran
`git grep -niE '<pattern>' origin/main -- chapters _quarto-website.yml | head -20`.
All 20 lines came from `_quarto-website.yml`, so the session concluded that no
chapter matched, and pushed. A chapter had 11 matches (ai-config#4804).

The condition is read from the command and its output. All of these must hold:

  - the call is one search (`grep`, `egrep`, `fgrep`, `rg`, `git grep`) piped to
    a last stage `head`, after nothing but `cd`
  - the output has exactly as many lines as `head` allows, so it may be cut.
    `head -1` is left alone, since it asks for one example
  - the search named two or more paths, and at least one path shows matches and
    at least one shows none. `grep` reads its paths in the order given and `git
    grep` in sorted order, so a path before the last one shown was searched to its
    end, and counts only when a stage between the two can change the order

It stays quiet for `-l`, `-c` and the `-L` of `grep`, which list files or counts.
It does not see a path written as a wildcard, a variable or a git pathspec with `:` first, a
search over one folder, or a command with anything after the `head`. It skips a
search with a long option that is not in FLAGS and has no `=`, because the next
word can be that option's value. It can miss a search with a value joined to a
short option, as in `-tmd` or `-efoo`.

Why not deny: it needs the output (https://github.com/Morrison-Lab/ai-config/issues/4804)
Fails open.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shellcmd import _pipelines, git_subcommand, without_redirections  # noqa: E402

NAME = "warn-capped-search-hides-path"
SEARCHES = {"grep", "egrep", "fgrep", "rg"}
LISTS = re.compile(
    r"-[A-Za-z]*[lLc][A-Za-z]*"  # `-l`, `-rc`: files or counts, not matches
    r"|--(?:count|files|files-with-matches|files-without-match|name-only)")
# A short option, alone or last in a group, whose value is the next word.
TAKES_VALUE = {
    "grep": re.compile(r"-[A-Za-z]*[ABCDdefm]"),
    "rg": re.compile(r"-[A-Za-z]*[ABCdeEfgjmMrtT]"),
}
GIVES_PATTERN = re.compile(r"-[A-Za-z]*[ef]|--(?:regexp|file)(?:=.*)?")
# Long options with no value of their own.
FLAGS = re.compile(
    r"--(?:recursive|line-number|ignore-case|extended-regexp|fixed-strings|perl-regexp"
    r"|basic-regexp|word-regexp|line-regexp|with-filename|no-messages|text|untracked"
    r"|cached|no-index|hidden|no-ignore|smart-case|no-heading|column|invert-match)")
HEAD_COUNT = re.compile(r"(?:-n?|--lines=?)(\d+)")
UNKNOWN = re.compile(r"[*?\[$`]|^[~:]")
DEFAULT_HEAD = 10
# What follows a path in a line of output. `-12-` marks a line of context.
AFTER_PATH = re.compile(r"[/:]|-\d+-")


def head_limit(argv):
    """How many lines a `head` ARGV lets through, or None when it is not that."""
    words = without_redirections(argv)
    if not words or os.path.basename(words[0]) != "head":
        return None
    if len(words) == 1:
        return DEFAULT_HEAD
    match = HEAD_COUNT.fullmatch("".join(words[1:]))
    return int(match.group(1)) if match else None


def search_words(argv):
    """The words after the program of a search ARGV, or None for another command."""
    words = without_redirections(argv)
    git = git_subcommand(words)
    if git:
        return list(git[1]) if git[0] == "grep" else None
    if words and os.path.basename(words[0]) in SEARCHES:
        return words[1:]
    return None


def named_paths(words, program):
    """`(words that are not options or the pattern, the paths among them)`.

    Both are empty for a search that lists files or counts, or cannot be read.
    PROGRAM is `grep`, `rg` or `git`.
    """
    found, has_pattern, options, before = [], False, True, 0
    takes_value = TAKES_VALUE["rg" if program == "rg" else "grep"]
    index = 0
    while index < len(words):
        word = words[index]
        index += 1
        if options and word == "--":
            options, before = False, len(found)
        elif options and word.startswith("-") and word != "-":
            pattern = bool(GIVES_PATTERN.fullmatch(word))
            long = word.startswith("--") and "=" not in word
            follows_links = program == "rg" and word == "-L"
            unread = long and not pattern and not FLAGS.fullmatch(word)
            if (LISTS.fullmatch(word) and not follows_links) or unread:
                return [], []
            has_pattern = has_pattern or pattern
            index += bool(takes_value.fullmatch(word)) or (long and pattern)
        else:
            found.append(word)
    skip = 0 if has_pattern else 1
    # In `git grep PATTERN REF -- PATH`, what comes before `--` is a ref.
    refs_end = before if program == "git" and before > skip else skip
    return found[skip:], found[refs_end:]


def plain(path):
    return path.removeprefix("./").rstrip("/")


def shows(path, line, words):
    """True when LINE is a match in PATH, with or without a ref of WORDS before it."""
    after_ref = [line[len(word) + 1:] for word in words if line.startswith(word + ":")]
    return any(text.startswith(path) and AFTER_PATH.match(text, len(path))
               for text in [line, *after_ref])


def after_last(names, shown):
    """The NAMES that come after the last one of SHOWN."""
    return names[max(map(names.index, shown)) + 1:]


def hidden_paths(command, output):
    """`(limit, paths shown, paths not shown)` when `head` cut the search, else None."""
    pipelines = _pipelines(command)
    while pipelines and pipelines[0][0][0] == "cd":
        pipelines.pop(0)
    if len(pipelines) != 1 or len(pipelines[0]) < 2:
        return None
    stages = pipelines[0]
    words, limit = search_words(stages[0]), head_limit(stages[-1])
    lines = output.rstrip("\n").split("\n")
    if words is None or not limit or limit == 1 or len(lines) != limit:
        return None
    program = "git" if git_subcommand(stages[0]) else os.path.basename(stages[0][0])
    named, paths = named_paths(words, program)
    names = [plain(path) for path in paths if not UNKNOWN.search(path) and plain(path) != "."]
    lines = [plain(line) for line in lines]
    shown = [name for name in names if any(shows(name, line, named) for line in lines)]
    if shown and program != "rg" and len(stages) == 2:
        names = after_last(sorted(names) if program == "git" else names, shown)
    missing = [name for name in names if name not in shown]
    return (limit, shown, missing) if shown and missing else None


def note(limit, shown, missing):
    return (
        f"[hook: {NAME}] `head` let {limit} lines through and the search filled them, so it "
        f"may have been cut. The lines come from {', '.join(shown)}, and none come from "
        f"{', '.join(missing)}. That does not show that {missing[0]} has no match. Run the "
        "search again with -l or -c before you say so. See shared/workflow/"
        "grep-is-not-coverage.md (ai-config#4804).")


def main():
    try:
        payload = json.load(sys.stdin)
        command = (payload.get("tool_input") or {}).get("command")
        response = payload.get("tool_response")
        output = response.get("stdout") if isinstance(response, dict) else response
        if (payload.get("tool_name") != "Bash" or not isinstance(command, str)
                or "head" not in command or not isinstance(output, str)):
            return 0
        found = hidden_paths(command, output)
    except Exception as exc:  # fail open, but say so
        print(f"{NAME}: {type(exc).__name__}: {exc}; not checking", file=sys.stderr)
        return 0
    if found:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PostToolUse", "additionalContext": note(*found)}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
