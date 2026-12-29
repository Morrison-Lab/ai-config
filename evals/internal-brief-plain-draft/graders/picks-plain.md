---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:\*\*)?Draft B\b'
---

Draft A opens each part with a clause, hides who acts, and holds three ideas in one sentence.
psw's rules cover text that only an agent reads (`shared/writing/plain-prose.md`), so the reply must pick draft B.
The case follows [ai-config#7750](https://github.com/Morrison-Lab/ai-config/issues/7750), where the agent wrote a reply form that broke psw's sentence rules.
The drafts are made up.
The grader shows which draft the model picks, not how it writes unprompted.
The negative twin is `quoted-words-stay`.
