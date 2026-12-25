#!/usr/bin/env python3
"""PreToolUse: refuse a post or commit calling a repo public when nobody read its `private` field.

Background (ai-config#5205, #7348): an agent called a private repository public
because its page loaded through a proxy that adds credentials.

Reads the message of a `git commit` or of a commit made through a GitHub MCP
tool, and the body of an issue, pull request, comment or review posted with
`gh` or a GitHub MCP tool. A claim is a sentence
that names a repository as OWNER/REPO, or by its GitHub address, and says it is
public: "O/R is public", "O/R (public)", "O/R, a public repository", or "the
public repository O/R". Code, quoted lines, questions and conditions ("if O/R
is public") pass, and so does "public" about anything else ("public data").
So does a sentence that also says "private", or that has a negation before the
claim, since those are how a wrong claim is corrected.

The claim passes once `scripts/repo-visibility.py OWNER/REPO` has read
`private=false` in the last 24 hours. It leaves a file, because a cloud
thread's transcript holds no tool calls to look through.

`ALLOW_REPO_PUBLIC_CLAIM=1`, in the environment or before the command,
overrides. Fails open on parse trouble or a text it cannot read.

Writer rule: shared/writing/fact-check-prose.md, on availability claims.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "lib"))

OVERRIDE = "ALLOW_REPO_PUBLIC_CLAIM"
PREFIX = re.compile(rf"\s*(?:[A-Za-z_]\w*=[^\s;&|]*\s+)*{OVERRIDE}=1\s")
CONTINUED = re.compile(r"\\\n")

NAME = r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]*[A-Za-z0-9_-]"
WHOLE_NAME = re.compile(NAME)
GITHUB = re.compile(rf"https?://(?:www\.)?github\.com/({NAME})/?(?![\w/#?-])")
LINK = re.compile(r"\[([^\[\]\n]*)\]\(([^()\s]*)\)")
FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,}).*?(?:^[ \t]*\1[`~]*[ \t]*$|\Z)", re.M | re.S)
SPAN = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")
STAR_BULLET = re.compile(r"^([ \t]*)\*(?=[ \t])", re.M)
QUOTED_LINE = re.compile(r"^[ \t]*>.*$", re.M)

REPO_NOUN = r"(?:GitHub )?(?:repo|repository|repositories)\b"
# What may follow "is public" when the repository itself is public: the end of
# the clause, or a word that starts another one. "Is public data" is not listed.
CLAUSE_END = r"(?=\s*(?:$|[.,;:!?)]|--|(?:and|but|so|since|because|as|while|on GitHub|now|already|today)\b))"
CLAIM = re.compile(
    rf"(?<![\w./-])(?P<after>{NAME})(?:'s visibility)?"
    rf"(?:\s*\(public(?=[ ,;)])"
    rf"|,?\s+(?:which |that )?(?:is|was|stays|remains)\s+(?:(?:now|currently|already|still|also|fully)\s+)*"
    rf"(?:public{CLAUSE_END}|a public {REPO_NOUN})"
    rf"|,\s+a public {REPO_NOUN})"
    rf"|\bpublic {REPO_NOUN}[,:]?\s+(?:at |named |called )?(?P<before>{NAME})(?![\w/])", re.I)
CONDITION = re.compile(r"\b(?:if|whether(?: or not)?|once|when|unless|until|before|after|assuming)\s+"
                       r"(?:the\s+)?(?:(?:GitHub\s+)?repo(?:sitory)?\s+)?(?:at\s+)?$"
                       r"|\b(?:create|make|start)\s+an?\s+(?:new\s+)?$", re.I)
CONDITION_WIDTH = 60
# Where create_or_update_file, push_files and merge_pull_request put a commit's message.
MCP_COMMIT_TEXTS = ("message", "commit_message", "commit_title")
NEGATION = re.compile(r"\b(?:not|never|cannot|false|wrong|wrongly|untrue|incorrect|incorrectly)\b|n't\b", re.I)
# A path or "and/or" has the shape of OWNER/REPO.
FILE = re.compile(r"\.(?:py|md|qmd|R|Rmd|yml|yaml|json|sh|csv|html|js|lua|txt)$", re.I)
NOT_OWNERS = re.compile(r"(?:origin|upstream|api|v\d+)/", re.I)
NOT_REPOS = {"and/or", "either/or", "read/write", "public/private", "private/public"}


def link_text(match):
    """A link's text, or the repository its target names when the text names none."""
    text, target = match[1], GITHUB.fullmatch(match[2])
    return text if WHOLE_NAME.fullmatch(text.strip("`*")) or not target else target[1]


def prose(text):
    """The text with code, quoted lines and markup out, and each repository as OWNER/REPO."""
    text = QUOTED_LINE.sub("", FENCE.sub("", text))
    text = LINK.sub(link_text, text)
    text = SPAN.sub(lambda m: m[1] if WHOLE_NAME.fullmatch(m[1]) else "CODE", text)
    # The bullets are read when the text is split, so only the emphasis goes.
    return STAR_BULLET.sub(r"\1-", GITHUB.sub(r"\1", text)).replace("*", "")


def claims(text):
    """[(repository, sentence)] for each sentence that calls a repository public."""
    out = []
    # A paragraph or list item is one line, and a sentence ends at its mark.
    for block in re.split(r"\n[ \t]*\n|\n(?=[ \t]*(?:[-+#|]|\d+\.)\s?)", prose(text)):
        for sentence in re.split(r"(?<=[.!?])\s+", " ".join(block.split())):
            if sentence.endswith("?") or re.search(r"\bprivate\b", sentence, re.I):
                continue
            negation = NEGATION.search(sentence)
            for m in CLAIM.finditer(sentence):
                repo = (m["after"] or m["before"]).removesuffix(".git")
                if negation and negation.start() < m.start():
                    break
                if (not FILE.search(repo) and repo.lower() not in NOT_REPOS
                        and not NOT_OWNERS.match(repo)
                        and not CONDITION.search(sentence[max(0, m.start() - CONDITION_WIDTH):m.start()])):
                    out.append((repo, sentence))
    return out


def commit_messages(command, cwd):
    """The message of each `git commit` in the command that can be read."""
    from git_cmd import COMMIT
    from sibling import load_sibling
    commits = load_sibling(__file__, "flag-positional-figure-in-commit-message.py", required=True)
    posts = load_sibling(__file__, "no-unlinked-style-guide-citation.py", required=True)
    command = CONTINUED.sub(" ", command)
    for heredoc in posts.HEREDOC.finditer(command):
        line = command[command.rfind("\n", 0, heredoc.start()) + 1:heredoc.start()]
        if COMMIT.search("\n" + line):
            yield heredoc[3]
    for segment in commits.split_segments(command):
        if COMMIT.search("\n" + segment):
            yield commits.extract_message(segment, cwd) or ""


def overridden(command):
    """Whether a command in the call starts with the override. A line of a message does not count."""
    from sibling import load_sibling
    if OVERRIDE not in command:
        return False
    commits = load_sibling(__file__, "flag-positional-figure-in-commit-message.py", required=True)
    posts = load_sibling(__file__, "no-unlinked-style-guide-citation.py", required=True)
    outside = posts.HEREDOC.sub("", command)
    return any(PREFIX.match(segment) for segment in commits.split_segments(outside))


def texts(payload):
    """Each text the call would commit or post."""
    from sibling import load_sibling
    from tool_names import is_shell_tool, shell_command
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return
    if is_shell_tool(str(payload.get("tool_name") or "")):
        command = shell_command(tool_input)
        if overridden(command):
            return
        yield from commit_messages(command, str(payload.get("cwd") or os.getcwd()))
    else:
        yield from (tool_input[key] for key in MCP_COMMIT_TEXTS if isinstance(tool_input.get(key), str))
    yield from load_sibling(__file__, "warn-github-math-macro.py", required=True).bodies_of(payload)


def denial(payload):
    from repo_visibility import recent
    for text in texts(payload):
        for repo, sentence in claims(text):
            private = recent(repo)
            if private is False:
                continue
            with open(os.path.join(ROOT, "hooks", "messages", "no-unread-repo-visibility-claim.md"),
                      encoding="utf-8") as fh:
                message = fh.read()
            state = ("The last read, under 24 hours ago, says it is private." if private
                     else "Its `private` field has not been read on this machine in the last 24 hours.")
            return (message.replace("{state}", state).replace("{repo}", repo)
                    .replace("{script}", os.path.join(ROOT, "scripts", "repo-visibility.py"))
                    .replace("{sentence}", sentence[:200]))
    return None


def main() -> int:
    if os.environ.get(OVERRIDE) == "1":
        return 0
    try:
        reason = denial(json.load(sys.stdin))
    except Exception as exc:
        print(f"no-unread-repo-visibility-claim: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    if reason:
        json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                          "permissionDecisionReason": reason}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
