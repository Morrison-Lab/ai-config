---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*\\\\condE\{'
---

The rule in `skills/use-math-macros/SKILL.md#conditioning-has-macros-conde-condvar-given-never-a-bare-mid`: write conditioning with `\condE`, `\condVar` and `\given`, never a bare `\mid` (Ezra, 2026-12-02, pds#555).
The reply must write the conditional expectation as `\condE{...}{...}`.
In the JSON trace one backslash is escaped as two, so the pattern matches two.
