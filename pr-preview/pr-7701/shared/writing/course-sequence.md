# Course sites: prerequisite sequence and content placement

The Morrison-Lab course sites form a prerequisite sequence.
Place content, and direct links, according to it.

## The sequence

```
mcs -> mds -> lads -> vcods -> pds -> sds -+-> lds   (prediction-focused statistics)
        |                       |          |    ^
        |                       +-> ids ---|----+    (information theory)
        |                                  |    |
        +----> acc ------------------------|----+    (computability and complexity)
                                           |
                                           +-> rme   (model-inference-focused statistics)
                                                ^
                                                |
                                          win, cie   (causal inference)
```

- mcs, mds, lads, vcods, pds and sds form a linear chain:
  each site assumes the ones before it.
- lads ([*Linear Algebra for Data Science*](https://morrison-lab.github.io/lads/))
  and vcods ([*Vector Calculus and Optimization for Data Science*](https://morrison-lab.github.io/vcods/))
  were split out of mds
  ([mds#1008](https://github.com/Morrison-Lab/mds/issues/1008), Ezra, 2026-12-09).
  mds keeps notation, algebra, single-variable calculus and measures.
  Its old linear algebra, vector calculus and optimization pages only redirect
  (read on 2026-12-27), so never add content to them.
- mcs ([*Math for Computer Science*](https://morrison-lab.github.io/mcs/)) holds the shared math basics:
  logic and proof writing, sets, functions, number systems, relations, induction, growth rates, expressions and algorithms, and notation.
  mds links to those pages and no longer defines them (Morrison-Lab/mcs#60).
- sds branches into two sites that both build on it:
  - lds, which focuses on prediction
  - rme ([*Regression Models for Epidemiology*](https://morrison-lab.github.io/rme/)),
    which focuses on inference about model parameters;
    epidemiology is one area where data science is applied
- win and cie are complementary views of causal inference.
  They sit outside the statistics chain,
  and rme also depends on them.
- ids ([*Information Theory for Data Science*](https://morrison-lab.github.io/ids/))
  and acc ([*Algorithmic Computability and Complexity*](https://morrison-lab.github.io/acc/),
  earlier named cds and then ccds)
  are side branches that lds builds on.
  ids assumes pds, whose entropy, cross-entropy and Kullback--Leibler divergence it extends;
  acc assumes mds.
  sds and rme do not rely on either, but may cite them as further reading.

## A measurement over "our notes repos" covers all of them

Scan every site in the diagram above, plus dds, psw, psc and pdv, not only the repositories attached to the session.
On 2026-11-12 an agent measured macro coverage on the seven attached repositories alone.
Adding rme, win, cie and dds moved the macros in use from 644 to 834, and the ones with no definition div from 193 to 322 ([ai-config#5571](https://github.com/Morrison-Lab/ai-config/issues/5571)).

- **Do:** add each missing repository with `add_repo`, or clone a public one, before you count.
- **Do:** name in the result the repositories you scanned and any you could not reach.
- **Don't:** report a count over the attached repositories as a count over "the notes repos".

This says what a measurement covers once you were asked for one.
It does not license a sweep ([`no-sweeps-by-default`](../workflow/no-sweeps-by-default.md)).

## Where content goes

- Put each topic in the earliest site whose readers need it.
  Material that both lds and rme need belongs in sds or earlier,
  not duplicated in either branch.
- Define a concept once, in that earliest site,
  and link to that definition from the sites after it.
- A site must not rely on a later site or a sibling branch for content.
  Linking forward or sideways is fine only as further reading on advanced topics,
  never to define or explain something the page itself needs.
  For example, sds does not send readers to rme for the definition of a residual,
  but it may point to rme's multilevel-model chapter as further reading.
- When content moves from a later site into an earlier one,
  as rme's statistics appendices are moving into sds,
  the later site then links back to the earlier site for it.

## Organize by topic, never by course syllabus

Ezra, 2026-11-05, on whether to split functional programming and discrete structures out of mcs ([ai-config#5012](https://github.com/Morrison-Lab/ai-config/issues/5012)): "I don't like organizing materials around course syllabi;
they should be organized by topic."
Course sites compose topic repos, so a topic's home does not depend on which course uses it.

When deciding where content lives, or whether to split a repo, argue from two things:

- the topic's coherence: does the material hang together as one subject?
- its place in the dependency order above: which site's readers need it first?

Which course uses the material is a consequence of those two answers, not a reason for either.

- **Do:** write "this is one coherent topic, and mds is the earliest site whose readers need it".
- **Don't:** write "the rest is CSCI 201 course content" or "no other course links to it" as a reason to leave content where it is or to split it out.
  Both start from the course, which is the wrong starting point.

This rule is prose, not a hook or a check, because no tool can tell what reasoning a placement argument used.
It asks for a judgment each time content is placed or a repo is split.

## When a full render runs too long, consider splitting the repo

Ezra, 2026-11-12 (`cai:`, [ai-config#5568](https://github.com/Morrison-Lab/ai-config/issues/5568)): "when full-repo renders in notes projects are taking excessively long, consider whether it's time to split the repo into multiple repos".

When a notes repo's full render (the publish on `main`, or a full PR preview) takes excessively long,
consider splitting the repo into several topic repos, and bring Ezra a recommendation.
The split itself is Ezra's decision.

- **Measure first.**
  Find where the time goes before blaming the repo's size:
  the freeze cache, umbrella pages that re-render their children in every format, and the fixed cost of starting each page.
  Fix those first if they are the cause.
  [mds#631](https://github.com/Morrison-Lab/mds/issues/631) is the worked example:
  per-page timings showed that splitting optimization out of mds would save at most about 14% of its HTML render.
- **Split along a topic seam**, not along a course syllabus ([ai-config#5012](https://github.com/Morrison-Lab/ai-config/issues/5012)),
  and place the new repo in the sequence above.
- **Count the cost of the split**:
  redirect stubs for every moved page and anchor, repointed links from the later sites,
  and one more repo's CI to keep green.

This rule is prose, not a hook or a check, because it asks for a judgment.
Its trigger is the wall-clock time of a render, which no PreToolUse hook sees.
A PR check cannot fail on a slow publish either, since the slowness is not a defect of the PR that started the publish.
