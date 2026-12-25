BLOCKED: creating {full} from the template {tmpl} with no Pages setup in the same command.

A publish run does not turn Pages on,
and a cloud session gets 403 from the Pages API,
so do it in the session that creates the repository (shared/workflow/repo-templates.md).
data571 needed a second Remote Control run on 2026-12-13,
and Ezra asked "why didn't you do that in the first place".
The whole chain, run by an account with repo admin:

```bash
  gh repo create {full} --template Morrison-Lab/{tmpl} --private &&
  {applier} --org {owner} --apply {short} &&
  for i in $(seq 40); do gh api repos/{full}/branches/gh-pages --silent && break; sleep 15; done &&
  gh api -X POST repos/{full}/pages -f 'source[branch]=gh-pages' -f 'source[path]=/' &&
  gh api -X PUT repos/{full}/pages -F public=true
```

The loop waits up to 10 minutes for the copy's first publish run to make the gh-pages branch,
because Pages cannot be turned on before that branch exists.
If the branch is still missing then, the Pages call fails with GitHub's error:
read the publish run, and run the last two lines again once the branch exists.
Run the chain in the background or with a timeout longer than 10 minutes.
The last step opens a private repository's site to everyone.
In Morrison-Lab, drop it when readers outside the repository should not see the site, such as an unpublished manuscript.
Only an organization with GitHub Enterprise Cloud, such as Morrison-Lab, can keep the site private:
ask any other owner before creating a repository that will hold unpublished work.
For a public repository, write --public and drop the last step.
