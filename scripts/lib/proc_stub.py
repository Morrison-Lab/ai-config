"""Stand-ins for `subprocess.run`, for the test suites that patch it (ai-config#2104).

Only the stand-ins live here. Each suite keeps its own assertions, because a check in one suite
says nothing about another suite's script.
"""
import subprocess


def make_proc(returncode=0, stdout="", stderr=""):
    """The finished process a patched `subprocess.run` returns.

    `stdout=None` or `stderr=None` is what `subprocess` leaves when its reader thread fails to
    decode a stream on Windows.
    """
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


def recording_run(proc):
    """(run, recorded): a stand-in for `subprocess.run` that returns `proc`, and the keyword arguments it got."""
    recorded = {}

    def run(cmd, **kwargs):
        recorded.update(kwargs)
        return proc

    return run, recorded
