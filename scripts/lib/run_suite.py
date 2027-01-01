"""Run one hook test suite so that a failed command's error shows its output.

    python3 scripts/lib/run_suite.py <suite> [arguments of the suite]

`subprocess.run(..., check=True, capture_output=True)` raises an error that
names the command and its exit status only, so a suite that failed on
`git worktree add` in CI never said why (ai-config#7901). scripts/test_hooks.py
starts each suite through this file. The hooks that a suite starts are programs
of their own, so their messages do not change.
"""
import os
import runpy
import subprocess
import sys


def _text(output):
    return output.decode("utf-8", "replace") if isinstance(output, bytes) else output


def add_output_note(kind):
    """Attach what a command printed to each `kind` error, as a note.

    A traceback prints an error's notes, and str() leaves them out, so a hook
    that a suite imports still reads the message it reads in real use.
    Notes need Python 3.11; an older one shows no output.
    """
    plain = kind.__init__

    def init(exc, *args, **kwargs):
        plain(exc, *args, **kwargs)
        for name, output in (("stdout", exc.stdout), ("stderr", exc.stderr)):
            if output and hasattr(exc, "add_note"):
                exc.add_note(f"The command's {name}:\n{_text(output).rstrip()}")

    kind.__init__ = init


if __name__ == "__main__":
    add_output_note(subprocess.CalledProcessError)
    add_output_note(subprocess.TimeoutExpired)
    del sys.argv[0]
    sys.path[0] = os.path.dirname(os.path.abspath(sys.argv[0]))
    runpy.run_path(sys.argv[0], run_name="__main__")
