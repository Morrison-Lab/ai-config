#!/usr/bin/env python3
"""PreToolUse warn: a PR is titled or labelled as a sweep with no explicit sweep ask cited.

Rule: `shared/workflow/no-sweeps-by-default.md` (Ezra, 2026-10-29, ai-config#4829).
Opening a PR titled or labelled "sweep" is the visible moment an agent turns
a new rule into a pass over existing content.

It fires on `gh pr create` (title, `--label`), on
`gh api .../pulls` with `-f title=` and `-f body=` or `-F body=@file` (how a
cloud session opens a PR from Bash, since `gh pr` is refused there), and
on `mcp__github__create_pull_request`, and stays silent when the body or
command holds a `Sweep authorized:` marker quoting or linking Ezra's ask.
On `gh api` and MCP creates it also reads the body: the Fall 2026 `\\mid`
PRs (lds#3569 to lds#3572, sds#669 to sds#672, mds#955; 2026-12-02) were
titled "Replace bare \\mid ..." with "Mechanical sweep" in the body, and were
opened through `gh api`, so the title-only `gh pr create` check never saw
them (Ezra: "did i say to sweep mid").
A title in a notes repository that names every instance or page ("Link people's
names on every page") warns too, since Ezra banned "even single-page sweeps"
unless he asks (2026-12-03, ai-config#6477).
It warns, never blocks: a title can say "sweep" for honest reasons, and
Ezra, 2026-11-29, made opening a PR never need his approval (ai-config#6148).

Deliberate limits:
  - A sweep PR whose title and body never use the word is seen only when its
    title names every instance or page and its repository is a notes repository
    named in the call, so a `gh pr create` with no `-R` is not.
  - A `gh pr create` body is read only for the marker, not for the word,
    as before.
  - `gh pr edit` (a later retitle or relabel) and labels on an MCP create
    call are not seen.
  - The marker must be followed by at least nine characters (a message id or
    link); it is not checked against any message.
  - A PR created with `--fill` or `--title-file`-style input is not seen.
  - A `gh api` create sent with `--input FILE` or through `gh api graphql`
    is not seen, and a relative `body=@path` is read against the hook's
    working directory, not the shell's after a `cd`.
  - Two `gh api` calls on separate lines of one command are read as one,
    since shlex drops the newline, so the later call's body is read as the
    PR's; a body sent from a heredoc (`-F body=@-`) is read as empty.
  - A body that says "sweep" only after a negation ("not a sweep", "no
    sweep") does not count; the title and labels are read as before.
  - Fails open on any parse trouble.
"""
import json
import os
import re
import shlex
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from instance_breadth import EVERY_INSTANCE  # noqa: E402
from notes_repos import NOTES_REPOS  # noqa: E402

SWEEP = re.compile(r"\bsweep(?:s|ing|ed)?\b", re.I)
AUTHORIZED = re.compile(r"\bSweep authorized:\s*\S.{8,}", re.I)
CREATE = re.compile(r"\bgh\s+pr\s+create\b")
API_PULLS = re.compile(r"\bgh\s+api\b[^\n|;&]*?\brepos/[^/\s]+/[^/\s]+/pulls(?:[\s'\"]|$)")
PULLS_PATH = re.compile(r"^(?:https://api\.github\.com)?/?repos/[^/\s]+/[^/\s]+/pulls$")
NEGATED_BEFORE = re.compile(r"\b(?:not|no|never|isn'?t|without)\s+(?:an?\s+)?$", re.I)
REPO_ARG = re.compile(r"\brepos/[^/\s]+/([\w.-]+)/pulls\b|(?:\s-R|--repo)[ =]?['\"]?[^/\s]+/([\w.-]+)")
OPERATORS = ("&&", "||", ";", "|")

NOTE = (
    "This PR reads as a sweep (the word itself, or a title about every instance or page), and nothing in it cites an explicit "
    "sweep ask. Ezra, 2026-10-29 (ai-config#4829): a new rule is not swept across "
    "existing content unless he explicitly says to sweep; by default, fix a violation "
    "incrementally when you are editing that passage anyway, and let checks look at "
    "changed lines only. If he did ask for this sweep, add a `Sweep authorized:` line "
    "to the PR body quoting or linking his message. Otherwise drop the sweep, keep the "
    "incremental fix, and file an issue only if the leftovers need a decision. See "
    "shared/workflow/no-sweeps-by-default.md."
)


def read_file(path):
    try:
        with open(path, encoding="utf-8") as f:
            return "\n" + f.read()
    except (OSError, ValueError):
        return ""


def pr_create_words(words):
    """The words of the `gh pr create` invocation: after `create`, up to the next operator word.

    Cut on tokens, not on the raw text, so a newline or `;` inside a quoted
    body (a heredoc) does not truncate the command.
    """
    for i in range(len(words) - 2):
        if words[i:i + 3] == ["gh", "pr", "create"]:
            rest = words[i + 3:]
            for j, w in enumerate(rest):
                if w in ("&&", "||", ";", "|"):
                    return rest[:j]
            return rest
    return words


def bash_fields(command):
    """Return (title, labels, body-ish text) of a `gh pr create` command, or None."""
    if not CREATE.search(command):
        return None
    try:
        words = shlex.split(command, comments=False)
    except ValueError:
        words = command.split()
    words = pr_create_words(words)
    title, labels, text = "", [], command
    for i, w in enumerate(words):
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if w in ("--body-file", "-F"):
            text += read_file(nxt)
        elif w.startswith("--body-file="):
            text += read_file(w.split("=", 1)[1])
        elif w.startswith("-t") and len(w) > 2 and not w.startswith("--"):
            title = w[2:]
        elif w.startswith("-l") and len(w) > 2 and not w.startswith("--"):
            labels += w[2:].split(",")
        elif w in ("--title", "-t"):
            title = nxt
        elif w.startswith("--title="):
            title = w.split("=", 1)[1]
        elif w in ("--label", "-l"):
            labels += nxt.split(",")
        elif w.startswith("--label="):
            labels += w.split("=", 1)[1].split(",")
    return title, labels, text


def api_pulls_words(words):
    """The words of the `gh api` call whose path is `repos/O/R/pulls`, cut at operators, or None.

    The call may follow a prefix in its segment (`GH_REPO=O/R gh api ...`,
    `timeout 30 gh api ...`); the words from `gh api` on are returned.
    """
    segment = []
    for w in list(words) + [";"]:
        if w not in OPERATORS:
            segment.append(w)
            continue
        for i in range(len(segment) - 1):
            if segment[i:i + 2] == ["gh", "api"]:
                call = segment[i:]
                if any(PULLS_PATH.match(x) for x in call):
                    return call
                break
        segment = []
    return None


def field_pairs(words):
    """(flag, "key=value") for each -f/-F/--field/--raw-field, in either spelling."""
    for i, w in enumerate(words):
        if w in ("-f", "-F", "--field", "--raw-field") and i + 1 < len(words):
            yield w, words[i + 1]
        elif w.startswith(("--field=", "--raw-field=")):
            flag, _, rest = w.partition("=")
            yield flag, rest


def api_fields(command):
    """Return (title, body) of a `gh api .../pulls` create command, or None.

    Only the words of that one `gh api` call are read, so a chained second
    call neither supplies its body nor hides the create with its `-X`.
    A `-F body=@path` field is read from the file, as gh does.
    """
    if not API_PULLS.search(command):
        return None
    try:
        words = shlex.split(command, comments=False)
    except ValueError:
        words = command.split()
    words = api_pulls_words(words)
    if words is None:
        return None
    if any(w in ("-X", "--method") and i + 1 < len(words) and words[i + 1].upper() != "POST"
           for i, w in enumerate(words)):
        return None
    if any(w.startswith("--method=") and w.split("=", 1)[1].upper() != "POST" for w in words):
        return None
    title, body = "", ""
    for flag, pair in field_pairs(words):
        key, _, value = pair.partition("=")
        if flag in ("-F", "--field") and value.startswith("@"):
            value = read_file(value[1:])
        if key == "title":
            title = value
        elif key == "body":
            body = value
    if not title:
        return None
    return title, body


def says_sweep(text):
    """True when *text* uses the word "sweep" other than right after a negation."""
    return any(not NEGATED_BEFORE.search(text[max(0, m.start() - 20):m.start()])
               for m in SWEEP.finditer(text))


def notes_repo(name, inp):
    """True when the call opens its PR in a notes repository that it names."""
    if name != "Bash":
        return (inp.get("repo") or "").lower() in NOTES_REPOS
    match = REPO_ARG.search(inp.get("command") or "")
    return bool(match) and (match.group(1) or match.group(2)).lower() in NOTES_REPOS


def decide(payload):
    name = payload.get("tool_name") or ""
    inp = payload.get("tool_input") or {}
    body = ""
    if name == "Bash":
        command = inp.get("command") or ""
        api = api_fields(command)
        if api is not None:
            title, body = api
            labels, text = [], command + "\n" + body
        else:
            fields = bash_fields(command)
            if fields is None:
                return None
            title, labels, text = fields
    elif name.endswith("create_pull_request"):
        title, labels, text = inp.get("title") or "", [], inp.get("body") or ""
        body = text
    else:
        return None
    if not (SWEEP.search(title) or says_sweep(body)
            or any(SWEEP.search(label) for label in labels)
            or (EVERY_INSTANCE.search(title) and notes_repo(name, inp))):
        return None
    if AUTHORIZED.search(text):
        return None
    return NOTE


def main():
    try:
        payload = json.load(sys.stdin)
        note = decide(payload) if isinstance(payload, dict) else None
    except Exception:
        return 0
    if note:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "additionalContext": note}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
