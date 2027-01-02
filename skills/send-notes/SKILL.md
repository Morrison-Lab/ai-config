---
name: send-notes
description: "Send content to Morrison-Lab notes repos. Aliases: lds, mds, pds, psw, rme, sds, wai, psc, pdv, vds."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
  - Grep
  - Glob
---

# send-notes --- Route and send content to Morrison-Lab notes repositories

Persist notes, principles, definitions, examples, derivations, or writing rules to the appropriate Morrison-Lab notes repository (`psw`, `psc`, `pdv`, `rme`, `mds`, `lds`, `pds`, `sds`, `wai`, etc.) from any working session or repository.

## When this fires

- User says "send this to psw", "psw: ...", "/psw", "add this writing principle to psw"
- User says "send this to rme", "rme: ...", "/rme", "add this regression note to rme"
- User says "send this to mds", "/mds", "send this to lds", "/lds", "send this to pds", "/pds", "send this to sds", "/sds", "send this to wai", "/wai", "send this to psc", "/psc", "send this to pdv", "/pdv", "send this to vds", "/vds"
- A session generates an insight, teaching example, mathematical derivation, or style rule whose natural home is one of the Morrison-Lab notes or lecture books rather than the current working repo.

## Notes Repository Registry

Morrison-Lab maintains focused notes repositories, each with a standardized 3-letter shorthand:

| Shorthand | Target Repository | Scope / Topic | Typical Content |
|---|---|---|---|
| `psw` | `Morrison-Lab/psw` | Principles of Scientific Writing | Style guide for scientific writing, grammar, conciseness, defining terms, mathematical notation, avoiding clichés, paper organization |
| `rme` | `Morrison-Lab/rme` | Regression Models for Epidemiology | Linear/logistic/Poisson/Cox regression, confounding, effect modification, model selection, survival analysis, epidemiology study designs |
| `mds` | `Morrison-Lab/mds` | Mathematics for Data Science | Algebra, convexity, single-variable calculus, integration, measures. Its old linear algebra, vector calculus and optimization pages only redirect to `lads` and `vcods` |
| `lads` | `Morrison-Lab/lads` | Linear Algebra for Data Science | Vectors and matrices, subspaces, inner products, eigenvalues, projections, least squares, matrix factorizations |
| `vcods` | `Morrison-Lab/vcods` | Vector Calculus and Optimization for Data Science | Gradients, Hessians, optimality conditions, convex functions, Newton's method, gradient descent, dynamical systems |
| `lds` | `Morrison-Lab/lds` (private) | Machine Learning for Data Science | Supervised and unsupervised learning, deep learning, classification, clustering, dimensionality reduction |
| `pds` | `Morrison-Lab/pds` | Probability for Data Science | Random variables, probability distributions, expectations, conditioning, joint distributions, limit theorems |
| `sds` | `Morrison-Lab/sds` | Statistics for Data Science | Statistical inference, point and interval estimation, hypothesis testing, likelihood theory, resampling, bootstrap |
| `wai` | `Morrison-Lab/wai` | Working with AI | Agentic workflows, prompting, LLM capabilities and failure modes, harness integration, AI-assisted development |
| `win` | `Morrison-Lab/win` | What If Notes | Causal inference, counterfactuals, DAGs, propensity scores, g-methods, target trials |
| `araomm` | `Morrison-Lab/araomm` (private) | Applied Regression Analysis | Lecture notes based on Kleinbaum et al., Applied Regression Analysis and Other Multivariable Methods |
| `psc` | `Morrison-Lab/psc` | Principles of Scientific Computing | Coding style (R and Python), coding practices, version control and GitHub, continuous integration, reproducible environments, Quarto, Unix, code publication |
| `pdv` (old name `vds`) | `Morrison-Lab/pdv` | Principles of Data Visualization | Figure rules: colors, interactive figures (sliders, fixed axes, control placement, layer toggles), plots for binary outcomes |
| `mcs` | `Morrison-Lab/mcs` | Math for Computer Science | Logic and proof writing, sets, functions, number systems, relations, induction, growth rates, algorithms, notation |
| `itds` (old name `ids`) | `Morrison-Lab/itds` | Information Theory for Data Science | Entropy, cross-entropy, Kullback--Leibler divergence, mutual information |
| `acc` (old name `ccds`) | `Morrison-Lab/acc` | Algorithmic Computability and Complexity | Models of computation, computability, running time and big-O growth rates, P vs NP and reductions |
| `dsc` | `Morrison-Lab/dsc` | Discrete Structures for Computing | Relations, graphs, trees, state machines and finite automata |
| `ifp` | `Morrison-Lab/ifp` | Introduction to Functional Programming | Functional programming in Racket |
| `afl` | `Morrison-Lab/afl` | Automata and Formal Languages | Automata and formal languages |
| `dsa` | `Morrison-Lab/dsa` | Data Structures and Algorithms | Data structures and algorithms |
| `dds` | `Morrison-Lab/dds` | Deep Learning | Neural networks, backpropagation, training deep models |
| `cie` | `Morrison-Lab/cie` | Causal Inference in Epidemiology | Causal inference for epidemiology, the complement of `win` |

Three of these repos are **guides**, whose rules every repo follows, not only places to send content:
`psw` for prose, `psc` for code, and `pdv` for figures.
`hooks/require-psw-rules.py` and `hooks/require-guide-rules.py` deny an edit of that kind until the session has read the guide's core pages.
For `psc`, read the rendered page or the subfiles that cover the edit: its chapter `.qmd` files hold only include lines and do not count.
The rest hold course content.

The hooks and scripts read the same repositories from [`scripts/lib/notes_repos.py`](../../scripts/lib/notes_repos.py):
when you add a row here, add the name there too ([ai-config#7706](https://github.com/Morrison-Lab/ai-config/issues/7706)).

*(Note: `cai` / `config-ai` routes AI configuration and agent policies to `ai-config`.)*

## Procedure

### 0. Intake a reported concern

A request that states a principle on psw, psc, or pdv asks for a rule in the guide and a fix to its passages:
make both, per [`guide-issue-rule-and-fix`](../../shared/workflow/guide-issue-rule-and-fix.md).

When the request reports a problem in a notes repo (a wrong claim, a confusing passage, a broken figure) rather than sending new content, run the intake pass in [`triage-new-asks`](../../shared/workflow/triage-new-asks.md) before editing: check the concern against the rendered page and its source, file each real concern as an issue in that repo, triage it against the repo's open issues and PRs, and let it preempt work in progress only if it is `P1`.

### 1. Identify Target Repository and Topic

Match the content to the appropriate notes repository using the registry above.
If the user invoked a specific shorthand (e.g. `/psw` or `/rme`), respect that choice.
If ambiguous (e.g. a statistical property of an ML estimator could fit `sds` or `lds`), choose the repository where the concept is primarily taught or ask the user with a recommended choice.

### 2. Locate Target Chapter or File

Examine the target repository structure to locate where the content fits:
- Check `_quarto.yml`, `_quarto-website.yml`, or `_quarto-book.yml` to understand the table of contents and chapter organization.
- Inspect the `chapters/` directory or root `.qmd` files.
- Determine whether the content:
  - Fits inside an **existing chapter** (e.g., adding a new section or callout to `chapters/defining-terms.qmd` in `psw`).
  - Merits a **new chapter or standalone note** (e.g., `chapters/<new-topic>.qmd`), which also requires updating the navbar/sidebar in the Quarto configuration.
    Put the page in the module it belongs to, in the sidebar section and in the navbar's matching module, at the same position in both;
    if the site has no modules yet, file an issue to group them per [`configure-repo`](../configure-repo/SKILL.md) step 6 rather than regrouping in the same PR.
    A module with one page is a direct `text:` and `href:` entry there, not a `section:` or `menu:` holding one page ([`grouping-levels`](../../shared/writing/grouping-levels.md)).

### 2b. Port existing content by script

If the content already exists in another notes repository, do not retype it.
Follow [`port-by-script`](../../shared/workflow/port-by-script.md): copy the source files with a script, keep ids, wording and citations, and edit only what the target's style rules require.
Step 3 applies only to content with nothing to port.

Before porting an ai-config fragment's rule to `psw`, check that psw does not already state it: run `python3 scripts/find-psw-rule-overlap.py <fragment> --psw <psw checkout>` from ai-config, which lists the psw files that quote the fragment's example words, and read the files it lists first ([`grep-is-not-coverage`](../../shared/workflow/grep-is-not-coverage.md#psw-is-part-of-the-corpus-for-prose-and-presentation-rules)).

### 3. Draft Content in Target Conventions

Follow the shared Morrison-Lab writing and technical standards:
- **Semantic Line Breaks (SemBr)**: One thought / sentence per line.
  Never reflow text into arbitrary line wraps.
- **LaTeX Math Macros**: When writing mathematical notation, use the shared semantic macros from `Morrison-Lab/macros` (e.g. `\E`, `\Prob`, `\Var`, `\Cov`, `\indic`, `\R`, etc., per `use-math-macros`).
- **Callout Enclosures**: Use GitHub or Quarto callouts (`> [!NOTE]`, `> [!TIP]`, `> [!IMPORTANT]`, theorem/lemma environments) where appropriate.
- **Tone & Style**: Clear, pedagogical, direct, concise, avoiding passive voice and avoiding AI prose tells (per `find-ai-tells` and `psw`).
- **Graded overlap**: Compare each new exercise and worked example with the course's evaluation repository yourself (`mlg` for lds, attached with `add_repo` when it is missing), and say in the PR what you found
  ([`course-repos`](../../memories/course-repos.md)).
- **Links**: Link every hyperlinkable phrase, except in the title of a div, whose words you link in the body instead ([`hyperlink-liberally`](../../shared/writing/hyperlink-liberally.md#no-links-in-div-titles)).
  A topic that no notes repo covers gets an external reference such as Wikipedia, or a new notes page or repository;
  never leave it without a link ([`hyperlink-liberally`](../../shared/writing/hyperlink-liberally.md#a-topic-no-notes-repo-covers-still-gets-a-link)).
  Link a label on another lab site by its short form, `[text](@sds:def-standardization)`, where the repository has the filter for it ([`definition-crossrefs`](../../shared/writing/definition-crossrefs.md#a-label-on-another-lab-site)).
  Before adding a link, check its target's sense ([`definition-crossrefs`](../../shared/writing/definition-crossrefs.md#what-to-report), "Wrong target").
  Before adding a Further reading item or a `.reading` callout, read [`media-links-beside-content`](../../shared/writing/media-links-beside-content.md),
  and check that the site runs the callout class ([`quarto-sites`](../../memories/quarto-sites.md)).
- **Figures**: Add a figure to any passage you touch that a figure would make clearer.
  If a figure's source will not download, try drawing it in code, the linked computer's browser, and Remote Control before dropping it, and file an issue naming every route you tried ([`visuals-everywhere`](../../shared/writing/visuals-everywhere.md#try-hard-to-add-figures)).
- **Misnomers**: Explain a misnomer in or right after its definition ([`informal-definitions`](../../shared/writing/informal-definitions.md#a-misnomer-is-explained-where-it-is-defined)).
- **Credit on the page**: When the content adapts an outside source, credit it on the page itself (a Source callout for adapted course material, and otherwise a citation at the end of the sentence it supports), not only in the PR description or commit message.
  Before pushing, check by hand that the page names every source the PR names ([`visible-attributions`](../../shared/writing/visible-attributions.md#a-source-the-pr-names-is-a-source-the-page-credits)).
  Logan Sizemore's own materials need only that credit, without a search for a grant
  ([`visible-attributions`](../../shared/writing/visible-attributions.md#logan-sizemores-materials-may-be-used-freely-with-attribution)).
  gha's `check-source-credits` ([gha#2361](https://github.com/Morrison-Lab/gha/pull/2361)) automates this check in a repository that calls it.
- **Unstated patterns**: If the target page shows a pattern no style guide states, ask Ezra whether to codify it and do not copy it meanwhile ([`ask-to-codify-patterns`](../../shared/workflow/ask-to-codify-patterns.md)).
- **Narrative around the insertion**: Read the target page's paragraph before and after the new content, and make the text on both sides lead into and follow from it.
  When the content moves out of another page, give each example it leaves behind there a linked lead-in to what it applies ([`reorganize-prose`](../../shared/writing/reorganize-prose.md#keep-the-narrative-intact-around-every-insertion-and-removal)).
  Then read the source page's render (the PR preview or a local render) from the heading above the first cut to the heading below the last.
  Green checks are not that read.
- **Removal after a move**: Before you delete content from a page because another repository now holds it, compare it with the files on that repository's `main`, not with the description of the PR that moved it.
  List the destination chapter's files (`gh api repos/<owner>/<repo>/contents/_subfiles/<chapter>`, `READ_FILE`), name the counterpart of each item you delete, and check the labeled divs beside it (`#exm-`, `#rem-`, `#exr-`, `#sol-` and the rest) for copies that should go too.
  Keep any item that has no counterpart there.
  [lds#1493](https://github.com/Morrison-Lab/lds/pull/1493) trusted "first three questions" in the move's description, which used an older numbering, and kept two exercises and an example that mds already had ([ai-config#4779](https://github.com/Morrison-Lab/ai-config/issues/4779)).
- **New example placement**: Insert a new example directly after the div it illustrates, before any later div, never after the block's existing examples ([`lecture-conventions`](../../shared/writing/lecture-conventions.md)).
- **Allow pragmas on edited lines**: When an edit changes a line carrying a `check-term-links: allow` pragma, reread the pragma's reason and link any term it no longer excuses ([`definition-crossrefs`](../../shared/writing/definition-crossrefs.md)).
- **Definitions**: Before the PR opens, ask [the reader's questions](../../shared/writing/notes-content-rules.md#ask-the-readers-questions-of-each-definition) of each definition you added or edited: its symbol, the symbol's later use, the exact kind of thing it is, whether its equation follows every psw rule on defining equations, and, if it is new or requires something different, how it compares with Wikipedia and a reference text (a `same meaning` line in the PR description is enough for a rewording).
- **Examples**: Before the PR opens, ask [two questions](../../shared/writing/notes-content-rules.md#ask-two-questions-of-each-example) of each example you added or edited.
- **Pre-review pass**: Before the PR goes to a person, run the checklist in [`notes-pre-review-pass`](../../shared/workflow/notes-pre-review-pass.md) with a separate subagent, and answer every review comment by sweeping its whole class, not the commented line.

### 4. Deliver on a Dedicated Branch and PR

Never push directly to `main` of the notes repository.
Always isolate work on a dedicated branch and deliver via Pull Request:

#### Path A: Local Checkout / Worktree Available
If a local clone exists under `$HOME/Documents/GitHub/<repo>`:
```bash
repo_path="$HOME/Documents/GitHub/<repo>"
git -C "$repo_path" fetch origin main
# Create dedicated worktree
wt="$(mktemp -d)"
git -C "$repo_path" worktree add "$wt" -b notes/<slug> origin/main
# Make edits in $wt/...
git -C "$wt" add <files>
git -C "$wt" commit -m "docs(<topic>): <concise description of additions>"
```

Then, in a call of its own, push and open the PR (`<wt>` is the worktree's path):

```bash
# PUSH, CREATE_PR
git -C <wt> push -u origin notes/<slug>
gh pr create --repo Morrison-Lab/<repo> --base main --head notes/<slug> \
  --title "docs(<topic>): <concise description>" \
  --body "<summary of content added>"
# Keep worktree intact while driving PR through review; clean up after merge.
```

#### Path B: Remote / GitHub API / Temporary Clone
If working remotely or without an existing local checkout:
```bash
# Clone shallowly into a temporary directory
tmp_dir="$(mktemp -d)"
git clone --depth 1 https://github.com/Morrison-Lab/<repo>.git "$tmp_dir"
cd "$tmp_dir"
git checkout -b notes/<slug>
# Apply edits to the relevant .qmd file(s)
git add <files>
git commit -m "docs(<topic>): <concise description of additions>"
```

Then, in a call of its own, push and open the PR from that directory:

```bash
git push -u origin notes/<slug>   # PUSH
# CREATE_PR
gh pr create --repo Morrison-Lab/<repo> --base main --head notes/<slug> \
  --title "docs(<topic>): <concise description>" \
  --body "<summary of content added>"
```

### 5. Drive PR to Clean (ARDI)

- Ensure the PR description follows lab conventions and agent disclosure footer:
  `_Posted by <Agent Name> (AI agent) --- not written by a human._`
- Run local formatting / link checks if tooling is present.
- Monitor automated checks and drive review to clean.
- When you report the pull request, link its project thread and the rendered section it changed, as the preview page's URL with `#<section id>`
  ([`link-forge-artifacts`](../../shared/writing/link-forge-artifacts.md#link-the-rendered-section-of-a-content-change-too)).

### 6. Wrap Up

- Once the PR is merged into `main`, `cd` out of any temporary worktree or clone in a call of its own
  ([#7643](https://github.com/Morrison-Lab/ai-config/issues/7643)), then remove it:
  `git worktree remove <worktree path>` from the repository's main checkout (or `rm -rf <clone path>`).
  Write the paths out, since a later call does not keep the variables step 4 set.

## Relationship to other skills

- **`push-memory`**: Routes general-purpose AI agent memories and rules to `ai-config`.
- **`config-ai` (`cai`)**: Routes AI capability and infrastructure requests to `ai-config`.
- **`use-math-macros`**: Standardizes LaTeX macros across all notes repos.
- **`sembr-reformat`**: Formats prose to semantic line breaks.
- **`find-ai-tells`**: Audits drafts for AI-generated stylistic tells.

## Anti-patterns

- ❌ Pushing directly to `main` on a notes repository without a PR.
- ❌ Dumping unstructured raw text instead of properly formatted Quarto (`.qmd`) sections.
- ❌ Inventing ad-hoc LaTeX math symbols instead of using shared macros from `Morrison-Lab/macros`.
- ❌ Modifying unrelated chapters or files in the target notes repository.
- ❌ Forgetting to update `_quarto.yml` / `_quarto-website.yml` when adding a brand new chapter file.
