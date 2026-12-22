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
`scripts/lib/shellcmd.py`, so an echoed, grepped or heredoc-quoted create is
inert) is DENIED unless the create names the repository's owner and one of the
command's other steps applies a ruleset to that same repository:

* `apply-all.sh --apply <name>`, the org-wide applier in
  `examples/branch-rulesets/`. It takes bare names and looks for them in
  Morrison-Lab or the organization its `--org` names; or
* `apply-rulesets.sh <owner>/<name>`, the per-repository applier every
  template carries in `.github/scripts/`. Without that argument it works on
  whatever checkout it runs in, so it does not count; or
* a `gh api` POST or PUT to `repos/<owner>/<name>/rulesets`.

A create with no owner lands in the account `gh` is signed in to, which the
hook cannot see, so it could not tell whether the ruleset reaches it.

`gh repo create --help` is not a create and passes.

A create sent through `gh api` is DENIED outright: a write to
`orgs/<org>/repos`, `user/repos` or `repos/<owner>/<template>/generate`, or a
GraphQL `createRepository` or `cloneTemplateRepository` mutation given on the
command line. Which repository such a call makes can depend on a body, a
variable or the signed-in account, and `gh repo create` does the same work.

A create in the PowerShell tool is DENIED outright too. PowerShell's grammar is
not Bash's, so a chain there cannot be checked; the Bash tool runs the same one.
The one exception is a chain given to `bash -c`, which is Bash and is read as such.

An MCP `create_repository` tool is DENIED outright, whatever its server is
called (`mcp__github__`, `mcp__github-local__`, a connector's id). No MCP tool
writes a ruleset, so a repository created through one would be left
unprotected by construction; create it from a host with repo admin (Remote
Control) as a `gh repo create ... && apply-all.sh --apply ...` chain.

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

* A repository created in the GitHub web UI, by another tool (`curl`, a
  script), by a GraphQL mutation read from a file, or by the `@claude` agent is
  not seen. The daily `.github/workflows/org-rulesets.yml` run is the backstop
  for those, but it sees private repositories only once the
  `RULESET_AUDIT_TOKEN` secret is set.
* A create inside a quoted `"$(...)"` or backticks, or behind a wrapper that
  takes its own arguments (`timeout 60 gh ...`), is not seen. An applier there is
  not seen either, so its create is denied: run the applier directly.
* One variable holding the whole `owner/name` (`gh repo create "$repo"`) cannot
  be read, so it counts as no owner. `Morrison-Lab/$name` and `$owner/$name`
  work, spelled the same in both steps.
* A script path held in a variable (`bash "$A"`) is not seen as an applier.
* In PowerShell, a here-string that holds a quotation mark can make text about
  `gh repo create` look like a create. A `gh api` create there is read as Bash.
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
* Fails OPEN on an unreadable payload or a broken `shellcmd` import (one
  stderr line), like the other Bash-parsing hooks here.
"""
import json
import os
import re
import sys

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from shellcmd import simple_commands, strip_env, shell_c_expansions
except Exception as _exc:  # broken install: degrade, never block every call
    print(f"require-ruleset-on-repo-create: cannot load scripts/lib/shellcmd.py "
          f"({_exc}); no gate will run", file=sys.stderr)
    simple_commands = strip_env = shell_c_expansions = None

SHELL_TOOLS = frozenset({"Bash", "bash", "PowerShell", "run_command",
                         "execute_command", "terminal", "shell"})
RX_MCP_CREATE = re.compile(r"mcp__.+__create_repository")
RX_API_CREATE = re.compile(
    r"(?:https://api\.github\.com)?/?"
    r"(?:orgs/[^/\s]+/repos|user/repos|repos/[^/\s]+/[^/\s]+/generate)"
    r"/?(?:\?.*)?")
# `gh repo create` where a PowerShell command can start, by name or by path.
RX_POWERSHELL_CREATE = re.compile(
    r"""(?:^|[;{(=&|])[ \t]*(?:["'][^"'\n]*[\\/]|[^\s;{(=&|"']*[\\/])?"""
    r"""gh(?:\.exe)?["']?[ \t]+repo[ \t]+(?:create|new)\b(?!.*--help)""", re.MULTILINE)
RX_POWERSHELL_STRING = re.compile(r"""'[^']*'|"[^"]*\"""")
RX_GRAPHQL = re.compile(r"(?:https://api\.github\.com)?/?graphql")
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
RX_RULESETS = re.compile(r"repos/([^/\s]+)/([^/\s]+)/rulesets/?$")
RX_PAGES = re.compile(r"repos/([^/\s]+)/([^/\s]+)/pages/?$")
# Templates whose repositories are websites, so Pages is part of creating them
# (2026-12-13, data571: created and protected without Pages).
SITE_TEMPLATES = frozenset({"qwt", "qbt"})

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
    "<ai-config>/examples/branch-rulesets/apply-all.sh --org {owner} --apply {short}\n"
    "or, for a repo made from a template, run the template's own "
    "`.github/scripts/apply-rulesets.sh {full}` in the same chain. Then verify "
    "with `gh api repos/{full}/rules/branches/main` (not `[]`).\n\n"
    "Write `owner/name` with its slash, as in `Morrison-Lab/$name`: this hook "
    "cannot read a single variable that holds both. Run the applier by its own "
    "file name, not from a variable or behind `timeout` or another wrapper."
)
CHAIN = (
    "  gh repo create <owner>/<name> ... && "
    "<ai-config>/examples/branch-rulesets/apply-all.sh --org <owner> --apply <name>\n"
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
    "BLOCKED: creating a repository in PowerShell. This hook reads Bash, so it "
    "cannot check here that the repository gets a branch ruleset "
    "(ai-config#5610).\n\n"
    "Run it in the Bash tool, from a host with repo admin, as one chain:\n" + CHAIN
)
DENY_MCP = (
    "BLOCKED: `{tool}` cannot give the new repository a branch ruleset, and no "
    "other MCP tool can, so the "
    "repository would ship with an unprotected default branch "
    "(Morrison-Lab/answer-space, 2026-11-17; ai-config#5610).\n\n"
    "Create it from a host with repo admin (a Remote Control session) as one "
    "Bash chain:\n" + CHAIN
)
# The Pages deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
DENY_PAGES_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages", "require-ruleset-pages.md")
DENY_PAGES_FALLBACK = ("BLOCKED: creating {full} from the site template {tmpl} with no Pages setup in the "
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
        script = next((i for i, t in enumerate(rest) if i and not t.startswith("-")), None)
        if script:
            return os.path.basename(rest[script]), rest[script + 1:]
    return prog, rest[1:]


def _split_short_flags(args):
    """`gh repo create` arguments with `-cp V` and `-pV` written as `-c -p V`."""
    split = []
    for tok in args:
        if re.match("-c[a-z]", tok):  # -c is the only short flag with no value
            split.append("-c")
            tok = "-" + tok[2:]
        if tok[:2] in VALUE_FLAGS and len(tok) > 2:
            split += [tok[:2], tok[2:].removeprefix("=")]
        else:
            split.append(tok)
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


def _full_name(target):
    """`owner/name` for any form gh takes: a name, HOST/OWNER/REPO or a clone URL."""
    parts = re.split("[/:]", target.rstrip("/").removesuffix(".git"))[-2:]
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
    """Short name of the template a create copies, or None."""
    args = _split_short_flags(args)
    for i, tok in enumerate(args):
        if tok in ("--template", "-p") and i + 1 < len(args):
            return args[i + 1].split("/")[-1]
        if tok.startswith("--template="):
            return tok.split("=", 1)[1].split("/")[-1]
    return None


def _writes_to(pattern, args, full):
    """Says whether a `gh api` call writes to this repository's `pattern` endpoint."""
    if args[:1] != ["api"] or _api_method(args) not in ("POST", "PUT"):
        return False
    matches = [m for m in map(pattern.search, args) if m]
    return any(f"{m[1]}/{m[2]}".lower() == full.lower() for m in matches)


def _sets_pages(prog, args, full):
    if prog != "gh" or not _writes_to(RX_PAGES, args, full):
        return False
    # An empty write to the endpoint configures nothing: it must set the
    # source branch or make the site public.
    _method, fields = _api_method_and_fields(args)
    return _has_input(args) or any(f.startswith(("source[", "public=")) for f in fields)


def _applies(prog, args, full):
    if prog == "apply-rulesets.sh":
        # `args` can also hold a redirection, so look anywhere.
        return full.lower() in [a.lower() for a in args]
    if prog == "apply-all.sh":
        # It takes bare names and looks for them in one organization.
        org = args[args.index("--org") + 1] if "--org" in args[:-1] else APPLIER_ORG
        names = {f"{org}/{a.split('=', 1)[0]}".lower() for a in args}
        return "--apply" in args and full.lower() in names
    return prog == "gh" and _writes_to(RX_RULESETS, args, full)


def check_bash(command):
    """Return a deny reason, or None."""
    reason, _created = _scan_bash(command)
    return reason


def _is_powershell_create(command):
    """Whether a PowerShell command creates a repository, ignoring text in strings."""
    # A quoted path to gh is the program itself, so that string stays.
    bare = RX_POWERSHELL_STRING.sub(
        lambda m: m[0] if m[0][1:-1].endswith(("gh", "gh.exe")) else '""', command)
    return bool(RX_POWERSHELL_CREATE.search(bare))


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
        if cmds:
            parsed.extend(_program(argv) for argv in cmds)
    for prog, args in parsed:
        if prog != "gh":
            continue
        if _is_api_create(args):
            return DENY_API, []
        target = _create_target(args)
        if target is None:
            continue
        full = _full_name(target)
        if any(_applies(p, a, full) for p, a in parsed):
            tmpl = _template(args)
            if (tmpl in SITE_TEMPLATES
                    and not any(_sets_pages(p, a, full) for p, a in parsed)):
                return deny_pages_template().format(full=full, tmpl=tmpl), []
            created.append(target)
            continue
        owner, short = full.split("/", 1)
        return DENY_BASH.format(name=f" {target}" if target else "",
                                full=full, owner=owner, short=short), []
    return None, created


def decide(payload):
    """Return (deny reason or None, additionalContext or None)."""
    tool = payload.get("tool_name", "")
    if RX_MCP_CREATE.fullmatch(tool):
        return DENY_MCP.replace("{tool}", tool), None
    if tool in SHELL_TOOLS:
        cmd = (payload.get("tool_input") or {}).get("command", "")
        if isinstance(cmd, str):
            if tool == "PowerShell" and _is_powershell_create(cmd):
                return DENY_POWERSHELL, None
            reason, created = _scan_bash(cmd)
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
