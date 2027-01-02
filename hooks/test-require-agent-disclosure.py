#!/usr/bin/env python3
"""Tests for require-agent-disclosure.py.

The cases that matter are the near-misses, per
`shared/workflow/algorithmatize-checks.md`: a matcher that fires on every
`gh pr comment` is useless, and one that fires on none of them is invisible.
"""
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts" / "lib"))
from shell_fixtures import sh_path  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "guard", pathlib.Path(__file__).with_name("require-agent-disclosure.py"))
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)

MARKER = "_Posted by Claude Code (AI agent) --- not written by a human._"

# Fixture commands carry this placeholder wherever they need a path that does
# NOT exist. run() substitutes a path inside a fresh temporary directory, so
# "unreadable" holds by construction rather than by assuming some ambient file
# is absent. These fixtures used to name `@@NOFILE@@`, and a real one left by an
# earlier session silently flipped two of them once a resolvable path started
# being read (ai-config#3786).
NOFILE_TOKEN = "@@NOFILE@@"
_nofile = NOFILE_TOKEN


def sub(command):
    """Resolve the nonexistent-path placeholder in a fixture command."""
    return command.replace(NOFILE_TOKEN, _nofile)


def GQL(body):
    """The corpus's verbatim addDiscussionComment command, with `body` in it."""
    return ("gh api graphql -f discussionId='<id>' -f body='" + body
            + "' -f query='\n"
            "  mutation($discussionId: ID!, $body: String!) {\n"
            "    addDiscussionComment(input: {discussionId: $discussionId, "
            "body: $body}) {\n      comment { id url }\n    }\n  }'")

# (label, command, expect_warning)
CASES = [
    # --- a heredoc never hides a post beside it (#7277 review) ---------------
    ("a hyphenated heredoc delimiter does not hide the body it closes",
     """gh pr comment 1 --body "$(cat <<'PR-BODY'\nhi\nPR-BODY\n)\"""", "missing"),
    ("a hyphenated delimiter, body piped to --body-file -",
     "gh pr comment 1 --body-file - <<'END-OF-BODY'\nhi\nEND-OF-BODY", "missing"),
    ("a disclosed body under a hyphenated delimiter is silent",
     f"gh pr comment 1 --body-file - <<'END-OF-BODY'\nhi\n\n{MARKER}\nEND-OF-BODY",
     False),
    ("a dotted delimiter on an earlier heredoc does not hide a later post",
     "cat > /tmp/b <<'EOF.1'\ndoc\nEOF.1\ngh pr comment 1 --body hi", "missing"),
    ("a quoted opener does not hide a post above a real heredoc",
     'grep "<<EOF" f\ngh pr comment 1 --body hi\ncat > g <<EOF\nx\nEOF', "missing"),
    ("a shift does not hide a post above a line that reads like its end",
     "x=$((1<<EOF))\ngh pr comment 1 --body hi\nEOF", "missing"),
    ("a path before gh", "/usr/bin/gh pr comment 1 --body hi", "missing"),
    ("timeout before gh", "timeout 60 gh pr comment 1 --body hi", "missing"),
    ("sudo with a user before gh", "sudo -u me gh pr comment 1 --body hi", "missing"),
    ("env -i before glab", "env -i glab mr note 1 -m hi", "missing"),
    ("two heredocs on one line do not hide the post after them",
     "cat <<A > f && cat <<B > g\nit's\nA\nit's\nB\ngh pr comment 1 --body hi",
     "missing"),
    ("a quoted << opens no heredoc",
     'grep "<<EOF" f\ngh pr comment 1 -b hi\necho EOF', "missing"),
    ("a left shift opens no heredoc",
     'python3 -c "print(1<<n)"\ngh pr comment 1 -b hi\necho n', "missing"),
    ("a post in a command this check cannot split still warns",
     "echo 'open\ngh pr comment 1 -b hi", None),
    ("an unsplittable command with a post after an assignment still warns",
     "cat <<'E O' >f\nit's\nE O\nGH_TOKEN=x gh pr comment 1 -b hi", None),
    ("an unsplittable command with a post after a keyword still warns",
     "echo 'open\nif true; then gh issue close 1 -c hi; fi", None),
    ("substitutions nested past the recursion limit still warn",
     "echo " + '"$(' * 1500 + " x " + ')"' * 1500 + "; gh pr comment 1 -b hi",
     None),
    ("substitutions nested past the parsing limit still warn",
     "echo " + "$(echo " * 6 + "$(gh pr comment 1 -b hi)" + ")" * 6, None),
    ("an escaped blank before a hash starts no comment",
     "echo see\\ #12; gh pr comment 1 -b hi", "missing"),
    ("an escaped separator before a hash starts no comment",
     "echo x\\;#; gh pr comment 1 -b hi", "missing"),
    ("a hash in an expansion starts no comment",
     "x=${line%% #*}; gh pr comment 1 -b hi", "missing"),
    ("a hash after a nested expansion starts no comment",
     "x=${a%% ${b} #*}; gh pr comment 1 -b hi", "missing"),
    ("an apostrophe in a comment after an expansion opens no quote",
     "x=${line%% #*} # it's\ngh pr comment 1 -b hi", "missing"),
    ("a comment after an expansion is still a comment",
     "x=${line%% #*} # gh pr comment 1 -b hi", False),
    ("a brace after a process id opens no expansion",
     "echo $${y # } it's\ngh pr comment 1 -b hi", "missing"),
    ("a real comment is still not a command",
     "ls # it's: gh pr comment 1 -b hi", False),
    ("a post in a function defined with the keyword",
     "function f { gh pr comment 1 -b hi; }; f", "missing"),
    ("a shift is no heredoc when a later line only starts with its operand",
     "echo $((1<<n))\ngh pr comment 1 -b hi\nn=1", "missing"),
    ("an unsplittable command that posts nothing is silent",
     "echo 'open\ngh pr view 1", False),
    # --- must warn -----------------------------------------------------------
    ("bare pr comment",
     'gh pr comment 12 --body "Working on this."', True),
    ("bare issue comment",
     'gh issue comment 12 --body "Working on this."', True),
    ("glab mr note",
     'glab mr note create 12 --message "Working on this."', True),
    ("glab issue note",
     'glab issue note 12 --message "Working on this."', True),
    ("gh pr review",
     'gh pr review 12 --comment --body "Looks fine."', True),
    ("prose self-id is not the marker",
     'gh pr comment 12 --body "Claude Code CLI (local session) is working on this."',
     True),

    # --- must NOT warn -------------------------------------------------------
    ("marker present",
     f'gh pr comment 12 --body "Working on this.\n\n{MARKER}"', False),
    # The NAME substitutes; the rest of the line stays verbatim, per AGENTS.md.
    # This fixture used to carry an invented tail ("-- not a human._"), which
    # encoded a laxness the rule forbids -- and which the prefix-only MARKER_RE
    # happened to accept. Tightening the matcher against marker forgery is what
    # exposed it.
    ("marker with another agent name",
     'gh pr comment 12 --body "Done.\n\n_Posted by Codex (AI agent) --- not '
     'written by a human._"', False),
    ("an invented marker tail does not disclose",
     'gh pr comment 12 --body "Done.\n\n_Posted by Codex (AI agent) -- not a '
     'human._"', "missing"),
    ("dependabot rebase is exempt",
     'gh pr comment 12 --repo o/r --body "@dependabot rebase"', False),
    ("dependabot squash is exempt",
     'gh pr comment 12 --repo o/r --body "@dependabot squash and merge"', False),
    ("renovate is exempt",
     'gh pr comment 12 --body "@renovate rebase"', False),

    # --- not a comment-posting command at all --------------------------------
    ("reading comments is not posting",
     'gh pr view 12 --json comments', False),
    ("issue create is not a comment",
     'gh issue create --title x --body "y"', False),
    ("git commit is not a comment",
     'git commit -m "Working on this."', False),
    # --- the near-misses this corpus generates constantly ---------------------
    ("prose merely discussing the rule",
     'echo "always end a gh pr comment with the marker"', False),
    ("a doc-writing heredoc quoting the command",
     'cat > doc.md <<\'EOF\'\ngh pr comment <N> --body "Working on this."\nEOF',
     False),
    ("grep for the command is not the command",
     'grep -rn "gh pr comment" skills/', False),
    ("a chained real command still warns",
     'git push && gh pr comment 12 --body "Pushed."', True),
    ("a variable elsewhere does not hide a visible marker",
     f'gh pr comment "$N" --repo "$REPO" --body "Done.\n\n{MARKER}"', False),

    # --- forms the first version missed entirely (review findings 2, 12) ------
    ("gh api issues comments",
     'gh api repos/o/r/issues/12/comments -f body="Working on this."', True),
    ("gh api review-thread reply",
     'gh api repos/o/r/pulls/12/comments/9/replies -f body="Addressed."', True),
    ("gh api reply WITH marker",
     f'gh api repos/o/r/pulls/12/comments/9/replies -f body="Addressed.\n\n{MARKER}"',
     False),
    ("glab mr comment alias",
     'glab mr comment 12 --message "Working on this."', True),
    ("glab issue comment alias",
     'glab issue comment 12 --message "Working on this."', True),
    ("command after then",
     'if true; then gh pr comment 12 --body "bare"; fi', True),
    ("negated command",
     '! gh pr comment 12 --body "bare"', True),
    ("command inside a do-loop",
     'for n in 1 2; do gh pr comment $n --body "bare"; done', True),

    # --- one marker must not vouch for a sibling (review finding 4) -----------
    ("a disclosed comment does not vouch for an undisclosed sibling",
     f'gh pr comment 1 --body "a\n\n{MARKER}" && gh pr comment 2 --body "b"',
     True),
    ("both disclosed is silent",
     f'gh pr comment 1 --body "a\n\n{MARKER}" && gh pr comment 2 --body "b\n\n{MARKER}"',
     False),
    ("a grep for the marker does not vouch for a bare comment",
     'grep -rn "Posted by Claude Code (AI agent)" . ; gh pr comment 2 --body "bare"',
     True),

    # --- heredocs: body when piped, prose when written (review finding 3) -----
    ("heredoc IS the body, and discloses",
     'gh pr comment 12 --body-file - <<\'EOF\'\nDone.\n\n' + MARKER
     + '\nEOF', False),
    # `--body-file -` is genuinely unreadable-by-flag, and the heredoc makes the
    # body visible anyway -- so this must report MISSING, not "cannot read".
    ("heredoc IS the body, and does not disclose",
     'gh pr comment 12 --body-file - <<\'EOF\'\nDone, undisclosed.\nEOF', "missing"),
    ("a doc heredoc does not silence a real sibling command",
     'cat > d.md <<\'EOF\'\ngh pr comment <N> --body "x"\nEOF\ngh pr comment 2 --body "bare"',
     True),
    # The fixture above proves only that the sibling is SEEN. This one proves
    # the heredoc cannot vouch for it: the doc being written quotes the marker
    # verbatim, which is the normal shape when editing this very corpus.
    ("a heredoc quoting the marker does not vouch for a bare sibling",
     'cat > frag.md <<\'EOF\'\nEnd every body with:\n\n' + MARKER
     + '\nEOF\ngh pr comment 2 --body "bare claim"', True),

    # --- the exemption is whole-body, not first-token (review finding 8) ------
    ("a bot handle followed by prose for humans is NOT exempt",
     'gh pr comment 12 --body "@dependabot rebase please, and a note for the '
     'humans reading this thread: I will also rerun CI"', True),
    ("the review re-request is exempt",
     'gh pr comment 12 --body "@' + 'claude review"', False),

    # --- a READ is not a post; round-2 review finding 3 ----------------------
    ("gh api GET of comments is a read, not a post",
     'gh api repos/o/r/issues/12/comments --paginate | jq -s \'.\'', False),
    ("gh pr review --approve posts no prose",
     'gh pr review 12 --approve', False),
    ("gh pr review WITH a body is a post",
     'gh pr review 12 --request-changes --body-file @@NOFILE@@', None),

    # --- forge-API comment routes; round-2 review finding 8 ------------------
    ("glab api discussion note",
     'glab api -X POST "projects/:id/merge_requests/5/discussions/9/notes" '
     '-f body="Addressed."', True),
    ("gh api graphql addDiscussionComment",
     "gh api graphql -f body='Moved.' -f query='mutation { "
     "addDiscussionComment(input:{}) { comment { url } } }'", True),
    ("gh api graphql addDiscussionComment WITH marker",
     "gh api graphql -f body='Moved.\n\n" + MARKER + "' -f query='mutation { "
     "addDiscussionComment(input:{}) { comment { url } } }'", False),

    # --- the exemption must survive a trailing token; round-2 finding 5 ------
    ("chores site verbatim, with its trailing comment",
     'gh pr comment "$N" --repo "$REPO" --body "@dependabot rebase"   '
     '# COMMENT_PR', False),
    ("bot body followed by another flag",
     'gh pr comment 12 --body "@dependabot rebase" --repo o/r', False),

    # --- VERBATIM corpus command lines; round-3 review findings 2 and 7 ------
    #
    # The earlier fixtures for these were single-line inventions, and both
    # passed while the detector matched nothing the corpus actually writes --
    # `fixtures-are-not-evidence` exactly. These are copied from the skills.
    ("ard's GitHub review-thread reply, with its line continuation",
     'gh api "repos/{owner}/{repo}/pulls/<N>/comments" \\\n'
     '  -F in_reply_to="<comment_id>" -F body="@/tmp/reply-<comment_id>.md"',
     None),
    ("ard's GitLab discussion note, with its line continuation",
     'glab api -X POST "projects/:id/merge_requests/<N>/discussions/<d>/notes" \\\n'
     '  -F body="@/tmp/reply-<d>.md"', None),
    ("discussions' multi-line addDiscussionComment, no marker",
     "gh api graphql -f discussionId='<id>' -f body='<reply text>' -f query='\n"
     "  mutation($discussionId: ID!, $body: String!) {\n"
     "    addDiscussionComment(input: {discussionId: $discussionId, body: $body}) {\n"
     "      comment { id url }\n    }\n  }'", "missing"),
    ("discussions' multi-line addDiscussionComment, WITH marker",
     "gh api graphql -f discussionId='<id>' -f body='<reply text>\n\n" + MARKER
     + "' -f query='\n  mutation($discussionId: ID!, $body: String!) {\n"
     "    addDiscussionComment(input: {discussionId: $discussionId, body: $body}) {\n"
     "      comment { id url }\n    }\n  }'", False),

    # --- precision on ordinary corpus reads; round-3 findings 3, 4, 11 -------
    ("the review-verdict read CLAUDE.md prescribes",
     "gh api repos/o/r/issues/12/comments --paginate | jq -s '.'", False),
    ("an incidental robot emoji is a missing marker, not a wrong one",
     'gh pr comment 5 --body "\U0001f916 CI regenerated the snapshots."',
     "missing"),
    ("-b with an expanded variable is unreadable, like --body",
     'gh pr comment 5 -b "$BODY"', None),
    # A MID-STRING `$VAR` is the case the whole-value fixture above cannot see:
    # HAS_INLINE_BODY_RE rejects only a value BEGINNING with `$`, so a round-6
    # edit deleted the short-flag clause as "dead" and this shape started
    # reporting a missing marker over a body the check never read.
    ("-b with a mid-string expansion is still unreadable",
     'gh pr comment 5 -b "Addressed in $SHA."', None),
    ("-f body= with a mid-string expansion is unreadable",
     'gh pr comment 5 -f body="Addressed in $SHA."', None),
    ("-F \"body=...\" with a mid-string expansion is unreadable",
     'gh pr comment 5 -F "body=Addressed in $SHA."', None),
    ("--body with a mid-string expansion is unreadable",
     'gh pr comment 5 --body "Addressed in $SHA."', None),
    # A single-quoted `$` does not expand in bash, so this body IS readable --
    # and it is reported unreadable anyway, deliberately. The `--body`/`--message`
    # clause has always behaved this way, so the short forms match it rather than
    # diverging, and the error is toward the weaker note rather than toward an
    # assertion about text never read. Pinned so the choice is visible as one.
    ("a single-quoted $ is reported unreadable, matching --body's behaviour",
     "gh pr comment 5 -b 'costs $9'", None),
    ("--raw-field body= is inline and readable",
     'gh api repos/o/r/issues/12/comments --raw-field body="hi"', "missing"),
    ("-F body=@file is a file reference, so unreadable",
     'gh api repos/o/r/issues/12/comments -F body="@@@NOFILE@@"', None),

    # --- round-4: the body sits INSIDE what used to be the gap ---------------
    #
    # The round-3 GraphQL fixture used the 12-character placeholder
    # `<reply text>`, which has no `;`, no `&`, and fits any length bound -- so
    # it passed on the one input that concealed the bug. These vary exactly the
    # properties the old gap regex was sensitive to.
    ("GraphQL body containing a semicolon",
     GQL("Addressed; pushed."), "missing"),
    ("GraphQL body containing an ampersand",
     GQL("Fixed A & B."), "missing"),
    ("GraphQL body longer than the old 400-char bound",
     GQL("x" * 320), "missing"),
    ("GraphQL long body WITH marker",
     GQL("x" * 320 + "\n\n" + MARKER), False),

    # --- round-4: a typed -F field is not a body-file ------------------------
    ("a typed -F field does not hide a visible body",
     'gh api repos/o/r/pulls/1/comments -F in_reply_to=5 '
     '-F body="Addressed, undisclosed."', "missing"),

    # --- round-4: argument order must not decide it --------------------------
    ("gh api with the body flag before the path",
     'gh api -X POST -f body="Working on this." repos/o/r/issues/12/comments',
     "missing"),

    # --- round-5: properties a mutation could delete with the suite green ----
    #
    # Each of these was implemented and unpinned: removing the behaviour passed
    # 77/77. A property no test discriminates is one a later edit deletes for
    # free, which is the whole reason to pin it rather than to trust the code.
    ("an env-var prefix does not hide a command position",
     'GH_TOKEN=x gh pr comment 12 --body "bare"', True),
    ("ANSI-C $'...' keeps its escaped quote, so the body stays whole",
     "gh pr comment 12 --body $'Done, don\\'t worry.\n\n" + MARKER + "'",
     False),
    ("a bare /notes path is a comment target",
     'glab api -X POST "projects/:id/merge_requests/5/notes" -f body="bare"',
     True),
    # GitLab's create-a-new-thread route: `/discussions` with no `/notes` and
    # no `/comments`, so it is the only fixture that isolates that alternative.
    # The first attempt used `repos/o/r/discussions/5/comments`, which still
    # matched via `/comments` and masked the very thing it was pinning.
    ("a bare /discussions path is a comment target",
     'glab api -X POST "projects/:id/merge_requests/5/discussions" '
     '-f body="bare"', True),

    # --- round-5: `gh pr review`'s body flag may sit on a continuation line ---
    ("review with the body flag on a continuation line",
     'gh pr review 12 --request-changes \\\n  --body "Findings: one thing."',
     "missing"),
    ("review with body-file on a continuation line",
     'gh pr review 12 --comment \\\n  --body-file @@NOFILE@@', None),

    # --- round-5: naming a mutation is not posting ---------------------------
    # SUPERSEDED by the #2185 cross-vendor round. This asserted silence for
    # `--input payload.json` on the strength of the mutation name appearing in
    # a trailing SHELL COMMENT -- reading that comment as evidence the command
    # posts nothing. It is not evidence: `--input` supplies the whole payload
    # from a file, so the command may post a comment and the check cannot see
    # it. "Cannot read the body" is the honest verdict, and it asserts nothing.
    # The corpus writes no such command, so the cost is nil.
    ("gh api graphql --input hides its mutation inside the file",
     'gh api graphql --input payload.json  # addDiscussionComment payload',
     None),
    # The genuine mention-only case: nothing supplies a payload at all.
    ("naming the mutation with no payload flag posts nothing",
     'echo "see addDiscussionComment in the docs"', False),

    # --- round-5: the `--body=` equals form is inline, not unreadable --------
    ("--body= equals form is a visible body",
     'gh pr comment 12 --body="Working on this."', "missing"),
    ("--message= equals form is a visible body",
     'glab mr note 12 --message="bare"', "missing"),
    ("--body= equals form WITH marker",
     'gh pr comment 12 --body="Done.\n\n' + MARKER + '"', False),
    ("--body= with an expanded variable is still unreadable",
     'gh pr comment 12 --body="$BODY"', None),

    # --- round-6: the QUOTED whole-argument field form ----------------------
    #
    # `tool-mappings`'s own canonical reply command writes `-F "body=@<file>"`,
    # quote first, and the field pattern required `body=` to follow whitespace
    # directly -- so the registry line this change annotates was invisible.
    ("gh api with a quoted body= argument",
     'gh api repos/o/r/issues/1/comments -f "body=Working on this."', "missing"),
    ("gh api with a quoted body= argument, WITH marker",
     'gh api repos/o/r/issues/1/comments -f "body=Done.\n\n' + MARKER + '"',
     False),
    ("the registry's own quoted body=@file reply command",
     'gh api -X POST "repos/o/r/pulls/1/comments/9/replies" -F "body=@@@NOFILE@@"',
     None),
    ("a quoted typed field does not look like a body-file",
     'gh api repos/o/r/pulls/1/comments -F "in_reply_to=5" -f body="Addressed."',
     "missing"),
    ("an unquoted -F file is still a body-file",
     'gh pr comment 12 -F "@@NOFILE@@"', None),

    # --- round-6: executing a GraphQL mutation vs naming one -----------------
    ("a GraphQL mutation whose body is not in a body= field",
     "gh api graphql --input p.json -f query='mutation { addDiscussionComment(x) }'",
     None),
    ("a bare gh api graphql with no payload flag posts nothing",
     'gh api graphql -f query="query { viewer { login } }"', False),

    # --- round-6: properties that survived mutation with the suite green -----
    ("command substitution is a command position",
     'URL=$(gh pr comment 12 --body "bare")', True),
    ("a brace group is a command position",
     '{ gh pr comment 12 --body "bare"; }', True),
    ("the marker needs its attribution prefix, not just the parenthetical",
     'gh pr comment 12 --body "Our (AI agent) policy is documented."', "missing"),
    ("a heredoc piped into --body-file - keeps its opener tail",
     "cat <<'EOF' | gh pr comment 12 --body-file -\nDone, undisclosed.\nEOF",
     "missing"),
    # GitHub's reply route always contains `/comments`, so this is caught by
    # that alternative -- there is no separate `/replies` one to pin.
    ("the review-thread reply route is a comment target",
     'gh api "repos/o/r/pulls/1/comments/9/replies" -f body="bare"', True),

    # --- cross-vendor round: the marker must END THE BODY --------------------
    #
    # Eleven same-vendor rounds accepted a marker found ANYWHERE in the command.
    # A cross-vendor reviewer supplied all four of these on its first pass.
    ("a marker in a trailing shell comment is not in the body",
     'gh pr comment 1 --body "bare"  # ' + MARKER, "missing"),
    ("a marker followed by more human prose does not disclose",
     'gh pr comment 1 --body "Done.\n\n' + MARKER
     + '\n\nAlso, a human note."', "missing"),
    ("a partial marker does not disclose",
     'gh pr comment 1 --body "Done.\n\n_Posted by Claude Code_"', "missing"),

    # --- cross-vendor round: posting surfaces that are not named "comment" ----
    ("gh issue reopen --comment posts a comment",
     'gh issue reopen 5 -R o/r --comment "Reviving: still matters."', "missing"),
    ("gh issue close --comment posts a comment",
     'gh issue close 5 -R o/r --comment "Superseded."', "missing"),
    ("gh pr close --comment posts a comment",
     'gh pr close 5 -R o/r --comment "Superseded."', "missing"),
    ("gh issue reopen --comment WITH marker",
     'gh issue reopen 5 -R o/r --comment "Reviving.\n\n' + MARKER + '"', False),

    # --- cross-vendor round: --input and --form ------------------------------
    ("gh api --input supplies an unreadable body",
     'gh api repos/o/r/issues/1/comments --input payload.json', None),
    ("glab api --form body= is a post",
     'glab api projects/:id/merge_requests/1/notes --form body="bare"',
     "missing"),

    # --- cross-vendor round: the bot exemption is a command vocabulary -------
    ("prose after a real bot verb is not exempt",
     'gh pr comment 1 --body "@dependabot rebase please humans"', "missing"),
    ("an explicit GET is not a post",
     'gh api repos/o/r/issues/1/comments -X GET -f per_page=100', False),

    # --- push-gate round: the extractor must not warn on a COMPLIANT comment --
    #
    # A body that merely MENTIONS a field flag had that inner text taken as the
    # body, so a compliant comment about this very feature warned. A false
    # positive on a compliant comment is the worst outcome for a warn-only
    # guard.
    ("a compliant body that quotes -f body= is not a false positive",
     'gh pr comment 2130 --body "Addressed: inline_body now handles -f body= '
     'and --form body=.\n\n' + MARKER + '"', False),
    ("a compliant body that quotes -F body=@file",
     'gh pr comment 2130 --body "Rebutted: the canonical reply is -F '
     'body=@file, so the quote comes first.\n\n' + MARKER + '"', False),

    # --- push-gate round: the exemption across every accepted spelling -------
    ("bot command via --body=", 'gh pr comment 5 --body="@dependabot rebase"',
     False),
    ("bot command via -b", 'gh pr comment 5 -b "@dependabot rebase"', False),
    ("bot command via --comment",
     'gh issue close 5 -R o/r --comment "@dependabot close"', False),

    # --- push-gate round: a heredoc keeps its terminator line ----------------
    ("heredoc with a blank line before its terminator still discloses",
     "gh pr comment 5 --body-file - <<'EOF'\nHi.\n\n" + MARKER + "\n\nEOF",
     False),
    ("heredoc where prose follows the marker does not disclose",
     "gh pr comment 5 --body-file - <<'EOF'\nHi.\n\n" + MARKER
     + "\n\nAnd more human prose.\nEOF", "missing"),

    # --- push-gate round: gh pr merge has no --comment -----------------------
    ("gh pr merge --body is a merge-commit body, not a comment",
     'gh pr merge 5 -R o/r --body "merge commit body"', False),

    # --- #2185 review: the close/reopen gate must be QUOTE-AWARE -------------
    #
    # The first version used a lookahead over a raw `[^\n;&|]` tail, so a `;`
    # inside an EARLIER flag's quoted value ended the tail before `--comment`
    # and the command went undetected. `gh issue close` really does take a
    # free-text `--duplicate-of`, so this is a shape the corpus can produce.
    # The guard now reads each command's words, so a quoted `;` is only text.
    ("a semicolon in an earlier flag does not hide --comment",
     'gh issue close 5 -R o/r --duplicate-of "see issue #3; also #4" '
     '--comment "Closing without disclosure."', "missing"),
    ("an ampersand in an earlier flag does not hide --comment",
     'gh issue close 5 -R o/r --duplicate-of "A & B" --comment "bare"',
     "missing"),
    # `-R` rather than `--title`: gh has no `--title` on `pr close`, so the old
    # fixture exercised the regex against a command the CLI would reject.
    ("a pipe in an earlier flag does not hide --comment",
     'gh pr close 5 -R "o/r|fork" --comment "bare"', "missing"),
    ("the same command WITH the marker stays silent",
     'gh issue close 5 -R o/r --duplicate-of "see #3; also #4" '
     '--comment "Closing.\n\n' + MARKER + '"', False),
    # A text search for `-c` finds it inside a hyphenated word in an earlier
    # flag's value and reads it as the comment flag -- so a close that
    # posts NOTHING is warned about. A false positive on a command that posts no
    # comment at all is the worst shape for a warn-only guard.
    ("a hyphenated word containing -c is not the comment flag",
     'gh issue close 5 -R o/r --duplicate-of "close-candidate #3"', False),
    ("the same close WITH a real -c still warns",
     'gh issue close 5 -R o/r --duplicate-of "close-candidate #3" -c "bare"',
     "missing"),
    ("close with no --comment posts nothing",
     'gh issue close 5 -R o/r --duplicate-of "see #3"', False),
    ("reopen with no --comment posts nothing",
     'gh issue reopen 5 -R o/r', False),
    ("the -c short flag is a comment flag",
     'gh issue close 5 -R o/r -c "bare"', "missing"),
    ("the -c short flag with equals syntax is a comment flag",
     'gh issue close 5 -R o/r -c="Closing without disclosure."', "missing"),
    ("the -c short flag with attached quote is a comment flag",
     'gh issue close 5 -R o/r -c"Closing without disclosure."', "missing"),
    ("the -c short flag with equals syntax and marker discloses",
     'gh issue close 5 -R o/r -c="Closing.\n\n' + MARKER + '"', False),
    ("the -c short flag with attached quote and marker discloses",
     'gh issue close 5 -R o/r -c"Closing.\n\n' + MARKER + '"', False),
    ("the -b short flag with equals syntax is a body flag",
     'gh pr comment 12 -b="bare"', "missing"),
    ("the -b short flag with attached quote is a body flag",
     'gh pr comment 12 -b"bare"', "missing"),

    # --- #2185 round 2: pflag attaches a shorthand value with no space -------
    #
    # `gh` is a pflag CLI, so `-cvalue` and `-c=value` are valid alongside
    # `-c value`. Every short-flag pattern here required whitespace, so all of
    # them missed the attached forms -- including the pre-existing `-b`/`-m`
    # ones, which predate this branch. The first repair used `-c\S`, which fixed
    # the attached forms and broke the spaced one; all three need matching.
    ("-c=value is a comment flag",
     'gh issue close 5 -R o/r -c="Closing without disclosure."', "missing"),
    ("-c\"value\" attached is a comment flag",
     'gh issue close 5 -R o/r -c"Closing without disclosure."', "missing"),
    ("-c=value WITH the marker stays silent",
     'gh issue close 5 -R o/r -c="Closing.\n\n' + MARKER + '"', False),
    ("-b\"value\" attached on gh pr comment", 'gh pr comment 5 -b"bare"',
     "missing"),
    ("-m=value attached on glab mr note", 'glab mr note 5 -m="bare"', "missing"),
    # ANY_BODY_FLAG_RE is consulted ONLY for `gh pr review`, so the two fixtures
    # above go through POST_RE and cannot pin it. Mutation testing caught that:
    # reverting it to whitespace-only left the suite green. This is the case
    # that discriminates.
    ("gh pr review with an attached -b body",
     'gh pr review 12 --request-changes -b"Findings, undisclosed."', "missing"),
    ("gh pr review with an attached -b body WITH marker",
     'gh pr review 12 --request-changes -b"Findings.\n\n' + MARKER + '"',
     False),

    # --- #2185 cross-vendor round -------------------------------------------
    #
    # A same-vendor reviewer cleared this file twice before these were found.
    ("a forged suffix after the marker does not disclose",
     'gh pr comment 1 --body "Done.\n\n' + MARKER + ' forged"', "missing"),
    ("gh pr review's --comment is BOOLEAN, so --body is not its value",
     'gh pr review 12 --comment --body "Done.\n\n' + MARKER + '"', False),
    ("the same review flags in the other order",
     'gh pr review 12 --body "Done.\n\n' + MARKER + '" --comment', False),
    ("a body starting with a hyphen before another flag is not a flag",
     'gh pr comment --body "- bullet" --repo o/r', "missing"),
    ("a body starting with a hyphen before another flag WITH marker",
     'gh pr comment --body "- bullet\n\n' + MARKER + '" --repo o/r', False),
    ("a quoted bot example inside a human body is not exempt",
     'gh pr comment 1 --body "Tell humans to run --body \'@dependabot rebase\' '
     'now."', "missing"),
    ("glab mr note list posts nothing", 'glab mr note list 12', False),
    ("glab mr note delete posts nothing",
     'glab mr note delete 12 --note-id 5', False),
    ("gh pr comment --delete-last posts nothing",
     'gh pr comment 12 --delete-last --yes', False),
    ("an issue create whose BODY mentions /comments is not a comment post",
     "gh api repos/o/r/issues -f body='Please use the /comments endpoint.'",
     False),
    ("-fbody= attached is a body field",
     'gh api repos/o/r/issues/12/comments -fbody=bare', "missing"),
    ("--raw-field=body= is a body field",
     'gh api repos/o/r/issues/12/comments --raw-field=body=bare', "missing"),
    ("-XGET attached is still a read",
     'gh api repos/o/r/issues/12/comments -XGET -f per_page=100', False),
    ("--method=GET is still a read",
     'gh api repos/o/r/issues/12/comments --method=GET -f per_page=100', False),
    ("a lowercase heredoc delimiter still discloses",
     "gh pr comment 1 --body-file - <<'eof'\nHi.\n\n" + MARKER + "\n\neof",
     False),

    # --- a short flag's letters at the START of another flag's VALUE ---------
    #
    # A dedicated category, at the reviewer's suggestion, because this exact
    # false-positive class has now surfaced in three consecutive rounds on this
    # file: `-c`/`-b`/`-m` matching text that is not the flag.
    #
    # Round A: unanchored, so `-R Morrison-Lab/ai-config` matched mid-word.
    # Round B: `(?<![\w-])` fixed mid-word -- and a value BEGINNING with `-c`
    #          still matched, because the character before it is a quote, which
    #          the class did not exclude. Necessary, not sufficient.
    # A real flag token is never immediately preceded by a quote: `"-config"` is
    # an argument whose text happens to start with a hyphen.
    #
    # Each of these posts NO comment at all, so a warning is purely spurious --
    # and a warn-only guard that cries wolf is one nobody reads.
    ("a value beginning with -c is not the comment flag",
     'gh issue close 5 -R o/r --duplicate-of "-cool, closing"', False),
    ("a value beginning with -config is not the comment flag",
     'gh issue close 5 -R o/r --duplicate-of "-config issue, see #3"', False),
    ("a value beginning with -b is not a body flag",
     'gh issue close 5 -R o/r --reason "-basically done"', False),
    ("a value beginning with -m is not a message flag",
     'gh issue close 5 -R o/r --duplicate-of "-merge later"', False),
    ("a repo name containing -c is not the comment flag",
     'gh issue close 5 -R Morrison-Lab/ai-config --reason "not planned"', False),
    # ...and the real flags must survive all of that.
    ("a real -c still posts", 'gh issue close 5 -R o/r -c "bare"', "missing"),
    ("a real -c= still posts", 'gh issue close 5 -R o/r -c="bare"', "missing"),
    ("a real -c disclosed stays silent",
     'gh issue close 5 -R o/r -c "Closing.\n\n' + MARKER + '"', False),

    # --- #2185 round 3: --form's @file and $VAR forms -----------------------
    #
    # `--form` was added to three field patterns and not to UNREADABLE_RE, so a
    # `--form body=@file` comment -- whose content the check cannot see -- was
    # reported as CONFIDENTLY missing its marker. Flagged in two consecutive
    # rounds. Fixed structurally: one `_FIELD_FLAGS` constant, used everywhere,
    # since the four independent lists had now drifted three separate times.
    ("--form body=@file is unreadable, not missing",
     'glab api projects/:id/merge_requests/1/notes --form body=@@@NOFILE@@',
     None),
    ("--form body=$VAR is unreadable, not missing",
     'glab api projects/:id/merge_requests/1/notes --form body=$BODY', None),
    ("--form with a literal body is readable",
     'glab api projects/:id/merge_requests/1/notes --form body="bare"',
     "missing"),

    # --- #2185 round 3: ANY punctuation before a hyphenated value ------------
    #
    # Enumerating excluded characters was always going to leak. Round B excluded
    # word characters, round C added quotes, and comma/paren/slash still matched.
    # The boundary is now POSITIVE -- a flag token starts after whitespace or at
    # the start of the segment -- which closes the class rather than the last
    # reported instance of it.
    ("a comma before a hyphenated value",
     'gh issue close 5 -R o/r --duplicate-of "foo,-cool comment"', False),
    ("a paren before a hyphenated value",
     'gh issue close 5 -R o/r --duplicate-of "foo (-cool)"', False),
    ("a slash before a hyphenated value",
     'gh issue close 5 -R o/r --duplicate-of "foo/-config"', False),

    # --- #2189: questions are asked of the argv, not of the text --------------
    #
    # The first two were pinned as known false positives of the pattern-matching
    # version, which read `-m` inside the title as a flag and a body opening
    # with `---` as the next option.
    ("a short flag inside a prior field's value is part of that value",
     'gh api repos/o/r/issues/5/comments -f title="Fix -m flag parsing" -f body="' + MARKER + '"', False),
    ("a body opening with a double hyphen is a body, whatever follows it",
     'gh pr comment 1 --body "--- see the linked issue for context.\n\n' + MARKER + '\" --repo o/r', False),
    ("the same body with no marker still warns",
     'gh pr comment 1 --body "--- see the linked issue." --repo o/r', "missing"),
    ("a flag inside a prior value does not hide a missing marker",
     'gh api repos/o/r/issues/5/comments -f title="Fix -m flag" -f body="Done."', "missing"),
    ("options before the noun",
     'gh -R o/r pr comment 1 --body "Done."', "missing"),
    ("options between the noun and the verb",
     'gh pr -R o/r comment 1 --body "Done."', "missing"),
    ("a short cluster ending in the body flag",
     'gh pr review 1 -cb "Done."', "missing"),
    ("a wrapper before the command",
     'env A=1 gh pr comment 1 --body "Done."', "missing"),
    ("an assignment holding a substitution before the command",
     'GH_TOKEN=$(cat t) gh pr comment 1 --body "Done."', "missing"),
    ("a post inside a substitution",
     'url="$(gh pr comment 1 --body "Done.")"', "missing"),
    ("a command inside a case branch",
     'case x in a) gh pr comment 1 --body "Done.";; esac', "missing"),
    ("an unquoted substitution as the body stays one unreadable word",
     'gh pr comment 1 --body $(cat f) --repo o/r', None),
    ("backticks in the body run a command, so the body is not known",
     'gh pr comment 1 --body "see `date`; done"', None),
    ("a marker in an ANSI-C string joined to a variable",
     "gh pr comment 1 --body \"$B\"$'\\n\\n" + MARKER + "'", False),
    ("the last of two bodies is the one posted",
     'gh pr comment 1 --body "' + MARKER + '" --body "Done."', "missing"),
    ("an unterminated quote cannot be read, so the author is asked to look",
     "gh pr comment 1 --body 'Done.", None),

    # --- unreadable vs missing must not be confused (review finding 9) -------
    ("gh pr comment -F <file> is a body-file, reported unreadable",
     'gh pr comment 12 -F @@NOFILE@@', None),
    ("--editor is unreadable",
     'gh pr comment 12 --editor', None),
    ("glab api --form body= with marker discloses",
     'glab api projects/1/merge_requests/2/notes --form body="Done.\n\n' + MARKER + '"',
     False),
    ("glab api --form body= bare misses marker",
     'glab api projects/1/merge_requests/2/notes --form body="Done."',
     "missing"),
]

# --- the emoji branch --------------------------------------------------------
ROBOT_CASE = (
    'gh pr comment 12 --body "Done.\n\n\U0001f916 Posted by Claude Code."')

# --- the unreadable-body branch ---------------------------------------------
INDIRECT_CASES = [
    ("body-file", 'gh pr comment 12 --body-file @@NOFILE@@'),
    ("api body file", 'gh pr comment 12 -F body=@@@NOFILE@@'),
    ("glab api body file", 'glab api projects/1/merge_requests/2/notes --form body=@@@NOFILE@@'),
    ("glab api quoted body file", 'glab api projects/1/merge_requests/2/notes --form body="@@@NOFILE@@"'),
    ("variable body", 'gh pr comment 12 --body "$BODY"'),
    ("glab api variable body", 'glab api projects/1/merge_requests/2/notes --form body=$BODY'),
    ("glab api quoted variable body", 'glab api projects/1/merge_requests/2/notes --form body="$BODY"'),
]


def run():
    """Resolve the nonexistent-path placeholder, then run the suite."""
    global _nofile
    with tempfile.TemporaryDirectory() as tmp:
        # Never created, so it cannot exist however the runner is configured.
        _nofile = str(pathlib.Path(tmp) / "absent" / "body.md")
        return _run()


def _run():
    failed = 0
    for label, command, expect in CASES:
        reason = guard.verdict(sub(command))
        if expect == "missing":
            ok = reason is not None and "no agent-disclosure marker" in reason
            print(f"{'PASS' if ok else 'FAIL'}: {label} "
                  f"(reported missing={ok})")
        elif expect is None:
            # Must warn, and specifically about a body it could not read --
            # accusing a command of omitting a marker never seen is the
            # misdiagnosis review finding 9 named.
            ok = reason is not None and "cannot read" in reason
            print(f"{'PASS' if ok else 'FAIL'}: {label} "
                  f"(reported unreadable={ok})")
        else:
            got = reason is not None
            ok = got == expect
            print(f"{'PASS' if ok else 'FAIL'}: {label} "
                  f"(warned={got}, expected={expect})")
        failed += not ok

    reason = guard.verdict(ROBOT_CASE)
    ok = reason is not None and "robot emoji" in reason
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}: a robot-emoji disclosure is named as "
          f"the wrong marker")

    # Review finding 14: a body merely MENTIONING the emoji discloses nothing,
    # so the emoji advice would be inapplicable and would displace the real one.
    mention = 'gh pr comment 12 --body "The \U0001f916 badge broke; rerunning."'
    reason = guard.verdict(mention)
    ok = reason is not None and "robot emoji" not in reason
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}: merely mentioning the emoji is not "
          f"treated as disclosing with it")

    for label, command in INDIRECT_CASES:
        reason = guard.verdict(sub(command))
        ok = reason is not None and "cannot read" in reason
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}: {label} reports an unreadable body "
              f"rather than a missing marker")


    # A literal `--body-file` IS readable, and punting on it is what let an
    # undisclosed comment go out on ucdavis/bcs#1020 (ai-config#3786): the
    # advisory fired, asserted nothing, and read exactly like a pass. Both
    # directions, because a check that only ever warns is indistinguishable
    # from one that never fires.
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = pathlib.Path(tmp)
        nl = chr(10)
        with_marker = tmpdir / "with.md"
        with_marker.write_text("Findings." + nl + nl + MARKER + nl,
                               encoding="utf-8")
        without = tmpdir / "without.md"
        without.write_text("Findings, undisclosed." + nl, encoding="utf-8")
        emoji_body = tmpdir / "emoji.md"
        emoji_body.write_text("Findings." + nl + nl + chr(0x1f916)
                              + " Posted by an agent." + nl, encoding="utf-8")
        spaced = tmpdir / "my notes.md"
        spaced.write_text("Findings, undisclosed." + nl, encoding="utf-8")

        for label, command, expect in [
            ("a body-file carrying the marker passes silently",
             "gh issue comment 12 --body-file " + sh_path(with_marker), None),
            ("a body-file without the marker is reported MISSING",
             "gh issue comment 12 --body-file " + sh_path(without),
             "no agent-disclosure marker"),
            ("the --body-file=<path> form is read too",
             "gh issue comment 12 --body-file=" + sh_path(without),
             "no agent-disclosure marker"),
            ("gh api -F body=@<path> is read too",
             "gh api repos/o/r/issues/1/comments -F body=@" + sh_path(without),
             "no agent-disclosure marker"),
            ("a quoted path containing spaces is read, not truncated",
             'gh issue comment 12 --body-file "' + sh_path(spaced) + '"',
             "no agent-disclosure marker"),
            ("a robot-emoji body-file gets the emoji advice, not MISSING",
             "gh issue comment 12 --body-file " + sh_path(emoji_body),
             "robot emoji"),
            ("a body-file path that does not exist stays unreadable",
             "gh issue comment 12 --body-file " + sh_path(tmpdir / "absent.md"),
             "cannot read"),
            ("a body-file path built from a variable stays unreadable",
             'gh issue comment 12 --body-file "$BODY_PATH"', "cannot read"),
            ("a directory is not a body, so it stays unreadable",
             "gh issue comment 12 --body-file " + sh_path(tmpdir), "cannot read"),
        ]:
            reason = guard.verdict(command)
            if expect is None:
                ok = reason is None
            else:
                ok = reason is not None and expect in reason
            failed += not ok
            print(("PASS" if ok else "FAIL") + ": " + label)

    # A body that was read and lacks the marker is denied (ai-config#4966, #5856);
    # one that could not be read draws a note. The runtime cases below pin both.

    # End-to-end through stdin, because `verdict()` returning a string proves
    # only that the text was COMPUTED. Whether the harness ever surfaces it is a
    # fact about the emitted JSON, and a test asserting bool(verdict) cannot
    # tell a surfaced warning from discarded output.
    for label, payload, expect_warning in (
        ("a comment whose body cannot be read emits additionalContext",
         {"tool_name": "Bash",
          "tool_input": {"command": 'gh pr comment 12 --body "$BODY"'}},
         True),
        ("a disclosed comment emits nothing",
         {"tool_name": "Bash",
          "tool_input": {"command": f'gh pr comment 12 --body "Done.\n\n{MARKER}"'}},
         False),
        ("a non-Bash tool emits nothing",
         {"tool_name": "Edit", "tool_input": {"command": "gh pr comment 1 --body x"}},
         False),
        ("malformed stdin fails open", "not json at all", False),
    ):
        stdin = payload if isinstance(payload, str) else json.dumps(payload)
        proc = subprocess.run(
            [sys.executable,
             str(pathlib.Path(__file__).with_name("require-agent-disclosure.py"))],
            input=stdin, capture_output=True, text=True, encoding="utf-8")
        out = proc.stdout.strip()
        if expect_warning:
            try:
                emitted = json.loads(out)["hookSpecificOutput"]
            except Exception:
                emitted = {}
            try:
                whole = json.loads(out)
            except Exception:
                whole = {}
            ok = (proc.returncode == 0
                  and emitted.get("hookEventName") == "PreToolUse"
                  and "additionalContext" in emitted
                  and "permissionDecision" not in emitted
                  and "disclosure marker" in emitted.get("additionalContext", "")
                  # The user-facing half. Warning only the model leaves the
                  # account holder unaware a comment posted under their login
                  # was flagged, and check-hook-output-shape.py's systemMessage
                  # rule fires on Stop hooks only, so nothing else pins this.
                  and isinstance(whole.get("systemMessage"), str)
                  and "agent" in whole.get("systemMessage", ""))
        else:
            ok = proc.returncode == 0 and out == ""
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}: {label}")

    # ai-config#5856: a readable Bash body with no marker is denied.
    with tempfile.TemporaryDirectory() as tmp:
        near = pathlib.Path(tmp) / "near.md"
        near.write_text("Review.\n\n_This comment was posted by Claude (an AI agent)._\n", encoding="utf-8")
        signed = pathlib.Path(tmp) / "signed.md"
        signed.write_text(f"Review.\n\n{MARKER}\n", encoding="utf-8")
        new = sh_path(pathlib.Path(tmp) / "new.md")
        near, signed = sh_path(near), sh_path(signed)
        post = "gh pr comment 40 --body-file "
        for label, command, want in (
            ("a bare inline body", 'gh pr comment 12 --body "Working on this."', "deny"),
            ("a file with a near miss of the marker", post + near, "deny"),
            ("a file with the marker", post + signed, None),
            ("a file written from an unmarked heredoc",
             f"cat > {new} <<'EOF'\nReview.\nEOF\n{post}{new}", "deny"),
            ("a file written from a marked heredoc",
             f"cat > {new} <<'EOF'\nReview.\n\n{MARKER}\nEOF\n{post}{new}", None),
            ("a marked heredoc over an unmarked file",
             f"cat > {near} <<'EOF'\nReview.\n\n{MARKER}\nEOF\n{post}{near}", None),
            ("a file the same command edits first", f"python3 fix.py {near} && {post}{near}", "note"),
            ("a file appended to first", f"echo x >> {near}; {post}{near}", "note"),
            ("a file that does not exist", post + new, "note"),
            ("the override", "ALLOW_UNDISCLOSED_COMMENT=1 " + post + near, "note"),
        ):
            proc = subprocess.run(
                [sys.executable, str(pathlib.Path(__file__).with_name("require-agent-disclosure.py"))],
                input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}),
                capture_output=True, text=True, encoding="utf-8")
            out = json.loads(proc.stdout)["hookSpecificOutput"] if proc.stdout.strip() else {}
            got = out.get("permissionDecision") or ("note" if out else None)
            failed += got != want
            print(f"{'PASS' if got == want else 'FAIL'}: Bash: {label} (got={got}, want={want})")

    # Review finding 10: a remote/web session has no `gh`, so MCP is its only
    # path -- a Bash-only guard is silent exactly where the CLI is absent.
    for label, tool, body, expect in (
        ("MCP add_issue_comment bare", "mcp__github__add_issue_comment",
         "Working on this.", True),
        ("MCP add_issue_comment disclosed", "mcp__github__add_issue_comment",
         "Working on this.\n\n" + MARKER, False),
        ("MCP review reply bare",
         "mcp__github__add_reply_to_pull_request_comment", "Addressed.", True),
        ("MCP bot-command body is exempt", "mcp__github__add_issue_comment",
         "@dependabot rebase", False),
        # Round-4: verdict_mcp used to synthesize `--body "<body>"` to reuse the
        # shell-shaped pattern, so a quote INSIDE the body closed that synthetic
        # argument early and faked the exemption.
        ("MCP body with an embedded quote does not fake the exemption",
         "mcp__github__add_issue_comment",
         '@dependabot rebase" and a long note for the humans reading this',
         True),
        ("a non-comment MCP tool is out of scope",
         "mcp__github__create_pull_request", "Closes #1", False),
        # Round-5: three of the five MCP tools were unpinned -- removing any of
        # them from MCP_POST_TOOLS passed the whole suite.
        ("MCP pending-review comment", "mcp__github__add_comment_to_pending_review",
         "Bare finding.", True),
        ("MCP review write", "mcp__github__pull_request_review_write",
         "Bare review body.", True),
        ("MCP discussion comment", "mcp__github__discussion_comment_write",
         "Bare discussion reply.", True),
        # The end-anchoring fix landed on the Bash path only, and no MCP
        # fixture covered it -- 121 green cases did not catch a marker followed
        # by human prose on the route a remote session must use.
        ("MCP marker followed by human prose does not disclose",
         "mcp__github__add_issue_comment",
         "Working on this.\n\n" + MARKER + "\n\nAlso: please look at CI.",
         True),
        ("MCP marker first, prose after, does not disclose",
         "mcp__github__add_issue_comment",
         MARKER + "\n\nWorking on this, and a long human paragraph.", True),
        ("MCP discussion comment WITH marker",
         "mcp__github__discussion_comment_write",
         "Reply.\n\n" + MARKER, False),
        # ai-config#4966: a bare command to the Claude review workflow is not
        # exempt on the MCP path, because the checker reads the comment's author.
        ("MCP bare /review trigger is not exempt",
         "mcp__github__add_issue_comment", "/review", True),
        ("MCP bare @claude review is not exempt",
         "mcp__github__add_issue_comment", "@" + "claude review", True),
        ("MCP @claude review with the marker is fine",
         "mcp__github__add_issue_comment",
         "@" + "claude review\n\n" + MARKER, False),
        # ai-config#3759: the harness footer may follow the marker.
        ("MCP marker then the harness footer discloses",
         "mcp__github__add_issue_comment",
         "Done.\n\n" + MARKER + "\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_",
         False),
        ("MCP harness footer without the marker does not disclose",
         "mcp__github__add_issue_comment",
         "Done.\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_", True),
        # Round-6: the isinstance guard exists for review methods that submit no
        # body at all (resolve_thread, delete_pending); nothing pinned it.
        ("an MCP call with no body is not judged",
         "mcp__github__pull_request_review_write", None, False),
    ):
        payload = {} if body is None else {"body": body}
        got = guard.verdict_mcp(tool, payload) is not None
        ok = got == expect
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}: {label} "
              f"(warned={got}, expected={expect})")

    extra = 0
    # ai-config#2189: a quoted newline is text, never a command separator.
    footer = "\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_\n"
    post = "gh pr comment 1 --body "
    for label, command, expect in (
        ("double-quoted body ending in a newline", f'{post}"Done.\n\n{MARKER}\n"', False),
        ("single-quoted body ending in a newline", f"{post}'Done.\n\n{MARKER}\n'", False),
        ("double-quoted body with the footer", f'{post}"Done.\n\n{MARKER}{footer}"', False),
        ("gh api body ending in a newline",
         f"gh api repos/o/r/issues/1/comments -f body='Done.\n\n{MARKER}\n'", False),
        ("bot command ending in a newline", post + '"@' + 'dependabot rebase\n"', False),
        ("unmarked multi-line body", post + '"Done.\n\nThanks.\n"', True),
        ("post on the line after a marked one",
         f'{post}"Done.\n\n{MARKER}\n"\n{post}"Bare."', True),
        ("post in an input process substitution", f'cat <({post}"Bare.")', True),
        ("post in an output process substitution", f'ls > >({post}"Bare.")', True),
        ("quoted process substitution is text", f"echo '<({post}Bare.)'", False),
        ("options before the noun do not crash", "gh -b pr comment", False),
    ):
        extra += 1
        got = guard.verdict(command) is not None
        ok = got == expect
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}: {label} (warned={got}, expected={expect})")

    # ai-config#4966: an unmarked MCP comment is denied, a Bash one only warned.
    for label, payload, expect_deny in (
        ("MCP unmarked comment is denied",
         {"tool_name": "mcp__github__add_issue_comment",
          "tool_input": {"body": "/review"}}, True),
        ("MCP marked comment is allowed",
         {"tool_name": "mcp__github__add_issue_comment",
          "tool_input": {"body": "Done.\n\n" + MARKER}}, False),
    ):
        proc = subprocess.run(
            [sys.executable, str(pathlib.Path(__file__).with_name("require-agent-disclosure.py"))],
            input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8")
        got = "permissionDecision" in proc.stdout and '"deny"' in proc.stdout
        ok = got == expect_deny and proc.returncode == 0
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}: {label} (denied={got}, expected={expect_deny})")

    total = len(CASES) + 2 + len(INDIRECT_CASES) + 1 + 4 + 13 + 9 + 3 + extra
    print(f"\n{total - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(run())
