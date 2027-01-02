"""Recognize a tool call that opens a pull request or an issue, or one that pushes.

Shared by hooks/no-resolve-with-open-pr.py and
hooks/no-open-work-in-resolved-thread.py. Cloud sessions cannot run
`gh pr create` (GraphQL is refused there), so they open PRs with
`gh api repos/<owner>/<repo>/pulls -f title=... -f head=...`; a detector that
knows only `gh pr create` and the MCP tool misses every PR a cloud thread
opens (ai-config#6253 and #6260, 2026-12-01, carried no attribution block
either, so only this detector could have tied them to their thread).

Commands are split into argv lists by `shellcmd.simple_commands`, so a
`gh pr create` or `git push` quoted inside a commit message or written in a
heredoc body is not a command, and a `;` inside a quoted field does not end
one. Wrappers and keywords (`timeout 60`, `env`, `if`, `!`, `{`, `xargs`) are
peeled off before the program word. Command lines inside `sh -c` / `bash -c`
(`shellcmd.shell_c_expansions`) and inside backtick or `$(...)` substitutions
are examined too. When the split fails, both tests fall back to an
unquoted-text regex, since `no-resolve-with-open-pr.py` fails closed and a
missed creation lets a resolve through.
"""
import os
import re
import sys
from urllib.parse import parse_qs

from shellcmd import (
    COMMAND_WRAPPERS,
    ENV_ASSIGNMENT,
    RX_BRACE_EXPANSION,
    SHELL_KEYWORDS,
    WRAPPER_ARG_WINDOW,
    git_subcommand,
    shell_c_expansions,
    simple_commands,
)

try:
    from tool_names import standard_github_name
except ImportError as _exc:  # broken install: miss a renamed server's calls only
    print(f"pr_create.py: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)

    def standard_github_name(tool):
        return None

try:  # the splitter's own pre-pass; private, so a rename must not crash callers
    from shellcmd import _expansion_end, _heredoc_free
except ImportError:  # pragma: no cover
    def _heredoc_free(command):
        return command

    def _expansion_end(text, start, close):
        return None

# Both match the standard name, which `standard_github_name` gives a tool of a
# GitHub server registered under another name (ai-config#7004).
CREATE_PR_TOOL = re.compile(r"^mcp__github__create_pull_request(?:_with_copilot)?$")
CREATE_ISSUE_TOOL = re.compile(r"^mcp__github__create_issue$")
# Creates or updates, by its `method` argument.
ISSUE_WRITE_TOOL = re.compile(r"^mcp__github__issue_write$")
# MCP tools that write commits to a branch, the push route cloud sessions use.
PUSH_TOOL = re.compile(r"^mcp__github__(?:push_files|create_or_update_file|delete_file)$")
# `gh pr new` and `gh issue new` are documented aliases.
GH_CREATE_WORDS = ("create", "new")
WRAPPERS = COMMAND_WRAPPERS | {"xargs"}
# gh api options that take a value, so their value is not the endpoint.
GH_API_LONG_VALUE = frozenset({
    "--method", "--raw-field", "--field", "--input", "--header", "--jq",
    "--template", "--hostname", "--cache", "--preview",
})
# `-p` is `--preview`, which takes a value; `--paginate` has no short form (gh 2.89).
GH_API_SHORT_VALUE = "XfFHpqt"
# `gh pr create` options that take a value (gh 2.89), so their value is not a flag.
PR_CREATE_LONG_VALUE = frozenset({
    "--assignee", "--base", "--body", "--body-file", "--head", "--label", "--milestone",
    "--project", "--recover", "--repo", "--reviewer", "--template", "--title",
})
PR_CREATE_SHORT_VALUE = "aBbFHlmpRrTt"
# repos/<owner>/<repo>/pulls, or repos/$REPO/pulls with one variable for both.
REPO_PART = r"(?:(?P<owner>[^/?\s$]+)/(?P<repo>[^/?\s]+)|\$\{?\w+\}?|[^/?\s]+/[^/?\s]+)"
PULLS_ENDPOINT = re.compile(
    r"^/?(?:https://api\.github\.com/)?repos/" + REPO_PART + r"/pulls/?(?:\?.*)?$"
)
ISSUES_ENDPOINT = re.compile(
    r"^/?(?:https://api\.github\.com/)?repos/" + REPO_PART + r"/issues/?(?:\?.*)?$"
)
CREATE_ENDPOINTS = {"pr": PULLS_ENDPOINT, "issue": ISSUES_ENDPOINT}
API_HOST = "https://api.github.com/"
SEARCH_ISSUES_ENDPOINT = re.compile(r"^/?(?:https://api\.github\.com/)?search/issues/?$")
ISSUES_ONLY = re.compile(r"\b(?:is|type)(?::|%3A)issue\b", re.IGNORECASE)
PRS_ONLY = re.compile(r"\b(?:is|type):pr\b", re.IGNORECASE)
ONE_STATE = re.compile(r"\b(?:is|state):(?:open|closed)\b", re.IGNORECASE)
LISTS_ISSUES_HINT = re.compile(r"/issues\b(?!/\d)")
LISTS_PRS_HINT = re.compile(r"/pulls\b(?!/\d)|search/issues")
# A search word that narrows the results and names no topic, such as `repo:o/r`.
SEARCH_QUALIFIER = re.compile(r"-?[a-z-]+:\S")
SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
# xargs options that take a separate value (`-i`, `-e`, `-l` take only an attached one).
XARGS_VALUE_OPTS = frozenset({"-I", "-n", "-L", "-P", "-d", "-E", "-s", "-a", "-J", "-R", "-S",
                              "--max-args", "--max-procs", "--max-chars", "--delimiter",
                              "--arg-file", "--process-slot-var"})
# Options with no value in front of one that takes the next word (`-rI {}`, `-0n 1`).
XARGS_VALUE_CLUSTER = re.compile(r"\A-[0oprtx]+[InLPdEsaJRS]\Z")
# Same shape as shellcmd's DASH_C_FLAG: `-c`, `-lc`, `-ce`.
SHELL_C_FLAG = re.compile(r"\A[-+][A-Za-z]*c[A-Za-z]*\Z")
# Fallbacks for a command shlex cannot split (an unbalanced quote).
FALLBACK_CREATE = {
    "pr": re.compile(r"\bgh\s+pr\s+(?:create|new)\b"
                     r"|\bgh\s+api\b[^\n]*\brepos/\S+/pulls\b(?!/)[^\n]*\s-[fF]"),
    "issue": re.compile(r"\bgh\s+issue\s+(?:create|new)\b"
                        r"|\bgh\s+api\b[^\n]*\brepos/\S+/issues\b(?!/)[^\n]*\s-[fF]"),
}
FALLBACK_PUSH = re.compile(r"\bgit\b[^\n;&|]*\spush\b")


def _program(argv, name):
    """argv from the `name` program word on, past env, wrappers and keywords; else None."""
    rest, after_wrapper = list(argv), False
    while rest:
        tok = rest[0]
        if ENV_ASSIGNMENT.match(tok):
            rest, after_wrapper = rest[1:], False
            continue
        if os.path.basename(tok) == name:
            return [name] + rest[1:]
        if os.path.basename(tok) in WRAPPERS:  # `/usr/bin/timeout` too
            rest, after_wrapper = rest[1:], True
            continue
        if tok in SHELL_KEYWORDS:
            rest, after_wrapper = rest[1:], False
            continue
        if after_wrapper:
            window = rest[1:1 + WRAPPER_ARG_WINDOW]
            hit = next((i for i, t in enumerate(window, start=1)
                        if os.path.basename(t) == name), None)
            if hit is not None:
                return [name] + rest[hit + 1:]
        return None
    return None


def _command_lines(command):
    """`command`, the lines inside its `sh -c` arguments, and its substitutions."""
    seen, queue, out = set(), list(shell_c_expansions(command) or [command]), []
    while queue and len(out) < 20:
        line = queue.pop(0)
        if line in seen:
            continue
        seen.add(line)
        out.append(line)
        # Heredoc bodies and single-quoted text are literal, so a backticked
        # `git push` in a commit message or heredoc is not a substitution.
        for inner in _substitutions(_heredoc_free(line)):
            if inner.strip():
                queue.extend(shell_c_expansions(inner) or [inner])
    return out


def _substitutions(text):
    """Bodies of the backtick and `$(...)` substitutions bash would run in `text`.

    Tracks quoting: nothing inside single quotes, and an escaped backtick or
    `$` is literal; inside double quotes both forms still run. A regex that
    paired apostrophes could not tell `"don't"` from a quoted string and hid
    the substitution beside it."""
    out, i, n, quote = [], 0, len(text), None
    braces = 0  # how many unquoted `${` are open; a `#` in one starts no comment
    while i < n:
        ch = text[i]
        if quote == "'":
            if ch == "'":
                quote = None
            i += 1
            continue
        if ch == "\\":
            i += 2
            continue
        if quote is None and text.startswith("$$", i):
            i += 2
            continue
        # Not after `)`: `$(git rev-parse HEAD)#L10` is one word in bash, and
        # reading that `#` as a comment hid every substitution after it.
        if quote is None and RX_BRACE_EXPANSION.match(text, i):
            braces += 1
        elif quote is None and ch == "}" and braces:
            braces -= 1
        if ch == "#" and quote is None and not braces and (i == 0 or text[i - 1] in " \t\n;&|("):
            # An unquoted comment runs to the newline. Backtick and $(...)
            # bodies are consumed whole below, so a `#` inside one never
            # reaches here and cannot hide what follows it.
            end = text.find("\n", i)
            i = n if end < 0 else end + 1
            continue
        if ch == "'" and quote is None:
            quote = "'"
        elif ch == '"':
            quote = None if quote == '"' else '"'
        elif ch == "`":
            end = i + 1
            while end < n and text[end] != "`":
                end += 2 if text[end] == "\\" else 1
            out.append(text[i + 1:end])
            i = end + 1
            continue
        elif ch == "$" and text[i + 1:i + 2] == "(" and text[i + 2:i + 3] != "(":
            # The shared reader knows comments, so the apostrophe in `# it's` opens
            # nothing (ai-config#7982). It gives None when an end is not clear.
            closed = _expansion_end(text, i + 2, ")")
            if closed is not None:
                out.append(text[i + 2:closed - 1])
                i = closed
                continue
            depth, end, inner_quote = 1, i + 2, None
            while end < n and depth:
                c = text[end]
                if inner_quote:
                    if c == inner_quote:
                        inner_quote = None
                    elif c == "\\" and inner_quote == '"':
                        end += 1
                elif c in "'\"":
                    inner_quote = c
                elif c == "\\":
                    end += 1
                else:
                    depth += {"(": 1, ")": -1}.get(c, 0)
                end += 1
            out.append(text[i + 2:end - 1] if depth == 0 else text[i + 2:])
            i = end
            continue
        i += 1
    return out


def _gh_options(args, long_value, short_value):
    """(name, value) for each word of a gh command's `args`, read as gh's pflag does.

    LONG_VALUE and SHORT_VALUE name that command's options that take a value.

    A positional's name is "". A short flag's value may be attached, follow
    `=`, or end a cluster: `-XDELETE`, `-X=DELETE`, `-iXDELETE`, `-iX DELETE`.
    """
    words = iter(args)
    for tok in words:
        if tok == "--":
            for rest in words:
                yield "", rest
        elif tok.startswith("--"):
            name, eq, value = tok.partition("=")
            if name in long_value and not eq:
                value = next(words, "")
            yield name, value
        elif tok.startswith("-") and len(tok) > 1:
            letters, _, setting = tok.partition("=")  # `-i=false` sets a boolean
            for at, letter in enumerate(letters[1:], start=1):
                if letter not in short_value:
                    yield "-" + letter, setting if at == len(letters) - 1 else ""
                    continue
                value = tok[at + 1:]
                if value.startswith("=") and len(value) > 1:
                    value = value[1:]
                yield "-" + letter, value or next(words, "")
                break
        else:
            yield "", tok


def _gh_api_options(args):
    """`_gh_options` for the arguments of `gh api`."""
    return _gh_options(args, GH_API_LONG_VALUE, GH_API_SHORT_VALUE)


def _gh_api_endpoint(args):
    """(endpoint, method, fields) for `gh api <args>`.

    FIELDS holds each `-f` or `-F` value, and "" for an `--input` body.
    """
    endpoint, method, fields = None, None, []
    for name, value in _gh_api_options(args):
        if name == "" and endpoint is None:
            endpoint = value
        elif name in ("-X", "--method"):
            method = value
        elif name in ("-f", "-F", "--raw-field", "--field"):
            fields.append(value)
        elif name == "--input":
            fields.append("")
    return endpoint, method, fields


def _gh_api_creates(args, noun="pr"):
    """True when `gh api <args>` POSTs to a repository's pulls (or issues) endpoint."""
    endpoint, method, fields = _gh_api_endpoint(args)
    if endpoint is None or not CREATE_ENDPOINTS[noun].match(endpoint):
        return False
    # gh api sends POST when it has fields and no explicit method.
    return method.upper() == "POST" if method else bool(fields)


def _gh_api_lists_prs(args):
    """True when `gh api <args>` lists a repository's PRs or searches issues and PRs."""
    endpoint, method, fields = _gh_api_endpoint(args)
    if endpoint is None or (method or ("POST" if fields else "GET")).upper() != "GET":
        return False
    path, _, query = endpoint.partition("?")
    if PULLS_ENDPOINT.match(path):
        return True
    return bool(SEARCH_ISSUES_ENDPOINT.match(path)
                and not any(ISSUES_ONLY.search(text) for text in [query, *fields]))


def command_lists_prs(command):
    """True when a shell command lists or searches PRs through `gh api`."""
    if not LISTS_PRS_HINT.search(str(command or "")):
        return False  # a transcript holds thousands of commands; parse only these
    argvs = _argvs(command, lambda _t: False) or []
    return any(_gh_api_lists_prs(gh[2:]) for argv in argvs
               if (gh := _program(argv, "gh")) and gh[1:2] == ["api"])


def _gh_api_finds_issues(args):
    """True when `gh api <args>` searches a repository's issues, or lists them, in every state."""
    endpoint, method, fields = _gh_api_endpoint(args)
    if endpoint is None or (method or ("POST" if fields else "GET")).upper() != "GET":
        return False
    path, _, query = endpoint.partition("?")
    asked = {key: values[-1] for key, values in parse_qs(query).items()}
    asked.update((key, value) for key, _, value in (field.partition("=") for field in fields))
    if ISSUES_ENDPOINT.match(path):
        # Lowercase only: GitHub answers `state=ALL` with HTTP 422 and lists nothing.
        return asked.get("state") == "all"
    words = asked.get("q", "")
    return bool(SEARCH_ISSUES_ENDPOINT.match(path)
                and not PRS_ONLY.search(words) and not ONE_STATE.search(words)
                and any(not SEARCH_QUALIFIER.match(word) for word in words.split()))


def command_finds_issues(command):
    """True when a shell command looks through issues of every state with `gh api`."""
    if not LISTS_ISSUES_HINT.search(str(command or "")):
        return False
    argvs = _argvs(command, lambda _t: False) or []
    return any(_gh_api_finds_issues(gh[2:]) for argv in argvs
               if (gh := _program(argv, "gh")) and gh[1:2] == ["api"])


def _curl_creates(args, noun):
    """True when `curl <args>` POSTs to api.github.com's pulls (or issues) endpoint.

    As in curl, the last `-X` decides the method; with none, data makes the
    request a POST unless `-G` puts that data in the query string."""
    if not any(a.startswith(API_HOST) and CREATE_ENDPOINTS[noun].match(a) for a in args):
        return False
    method, data, in_query = None, False, False
    for i, tok in enumerate(args):
        if tok in ("-X", "--request"):
            method = args[i + 1] if i + 1 < len(args) else method
        elif tok.startswith(("-X", "--request=")):
            method = tok.removeprefix("--request=").removeprefix("-X")
        elif tok in ("-G", "--get"):
            in_query = True
        elif tok in ("-d", "--json") or tok.startswith("--data"):
            data = True
    return method.upper() == "POST" if method else data and not in_query


def _argvs(command, fallback):
    """Each simple command's argv across `_command_lines`; None when a line cannot split
    and `fallback` matches its text."""
    out = []
    for line in _command_lines(str(command or "")):
        cmds = simple_commands(line)
        if cmds is None:
            if fallback(line):
                return None
            continue
        out.extend(cmds)
    return out


def _xargs_runs(argv, test):
    """None when `argv` is not an xargs call; else whether the command xargs
    runs passes `test` (an argv test), descending into `xargs sh -c '...'`."""
    xargs = _program(argv, "xargs")
    if not xargs:
        return None
    inner = _xargs_command(xargs[1:])
    # Peel wrappers (`timeout 60`, `env X=1`, `nice`) before the shell.
    # The earliest shell word wins (the longest tail): in `timeout 60 sh -c
    # 'git push' bash`, the trailing `bash` is $0, not the shell.
    sh = max((p for name in SHELLS if (p := _program(inner, name))), key=len, default=None)
    flag = sh and next((j for j, t in enumerate(sh[1:-1], start=1) if SHELL_C_FLAG.match(t)), None)
    if flag:
        inner = sh
        # Which operand is the command string depends on the options
        # (`-o pipefail` takes a value), so try every one; over-detecting
        # is the safe side, as shellcmd.nested_shell_commands decided.
        return any(test(a) for t in inner[flag + 1:] if t[:1] not in "-+"
                   for a in _argvs(t, lambda _t: False) or [])
    return test(inner)


def _creates_argv(argv, noun):
    via_xargs = _xargs_runs(argv, lambda inner: _creates_argv(inner, noun))
    if via_xargs is not None:
        return via_xargs
    gh = _program(argv, "gh")
    if gh and len(gh) > 2 and gh[1] == noun and gh[2] in GH_CREATE_WORDS:
        return True
    if gh and len(gh) > 1 and gh[1] == "api" and _gh_api_creates(gh[2:], noun):
        return True
    curl = _program(argv, "curl")
    return bool(curl and _curl_creates(curl[1:], noun))


def _command_creates(command, noun):
    argvs = _argvs(command, FALLBACK_CREATE[noun].search)
    return argvs is None or any(_creates_argv(a, noun) for a in argvs)


def command_creates_pr(command):
    """True when a shell command opens a PR (gh pr create/new, gh api POST .../pulls, curl POST)."""
    return _command_creates(command, "pr")


def command_creates_issue(command):
    """True when a shell command files an issue, in the same forms as `command_creates_pr`."""
    return _command_creates(command, "issue")


def _is_true(value):
    """Whether a flag's or field's text sets a boolean, as gh reads it."""
    return str(value).strip().lower() in ("true", "1", "t")


def _created_pr_target(argv):
    """(base, draft) of the PR that `argv` opens with gh; None when it opens none.

    BASE is None when the call names no base or sends it in an `--input` body."""
    gh = _program(argv, "gh")
    base, draft = None, False
    if gh and len(gh) > 2 and gh[1] == "pr" and gh[2] in GH_CREATE_WORDS:
        for name, value in _gh_options(gh[3:], PR_CREATE_LONG_VALUE, PR_CREATE_SHORT_VALUE):
            if name in ("-B", "--base"):
                base = value
            elif name in ("-d", "--draft"):
                draft = _is_true(value or "true")
        return base, draft
    if gh and len(gh) > 1 and gh[1] == "api" and _gh_api_creates(gh[2:]):
        for field in _gh_api_endpoint(gh[2:])[2]:
            key, _, value = field.partition("=")
            if key == "base":
                base = value
            elif key == "draft":
                draft = _is_true(value)
        return base, draft
    return None


def created_pr_targets(tool, args):
    """[(base, draft)] of each PR the tool call (name, input dict) opens.

    Reads `gh pr create|new`, `gh api .../pulls` and the GitHub MCP tool. A PR
    opened through xargs or curl, or by a command that does not split, is not
    read."""
    if not isinstance(args, dict):
        return []
    if CREATE_PR_TOOL.match(standard_github_name(tool) or str(tool or "")):
        return [(args.get("base"), _is_true(args.get("draft")))]
    if tool != "Bash":
        return []
    argvs = _argvs(args.get("command"), lambda t: False) or []
    return [target for argv in argvs if (target := _created_pr_target(argv))]


def _created_pr_branch(argv):
    """(repo, base, head) of the PR that `argv` opens with gh; None when it opens none.

    A part the call does not name, or names with a shell variable, is None."""
    gh = _program(argv, "gh")
    found = {"repo": None, "base": None, "head": None}
    if gh and len(gh) > 2 and gh[1] == "pr" and gh[2] in GH_CREATE_WORDS:
        keys = {"-B": "base", "--base": "base", "-H": "head", "--head": "head",
                "-R": "repo", "--repo": "repo"}
        for name, value in _gh_options(gh[3:], PR_CREATE_LONG_VALUE, PR_CREATE_SHORT_VALUE):
            if name in keys:
                found[keys[name]] = value
    elif gh and len(gh) > 1 and gh[1] == "api" and _gh_api_creates(gh[2:]):
        endpoint, _, fields = _gh_api_endpoint(gh[2:])
        m = PULLS_ENDPOINT.match(endpoint)
        if m and m.group("owner") and not m.group("owner").startswith("{"):
            found["repo"] = f"{m.group('owner')}/{m.group('repo')}"
        for field in fields:
            key, _, value = field.partition("=")
            if key in ("base", "head"):
                found[key] = value
    else:
        return None
    return tuple(v if v and "$" not in v else None for v in found.values())


def created_pr_branches(tool, args):
    """[(repo, base, head)] of each PR the tool call (name, input dict) opens.

    Reads the calls that `created_pr_targets` reads. REPO is "owner/name"."""
    if not isinstance(args, dict):
        return []
    if CREATE_PR_TOOL.match(standard_github_name(tool) or str(tool or "")):
        owner, repo = args.get("owner"), args.get("repo")
        return [(f"{owner}/{repo}" if owner and repo else None, args.get("base"), args.get("head"))]
    if tool != "Bash":
        return []
    argvs = _argvs(args.get("command"), lambda t: False) or []
    return [found for argv in argvs if (found := _created_pr_branch(argv))]


def created_pr_repo(command):
    """(owner, repo) of the first `gh api` PR creation in `command` that names both; else None.

    Lets a caller record a PR whose create was filtered to a bare number
    (`--jq .number`), so the result carries no pull URL. A `$REPO` or
    `{owner}/{repo}` endpoint names no repository here, so such a create is
    left to the caller's attribution search."""
    for argv in _argvs(command, lambda t: False) or []:
        gh = _program(argv, "gh")
        if not (gh and len(gh) > 1 and gh[1] == "api" and _gh_api_creates(gh[2:])):
            continue
        m = PULLS_ENDPOINT.match(_gh_api_endpoint(gh[2:])[0])
        # `{owner}/{repo}` is gh's placeholder, filled from the cwd the PR was
        # made in, which the hook cannot see; recording it would read some
        # other repository's PR with that number.
        if m and m.group("owner") and not m.group("owner").startswith("{"):
            return m.group("owner"), m.group("repo")
    return None


def command_pushes(command):
    """True when a shell command runs `git push` (any global options, wrappers or path)."""
    argvs = _argvs(command, FALLBACK_PUSH.search)
    if argvs is None:
        return True
    return any(_pushes_argv(argv) for argv in argvs)


def _pushes_argv(argv):
    via_xargs = _xargs_runs(argv, _pushes_argv)
    if via_xargs is not None:
        return via_xargs
    sub = git_subcommand(argv)
    return bool(sub and sub[0] == "push")


def _xargs_command(args):
    """The command `xargs <args>` runs: its options (`-n1`, `-I {}`) skipped."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        takes_next = args[i] in XARGS_VALUE_OPTS or XARGS_VALUE_CLUSTER.match(args[i])
        i += 2 if takes_next else 1
    return args[i:]


def pushes(tool, args):
    """True when the tool call (name, input dict) writes commits to a remote branch."""
    if PUSH_TOOL.match(standard_github_name(tool) or str(tool or "")):
        return True
    return tool == "Bash" and isinstance(args, dict) and command_pushes(args.get("command"))


def creates_pr(tool, args):
    """True when the tool call (name, input dict) opens a PR."""
    if CREATE_PR_TOOL.match(standard_github_name(tool) or str(tool or "")):
        return True
    if tool == "Bash" and isinstance(args, dict):
        return command_creates_pr(args.get("command"))
    return False


def creates_issue(tool, args):
    """True when the tool call (name, input dict) files an issue.

    `issue_write` also closes, relabels and edits, which files nothing."""
    name = standard_github_name(tool) or str(tool or "")
    if CREATE_ISSUE_TOOL.match(name):
        return True
    if not isinstance(args, dict):
        return False
    if ISSUE_WRITE_TOOL.match(name):
        return args.get("method", "create") == "create"
    return tool == "Bash" and command_creates_issue(args.get("command"))
