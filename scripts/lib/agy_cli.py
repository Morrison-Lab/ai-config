"""Build one headless, read-only `agy` call, and say why a run that exited 0 still failed.

`scripts/agy-dispatch.py` and `scripts/pre-push-review.py` share this, so the two cannot drift apart.
They did once: the review script sent the prompt on stdin after `--print -`,
and `agy` read the `-` as the whole prompt (ai-config#6504).
"""

import sys
from typing import List

# The prompt is one argv entry.
# Linux caps an entry at 128 KiB, and Windows caps the whole command line at 32,767 characters.
MAX_PROMPT_BYTES = 30_000 if sys.platform == "win32" else 100_000

# What `agy` prints, with exit status 0, when headless mode denies a tool.
DENIED_TOOL = "jetski: no output produced"


def prompt_too_long(prompt: str) -> bool:
    return len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES


def build_command(prompt: str, timeout: str, model: str = "", executable: str = "agy") -> List[str]:
    """Return the argv. `=` binds the prompt to `--print`, so no later flag can be read as the prompt."""
    model_args = ["--model", model] if model else []
    return [executable, *model_args, "--mode", "plan", "--print-timeout", timeout, f"--print={prompt}"]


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
