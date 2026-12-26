# Windows: symlinks, Python stubs, console and file encodings

Satellite of [`tools.md`](tools.md), split when that file was within 30 lines of its 1,250-line limit ([#1306](https://github.com/Morrison-Lab/ai-config/issues/1306)).
[`wsl.md`](wsl.md) covers WSL, and [`opencode-bash-windows.md`](opencode-bash-windows.md) covers OpenCode on Windows.

## On Windows a committed symlink becomes a plain file, and `AGENTS.md` then fails MD047

A tree entry committed as mode `120000` is a symlink, and a Windows checkout without symlink support cannot make one.
Git writes a **regular file whose entire content is the target path**, with no trailing newline.
`git status` stays clean, because the blob really is that path string, so nothing announces the substitution.

This repo has two such entries, and one line lists them:

```sh
git ls-files -s | awk '$1=="120000" {print $4}'
```

Measured 2026-08-06 it returns `.claude/skills` and `AGENTS.md`.
`AGENTS.md` points at `GEMINI.md`, so on Windows it is a 9-byte file reading `GEMINI.md`.

**The consequence is a lint error that is real, mechanical, and not yours.**
`AGENTS.md` ends in `.md`, `.markdownlint-cli2.jsonc` globs `**/*.md` and does not disable MD047, and a 9-byte file with no trailing newline violates it:

```
AGENTS.md:1:9 error MD047/single-trailing-newline Files should end with a single newline character
```

On a worktree cut straight from `origin/main` with no edits at all, that is the **only** error markdownlint reports across 305 files.
Reproducing it on an unmodified branch is what establishes it as pre-existing and environmental rather than something the current PR introduced.
CI never sees it, because Linux runners materialize the symlink properly.

Do not "fix" it by appending a newline.
That replaces the symlink blob with a two-line regular file and breaks the `AGENTS.md` -> `GEMINI.md` link for every other checkout --- far worse than a local lint hit nobody else observes.
It is the same instinct [`tools.md`](tools.md)'s markdownlint baseline-strategy bullet warns against, one step further: the point there is not to flood CI with pre-existing violations, and the point here is not to "clear" one whose fix is destructive.

This is also the one place [`dont-incur-technical-debt`](../shared/principles/dont-incur-technical-debt.md)'s neighbouring rule --- that editing a line makes its pre-existing violations yours --- must not be generalized.
That rule governs **content** you chose to touch, where the fix is cheap and local.
Here you touched nothing, the violation is produced by the filesystem rather than by the file, and the fix is destructive.

- **Do:** run `git ls-files -s | awk '$1=="120000"'` when a Windows checkout shows a puzzling tiny file or an unexplained lint hit.
- **Do:** reproduce a suspected pre-existing lint error on a clean worktree cut from `origin/main` before attributing it to your own diff.
- **Don't:** append a newline to `AGENTS.md`, or otherwise edit a materialized symlink, to make a local check go green.
- **Don't:** read a clean `git status` as meaning the working tree matches what a Linux checkout would have produced.

(2026-08-06, driving `Morrison-Lab/ai-config#1224` on Windows: `npx markdownlint-cli2@0.22.1` reported `Summary: 1 error(s)` over 305 files, the single hit being MD047 on `AGENTS.md`, on a worktree with no changes at all.)

## Windows Git Bash: `python`/`python3` may resolve to the Store stub; use `py`

On at least one Windows setup, `python` and `python3` both resolve on
`PATH` inside the Git Bash tool, but only to the Windows Store
install-shortcut stub. They print `Python was not found; run without
arguments to install from the Microsoft Store, or disable this shortcut
from Settings > Apps > Advanced app settings > App execution aliases`
instead of running the script, with a nonzero exit code. The `py` launcher
(the standard Windows Python launcher, installed alongside python.org
Python) works fine and should be the first thing tried when `python3 -c
"..."` fails with that specific message --- don't waste a retry loop guessing
at other causes. When scripting a small one-off transform inline (e.g. a
Bash tool call doing a targeted string replacement Edit's exact-match
failed on), resolve which launcher actually works before using it, rather
than relying on the combined exit status of `A || B` (which tells you
*something* succeeded, not *which side*): probe each candidate
non-mutating and stop if neither works, rather than assuming the last one
must be fine. Use `if`/`elif`, not a `||`-chained subshell assignment
(`(cmd && VAR=x) || ...` looks like it works but the subshell's `VAR=x`
never reaches the parent shell --- verified this by testing both forms
before publishing this note) ---
```sh
if python3 -c "pass" >/dev/null 2>&1; then PY=python3
elif py -c "pass" >/dev/null 2>&1; then PY=py
else echo "no working python launcher found"; exit 1
fi
```
--- then invoke `$PY` for the real transform.
This both avoids risking a second, possibly destructive run of a real
script under a bare `||` fallback, and fails loudly instead of proceeding
with an unverified command if neither launcher actually works. (ai-config#635,
2026-07-22/23: hit repeatedly running `scripts/validate-skills.py`, and
again scripting a one-off text replacement after an `Edit` tool call's
`old_string` failed to match despite `grep` showing byte-identical content
in the file.)
When a *registered hook command* hits this and can't swap to `py`, see
[`claude-code-hooks.md`](claude-code-hooks.md)'s "A third route" section instead.

## Windows console encoding: a repo check can exit 1 on the line that says it passed

On a Windows console defaulting to cp1252, a Python script that prints a Unicode check mark (U+2713) dies where it tries to print it:

```
UnicodeEncodeError: 'charmap' codec can't encode character '\u2713' in position 0: character maps to <undefined>
```

`PYTHONIOENCODING=utf-8` is a caller-side workaround for scripts that still print the glyph:

```sh
PYTHONIOENCODING=utf-8 python3 scripts/check-links.py
```

**The failure lands on the success path, which is what makes it a broken check rather than a verdict.**
The script prints the check mark only after finding nothing wrong, so the crash happens *because* the check passed.
The process exits 1 with a traceback, and that red is a fact about the terminal's codepage rather than about the corpus.
Measured 2026-08-06: `check-links.py` printed `Checked 1114 relative links across 463 markdown files.`, then died on `print("\u2713 no broken relative links")` with rc=1.
The same shape was still present on `scripts/check-hook-output-shape.py` as of 2026-08-26 (ai-config#2038): an all-green run under `PYTHONIOENCODING=cp1252` exited 1 on the success line.

The per-script fix is ASCII on that line (`OK: ...`), matching [`ascii-punctuation-in-source.md`](../shared/coding/ascii-punctuation-in-source.md).
Reconfiguring streams at script startup (`sys.stdout.reconfigure(encoding="utf-8", errors="replace")`) is a second option used in scripts that deliberately print status glyphs or diff formatting (`validate-skills.py`, `check-links.py` since #2169):
```python
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
```
It depends on the stream supporting `reconfigure`.
ASCII cannot fail the encoding.
(Note: `Morrison-Lab/gha#860` scripts wrap dual-stream reconfigure in `try/except Exception: pass`, but ai-config precedent avoids swallowing exceptions and uses the bare `hasattr` guard on `sys.stdout` directly.)
Issue [#2080](https://github.com/Morrison-Lab/ai-config/issues/2080) tracks the remaining `check-links.py` glyph (ballot-X on the failure path, check mark on success).

In composite actions or multi-check wrappers (`check-diff-scoped.sh` in Morrison-Lab/gha#860), passing `PYTHONIOENCODING=utf-8` in the wrapper invocation (`env PYTHONIOENCODING=utf-8 python3 "$script"`) shields child checks from non-UTF-8 ambient console environments as an added layer of defense.

Distinct from the `LC_ALL=C.UTF-8` material in [`fail-fast`](../shared/principles/fail-fast.md) and `memories/debugging.md`, which is an **input**-side problem --- `grep -P` failing to *match* a non-ASCII pattern under a non-UTF-8 locale.
This one is **output**-side, in the interpreter, on a string the script already holds.
Different layer, different fix; do not reach for one when you have the other.

- **Do:** print ASCII on a script's own success or failure line, so a cp1252 stdout cannot turn a green run into exit 1 (ai-config#2038).
- **Do:** reconfigure `sys.stdout` and `sys.stderr` with `errors="replace"` or `encoding="utf-8"` via `hasattr(stream, "reconfigure")` in Python CLI tools that format output or emit status glyphs.
- **Do:** pass `PYTHONIOENCODING=utf-8` in shell wrappers running Python linters and scanners locally (Morrison-Lab/gha#860).
- **Do:** read the traceback's last line before believing a red check --- a `UnicodeEncodeError` on a `print` says nothing about what the check found.
- **Don't:** treat a nonzero exit from these scripts as a finding, or start hunting for the broken link or the drifted vendored file it never reported.
- **Don't:** leave a Unicode check mark on a success `print` and rely on the caller to set `PYTHONIOENCODING` --- that is a workaround, not a fix.

(2026-08-06, verified both ways while running the pre-push checks for `Morrison-Lab/ai-config#1224`.
ASCII-on-the-success-line adopted 2026-08-26 for #2038;
the 2026-08-06 wording had treated deleting the glyph as the wrong fix.
Multi-stream reconfigure and diff-scoped wrapper shielding recorded 2026-09-09 for Morrison-Lab/gha#860.)

opencode's Bash tool on this box has its own failure mode and workaround;
see [`opencode-bash-windows.md`](opencode-bash-windows.md).

## `subprocess.run(encoding="utf-8")` on Windows with Python <3.15 defaults to locale encoding

Prior to Python 3.15 (PEP 686 --- measured 2026-08-25 on Python 3.13 / Windows 11), `subprocess.run(..., text=True)` on Windows defaults to `locale.getencoding()` (typically the ANSI code page `cp1252`) rather than UTF-8 unless Python UTF-8 mode (`PYTHONUTF8=1` / `-X utf8`) is enabled.
When a CLI tool (such as `gh pr view --json`) outputs UTF-8 text containing non-ASCII characters or emojis, capturing output without specifying UTF-8 encoding corrupts characters (mojibake) or raises `UnicodeDecodeError`.
Setting `encoding="utf-8"` automatically selects text mode, making `text=True` redundant.
Distinct from the print-side charmap failure earlier in this file (a UnicodeEncodeError writing emoji to a cp1252 console) --- this section is about decoding child-process output, the opposite direction of the same locale default.

- **Do:** specify `encoding="utf-8"` explicitly when capturing text stdout on Windows: `subprocess.run(["gh", ...], capture_output=True, encoding="utf-8")`.
- **Don't:** rely on `text=True` alone without `encoding="utf-8"` when reading CLI output containing non-ASCII text.

## Windows PowerShell 5.1 `>` redirection writes UTF-16LE, corrupting `--body-file` payloads

In Windows PowerShell 5.1 and earlier (measured 2026-08-25 on Windows 11), `echo` / `Write-Output` redirected with `>` writes UTF-16LE with a byte order mark (BOM) by default.
Passing such a file to CLI tools expecting UTF-8 via `--body-file` or `gh api -F "body=@file"` corrupts the payload with null bytes (`^@`).

- **Do:** write payload files as BOM-free UTF-8 using .NET (`[System.IO.File]::WriteAllText($path, $content, [System.Text.UTF8Encoding]::new($false))`) or Python before passing to `--body-file` or `-F body=@<file>`.
- **Don't:** redirect output with `>` in PowerShell 5.1 for API payload files, and don't pass multi-line or Markdown text inline via `--body "..."` or `-f body="..."` where shells expand backticks.

## A Python hook script saved as UTF-16LE does not start

Windows PowerShell 5.1's `>` and `Out-File` write UTF-16LE by default.
A Python script saved that way exits 1 with `SyntaxError: Non-UTF-8 code starting with '\xff'` (measured 2026-12-24, Python 3.13 on Windows 11).

- **Do:** save hook scripts with the Write or Edit tool, or with Python and `encoding="utf-8"`.
- **Don't:** write or patch a hook script with PowerShell 5.1's `>` or `Out-File`.
  There, `Out-File -Encoding utf8` still adds a byte order mark.
  Python itself accepts the mark, but Linux then does not recognize the `#!` line.
  A shell runs the file as shell code (`sh` prints `#!/usr/bin/env: not found`), and a direct launch fails with `Exec format error` (measured 2026-12-25, WSL2).

## Removing a worktree the shell is standing in

On Windows, `git worktree remove` on the folder that the shell is in fails with "Permission denied" after git has already dropped the worktree's record, and it leaves an empty folder behind
([ai-config#7377](https://github.com/Morrison-Lab/ai-config/pull/7377), 2026-12-25).

- **Do:** move the session's folder out of the worktree before you remove it.
- **Don't:** read "Permission denied" there as the worktree still being registered.
