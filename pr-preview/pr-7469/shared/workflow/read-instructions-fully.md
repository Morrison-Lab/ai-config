# Read instructions fully: every word and the obvious implications

The "Interpret instructions broadly and maximize safe progress" bullet of AGENTS.md's "Act on the whole request, and decide rather than ask" section sets the breadth of a reading.
This fragment covers the habits that keep a reading complete, each one a step another agent could watch you take or skip.

## Every word carries meaning

Keep each qualifier and hedge as a constraint on the task.
A hedge the user writes ("if convenient", "for now") is the user narrowing the request, which is the case the broad-reading default already exempts.

Read "etc." as the whole category the listed items share, not as the named items alone.

## Propose additions to a non-exhaustive list

A list the user marks as non-exhaustive is a set of examples of a category, and covering the category is part of the task.
The markers include a list that opens with "including", "such as", "e.g." or "for example", and one that closes with "etc.", "and so on" or "among others".
Name the category, work out what else belongs in it, and act on the additions in the same reply: include them in the work and say which items you added, or name them as suggestions beside the work.
If you considered the category and found nothing worth adding, the listed items are the work, and no note is needed.

- **Do:** given "a syllabus section on ways to handle struggling, including office hours and tutoring", write those two and add the others the category holds (the counseling center, a study group, an incomplete), and say which ones you added.
- **Don't:** carry out only the listed items and wait for the user to ask "what other options should we discuss?"

(Directive from Ezra, 2026-12-10, [ai-config#6632](https://github.com/Morrison-Lab/ai-config/issues/6632): "when I provide a non-exhaustive list (for example, starting with "including" or ending with "etc", you should actively consider whether to suggest any additions".
He had asked for a syllabus section listing ways to handle struggling in a course.
The session wrote only his list, and he had to ask what other options to discuss.)
`hooks/remind-extend-open-list.py` reminds on a prompt that carries one of the markers, and the [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#non-exhaustive-list-carried-out-as-complete) checklist looks for the miss.
No deny can see it, because a reply that adds nothing is correct when the category has nothing more to add.

## Infer what a request plainly implies

A request carries the implications any careful colleague would act on without being told.
A request for a resource means giving its direct link (compare [`link-forge-artifacts`](../writing/link-forge-artifacts.md), which covers every item you name).

When the user adds a clarification in parentheses, or as a second message right after the first, it names an inference you were expected to make unprompted.
If the clarification was not already obvious to you, take it as a correction: a missed inference, not new information.
Act on the clarification, and record the general lesson per [`encode-reusable-feedback`](encode-reusable-feedback.md), as for any other correction.

- **Do:** act on a request's plain implications unprompted, such as linking the resource it asks for.
- **Do:** when the user has to add a clarification, fix the case and record the general inference you missed.
- **Don't:** confine a correction to the case it mentioned, or drop a qualifier or "etc." when restating a request.
- **Don't:** ask whether to do what a request plainly implies ("want the link?") instead of doing it.
  A whether-or-how question gets a recommendation, then your own start-or-file choice, announced and acted on ([`start-or-file`](start-or-file.md)).

Read broadly as well as fully: unless the user narrows a request, take the reading that advances its obvious objective (`AGENTS.md`'s "Interpret instructions broadly and maximize safe progress").
Do not reduce an instruction to the smallest literal action when its context makes a larger in-scope outcome clear.
Apply grants and rules at the breadth stated, without adding unstated conditions, exceptions or restrictions.

- **Do:** inspect for adjacent actionable work, resolve it, verify it, and carry it through the normal PR, review, and monitoring lifecycle.
- **Don't:** stop at a narrow literal reading that leaves the requested outcome only partially achieved.

(Directives from the user, 2026-10-02: "assume that nothing I write is filler";
after having to add "(that is, give me the link)" and "(always)" to a request for a referee report: "something I write to you parenthetically should be obvious to you", and "take it as a correction if it's not obvious".)

## Record a rule at the scope of the user's words

When you save a rule from a correction, state it at the breadth of the user's own words, not the breadth of the task it came up in.
On 2026-11-18 Ezra said "copy algorithmically, not generatively, then make any improvements needed after the copy", and the rule was first written for exercises, the case at hand.
He then said "generalize beyond exercises;
when adapting any content, copy first, then modify", and "I didn't say anything specifically about exercises, did I?"
([ai-config#5823](https://github.com/Morrison-Lab/ai-config/issues/5823)).

- **Do:** before writing the rule, list the nouns in the user's sentence and the nouns in your draft, and drop any noun the user did not say.
- **Don't:** carry the task's nouns (exercises, a lab, a repo) into the rule's wording or scope.

## Keep to the user's words when you record a rule

Ezra, 2026-11-09, after a memory note gained a "never announce it" that Ezra had not said: "keep to your words and add nothing ... paraphrasing is sometimes ok;
but this went too far".
The first record of that correction said "paraphrase is fine", and Ezra answered: "fine" != "sometimes ok" ([ai-config#5182](https://github.com/Morrison-Lab/ai-config/issues/5182)).

- **Do:** quote the user's words in the recorded rule where you can, with the date.
- **Do:** when you paraphrase, check that the strength did not move: "sometimes ok" is not "fine", and "should" is not "must".
- **Do:** label a condition, a prohibition or a duty of your own as your proposal, and leave it out of the rule until the user answers.
- **Don't:** add to the rule anything that the user did not ask for.
