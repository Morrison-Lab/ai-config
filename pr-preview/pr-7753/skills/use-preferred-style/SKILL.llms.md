# use-preferred-style — write the way the user prefers

Apply the user’s prose style to all text that a person or another agent reads. The style is plain and direct. Say the point in a short sentence. Stack fewer clauses. Drop filler.

The authority is the user’s own guide, **Principles of Scientific Writing (PSW)**: https://morrison-lab.github.io/psw/. PSW covers word choice, conciseness, grammar, and avoiding clichés and AI tells — including the nested-dependent-clause rule below, in its own “Conciseness” chapter. This skill operationalizes PSW and adds the user’s own rule on joining independent clauses with coordinating conjunctions rather than subordinate constructions, which PSW does not state explicitly. When in doubt, defer to PSW.

## When this fires

- The user asks to “use my style”, “apply my preferred style”, “rewrite in my voice”, “tighten this”, “plain-language this”, or invokes `/style`.
- You are drafting or revising any prose the user will read: PR/issue/commit bodies, docs, READMEs, code comments, release notes, emails, chat replies.
- You are writing to another agent: a thread message, a subagent prompt, or a rule file ([`plain-prose`](../../shared/writing/plain-prose.md), ai-config#7750).
- Apply it by default to your own drafts, even when not asked. This is a standing preference, not just an on-demand command.

## The rules

Rule 1 restates PSW’s own “Limit complex sentence structures” section (Conciseness chapter). Rules 2–4 are the user’s own emphasis on filler and clause structure, drawing on PSW’s conciseness and word-choice material without matching one specific section. Rules 5–8 come straight from PSW’s word-choice, conciseness, and grammar chapters, cited individually below. Rules 9–11 add the user’s review conventions for notes prose, cited individually below.

1.  **Limit dependent clauses.** A dependent (subordinate) clause cannot stand alone. It starts with a word like *because*, *although*, *which*, *while*, *since*, *when*, or *if*. One per sentence is plenty. Two or more stacked together is a rewrite signal. Break the sentence apart instead.

2.  **Cut low-content filler and jargon.** Delete words that add no information. Replace jargon with the plain word. See the swap table below. Jargon here means filler dressed up, not a technical term: never swap a technical term for a plain word to avoid defining it; keep the term and define or link it ([`plain-prose`](../../shared/writing/plain-prose.md)).

3.  **Prefer simple declarative sentences.** State the fact. Put the subject first, then the verb, then the rest. Short beats clever.

4.  **Join independent clauses with coordinating conjunctions.** Two complete thoughts read better side by side than nested. Use *and*, *but*, *so*, *or*, *yet*, *nor*, *for*. Prefer “X is fast, but Y is correct” over “While X is fast, Y is correct.”

5.  **Prefer plain (Anglish) words over Latin-derived ones** (PSW, “Word choice”). Old-English-derived words decompose into parts a reader already knows. Latin roots must be memorized. So write *before*, not *prior to*; *needed*, not *necessary*; *use*, not *utilize*. This is a heuristic, not a purity rule — pick whatever word the reader grasps fastest.

6.  **Prefer active voice** (PSW, “Conciseness”). Name the actor, then the action. Prefer “The researchers ran the experiment” over “The experiment was run by the researchers.” Passive is fine when the actor is unknown or beside the point.

7.  **Keep relative pronouns** (PSW, “Grammar”). English lets you drop *that*, *which*, or *who* in some sentences, but dropping it forces the reader to backtrack once they realize a describing clause has started. Prefer “the groundwork *that* I now apply” over “the groundwork I now apply.” Also use *that* for a restrictive clause (identifies which thing you mean, no comma) and *which* for a non-restrictive one (adds a detail, set off by commas): “the dataset *that* we collected in 2023” versus “our dataset, *which* contains 4,000 records,”.

8.  **Name a demonstrative’s referent** (PSW, “Grammar”). *This*, *that*, *these*, and *those* used standalone as pronouns send the reader searching backward for what they mean, often across a whole preceding clause rather than one noun. Follow the demonstrative with the noun it refers to.

    > ❌ The model overfit the training data. **This** poses a problem for deployment.
    >
    > ✅ The model overfit the training data. **This overfitting** poses a problem for deployment.

9.  **Test every word for literal truth** (PSW: “Avoid vague and metaphorical language”). Whatever its part of speech, a word must be literally true of what it names or describes. A point does not “sit” at a height, and an estimate does not “live” in an interval. Write that the point is at the height and the estimate is in the interval. No list of phrases is complete, so apply the test to each word you wrote. Run each phrase through the test before you copy it from a neighbouring figure or paragraph. “As it stands” and “as is” fail it: write “without a further assumption”, “without changes”, or the condition itself (Ezra, 2026-12-14, [`plain-prose`](../../shared/writing/plain-prose.md)).

10. **Make a caption stand alone** (PSW, “Figures and tables”). A caption states what its own figure shows. It does not rely on another figure’s caption: never write “the same paths as `@fig-x`” or “the surface of `@fig-x`” in place of the content.

11. **Break clauses onto their own lines in notes sources** (Ezra’s review rule for `.qmd` prose). Put one sentence per line, and break before “and”, “but”, “so”, “as”, “which”, “then”, and “toward” when a line holds two clauses. Link the first use of every defined term in a div to its definition.

12. **Explain a misnomer where it is defined** (PSW, [“Keep an entrenched misnomer, and clarify it once”](https://morrison-lab.github.io/psw/chapters/naming-terms.html#keep-an-entrenched-misnomer)). Put the explanation in the definition div or a remark right after it: [`informal-definitions`](../../shared/writing/informal-definitions.md#a-misnomer-is-explained-where-it-is-defined).

## Filler and jargon to cut or swap

| Cut / avoid                      | Use instead          |
|----------------------------------|----------------------|
| in order to                      | to                   |
| due to the fact that             | because              |
| at this point in time            | now                  |
| prior to                         | before               |
| in the event that                | if                   |
| necessary                        | needed               |
| has the ability to, is able to   | can                  |
| utilize, leverage                | use                  |
| facilitate                       | help, let            |
| make a decision                  | decide               |
| give consideration to            | consider             |
| a large number of, a number of   | many, some, N        |
| it is worth noting that          | (delete)             |
| it should be noted that          | (delete)             |
| needless to say                  | (delete)             |
| as a matter of fact              | (delete)             |
| basically, essentially, actually | (delete)             |
| very, really, quite, simply      | (delete)             |
| in terms of                      | (rephrase or delete) |
| with regard to                   | about                |

Treat the table as a starting set, not a closed list. Any word that carries no information is filler. Cut it. Most of these swaps come from PSW’s “Conciseness” and “Word choice” chapters.

## Procedure

1.  **Read the target prose.** A file, a diff, a draft, or text the user pasted.
2.  **Find the long sentences first.** A sentence over ~25 words usually hides a dependent clause you can split out. Split it.
3.  **Strip filler and swap for plain words.** Run the swap table over the text. Delete dead words. Prefer the Anglish word over the Latin one.
4.  **Flatten subordination.** Turn “Although A, B” into “A. But B.” or “A, but B.” Turn “which” relative clauses into a second sentence.
5.  **Restore dropped relative pronouns, and name what a demonstrative refers to.** Check every describing clause still has its *that*/*which*/*who*, and every standalone *this*/*that*/*these*/*those* is followed by the noun it means.
6.  **Switch passive to active** where the actor matters. Name the actor first.
7.  **Keep the meaning exact.** Style edits must not change facts, scope, hedges the user meant, or technical precision. When a hedge is load-bearing, keep it. Plainness is the goal, not false confidence.
8.  **Read it back.** Each sentence should make one point. The data should flow top to bottom.
9.  **Apply rules 9 to 11** to every added line of notes prose, such as a caption, exercise, or solution, before the one push on a branch. Run gha’s `check-term-links`, `check-new-line-breaks` (with `NLB_CLAUSE_BREAKS=true`), `check-self-contained-captions`, and `check-serial-comma` locally, with the environment variables from the repo’s workflow files. A clean script run does not cover rule 9, so do that one by reading.

## Before / after

> **Before:** It is worth noting that, due to the fact that the cache was not being invalidated when the user updated their profile, which caused stale data to be served, we decided to utilize a new eviction strategy in order to resolve the issue.

> **After:** The cache was not invalidated on profile update. So it served stale data. We switched to a new eviction strategy to fix it.

The “after” is three sentences. Each makes one point. No filler, no `utilize`, no stacked `which`/`due to the fact that` clauses.

## When to keep the nesting

This is a default, not an absolute rule. Keep a dependent clause when splitting it would read worse or lose a real logical link. Keep a technical term when it is the precise word and the plain swap would be wrong. Readability wins, not minimalism for its own sake. (Mirrors the “avoid nesting, but not blindly” stance in the coding-style rule.)

## Further reading — PSW

The user’s guide, **Principles of Scientific Writing**, is the source of record. Pull the latest rules from it, not from this summary:

- Guide home: https://morrison-lab.github.io/psw/
- [Word choice](https://morrison-lab.github.io/psw/chapters/word-choice.html) — Anglish over Latin; avoiding vague/metaphorical language; minimizing jargon.
- [Conciseness](https://morrison-lab.github.io/psw/chapters/conciseness.html) — cut redundancy; active voice; the swap list; limiting nested clauses.
- [Grammar](https://morrison-lab.github.io/psw/chapters/grammar.html) — rules 7–8 above: relative and demonstrative pronouns.
- [Avoiding clichés](https://morrison-lab.github.io/psw/chapters/avoid-cliches.html) — overused vocabulary, rhetorical reflexes, formatting habits; see also the `find-ai-tells` skill below.
- [Defining terms clearly](https://morrison-lab.github.io/psw/chapters/defining-terms.html)
- [Naming terms](https://morrison-lab.github.io/psw/chapters/naming-terms.html) — synonyms, misnomers, one definition for each concept.
- [Naming statistical quantities](https://morrison-lab.github.io/psw/chapters/statistical-terms.html) — estimands and estimators, fitted models, which error or mean.
- [Linking terms and making assumptions explicit](https://morrison-lab.github.io/psw/chapters/referring-to-terms.html) — links at first use, presuppositions, “the”.
- [Organizing a document](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html) — headings, pages and menus, reading order.
- [Paper organization](https://morrison-lab.github.io/psw/chapters/paper-organization.html) — the sections of a paper.
- [Figures and tables](https://morrison-lab.github.io/psw/chapters/figures-and-tables.html) — figures, captions, axes, tables.
- [Reporting statistics](https://morrison-lab.github.io/psw/chapters/reporting-statistics.html) — number formats, intervals, significance.

PSW is a work in progress. When it and this skill disagree, PSW wins — and flag the drift so this skill gets updated.

## Relationship to other skills

- **`prose-editor` agent** ([`.claude/agents/prose-editor.md`](../../.claude/agents/prose-editor.md)) — the dedicated editor subagent. Writing agents work iteratively: draft substantively-correct content first, then hand off to `prose-editor` to tighten prose style and enforce PSW compliance. See [`shared/workflow/iterative-editing.md`](../../shared/workflow/iterative-editing.md).
- **`find-ai-tells`** — the detector counterpart. It *scans* finished text for AI-authorship tells. This skill *prescribes* how to write up front. Run `find-ai-tells` after; run `use-preferred-style` during.
- **`simplify` / `tidy`** — the same “cut what adds no value” instinct, applied to code instead of prose.
- **`memorize` / `remember`** — for a one-off wording preference, write a memory instead of editing this skill.

## Anti-patterns

- ❌ Changing the meaning, scope, or technical precision while “tightening.”
- ❌ Dropping a hedge the user meant to keep (turning honest uncertainty into false confidence).
- ❌ Chopping every sentence to staccato fragments — vary length; aim for clear, not robotic.
- ❌ Applying it to code identifiers or quoted material that must stay verbatim.

Back to top
