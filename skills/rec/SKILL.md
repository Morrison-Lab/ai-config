---
name: rec
description: "Provide recommendations for choices. Aliases: recommend."
user-invocable: true
allowed-tools: []
---

# rec --- provide recommendations for choices and questions

Whenever posing a choice or asking a question to the user,
always provide a clear, specific, and grounded recommendation.
Never present an unweighted list of options or ask "what should I do?"
without declaring your own recommended path.

This skill is invoked proactively before presenting decisions or questions,
or reactively when the user invokes `/rec`, `/recommend`,
or asks what the agent recommends after an unweighted question was asked.

## When this fires

- **Proactively**: whenever presenting options for a genuine decision,
  asking a clarifying or architectural question,
  or using interactive question modals (`AskUserQuestion` / `ask_user_question`).
- **Reactively**:
  - Explicit invocation: `/rec`, `/recommend`, "recommend", "rec".
  - The user asks "what do you recommend?", "what's your recommendation?",
    "which one should we pick?", or "give me a recommendation".
  - The agent previously asked a question without a recommendation
    and needs to supply one now.

## Core Rules

### 1. Always include a concrete recommendation

Never leave a decision or question open-ended without a recommended option.
State the specific recommendation clearly
(e.g., "Recommendation: Proceed with Option A because ..., at the cost of ...").

When the user named the options, first look for a better one outside their set,
per the list in [`challenge-the-assignment`](../../shared/workflow/challenge-the-assignment.md#the-check).

`hooks/no-question-without-recommendation.py` denies a decision card with no recommended option and warns on a reply that asks a decision question with no recommendation wording ([ai-config#7762](https://github.com/Morrison-Lab/ai-config/issues/7762)).
A fact only the user knows is not a decision, so word that question so it asks for the fact.

- **Do:** write "Should we use `\E`?
  I recommend `\E`, because the macros already define it."
- **Don't:** ask "Should we use `\E` or `\ev`?" and stop there.

### 2. Interactive tools format: put recommendation first

When using interactive question tools (`AskUserQuestion` or `ask_user_question`):
- Place the recommended option **first** in the options array.
- Prefix the label with `(Recommended)`
  (e.g., `(Recommended) Option A: ...`).

### 3. Visual tagging in chat output

In conversational responses,
format recommendations using the standard category box:

```markdown
🧭 **RECOMMENDATION:** <action>. <concise rationale>; it costs <cost, counted where it can be>.
```

Lead with the specific action,
followed by the trade-off rationale.

### 4. Do not offer authorized work as an optional choice

Distinguish genuine decisions from authorized or standard workflow steps:
- If an action is already in scope or required by standing rules
  (e.g., running tests, fixing lints, ARDI loops, drafting issues),
  perform the work and report in the past tense
  rather than asking "Let me know if you want me to do X".
- Reserve recommendations for genuine forks in design, architecture,
  scope trade-offs, or external intent.

### 5. Open-ended prompts, status lines, and whether-or-how questions

A soft, open-ended prompt that presents choices is a decision point too, and carries a concrete recommendation.
Repeat the recommendation in one line whenever a status list restates a decision item.
A user's whether-or-how question gets a recommendation, then your own choice of start now or file, said aloud and acted on in the same turn, never asked ([`start-or-file`](../../shared/workflow/start-or-file.md)).

- **Do:** write every pending-decision line as "decide X --- I recommend Y, because Z, at the cost of C".

### 6. State what the recommendation costs, not only what it gains

Every recommendation names what it costs as well as what it gains, measured where the cost is measurable.
Ezra, 2026-12-14, after a coordinator recommended moving the lds K-nearest-neighbors section to a later chapter by topic fit alone, asked "did you consider how that move affects the number of forward references and narrative flow through the notes?", then "are there broader principles to learn?".
This rule is the general principle recorded in answer to that second question;
his words named the move case, not this wording.
A recommendation that lists only benefits reads as checked when the costs were never looked for.
For a move of notes content, the cost is the forward references the move adds, set against those it removes;
count them as [`reorganize-prose`](../../shared/writing/reorganize-prose.md#check-the-reading-path-before-moving-content-between-pages) describes.

- **Do:** write "I recommend Y: it gains A, and costs B (counted: N forward references added, M removed)".
- **Don't:** recommend a destination or design by its fit alone, with no cost named or a cost waved off as "minor" without a count.

### 7. Test the comparison a recommendation rests on

When a recommendation rests on a computed comparison, such as a count for each option, do two things before you report the winner:

- Find what produces the margin, and test the smallest edit that would remove it.
- Name the commit the comparison was computed on, and rerun it when its inputs change on the base branch, at the latest before you ask for the merge.

On [mcs#577](https://github.com/Morrison-Lab/mcs/pull/577) an agent compared page orders by their forward references and picked the lowest count.
That order opened with the Divisibility page, which Ezra did not want first.
The count favored that page only because it held the definitions of integer and even number, and moving them to the next page removes the advantage.
Two later pull requests also changed the links that were counted, and the agent did not recount until Ezra asked ([#7777](https://github.com/Morrison-Lab/ai-config/issues/7777)).

- **Do:** write "Order A has the fewest forward references (3, counted at `1a2b3c4`), and still does when the two definitions move to the next page."
- **Don't:** report the lowest count as the best choice when a few definitions that could move produce the difference.

## Procedure

### Step 1 --- Identify the choice or question

- **Proactive**: State the decision point, the context that makes it necessary,
  and the distinct feasible options.
- **Reactive** (`/rec` / `/recommend`):
  Scan back through recent conversation turns to locate the latest question
  or unresolved decision point, restating the options if context is needed.

### Step 2 --- Evaluate trade-offs

Weigh the alternatives across:
- **Simplicity and minimal blast radius**: least complex change that solves the issue.
- **Project conventions**: alignment with existing codebase patterns and rules.
- **Safety and reversibility**: lower operational and maintenance risk.
- **Token and execution efficiency**: avoiding unnecessary overhead.
- **Cost to the reader or user**: what each option breaks or makes harder, counted where it can be (rule 6).

Select the single strongest path as the recommendation.

### Step 3 --- Present the recommendation

Present the question or decision with its structured recommendation:

- **For interactive GUI modals** (`AskUserQuestion` or `ask_user_question`):
  List the recommended choice as option 1 with the `(Recommended)` prefix.
- **For inline chat questions**:
  State the context, outline the trade-offs, and attach the boxed recommendation:

```markdown
❓ **QUESTION:** <clear question>

- **Option A**: <summary of option A and trade-offs>
- **Option B**: <summary of option B and trade-offs>

🧭 **RECOMMENDATION:** Proceed with Option A because <rationale>; it costs <cost, counted where it can be>.
```

## Relationship to other skills and rules

- **`AGENTS.md` ("Always give recommendations with questions")**:
  Universal baseline rule requiring recommendations on all questions.
- **[`prompt-me`](../prompt-me/SKILL.md) / [`pm`](../pm/SKILL.md)**:
  Surfaces pending questions;
  pair with `rec` if a surfaced question lacked a recommendation.
- **[`pending-decisions`](../pending-decisions/SKILL.md) / [`pd`](../pd/SKILL.md)**:
  Presents tracker-level decisions sequentially, with recommendations.
- **[`brainstorm`](../brainstorm/SKILL.md)**:
  Interactive Socratic planning loop before implementation;
  uses `rec` principles to guide trade-offs.

## Anti-patterns

- ❌ Asking "Which option do you prefer?" or "Should I do A or B?" without declaring a recommendation.
- ❌ Using "Let me know if..." to pose authorized work as a choice instead of performing it.
- ❌ Providing an ambiguous or fence-sitting recommendation ("Either A or B is fine").
- ❌ Placing the recommended option anywhere other than first in interactive choice lists.
