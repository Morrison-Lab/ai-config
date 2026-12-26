[hook: no-unlinked-style-guide-citation] {what}.

Ezra, 2026-12-09 (ai-config#6579): "when you refer to the lab style guide in review comments, always hyperlink to the specific location in the style guide."

Link the section that states the rule, as `<site>/<page>.html#<id>`{suggest}.
A psc coding-style subfile renders inside `chapters/coding-style.html`, so its rules link as `https://morrison-lab.github.io/psc/chapters/coding-style.html#<id>`.
Read the id from the source heading, and make the claim the link text ("as [the lab style asks](...)").

Also check that an `lms` linter catches the violation you cite, name it in the comment, and add one in Morrison-Lab/psc `lms/` if none does (shared/workflow/cite-style-rules-in-review.md).
If the comment names a guide without citing one of its rules, put `ALLOW_UNLINKED_STYLE_CITATION=1` in front of the `gh` command and rerun it.
