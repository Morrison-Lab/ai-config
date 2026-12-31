# Rules broken while loaded: length, position, and what to do about it

Read this before reordering `CLAUDE.md`, or before answering a broken rule with more text in it.
It is the audit that [ai-config#2051](https://github.com/Morrison-Lab/ai-config/issues/2051) asked for, run on 2026-12-30.
[`claude-code-context-pools`](claude-code-context-pools.md) covers the other cost of length, the tokens.

## What is known about length

Anthropic's docs set a target of "under 200 lines per CLAUDE.md file", because "longer files consume more context and reduce adherence" ([memory docs](https://code.claude.com/docs/en/memory), read 2026-12-30).
At commit `5531b004`, from that day, `CLAUDE.md` had 1,412 lines (`wc -l`), about seven times the target.
`scripts/check-context-closure.py` counted 94,730 characters there, leaving out what the CLI strips, and it gates that number.
It does not measure whether rules are followed, so a file that passes the gate can still be too long to follow well.

## What our own records show

The audit searched the 3,427 issues filed here up to 2026-12-30 for a rule that was loaded, or already written down, and still broken.
It found 31.

**They show no clear effect of position in the file.**
For 19 of the 31, the rule had its own section in `CLAUDE.md` on the day the issue was filed.
By quarter of the file, top to bottom, those sections fell 4, 4, 4 and 7.
The file's sections are not spread evenly: at `5531b004` the quarters held 42, 32, 50 and 33 of them, so chance alone would give about 5, 4, 6 and 4.
The last quarter has more than its share, but a chance result of 7 or more there comes up about one time in twelve, so 19 cases cannot settle it.

**None of the 31 names length or position as the cause.**
A keyword search of the issue bodies found neither.
The causes they do name are these:

| cause the issue names | examples |
| --- | --- |
| The rule is read at one moment and broken at another | [#907](https://github.com/Morrison-Lab/ai-config/issues/907), [#1533](https://github.com/Morrison-Lab/ai-config/issues/1533), [#3392](https://github.com/Morrison-Lab/ai-config/issues/3392), [#3697](https://github.com/Morrison-Lab/ai-config/issues/3697), [#4528](https://github.com/Morrison-Lab/ai-config/issues/4528) |
| The rule's wording did not look like it covered the case | [#2357](https://github.com/Morrison-Lab/ai-config/issues/2357), [#3006](https://github.com/Morrison-Lab/ai-config/issues/3006), [#3121](https://github.com/Morrison-Lab/ai-config/issues/3121), [#3562](https://github.com/Morrison-Lab/ai-config/issues/3562), [#4046](https://github.com/Morrison-Lab/ai-config/issues/4046) |
| A tool, guard or brief pointed the other way | [#1439](https://github.com/Morrison-Lab/ai-config/issues/1439), [#1705](https://github.com/Morrison-Lab/ai-config/issues/1705), [#1800](https://github.com/Morrison-Lab/ai-config/issues/1800) |

**A freshly read rule was broken too.**
In [#2594](https://github.com/Morrison-Lab/ai-config/issues/2594) a session broke a rule seven times after writing it that same day.
In [#3330](https://github.com/Morrison-Lab/ai-config/issues/3330) the rule had just been read.

## What the records cannot show

- A rule that was ignored without anyone noticing leaves no issue, and that is the failure the length claim is about.
  So these records neither confirm nor refute it, and Anthropic's statement is the better evidence.
- The causes are the filing session's own account, not a test.
- They cannot show a change over time, because the hooks and the filing habits changed too.

## What was decided

- **Order:** leave it alone.
  The records do not show that moving a rule up would help.
- **Length:** keep moving text out of `CLAUDE.md`, for adherence as well as for tokens.
  [#6821](https://github.com/Morrison-Lab/ai-config/issues/6821) tracks that, including which summaries stay loaded.
- **A repeated break:** change what happens at the moment of the break, rather than the text.

## Do / Don't

- **Do:** when a loaded rule was broken, first ask which row of the table fits.
  A rule read at the wrong moment needs a hook, or a step in the skill that runs at that moment.
  A rule that did not look relevant needs its scope reworded.
  A tool that pointed the other way needs fixing itself.
- **Do:** give a new `CLAUDE.md` rule one or two sentences and a link.
- **Don't:** answer a broken rule by restating it, adding emphasis, or moving it to the top of the file.
- **Don't:** read a pass from `check-context-closure.py` as evidence that the file is short enough to be followed.
