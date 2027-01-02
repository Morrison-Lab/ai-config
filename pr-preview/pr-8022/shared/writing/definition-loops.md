# Resolve a loop of definitions by fixing the definitions

A loop of definitions is two or more definitions, on one site or on several, whose links lead back to where they started.
A reader who follows the links never reaches a definition that stands on its own.
It is a [circular definition](https://morrison-lab.github.io/psw/chapters/defining-terms.html#common-pitfalls-to-avoid), which psw rules out, spread over several definitions.
This page holds the steps for fixing one in the notes sites.

Ezra, 2027-01-01:
"don't use external links to avoid loops; solve them properly".
Hiding one link passes the check and leaves the reader with the same problem.

## Find the loop

- Within a site, gha's [`check-dependency-graph`](https://morrison-lab.github.io/gha/reference/check-dependency-graph.html) prints each loop that it finds.
- Across sites, the same workflow reads every site's published `dependency-graph.json`.

Open every definition in the loop, and write down which word carries each link.

## Resolve it

Take the first step that fits:

1. **The link names the wrong definition.**
   Search the sites in [course order](course-sequence.md#the-sequence) for the term, in its noun and verb forms.
   Link the definition on the earliest site that has one.
2. **The term is needed earlier than it is defined.**
   Write its definition on the earliest site that needs it, or move it there, and link that one.
   Keep the old id working when you move a definition.
3. **Each definition is stated through the other.**
   Choose the one that can be stated from terms already defined, and restate it that way.
   Put the relation between the two terms in a remark or a result after both definitions.
4. **A general definition lists its special cases.**
   Define the general term from its prerequisites, and state the special cases after it.
5. **The link sits in an example, a remark or a further-reading note inside the definition div.**
   Move that text to its own div after both definitions, with its link.

When none of the steps fits, tell Ezra which definitions are in the loop and what each one needs from the other.

Then build the graph again, and check that the loop is gone and that no new one appeared.
Compare a definition that you restate or write with [published ones](informal-definitions.md#compare-each-definition-with-published-ones-and-record-the-comparison).

## Ways that only hide the loop

- Pointing the link at Wiktionary, Wikipedia or another outside page.
- Removing the link, or swapping the term for a plain word.
- Adding a `check-term-links: allow` or `dropped-crossref-ok:` marker.
- Calling the word ordinary English without looking for its definition, even when an issue says that it is ordinary.

## Example

The sds definition of a covariate used the word "predict", linked to the lds definition of a predicted value, which led back to the covariate.

- **Do:** link "predict" to `@pds:def-prediction`, since pds comes before sds and already defines a prediction ([sds#878](https://github.com/Morrison-Lab/sds/pull/878)).
- **Don't:** link "predict" to Wiktionary and call it an ordinary word ([sds#877](https://github.com/Morrison-Lab/sds/pull/877), closed unmerged).
