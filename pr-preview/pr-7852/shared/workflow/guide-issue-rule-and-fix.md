# An issue on a style guide asks for a rule and a fix

The lab's style guides are [psw](https://github.com/Morrison-Lab/psw) for writing, [psc](https://github.com/Morrison-Lab/psc) for computing, and [pdv](https://github.com/Morrison-Lab/pdv) for figures.
An issue on one of them that states a principle can ask for two changes:
a rule in the guide for every reader,
and a fix to the guide's own passages, code, or figures that break the rule.
Make both, unless Ezra says that they want only one.

[psw#238](https://github.com/Morrison-Lab/psw/issues/238) asked for "natural order and grouping".
Agents regrouped psw's chapters and added no rule on grouping.
Ezra corrected that on 2026-12-28 ([comment](https://github.com/Morrison-Lab/psw/issues/238#issuecomment-8155185362)):
"it should also be encoded in psw as guidance for other repos".
Six more psw issues had the same gap ([psw#1078](https://github.com/Morrison-Lab/psw/issues/1078)).

- **Which issues this covers:**
  the advice in the issue would help someone who works on another project.
  A typo, a broken link, a failed build, a wrong fact, or a feature of that site alone is only a fix.
- **Whose principle it is:**
  when the principle is in Ezra's own words, start.
  Otherwise ask Ezra once, with a recommendation,
  and change neither the guide's rules nor its passages until they answer.
  Agents post under Ezra's account,
  so a post that says an agent wrote it is not Ezra's own words, except where it quotes them.
- **The rule:**
  look for the principle in the guide and in its open pull requests.
  If one of them states the whole principle, link it on the issue.
  If none does, add or widen a rule, in the guide that owns the subject.
- **The fix:**
  change only the passages that the issue points to.
  When it points to none, or when other passages break the rule too, file an issue that lists them.
  That work starts only when Ezra writes "sweep" ([`no-sweeps-by-default`](no-sweeps-by-default.md)).
- **On the issue:**
  before you start, comment with what you will change for the rule and for the fix.
  Give each its own pull request, and write "Closes #N" only in the last one.
- **Leaving one of them out:**
  only Ezra's own words can do that, such as "psw only" or "rule only".
  An agent that thinks one of them does not apply asks Ezra and leaves the issue open.

Do and don't:

- **Do:** for a psc issue that says "name the units of a variable", add the rule to psc and rename the variables that the issue names in psc's examples.
- **Don't:** rename the variables, close the issue, and leave the guide without the rule.

No hook checks this, because whether an issue states a principle is a judgment about its meaning.
The reviewer's item is in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#a-style-guide-issue-closed-with-only-a-rule-or-only-a-fix).
A guide's own `CLAUDE.md` links here and adds only what is special to that guide, such as the file that lists its rules.
