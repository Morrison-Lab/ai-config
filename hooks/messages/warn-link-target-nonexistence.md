[hook: warn-link-target-nonexistence] This post says a link target does not exist: "{sentence}".
No search of Git history for it appears earlier in this session.
The target can be defined in the repository that holds the link, or have been renamed or moved.
Search both repositories, the one with the link and the one it points at, in the current files and in history:
    git -C <repository> grep -n '<id>'
    git -C <repository> log --all --oneline -S '<id>'
Then say which repositories you searched.
A missing id at the target usually means the link should point somewhere else.
See shared/workflow/verify-the-right-artifact.md, "A link target is a lookup with two candidate holders" (ai-config#6560).
