Refused: this {what} on a `.bib` file is not tied to one entry.
A field line such as `year = {{2024}},` repeats across entries, so the edit can change the wrong work without an error.
Use the Edit tool with the entry's `@type{{key,` line in `old_string`.
It refuses text that is not unique.
Or name the key in the script: `sed -i '/@book{{evans2023,/,/^}}/ s/2024/2023/' references.bib`.
In Python, assert `text.count(old) == 1` with the key in `old`.
Then read `git diff` on the file: only the entry you meant may change.
If every entry should change, start the command with `{override}=1`, or put the line `# {override}=1` in the Python script,
and say why (shared/writing/citations.md).
