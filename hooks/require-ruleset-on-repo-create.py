#!/usr/bin/env python3
"""PreToolUse DENY: creating a GitHub repository without applying its ruleset.

## The failure this exists for

On 2026-11-17 a session created `Morrison-Lab/answer-space` with a plain
`gh repo create` on a Remote Control host and left it with no branch
ruleset, so `main` took direct pushes, force pushes and deletion. Ezra asked
why. The rule that a new repository gets a ruleset is in
`shared/workflow/repo-templates.md` ("Set a branch ruleset that follows the
template's example", ai-config#4671), as prose only, and the session never
read that file while creating the repository. It had happened before: 32
course repositories created from `qwt` on 2026-11-12 also shipped with no
ruleset (ai-config#5610).

ai-config#5610 proposed a stateful pair (PostToolUse records the new repo,
PreToolUse blocks later work on it) that only covered `--template` creates.
This hook is the stateless form, with or without a template: the create
itself is refused unless the SAME Bash command also applies the ruleset.
Writing the two steps as one chain is cheap, and a stateless check cannot
lose track of a pending repository between turns or sessions.

## The condition

A Bash command that runs `gh repo create` or its alias `gh repo new` (at
command position, found with
`scripts/lib/shellcmd.py`, so a create that is only echoed, grepped or written
to a file is inert) is DENIED unless the create names the repository's owner and one of the
command's other steps applies a ruleset to that same repository:

* `apply-all.sh --apply <name>`, the org-wide applier in
  `examples/branch-rulesets/`. It takes bare names and looks for them in
  Morrison-Lab or the organization its `--org` names; or
* `apply-rulesets.sh <owner>/<name>`, the per-repository applier every
  template carries in `.github/scripts/`. Without that argument it works on
  whatever checkout it runs in, so it does not count; or
* a `gh api` POST or PUT to `repos/<owner>/<name>/rulesets`.

A create from a Quarto template that publishes to `gh-pages` (`PAGES_TEMPLATES`;
not `rpt`, whose owner is asked first) is also DENIED unless the same command
turns on GitHub Pages for that repository, with a `gh api` POST or PUT to
`repos/<owner>/<name>/pages` that sets the source branch or `public`, or sends a
body with `--input`.

A create with no owner lands in the account `gh` is signed in to, which the
hook cannot see, so it could not tell whether the ruleset reaches it.

`gh repo create --help` is not a create and passes.

A create sent through `gh api` is DENIED outright: a write to
`orgs/<org>/repos`, `user/repos` or `repos/<owner>/<template>/generate`, or a
GraphQL `createRepository` or `cloneTemplateRepository` mutation written out in
a `query` field. Which repository such a call makes can depend on a body, a
variable or the signed-in account, and `gh repo create` does the same work.

An MCP `create_repository` tool is DENIED outright, whatever its server is
called (`mcp__github__`, `mcp__github-local__`, a connector's id). One call only
creates, and this hook cannot know that a ruleset call will follow it. Create
the repository from a host with repo admin (Remote Control) as a
`gh repo create ... && apply-all.sh --apply ...` chain.

The matcher takes any server name, not the standard `mcp__github__` one that
`shared/workflow/hook-first-push.md` asks for. For this tool,
`forward-renamed-github-mcp.py` does not cover a connector whose server name
lacks `github`, such as one named by an id. It skips a hook that already matches
the name in the call, so this one never runs twice.

A create in Claude Code's PowerShell tool is DENIED outright, chained or not, and
the agent is sent to the Bash tool (ai-config#6997). Its commands are found with
`scripts/lib/pwshcmd.py`, because PowerShell read as Bash gave wrong answers both
ways. A `bash -c "..."` run there is checked as Bash.

## The hand-off to configure-repo

An ALLOWED create (the ruleset is chained) gets `additionalContext` naming the
`configure-repo` skill, which owns every later setup step: wiring AGENTS.md to
ai-config, the baseline gha CI, the review workflows, Pages and the first PR.
On 2026-12-09 a session created Morrison-Lab/dsa and Morrison-Lab/afl with the
ruleset correctly chained, followed `repo-templates.md`, and planned no further
setup; Ezra asked "are you using the repo config skill?". No deny can see a
step skipped in a later turn, so this is context, not a deny: it arrives at
the one moment every creating session passes through.

## Why there is no escape variable

The discharge costs one `&& ...` on the same line. An escape variable would
become the reflex answer to the deny, which is the outcome the hook exists to
prevent (`feedback-fix-wrong-gate-never-override`). A repository that truly
should have no ruleset is a decision for Ezra, made by applying and then
deleting the ruleset by hand.

## Limits

These are the known gaps. Shell has more spellings than this hook reads, so it
stops an ordinary mistake and leaves the rest to the daily run named below.

* A repository created in the GitHub web UI, by another tool (`curl`, a
  script), by a GraphQL
  mutation read from a file, standard input, a heredoc or a variable, or by
  the `@claude` agent is not seen. The daily
  `.github/workflows/org-rulesets.yml` run is the backstop for those, but it
  sees private repositories only once the `RULESET_AUDIT_TOKEN` secret is set,
  and then only the ones that token can see.
* A create inside a quoted `"$(...)"` or backticks, or behind a wrapper that
  takes its own arguments (`timeout 60 gh ...`), is not seen. An applier there is
  not seen either, so its create is denied: run the applier directly.
* A create in `eval`, or in a heredoc fed to a shell (`bash <<EOF`), is not seen.
* In the PowerShell tool, a create in `Invoke-Expression`, a nested `pwsh -Command`,
  `cmd /c`, or a `$(...)` inside a double-quoted string is not seen.
* One variable holding the whole `owner/name` (`gh repo create "$repo"`) cannot
  be read, so it counts as no owner. `Morrison-Lab/$name` and `$owner/$name`
  work, spelled the same in both steps.
* A script path held in a variable (`bash "$A"`) is not seen as an applier.
* The `gh api` parsing covers the ordinary spellings, not every one gh accepts.
  Short flags joined to `-i` (`-if name=x`) are not read, and a GraphQL block
  string or comment can hide a create or look like one. This hook stops an
  honest mistake; the daily run, within the limit above, catches what gets
  past it in Morrison-Lab.
* `create_repository` is refused from every MCP server, one for another forge
  included, because the tool's name does not say which forge it writes to.
* A fork is out of scope here and in that run: lab forks follow upstream.
* The hook does not check that the applier SUCCEEDED or comes after the create.
  Chain it after the create with `&&` so a failed apply fails the command visibly.
  A redirection's file name (`2> x`) is read as one of the applier's arguments.
* Fails OPEN on an unreadable payload, a command `shellcmd` cannot parse (such
  as one with `<<` inside a quoted multi-line message) or a broken `shellcmd`
  import (one stderr line), like the other Bash-parsing hooks here.
"""
import json
import ntpath
import os
import re
import shlex
import sys

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from pwshcmd import pwsh_commands
    from shellcmd import simple_commands, strip_env, shell_c_expansions
except Exception as _exc:  # broken install: degrade, never block every call
    print(f"require-ruleset-on-repo-create: cannot load its command parsers "
          f"({_exc}); no gate will run", file=sys.stderr)
    pwsh_commands = simple_commands = strip_env = shell_c_expansions = None

SHELL_TOOLS = frozenset({"Bash", "bash", "run_command", "execute_command",
                         "terminal", "shell"})
RX_MCP_CREATE = re.compile(r"mcp__.+__create_repository")
API_ROOT = r"(?:https://api\.github\.com)?/?"
RX_API_CREATE = re.compile(
    API_ROOT +
    r"(?:orgs/[^/\s]+/repos|user/repos|repos/[^/\s]+(?:/[^/\s]+)?/generate)"
    r"/?(?:\?.*)?")
RX_EXPANSION_OR_SLASH = re.compile(r"\$\{[^{}]*\}|\$\([^()]*\)|/")
RX_GRAPHQL = re.compile(API_ROOT + r"graphql/?(?:\?.*)?")
RX_GRAPHQL_CREATE = re.compile(r"\b(?:createRepository|cloneTemplateRepository)\s*\(")
RX_GRAPHQL_STRING = re.compile(r'"(?:[^"\\]|\\.)*"', re.DOTALL)
FIELD_FLAGS = ("-f", "-F", "--field", "--raw-field")
SHELLS = frozenset({"bash", "sh", "zsh", "dash"})
# gh repo create flags that take a value, so their value is not the repo name.
VALUE_FLAGS = frozenset({
    "-d", "--description", "-h", "--homepage", "-g", "--gitignore",
    "-l", "--license", "-p", "--template", "-r", "--remote", "-s", "--source",
    "-t", "--team",
})
# The organization apply-all.sh works on unless it is given --org.
APPLIER_ORG = "Morrison-Lab"
# Quarto templates whose repositories publish to gh-pages, so Pages is part of
# creating them (2026-12-13, data571: created and protected without Pages). `qet`
# publishes an example page and its PR previews (2026-12-17, qwx: ai-config#7388).
# `rpt` is left out because its owner is asked first.
PAGES_TEMPLATES = frozenset({"qwt", "qbt", "qmt", "qet"})

HOOK_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def applier_path() -> str:
    """The applier beside this hook, quoted for a shell, or a placeholder if this copy has none.

    A cloud session hands the command to another computer, where its own path is wrong,
    so it gets a placeholder too.
    """
    if os.environ.get("CLAUDE_CODE_REMOTE", "").lower() == "true":
        return "<plugin root on the host that runs this>/examples/branch-rulesets/apply-all.sh"
    path = os.path.join(HOOK_ROOT, "examples", "branch-rulesets", "apply-all.sh")
    if os.path.isfile(path):
        return shlex.quote(path.replace(os.sep, "/"))
    return "<ai-config>/examples/branch-rulesets/apply-all.sh"


DENY_BASH = (
    "BLOCKED: creating a repository{name} without naming its owner and applying a "
    "branch ruleset to that same repository in the same command.\n\n"
    "Every new repository gets a ruleset at creation "
    "(shared/workflow/repo-templates.md; Morrison-Lab/answer-space shipped "
    "without one on 2026-11-17, and 32 qwt course repos on 2026-11-12, "
    "ai-config#5610).\n\n"
    "Chain the applier onto the create, from a host with repo admin (a cloud "
    "session gets 403 on ruleset writes):\n"
    "  gh repo create {full} ... && "
    "{applier} --org {owner} --apply {short}\n"
    "or, for a repo made from a template, run the template's own "
    "`.github/scripts/apply-rulesets.sh {full}` in the same chain. Then verify "
    "with `gh api repos/{full}/rules/branches/main` (not `[]`).\n\n"
    "Write `owner/name` with its slash, as in `Morrison-Lab/$name`: this hook "
    "cannot read a single variable that holds both. Run the applier by its own "
    "file name, not from a variable or behind `timeout` or another wrapper."
)
CHAIN = (
    "  gh repo create <owner>/<name> ... && "
    f"{applier_path()} --org <owner> --apply <name>\n"
    "using the matching template (shared/workflow/repo-templates.md)."
)
DENY_API = (
    "BLOCKED: creating a repository with `gh api`. This hook cannot tell from "
    "the call which repository it makes, so it cannot check that the repository "
    "gets a branch ruleset (Morrison-Lab/answer-space shipped without one on "
    "2026-11-17; ai-config#5610).\n\n"
    "Create it from a host with repo admin as one Bash chain:\n" + CHAIN + "\n\n"
    "If you were only listing repositories, add `-X GET`."
)
DENY_POWERSHELL = (
    "BLOCKED: creating a repository in the PowerShell tool, where this hook cannot "
    "check that the repository gets a branch ruleset (ai-config#6997).\n\n"
    "Run it in the Bash tool, from a host with repo admin, as one chain:\n" + CHAIN
)
DENY_MCP = (
    "BLOCKED: `{tool}` creates a repository without a branch ruleset, and this "
    "hook cannot know that a later call will add one "
    "(Morrison-Lab/answer-space shipped with none on 2026-11-17; "
    "ai-config#5610).\n\n"
    "Create it from a host with repo admin (a Remote Control session) as one "
    "Bash chain:\n" + CHAIN
)
# The Pages deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
DENY_PAGES_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages", "require-ruleset-pages.md")
DENY_PAGES_FALLBACK = ("BLOCKED: creating {full} from the template {tmpl} with no Pages setup in the "
                       "same command. Turn Pages on in this session (shared/workflow/repo-templates.md).")


def deny_pages_template() -> str:
    """The Pages deny text, read from DENY_PAGES_FILE; the fallback if it cannot be read."""
    try:
        with open(DENY_PAGES_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError as exc:
        print(f"require-ruleset-on-repo-create: cannot read {DENY_PAGES_FILE} ({exc})", file=sys.stderr)
        return DENY_PAGES_FALLBACK


CONFIGURE_NEXT = (
    "The ruleset is chained onto the create of {names}. Creation is only the first "
    "step: run the `configure-repo` skill on the new repository next "
    "(skills/configure-repo/SKILL.md). Its first PR wires AGENTS.md to "
    "ai-config, adds the baseline gha CI and review workflows and the "
    "repo's own notes."
)


def _program(argv):
    """Name of the program a simple command runs, looking through a shell, and its arguments."""
    _env, rest = strip_env(argv)
    if not rest:
        return None, []
    prog = os.path.basename(rest[0]).removesuffix(".exe")
    if prog in SHELLS:
        # `-o`, alone or last in a cluster like `-euo`, takes the next word.
        script = next((i for i, t in enumerate(rest) if i and not t.startswith("-")
                       and not re.fullmatch(r"-\w*o", rest[i - 1])), None)
        if script:
            return os.path.basename(rest[script]), rest[script + 1:]
    return prog, rest[1:]


def _split_short_flags(args):
    """`gh repo create` arguments with `-cp V` and `-pV` written as `-c -p V`."""
    split = []
    is_value = False
    for tok in args:
        if is_value:
            split.append(tok)
            is_value = False
            continue
        while re.match("-[cy][a-z]", tok):  # the only short flags with no value
            split.append(tok[:2])
            tok = "-" + tok[2:]
        if tok[:2] in VALUE_FLAGS and len(tok) > 2:
            split += [tok[:2], tok[2:].removeprefix("=")]
        else:
            split.append(tok)
            is_value = tok in VALUE_FLAGS
    return split


def _create_target(args):
    """For `gh` argv after the program: the repo name if this is `repo create`."""
    if len(args) < 2 or args[0] != "repo" or args[1] not in ("create", "new"):
        return None
    rest = _split_short_flags(args[2:])
    if "--help" in rest:
        return None
    skip = False
    for tok in rest:
        if skip:
            skip = False
            continue
        if tok.startswith("-"):
            if tok in VALUE_FLAGS:
                skip = True
            continue
        return tok
    return ""


def _split_path(path):
    """Splits on slashes, except inside `${...}` or `$(...)`."""
    cuts = [m.start() for m in RX_EXPANSION_OR_SLASH.finditer(path) if m[0] == "/"]
    return [path[a + 1:b] for a, b in zip([-1, *cuts], [*cuts, len(path)])]


def _full_name(target):
    """`owner/name` for any form gh takes: a name, HOST/OWNER/REPO or a clone URL."""
    path = re.sub(r"^[\w.-]+@[\w.-]+:", "", target)  # an SSH clone URL's host
    parts = _split_path(path.rstrip("/").removesuffix(".git"))[-2:]
    if len(parts) == 2:
        return "/".join(parts)
    # A lone variable may hold the owner too, so it is not shown as the name.
    return "<owner>/<name>" if "$" in target or not target else f"<owner>/{parts[0]}"


def _api_method_and_fields(args):
    """Return a `gh api` call's explicit method (or None) and its fields."""
    method, fields = None, []
    for i, tok in enumerate(args):
        flag, value = tok, args[i + 1] if i + 1 < len(args) else ""
        if tok.startswith("--") and "=" in tok:
            flag, value = tok.split("=", 1)
        elif tok[:2] in ("-X", "-f", "-F") and len(tok) > 2:
            flag, value = tok[:2], tok[2:].removeprefix("=")
        if flag in ("-X", "--method"):
            method = value.upper()
        elif flag in FIELD_FLAGS:
            fields.append(value)
    return method, fields


def _has_input(args):
    return any(a.split("=", 1)[0] == "--input" for a in args)


def _api_method(args):
    """The method a `gh api` call uses: POST once it has a field or a body."""
    method, fields = _api_method_and_fields(args)
    return method or ("POST" if fields or _has_input(args) else "GET")


def _is_graphql_create(field):
    """Says whether a `gh api graphql` field is a query that creates a repository."""
    key, _, query = field.partition("=")
    return key == "query" and bool(RX_GRAPHQL_CREATE.search(RX_GRAPHQL_STRING.sub("", query)))


def _is_api_create(args):
    """For `gh` argv after the program: whether `gh api` creates a repository."""
    if args[:1] != ["api"]:
        return False
    if any(RX_GRAPHQL.fullmatch(a) for a in args):
        _method, fields = _api_method_and_fields(args)
        return any(_is_graphql_create(f) for f in fields)
    return any(RX_API_CREATE.fullmatch(a) for a in args) and _api_method(args) == "POST"


def _template(args):
    """Lower-case short name of the template a create copies, or None."""
    args = _split_short_flags(args)
    for i, tok in enumerate(args):
        if tok in ("--template", "-p") and i + 1 < len(args):
            return _short_name(args[i + 1])
        if tok.startswith("--template="):
            return _short_name(tok.split("=", 1)[1])
    return None


def _short_name(repo):
    """Lower-case name of a repository, without its owner, for any form gh takes."""
    return _split_path(_full_name(repo))[-1].lower()


def _fold(name):
    """Folds case as GitHub does, except in an owner or name that holds a shell variable."""
    return "/".join(part if "$" in part else part.lower() for part in _split_path(name))


def _writes_to(endpoint, args, full):
    """Says whether a `gh api` call writes to this repository's `endpoint`."""
    if args[:1] != ["api"] or _api_method(args) not in ("POST", "PUT"):
        return False
    wanted = f"repos/{_fold(full)}/{endpoint}"
    paths = [re.sub("^" + API_ROOT, "", a).removesuffix("/") for a in args]
    return any(_fold(path) == wanted for path in paths)


def _sets_pages(prog, args, full):
    if prog != "gh" or not _writes_to("pages", args, full):
        return False
    # An empty write to the endpoint configures nothing: it must set the
    # source branch or make the site public.
    _method, fields = _api_method_and_fields(args)
    return _has_input(args) or any(f.startswith(("source[", "public=")) for f in fields)


def _applies(prog, args, full):
    if prog == "apply-rulesets.sh":
        # `args` can also hold a redirection, so look anywhere.
        return _fold(full) in map(_fold, args)
    if prog == "apply-all.sh":
        # It takes bare names and looks for them in one organization.
        org = APPLIER_ORG
        if "--org" in args[:-1]:
            i = args.index("--org")
            org = args[i + 1]
            args = args[:i] + args[i + 2:]
        names = {_fold(f"{org}/{a.split('=', 1)[0]}") for a in args}
        return "--apply" in args and _fold(full) in names
    return prog == "gh" and _writes_to("rulesets", args, full)


def check_bash(command):
    """Return a deny reason, or None."""
    reason, _created = _scan_bash(command)
    return reason


def _scan_bash(command):
    """Return (deny reason or None, names of creates whose ruleset is chained)."""
    created = []
    if simple_commands is None or "repo" not in command.lower():
        return None, created
    # A create wrapped in `bash -c '...'` is one opaque token to shlex, so
    # every command line reachable through a shell's -c is parsed too
    # (review on ai-config#5764). The discharge may sit in any of them.
    parsed = []
    for line in shell_c_expansions(command):
        cmds = simple_commands(line)
        if cmds is None:
            print("require-ruleset-on-repo-create: cannot parse the command; not checked",
                  file=sys.stderr)
        parsed.extend(_program(argv) for argv in cmds or [])
    for prog, args in parsed:
        if prog != "gh":
            continue
        if _is_api_create(args):
            return DENY_API, []
        target = _create_target(args)
        if target is None:
            continue
        full = _full_name(target)
        owner, short = _split_path(full)
        # Both reasons go in one refusal, so that one retry can fix both.
        reasons = []
        if not any(_applies(p, a, full) for p, a in parsed):
            reasons.append(DENY_BASH.format(name=f" {target}" if target else "",
                                            full=full, owner=owner, short=short,
                                            applier=applier_path()))
        tmpl = _template(args)
        if (tmpl in PAGES_TEMPLATES
                and not any(_sets_pages(p, a, full) for p, a in parsed)):
            reasons.append(deny_pages_template().format(
                full=full, tmpl=tmpl, owner=owner, short=short, applier=applier_path()))
        if reasons:
            return "\n\n".join(reasons), []
        created.append(target)
    return None, created


def _scan_powershell(command):
    """Return what _scan_bash does, for a PowerShell command.

    Every create is refused, chained or not, so no PowerShell chain is ever
    checked. A command handed to a shell (`bash -c "..."`) is Bash, and is
    checked as Bash.
    """
    created = []
    if pwsh_commands is None or "repo" not in command.lower():
        return None, created
    for program, *args in pwsh_commands(command):
        prog = ntpath.basename(program).lower().removesuffix(".exe")
        if prog == "gh" and (_is_api_create(args) or _create_target(args) is not None):
            return DENY_POWERSHELL, []
        if prog in SHELLS:
            reason, chained = _scan_bash(shlex.join([prog, *args]))
            if reason:
                return reason, []
            created += chained
    return None, created


def decide(payload):
    """Return (deny reason or None, additionalContext or None)."""
    tool = payload.get("tool_name") or ""
    if RX_MCP_CREATE.fullmatch(tool):
        return DENY_MCP.replace("{tool}", tool), None
    if tool in SHELL_TOOLS or tool == "PowerShell":
        cmd = (payload.get("tool_input") or {}).get("command", "")
        if isinstance(cmd, str):
            scan = _scan_powershell if tool == "PowerShell" else _scan_bash
            reason, created = scan(cmd)
            if reason:
                return reason, None
            if created:
                return None, CONFIGURE_NEXT.format(names=", ".join(created))
    return None, None


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        print(f"require-ruleset-on-repo-create: unreadable payload ({exc})",
              file=sys.stderr)
        return 0
    reason, context = decide(payload)
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}))
    elif context:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": context,
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
