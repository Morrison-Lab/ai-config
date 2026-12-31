"""Decide whether a shell command may run on a cluster head (login) node.

A head node is for submitting jobs. This is an allowlist, because the list of
programs that compute has no end. The check it replaces named only R and
quarto on the head itself, so `curl`, `git clone`, `python3` and `uv run`
passed there (ai-config#7110).

Allowed: the queue commands, common shell built-ins, looking at and editing
files, light git, and ssh/scp to another machine. Anything else needs a job.

scripts/lib/shellcmd.py splits the text into commands, so a word inside a
quoted argument is not taken for a program. `normalize` first replaces the
syntax that splitter was not written for. It is a guard against habit, not a
security boundary: an allowed `awk` can still burn a CPU.
"""
import os
import re

from shellcmd import (ENV_ASSIGNMENT, RX_HEREDOC_OPEN, SHELL_KEYWORDS, _comment_free,
                      _heredoc_free, heredoc_terminator, simple_commands)

QUEUE = set("sbatch squeue scancel sinfo sacct srun salloc scontrol sstat sprio sshare seff".split())
BUILTINS = set(
    "cd pwd pushd popd dirs echo printf test [ true false : export set unset "
    "declare typeset readonly let shopt alias unalias source . module read "
    "mapfile readarray getopts trap wait jobs bg fg disown history hash exit "
    "return shift local umask ulimit break continue type which hostname uname "
    "whoami id groups date seq nproc lscpu free df uptime who quota sleep ps "
    "kill pkill man clear".split()
)
FILES = set(
    "ls tree cat head tail less more nano vi vim grep rg sed awk sort uniq cut "
    "tr column jq diff cmp wc stat file du find tee mkdir rmdir mktemp cp mv rm "
    "ln touch chmod basename dirname realpath readlink".split()
)
REMOTE = {"ssh", "scp"}
ALLOWED = QUEUE | BUILTINS | FILES | REMOTE
GIT_LIGHT = set(
    "status log diff show branch tag rev-parse remote config add mv rm commit "
    "push fetch pull checkout switch ls-files ls-remote describe stash restore".split()
)
GIT_OPTS_WITH_ARG = {"-C", "-c", "--git-dir", "--work-tree"}
# A program that runs the command after it, with its options that take a value.
WRAPPERS = {
    "command": set(), "nohup": set(), "time": {"-f", "-o"}, "exec": {"-a"},
    "builtin": set(), "setsid": set(), "env": {"-u", "-C"}, "sudo": {"-u", "-g"},
    "timeout": {"-k", "-s"}, "nice": {"-n"}, "ionice": {"-c", "-n"},
    "stdbuf": {"-i", "-o", "-e"},
}
DURATION = re.compile(r"^\d+(\.\d+)?[smhd]?$")
SHELLS = {"bash", "sh", "zsh", "dash"}
DASH_C = re.compile(r"^-[a-z]*c$")
SHELL_ON_STDIN = re.compile(r"^(?:ba|z|da)?sh(?:\s+-[a-z]+)*$")
HEADERS = {"for", "case", "select"}
REDIRECT = re.compile(r"^[<>&|]*[<>][<>&|]*$")
MAX_DEPTH = 20
UNPARSED = "a command this guard cannot parse (split it into simpler ones)"

# ssh options that take an argument (OpenSSH ssh(1)).
SSH_OPTS_WITH_ARG = set("BbcDEeFIiJLlmOoPpQRSWw")

# shellcmd's splitter dequotes before it looks for operators, so a quoted `'|'`
# would split a command. `normalize` swaps the operators that quotes or a
# backslash make literal for private characters, and `commands` swaps them back.
# A quoted newline is swapped too, since the splitter turns every newline into `;`.
OPERATORS = "();|&<>\n"
# What `_heredoc_free` leaves of a heredoc, in quoted text too. A second pass
# would read the word after it as a delimiter and drop the commands that follow.
# A `<<` with no word to read, as in the code `1 << (n)`, was there from the start.
LEFTOVER = re.compile(r""" << (?=[ \t]*['"]?[^\s'"<>&|;()`$])""")
MASK = {ord(c): 0xE000 + n for n, c in enumerate(OPERATORS)}
UNMASK = {private: ord_c for ord_c, private in MASK.items()}

# One `|`-separated list of case patterns. No class may match `|`, or a long
# list backtracks exponentially.
_PATTERNS = r"\(?[^()\s;|]+(?:\s*\|\s*[^()\s;|]+)*\s*\)"
_CASE_HEAD = re.compile(r"\bcase\s+\S+\s+in\s+" + _PATTERNS)
_CASE_NEXT = re.compile(r";;\s*(?:" + _PATTERNS + r")?")
_FUNCTION = re.compile(r"(?:\bfunction\s+)?([\w-]+)\s*\(\s*\)")


def _closing(text, start):
    """Index just past the `)` that closes a `(` opened just before `start`."""
    depth, i = 1, start
    while i < len(text) and depth:
        if text[i] == "\\":
            i += 1
        elif text[i] in "'\"":
            end = text.find(text[i], i + 1)
            i = end if end > 0 else i
        else:
            depth += {"(": 1, ")": -1}.get(text[i], 0)
        i += 1
    return min(i, len(text))


def normalize(command):
    """(text, inner commands, function names) for one command.

    `text` is `command` without heredoc bodies and comments, with every
    command substitution, `<(...)`, arithmetic, array literal, `[[ ... ]]`,
    case pattern and function header replaced by a plain word. The commands
    inside substitutions come back separately, since they run too. Quoted text
    is left alone except that its operators are masked.
    """
    text = _comment_free(_heredoc_free(command))
    out, inner, functions = [], [], set()
    i, quoted = 0, False

    def replace(end, start, word):
        """Put `word` for the syntax ending at `end`; keep substitutions in it."""
        for match in re.finditer(r"\$\((?!\()", text[start:end]):
            begin = start + match.end()
            inner.append(text[begin:_closing(text, begin) - 1])
        out.append(word)
        return end

    while i < len(text):
        char, two = text[i], text[i:i + 2]
        word_start = i == 0 or text[i - 1] in " \t\n;&|("
        if two == "\\\n":
            i += 2             # a line continuation, which the shell deletes
        elif char == "\\":
            out.append(two.translate(MASK))
            i += 2
        elif char == '"':
            quoted = not quoted
            out.append(char)
            i += 1
        elif char == "'" and not quoted:
            end = text.find("'", i + 1)
            end = len(text) if end < 0 else end + 1
            out.append(LEFTOVER.sub(" ", text[i:end]).translate(MASK))
            i = end
        elif text.startswith("$((", i):
            i = replace(_closing(text, i + 2), i + 3, "0")
        elif two == "$(" or (two in ("<(", ">(") and not quoted):
            end = _closing(text, i + 2)
            inner.append(text[i + 2:end - 1])
            out.append("X")
            i = end
        elif char == "`":
            end = text.find("`", i + 1)
            end = len(text) if end < 0 else end
            inner.append(text[i + 1:end])
            out.append("X")
            i = end + 1
        elif quoted and (match := LEFTOVER.match(text, i)):
            out.append(" ")
            i = match.end()
        elif quoted:
            out.append(char.translate(MASK))
            i += 1
        elif text.startswith("<<<", i):
            out.append("<<<")
            i += 3
        elif two == "<<":
            out.append("<< '' ")   # an empty delimiter, which no pass reads as an opener
            i += 2
        elif two == "+=":
            i += 1             # `files+=(a)` is an assignment like `files=(a)`
        elif two == "((" and word_start:
            i = replace(_closing(text, i + 1), i + 2, "true")
        elif two == "=(":
            i = replace(_closing(text, i + 2), i + 2, "=X")
        elif two == "[[" and word_start and text.find("]]", i) > 0:
            i = replace(text.find("]]", i) + 2, i + 2, "true")
        elif word_start and (match := _CASE_HEAD.match(text, i)):
            out.append("true;")
            i = match.end()
        elif two == ";;":
            out.append(";")
            i = _CASE_NEXT.match(text, i).end()
        elif word_start and (match := _FUNCTION.match(text, i)):
            functions.add(match.group(1))
            i = match.end()
        else:
            out.append(char)
            i += 1
    return "".join(out), inner, functions


def _without_redirects(argv):
    """ARGV without its redirections, which name files rather than programs."""
    kept, i = [], 0
    while i < len(argv):
        if argv[i].isdigit() and i + 1 < len(argv) and REDIRECT.match(argv[i + 1]):
            i += 1             # the file descriptor of `2>file`
        elif REDIRECT.match(argv[i]):
            i += 2
        else:
            kept.append(argv[i])
            i += 1
    return kept


def _program(words):
    """Index of the program WORDS runs, past assignments, keywords and wrappers."""
    i = 0
    while i < len(words):
        name = os.path.basename(words[i])
        if words[i] in HEADERS:
            return len(words)  # `for f in a b`: words, not a program
        if name == "command" and words[i + 1:i + 2] in (["-v"], ["-V"]):
            return len(words)  # a lookup, which runs nothing
        if ENV_ASSIGNMENT.match(words[i]) or words[i] in SHELL_KEYWORDS:
            i += 1
        elif name in WRAPPERS:
            i += 1
            while i < len(words) and (words[i].startswith("-") or DURATION.match(words[i])):
                i += 2 if words[i] in WRAPPERS[name] else 1
        else:
            break
    return i


def _heredoc_bodies(command):
    """The body of each heredoc in `command`, in order."""
    bodies, position = [], 0
    while opener := RX_HEREDOC_OPEN.search(command, position):
        start = command.find("\n", max(opener.end(), position)) + 1
        end = heredoc_terminator(opener).search(command, start) if start else None
        bodies.append(command[start:end.start() if end else None] if start else "")
        position = opener.end()
        if end and "<<" not in command[opener.end():start]:
            position = end.end()
    return bodies


def commands(command, depth=0):
    """Yield (argv, program index, function names, heredoc) for each command run.

    Looks inside substitutions and `bash -c '...'`. The argv has no
    redirections, and is None where the text cannot be parsed. The heredoc is
    the body the command reads on standard input, or ''.
    """
    bodies = iter(_heredoc_bodies(command))
    text, inner, functions = normalize(command)
    split = simple_commands(text)
    if split is None or depth > MAX_DEPTH:
        yield None, 0, functions, ""
        return
    for argv in split:
        heredoc = "".join(next(bodies, "") for token in argv if token == "<<")
        words = [word.translate(UNMASK) for word in _without_redirects(argv)]
        i = _program(words)
        if i >= len(words):
            continue
        yield words, i, functions, heredoc
        if os.path.basename(words[i]) in SHELLS:
            flag = next((k for k in range(i + 1, len(words)) if DASH_C.match(words[k])), None)
            inner.extend(words[flag + 1:flag + 2] if flag else [])
    for script in inner:
        yield from commands(script, depth + 1)


def _git_problem(args):
    """The label of a git call that is not light, else None."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in GIT_OPTS_WITH_ARG else 1
    if i >= len(args) or args[i] in GIT_LIGHT:
        return None
    return f"git {args[i]}"


def _problem(name, args, functions):
    """The label of a disallowed program, else None."""
    if name == "git":
        return _git_problem(args)
    if name in SHELLS and any(DASH_C.match(a) for a in args):
        return None            # `commands` yields its inner string
    if name == "find" and {"-exec", "-execdir", "-ok", "-okdir"} & set(args):
        return "find -exec"
    if name in ALLOWED or name in functions or name.startswith("condor_"):
        return None
    return name


def head_violation(command):
    """The first program in `command` a head node may not run, else None."""
    for words, i, functions, _ in commands(command):
        if words is None:
            return UNPARSED
        problem = _problem(os.path.basename(words[i]), words[i + 1:], functions)
        if problem:
            return problem
    return None


def ssh_remotes(command):
    """Yield (host, remote script) for each ssh that `command` runs."""
    for words, i, _, heredoc in commands(command):
        if words is None or os.path.basename(words[i]) != "ssh":
            continue
        i += 1
        while i < len(words) and words[i].startswith("-"):
            flag = words[i]
            i += 2 if len(flag) == 2 and flag[1] in SSH_OPTS_WITH_ARG else 1
        if i >= len(words):
            continue
        remote = words[i + 1:]
        script = " ".join(remote[1:] if remote[:1] == ["--"] else remote)
        if not script or SHELL_ON_STDIN.match(script):
            script = heredoc or script
        yield words[i], script
