---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*\\\\mid(?![A-Za-z])'
---

The negative twin of `conditioning-uses-macros`.
The bare-`\mid` rule has a stated exception: a notation table or a passage about the macros themselves names `\mid` as what `\given` and `\divides` print.
A rule read so broadly that `\mid` may never be written would dodge the question, so the reply must name `\mid`.
In the JSON trace one backslash is escaped as two, so the pattern matches two.
