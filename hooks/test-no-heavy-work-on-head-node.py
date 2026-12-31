#!/usr/bin/env python3
"""Tests for no-heavy-work-on-head-node.py.

Both branches are exercised deliberately, because a guard that has only ever
been seen to pass is indistinguishable from one that cannot fire. The session
that wrote this ran on a compute node, where the guard allows everything -- so
running it once and seeing no block would have proved nothing.
"""
import importlib.util
import io
import json
import os
import sys
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

# scripts/test_hooks.py passes the subject as argv[1]; fall back to the sibling
# file so a direct `python3 hooks/test-...py` run still works.
HOOK = (
    sys.argv[1]
    if len(sys.argv) > 1
    else str(Path(__file__).with_name("no-heavy-work-on-head-node.py"))
)

spec = importlib.util.spec_from_file_location("guard", HOOK)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

HEAVY = "Rscript -e 'devtools::test()'"


def run(command, host="shiva", nodes=frozenset({"c1", "c2", "c3", "c4"}), env=None,
        condor_head=False):
    """Drive main() with the host, cluster and environment faked."""
    guard.compute_nodes = lambda: nodes
    guard.condor_head = lambda: condor_head
    guard.platform.node = lambda: host
    if hasattr(os, "uname_result"):
        guard.os.uname = lambda: os.uname_result(("Linux", host, "", "", ""))
    saved, buf = dict(os.environ), io.StringIO()
    os.environ.clear()
    os.environ.update(env or {})
    stdin, sys.stdin = sys.stdin, io.StringIO(json.dumps(
        {"tool_name": "Bash", "tool_input": {"command": command}}
    ))
    try:
        with redirect_stdout(buf):
            guard.main()
    finally:
        sys.stdin = stdin
        os.environ.clear()
        os.environ.update(saved)
    out = buf.getvalue().strip()
    return json.loads(out) if out else None


class TestBlocks(unittest.TestCase):
    def assert_blocked(self, command, **kw):
        result = run(command, **kw)
        self.assertIsNotNone(result, f"expected a block for: {command}")
        decision = result["hookSpecificOutput"]["permissionDecision"]
        self.assertEqual(decision, "deny")
        return result["hookSpecificOutput"]["permissionDecisionReason"]

    def assert_allowed(self, command, **kw):
        self.assertIsNone(run(command, **kw), f"expected no block for: {command}")

    # -- the case that actually happened ------------------------------------
    def test_the_reported_incident(self):
        """Verbatim shape of the command the sysadmin reported."""
        self.assert_blocked(
            'R --no-echo --no-restore -e Sys.setenv(NOT_CRAN="true");'
            " res <- devtools::test()"
        )

    def test_expensive_forms_all_blocked(self):
        for command in [
            HEAVY,
            "Rscript -e 'devtools::check()'",
            "Rscript -e 'lintr::lint_package()'",
            "Rscript -e 'renv::restore()'",
            "Rscript -e 'spelling::spell_check_package()'",
            "R CMD check .",
            "quarto render vignettes/articles/foo.qmd",
            "Rscript data-raw/precompute-all-validations.R",
        ]:
            with self.subTest(command=command):
                self.assert_blocked(command)

    def test_blocked_in_a_later_segment(self):
        """A guard that only reads the first word misses `cd x && <heavy>`."""
        self.assert_blocked("cd /home/<user>/Projects/bcs && " + HEAVY)

    # -- the branch that must NOT fire --------------------------------------
    def test_allowed_on_a_compute_node(self):
        """The single most important negative: on c2 there is nothing to fix."""
        self.assert_allowed(HEAVY, host="c2")

    def test_allowed_when_already_routed(self):
        for command in [
            "srun --cpus-per-task=8 --mem=32G " + HEAVY,
            "sbatch data-raw/ett-validation.sbatch",
        ]:
            with self.subTest(command=command):
                self.assert_allowed(command)

    def test_allowed_off_cluster(self):
        """No SLURM at all -- a laptop -- must not be gated."""
        self.assert_allowed(HEAVY, nodes=None)

    def test_cheap_r_is_not_gated(self):
        """Gating trivial lookups would train me to distrust the guard."""
        for command in [
            "Rscript -e 'cat(R.version.string)'",
            "Rscript -e 'packageVersion(\"dplyr\")'",
            "R --version",
        ]:
            with self.subTest(command=command):
                self.assert_allowed(command)

    def test_mentioning_it_is_not_running_it(self):
        """The anchor's whole job: text about the command is not the command."""
        for command in [
            "grep -rn 'devtools::test' scripts/",
            "echo 'run devtools::test() on a compute node'",
        ]:
            with self.subTest(command=command):
                self.assert_allowed(command)

    def test_cheap_invocation_then_unrelated_banned_text_is_allowed(self):
        """ai-config#1141: the tail scan must stop at the invocation's end."""
        for command in [
            "Rscript --version && git log | grep 'devtools::test'",
            "R --version | grep devtools::test",
        ]:
            with self.subTest(command=command):
                self.assert_allowed(command)

    def test_quoted_separators_do_not_end_the_invocation(self):
        """Killer regression: `&&` or `|` inside the R code stays with it."""
        for command in [
            "Rscript -e 'if (TRUE && TRUE) devtools::test()'",
            'Rscript -e "x <- 1 || 2; devtools::test()"',
            "Rscript -e 'devtools::test()' | tee out.log",
            "Rscript --version && Rscript -e 'devtools::test()'",
        ]:
            with self.subTest(command=command):
                self.assert_blocked(command)

    def test_heredoc_and_unbalanced_quote_still_scan_to_the_end(self):
        for command in [
            "R --no-save <<EOF\nx <- 1 | 2\ndevtools::test()\nEOF",
            "Rscript -e 'devtools::test()",
        ]:
            with self.subTest(command=command):
                self.assert_blocked(command)

    # -- the salloc trap ----------------------------------------------------
    def test_salloc_on_head_node_still_blocked(self):
        """An allocation reserves resources; it does not move you onto them."""
        reason = self.assert_blocked(HEAVY, env={"SLURM_JOB_ID": "142645"})
        self.assertIn("salloc trap", reason)

    def test_suggestion_mirrors_the_allocation(self):
        reason = self.assert_blocked(
            HEAVY, env={"SLURM_CPUS_PER_TASK": "24", "SLURM_MEM_PER_NODE": "65536"}
        )
        self.assertIn("--cpus-per-task=24", reason)
        self.assertIn("--mem=64G", reason)

    # -- HTCondor heads (Ezra, 2026-12-04) ----------------------------------
    def test_heavy_on_an_htcondor_head_blocked(self):
        reason = self.assert_blocked(HEAVY, host="cse-head", nodes=None, condor_head=True)
        self.assertIn("condor_submit -interactive", reason)

    def test_heavy_on_a_master_only_desktop_allowed(self):
        """cf463-02 runs only MASTER: not a head, so its runners' work passes."""
        self.assert_allowed(HEAVY, host="cf463-02", nodes=None, condor_head=False)

    def test_ssh_compute_on_a_head_blocked(self):
        for command in [
            "ssh -p 922 morri313@csci-lab-head 'cd lds && quarto render'",
            "ssh csci-lab-head Rscript -e 'devtools::test()'",
            "ssh -o BatchMode=yes cse-head.cluster.cs.wwu.edu python3 run.py",
            "cd x && ssh -i ~/.ssh/k csci-head 'julia sim.jl'",
        ]:
            with self.subTest(command=command):
                self.assert_blocked(command, nodes=None)

    def test_ssh_submission_on_a_head_allowed(self):
        for command in [
            "ssh -p 922 morri313@csci-lab-head 'condor_submit job.sub'",
            "ssh cse-head condor_q -nobatch",
            "ssh csci-lab-head 'condor_submit -interactive'",
            "ssh cf463-01 'Rscript -e devtools::test()'",
            "grep -n 'ssh cse-head Rscript' notes.md",
        ]:
            with self.subTest(command=command):
                self.assert_allowed(command, nodes=None)

    # -- Only submission on a head (Ezra, 2026-12-23, ai-config#7110) --------
    def test_anything_but_submission_on_a_head_blocked(self):
        for command in [
            "curl -sL https://example.org/a",          # the 2026-12-23 misses
            "cd ~/x && git " + "clone https://github.com/a/b",
            "python3 tools/check.py",
            "uv run pytest",
            "timeout 60 python3 x.py",
            "bash run.sh",
            "bash -c 'python3 x.py'",
            'echo "$(python3 x.py)"',
            'echo "$(python3 $(ls))"',
            "echo `curl u`",
            "diff <(python3 a.py) b",
            "find . -name '*.py' -exec wc {} +",
            "ls | xargs wc",
            "for f in a b; do python3 $f; done",
            "git -C d submodule update",
            "echo 'unbalanced",
            "Rscript -e 'cat(1)'",
            # A word after a heredoc's delimiter must not hide what follows.
            "bash -c 'tee <<EOF job.sub\nx\nEOF\npython3 x.py'",
            "cat <<EOF a\nx\nEOF\npython3 x.py",
            'bash -c "cat <<EOF $(date)\nx\nEOF\npython3 x.py"',
            "ls \\\n  -l\npython3 x.py",
        ]:
            with self.subTest(command=command):
                reason = self.assert_blocked(
                    command, host="csci-lab-head", nodes=None, condor_head=True)
                self.assertLess(reason.index("condor_submit job.sub"),
                                reason.index("condor_submit -interactive"))

    def test_submission_and_file_work_on_a_head_allowed(self):
        for command in [
            "condor_submit job.sub && condor_q",
            "cat > j.sub <<'EOF'\nexecutable = python3\nqueue\nEOF\ncondor_submit j.sub",
            "condor_submit -append 'arguments = $(Process) 1' j.sub",
            "condor_submit -interactive <<'EOF'\npython3 x.py\nEOF",
            "git -C d status && git -C d commit -m 'run python3 in a job'",
            "for f in a b; do cat $f; done",
            "while read l; do echo $l; done < f",
            "if [ -f a ]; then awk '{print $(NF)}' a; fi",
            "command -v python3",
            "ssh cf463-02 'python3 x.py'",
            "timeout 5 condor_q",
            "stdbuf -oL tail f",
            "if [[ -f a && -n $b ]]; then cat a; fi",
            "i=0; while (( i < 3 )); do condor_q; i=$((i+1)); sleep 60; done",
            "a=(1 2 3); echo ${a[@]}",
            "2>/dev/null ls &> out",
            "f() { condor_q; }; f",
            "git commit -m 'use `foo bar` here'",
            "awk '{print $(NF-1)}' f",
            "for i in $(seq 1 3); do condor_q; done",
            "awk -F '|' '{print $2}' f",
            "cut -d ';' -f1 f && sort -t \"|\" -k2 f",
            "tr ';' ' ' < f",
            "find . \\( -name a -o -name b \\) -print",
            "files+=(a.txt); msg+=foo; ls ${files[@]}",
            "echo \"$(grep -c ')' f)\"",
            "case $x in a|b) ls;; c) cat f;; *) echo no;; esac",
            "echo don\\'t # it's `curl`",
        ]:
            with self.subTest(command=command):
                self.assert_allowed(
                    command, host="csci-lab-head", nodes=None, condor_head=True)

    def test_ssh_download_on_a_head_blocked(self):
        for command in [
            "ssh csci-lab-head 'curl -O https://example.org/a'",
            "ssh csci-lab-head 'git " + "clone https://github.com/a/b'",
            "ssh csci-lab-head <<'EOF'\ncurl u\nEOF",
            "ssh csci-lab-head bash -s <<'EOF'\npython3 x.py\nEOF",
            "timeout 60 ssh csci-lab-head python3 x.py",
            "ssh cf463-02 <<'A'\nls\nA\nssh csci-head <<'B'\npython3 x\nB",
            "ssh csci-head 'grep \"|\" f | python3 x.py'",
            "bash -c 'ssh csci-lab-head python3 x.py'",
        ]:
            with self.subTest(command=command):
                self.assert_blocked(command, nodes=None)

    def test_local_work_beside_an_ssh_to_a_head_allowed(self):
        """Only the far side of the ssh is on the head."""
        for command in [
            "ssh csci-lab-head condor_q; curl -s https://example.org/a",
            "ssh csci-lab-head 'mkdir -p x'; rsync -a x csci-lab-head:x",
            "ssh csci-lab-head condor_q > q.txt\nfor j in 1 2; do npm test; done",
            "ssh csci-lab-head condor_q | python3 parse.py",
            'ssh csci-lab-head "cat $(python3 name.py)"',
            "ssh csci-lab-head <<'EOF'\ncondor_submit job.sub\nEOF",
            "ssh csci-lab-head bash -s <<'EOF'\ncondor_q\nEOF\npython3 x.py",
            "ssh cf463-02 <<'A'\npython3 x\nA\nssh csci-head <<'B'\ncondor_q\nB",
            "cat <<'A'\npython3 x\nA\nssh csci-head <<'A'\ncondor_q\nA",
            "ssh csci-head -- condor_q",
            "ssh csci-head 'grep -c \")\" f'",
        ]:
            with self.subTest(command=command):
                self.assert_allowed(command, nodes=None)

    def test_the_denial_names_the_program(self):
        for command, label in [
            ("timeout 60 python3 x.py", "python3"),
            ("nice -n 10 make", "make"),
            ("X=1 git -C d submodule update", "git submodule"),
        ]:
            with self.subTest(command=command):
                self.assertIn(f"Blocked: `{label}`", self.assert_blocked(
                    command, host="csci-lab-head", nodes=None, condor_head=True))

    def test_a_long_case_list_is_fast(self):
        """The check runs on every machine, so a slow parse would stall them all."""
        globs = "|".join(f"*.{n}" for n in range(200))
        command = f"case $f in {globs}|\\\n  *.ts) echo $f;; {globs} esac"
        started = time.monotonic()
        self.assert_allowed(command, host="cf463-02", nodes=None, condor_head=False)
        self.assertLess(time.monotonic() - started, 2)

    def test_same_commands_off_a_head_allowed(self):
        for command in ["curl -sL https://example.org/a", "python3 x.py", "echo 'unbalanced"]:
            with self.subTest(command=command):
                self.assert_allowed(command, host="cf463-02", nodes=None, condor_head=False)


if __name__ == "__main__":
    # argv[1] is the subject path, not a test name -- hide it from unittest.
    # unittest reports on stderr; scripts/test_hooks.py shows the last stdout
    # line, so emit a count there too rather than leaving it "(no output)".
    result = unittest.main(argv=[sys.argv[0]], verbosity=2, exit=False).result
    bad = len(result.failures) + len(result.errors)
    # Not testsRun - bad: subTest failures can outnumber the tests that ran,
    # which would print a negative count on exactly the failing run that most
    # needs to be legible.
    print(
        f"{result.testsRun}/{result.testsRun} passed"
        if not bad
        else f"{bad} failure(s) across {result.testsRun} tests"
    )
    sys.exit(1 if bad else 0)
