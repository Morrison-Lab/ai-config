[hook: no-stale-body-file-post] Denied: `{path}` holds exactly the text that the last post from it sent in this session,
so this call would post that text again.
A Write that was refused ("File has not been read yet") leaves the old text in place,
and a post sent beside it publishes the old text (ai-config#7208, twice on 2026-12-23).
Give each post's body a new file name, and post it in the step after the Write succeeds.
The file is read before this command runs, so a command that rewrites it and posts it in the same step is denied too:
write it in one step and post in the next.
If the earlier post failed and this is its retry, or reposting the same text is intended, prefix `{override}` and say why.
See shared/coding/heredoc-backslash-collapse.md.
