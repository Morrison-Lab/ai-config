[hook: no-untracked-deferral] This comment puts a review finding off ("{words}") without saying which issue tracks it.

An optional or nit finding you decline for scope still needs its own issue (skills/ard/SKILL.md, ai-config#6966).
A link to the issue that blocks the change does not track the finding.

- Fixing it now is the default: most findings take a few lines.
- To put it off, file an issue for it first, then say so in the same paragraph: "Filed as [#123](https://github.com/<owner>/<repo>/issues/123)."
- If the finding is wrong, say why instead of calling it out of scope.

If the comment defers nothing, reword it, or rerun with `ALLOW_UNTRACKED_DEFERRAL='<reason, three words or more>'` in front of the command.
