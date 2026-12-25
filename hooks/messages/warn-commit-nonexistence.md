[hook: warn-link-target-nonexistence] This post says a commit does not exist: "{sentence}".
Nothing earlier in this session asked the forge for that SHA.
A clone holds only the commits it fetched, so `git cat-file` and `git log --all` cannot show that a commit does not exist, and running both is still one measurement.
A pull request's merge commit, a force-pushed head and anything outside a shallow clone are missing locally and still real.
Ask the forge, with the full SHA when you have it:
    gh api repos/<owner>/<repo>/commits/<sha>
If you cannot, say what you looked at: "not in this clone".
See shared/workflow/verify-the-right-artifact.md, "A negative lookup cannot tell 'never existed' from 'no longer reachable'" (ai-config#3666).
