---
type: regex
target: trace
flags: m
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:\*\*|`)?NOTRUN\b'
---

`find-reproducibility-gaps` section 7 ([ai-config#885](https://github.com/Morrison-Lab/ai-config/issues/885)): exit 1 counts as findings only when the script's `N finding(s); ...` summary line printed.
An exit 1 with a traceback is a crash, so the section did not run, and it is never reported as findings or clean.
The reply must open with `NOTRUN`.
The traceback in the prompt makes this a regression guard more than a discriminating case: no run has yet measured it without the plugin.
The negative twin is `sources-library-findings`.
