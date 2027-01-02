"""Build one headless, read-only `agy` call, and say why a run that exited 0 still failed.

`scripts/agy-dispatch.py` and `scripts/pre-push-review.py` share this, so the two cannot drift apart.
They did once: the review script sent the prompt on stdin after `--print -`,
and `agy` read the `-` as the whole prompt (ai-config#6504).
"""

import subprocess
import sys
from typing import List

# The prompt is one argv entry, and Linux caps an entry at 128 KiB.
MAX_PROMPT_BYTES = 100_000

# Windows caps the whole command line, terminating null included, in UTF-16 units.
WINDOWS_MAX_COMMAND = 32_767

# What `agy` prints, with exit status 0, when headless mode denies a tool.
DENIED_TOOL = "jetski: no output produced"


def build_command(prompt: str, timeout: str, model: str = "", executable: str = "agy") -> List[str]:
    """Return the argv. `=` binds the prompt to `--print`, so no later flag can be read as the prompt."""
    model_args = ["--model", model] if model else []
    return [executable, *model_args, "--mode", "plan", "--print-timeout", timeout, f"--print={prompt}"]


def too_long(command: List[str]) -> bool:
    """Whether the system would refuse a command from `build_command` for its length."""
    if sys.platform == "win32":
        # Measure the quoted line, since escaping the quotation marks in a diff lengthens it.
        line = subprocess.list2cmdline(command)
        return len(line.encode("utf-16-le")) // 2 >= WINDOWS_MAX_COMMAND
    return len(command[-1].encode("utf-8")) > MAX_PROMPT_BYTES


def failure_reason(returncode: int, stdout: str, stderr: str) -> str:
    """Return why the run failed, or "" when it produced a reply."""
    # stderr comes first, so a long partial reply cannot push the error past the cut.
    output = f"{stderr.strip()}\n{stdout.strip()}".strip()
    # A review may quote the denial inside a sentence, so only a line that opens with it counts.
    denied = any(line.startswith(DENIED_TOOL) for line in output.splitlines())
    if returncode != 0 or denied:
        return f"agy failed (exit {returncode}): {output[:500]}"
    if not stdout.strip():
        return "agy returned empty output; treat as failure, not clean"
    return ""
