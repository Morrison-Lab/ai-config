"""Derive the preview links a notes-repo PR description owes, and check them.

A PR in a notes repo links, in its description, the start of every section of
the PR preview that its diff changes (Ezra, 2026-12-01, ai-config#6291):
`<site-url>pr-preview/pr-<N>/<page>.html#<anchor>`. This module works out
which links those are, from the diff and the head's source, and which of them
the description lacks.

How a changed line maps to a link:

1. Every rendered page is expanded with its `{{< include >}}` shortcodes, so
   each line of the assembled page knows the source file and line it came
   from. A change in a subfile therefore maps to every page that includes it.
2. Walking the assembled page, each line gets its section (the nearest
   heading above it, or the top of the page before the first heading) and the
   ids of the divs and labelled code chunks that contain it.
3. A changed line is covered when the description links the line's page with
   its section's anchor or the id of any div that contains the line. The
   suggested link is the innermost id, since that is where the reader lands
   closest to the change.

Heading ids follow Pandoc's `auto_identifiers` rule when the heading sets no
explicit `{#id}`, numbered `-1`, `-2` for repeats within the page. A heading
that opens a div is that div's title (a callout's or a theorem's), not a
section, so it starts none.
"""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is in every CI image here
    yaml = None

# Repositories whose PRs owe the links: the lab's Quarto notes sites.
# mlg is absent on purpose: its Pages site is private and carries answer keys.
NOTES_REPOS = frozenset({
    "lds", "mds", "pds", "sds", "mcs", "psw", "psc", "rme", "win", "cie",
    "ids", "cds", "acc", "ccds", "dds", "vds", "pdv",
})

# PRs opened before the rule took effect are reported, not blocked, so the
# gate does not stop merges already queued for Ezra's word (ai-config#6291).
RULE_START = "2026-12-02T00:30:00Z"

# A body line that waives the check, with a reason after the dash.
EXEMPT_RE = re.compile(r"(?im)^\s*section-links:\s*exempt\s*[-:]\s*\S.*$")

INCLUDE_RE = re.compile(r"^\s*\{\{<\s*include\s+(\S+?)\s*>\}\}\s*$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*(\{[^{}]*\})?\s*$")
DIV_RE = re.compile(r"^(:{3,})\s*(.*?)\s*$")
FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})(.*)$")
ID_RE = re.compile(r"(?:^|[\s{])#([A-Za-z][\w:.-]*)")
CLASS_RE = re.compile(r"(?:^|[\s{])\.([A-Za-z][\w-]*)")
# A heading inside one of these divs is a tab, not a section.
TAB_CLASSES = frozenset({"panel-tabset"})
URL_RE = re.compile(r"https?://[^\s<>()\[\]\"'`]+")
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


class SectionLinksError(Exception):
    """The links could not be derived (a fetch or a parse failed)."""


@dataclass(frozen=True)
class Target:
    """One place in the preview a changed line can be linked by."""

    page_html: str          # e.g. "chapters/regularization.html"
    anchor: str             # "" means the top of the page
    label: str


@dataclass
class Requirement:
    """A changed line's acceptable links; any one of them covers it."""

    page_html: str
    page_title: str
    suggested: Target
    allowed: Tuple[str, ...]  # anchors on page_html, "" for the page itself
    sources: Set[Tuple[str, int]] = field(default_factory=set)


# --------------------------------------------------------------------------
# Diff parsing


def text_lines(text: str) -> List[str]:
    """Lines as git numbers them: split on newline only.

    `str.splitlines()` also breaks on U+2028, a form feed and other
    characters git does not count, which would shift every later line number.
    """
    if not text:
        return []
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return [line[:-1] if line.endswith("\r") else line for line in lines]


def changed_new_lines(patch: str) -> Set[int]:
    """New-file line numbers a hunk-only patch (no file headers) adds or changes.

    A deleted line contributes the new-file line just before it (at least
    line 1), so a removal, even at the end of a file, still names a place in
    the page. A patch here holds no `---`/`+++` file headers (GitHub's
    `patch` field never does, and `split_git_diff` drops them), so a removed
    `---` rule is content, not a header.
    """
    lines: Set[int] = set()
    new_no = 0
    for raw in text_lines(patch):
        m = HUNK_RE.match(raw)
        if m:
            new_no = int(m.group(1))
            count = 1 if m.group(2) is None else int(m.group(2))
            if count == 0:
                lines.add(max(new_no, 1))
                new_no += 1
            continue
        if raw.startswith("+"):
            lines.add(new_no)
            new_no += 1
        elif raw.startswith("-"):
            lines.add(max(new_no - 1, 1))
        elif raw.startswith("\\"):
            continue
        else:
            new_no += 1
    return lines


def split_git_diff(diff: str) -> Dict[str, str]:
    """Split `git diff` output into {new path: hunks}; deleted files are left out.

    File headers are read only between a `diff --git` line and the file's
    first hunk, so an added line `++ x` (shown as `+++ x`) stays content.
    """
    out: Dict[str, str] = {}
    path: Optional[str] = None
    buf: List[str] = []
    in_header = False
    for raw in text_lines(diff):
        if raw.startswith("diff --git "):
            if path is not None:
                out[path] = "\n".join(buf)
            path, buf, in_header = None, [], True
            continue
        if in_header:
            if raw.startswith("+++ "):
                target = raw[4:].strip()
                path = None if target == "/dev/null" else target[2:] if target.startswith("b/") else target
            if not raw.startswith("@@"):
                continue
            in_header = False
        buf.append(raw)
    if path is not None:
        out[path] = "\n".join(buf)
    return out


# --------------------------------------------------------------------------
# Quarto project reading


if yaml is not None:
    class _QuartoLoader(yaml.SafeLoader):
        """SafeLoader that reads Quarto's `!expr` and other tags as plain values."""

    def _tagged(loader, _suffix, node):
        if isinstance(node, yaml.ScalarNode):
            return loader.construct_scalar(node)
        if isinstance(node, yaml.SequenceNode):
            return loader.construct_sequence(node)
        return loader.construct_mapping(node)

    _QuartoLoader.add_multi_constructor("!", _tagged)


def _load_yaml(text: str):
    if yaml is None:
        return None
    try:
        return yaml.load(text, Loader=_QuartoLoader)
    except yaml.YAMLError:
        return None


def front_matter(text: str) -> dict:
    lines = text_lines(text)
    if not lines or lines[0].strip() != "---":
        return {}
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            data = _load_yaml("\n".join(lines[1:i]))
            return data if isinstance(data, dict) else {}
    return {}


def front_matter_end(lines: List[str]) -> int:
    """Index of the first line after a leading YAML block, else 0."""
    if not lines or lines[0].strip() != "---":
        return 0
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            return i + 1
    return 0


def _project_configs(root: Path) -> List[dict]:
    configs = []
    for path in sorted(root.glob("_quarto*.yml")) + sorted(root.glob("_quarto*.yaml")):
        data = _load_yaml(path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(data, dict):
            configs.append(data)
    return configs


def site_url(repo: str) -> str:
    """The repository's own Pages site, where its PR previews deploy.

    Not the project's `site-url`: that can name another host (win's still
    says ucdavis.github.io) or another repository, such as a renamed one's old name, while
    the preview action always deploys to the repository's own Pages.
    """
    owner, _, name = repo.rpartition("/")
    return f"https://{(owner or 'Morrison-Lab').lower()}.github.io/{name}/"


def render_list(root: Path) -> Optional[List[str]]:
    entries: List[str] = []
    found = False
    for cfg in _project_configs(root):
        project = cfg.get("project")
        if isinstance(project, dict) and isinstance(project.get("render"), list):
            found = True
            entries.extend(str(e) for e in project["render"])
    return entries if found else None


def _glob_re(pattern: str) -> "re.Pattern[str]":
    """A `project: render:` pattern as Quarto matches it (ai-config#6617).

    `*` stays inside one folder and `**` does not. A pattern with a wildcard
    and no leading `/` can start in any folder; a plain name is read from the
    root. A match that is a folder covers what is in it, and a trailing `/`
    matches folders only, so `!chapters/*/` leaves out the subfiles kept under
    each chapter.
    """
    anywhere = re.search(r"[*?\[]", pattern) and not pattern.startswith("/")
    out = r"(?:.*/)?" if anywhere else ""
    for token in re.findall(r"\*\*/|\*\*|\*|\?|\[[^\]/]+\]|[^*?\[]+|\[", pattern.strip("/")):
        if token.startswith("[") and token.endswith("]"):
            out += token.replace("[!", "[^")
        else:
            out += {"**/": r"(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}.get(token) or re.escape(token)
    return re.compile(out + ("/.*" if pattern.endswith("/") else "(?:/.*)?") + r"\Z")


def _is_hidden(rel: str) -> bool:
    return any(part.startswith(("_", ".")) for part in rel.split("/"))


def rendered_pages(root: Path) -> List[str]:
    """Project-relative paths of the .qmd pages the site renders."""
    pages = []
    listed = render_list(root)
    positive = [_glob_re(e) for e in listed or [] if not e.startswith("!")]
    negative = [_glob_re(e[1:]) for e in listed or [] if e.startswith("!")]
    found = []
    # os.walk does not follow a symlinked directory, so `mds -> .` adds no copies.
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()]
        found.extend(Path(dirpath) / f for f in filenames if f.endswith(".qmd"))
    for path in sorted(found):
        rel = path.relative_to(root).as_posix()
        if _is_hidden(rel) or rel.startswith(("renv/", "node_modules/")):
            continue
        if listed is not None:
            if not any(p.match(rel) for p in positive) or any(p.match(rel) for p in negative):
                continue
        pages.append(rel)
    return pages


def page_html(root: Path, page: str) -> str:
    meta = front_matter((root / page).read_text(encoding="utf-8", errors="replace"))
    fmt = meta.get("format")
    out = None
    if isinstance(fmt, dict) and isinstance(fmt.get("html"), dict):
        out = fmt["html"].get("output-file")
    if not out and isinstance(meta.get("output-file"), str) and not isinstance(fmt, dict):
        out = meta["output-file"]
    parent = os.path.dirname(page)
    if out:
        name = out if out.endswith(".html") else f"{out}.html"
        return f"{parent}/{name}" if parent else name
    return page[: -len(".qmd")] + ".html"


def page_title(root: Path, page: str) -> str:
    title = front_matter((root / page).read_text(encoding="utf-8", errors="replace")).get("title")
    return str(title) if title else page


# --------------------------------------------------------------------------
# Include expansion and anchors


@dataclass
class Line:
    text: str
    src: str
    lineno: int
    marker: bool = False  # an include line, replaced by what it includes
    front: bool = False   # a line of an included file's front matter


def _resolve_include(root: Path, target: str, including: str, page: str) -> Optional[str]:
    target = target.strip("\"'")
    candidates = []
    if target.startswith("/"):
        candidates.append(target.lstrip("/"))
    else:
        candidates.append(os.path.normpath(os.path.join(os.path.dirname(including), target)))
        candidates.append(os.path.normpath(os.path.join(os.path.dirname(page), target)))
        candidates.append(os.path.normpath(target))
    real_root = os.path.realpath(root)
    for cand in candidates:
        if (root / cand).is_file():
            # Through a symlinked directory, name the file by its real path,
            # which is the name the diff uses.
            real = os.path.relpath(os.path.realpath(root / cand), real_root)
            if real.startswith(".."):
                return None
            return Path(real).as_posix()
    return None


def expand(root: Path, page: str) -> List[Line]:
    """The page's lines with includes expanded, each tagged with its source."""
    out: List[Line] = []

    def walk(rel: str, stack: Tuple[str, ...]) -> None:
        text = (root / rel).read_text(encoding="utf-8", errors="replace")
        lines = text_lines(text)
        start = front_matter_end(lines) if rel != page else 0
        # An include's front matter is not printed, but it is merged into the
        # page's metadata, so a change made only there owes the section of
        # the include (requirements() drops it beside a content change).
        out.extend(Line("", rel, i, marker=True, front=True) for i in range(1, start + 1))
        for i, raw in enumerate(lines[start:], start=start + 1):
            m = INCLUDE_RE.match(raw)
            if m:
                out.append(Line("", rel, i, marker=True))
                child = _resolve_include(root, m.group(1), rel, page)
                if child and child not in stack:
                    walk(child, stack + (child,))
                continue
            out.append(Line(raw, rel, i))

    walk(page, (page,))
    return out


def auto_id(heading: str) -> str:
    """Pandoc's auto_identifiers rule, on the heading's markdown source."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading)  # links, images
    text = re.sub(r"\[\^[^\]]*\]", "", text)                    # footnote refs
    text = re.sub(r"<[^>]+>", "", text)                         # raw HTML
    text = re.sub(r"[*`~]", "", text)                           # emphasis, code
    # Pandoc's `smart` extension turns these into an ellipsis and dashes,
    # which the rule then drops; left as ASCII, their periods and hyphens
    # would survive into the id ("student--teacher" is "studentteacher").
    # `---` goes first, or `--` would leave one of its hyphens behind.
    text = text.replace("...", "").replace("---", "").replace("--", "")
    text = unicodedata.normalize("NFC", text).lower()
    kept = "".join(ch for ch in text if ch.isalnum() or ch in "_-. " or ch.isspace())
    kept = re.sub(r"\s+", "-", kept.strip())
    kept = re.sub(r"^[^a-z]+", "", kept)
    return kept or "section"


@dataclass
class Place:
    section: str            # heading id, "" before the first heading
    section_label: str
    # (id, label) of the containing divs, outer first. A code chunk's
    # `#| label: fig-x` is left out: a chunk that draws two figures gets
    # `fig-x-1` and `fig-x-2` and no `fig-x` (lds gradient-descent page).
    ids: Tuple[Tuple[str, str], ...]


def places(lines: List[Line]) -> List[Place]:
    """The section and containing ids of each line of an expanded page."""
    result: List[Place] = []
    section, section_label = "", "top of page"
    div_stack: List[Tuple[Optional[str], frozenset]] = []  # (id, classes)
    used: Set[str] = set()
    fence: Optional[str] = None
    in_front = bool(lines) and lines[0].text.strip() == "---" and not lines[0].marker
    just_opened_div = False

    def containing() -> Tuple[Tuple[str, str], ...]:
        return tuple((d, d) for d, _ in div_stack if d)

    for idx, line in enumerate(lines):
        if line.marker:
            result.append(Place(section, section_label, containing()))
            continue
        text = line.text
        if in_front:
            result.append(Place(section, section_label, containing()))
            if idx > 0 and text.strip() in ("---", "..."):
                in_front = False
            continue
        fm = FENCE_RE.match(text)
        if fence is not None:
            result.append(Place(section, section_label, containing()))
            if fm and fm.group(2)[0] == fence[0] and len(fm.group(2)) >= len(fence) and not fm.group(3).strip():
                fence = None
            continue
        if fm:
            fence = fm.group(2)
            result.append(Place(section, section_label, containing()))
            continue
        dm = DIV_RE.match(text)
        if dm:
            attrs = dm.group(2)
            if attrs:
                if attrs.startswith("{"):
                    idm = ID_RE.search(attrs)
                    classes = frozenset(CLASS_RE.findall(attrs))
                else:
                    idm, classes = None, frozenset({attrs.split()[0]})
                div_stack.append((idm.group(1) if idm else None, classes))
                if idm:
                    used.add(idm.group(1))
                result.append(Place(section, section_label, containing()))
                just_opened_div = True
                continue
            if div_stack:
                result.append(Place(section, section_label, containing()))
                div_stack.pop()
                just_opened_div = False
                continue
        hm = HEADING_RE.match(text)
        if hm:
            # Every heading takes an id, a tab's or a div title's included, and
            # an automatic id skips any id already used above it: Pandoc gives
            # the second "Variance components" `variance-components-1` (rme).
            idm = ID_RE.search(hm.group(3) or "")
            title = hm.group(2)
            if idm:
                anchor = idm.group(1)
            else:
                base = auto_id(title)
                anchor, n = base, 0
                while anchor in used:
                    n += 1
                    anchor = f"{base}-{n}"
            used.add(anchor)
            in_tabset = any(classes & TAB_CLASSES for _, classes in div_stack)
            if not just_opened_div and not in_tabset:
                section, section_label = anchor, title.strip()
        if text.strip():
            just_opened_div = False
        result.append(Place(section, section_label, containing()))
    return result


# --------------------------------------------------------------------------
# Requirements and the description check


def requirements(
    root: Path, changed: Dict[str, Set[int]], added: Iterable[str] = (),
) -> Tuple[List[Requirement], List[str]]:
    """Each changed section's acceptable links, and notes about unmapped files.

    A file the PR adds owes one link per page it lands on, not one per
    section: a new page links its top (or any anchor on it), and a new
    subfile links any anchor its lines sit under. A page split otherwise
    asked for 238 links (mds#943).
    """
    added = set(added)
    reqs: Dict[tuple, Requirement] = {}
    mapped: Set[str] = set()
    wanted = {path for path, lines in changed.items() if path.endswith(".qmd") and lines}
    if not wanted:
        return [], []
    for page in rendered_pages(root):
        lines = expand(root, page)
        if not any(line.src in wanted for line in lines):
            continue
        html = page_html(root, page)
        title = page_title(root, page)
        hit = [line.src in wanted and line.lineno in changed[line.src] for line in lines]
        content_changed = {line.src for line, h in zip(lines, hit) if h and not line.front}
        for line, place, h in zip(lines, places(lines), hit):
            if not h or (line.front and line.src in content_changed):
                continue
            mapped.add(line.src)
            allowed = (place.section,) + tuple(i for i, _ in place.ids)
            if place.ids:
                anchor, label = place.ids[-1]
            else:
                anchor, label = place.section, place.section_label
            if line.src in added:
                key = (html, "added", line.src)
                req = reqs.get(key)
                if req is None:
                    if line.src == page:
                        target, first = Target(html, "", "new page"), ("",)
                    else:
                        target, first = Target(html, anchor, label), ()
                    req = reqs[key] = Requirement(html, title, target, first)
                req.allowed = req.allowed + tuple(a for a in allowed if a not in req.allowed)
                req.sources.add((line.src, line.lineno))
                continue
            key = (html, allowed)
            req = reqs.get(key)
            if req is None:
                req = reqs[key] = Requirement(html, title, Target(html, anchor, label), allowed)
            req.sources.add((line.src, line.lineno))
    notes = [f"{path} is on no rendered page, so it owes no link" for path in sorted(wanted - mapped)]
    ordered = sorted(reqs.values(), key=lambda r: (r.page_html, min(r.sources)))
    return ordered, notes


COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
FENCED_RE = re.compile(r"^(`{3,}|~{3,}).*?^\1[ \t]*$", re.S | re.M)


def _strip_host(url: str) -> str:
    return re.sub(r"^https?://", "", url).lower()


def linked_targets(body: str, pr_number: str, site: str) -> Set[Tuple[str, str]]:
    """(page_html, anchor) pairs the body links in this site's preview of this PR.

    A link counts only under `<site>pr-preview/pr-<N>/`, so another repo's
    preview with the same number does not, and only outside HTML comments
    and fenced code, so a template comment or a quoted example does not.
    """
    prefix = _strip_host(f"{site}pr-preview/pr-{pr_number}/")
    text = FENCED_RE.sub("", COMMENT_RE.sub("", body or ""))
    found: Set[Tuple[str, str]] = set()
    for raw in URL_RE.findall(text):
        # Sentence punctuation after a bare URL is not part of it, but `.`
        # and `_` can end a Pandoc id, so keep both readings.
        for url in {raw, raw.rstrip(".,;:!?*_")}:
            bare = _strip_host(url)
            if not bare.startswith(prefix):
                continue
            path, _, frag = url[len(url) - len(bare) + len(prefix):].partition("#")
            path = path.split("?", 1)[0]
            if path == "" or path.endswith("/"):
                path += "index.html"
            found.add((path, frag))
    return found


def missing(reqs: List[Requirement], body: str, pr_number: str, site: str) -> List[Requirement]:
    links = linked_targets(body, pr_number, site)
    return [r for r in reqs if not any((r.page_html, a) in links for a in r.allowed)]


def is_exempt(body: str) -> bool:
    return bool(EXEMPT_RE.search(body or ""))


def preview_url(site: str, pr_number: str, target: Target) -> str:
    url = f"{site}pr-preview/pr-{pr_number}/{target.page_html}"
    return f"{url}#{target.anchor}" if target.anchor else url


def markdown_list(reqs: List[Requirement], site: str, pr_number: str) -> str:
    seen: Set[str] = set()
    out = []
    for r in reqs:
        url = preview_url(site, pr_number, r.suggested)
        if url in seen:
            continue
        seen.add(url)
        out.append(f"- [{r.page_title}: {r.suggested.label}]({url})")
    return "\n".join(out)


# --------------------------------------------------------------------------
# Fetching a PR through the REST API


Fetch = Callable[[str], bytes]


def gh_api(path: str) -> bytes:
    """`gh api <path>`, raw bytes; raises SectionLinksError on failure."""
    try:
        proc = subprocess.run(["gh", "api", path], capture_output=True)
    except OSError as exc:
        raise SectionLinksError(f"could not run gh: {exc}") from exc
    if proc.returncode != 0:
        raise SectionLinksError(f"gh api {path} failed: {proc.stderr.decode(errors='replace').strip()}")
    return proc.stdout


@dataclass
class PrState:
    body: str
    head_sha: str
    changed: Dict[str, Set[int]]
    root: Path
    site: str
    added: Set[str] = field(default_factory=set)
    created_at: str = ""


def fetch_pr(repo: str, pr_number: str, workdir: Path, fetch: Fetch = gh_api) -> PrState:
    """Body, changed lines and the head's source tree of a PR, through REST."""
    pr = json.loads(fetch(f"repos/{repo}/pulls/{pr_number}"))
    head = pr["head"]["sha"]
    changed: Dict[str, Set[int]] = {}
    added: Set[str] = set()
    page = 1
    while True:
        files = json.loads(fetch(f"repos/{repo}/pulls/{pr_number}/files?per_page=100&page={page}"))
        for f in files:
            if f.get("status") == "removed" or not f["filename"].endswith(".qmd"):
                continue
            if f.get("status") == "added":
                added.add(f["filename"])
            patch = f.get("patch")
            if patch:
                changed[f["filename"]] = changed_new_lines(patch)
            elif f.get("changes"):
                # GitHub omits the patch of a very large diff: count the whole file.
                changed[f["filename"]] = {-1}
            # A pure rename (no patch, no changed lines) changes no content.
        if len(files) < 100:
            break
        page += 1
    root = extract_tarball(fetch(f"repos/{repo}/tarball/{head}"), workdir)
    for path, lines in changed.items():
        if lines != {-1}:
            continue
        if not (root / path).is_file():
            # Fail closed: an unread file would otherwise owe no link.
            raise SectionLinksError(f"{path} has no patch and is not in the head tarball")
        count = len(text_lines((root / path).read_text(encoding="utf-8", errors="replace")))
        changed[path] = set(range(1, count + 1))
    return PrState(pr.get("body") or "", head, changed, root, site_url(canonical_repo(pr, repo)), added,
                   pr.get("created_at") or "")


def canonical_repo(pr: dict, repo: str) -> str:
    """The repository's current name, from the PR's base, else `repo` as given.

    A session scoped to a renamed repository's old name still reaches it under
    that name, since GitHub follows the rename, but Pages serves the site and
    its previews under the new one (acc, formerly ccds; ai-config#7217).
    """
    base = pr.get("base") if isinstance(pr, dict) else None
    name = (base or {}).get("repo", {}).get("full_name") if isinstance(base, dict) else None
    return name if isinstance(name, str) and "/" in name else repo


def _symlink_stays_inside(name: str, target: str) -> bool:
    """True for a relative link whose target stays under the archive's top directory."""
    if os.path.isabs(target):
        return False
    resolved = os.path.normpath(os.path.join(os.path.dirname(name), target))
    top = Path(name).parts[0]
    return resolved == top or resolved.startswith(top + "/")


def extract_tarball(data: bytes, workdir: Path) -> Path:
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        members, links = [], []
        for m in tar.getmembers():
            if m.name.startswith("/") or ".." in Path(m.name).parts:
                raise SectionLinksError(f"unsafe path in tarball: {m.name}")
            if m.isfile() or m.isdir():
                members.append(m)
            elif m.issym() and _symlink_stays_inside(m.name, m.linkname):
                # mds includes `mds/_subfiles/...` through `mds -> .`.
                links.append(m)
        # Links go last, so no file or directory is ever written through one.
        members += links
        if not hasattr(tarfile, "data_filter"):
            # The path checks above do not reset modes such as setuid, so an
            # older Python refuses rather than extract the untrusted tarball.
            raise SectionLinksError("this Python lacks tarfile's data filter (3.11.4 or later)")
        tar.extractall(workdir, members=members, filter="data")
    tops = [p for p in workdir.iterdir() if p.is_dir()]
    if len(tops) != 1:
        raise SectionLinksError("tarball did not hold one top-level directory")
    return tops[0]


def check_pr(repo: str, pr_number: str, fetch: Fetch = gh_api) -> Tuple[List[Requirement], List[Requirement], List[str], str, str]:
    """(all requirements, missing ones, notes, site url, exempt reason) for a PR.

    The exempt reason is "" when the PR owes its links (see exempt_reason).

    Any failure to read the PR or its source raises SectionLinksError, so a
    caller can tell "could not check" from "links missing".
    """
    try:
        with tempfile.TemporaryDirectory(prefix="section-links-") as tmp:
            state = fetch_pr(repo, pr_number, Path(tmp), fetch)
            reqs, notes = requirements(state.root, state.changed, state.added)
    except SectionLinksError:
        raise
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError) as exc:
        raise SectionLinksError(f"{type(exc).__name__}: {exc}") from exc
    gaps = missing(reqs, state.body, pr_number, state.site)
    return reqs, gaps, notes, state.site, exempt_reason(state.body, state.created_at)


def exempt_reason(body: str, created_at: str = "") -> str:
    """Why a PR owes no section links, or "" when it owes them.

    A PR opened before RULE_START is grandfathered: the gate reports its gaps
    but does not block it, since it was written before the rule existed.
    """
    if is_exempt(body):
        return "it has a `section-links: exempt` line"
    if created_at and created_at < RULE_START:
        return f"it was opened before the rule took effect ({RULE_START})"
    return ""


def is_notes_repo(repo: str) -> bool:
    return repo.split("/")[-1].lower() in NOTES_REPOS
