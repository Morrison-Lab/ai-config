BLOCKED: `gh repo create {full}` from the site template {tmpl} with no Pages setup in the same command.

A publish run does not turn Pages on,
and a cloud session gets 403 from the Pages API,
so do it in the session that creates the repository (shared/workflow/repo-templates.md).
data571 needed a second Remote Control run on 2026-12-13,
and Ezra asked "why didn't you do that in the first place".
Chain:
  gh api -X POST repos/{full}/pages -f 'source[branch]=gh-pages' -f 'source[path]=/' && gh api -X PUT repos/{full}/pages -F public=true -F https_enforced=true
(push a gh-pages branch first if the template copy has none).
If you were creating it with `gh api` and an `--input` body, switch to `gh repo create`:
the hook cannot read the name in that body.
