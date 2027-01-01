[hook: no-procedure-only-in-memory] This project-memory write keeps a command to run
and names no skill that holds it.
Only this project reads its memory,
so the next session that starts the same task elsewhere works the step out again
(shared/workflow/write-know-how-into-skills.md).
Ezra, 2026-12-03: "every time you or any agent figures out how to do something,
they must immediately must write it into at least one skill".

Write the step into the skill a later session loads for that task
(push, ardi, steward, or the repository's own skill), in a pull request,
then name it in the same block of the text you send
(the hook does not see the rest of the file):
`skills/<name>/SKILL.md`, or `Skill: <path or pull request address>`.
When a skill already holds the step, name that skill and drop the command from memory.
When the line is a fact and not a step to repeat, add `no skill: <reason>`.
