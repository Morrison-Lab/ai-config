# WWU CS IT's instructions for the lab's cluster use

Ezra, 2026-11-04 02:42 UTC (lds project thread, cai): "you must always follow WWU CS IT's instructions exactly unless I say otherwise".
That rule has no exception for convenience, speed or an existing design.
Only Ezra's own words in the current conversation lift it, for the one case he names.
`hooks/require-wwu-it-instructions.py` blocks cluster-job edits and commands until a session has read this file.

## The instructions on record

Recorded from Ezra's report of his 2026-10-26 conversation with Zach McGrew of WWU CS IT, after which Ezra set the CI plan:

1. The self-hosted runners stay on the lab's own machines (`cf463-01`, `cf463-02`).
   They submit CI jobs to the WWU CS clusters, including the lab clusters, through HTCondor.
2. Do not run runners directly on lab machines of the cluster.
3. Submit batch jobs, not thousands of individual jobs.
4. Avoid heavy home-directory I/O in jobs.
   Use HTCondor file transfer, so a job works in its execute node's scratch directory.

These four lines are what is written down; IT's exact words are not.
When a design question touches IT's wishes and this list does not settle it, ask Ezra for IT's exact words.
Do not paraphrase a question into a looser rule, and do not fill the gap with a guess about what IT would accept.

## LLM batch jobs

Ezra, 2026-12-22 06:19 UTC, asked about running LLMs on the cluster: "they say it's ok, only through the job queue".
This is Ezra's report of IT's answer, not IT's exact words.

The same day Ezra approved an exception to the local-model ban for models run as batch work on the cluster ([ai-config#6988](https://github.com/Morrison-Lab/ai-config/issues/6988)).
The ban stays for Ezra's own machines.

- **Do:** run the model inside one HTCondor job, and start and stop any model server within that job.
- **Don't:** leave a model server running to serve interactive subagents, or run a model on a head node or on `cf463-01`/`cf463-02`.

Ezra, 2026-12-22 06:19 UTC: "make sure not to fill my cluster home dir".

- **Do:** set `HOME`, `TMPDIR`, `XDG_CACHE_HOME`, `HF_HOME`, `APPTAINER_CACHEDIR` and `APPTAINER_TMPDIR` to the execute node's scratch directory, name `transfer_output_files` explicitly so weights are never copied back, and have the job record `quota -s` and `df -P` of the real home before and after.
  A `csci-lab` desktop had no `quota` command (job 31882, 2026-12-24), so there `df` is the only record.
  On 2026-12-24 `df` on `cf463-02` showed this home as its own 150 GiB mount with 34 GiB free.
  Another user's home on the same server showed a size of about 333 TiB.
  So the 150 GiB is a limit on this home, and `df` on `cf463-02` reports this home's own limit and use.
- **Don't:** download weights or container images with the default cache paths, which are in the home.

Apptainer (1.5.3) starts a Docker image in the job's own directory, not in the image's `WORKDIR`.
The server in llama.cpp's `server-cuda` image (build `b13681`) finds its own libraries through its current directory,
so it must start in `/app`.
Triage job 31889 (2026-12-24) started it elsewhere and stopped with `libllama-server-impl.so: cannot open shared object file`.

- **Do:** pass `--cwd` with the image's `WORKDIR`, such as `apptainer run --cwd /app`, when the program needs it.
- **Don't:** read a missing library inside the container as a GPU driver problem before checking the working directory.

With `--cwd /app`, triage job 31893 (2026-12-24) finished on a `csci-lab` desktop with an RTX 2000 Ada (16 GB) and driver 550.163.01 (CUDA 12.4), so the image works with that driver.
Setup (downloading the model and building the container) took 1036 s, and labelling 60 issues took 23 s.
The issues were the 20 newest ai-config issues with each of the labels P1, P2 and P3, with each body cut to 1500 characters.
Qwen3-8B (Q4_K_M), with the prompt in [`triage.py`](../scripts/cluster-llm-pilot/triage.py), matched the existing label on 24 of the 60 issues, against 20 for always answering one label.
Qwen3-8B answered P1 for 50 of the 60 and never answered P3.

- **Do:** put many items in one job, since setup took 97% of that job's 1067 s.
- **Don't:** use Qwen3-8B with that `triage.py` prompt to set priorities.

## Ezra's head-node rule

Ezra, 2026-12-04: "make sure we never compute on the head nodes;
they are only for job submission", and "if you need an interactive terminal on the cluster, request an interactive session on a compute node".
Ezra, 2026-12-23: "don't compute on cluster login nodes", "get an interactive session on a compute node", "or better, submit jobs to the queue".
So submit a queued batch job first, and use an interactive session only for work that needs one.
The heads are `cse-head.cluster.cs.wwu.edu`, `csci-head.cluster.cs.wwu.edu` and `csci-lab-head.cs.wwu.edu` (each runs `COLLECTOR NEGOTIATOR SCHEDD`; checked 2026-12-04).
On a head, run only submission and queue commands (`condor_submit`, `condor_q`, `condor_wait`, `condor_rm`, `condor_status`);
for work that has to be interactive, use `condor_submit -interactive` and work inside that job.
Downloads, clones and small scripts are work too: on 2026-12-23 one session ran `curl` on `csci-lab-head`, and another was started there to clone repositories and run Python ([ai-config#7110](https://github.com/Morrison-Lab/ai-config/issues/7110)).
A Remote Control session with a `/home/` folder can start on `csci-lab-head`, so its brief says what to do on a head node ([`lab-operating-rules`](../shared/workflow/lab-operating-rules.md#remote-control)).
The runner hosts `cf463-01` and `cf463-02` are lab desktops in no pool, not heads (2026-12-04 audit).
`hooks/no-heavy-work-on-head-node.py` denies everything on an HTCondor head, or sent to a `*-head` host over ssh, except the short list in `scripts/lib/head_commands.py`:
queue commands, common shell built-ins, viewing and editing files, light git, `ssh` and `scp`.

- **Do:** write the commands in a script, `condor_submit` it, and read the output file.
- **Don't:** run "just a quick" `curl`, `git clone` or `python3` on the head.

## Load on the lab desktops

`cf463-02` has 15.7 GB of memory, shares its home folder with `cf463-01`, and also runs CI.
On 2026-11-09 several sessions rendered and checked there at once, and Ezra wrote "you're lagging out cf463-02" ([ai-config#5209](https://github.com/Morrison-Lab/ai-config/issues/5209)).

- **Do:** run `uptime` and `free -m` before a render or a checker there, and wait when another one is running.
- **Do:** submit heavy work to the cluster queue instead.
- **Do:** check on a running job, a render or CI on that machine no more often than every 10 minutes.
- **Don't:** start a second render or checker while one runs.

## Route notes (how jobs reach the cluster; not IT instructions)

- Working route: `ssh -p 922 morri313@csci-lab-head` with key `~/.ssh/id_ed25519_condor` from `cf463-02`, `GSSAPIAuthentication=no`, `+CSCI_GrpDesktop = True`.
  Desktops have Apptainer and R, no Quarto; set `request_disk`.
- The other two heads take the same key and `GSSAPIAuthentication=no` from `cf463-02`, on port 22 and by full name:
  `csci-head.cluster.cs.wwu.edu` (checked 2026-12-23) and `cse-head.cluster.cs.wwu.edu` (checked 2026-12-16).
  - **Do:** `ssh -p 22 -i ~/.ssh/id_ed25519_condor -o GSSAPIAuthentication=no morri313@csci-head.cluster.cs.wwu.edu condor_q`.
  - `condor_status` and `condor_q` answered on both heads.
    No GPU job has been submitted to `csci-head` yet, so whether it accepts Ezra's is untested (checked 2026-12-23).
  - **Don't:** reuse port 922, which fails there with "No route to host", or the short name `csci-head`, which `cf463-02` does not resolve.
- Plain `condor_status` does not show GPUs.
  List them with `condor_status -constraint 'TotalGPUs > 0' -af:h Machine State Offline TotalGPUs GPUs GPUs_DeviceName GPUs_GlobalMemoryMb`, where `GPUs` counts the unclaimed ones on a slot.
  Over ssh, put double quotes around the whole remote command, or the remote shell reads `> 0` as a redirect and writes a file named `0`.
- A powered-off machine is still listed as `Unclaimed`, with `Offline` set to `true`, or is listed only by `condor_status -absent`.
  - **Do:** count a GPU as available only when its machine is listed and `Offline` is not `true`.
  - **Don't:** read `State = Unclaimed` as powered on.
  - On 2026-12-24 every GPU slot listed in the `csci-head` pool was offline and the H100 machine (`g-3-0`, 3 H100 of 81 GB) was absent, last heard from 2026-12-22.
    The `csci-lab-head` pool had desktop cards powered on, up to the 24 GB RTX 4090.
  - Whether HTCondor powers a machine back on for a matching job is untested (checked 2026-12-24).
- `quota` is not installed on `cf463-02` (checked 2026-12-23).
- The lab research folder is `/cluster/research-groups/morrison` (5 TB), mounted on `cse-head` and `csci-head` but not on `csci-lab-head` (checked 2026-12-16).
  On a head, use it only for viewing and moving files.
  A glob such as `ls -d /*/*` on a head hangs on `/afs`.
- On the Mac, `cf463-02.cs.wwu.edu` did not resolve with the OpenVPN tunnel down (checked 2026-12-22), so an ssh "Could not resolve hostname" there means checking the VPN first.
  Test with `dscacheutil -q host -a name <host>` or `ssh`, since `host` bypasses the macOS VPN resolver and reports NXDOMAIN even when the tunnel is up (checked 2026-12-16).
- Execute nodes mount the NFS home, and jobs run as the submitter (`condor-batch` once ran jobs in the home with `should_transfer_files = NO`).
  So a credential file already in the home is readable by a job under the same Unix permissions as on the head.
  A value passed through the submit file's `environment` is different: it lands in the job ClassAd, which any pool user can read with `condor_q -l`.
  Check this before calling a design a credential exposure (gha#2247, 2026-11-30).
- `condor-batch` in `Morrison-Lab/gha` (the `condor-batch` composite action) is the CI route: one HTCondor job per workflow job, on `cse-head.cluster.cs.wwu.edu`.
- "Migrate to clusters", said of CI, means that route or a job in `cluster-checks.yml`.
  It does not mean `vars.CI_RUNNER`, which selects the lab's self-hosted runner pool ([ai-config#5183](https://github.com/Morrison-Lab/ai-config/issues/5183)).
  - **Do:** port each check to an HTCondor job, as [lds#2247](https://github.com/Morrison-Lab/lds/issues/2247) plans.
  - **Don't:** change a job's `runs-on` from a GitHub-hosted label to `vars.CI_RUNNER`.
    GitHub-hosted runners are free for public repositories, and [lds#2246](https://github.com/Morrison-Lab/lds/pull/2246), which proposed this, was closed without merging on 2026-11-09.

## Known deviation to fix

`condor-batch` copies the whole checkout to the NFS home and runs the job there (`should_transfer_files = NO`), with `.uvpy`, `.uvcache` and render outputs on the home.
That contradicts item 4 and filled the 5 GB home quota on 2026-11-03 and 2026-11-04.
The fix is to stage a small tarball with HTCondor file transfer and run in the execute node's scratch directory.
