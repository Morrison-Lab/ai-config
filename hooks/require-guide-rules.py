#!/usr/bin/env python3
"""PreToolUse DENY: a code or figure edit before the psc or pdv rules were read.

The lab keeps three guide sites: psw for prose, psc for code, and pdv for
figures. `require-psw-rules.py` gates prose. This hook gates the other two,
the same way (Ezra, 2026-12-01, Machine Learning course project: "does cai
include instructions to follow vds?" and "what about psc?"; vds was renamed
pdv on 2026-12-07). The rules to follow psc and pdv were prose only, and prose was already shown to be missed
for psw (ai-config#5166). Whether the session read the guide is decidable
from the transcript, so this DENIES rather than reminds.

WHAT IS DENIED
--------------
* psc: a Write, Edit or MultiEdit on an R, Python or Julia source file
  (`.R`, `.r`, `.py`, `.jl`), or on a `.qmd`, `.Rmd` or `.md` file whose
  written text opens an executable R, Python or Julia chunk, while the
  transcript holds no read of each chapter in `GUIDES["psc"]`.
* pdv: a Write, Edit or MultiEdit on a `.qmd`, `.Rmd`, `.R` or `.py` file whose
  name has a `fig` part (`_fig-x.qmd`, `x_fig.qmd`) or whose written text
  draws a figure (a `#fig-` div, an `{ojs}` chunk, plotly, ggplot2,
  Observable Plot or matplotlib), while the transcript holds no read of each
  chapter in `GUIDES["pdv"]`.

An edit can need both guides.

DISCHARGE
---------
A read-shaped call naming the chapter under a `psc` or `pdv` directory,
`morrison-lab.github.io/<guide>` or `Morrison-Lab/<guide>` (for pdv, its old
name `vds` counts too, since older clones keep that directory name): a Read, a WebFetch,
a GitHub file-contents call, or a Bash command using a read command (cat,
head, sed, grep, curl and the like) or a `gh api` call that prints a chapter
file (ai-config#6595). An Edit, a Write, or a Bash `ls` that
merely names the path does not count. psc's chapter `.qmd` files are only lists
of `include` lines, so a read of one does not count either (ai-config#6825):
read the rendered page, or a subfile under `chapters/<chapter>/`. The deny reason lists the paths and
URLs, so the next call can read them and retry.

Exempt: files under `memories/`, `shared/` and `outtakes/`, which hold no
running code or figures, and test files of hooks (`hooks/test-*.py`), whose
payloads quote chunk and figure markers as data. A scratch file is not exempt:
its path cannot show whether the code will be copied into a repository, and one
read of the chapters covers the whole session (ai-config#6595).

Fails OPEN and SILENT on any payload, transcript or parse trouble: a wedged
session is worse than a missed gate.
"""
import json
import os
import re
import sys

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from tool_names import standard_lines  # ai-config#7004
except ImportError as _exc:  # broken install: miss a renamed server's calls only
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/tool_names.py ({_exc})", file=sys.stderr)
    standard_lines = iter
try:
    from subagent_transcript import own_subagent_transcript
except ImportError as _exc:  # broken install: a subagent's own reads are missed
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/subagent_transcript.py ({_exc})", file=sys.stderr)

    def own_subagent_transcript(transcript_path, agent_id):  # noqa: D103
        return ""

GUIDES = {
    "psc": {
        "title": "Principles of Scientific Computing",
        # The chapter .qmd files hold only include lines (ai-config#6825).
        "stubs": True,
        "chapters": {
            "coding-style.qmd": "chapters/coding-style.qmd",
            "coding-practices.qmd": "chapters/coding-practices.qmd",
        },
    },
    "pdv": {
        "title": "Principles of Data Visualization",
        "chapters": {
            "colors.qmd": "chapters/colors.qmd",
            "interactive-figures.qmd": "chapters/interactive-figures.qmd",
            "legends.qmd": "chapters/legends.qmd",
        },
    },
}
EDIT_TOOLS = {"Write", "Edit", "MultiEdit"}
READ_TOOLS = {"Read", "WebFetch", "mcp__github__get_file_contents"}
READ_CMD_RE = re.compile(
    r"(?:^|[;&|(\s])(?:cat|bat|head|tail|less|more|sed|awk|grep|rg|nl|view|curl|wget)\s")
# `gh api` prints a file only with the raw media type (ai-config#6595).
GH_FILE_RE = re.compile(r"\s*gh\s+api\b.*/contents/chapters/[^\s'\"]*\.qmd\b")
GH_RAW_RE = re.compile(r"\bvnd\.github\.(?:v3\.)?raw\b")
EXEMPT_RE = re.compile(r"(?:^|/)(?:memories|shared|outtakes)/|(?:^|/)hooks/test-[^/]*\.py$")
CODE_EXT_RE = re.compile(r"\.(?:R|r|py|jl)$")
DOC_EXT_RE = re.compile(r"\.(?:qmd|Rmd|rmd|md)$")
CHUNK_RE = re.compile(r"^\s*```+\s*\{\s*(?:r|python|julia)\b", re.M)
FIG_EXT_RE = re.compile(r"\.(?:qmd|Rmd|rmd|R|r|py)$")
FIG_NAME_RE = re.compile(r"(?:^|/)_?(?:[^/]*[_-])?fig(?:[_-][^/]*)?\.[A-Za-z]+$")
FIG_TEXT_RE = re.compile(
    r"\{\s*#fig-|```+\s*\{\s*ojs\b|\bplotly\b|\bggplot\s*\(|\bPlot\.plot\s*\("
    r"|\bmatplotlib\b|\bplt\.(?:plot|subplots|figure|scatter)\s*\(")

# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
REASON_FILE = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "messages", "require-guide-rules.md")
REASON_FALLBACK = (
    "[hook: require-guide-rules] This edit changes {kind} (`{page}`); "
    "read these guide chapters first, then retry: {missing}.\n\n{sources}")


def reason_template() -> str:
    """The deny text, read from REASON_FILE; REASON_FALLBACK if it cannot be read."""
    try:
        with open(REASON_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return REASON_FALLBACK


def tool_uses(transcript_path, own=False):
    """The tool calls in a transcript. A subagent's `own` file marks every record as a sidechain."""
    with open(transcript_path, encoding="utf-8", errors="ignore") as fh:
        for line in standard_lines(fh):
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if not isinstance(rec, dict) or (rec.get("isSidechain") and not own):
                continue
            msg = rec.get("message") if isinstance(rec.get("message"), dict) else rec
            blocks = msg.get("content")
            if not isinstance(blocks, list):
                continue
            for block in blocks:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    yield block


# Older names a guide was published under; a read under one still discharges.
ALIASES = {"pdv": ["vds"]}


def source_re(guide):
    names = "|".join(re.escape(n) for n in [guide] + ALIASES.get(guide, []))
    return re.compile(
        r"(?:morrison-lab\.github\.io/(?:{0})|Morrison-Lab/(?:{0})|(?:^|/)(?:{0})/)".format(names),
        re.I)


def gh_prints(command):
    """The `gh api` calls in `command` that print a chapter file, in the form the deny text gives.

    A call that is saved, silenced, captured in a variable or piped onward earns nothing here;
    `gh api` has no option that writes a file."""
    # A backslash that continues the line reads as a slash here: see chapters_read.
    joined = re.sub(r"\s[\\/]\n", " ", command)
    parts = re.split(r"([;|\n]|&&)", re.sub(r"2>\s*(?:&1|/dev/null)", "", joined))
    calls = zip(parts[::2], parts[1::2] + [""])
    return " ".join(p for p, then in calls if GH_FILE_RE.match(p) and GH_RAW_RE.search(p)
                    and then != "|" and ">" not in p and "--silent" not in p)


def chapters_read(transcript_path, guides, own=False):
    seen = set()
    sources = {g: source_re(g) for g in guides}
    for block in tool_uses(transcript_path, own):
        inp = block.get("input") if isinstance(block.get("input"), dict) else {}
        tool = block.get("name") or ""
        # GitHub's file read names the repository apart from the path (ai-config#7363).
        where = "/".join(str(inp[k]) for k in ("owner", "repo", "path") if inp.get(k))
        text = " ".join(
            [where] + [str(inp.get(k) or "") for k in ("file_path", "command", "url")])
        # A Windows Read names the file with backslashes (ai-config#6689).
        text = text.replace("\\", "/")
        if tool == "Bash":
            if not READ_CMD_RE.search(text):
                text = gh_prints(text)  # only the calls that print a chapter count
        elif tool not in READ_TOOLS:
            continue
        for guide in guides:
            if not sources[guide].search(text):
                continue
            for name in GUIDES[guide]["chapters"]:
                stem = name[:-4]
                end = r"(?:\.html)?(?![\w.-])" if GUIDES[guide].get("stubs") else r"(?:\.qmd|\.html)?(?![\w-])"
                if re.search(r"(?<![\w-])" + re.escape(stem) + end, text):
                    seen.add((guide, name))
    return seen


def written_text(inp):
    parts = [inp.get("content"), inp.get("new_string")]
    for edit in inp.get("edits") or []:
        if isinstance(edit, dict):
            parts.append(edit.get("new_string"))
    return "\n".join(str(x) for x in parts if x)


def gated(payload):
    """Return (path, [(guide, kind), ...]) for a gated edit, else None."""
    if payload.get("tool_name") not in EDIT_TOOLS:
        return None
    inp = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    path = str(inp.get("file_path") or inp.get("path") or "").replace("\\", "/")
    if not path or EXEMPT_RE.search(path):
        return None
    text = written_text(inp)
    needs = []
    if CODE_EXT_RE.search(path) or (DOC_EXT_RE.search(path) and CHUNK_RE.search(text)):
        needs.append(("psc", "code"))
    if FIG_EXT_RE.search(path) and (FIG_NAME_RE.search(path) or FIG_TEXT_RE.search(text)):
        needs.append(("pdv", "a figure"))
    return (path, needs) if needs else None


def source_line(guide, page):
    """Where to read a missing chapter; `page` is its path with no extension."""
    url = f"https://morrison-lab.github.io/{guide}/{page}.html"
    api = f"gh api repos/Morrison-Lab/{guide}/contents/{page}"
    raw = "-H 'Accept: application/vnd.github.raw'"
    if GUIDES[guide].get("stubs"):
        return (f"- {url}, or the files under {guide}/{page}/ that cover this edit "
                f"({guide}/{page}.qmd holds only include lines, so it does not count).\n"
                f"  With no checkout, list them with `{api} --jq '.[].name'`,\n"
                f"  then print one with `{api}/<file>.qmd {raw}`")
    return f"- {guide}/{page}.qmd ({url}).\n  With no checkout: `{api}.qmd {raw}`"


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        hit = gated(payload) if isinstance(payload, dict) else None
        if not hit:
            return 0
        page, needs = hit
        transcript = payload.get("transcript_path")
        if not isinstance(transcript, str) or not os.path.isfile(transcript):
            return 0
        guides = [g for g, _ in needs]
        read = chapters_read(transcript, guides)
        mine = own_subagent_transcript(transcript, payload.get("agent_id"))
        if mine:  # inside a subagent, its own reads count too (ai-config#6352)
            read |= chapters_read(mine, guides, own=True)
        missing = [(g, n) for g in guides for n in GUIDES[g]["chapters"] if (g, n) not in read]
        if not missing:
            return 0
    except Exception:
        return 0
    kinds = " and ".join(k for g, k in needs if any(m[0] == g for m in missing))
    sources = "\n".join(source_line(g, GUIDES[g]["chapters"][n][:-4]) for g, n in missing)
    reason = reason_template().format(
        kind=kinds, page=os.path.basename(page),
        missing=", ".join(f"{g}/{n}" for g, n in missing), sources=sources)
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
            "additionalContext": reason,
        },
        "systemMessage": "Blocked: read the psc or pdv guide chapters before editing code or a figure.",
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
