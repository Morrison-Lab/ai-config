#!/usr/bin/env python3
"""Tests for hooks/no-unasked-repo-admin-change.py (ai-config#5334).

Every case feeds the hook a JSON payload. No gh command runs.
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

HOOK = Path(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith(".py")
            else Path(__file__).resolve().parent / "no-unasked-repo-admin-change.py")


def run(command, tool="Bash", raw=None):
    """The hook's deny reason for COMMAND, or '' when it allows."""
    payload = raw if raw is not None else json.dumps(
        {"tool_name": tool, "tool_input": {"command": command}})
    done = subprocess.run([sys.executable, str(HOOK)], input=payload,
                          capture_output=True, text=True, check=True)
    if not done.stdout.strip():
        return ""
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    return out["permissionDecisionReason"]


class Denies(unittest.TestCase):
    def test_each_form(self):
        for command, words in (
            ("gh repo delete o/r --yes", "deletes a repository"),
            ("gh repo archive o/r -y", "archives a repository"),
            ("gh issue delete 5 -R o/r --yes", "deletes an issue"),
            # ai-config#5384: a release asset may have no other copy.
            ("gh release delete v1 -R o/r --yes", "deletes a release"),
            ("gh release -R o/r delete v1 --cleanup-tag", "deletes a release"),
            ("gh release delete-asset v1 a.zip -R o/r", "deletes a release asset"),
            ("gh api -X DELETE repos/o/r/releases/5", "deletes a release"),
            ("gh api -X DELETE repos/$REPO/releases/assets/5", "deletes a release"),
            ("echo v1 | xargs gh release delete -R o/r", "deletes a release"),
            ("glab repo delete g/p", "deletes a repository on GitLab"),
            ("glab project delete g/p -y", "deletes a repository on GitLab"),
            ("glab issue del 5 -R g/p", "deletes an issue on GitLab"),
            ("glab mr delete 5", "deletes a merge request on GitLab"),
            ("glab release delete v1 --with-tag", "deletes a release on GitLab"),
            ("glab api -X DELETE projects/12", "deletes a repository on GitLab"),
            ("glab api --method DELETE projects/g%2Fp/issues/5", "deletes an issue on GitLab"),
            ("glab api -X DELETE groups/7", "deletes a group"),
            ("bash -c 'glab repo delete g/p'", "deletes a repository on GitLab"),
            ("gh repo edit o/r --visibility public", "visibility"),
            ("gh repo edit o/r --visibility=public --x", "visibility"),
            ("gh repo deploy-key add k.pub -R o/r", "access"),
            ("gh repo deploy-key delete 1 -R o/r", "access"),
            ("gh issue -R o/r delete 5 --yes", "deletes an issue"),
            ("gh issue --repo=o/r delete 5 --yes", "deletes an issue"),
            ("gh api -X DELETE repos/o/r", "deletes a repository"),
            ("gh api --method=delete /repos/o/r/", "deletes a repository"),
            ("gh api -X=DELETE repos/o/r", "deletes a repository"),
            ("gh api -iXDELETE repos/o/r", "deletes a repository"),
            ("gh api -iX DELETE repos/o/r", "deletes a repository"),
            ("gh api -iX=DELETE repos/o/r", "deletes a repository"),
            ("gh api -X GET -X DELETE repos/o/r", "deletes a repository"),
            ("gh api -X DELETE repos/o/r -q -h", "deletes a repository"),
            ("gh api -X DELETE -H Accept:x -- repos/o/r", "deletes a repository"),
            ("gh api -X PATCH repos/o/r -f=private=false", "visibility"),
            ("gh api -iX PATCH repos/o/r -iF private=false", "visibility"),
            ("gh api -X PATCH repos/o/r --raw-field visibility=public", "visibility"),
            ("gh api -XDELETE https://api.github.com/repos/o/r", "deletes a repository"),
            ('gh api "repos/$REPO" -X DELETE', "deletes a repository"),
            ("gh api -X DELETE repos/$OWNER/$REPO", "deletes a repository"),
            ('gh api -X DELETE "repos/${OWNER}/${REPO}"', "deletes a repository"),
            ("gh api -X DELETE repos/$ORG/myrepo", "deletes a repository"),
            ("gh api -X PUT repos/$OWNER/$REPO/collaborators/u", "access"),
            ("gh api -X PUT repos/$REPO/collaborators/u", "access"),
            ("gh api -X PATCH repos/$OWNER/$REPO -F private=false", "visibility"),
            ("gh api repos/$OWNER/$REPO/transfer -f new_owner=x", "transfers"),
            ("gh api -X PATCH repos/o/r -F private=false", "visibility"),
            ("gh api -X PATCH repos/o/r -fvisibility=public", "visibility"),
            ("gh api -X PATCH repos/o/r --field=archived=true", "archives"),
            ("gh api repos/o/r/transfer -f new_owner=x", "transfers"),
            ("gh api repos/o/r/keys -f key=x -f title=y", "access"),
            ("gh api -X DELETE repos/o/r/keys/1", "access"),
            ("gh api -X PATCH repos/o/r/invitations/1 -f permissions=admin", "access"),
            ("gh api -X PUT repos/o/r/collaborators/u -f permission=admin", "access"),
            ("gh api -X DELETE repos/o/r/collaborators/u", "access"),
            ("gh api -X PUT orgs/o/memberships/u -f role=admin", "organization"),
            ("gh api orgs/o/invitations -f email=x", "organization"),
            ("gh api -X PUT orgs/o/teams/t/repos/o/r -f permission=push", "organization"),
            ("gh api -X PUT teams/7/repos/o/r -f permission=push", "organization"),
            ("gh api -X PUT /teams/7/memberships/u", "organization"),
            ("gh api -X PUT orgs/o/organization-roles/users/u/1", "organization"),
            ("gh api -X PUT orgs/o/security-managers/teams/t", "organization"),
            ("gh api orgs/o/personal-access-token-requests/1 -f action=approve",
             "organization"),
            ("gh api -X PATCH orgs/o -f default_repository_permission=admin",
             "organization"),
            ("gh api -X DELETE orgs/o", "deletes an organization"),
            ("cd x && gh repo delete o/r", "deletes a repository"),
            ("timeout 60 gh repo delete o/r", "deletes a repository"),
            ("GH_TOKEN=x /usr/bin/gh repo delete o/r", "deletes a repository"),
            ("bash -c 'gh repo delete o/r'", "deletes a repository"),
            ("echo `gh repo delete o/r --yes`", "deletes a repository"),
            ("x=`gh api -X DELETE repos/o/r`", "deletes a repository"),
            ("x=$(gh repo delete o/r)", "deletes a repository"),
            ('echo "$(gh repo delete o/r)"', "deletes a repository"),
            # ai-config#7314: a `#` in an unquoted `${...}` starts no comment.
            ("x=${line%% #*}; gh repo delete o/r", "deletes a repository"),
            ('x=${a%% ${b} #*}; echo "$(gh repo delete o/r)"', "deletes a repository"),
            ('x=${line%% #*} # it\'s\ny="$(gh repo delete o/r)"', "deletes a repository"),
            ('x=${y:-<(: a # it\'s\n)}\nx="$(gh repo delete o/r)"', "deletes a repository"),
            ('echo $${y # } it\'s\ny="$(gh repo delete o/r)"', "deletes a repository"),
            # ai-config#7982: the apostrophe is in a comment, so it opens no quote.
            # The two after it were refused before that fix, and must stay so.
            ('x="$(date # it\'s now\ngh repo delete o/r)"; echo "$x"', "deletes a repository"),
            ('x="$(date # it\'s now\n)"; echo "$(gh repo delete o/r)"', "deletes a repository"),
            ('x="$(gh repo delete o/r; case a in b) ;; esac)"', "deletes a repository"),
            ("echo o/r | xargs gh repo delete --yes", "deletes a repository"),
            ("echo x | xargs -n1 gh api -X DELETE repos/o/r", "deletes a repository"),
            ("echo o/r | xargs -I {} sh -c 'gh repo delete {}'", "deletes a repository"),
            ("cat l | xargs -r -n 1 -P 4 -I {} gh repo delete {} --yes", "deletes a repository"),
            ("cat l | xargs -r -n 1 -P 4 timeout 60 gh repo delete --yes", "deletes a repository"),
            ("cat l | xargs -I {} gh api -X DELETE repos/{}", "deletes a repository"),
            ("cat l | xargs -rn 1 gh repo delete --yes", "deletes a repository"),
            ("cat l | xargs -rI {} gh repo delete {}", "deletes a repository"),
            ("cat l | xargs -rI {} sh -c 'gh repo delete {}'", "deletes a repository"),
            ("cat l | xargs -0n 1 sh -c 'gh repo delete o/r'", "deletes a repository"),
            ("cat l | xargs -r0 sh -c 'gh repo delete o/r'", "deletes a repository"),
            ("gh repo edit o/r -h https://x.org --visibility public", "visibility"),
            ("gh repo edit o/r --description --help --visibility public", "visibility"),
            ("gh repo deploy-key add k.pub -t -h", "access"),
            ("gh repo delete o/r --yes --help=false", "deletes a repository"),
            ("gh repo delete o/r --help --help=false", "deletes a repository"),
            ("gh repo delete o/r --help=true --help=false", "deletes a repository"),
            ("gh repo delete o/r --yes --help=0", "deletes a repository"),
            ("gh repo edit o/r --description --help=true --visibility public",
             "visibility"),
            ("gh api -X DELETE repos/o/r --help=false", "deletes a repository"),
            ("gh api -X DELETE repos/o/r --help=F", "deletes a repository"),
            ("gh api -X DELETE repos/o/r --help --help=false", "deletes a repository"),
            # gh finds the subcommand past options that come before it.
            ("gh -X DELETE api repos/o/r", "deletes a repository"),
            ("gh --method=DELETE api repos/o/r", "deletes a repository"),
            ("gh --hostname github.com api -X DELETE repos/o/r", "deletes a repository"),
            ("gh repo --yes o/r delete", "deletes a repository"),
            ("gh repo --yes=true delete o/r", "deletes a repository"),
            ("gh repo --visibility public edit o/r", "visibility"),
            ("gh repo deploy-key --title x add k.pub", "access"),
            ("gh repo edit o/r -d -R --visibility public", "visibility"),
            ("gh repo unarchive o/r -y", "out of its archive"),
            # A repository may be called `pages`.
            ("gh api -X DELETE repos/o/pages", "deletes a repository"),
            ("gh api -X DELETE HTTPS://API.github.com/repos/o/r", "deletes a repository"),
            ("gh api -X DELETE https://api.github.com:443/repos/o/r", "deletes a repository"),
            ("gh api -X DELETE https://ghe.example.edu/api/v3/repos/o/r",
             "deletes a repository"),
            ("gh api -X DELETE repos//o/r", "deletes a repository"),
            ("gh api -X DELETE repositories/123", "deletes a repository"),
            ("gh api -X PUT repositories/123/collaborators/x", "access"),
            # `-p` is `--preview NAME`, not `--paginate`.
            ("gh api -p corsair -X DELETE repos/o/r", "deletes a repository"),
            ("gh api --paginate -X DELETE repos/o/r", "deletes a repository"),
            ("ALLOW_REPO_ADMIN_CHANGE=0 gh repo delete o/r", "deletes a repository"),
            ("ALLOW_REPO_ADMIN_CHANGE=1 true; gh repo delete o/r", "deletes a repository"),
            # By design: an override on the shell is not followed into its quotes.
            ("ALLOW_REPO_ADMIN_CHANGE=1 bash -c 'gh repo delete o/r'", "deletes a repository"),
        ):
            with self.subTest(command=command):
                reason = run(command)
                self.assertIn(words, reason)
                self.assertIn("ALLOW_REPO_ADMIN_CHANGE=1` at the start of the command", reason)

    def test_other_shell_tool_names(self):
        self.assertTrue(run("gh repo delete o/r", tool="run_command"))


class Allows(unittest.TestCase):
    def test_each_form(self):
        for command in (
            "gh repo view o/r",
            "gh release view v1 -R o/r",
            "gh release upload v1 a.zip -R o/r --clobber",
            "gh release delete v1 -R o/r --help",
            "gh release delete v1 -R o/r --cleanup-tag --help",
            "gh api repos/o/r/releases/5",
            "gh api -X DELETE repos/o/r/releases/5/reactions/7",
            "ALLOW_REPO_ADMIN_CHANGE=1 gh release delete v1 -R o/r",
            "glab repo view g/p",
            "glab mr close 5",
            "glab repo delete --help",
            "glab api projects/12",
            "glab api -X DELETE projects/12/issues/5/links/3",
            "glab api -X DELETE projects/12/repository/branches/b",
            "ALLOW_REPO_ADMIN_CHANGE=1 glab repo delete g/p",
            "echo 'glab repo delete g/p'",
            "gh repo edit o/r --template",
            "gh repo edit o/r --description 'visibility=public'",
            "gh repo delete --help",
            "gh repo delete o/r -h",
            "gh repo delete o/r -y --help",
            "gh repo delete o/r --help=true",
            "gh repo delete o/r --help=false --help=true",
            "gh repo delete o/r --help=false --help",
            # gh 2.89.0 runs neither: "unknown command" for both.
            "gh --debug repo delete o/r --yes",
            "gh -- repo delete o/r --yes",
            "gh --help repo delete",
            "gh repo --json name view o/r",
            "gh -R o/r issue view 3",
            "gh api -X DELETE repos/$REPO/pages",
            "gh api -X DELETE repositories/123/pages",
            "gh repo archive --yes -h",
            "gh repo deploy-key add k.pub -w --help",
            "gh repo edit o/r --visibility=public --help",
            "gh repo edit --help",
            "gh repo edit o/r --visibility public --help",
            "gh repo edit o/r -h https://x.org",
            "gh repo deploy-key list -R o/r",
            "gh issue close 5 -R o/r",
            "gh issue comment 5 -b 'please run gh repo delete o/r'",
            "echo 'gh repo delete o/r'",
            "gh issue comment 5 -b 'run `gh repo delete o/r`'",
            "cat <<'EOF'\n`gh repo delete o/r`\nEOF",
            "echo o/r | xargs gh repo view",
            "cat l | xargs -I {} gh api -X DELETE repos/{}/pages",
            "gh api -X PATCH repos/{owner}/{repo} -F has_wiki=false",
            "echo o/r | ALLOW_REPO_ADMIN_CHANGE=1 xargs sh -c 'gh repo delete o/r'",
            "gh api repos/o/r",
            "gh api repos/o/r --jq .private",
            "gh api repos/o/r -q -XDELETE",
            "gh api -iX=GET repos/o/r/collaborators",
            "gh api -i=false repos/o/r/collaborators",
            "gh api -X DELETE repos/o/r -h",
            "gh api -X DELETE repos/o/r --help",
            "gh api -X DELETE repos/o/r --help=true",
            "gh api -X DELETE repos/o/r --help=false --help=true",
            "gh api -X PATCH repos/o/r -F has_wiki=false -q private=x",
            "gh api repos/o/r/collaborators/u/permission",
            "gh api orgs/o/members",
            "gh api repos/o/r/keys",
            "gh api teams/7/repos",
            "gh api orgs/o",
            "gh api -X PATCH orgs/o -f description=x",
            # GitHub has no write at repos/O/R/teams, so neither is refused.
            "gh api repos/o/r/teams",
            "gh api -X PUT repos/o/r/teams/t -f permission=push",
            "gh api -X PATCH repos/o/r -F has_wiki=false",
            "gh api -X PATCH repos/o/r -f description='private=no'",
            "gh api user/repos -f name=x -F private=true",
            "gh api orgs/o/repos -f name=x -F private=true",
            "gh api -X PUT repos/o/r/pulls/5/merge -f merge_method=squash",
            "gh api -X DELETE repos/o/r/git/refs/heads/b",
            # REST cannot delete an issue, only parts of one such as its lock.
            "gh api -X DELETE repos/o/r/issues/5/lock",
            "gh api -X DELETE repos/o/r/issues/comments/5",
            # GitHub answers 404 to a mixed-case path, so these change nothing.
            "gh api -X DELETE Repos/o/r",
            "gh api -X PUT repos/o/r/Collaborators/u",
            "gh api -X DELETE repos/$REPO/issues/comments/5",
            "gh api -X DELETE repos/$REPO/pages",
            "gh api -X POST repos/$REPO/issues -f title=x",
            "gh api repos/o/r/issues/5/assignees -f 'assignees[]=u'",
            "gh secret set X --org o --visibility all",
            "ALLOW_REPO_ADMIN_CHANGE=1 gh repo delete o/r --yes",
            "ALLOW_REPO_ADMIN_CHANGE=1 timeout 60 gh repo delete o/r",
            "cat l | ALLOW_REPO_ADMIN_CHANGE=1 xargs gh repo delete",
            "bash -c 'ALLOW_REPO_ADMIN_CHANGE=1 gh repo delete o/r'",
            "ALLOW_REPO_ADMIN_CHANGE=1 gh api -X PUT repos/o/r/collaborators/u",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(command), "")

    def test_non_shell_tool_and_bad_input(self):
        self.assertEqual(run("gh repo delete o/r", tool="Read"), "")
        for raw in ("not json", "[]", "{}", '{"tool_name": "Bash", "tool_input": null}'):
            with self.subTest(raw=raw):
                self.assertEqual(run("", raw=raw), "")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
