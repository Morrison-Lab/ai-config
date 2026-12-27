# Scan prose for AI tells

Write plainly up front, then **scan the draft for AI tells before sending**, and scan other people's prose the same way in review.

psw holds the catalog: [Avoiding clichés](https://morrison-lab.github.io/psw/chapters/avoid-cliches.html).
Read these sections of it:

- [Overused vocabulary](https://morrison-lab.github.io/psw/chapters/avoid-cliches.html#overused-vocabulary), with plainer replacements.
- [Rhetorical reflexes](https://morrison-lab.github.io/psw/chapters/avoid-cliches.html#rhetorical-reflexes), such as the "not just X, but Y" antithesis.
- [Clichéd sentence shapes](https://morrison-lab.github.io/psw/chapters/avoid-cliches.html#clichéd-sentence-shapes), with fixes and a worked example.
- [Formatting habits](https://morrison-lab.github.io/psw/chapters/avoid-cliches.html#formatting-habits), such as em-dash overuse and bold-leading bullets.
- [Tone](https://morrison-lab.github.io/psw/chapters/avoid-cliches.html#tone), such as promotional language and vague universals.
- [How to use this list](https://morrison-lab.github.io/psw/chapters/avoid-cliches.html#how-to-use-this-list): judge the cluster, not one match, and ban no word outright.

gha's `check-ai-tells` scans for the patterns a program can detect.
Add a new pattern to psw's chapter, and only what psw lacks, such as its search command or threshold, to this file.
This file holds only what an agent needs in addition.

## When to scan

- **Your own drafts:** scan every PR or issue description, commit body, README, doc or vignette passage, and long answer meant as deliverable prose before you present it.
- **Someone else's prose:** scan the prose of a PR diff or a doc change in review, and flag each tell you find.
  Do not wave a plausible-sounding paragraph through unchecked.
- **Vague attributions**, such as "instructors often observe" or "studies show", also break [`no-vague-attribution`](no-vague-attribution.md).

## Cues and measures

These patterns add to psw's catalog, with search commands and thresholds:

- **Formulaic openers:** a declarative sentence fronted by one of four shapes.
  An underspecified reference: a bare demonstrative ("This is", "That is",
  "These are", "Those are") or "The one that".
  A fronted wh-clause: "Who", "What", "Where", "When", "Why", "How", "Which",
  "Whose" ("What makes it work is the lease", "Why that matters is the cost").
  A partitive quantifier ("Some of the", "Many of the", "All of the",
  "None of the").
  A fronted subordinate clause or preposition ("While", "Although", "Despite",
  "Because", "Since"), which creates a fronted nested clause before the reader
  knows the subject or main claim.
  The underspecified reference narrows two rules that already exist.
  [`use-preferred-style`](../../skills/use-preferred-style/SKILL.md) rule 8 and
  [`ambiguous-reference`](ambiguous-reference.md) both govern a demonstrative
  anywhere in a sentence, and ask whether its referent is named.
  What this adds is **position and count** --- sentence-initial, tallied per
  page --- plus the wh-word, partitive, and fronted subordinator shapes neither
  covers.
  Fronted concessive and conditional clauses bury the core claim;
  see [`plain-prose`](plain-prose.md)'s subordinate-clause rule and conciseness
  principles.
  Cue: split on sentence-final punctuation before matching.
  A line-start grep sees only the sentences that happen to begin a line, and
  this repo wraps prose at clause boundaries:
  `tr '.!?' '\n' < FILE | grep -icE "^ *(this|that|these|those|the one that|who|what|where|when|why|how|which|whose|while|although|despite) "`.
  Fix: name the noun the demonstrative stands for (-> "The clean verdict is
  the trigger").
  Front the subject and drop the copula (-> "The lease makes it work").
  Cut "of the", or give the count (-> "Many checks fail", "Four of the nine
  checks fail").
  State the main assertion first, then qualify it, or split into two sentences.
- **Disclaimer openers:** "Note that..." and "It is important to remember that...".
  Fix: delete the opener and state the point.
- **Cleft sentences and stock words:** unnecessary copulas, stock metaphors, and
  contrastive closes used as reflexes.
  A contrastive close used as the default end of a claim ("rather than",
  "not the same as") --- the quiet sibling of psw's "not just X, but Y" antithesis.
  Unnecessary copula and cleft structures: "is what", "is where", "is when",
  "is how" ("the lease is what stops" -> "the lease stops"; "this is where
  the check runs" -> "the check runs here").
  Metaphor cliches and sports jargon: "the whole of it" (-> "all of it",
  "the entirety"), "own-goal" (sports jargon for self-inflicted error),
  "dropped the ball" (-> say what was not done),
  "load-bearing" (architectural metaphor for "essential").
  Overused verbs: "carries"/"carry" standing in for a specific verb, and
  "tells"/"doesn't tell"/"does not tell" standing in for a plain verb of report.
  Mid-phrase conjunctive ticks: inserting ", however, " or ", therefore, "
  mid-clause where a direct sentence or cleaner connector works better.
  Indirect questions as noun phrases: "about what" where a concrete noun fits
  (-> "disagreed on the requirements", not "disagreed about what was needed").
  Cue: count them per page, since each is ordinary English at one or two hits
  and a verbal tic at ten ---
  `grep -ioE "rather than|not the same as|load-bearing|carr(y|ies)|\btells\b|does(n't| not) tell|the whole of it|own-goal|dropp?(ed|ing)? the ball|is (what|where|when|how)|\babout what\b|\bthings?\b|, however," FILE | wc -l`.
  The pattern also counts "thing", which psw's [Say which thing](https://morrison-lab.github.io/psw/chapters/word-choice.html#say-which-thing) section covers.
  Fix: state the claim positively, and keep one contrast per paragraph at most.
  Say what a thing **is**, not what it is not (-> "the lease compares against
  your remote-tracking ref", not "a lease is not the same as a force").
  Use the plain verb (-> has, includes, states, sets, shows, omits).
  Say what a part does directly without a copula cleft (-> "the lease stops
  a background fetch clobbering a peer's commit").
  Drop mid-phrase conjunctives or start with "Yet" or "Still".
  Replace "about what" with the concrete noun or subject.
- **Thin punctuation:** long sentences glued together with "and", while commas,
  semicolons, colons, and parentheses stay rarer than a human writer's.
  The Economist measured this in August 2026 ("How to spot AI writing").
  Its corpus ran to 55,940 sentences and 1.2 million words:
  the Economist's own copy, ChatGPT, Claude, Gemini, and Grok versions of
  those articles, journalism from CNN, the New York Times, and the Washington
  Post, and excerpts from novels published between 1950 and 2022.
  Sparse punctuation beat the em-dash as a marker, and only Claude used
  em-dashes more often than the human writers did.
  So read the em-dash bullet of psw's [Formatting habits](https://morrison-lab.github.io/psw/chapters/avoid-cliches.html#formatting-habits) section as model-specific, not universal.
  Re-check that finding before relying on it: a model release can overturn
  which model over-punctuates
  (see [`timestamp-volatile-claims`](timestamp-volatile-claims.md)).
  Cue: count semicolons, colons, and parentheses per 1,000 words, and count
  "and" against them.
  Fix: break the run-on at the "and", and punctuate the parts.
- **Convoluted sentences:** clause nesting deep enough that the reader holds
  the subject open across two or more embedded clauses.
  Cue: the ~25-word bar
  [`use-preferred-style`](../../skills/use-preferred-style/SKILL.md) step 2
  already sets, or three or more commas plus a subordinator ("which", "whose",
  "because", "while", "so that").
  Fix: split the sentence, per
  [`plain-prose`](plain-prose.md)'s subordinate-clause rule.
  Repeat the shared subject in the second half.
  On measuring it algorithmically: readability formulas score word and sentence
  length only.
  Flesch-Kincaid grade level (Kincaid et al. 1975) and Gunning fog
  (Gunning 1952) therefore proxy nesting instead of measuring it.
  Parse-tree depth measures the nesting itself --- Yngve depth (Yngve 1960), or
  a plain count of embedded clauses.
  A dependency parser's mean dependency distance (Liu 2008) measures
  head-to-dependent span instead, which is a working-memory proxy that
  correlates with nesting without being the same quantity.
  A flat coordinated list inflates it at zero nesting depth.
  Deterministic candidate scanning: `scripts/check-sentence-complexity.py`
  computes sentence word count, clause/subordinator nesting, Automated
  Readability Index (ARI), Coleman-Liau, and paragraph burstiness.

When you act on a match:

- **Do:** judge a lexical tell over the whole page before cutting any single
  instance of it, since one hit is ordinary English.
- **Do:** split an over-nested sentence even when it is the only one on the
  page --- nesting is a defect per sentence, not a density signal.
- **Don't:** reword one instance into a worse sentence to clear a grep.
- **Don't:** read ~25 words as a limit --- it is a cue to reread, and one clear
  40-word sentence beats two awkward 20-word ones.
