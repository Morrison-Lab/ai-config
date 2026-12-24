# The user's own machines: shiva setup and Mac disk cleanup

Satellite of [`tools.md`](tools.md), split when that file was within 30 lines of its 1,250-line limit ([#1306](https://github.com/Morrison-Lab/ai-config/issues/1306)).

## Personal machine setup (shiva cluster --- not shared in project repos)

Personal, machine-specific tooling on the user's shiva login node (UCD PHS HPC),
deliberately NOT documented in shared project repos --- collaborators don't have
these.

- **GitHub PAT stored encrypted, never as plaintext.** The user won't keep auth
  credentials as plaintext on this shared cluster (no keyring daemon available,
  no sudo to install one).
  - **At rest:** `~/.gh-token.gpg` (GPG symmetric, AES256, mode 600), created via
    `~/.local/bin/encrypt-gh-token.sh`.
  - **Unlock for a session:** `gh-unlock` (a zsh function) decrypts and exports
    `GH_TOKEN`; `gh-lock` clears it. `gh` then picks `GH_TOKEN` up from the env.
  - **Never run `gh auth login`** --- it re-writes plaintext to
    `~/.config/gh/hosts.yml`. If asked to authenticate `gh` on this machine,
    remind the user to run `gh-unlock` instead.
  - **Git-over-HTTPS fallback** when `gh-unlock` can't run (an expired gpg-agent
    passphrase cache needs an interactive pinentry a non-interactive Bash tool
    can't supply): if `gh auth status` already shows a token from `hosts.yml`,
    route git through gh's credential helper inline ---
    `git -c credential.helper='!gh auth git-credential' fetch/push ...` --- putting
    the `-c` directly on the git command (don't pass it via a shell variable; zsh
    mangles the quoting).
  - SLURM jobs don't need the PAT; it's only for interactive `gh` / Claude Code.
- **`claude-alloc` / `codex-alloc` run agent sessions in a SLURM slice**, never
  compute on the login node directly (`claude-alloc` = Claude Code, `codex-alloc`
  = Codex CLI). Both wrap `~/bin/tui-alloc` (`~/bin` is on PATH via `~/.zshrc`).
  - **Session-in-a-slice vs. login-node + per-job compute --- pick by workload.**
    Running the whole session in a slice is safe-by-default, but it ties the session's life to the walltime: when the slice expires, the agent and every in-slice watcher die (the crash the session-notebook rule exists to survive).
    Head and login nodes are for job submission only (Ezra, 2026-12-04: "make sure we never compute on the head nodes;
    they are only for job submission"), so never start an agent session on one to do work there, however light.
    A session that lands on one anyway only submits jobs, or stops and moves to another computer (Ezra, 2026-12-23).
    Run the session in a slice (`claude-alloc`), or off the cluster, and reach the cluster only to submit (`sbatch`, `srun`, `condor_submit`) and to query queues.
    Prefer a queued batch job (`sbatch`, `condor_submit`) to an interactive session (Ezra, 2026-12-23: "or better, submit jobs to the queue").
    For an interactive terminal on the cluster, get an interactive session on a compute node first ("if you need an interactive terminal on the cluster, request an interactive session on a compute node", Ezra, 2026-12-04): `srun --pty` on SLURM, `condor_submit -interactive` on HTCondor.
    The agent's Bash tool can't hold its own persistent interactive `salloc` across calls (each call is a fresh shell), so "the agent manages its own slice" isn't an option --- it's either a user-launched slice (`claude-alloc`) or per-command `srun`/`sbatch`.
  - Defaults: 8 hwthreads (4 physical cores), `--mem=32G`, `--time=48:00:00`,
    `--exclude=c1` (the GPU node). Override per-launch with `ALLOC_CPUS`,
    `ALLOC_MEM`, `ALLOC_TIME`. The limit is a courtesy choice, not a cluster
    constraint (`normal` reports `MaxTime=UNLIMITED`), and it has now been
    raised twice for the same reason: 12h until 2026-07-24, then 24h until
    2026-08-06, each expiring mid-session. The second expiry is the sharper
    datum, because the slice had run **exactly** its limit --- `RunTime=1-00:00:26`
    against `TimeLimit=1-00:00:00` --- during an overnight ARDIA pass with SLURM
    jobs and PR watchers still in flight. What dies is the session's
    *observability*, not its work: a detached `sbatch` job survives, while every
    watcher polling it inside the slice does not, so the run continues with
    nobody reading it. Now 48h, which covers an overnight run plus the
    following working day.
  - **A running slice cannot be extended:** `scontrol update jobid=<id>
    TimeLimit=...` is denied for a normal user (only operators may raise a
    limit), so a slice keeps its launch-time walltime for its whole life ---
    plan it up front. Anything inside the slice dies with it; a detached
    `sbatch` job does not, which is why heavy compute goes out as a batch job
    and a long watch loop should be re-armed after a restart.
  - **Always set `--mem`** (the launchers do): the `normal` partition uses
    `CR_CORE_MEMORY` with `DefMemPerNode=UNLIMITED`, so omitting `--mem` grabs the
    node's whole ~772G and locks everyone else out.
  - **Name the conda env for bcs work:** `ALLOC_CONDA_ENV=bcs claude-alloc`. A
    `chpwd` hook sets it automatically inside `~/Projects/bcs*` checkouts. The
    launchers are otherwise project-agnostic --- they only read `ALLOC_CONDA_ENV`.
  - **Exit takes two steps** (salloc -> srun --pty zsh -> agent): quit the agent
    (`/exit`) to drop to the allocation shell (slice still held), then `exit` the
    shell to release the slice. Force-release with `scancel $SLURM_JOB_ID`; check
    for a forgotten slice with `squeue -u $USER` (job name `claude`/`codex`).
  - **When your own array jobs saturate the cluster:** `~/bin/yield-array
    <arrayjobid>` temporarily lowers that array's `ArrayTaskThrottle` to free
    a slot, launches the session (default `claude-alloc`), then restores the
    throttle on clean exit --- but NOT on a hard kill / walltime death, so undo
    manually with `scontrol update jobid=<id> ArrayTaskThrottle=<orig>`.
  - **zsh must live on the shared filesystem; there is no system zsh to fall
    back on.**
    `tui-alloc` runs `zsh -i` inside the srun step, and zsh is not provisioned
    on the compute nodes (confirmed missing on c2), so a slice landing there
    died with exit 127
    (`env: 'zsh': No such file or directory`).
    Fixed by installing a
    shared-`/home` zsh all nodes see via PATH (`conda install -n base -c
    conda-forge zsh` -> `~/miniconda3/bin/zsh`); `tui-alloc` also guards by
    dropping to `bash -i` if zsh isn't resolvable on the node.
    There is no `/usr/bin/zsh` on the login node either, as of 2026-07-31 ---
    `which zsh` resolves to the conda build from every node, so the shared
    install is the only zsh on the cluster rather than merely the portable
    one.
  - Full usage/exit doc: `~/.config/tui-alloc/README.md`.
  - **The launcher sources are tracked** in ai-config under
    `dotfiles/shiva/`, installed by `dotfiles/shiva/install.sh` (which
    `bootstrap.sh` runs).
    Edit them there, not in `~/bin` --- the installed copies are symlinks back
    into the checkout.
- **`cnode` is the agentless sibling**: a plain interactive zsh on a compute
  node, for when you want a shell rather than a coding agent.
  It differs from the `tui-alloc` family in four ways worth knowing.
  - **Bare `srun`, not `salloc` plus a step.** One layer, so one `exit`
    releases it, where the `tui-alloc` layering needs two.
  - **No `--exclude=c1`**, so it can land on the GPU node.
  - **`CNODE_CPUS` / `CNODE_MEM` / `CNODE_TIME` / `CNODE_ZSH`**, not the
    `ALLOC_*` names, and its walltime default is `1-00:00:00`.
  - **It hardcodes `~/miniconda3/bin/zsh`** rather than resolving `zsh` on
    PATH.
    That is belt-and-braces, not a workaround: the conda zsh IS on PATH on
    every node, which is what lets `tui-alloc` use `command -v zsh`.
- **Both refuse to nest.** `refuse_if_nested` (in
  `dotfiles/shiva/lib/slurm-guard.sh`, shared by `cnode` and `tui-alloc`)
  exits rather than grabbing a second allocation from inside an existing one,
  because a nested `srun`/`salloc` contends with its parent allocation's own
  step instead of getting new resources.
  Measured 2026-07-31: that deadlocked two jobs, one holding c1 while the
  other sat PENDING on Resources.
  It keys on `$SLURM_JOB_ID` first, falling back to checking `sinfo`'s node
  list for a shell that reached a compute node without one.

## macOS disk cleanup: where the space actually goes

Findings from a full sweep of the user's Mac, 2026-07-28, when the data
volume hit 97% full.
The order below is the order worth checking, since the biggest directories
are rarely the most reclaimable.

**A OneDrive account re-link orphans the entire old sync folder, and it
keeps every byte.**
Re-linking renames the previous folder with a timestamp suffix
(`OneDrive-<Org> (5-1-25 9:55 PM)`) and starts a fresh one alongside it.
The new folder syncs with files-on-demand, so it reports a few MB on disk
while holding the same content; the orphan holds real local bytes for all
of it and no longer syncs to anything.
The result is a directory that looks like live cloud storage and is neither
live nor reclaimable by any OneDrive setting.
33 GB in this case, against 2.1 MB for the live folder holding the same
tree.

Two checks settle whether an orphan is safe to delete, and both are cheap:

- **Name-diff it against the live folder** rather than trusting the
  timestamps.
  `find . -type f | sort` in each, then `comm -23`, lists exactly what
  exists only in the orphan.
  Here that was 103 files out of 11,428, all of them collaborator-marked
  manuscript drafts the live sync had never received.
  Copy those in and verify by size plus `md5` before deleting anything.
- **Check for FileProvider extended attributes on the two roots.**
  `ls -ld@` names them, and the live root carries
  `com.apple.file-provider-domain-id` while a detached one has no xattrs at
  all.
  Prefer that over reading the bare `@` marker in `ls -l` output, which only
  says *some* xattr is present.
  This is the direct evidence deletion is local-only, and it is worth having
  before removing a directory that sits under `CloudStorage/`.

Note that `ls -l` reports logical size for dataless placeholder files, so a
folder full of them can look enormous while occupying nothing.
Compare `du -h` against `ls -l` on a large file to tell real bytes from
placeholders: on a fully-downloaded file the two roughly agree, while a
placeholder reads `0B` under `du` and its full size under `ls -l`.
`ls -ldO` names the condition outright, flagging such a file `dataless`.

**`du` totals across `~/Library` double-count OneDrive and Google Drive.**
`CloudStorage/OneDrive-<Org>` and
`Group Containers/UBF8T346G9.OneDriveStandaloneSuite/OneDrive - <Org>.noindex`
are the same data seen twice.
Don't sum them when estimating what a cleanup will free.

**A Parallels VM is usually not the win its size suggests.**
Check before doing anything:
`prl_disk_tool compact --info --hdd "<vm>.pvm/harddisk.hdd"`.
It prints allocated versus used blocks, and the gap between them is the
entire reclaimable amount.
A 75 GB disk here showed 76,540 allocated against 76,437 used at 1 MB per
block, so compaction was worth about 100 MB.
There is no `info` subcommand despite the name, and no snapshots means no
hidden `.hds` growth to find either.
What is genuinely reclaimable is the suspend-state `.mem` file (a few GB, at
the cost of discarding the suspended session) and the guest pagefile via
`--exclude-pagefile`, whose help text reads `remove the page file from the
disk` -- it reclaims that space rather than skipping it, despite a name that
reads the other way.
`--force` is about the suspended state rather than either of those: its help
is `forcibly drop the suspended state before compacting the disk`, so it is
what lets `compact` run at all against a suspended VM.
A VM already shut down cleanly needs neither `--force` nor a `.mem` deletion.

**Everything else, in rough order of yield.**
Chrome keeps a 4 GB on-device model under
`Application Support/Google/Chrome/OptGuideOnDeviceModel`, separate from
its profile and cache directories.
Outlook's local mail store under `Group Containers/UBF8T346G9.Office/Outlook`
shrinks only by narrowing the sync window in Outlook's own settings.
Regenerable dev caches worth sweeping together: `~/.cache/codex-runtimes`,
`~/.cache/puppeteer`, `~/.cache/uv`, `~/Library/Caches/{copilot,github-copilot-sdk}`,
plus `npm cache clean --force` and `brew cleanup --prune=all`.
