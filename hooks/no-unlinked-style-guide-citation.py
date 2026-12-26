#!/usr/bin/env python3
"""PreToolUse: a forge comment that cites a lab style guide links its section.

ai-config#6579. Ezra, 2026-12-09 (cai): "when you refer to the lab style guide
in review comments, always hyperlink to the specific location in the style
guide."

Denies a review, review comment, reply or issue comment whose body names a lab
style guide (psc, psw, vds, the lab manual, "the lab style", "the lab's coding
style") without a deep link into one, or that links a guide page with no `#`
anchor, such as `github.com/Morrison-Lab/psc/blob/main/chapters/...qmd` or
`morrison-lab.github.io/psc/chapters/coding-style.html`.
A deep link is a rendered page plus its section id,
`https://morrison-lab.github.io/<psc|psw|vds>/<page>.html#<id>` or
`https://ucd-serg.github.io/lab-manual/<page>.html#<id>`,
or a source view pinned to lines (`blob/<ref>/<path>#L<n>`).

A deny, not a reminder, because the failing shape is lexical (ai-config#4741).
Each body is judged on its own: a review's summary and each of its inline
comments, so one linked comment does not vouch for an unlinked sibling.
Text in code spans and fences is ignored, and so is a repository reference
such as `psc#119` or `Morrison-Lab/psc`.

Reads: `gh api` posts to `pulls/<n>/reviews`, `pulls/<n>/comments`,
`pulls/comments/<id>` (and `/replies`), `issues/<n>/comments` and
`issues/comments/<id>`, through `-f`/`-F` body fields, `-F body=@<file>` and
`--input <file>` (a review's `body` and `comments[].body`);
the `--body`/`--body-file` of `gh pr comment|review` and `gh issue comment`;
and the GitHub MCP comment and review tools.
Every heredoc of a posting command is judged as a body too, which covers
`--body "$(cat <<'EOF' ... EOF)"`; a `cd` earlier in the command moves the
directory a relative body file is read from.
A body it cannot read (stdin from a pipe, an editor, a file not yet written)
passes, and so do GraphQL mutations (`gh api graphql`) and posts made through
`curl` or a script: the lexical check cannot see those.
One deep link vouches for the whole body, so a comment citing two rules with
one link passes; the writer rule asks for a link per rule.
A link to psc's `lms/`, `R/` or `tests/` names a linter, not a rule, so it is
neither required nor refused, and a sentence about a psc PR or issue, or one
saying a guide has no rule on the point, cites no section.
A bare `psc`, `psw` or `vds` counts as a citation only in a sentence with a
rule word ("rule", "style", "says", "per", ...), so a terse "psc: use early
return" passes; a lexical check cannot tell that shorthand from a repo name.

Whether a cited violation already has an `lms` linter is the rule's other half
(shared/workflow/cite-style-rules-in-review.md); no text in the comment can
show it, so that half rests on the writer and reviewer instructions.

Writer rule: shared/workflow/cite-style-rules-in-review.md.
Reviewer: .claude/agents/adversarial-reviewer.md#style-guide-cited-without-a-section-link.
`ALLOW_UNLINKED_STYLE_CITATION=1` in front of the `gh` command, or in the
session's environment, overrides (ai-config#7473). Fails open on any parse trouble.
"""
import itertools
import json
import os
import re
import shlex
import sys

OVERRIDE = "ALLOW_UNLINKED_STYLE_CITATION"

MCP_TOOL = re.compile(
    r"^mcp__github__(?:add_issue_comment|update_issue_comment"
    r"|add_reply_to_pull_request_comment|add_comment_to_pending_review"
    r"|pull_request_review_write|create_pull_request_review"
    r"|create_and_submit_pull_request_review|submit_pending_pull_request_review"
    r"|add_pull_request_review_comment_to_pending_review)$")
BASH_TOOLS = {"bash", "run_command", "execute_command", "terminal", "shell"}

API_PATH = re.compile(
    r"(?:^|/)(?:pulls|issues)/(?:\d+/(?:comments|reviews)(?:/\d+(?:/events|/replies)?)?"
    r"|comments/\d+(?:/replies)?)/?$")
BODY_KEY = re.compile(r"^(?:body|comments\[\]\[body\]|comments\[\d*\]\.body)$")
GH_POST = {("pr", "comment"), ("pr", "review"), ("issue", "comment")}

HEREDOC = re.compile(
    r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n(.*?)\n[ \t]*\2\b", re.S)
CODE = re.compile(r"^\s*(`{3,}|~{3,}).*?^\s*\1|`[^`\n]*`", re.S | re.M)

GUIDE_REPOS = r"(?:psc|psw|vds)"
SITE = (r"https?://(?:morrison-lab\.github\.io/" + GUIDE_REPOS + r"|ucd-serg\.github\.io/lab-manual)"
        r"(?:/[^\s)\]>\"'#]*)?")
# Guide content only: a link to lms/, R/ or tests/ names a linter, not a rule.
BLOB = (r"https?://github\.com/(?:morrison-lab/" + GUIDE_REPOS + r"|ucd-serg/lab-manual)"
        r"/(?:blob|tree)/[^/\s)\]>\"'#]+"
        r"/(?!lms\b|R/|tests/|inst/|man/|python/|\.github/)[^\s)\]>\"'#]+")
DEEP = re.compile(r"(?:" + SITE + r"#[\w:.-]+|" + BLOB + r"#L\d+)", re.I)
GUIDE_LINK = re.compile(r"(?:" + SITE + r"|" + BLOB + r")(#[^\s)\]>\"']*)?", re.I)
ANY_URL = re.compile(r"https?://[^\s)\]>\"']+")
MENTION = re.compile(
    r"\blab(?:'s|s')?\s+(?:(?:coding|writing|code)[- ])?(?:style|manual)\b"
    r"|\b(?:our|the\s+lab's)\s+(?:(?:coding|writing)\s+)?style\s+(?:guide|rules?)\b"
    r"|\bPrinciples\s+of\s+Scientific\s+(?:Computing|Writing)\b",
    re.I)
# A bare repository name is a citation only in a sentence about a rule, so
# "I opened a psc PR" passes and "psc asks for named conditions" does not.
ACRONYM = re.compile(r"(?<![\w/.-])(?:psc|psw|vds)(?![\w#/-])", re.I)
RULE_WORD = re.compile(
    r"\b(?:style|rules?|guide|chapter|section|policy|conventions?|standards?|asks?|says"
    r"|requires?|per|according\s+to|follows?|violates?)\b", re.I)
# A sentence about a psc pull request or issue, or one saying a guide has no
# such rule, cites no section, so it passes.
NOT_A_CITATION = re.compile(
    r"\b(?:psc|psw|vds)(?:'s)?\s+(?:PR|pull\s+request|issue)s?\b"
    r"|\bno\s+(?:rule|section|guidance|position)\b|\bsays?\s+nothing\b"
    r"|\b(?:does|do)(?:\s+not|n't)\s+(?:say|cover|state|mention|address)\b", re.I)
SENTENCE = re.compile(r"[^.!?\n]+")

HERE = os.path.dirname(os.path.realpath(__file__))
# The refusal text lives in hooks/messages/ (shared/coding/prose-in-files.md).
DENY_MESSAGE = os.path.join(HERE, "messages", "no-unlinked-style-guide-citation.md")
DENY_FALLBACK = ("[hook: no-unlinked-style-guide-citation] {what}. Link the section that "
                 "states the rule, as <site>/<page>.html#<id>{suggest} (ai-config#6579).")


def deny_text(**fields):
    """The refusal, read from DENY_MESSAGE; DENY_FALLBACK if it is missing."""
    try:
        with open(DENY_MESSAGE, encoding="utf-8") as fh:
            return fh.read().strip().format(**fields)
    except (OSError, KeyError, ValueError, IndexError) as exc:
        print(f"no-unlinked-style-guide-citation: cannot read {DENY_MESSAGE} ({exc}); "
              "using the short refusal", file=sys.stderr)
        return DENY_FALLBACK.format(**fields)


def strings(value, key=None):
    """Each comment body in an MCP or --input payload: `body`, `comments[].body`."""
    if isinstance(value, str):
        if key in {"body", "comment"}:
            yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from strings(v, k)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v, key)


def read_file(path, cwd, heredocs):
    if path == "-":
        return heredocs[0] if len(heredocs) == 1 else None
    full = path if os.path.isabs(path) else os.path.join(cwd, path)
    try:
        with open(full, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def is_post_path(word, more_paths):
    """Whether a `gh api` word is an endpoint whose body the caller reads."""
    path = word.split("?")[0]
    return not word.startswith("-") and any(
        pattern.search(path) for pattern in (API_PATH, more_paths) if pattern)


def api_bodies(argv, cwd, heredocs, more_paths=None):
    """Bodies a `gh api` call to a comment or review endpoint would post."""
    if not any(is_post_path(a, more_paths) for a in argv[2:]):
        return []
    bodies = []
    for flag, value in zip(argv, argv[1:]):
        if flag in {"-f", "--raw-field", "-F", "--field"} and "=" in value:
            key, text = value.split("=", 1)
            if not BODY_KEY.match(key):
                continue
            if flag in {"-F", "--field"} and text.startswith("@"):
                text = read_file(text[1:], cwd, heredocs)
            if text is not None:
                bodies.append(text)
        elif flag == "--input":
            raw = read_file(value, cwd, heredocs)
            try:
                bodies += list(strings(json.loads(raw))) if raw else []
            except ValueError:
                continue
    return bodies


def cli_bodies(argv, cwd, heredocs):
    """The --body or --body-file of gh pr comment|review and gh issue comment."""
    bodies = []
    for flag, value in zip(argv, argv[1:]):
        if flag in {"--body", "-b"}:
            bodies.append(value)
        elif flag in {"--body-file", "-F"}:
            text = read_file(value, cwd, heredocs)
            if text is not None:
                bodies.append(text)
    for token in argv:
        if token.startswith("--body="):
            bodies.append(token.split("=", 1)[1])
        elif token.startswith("-b") and len(token) > 2 and not token.startswith("--"):
            bodies.append(token[2:])
    return bodies


def gh_words(words):
    """`gh` argv with env assignments and leading -R/--repo flags removed."""
    while words and (re.match(r"^[A-Za-z_]\w*=", words[0]) or words[0] in PREFIX_WORDS):
        words = words[1:]
    if words and os.path.basename(words[0]) == "gh":
        words = ["gh"] + words[1:]
    if words[:1] != ["gh"]:
        return words
    rest = words[1:]
    out = ["gh"]
    i = 0
    while i < len(rest):
        if rest[i] in {"-R", "--repo"}:
            i += 2
            continue
        if rest[i].startswith("--repo="):
            i += 1
            continue
        out.append(rest[i])
        i += 1
    return out


def feeds_gh(command, at):
    """True when the simple command that opens the heredoc at `at` is `gh`.

    The command starts after the last `;`, `&`, `|` or unescaped newline
    before `at`, so a backslash-continued `gh pr comment 5 \\` keeps its
    heredoc, and `echo gh; git commit -F - <<EOF` does not get one.
    """
    head = HEREDOC.sub(" ", re.sub(r"\\\r?\n", " ", command[:at]))
    words = segment_words(head[last_separator(head):])
    while words and (re.match(r"^[A-Za-z_]\w*=", words[0]) or words[0] in PREFIX_WORDS
                     or words[0].startswith("<")):
        words = words[1:]
    return bool(words) and os.path.basename(words[0]) == "gh"


PREFIX_WORDS = {"command", "time", "exec", "then", "do", "else", "{", "!", "sudo", "nohup"}


def last_separator(text):
    """Index just after the last `;`, `&`, `|`, newline or subshell `(`
    outside quotes and outside a `$(...)`, so a quoted "a; b" is no break."""
    quote, depth, start, i = None, 0, 0, 0
    while i < len(text):
        ch = text[i]
        if quote == "'":
            quote = None if ch == "'" else quote
        elif ch == "\\":
            i += 1
        elif quote == '"' and ch == '"':
            quote = None
        elif ch == "$" and text[i + 1:i + 2] == "(":
            depth += 1
            i += 1
        elif ch == ")" and depth:
            depth -= 1
        elif quote is None and ch in "'\"":
            quote = ch
        elif quote is None and depth == 0 and ch in ";&|\n(":
            start = i + 1
        i += 1
    return start


def segment_words(segment):
    """The shell words of one simple command's start, tolerating an open quote."""
    for tail in ("", '"', "'"):
        try:
            return shlex.split(segment + tail)
        except ValueError:
            continue
    return segment.split()


def leading_assignments(argv):
    """The `NAME=value` words before a simple command's program."""
    return list(itertools.takewhile(re.compile(r"[A-Za-z_]\w*=").match, argv))


def bash_bodies(command, cwd, more_verbs=frozenset(), more_paths=None, override=None):
    """Each comment body a Bash command would post.

    A caller that also reads issue or pull request bodies names their `gh`
    verbs in `more_verbs` and their API paths in the pattern `more_paths`.
    A command that starts with the assignment `<override>=1` is left out.

    A body built from a command substitution over a heredoc
    (`--body "$(cat <<'EOF' ... EOF)"`) cannot be read from the argv, so
    every heredoc of a posting command is judged as a body too.
    """
    # Only a heredoc that opens on a gh command's line feeds a post; one fed
    # to `git commit -F -` or `cat > file` earlier in the chain is not a body.
    heredocs = [m.group(3) for m in HEREDOC.finditer(command)
                if feeds_gh(command, m.start())]
    stripped = HEREDOC.sub(" ", command).replace("\\\n", " ")
    lexer = shlex.shlex(stripped, posix=True, punctuation_chars=";&|\n()")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    tokens = list(lexer)
    bodies, argv, posts = [], [], False
    for token in tokens + [";"]:
        if token and set(token) <= set(";&|\n()"):
            if override and f"{override}=1" in leading_assignments(argv):
                argv = []
                continue
            words = gh_words([w.lstrip("$") for w in argv])
            if words[:1] == ["cd"] and len(words) > 1:
                cwd = os.path.join(cwd, os.path.expanduser(words[1]))
            elif words[:2] == ["gh", "api"]:
                found = api_bodies(words, cwd, heredocs, more_paths)
                posts = posts or any(is_post_path(w, more_paths) for w in words[2:])
                bodies += found
            elif words[:1] == ["gh"] and tuple(words[1:3]) in GH_POST | more_verbs:
                bodies += cli_bodies(words, cwd, heredocs)
                posts = True
            argv = []
        else:
            argv.append(token)
    if posts:
        bodies += [h for h in heredocs if h not in bodies]
    return bodies


def problem(body):
    """Why one comment body fails the rule, or None."""
    prose = CODE.sub(" ", body)
    for m in GUIDE_LINK.finditer(prose):
        anchor = m.group(1) or ""
        if not DEEP.match(m.group(0)) and not re.match(r"#L\d", anchor):
            link = m.group(0).rstrip(".,;:!?")
            return f"{link} links a style guide page or file, not the section that states the rule", link
    if DEEP.search(prose):
        return None
    without_urls = ANY_URL.sub(" ", prose)
    mention = MENTION.search(without_urls)
    if not mention:
        sentences = (s.group(0) for s in SENTENCE.finditer(without_urls))
        mention = next((ACRONYM.search(s) for s in sentences
                        if ACRONYM.search(s) and RULE_WORD.search(s)
                        and not NOT_A_CITATION.search(s)), None)
    if mention:
        return f"The comment cites \"{mention.group(0)}\" with no link to the section it means", None
    return None


def suggestion(link):
    """A rendered URL for a blob link, from no-notes-blob-link's mapper when it loads."""
    if not link:
        return ""
    m = re.search(r"github\.com/morrison-lab/(\w+)/blob/[^/]+/(\S+?\.qmd)", link, re.I)
    if not m:
        return ""
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
            os.path.realpath(__file__))), "scripts", "lib"))
        from sibling import load_sibling
        blob = load_sibling(__file__, "no-notes-blob-link.py", "_nusgc_blob")
        url = rendered_section(blob, m.group(1), m.group(2)) if blob else ""
    except Exception:
        return ""
    return f", such as {url} if that is the section you mean" if url else ""


def rendered_section(blob, repo, rel):
    """The page that includes `rel` (or `rel` itself) plus the file's first id.

    psc's coding-style subfiles carry no leading underscore, so the sibling's
    `rendered_url`, which follows includes only for `_` files, maps them to a
    page that does not exist; this follows the include for any file.
    """
    for root in blob.candidate_roots(repo):
        target = os.path.join(root, rel)
        if not os.path.isfile(target):
            continue
        anchor = blob.first_id(target)
        page = blob.including_file(root, target) or target
        if not anchor:
            return ""
        page_rel = os.path.relpath(page, root).replace(os.sep, "/")  # a URL path
        return (f"https://morrison-lab.github.io/{repo.lower()}/"
                + re.sub(r"\.qmd$", ".html", page_rel) + f"#{anchor}")
    return ""


def denial(payload):
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    tool = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    cwd = str(payload.get("cwd") or os.getcwd())
    if tool.lower() in BASH_TOOLS:
        bodies = bash_bodies(str(tool_input.get("command") or ""), cwd, override=OVERRIDE)
    elif MCP_TOOL.search(tool):
        bodies = list(strings(tool_input))
    else:
        return None
    for body in bodies:
        found = problem(body)
        if found:
            what, link = found
            return deny_text(what=what, suggest=suggestion(link))
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        reason = denial(payload)
    except Exception:
        return 0
    if reason:
        json.dump({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
