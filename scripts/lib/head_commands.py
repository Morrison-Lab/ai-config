"""Decide whether a shell command may run on a cluster head (login) node.

A head node is for submitting jobs. This is an allowlist, because the list of
programs that compute has no end: the denylist it replaces named R, quarto and
python, and `curl`, `git clone` and `uv run` passed it (ai-config#7110).

Allowed: the queue commands, shell built-ins, looking at and editing files,
light git, and ssh/scp to another machine. Anything else needs a job.

It reads the command with scripts/lib/shellcmd.py, so a word inside a quoted
argument is not taken for a program. It is a guard against habit, not a
security boundary: an allowed `awk` can still burn a CPU.
"""
import os
import re

from shellcmd import command_program, shell_c_expansions, simple_commands

QUEUE = set("sbatch squeue scancel sinfo sacct srun salloc scontrol".split())
BUILTINS = set(
    "cd pwd echo printf test [ [[ ]] true false : export set unset source . "
    "read wait exit return shift local umask ulimit type which hostname uname "
    "whoami id groups date nproc lscpu free df uptime who quota sleep ps kill "
    "pkill break continue".split()
)
FILES = set(
    "ls cat head tail less grep rg sed awk sort uniq cut tr jq diff cmp wc stat "
    "file find tee mkdir rmdir cp mv rm ln touch chmod basename dirname "
    "realpath readlink".split()
)
REMOTE = {"ssh", "scp"}
ALLOWED = QUEUE | BUILTINS | FILES | REMOTE
GIT_LIGHT = set(
    "status log diff show branch rev-parse remote config add commit push fetch "
    "pull checkout switch ls-files ls-remote describe stash restore".split()
)
GIT_OPTS_WITH_ARG = {"-C", "-c", "--git-dir", "--work-tree"}
SHELLS = {"bash", "sh", "zsh", "dash"}
HEADERS = {"for", "case", "select"}
REDIRECTS = re.compile(r"^[0-9&]*[<>][<>&|]*$")
SUBSTITUTION = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")
UNPARSED = "a command this guard cannot parse (split it into simpler ones)"


def _git_problem(args):
    """The label of a git call that is not light, else None."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in GIT_OPTS_WITH_ARG else 1
    if i >= len(args) or args[i] in GIT_LIGHT:
        return None
    return f"git {args[i]}"


def _argv_problem(argv):
    """The label of the disallowed program one simple command runs, else None."""
    if not argv or argv[0] in HEADERS:
        return None
    i = command_program(argv)
    while i < len(argv) and REDIRECTS.match(argv[i]):
        i += 2                 # a redirection and its target, not a program
    if i >= len(argv):
        return None
    name, args = os.path.basename(argv[i]), argv[i + 1:]
    if i and argv[i - 1] == "command" and name in ("-v", "-V"):
        return None
    if name == "git":
        return _git_problem(args)
    if name in SHELLS and any(re.match(r"^-[a-z]*c$", a) for a in args):
        return None            # its inner string is judged on its own
    if name == "find" and {"-exec", "-execdir", "-ok", "-okdir"} & set(args):
        return "find -exec"
    if name in ALLOWED or name.startswith("condor_"):
        return None
    return name


def _pieces(argv):
    """Split one argv at process substitutions, whose insides also run."""
    piece = []
    for token in argv:
        if token in ("<(", ">("):
            yield piece
            piece = []
        else:
            piece.append(token)
    yield piece


def _substitutions(argv):
    """Commands inside `$(...)` or backticks that the parser left in a token.

    Works from the innermost outward. A lone word is skipped: HTCondor's
    `$(Process)` and awk's `$(NF)` look the same as a command there.
    """
    text = " ".join(argv)
    while match := SUBSTITUTION.search(text):
        inner = (match.group(1) or match.group(2) or "").strip()
        if inner and not re.fullmatch(r"\w+", inner):
            yield inner
        text = text[:match.start()] + "X" + text[match.end():]


def head_violation(command):
    """The first program in `command` a head node may not run, else None."""
    for text in shell_c_expansions(command):
        commands = simple_commands(text)
        if commands is None:
            return UNPARSED
        for argv in commands:
            for piece in _pieces(argv):
                problem = _argv_problem(piece)
                if problem:
                    return problem
            for inner in _substitutions(argv):
                problem = head_violation(inner)
                if problem:
                    return problem
    return None
