# Build defense in depth

A rule that matters is enforced by several independent layers, and each layer works with the others switched off.
Ezra, 2026-11-07: "cai: build defense in depth".

One layer can fail silently, and nothing inside that layer reports it.
The Stop hooks for announced-but-undone work existed, but they read assistant prose and never saw `post_message` text, so a thread could announce "Next I'm ..." and stop with no hook firing ([#5050](https://github.com/Morrison-Lab/ai-config/issues/5050)).
A second layer that does not depend on the first would have caught the same turn.

## Why prose alone is not enough

A rule about unkept promises cannot rest on a promise.
The same holds for any rule an agent can break without noticing: a sentence in `AGENTS.md` is the weakest layer, and it is the layer an agent has already skipped when the rule matters.
Pair every such rule with at least one mechanical layer, and give each layer a test that shows it catches the case with the other layers off.

## The layers for a failure

List the failure first, then one layer per place it can be stopped or seen:

- **Writer instruction:** the rule where the writer reads it ([`checks-need-writer-and-reviewer-instructions`](../workflow/checks-need-writer-and-reviewer-instructions.md)).
- **Gate:** a hook or check that blocks the action before it lands.
- **Audit:** a scan that finds the failure after it landed and files or nudges.
- **Delivery check:** a test that each gate or audit fires on the real input shape, so a layer reading the wrong channel fails CI rather than staying silent.

Each layer is its own small PR with its own tests.
Layers that share one detector fail together, so give each its own input.

## The empty-promise case

[#5051](https://github.com/Morrison-Lab/ai-config/issues/5051) lists the layers for announced-but-undone work:

1. The Stop hook reads `post_message` text and "Next I'm ..." shapes ([#5050](https://github.com/Morrison-Lab/ai-config/issues/5050)).
2. A tool-call check on `post_message` and reply calls ([#7162](https://github.com/Morrison-Lab/ai-config/issues/7162)).
3. An owed-check lint for memory or rule text that says a check is owed with no linked issue or PR ([#5049](https://github.com/Morrison-Lab/ai-config/issues/5049)).
4. A coordinator-side check for a thread that announced work and went quiet ([#7163](https://github.com/Morrison-Lab/ai-config/issues/7163)).
5. A delivery check that each Stop hook fires on a real project-thread transcript shape ([#7164](https://github.com/Morrison-Lab/ai-config/issues/7164)).

- **Do:** when a rule matters, name its failure and list the layers that would catch it independently, then file the missing ones.
- **Don't:** count a second hook that reads the same input through the same code as a second layer.
- **Don't:** treat a rule statement in prose as one of the layers.

Related: [`prefer-systemic-solutions-over-one-off-fixes`](prefer-systemic-solutions-over-one-off-fixes.md) says to guard the whole class of defects, and [`fail-fast-guards`](fail-fast-guards.md) covers guards that must not fail open.
