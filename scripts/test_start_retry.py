#!/usr/bin/env python3
"""Regression test for scripts/lib/start_retry.py (ai-config#2062)."""
import os
import subprocess
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "lib"))
import start_retry  # noqa: E402

DLL_INIT_FAILED = 3221225794  # as reported in the issue
COMMAND = ["/opt/bin/gh.exe", "search", "prs"]


def attempt(statuses, check=False):
    """(result or exception, commands run, sleeps) for a fake runner."""
    left, ran, slept = list(statuses), [], []

    def run(command, **kwargs):
        ran.append((command, kwargs))
        status = left.pop(0)
        if check and status:
            raise subprocess.CalledProcessError(status, command, stderr="why")
        return subprocess.CompletedProcess(command, status, "out", "why")

    with patch.object(start_retry.time, "sleep", slept.append):
        try:
            outcome = start_retry.run_retrying_start(run, COMMAND, timeout=60)
        except Exception as error:  # the outcome under test
            outcome = error
    return outcome, ran, slept


for check in (False, True):
    # A blip that clears is not an error, and the retry repeats the same call.
    outcome, ran, slept = attempt([DLL_INIT_FAILED, 0], check)
    assert outcome.stdout == "out", outcome
    assert ran == [(COMMAND, {"timeout": 60})] * 2, ran
    assert slept == [start_retry.RETRY_SECONDS], slept

    # A failure on every attempt is reported in words, and no fourth is made.
    outcome, ran, slept = attempt([DLL_INIT_FAILED] * 4, check)
    assert isinstance(outcome, OSError), outcome
    assert str(outcome) == ("Windows failed to start gh on 3 attempts in a row "
                            "(STATUS_DLL_INIT_FAILED, 0xC0000142)"), outcome
    assert len(ran) == 3 and len(slept) == 2, (ran, slept)

    # gh's own failures, a POSIX signal, and a crash after the program started
    # pass through on the first attempt.
    for status in (1, 4, -9, 0xC0000005):
        outcome, ran, slept = attempt([status, 0], check)
        assert outcome.returncode == status and outcome.stderr == "why", outcome
        assert isinstance(outcome, subprocess.CalledProcessError) is check, outcome
        assert len(ran) == 1 and not slept, (status, ran, slept)

    # The last attempt can still succeed.
    outcome, ran, _ = attempt([DLL_INIT_FAILED, 0xC0000135, 0], check)
    assert outcome.returncode == 0 and len(ran) == 3, outcome

print("PASS: a Windows start failure is retried, then named; other failures pass through")
