#!/usr/bin/env python3
"""PreToolUse guard: refuse expensive commands run on a cluster's head node.

On 2026-07-31 the shiva sysadmin reported CPU-load alerts on the login node,
caused by two `R -e '...devtools::test()...'` processes that had been running
for 262 and 90 CPU-minutes. The rule they broke was already written down --
twice, in `.claude/memories/shiva-cluster.md`: "SLURM is mandatory; never run
jobs on the head node" and "Never run heavy jobs directly on the login/head
node itself."

It was violated anyway, because a passive prose rule only fires if you happen
to read it at the moment you type the command, and the command produced a
perfectly correct test result either way. Nothing in the output reported the
violation -- see the `routing-failures-leave-no-trace` memory. So the check
has to run at the command, not in a file someone might consult.

Deciding this needs no judgment: either this host is a SLURM compute node or
it is not, and `sinfo` answers that exactly.

Fails OPEN, like the other guards here. Off-cluster, or with SLURM
unreachable, it allows everything.

HTCondor heads (Ezra, 2026-12-04: "make sure we never compute on the head
nodes; they are only for job submission", and "if you need an interactive
terminal on the cluster, request an interactive session on a compute node").
The WWU CS pools (cse-head, csci-head, csci-lab-head) are HTCondor, which the
SLURM check above never saw. Two more cases are denied:

  * this host is an HTCondor head: `condor_config_val DAEMON_LIST` names a
    COLLECTOR, or a SCHEDD with no STARTD, and the shell is not inside an
    HTCondor job (no `_CONDOR_JOB_AD`). A lab desktop that runs only MASTER,
    as the runner hosts do, is not a head.
  * an `ssh` command whose host is a head (name matching HEAD_HOST, by default
    `<anything>-head`, overridable with AI_CONFIG_HEAD_HOST_REGEX) and whose
    remote command is not allowed there. The local-host check cannot see
    this case, since the work runs on the far side of the ssh.

What an HTCondor head allows is a short list, in scripts/lib/head_commands.py:
queue commands, shell built-ins, file viewing and editing, light git, ssh and
scp. Everything else is denied (Ezra, 2026-12-23: "don't compute on cluster
login nodes", "get an interactive session on a compute node", "or better,
submit jobs to the queue"). Until then only R and quarto were judged on the
head itself, so `curl`, `git clone`, `python3` and `uv run` all passed on
csci-lab-head (ai-config#7110). The SLURM check above is unchanged.
"""
import json
import os
import platform
import re
import shlex
import subprocess
import sys

_LIB = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "scripts", "lib")
sys.path.insert(0, _LIB)
try:
    from head_commands import head_violation
except ImportError as exc:
    print(f"no-heavy-work-on-head-node: cannot load scripts/lib/head_commands.py ({exc}); "
          "judging only R and quarto on a head", file=sys.stderr)

    def head_violation(command):
        """Fallback: the R/quarto check this hook had before the allowlist."""
        hit = offending(command)
        return hit[0] if hit else None

# Where an R/quarto interpreter is actually *invoked*: at the start of the
# command or just after a shell operator, allowing VAR=value assignments.
#
# Matching the invocation rather than the token anywhere in the text is the
# whole difference between gating a command and gating any sentence that
# mentions one -- `grep -rn 'devtools::test' scripts/` contains the token and
# must not be blocked, since the fix this guard demands would be nonsense
# there. A first attempt let the token match anywhere and did block exactly
# that (caught by test_mentioning_it_is_not_running_it).
#
# Note this deliberately does NOT split the command into segments and judge
# each one. A second attempt did, and it missed the very incident this guard
# exists for: `R -e 'Sys.setenv(...); res <- devtools::test()'` splits on the
# `;` inside the R expression, leaving a fragment whose leading word is `res`.
# The `;` is R syntax, not a shell separator, and nothing at this level can
# tell the two apart. So instead: find each invocation, then scan from there
# to the end of that invocation (invocation_end: the next quote-aware `&&`,
# `||` or `|`, never `;`), which keeps quoted code with the command running
# it. Anything before the first invocation stays unexamined, which is what
# keeps the grep case above passing.
#
# `srun`/`sbatch`/`salloc` are absent by construction -- a command led by one
# of those never matches, so correctly-routed work is allowed with no
# special case.
INVOCATION = re.compile(
    r"(?:^|&&|\|\||;|\||\n)\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*"
    r"(?:[\w./-]*/)?(R|Rscript|quarto)\b"
)

# What made the sysadmin's alert fire, plus close relatives. Deliberately NOT
# "any R invocation": `Rscript -e 'cat(R.version.string)'` costs nothing, and
# gating it would add a scheduler round-trip to every trivial lookup and train
# me to distrust the guard.
EXPENSIVE = [
    (r"\bdevtools::(test|check|document|install|build|load_all)\b", "devtools::test/check/..."),
    (r"\btestthat::(test_dir|test_local|test_package|test_file)\b", "testthat::test_*"),
    (r"\blintr::(lint_package|lint_dir)\b", "lintr::lint_package"),
    (r"\brenv::(restore|install|snapshot|hydrate|rebuild)\b", "renv::restore/install"),
    (r"\bspelling::spell_check_package\b", "spelling::spell_check_package"),
    (r"\bcovr::\w+", "covr"),
    (r"^\s*R\s+CMD\s+(check|build|INSTALL)\b", "R CMD check/build/INSTALL"),
    (r"\b(render|preview)\b", "quarto render"),
    (r"\brmarkdown::render\b", "rmarkdown::render"),
    (r"\bpkgdown::\w+", "pkgdown"),
    (r"\baltdoc::\w+", "altdoc"),
    # Running a script FILE (as opposed to -e) is nearly always non-trivial,
    # and every precompute/simulation driver in data-raw/ takes this form.
    (r"^\s*Rscript\s+(?:--\S+\s+)*[\w./~$-]+\.[Rr]\b", "Rscript <file>"),
]
EXPENSIVE = [(re.compile(p), label) for p, label in EXPENSIVE]


def invocation_end(command: str, start: int) -> int:
    """Index where the invocation beginning at `start` ends.

    Walks forward tracking quotes, and stops at the first `&&`, `||` or `|`
    outside them, so an unrelated later command is not scanned (ai-config#1141).
    It does NOT stop at `;`: the reported incident has an unquoted `;` that is
    R syntax (`-e Sys.setenv(...); res <- devtools::test()`), and nothing here
    can tell that from a shell separator.
    Errs toward scanning more, which only over-blocks: an unbalanced quote or
    a heredoc (`<<`, whose body is code the shell hands to the interpreter)
    scans to the end of the string.
    """
    quote = None
    i = start
    while i < len(command):
        char = command[i]
        if quote:
            if char == "\\" and quote == '"':
                i += 1
            elif char == quote:
                quote = None
        elif char in ("'", '"'):
            quote = char
        elif command.startswith("<<", i):
            return len(command)
        elif command.startswith("|>", i):
            i += 1  # R's native pipe is code, not a shell pipe
        elif char == "|" or command.startswith("&&", i):
            return i
        i += 1
    return len(command)


def offending(command: str):
    for match in INVOCATION.finditer(command):
        tail = command[match.start(1):invocation_end(command, match.start(1))]
        for pattern, label in EXPENSIVE:
            if pattern.search(tail):
                return label, tail.strip()
    return None


def compute_nodes():
    """The cluster's own list of compute nodes, or None if not on a cluster.

    Read from sinfo rather than hardcoded, so this keeps working when nodes
    are added or renamed (avoid-hardcoding-external-data).
    """
    try:
        out = subprocess.run(
            ["sinfo", "-h", "-N", "-o", "%N"],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None            # no SLURM here at all -- not a cluster
    if out.returncode != 0:
        return None            # SLURM present but unreachable -- fail open
    nodes = {line.strip() for line in out.stdout.splitlines() if line.strip()}
    return nodes or None


def condor_head():
    """True when this host is an HTCondor head and the shell is not in a job.

    Read from the host's own HTCondor config rather than a hostname list
    (avoid-hardcoding-external-data). Fails open: no HTCondor, or a config
    query that fails, means "not a head".
    """
    if os.environ.get("_CONDOR_JOB_AD"):
        return False           # inside an HTCondor job -- an execute node
    try:
        out = subprocess.run(
            ["condor_config_val", "DAEMON_LIST"],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if out.returncode != 0:
        return False
    daemons = set(re.split(r"[\s,]+", out.stdout.upper().strip()))
    return "COLLECTOR" in daemons or ("SCHEDD" in daemons and "STARTD" not in daemons)


HEAD_HOST = re.compile(
    os.environ.get("AI_CONFIG_HEAD_HOST_REGEX", r"(?:^|@)[\w-]+-head(?:\.[\w.-]+)?$")
)

# ssh options that take an argument (OpenSSH ssh(1)).
SSH_OPTS_WITH_ARG = set("BbcDEeFIiJLlmOoPpQRSWw")


def ssh_to_head(command: str):
    """(host, remote command, problem) for an ssh running disallowed work on a head."""
    for match in re.finditer(r"(?:^|&&|\|\||;|\||\n)\s*(?:[\w./-]*/)?ssh\s+", command):
        try:
            words = shlex.split(command[match.end():invocation_end(command, match.end())])
        except ValueError:
            continue
        i = 0
        while i < len(words) and words[i].startswith("-"):
            flag = words[i]
            if len(flag) == 2 and flag[1] in SSH_OPTS_WITH_ARG:
                i += 1         # the option's argument is the next word
            i += 1
        if i >= len(words) or not HEAD_HOST.search(words[i]):
            continue
        remote = " ".join(words[i + 1:])
        problem = head_violation(remote)
        if problem:
            return words[i], remote, problem
    return None


def deny(reason: str) -> int:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }))
    return 0


CONDOR_ADVICE = (
    "Head (login) nodes are for job submission only (Ezra, 2026-12-04 and "
    "2026-12-23: \"don't compute on cluster login nodes\"). Downloads, clones "
    "and small scripts count.\n\n"
    "Preferred: put the command in a script and submit it to the queue, "
    "bundled into one job rather than many tiny ones:\n\n"
    "    condor_submit job.sub\n\n"
    "Otherwise, get an interactive session on a compute node and run the "
    "command inside it:\n\n"
    "    condor_submit -interactive -append 'request_cpus=4' "
    "-append 'request_memory=8G'\n\n"
    "Allowed on the head: condor_* and SLURM queue commands, shell built-ins, "
    "viewing and editing files, light git (status, diff, commit, push, fetch), "
    "ssh and scp."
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
        print(f"no-heavy-work-on-head-node: unreadable hook input ({exc})",

              file=sys.stderr)
        return {}, is_dry_run


def main() -> int:
    payload, is_dry_run = _read_payload()
    if not payload:
        return 0

    if payload.get("tool_name") not in ("Bash", "bash", "run_command", "execute_command", "terminal", "shell"):
        if is_dry_run:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}))
        return 0

    inp = payload.get("tool_input")
    inp = inp if isinstance(inp, dict) else {}
    command = inp.get("command") or inp.get("CommandLine") or inp.get("cmd") or inp.get("script") or ""

    remote = ssh_to_head(command)
    if remote:
        host, remote_cmd, problem = remote
        return deny(
            f"Blocked: `{problem}` on the cluster head `{host}` over ssh.\n\n"
            f"    {remote_cmd}\n\n" + CONDOR_ADVICE
        )

    # The text is judged first, so condor_config_val runs only when it matters.
    problem = head_violation(command)
    if problem and condor_head():
        host = platform.node().split(".")[0]
        return deny(
            f"Blocked: `{problem}` on the HTCondor head node ({host}).\n\n"
            f"    {command.strip()[:300]}\n\n" + CONDOR_ADVICE
        )

    # Cheap test first: the sinfo call below only runs for a command that would
    # actually be blocked, so the common case costs one regex sweep.
    hit = offending(command)
    if not hit:
        if is_dry_run:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}))
        return 0

    nodes = compute_nodes()
    if nodes is None:
        if is_dry_run or os.environ.get("SIMULATE_HEAD_NODE"):
            nodes = {"node-1", "node-2"}
        else:
            return 0

    host = platform.node().split(".")[0]
    if host in nodes and not os.environ.get("SIMULATE_HEAD_NODE"):
        if is_dry_run:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse"}}))
        return 0               # already on a compute node -- nothing to fix

    label, segment = hit
    # Mirror whatever this session was given, so the suggestion is not a guess.
    cpus = os.environ.get("SLURM_CPUS_PER_TASK", "8")
    mem = os.environ.get("SLURM_MEM_PER_NODE")
    mem = f"{int(mem) // 1024}G" if (mem or "").isdigit() else "32G"

    in_alloc = "SLURM_JOB_ID" in os.environ
    alloc_note = (
        "\nNote: SLURM_JOB_ID is set, so you are inside an allocation -- but "
        "this shell is still ON THE HEAD NODE, which is exactly the salloc "
        "trap. An allocation reserves resources; only srun moves work onto "
        "them.\n"
        if in_alloc else ""
    )

    reason = (
        f"Blocked: `{label}` on the head node ({host}).\n\n"
        f"    {segment}\n\n"
        f"Compute nodes here are {', '.join(sorted(nodes))}. Running this "
        "where you are loads the login node everyone shares -- which is what "
        "drew the sysadmin's CPU-load alert on 2026-07-31, from two "
        "devtools::test() runs that had burned 262 and 90 CPU-minutes.\n"
        f"{alloc_note}\n"
        "Re-issue it through SLURM:\n\n"
        f"    srun --cpus-per-task={cpus} --mem={mem} <the command>\n\n"
        "For anything long-running, prefer sbatch so it survives this session "
        "ending. `sbatch` and `srun` both pass this guard from anywhere."
    )
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
