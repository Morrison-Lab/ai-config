# Instructions are global by default

An instruction from the user applies to every project and repository unless the user explicitly limits it to one.
"We are working on project X" is not a limit.

## Every agent, not only the one speaking

The same holds across agents: a Claude-only implementation is incomplete when Codex, Gemini, Antigravity, or another installed agent can encounter the same rule.

- **Do:** update the shared source and every applicable agent-specific entry point;
  prefer an agent-independent service for operational behavior.
- **Don't:** treat the name of the agent currently speaking as an implicit scope restriction.

## Where to record it

- Prose rules go in [`psw`](https://github.com/Morrison-Lab/psw/).
- Agent rules go in [`ai-config`](https://github.com/Morrison-Lab/ai-config).
- Checks go in [`gha`](https://github.com/Morrison-Lab/gha).
- Project memory holds no rule, at most a pointer to one of these homes.

### psw holds the wording of a writing rule

Ezra, 2026-12-26, asked where the official wording of a writing rule lives, chose "In psw" ([decision](https://github.com/Morrison-Lab/psw/issues/592#issuecomment-8086172822)).
A writing rule is about prose, notation, or page layout.
Where another guide holds the rule, such as pdv for a figure rule, link that guide instead.
A new writing rule is stated in psw.
Some older ai-config files still state a rule, or part of one, that psw lacks, so check before you cut.
The matching file in `shared/writing/` links to the psw section and keeps only what agents need in addition: the hook or check that enforces the rule, how to run it, and how to answer a reviewer.
One sentence that says what the rule asks may stay beside the link, so that a reader knows when to open it.

- **Do:** write or change a writing rule in psw first, then link its section from the ai-config file.
- **Do:** give a new file in `shared/writing/` a link to its psw section, as `https://morrison-lab.github.io/psw/chapters/<page>.html#<id>`.
  A file with no psw section carries `<!-- psw-home: none: <reason> -->` instead.
  The reason says that the file is only about agent behaviour, or names the other guide that holds its rule.
- **Do:** before you cut text from an ai-config file, read the psw section and confirm that it states what you cut.
  Keep in ai-config whatever psw lacks until psw has it.
- **Don't:** add to ai-config a second statement of a rule that psw states.
- **Don't:** convert the older files in one pass.
  [ai-config#7506](https://github.com/Morrison-Lab/ai-config/issues/7506) lists them, a few per pull request.

`scripts/check-psw-home.py` fails a branch that adds a file to `shared/writing/` with neither the link nor the comment.
It cannot see a rule added to an existing file, so the [reviewer checks that](../../.claude/agents/adversarial-reviewer.md#writing-rule-stated-in-ai-config).

## Record it as a mechanism, not as prose

Ezra, 2026-10-23: "no more prose-only rules if we can help it;
all new rules go straight into hooks."
A prose rule is read by the agents that load it, and a subagent loads almost none of them ([ai-config#4698](https://github.com/Morrison-Lab/ai-config/issues/4698)).

- **Do:** write the hook (agent behaviour, in `hooks/`) or the failing check (content, in `gha`) in the same turn as the rule, with its test.
- **Do:** make the check blocking from its first PR.
  A warn-only check is how sds#444 shipped four divs in one subfile.
  A check that reads only the lines a PR adds can always block, since each finding is one the PR made and a judgment call takes an allow comment with its reason.
  Ship it warn-only only when detection is too noisy even on added lines, and say why in the script's docstring ([gha#2507](https://github.com/Morrison-Lab/gha/pull/2507) first shipped warn-only on the argument that short runs are judgment calls, 2026-12-17).
- **Do:** add the prose only as the explanation the hook's message links to.
- **Do:** where no mechanism can work, say why in the prose and file the issue that would make one possible.
- **Don't:** record a rule as a paragraph in `AGENTS.md`, a fragment or memory and call it done.

## A repo's instruction file is not the home

Ezra, 2026-12-04: "the preview-link rule only went into lds's own instructions ... why?"
The thread was editing lds, so it recorded the rule in lds's `CLAUDE.md` (lds#3672), and mds#959 lacked the preview links.
A repo's `CLAUDE.md`, `copilot-instructions.md` or project memory alone never records a standing rule.
Record it in ai-config unless Ezra names one repository, and link the global copy from the repo.
The reviewer checks it too ([`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#standing-rules-recorded-in-one-repository)), so a diff that slips past the hook is still flagged.
- **Do:** record the rule in ai-config and link it from the repo.
- **Don't:** record it only in the repo's instruction file.

`hooks/no-standing-rule-outside-ai-config.py` denies an edit that adds Ezra-attributed rule text to such a file without an ai-config pointer or a `repo-only:` marker quoting his scoping.

## A check, filter or workflow in one repo is the same mistake

Ezra, 2026-12-26: "and same with the check?" and "breadth also means generality".
The rule to link by id alone went only into lds's `CLAUDE.md`, and its check only into lds's `tools/`.
A month later pds's `CLAUDE.md` still asked for the page name, and pds#707 wrote 58 links that way ([ai-config#7498](https://github.com/Morrison-Lab/ai-config/issues/7498)).

Shared is the default for anything a second repository could use:

| What you made | Where it goes |
| --- | --- |
| Agent rule, hook, skill | ai-config |
| Prose or notation rule | psw |
| Check or CI workflow | gha |
| Quarto filter | qwx |
| Site scaffolding (pickers, `anchor-*`, install scripts) | qwt |

- **Do:** write `repo-only: <why>` near the top of a check, filter or workflow that fits one repository alone, such as one that reads a course's own calendar.
  A rule still needs Ezra's words naming the repository.
- **Do:** change a synced file in the repository it is synced from.
- **Don't:** edit one site's copy of a shared file.
  The next sync overwrites the edit, or the copies drift apart.

`scripts/lib/one_repo.py` decides what counts.
`hooks/no-standing-rule-outside-ai-config.py` runs it when a file is written.
`hooks/no-one-repo-push.py` runs it on the branch's diff at `git push`, so an edit made by a script is seen too.
Both are early warnings: a push from outside an agent passes neither.

## Project memory is not the home either

Ezra, 2026-12-07: "why do you keep doing that?" and "stop making this mistake",
after a project chat saved two of his rules only to its memory index, through the memory MCP tools that no `Write` or `Edit` hook saw.
`hooks/no-standing-rule-outside-ai-config.py` now also denies a `memory_write`, `memory_str_replace` or `memory_append` that adds a rule line (attributed to Ezra, or carrying a dated quotation) naming no home:
an `ai-config#N`, an `ai-config/<path>`, or a psw, psc or gha issue or PR.
`project-only: <his words>` marks a rule he scoped to one project.

- **Do:** record the rule in ai-config, then write the memory line as a pointer to it.
- **Don't:** write the rule into project memory and report that it is "only in this project's memory".

## Say where you recorded it

Ezra, 2026-12-07: "always say where".
A report that a rule, note or fix was added, saved or remembered is checkable only when it names a place the reader can open:
the file path, the PR or issue as a link, a URL, or the memory note's own path.
A vague home is not a place.
Ezra, 2026-12-15, answered "insufficient" to "The earlier rule went into this project's memory index":
it names no file, and a standing rule does not belong only in project memory.

- **Do:** write "Added to `shared/workflow/global-by-default.md` for [ai-config#6554](https://github.com/Morrison-Lab/ai-config/issues/6554)".
- **Do:** name a memory note by its path, `/channel_private/pr-driving-notes.md`, and link the ai-config PR that holds the rule itself.
- **Don't:** write "Added a standing rule", "Saved it" or "I'll remember that" with no place.
- **Don't:** write "in project memory" or "in the memory index" as the place.

The same holds for a promise.
Ezra, 2026-12-26: "cai: when you say you'll record something, you must say where",
after a reply promised "I'll also record the miss so it doesn't recur" and named no place.

- **Do:** write "I'll add it to `skills/ard/SKILL.md` in an ai-config PR", naming the file or the issue the record will go in.
- **Don't:** write "I'll record that", "I'll note it" or "I'll write it up" with no place.

`hooks/no-unplaced-rule-claim-in-chat.py` denies a chat post whose sentence says a rule, note or fix was recorded, says in the first person that it remembered something, or promises in the first person to record, save or note something, when its paragraph names no openable place,
or says something was recorded in project memory when its paragraph names a rule and links no ai-config, psw, psc or gha PR, issue or URL.

## What to do

- **Do:** record a new instruction in its global home in the same turn it arrives.
- **Do:** start following it in that same turn.
- **Do:** have project files link to the global copy.
- **Do:** once the global copy has merged, decide whether to shorten the project copy.
  The default is a one-line pointer to the global copy.
- **Don't:** record the instruction in project memory.
- **Don't:** wait for the user to say it is global.

## Track it in an issue first

- **Do:** file an issue for a new general-purpose rule in `ai-config` immediately, before or alongside the PR that records it.
  Search for a duplicate first, label it as [`issue-first.md`](issue-first.md) requires, and link the PR to it.
- **Do:** file an issue in the repository itself for a repo-specific rule, also immediately.
- **Don't:** treat an open PR as the tracker, or wait for the PR to exist before filing.

Rule from Ezra, 2026-10-16.
See [ai-config#4554](https://github.com/Morrison-Lab/ai-config/issues/4554).
