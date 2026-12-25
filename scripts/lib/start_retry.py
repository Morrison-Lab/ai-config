"""Retry a command that Windows failed to start.

When Windows cannot load a program, `subprocess` reports the loader's NTSTATUS
as the exit status, and the program itself never ran. A PR monitor that starts
`gh` every two minutes met `STATUS_DLL_INIT_FAILED` once, and the same command
worked minutes later (ai-config#2062). `hooks/monitor-open-prs.py` and the
per-PR poller in `hooks/no-unmonitored-pr.py` run their commands through here.
"""
from __future__ import annotations

import os
import subprocess
import time
from typing import Callable, Sequence

# NTSTATUS values the Windows loader raises before the program's own code runs.
# A crash after that, such as 0xC0000005, is the program's failure, and is left
# as it is.
START_FAILURES = {
    0xC000007B: "STATUS_INVALID_IMAGE_FORMAT",
    0xC0000135: "STATUS_DLL_NOT_FOUND",
    0xC0000139: "STATUS_ENTRYPOINT_NOT_FOUND",
    0xC0000142: "STATUS_DLL_INIT_FAILED",
}
ATTEMPTS = 3
RETRY_SECONDS = 1


def run_retrying_start(run: Callable[..., subprocess.CompletedProcess],
                       command: Sequence[str], **kwargs) -> subprocess.CompletedProcess:
    """`run(command, **kwargs)`, repeated while Windows fails to start it.

    Raises OSError naming the program and the status once every attempt has
    failed that way. Any other result or exception passes through at once.
    """
    for attempt in range(1, ATTEMPTS + 1):
        try:
            result = run(command, **kwargs)
        except subprocess.CalledProcessError as error:
            if error.returncode not in START_FAILURES:
                raise
            status = error.returncode
        else:
            if result.returncode not in START_FAILURES:
                return result
            status = result.returncode
        if attempt < ATTEMPTS:
            time.sleep(RETRY_SECONDS)
    program = os.path.splitext(os.path.basename(command[0]))[0]
    raise OSError(f"Windows failed to start {program} on {ATTEMPTS} attempts in a row "
                  f"({START_FAILURES[status]}, 0x{status:08X})")
