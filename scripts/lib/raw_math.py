"""Find raw LaTeX math notation that a shared semantic macro already names.

Shared by `scripts/check-raw-math.py` (the lint) and
`hooks/warn-raw-math-notation.py` (the write-time warning).
Both extend BUILTIN_RULES from the macros library itself (`load_rules`),
found for a file by `read_macros_library`: the macros submodule that the
file's git repository declares in `.gitmodules`.

The rule they enforce is in `skills/use-math-macros/SKILL.md`: any LaTeX
math, in any repo or format, uses the shared macros library
(`Morrison-Lab/macros`) wherever a macro names the concept (ai-config#4221).

Two sources of rules:

- BUILTIN_RULES: operators whose raw spellings vary too much to derive
  (`\\mathbb{E}`, `\\operatorname{Var}`, `\\text{logit}`, `{\\rm E}`, ...),
  each mapped to the library macro that names it.
- derive_rules(): every zero-argument `\\def\\NAME{\\operatorname{X}}` in a
  macros file, mapped from the raw `\\operatorname{X}` (or `\\mathrm{X}`,
  `\\text{X}`) back to `\\NAME`, so a new library operator is covered
  without editing this file.

A third, fixed class, SYMBOL_RULES, flags notation that is not a concept:
a bare letter symbol (`\\ell`), manual delimiter sizing (`\\big(`, `\\left(`), a raw
transpose (`^\\top`), the natural numbers or an integer set with a `+` script
(`\\mathbb{N}`, `\\Nat`, `\\mathbb{Z}^+`), a font command used as a symbol (`\\mathbb{R}`,
`\\mathcal{L}`), and a bare conditioning, set-builder or divisibility bar (`\\mid`),
naming the macros that replace each.
It also flags a set of reals given by inequalities on one variable, a two-sided
chain inside `\\Pr` or an inequality in set-builder notation, which is an interval
(`\\sb{a, b}`, `\\paren{a, b}`).
"""
from __future__ import annotations

import os
import posixpath
import re
import subprocess
import time
from pathlib import Path

BUILTIN_RULES: dict[str, str] = {
    "E": r"\Ep (bare operator) or \E{...} (subscripted)",
    "P": r"\P (bare operator) or \Pf{...}",
    "Var": r"\Var{...}",
    "Cov": r"\Cov{...}",
    "Cor": r"\Cor{...}",
    "Corr": r"\Corr{...}",
    "logit": r"\logit",
    "expit": r"\expit",
}

# Symbols that spell a letter rather than name a concept. Each maps to the
# concept macros that replace it; the right one depends on the meaning.
_BS = "\\\\"
# Blackboard-bold N and Z in the amssymb, amsfonts, bbm and dsfont spellings,
# and one script that may sit before a "+" script (\mathbb{Z}^n_+).
_BBB = _BS + r"(?:mathbb|mathbbm|mathds|Bbb)\s*"
_BBB_N = _BBB + r"(?:\{\s*N\s*\}|N(?![A-Za-z]))"
_INTS = (r"(?:" + _BBB + r"(?:\{\s*Z\s*\}|Z(?![A-Za-z]))|" + _BS
         + r"(?:bbZ|Z|integers)(?![A-Za-z])|\u2124)")
_ONE_SCRIPT = r"\s*[_^]\s*(?:\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}|" + _BS + r"[A-Za-z]+|[^\s{}\\])"
# A set of reals given by inequalities on one variable: a two-sided chain in
# a probability, or an inequality in set-builder notation. Each is an
# interval (Ezra, 2026-12-14, pds#616). A one-sided Pr(X <= x) is the CDF's
# own form and is not flagged, nor is a chain on an index letter (i to n).
_REL = (r"(?:<|>|" + _BS + r"(?:lt|gt)(?![A-Za-z])|" + _BS
        + r"(?:le|ge)(?:q|qslant)?(?![A-Za-z]))")
_OPND = (r"(?:-?\s*\d+(?:\.\d+)?|-?\s*" + _BS + r"infty(?![A-Za-z])|"
         + _BS + r"?[A-Za-z]+(?:_\{?[A-Za-z0-9]+\}?)?)")
_VAR = r"(?![i-n](?![A-Za-z]))[A-Za-z](?![A-Za-z_])"
_CHAIN = _OPND + r"\s*" + _REL + r"\s*" + _VAR + r"\s*" + _REL + r"\s*" + _OPND
_ONE_IQ = r"(?:" + _VAR + r"\s*" + _REL + r"\s*" + _OPND + r"|" + _OPND + r"\s*" + _REL + r"\s*" + _VAR + r")"
_PROB_OPEN = (_BS + r"(?:Pr|P)f?(?![A-Za-z])\s*(?:\(|\{|" + _BS + r"paren\s*\{|"
              + _BS + r"left\s*\()\s*")
_SETB_OPEN = (r"(?:" + _BS + r"setbuild\s*\{\s*[A-Za-z]\s*\}\s*\{|(?:" + _BS + r"(?:set|cb)\s*\{|"
              + _BS + r"\{)\s*[A-Za-z]\s*(?:" + _BS + r"in\s*" + _BS + r"reals\s*)?(?::|" + _BS
              + r"mid(?![A-Za-z]))\s*)")
SYMBOL_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(_BS + r"ell(?![A-Za-z])"),
     r"\llik (log-likelihood), \obsloss{i} (loss on one observation), "
     r"\lpnorm{p} (the name of an l_p norm) or \lbound (a lower bound); "
     r"a dummy index takes a Latin letter"),
    # A bare \mid: conditioning has macros, and set-builder notation has one.
    # gha's check-bare-mid (Morrison-Lab/gha#2274, merged 2026-12-02) is
    # the blocking half (Ezra, 2026-12-02, pds#555).
    (re.compile(_BS + r"mid(?![A-Za-z])"),
     r"\condE{A}{B}, \condVar{A}{B}, \condCov{A}{B}{C}, \condPr{A}{B}, \condpmf{A}{B}, "
     r"\condpdf{A}{B} or \condcdf{A}{B} for a conditional expectation, variance, "
     r"covariance, probability, mass function, density or distribution function, "
     r"\given for any other conditioning bar, \setbuild{element}{condition} for a set, "
     r"\divides for divisibility"),
    # Manual delimiter sizing: the macros size themselves.
    (re.compile(_BS + r"(?:big|Big|bigg|Bigg)[lrm]?\s*(?:[()\[\]|]|" + _BS + r"[{}|]|"
                + _BS + r"[lr](?:vert|Vert|brace|floor|ceil|angle)(?![A-Za-z]))"),
     r"\paren{}, \sb{}, \cb{}, \abs{}, \norm{} or \evalAt{}{} (they size themselves)"),
    # Manual \left ... \right pairs: the same sizing, written by hand.
    (re.compile(_BS + r"(?:left|right)(?![A-Za-z])"),
     r"\paren{}, \sb{}, \cb{}, \set{} or \abs{} (they size themselves)"),
    # A raw transpose.
    (re.compile(r"\^\s*(?:\{\s*" + _BS + r"top\s*\}|" + _BS + r"top(?![A-Za-z]))"),
     r"\tp{X}, \pt{...}, \dprod{a}{b} (a dot product) or \stprod{X}"),
    # Hand-written brackets around a row vector inside a transpose, as in
    # \tp{[x_1, x_2]} (ai-config#4793). A raw [ anywhere else is usually an
    # interval, a citation or an optional argument, so only this one is reported.
    (re.compile(_BS + r"tp\s*\{\s*\["),
     r"\tp{\sb{...}} (\sb sizes its brackets)"),
    # The natural numbers, or the integers with a "+" script: sources disagree
    # about whether either holds 0 (Ezra, 2026-12-01). gha's check-number-sets
    # is the blocking half; shared/writing/math-derivation-steps.md the rule.
    # The spellings mirror gha's check-number-sets, except a bare \N, which this
    # line-wide scan would also find in prose (gha scans math spans only).
    (re.compile(r"(?:" + _BBB_N + r"|" + _BS + r"(?:Nat|bbN|naturals)(?![A-Za-z])|\u2115"
                r"|" + _INTS + r"(?:" + _ONE_SCRIPT + r")??\s*[_^]\s*(?:\+|\{\s*\{?\s*\+\s*\}?\s*\})"
                r"|" + _INTS + r"\s*[\u207a\u208a])"),
     r"\nonnegints (prints Z_{>=0}) or \posints (prints Z_{>0}); whether N or Z^+ "
     r"holds 0 varies by source"),
    # The integers with a lower bound of 0 or 1 spelled out: what the macros print.
    (re.compile(_INTS + r"\s*_\s*\{\s*(?:" + _BS + r"geqslant|" + _BS + r"geq|"
                + _BS + r"ge(?![A-Za-z])|>|\u2265)\s*[01]\s*\}"),
     r"\nonnegints or \posints (they print this)"),
    # A blackboard-bold F is usually a finite field, never the F distribution
    # that the library's \dF names (ai-config#4517).
    (re.compile(_BBB + r"(?:\{\s*F\s*\}|F(?![A-Za-z]))"),
     r"\ffield{q} for the finite field with q elements; for another concept, such as a "
     r"filtration, a macro named for it (add one if none exists)"),
    # A font command used to spell a symbol. A blackboard-bold N, or a Z that
    # one of the two rules above reports, is left to that rule.
    (re.compile(_BS + r"(?:mathbb(?!\s*(?:\{\s*N\s*\}|N(?![A-Za-z])))|mathcal|mathscr|mathfrak)"
                r"\s*(?:\{[^{}]*\}|[A-Za-z])"),
     r"a concept macro: \reals, \nonnegints, \Lik, \Ep, ... (search macros.qmd; add one "
     r"named for the concept if none exists)"),
    # A set of reals given by inequalities on one variable is an interval.
    (re.compile(_PROB_OPEN + _CHAIN),
     r"interval notation: \Prf{X \in \sb{a, b}} for a closed interval ([a, b]), "
     r"\paren{a, b} for an open one"),
    (re.compile(_SETB_OPEN + r"(?:" + _CHAIN + r"|" + _ONE_IQ + r")\s*" + r"(?:" + _BS + r"\}|\})"),
     r"interval notation: \sb{a, b} for a closed interval ([a, b]), \paren{a, b} for an open one"),
]

# A single letter in bold or sans-serif, or inside \text, is usually a
# matrix, a complexity class, or prose ("E-value"), so single-letter names
# are matched only in the wrappers that spell an operator.
_LETTER_WRAPPERS = r"(?:operatorname\*?|mathrm)"
_NAME_WRAPPERS = r"(?:operatorname\*?|mathrm|mathit|text|textrm|textup)"

# Greek-letter commands, for the lint's advisory lines (ai-config#4517). \pi
# is left out, since it is usually the constant.
_GREEK = re.compile(
    _BS + r"(?:(?:var)?(?:epsilon|theta|kappa|rho|sigma|phi|Gamma|Delta|Theta|Lambda|Xi|"
    r"Pi|Sigma|Upsilon|Phi|Psi|Omega)|varpi|alpha|beta|gamma|delta|zeta|eta|iota|"
    r"lambda|mu|nu|xi|tau|upsilon|chi|psi|omega)(?![A-Za-z])")

_DEFINITION = re.compile(
    r"\\(?:def|newcommand|renewcommand|providecommand|DeclareMathOperator)\*?(?![A-Za-z])")

_DERIVABLE = re.compile(
    r"\\def\\([A-Za-z]+)\{\\operatorname\{([A-Za-z]+)\}\}")

MATH_SUFFIXES = (".qmd", ".rmd", ".tex", ".md", ".r", ".rd", ".rnw", ".ipynb")
_MARKDOWN_SUFFIXES = (".qmd", ".rmd", ".md", ".ipynb")
LIBRARY_BASENAME = "macros.qmd"


def is_library(path) -> bool:
    """True for the macros library itself, which defines the raw forms."""
    return os.path.basename(str(path)) == LIBRARY_BASENAME


def is_markdown(path) -> bool:
    return str(path).lower().endswith(_MARKDOWN_SUFFIXES)


# The macros library's repository, as a submodule URL names it.
MACROS_REPOS = ("morrison-lab/macros", "d-morrison/macros")
DEFAULT_BUDGET = 2.0  # seconds, for all the git calls of one lookup
_URL_TAIL = re.compile(r"(?:^|[/:])([^/:]+/[^/:]+?)(?:\.git)?/*$")


def _git_root(start: Path) -> Path | None:
    """Return the nearest directory at or above `start` holding `.git`.

    `.git` may be a directory or, in a submodule or worktree, a file. The
    start need not exist (a Write may create the file and its directory).
    """
    for d in (start, *start.parents):
        if (d / ".git").exists():
            return d
    return None


_SUBMODULE = re.compile(r'\[\s*submodule\s+"([^"]*)"\s*\]')


def _gitmodules_entries(text: str):
    """Yield (name, path, url) for each submodule in a `.gitmodules` text."""
    sections: list[dict[str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            m = _SUBMODULE.match(line)
            sections.append({"name": m.group(1)} if m else {})
        elif "=" in line and sections:
            key, _, value = line.partition("=")
            value = value.strip()
            if value.startswith('"'):
                value = value[1:].partition('"')[0]
            else:  # git drops an unquoted value's trailing comment
                value = re.sub(r"\s+[#;].*$", "", value)
            sections[-1][key.strip().lower()] = value
    for sec in sections:
        if "name" in sec and "path" in sec and "url" in sec:
            yield sec["name"], sec["path"], sec["url"]


def is_macros_url(url: str, base: str | None = None) -> bool:
    """True when a submodule URL names the macros library's repository.

    A relative URL (`../macros.git`) is resolved against `base`, the
    superproject's own remote URL; without one it never matches.
    """
    url = url.strip()
    if url.startswith(("./", "../")):
        m = _URL_TAIL.search(base or "")
        if not m:
            return False
        url = posixpath.normpath(posixpath.join(m.group(1), url))
    m = _URL_TAIL.search(url)
    return bool(m) and m.group(1).lower() in MACROS_REPOS


def _origin_url(root: Path, deadline: float) -> str | None:
    p = subprocess.run(["git", "-C", str(root), "config", "--get", "remote.origin.url"],
                       capture_output=True, text=True, timeout=_left(deadline))
    return p.stdout.strip() if p.returncode == 0 else None


def _left(deadline: float) -> float:
    """Seconds left before `deadline`; raises TimeoutExpired once it passes."""
    left = deadline - time.monotonic()
    if left <= 0:
        raise subprocess.TimeoutExpired("git", 0)
    return left


def _macros_submodules(start, deadline: float):
    """Yield (git_root, name, path) for each macros submodule `start` sees.

    Walks up from `start` (a file or a directory, which need not exist) to
    its git root and reads `.gitmodules` there. Lab repos name the macros
    submodule differently (`latex-macros/`, `macros/`), so its URL, not its
    directory name, identifies it. Raises OSError or UnicodeDecodeError
    when `.gitmodules` exists but cannot be read.
    """
    start = Path(start).resolve()
    root = _git_root(start if start.is_dir() else start.parent)
    if root is None:
        return
    gm = root / ".gitmodules"
    if not gm.is_file():
        return
    origin: list[str | None] = []  # looked up once, and only for a relative URL
    for name, path, url in _gitmodules_entries(gm.read_text(encoding="utf-8")):
        if url.startswith(("./", "../")) and not origin:
            try:
                origin.append(_origin_url(root, deadline))
            except (OSError, subprocess.SubprocessError):
                origin.append(None)
        if is_macros_url(url, origin[0] if origin else None):
            yield root, name, path


def _git_show(git_dir: str, spec: str, deadline: float) -> str | None:
    """The blob at `spec`, or None if absent; a non-UTF-8 blob raises."""
    p = subprocess.run(["git", "--git-dir", git_dir, "show", spec],
                       capture_output=True, timeout=_left(deadline))
    return p.stdout.decode("utf-8") if p.returncode == 0 else None


def read_macros_library(start, budget: float = DEFAULT_BUDGET) -> tuple[str, str] | None:
    """Return (source, text) of the macros library for `start`, or None.

    Reads the checked-out `macros.qmd` when there is one. A worktree often
    leaves the submodule uninitialised, so otherwise the library is read
    from the submodule's clone in the superproject's git directory
    (`modules/<name>`): the commit the superproject pins, or that clone's
    HEAD when the pinned commit was never fetched. Every git call shares one
    `budget` of seconds, so a hung git costs the write-time hook at most
    that; past it the lookup gives up (None). Raises OSError or
    UnicodeDecodeError when the library it finds, checked out or in the
    clone, cannot be read or is not UTF-8.
    """
    deadline = time.monotonic() + budget
    subs = list(_macros_submodules(start, deadline))
    for root, _name, path in subs:
        lib = (root / path / LIBRARY_BASENAME).resolve()
        # A path with `..`, an absolute path or a symlink must not lead out of the repo.
        if lib.is_relative_to(root) and lib.is_file():
            return str(lib), lib.read_text(encoding="utf-8")
    for root, name, path in subs:
        try:
            common = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "--path-format=absolute",
                 "--git-common-dir"], capture_output=True, text=True,
                timeout=_left(deadline))
            if common.returncode != 0:
                continue
            modules = (Path(common.stdout.strip()) / "modules").resolve()
            git_dir = (modules / name).resolve()
            if not (git_dir.is_relative_to(modules) and git_dir.is_dir()):
                continue
            git_dir = str(git_dir)
            pin = subprocess.run(["git", "-C", str(root), "ls-tree", "HEAD", "--", path],
                                 capture_output=True, text=True, timeout=_left(deadline))
            fields = pin.stdout.split()  # "<mode> commit <sha>\t<path>"
            revs = ([fields[2]] if len(fields) > 2 and fields[1] == "commit" else []) + ["HEAD"]
            for rev in revs:
                text = _git_show(git_dir, f"{rev}:{LIBRARY_BASENAME}", deadline)
                if text is not None:
                    return f"{git_dir} at {rev[:12]}", text
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def derive_rules(macros_text: str) -> dict[str, str]:
    """Map each raw operator name to the zero-arg macro that defines it."""
    rules: dict[str, str] = {}
    for name, op in _DERIVABLE.findall(macros_text):
        rules.setdefault(op, "\\" + name)
    return rules


def load_rules(macros_file: Path | None = None,
               macros_text: str | None = None) -> dict[str, str]:
    """BUILTIN_RULES extended from a macros library, given as a file or its text."""
    rules = dict(BUILTIN_RULES)
    if macros_file is not None:
        macros_text = macros_file.read_text(encoding="utf-8")
    if macros_text is not None:
        for op, macro in derive_rules(macros_text).items():
            rules.setdefault(op, macro)
    return rules


def compile_rules(rules: dict[str, str]) -> re.Pattern[str]:
    def alt(names):
        return "|".join(sorted((re.escape(n) for n in names), key=len, reverse=True))
    letters = alt(n for n in rules if len(n) == 1)
    words = alt(n for n in rules if len(n) > 1)
    parts = []
    if letters:
        parts.append(r"\\" + _LETTER_WRAPPERS + r"\s*\{\s*(" + letters + r")\s*\}")
    # In \mathbb, only the built-in letters name an operator (E, P). A letter
    # derived from the library (\operatorname{F}, the F distribution) means
    # something else there: \mathbb{F} is a finite field.
    bold = alt(n for n in rules if len(n) == 1 and n in BUILTIN_RULES)
    if bold:
        parts.append(r"\\mathbb\s*\{\s*(" + bold + r")\s*\}")
        parts.append(r"\\mathbb\s+(" + bold + r")\b")
    if words:
        parts.append(r"\\" + _NAME_WRAPPERS + r"\s*\{\s*(" + words + r")\s*\}")
    # {\rm E}, \mathop{\rm Var}: the old font switch, any name.
    parts.append(r"\\rm\s+(" + alt(rules) + r")\b")
    return re.compile("|".join(parts))


def _definition_end(text: str, start: int, limit: int) -> int | None:
    r"""Return the end of the definition whose command ends at `start`.

    The definition is the macro's name (`\Ep`, or `{\Ep}`), an optional
    argument spec (`[1]`, `#1`), and one brace body. The walk skips escaped
    characters such as `\{` and `%` comments, and stops at a blank line.
    It returns None for anything that does not parse as a definition (a
    prose mention, a truncated body), so that text is scanned, not hidden.
    The walk never passes `limit`, the start of the next definition command,
    so each character is walked at most once across all definitions.
    """
    i = start
    depth = 0
    named = False  # the macro's name has been read
    in_spec = False  # inside [..] at depth 0
    while i < limit:
        c = text[i]
        if c == "\n" and text.startswith("\n", i + 1):
            return None  # a blank line ends the search
        if c == "\\":
            j = i + 1
            while j < limit and text[j].isalpha():
                j += 1
            if depth == 0 and not in_spec:
                if named:  # a second control sequence before any body
                    return None
                named = True
            i = max(j, i + 2)
            continue
        if c == "%":
            nl = text.find("\n", i, limit)
            i = limit if nl < 0 else nl + 1
            continue
        if in_spec:
            in_spec = c != "]"
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth < 0:
                return None
            if depth == 0:
                if named:
                    return i + 1
                named = True  # that group was the name: {\Ep}
        elif depth == 0:
            if c == "[" and named:
                in_spec = True
            elif not (c.isspace() or c.isdigit() or c == "#"):
                return None  # ordinary text: not a definition
        i += 1
    return None


def _mask_definitions(text: str) -> str:
    """Blank each macro definition's span, keeping line breaks.

    Works on the whole text in one pass, so a body that starts on the next
    line (`\\newcommand{\\Ex}{%` then the body) is masked too.
    """
    pieces = []
    pos = 0
    matches = list(_DEFINITION.finditer(text))
    for k, m in enumerate(matches):
        if m.start() < pos:
            continue  # inside a definition already masked
        limit = matches[k + 1].start() if k + 1 < len(matches) else len(text)
        end = _definition_end(text, m.end(), limit)
        if end is None:
            continue
        pieces.append(text[pos:m.start()])
        pieces.append(re.sub(r"[^\n]", " ", text[m.start():end]))
        pos = end
    pieces.append(text[pos:])
    return "".join(pieces)


# Markdown block structure, as CommonMark nests it: a fence belongs to the
# blockquotes and list items around it, and ends when one of them ends.
_QUOTE = re.compile(r" {0,3}> ?")
_ITEM = re.compile(r"( {0,3})([-*+]|[0-9]{1,9}[.)])( +|$)")
_RULE = re.compile(
    r" {0,3}(?:- *- *-[- ]*|\* *\* *\*[* ]*|_ *_ *_[_ ]*)$"
)
_HEADING = re.compile(r" {0,3}#{1,6}(?: |$)")
_FENCE = re.compile(r"( *)(`{3,}|~{3,})(.*)$")
_IN_QUOTE = -1  # a container that is a blockquote; a list item is its width
# Bounds that keep the scan linear on hostile input. Past either one, a line
# is scanned as text, so nothing is hidden.
_MAX_NESTING = 50  # containers opened by one line
_MAX_LOOKAHEAD = 1000  # lines searched for an over-indented fence's closer


def _fence(rest: str):
    """Return the match for a line that has the shape of a fence, or None."""
    m = _FENCE.match(rest)
    # A backtick fence's info string cannot contain a backtick.
    if not m or (m.group(2)[0] == "`" and "`" in m.group(3)):
        return None
    return m


def _closes(rest: str, opener: str) -> bool:
    """True when `rest` closes the fence that `opener` opened."""
    run = rest.lstrip(" ").rstrip()
    return len(run) >= len(opener) and run == opener[0] * len(run)


def _indent(rest: str) -> int:
    return len(rest) - len(rest.lstrip(" "))


def _continue(rest: str, containers: list[int]) -> tuple[int, str]:
    """Match a line against the open containers.

    Returns how many of them it continues and what is left of the line.
    """
    for k, width in enumerate(containers):
        if width == _IN_QUOTE:
            m = _QUOTE.match(rest)
            if not m:
                return k, rest
            rest = rest[m.end():]
        elif rest.strip():
            if _indent(rest) < width:
                return k, rest
            rest = rest[width:]
    return len(containers), rest


def _interrupts(rest: str, item) -> bool:
    """True when a list item may end a paragraph: it has text and starts at 1."""
    return bool(rest[item.end():].strip()) and item.group(2) in ("-", "*", "+", "1.", "1)")


def _open_containers(rest: str, in_paragraph: bool) -> tuple[list[int], str]:
    """Return the blockquotes and list items a line opens, and the rest of it."""
    opened: list[int] = []
    while len(opened) < _MAX_NESTING:
        quote = _QUOTE.match(rest)
        item = None if _RULE.match(rest) else _ITEM.match(rest)
        if quote:
            opened.append(_IN_QUOTE)
            rest = rest[quote.end():]
        elif item and not (in_paragraph and not opened and not _interrupts(rest, item)):
            # Five or more spaces after the marker start an indented code
            # block one column after it, and so does an empty first line.
            spaces = len(item.group(3))
            fits = 1 <= spaces <= 4 and item.end() < len(rest)
            width = item.end(2) + (spaces if fits else 1)
            opened.append(width)
            rest = rest[width:]
        else:
            break
    return opened, rest


def _indented_fence_end(lines: list[str], start: int, m) -> int | None:
    """Return the line that closes a fence-like line indented 4 or more spaces.

    Such a line is an indented code block, not a fence, unless the text is a
    fragment of a list item whose marker is not in it, as an edit's new text
    often is. It counts as a fence only when a closer comes before the
    indentation ends.
    """
    margin = m.group(1)
    for k in range(start + 1, min(len(lines), start + 1 + _MAX_LOOKAHEAD)):
        if not lines[k].startswith(margin) and lines[k].strip():
            return None
        if _closes(lines[k], m.group(2)):
            return k
    return None


def _mask_spans(line: str) -> str:
    """Blank inline code spans, in time linear in the line's length.

    A span opens at a backtick run and closes at the next run of the same
    length. A backslash escapes the first backtick of an opening run, but
    not a closing one, since escapes do not work inside a span. A run with
    no matching closer is left as text, so the math after it is still
    scanned.
    """
    runs = []  # (start, end, escaped)
    i, n = 0, len(line)
    slashes = 0  # backslashes immediately before line[i]
    while i < n:
        if line[i] == "`":
            j = i
            while j < n and line[j] == "`":
                j += 1
            runs.append((i, j, slashes % 2 == 1))
            slashes = 0
            i = j
        else:
            slashes = slashes + 1 if line[i] == "\\" else 0
            i += 1
    later: dict[int, list[int]] = {}  # run length -> later run indexes, reversed
    for k in range(len(runs) - 1, -1, -1):
        later.setdefault(runs[k][1] - runs[k][0], []).append(k)
    out = list(line)
    k = 0
    while k < len(runs):
        start, end, escaped = runs[k]
        start += escaped  # an escaped first backtick is literal text
        stack = later.get(end - start, [])
        while stack and stack[-1] <= k:
            stack.pop()
        if start == end or not stack:
            k += 1
            continue
        close = stack.pop()
        out[start:runs[close][1]] = " " * (runs[close][1] - start)
        k = close + 1
    return "".join(out)


def _mask_code(lines):
    """Blank fenced blocks and inline code spans in Markdown-like text."""
    lines = [line.expandtabs(4) for line in lines]
    containers: list[int] = []
    opener = None  # the open fence's marker, e.g. "````"
    in_paragraph = False
    skip_to = -1  # the last line of a fence in a list-item fragment
    for number, line in enumerate(lines):
        if number <= skip_to:
            yield ""
            continue
        kept, rest = _continue(line, containers)
        if opener is not None and kept == len(containers):
            if _closes(rest, opener) and _indent(rest) < 4:
                opener = None
            yield ""
            continue
        opener = None  # a container that held the fence ended, and it with it
        opened, rest = _open_containers(
            rest, in_paragraph and kept == len(containers))
        m = _fence(rest)
        if m and len(m.group(1)) < 4:
            containers = containers[:kept] + opened
            opener = m.group(2)
            in_paragraph = False
            yield ""
            continue
        ends = not rest.strip() or _HEADING.match(rest) or _RULE.match(rest)
        lazy = in_paragraph and not opened and not ends
        if not lazy:
            containers = containers[:kept] + opened
        end = _indented_fence_end(lines, number, m) if m and not containers else None
        if end is not None:
            skip_to = end
            in_paragraph = False
            yield ""
            continue
        in_paragraph = not ends and (lazy or _indent(rest) < 4)
        yield _mask_spans(line)


def _scannable_lines(text: str, markdown: bool) -> list[str]:
    """The text's lines, with code (in Markdown) and macro definitions blanked."""
    lines = text.splitlines()
    if markdown:
        lines = list(_mask_code(lines))
    return _mask_definitions("\n".join(lines)).split("\n")


def find_greek(text: str, markdown: bool = False) -> dict[str, list[int]]:
    """Map each raw Greek-letter command to the line numbers that use it.

    Advisory: a passage that discusses the notation may write the letter, and
    this scan cannot tell one, so the caller must not fail on these.
    """
    found: dict[str, list[int]] = {}
    for lineno, line in enumerate(_scannable_lines(text, markdown), 1):
        for m in _GREEK.finditer(line):
            found.setdefault(m.group(0), []).append(lineno)
    return found


def find_raw(text: str, rules: dict[str, str] | None = None, markdown: bool = False):
    """Yield (line_number, raw_text, suggested_macro) for each hit.

    markdown=True skips fenced code blocks and inline code spans, so prose
    can quote a raw form.
    """
    rules = rules or BUILTIN_RULES
    rx = compile_rules(rules)
    for lineno, line in enumerate(_scannable_lines(text, markdown), 1):
        named = []
        for m in rx.finditer(line):
            name = next(g for g in m.groups() if g)
            named.append(m.span())
            yield lineno, m.group(0), rules[name]
        for sym, hint in SYMBOL_RULES:
            for m in sym.finditer(line):
                # An operator already named above (\mathbb{E}), or a symbol an
                # earlier, more specific rule reported (\mathbb{Z}^+), is
                # reported once.
                if any(s < m.end() and m.start() < e for s, e in named):
                    continue
                named.append(m.span())
                yield lineno, m.group(0), hint
