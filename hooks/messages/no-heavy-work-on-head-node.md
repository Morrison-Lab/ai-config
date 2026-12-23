Head (login) nodes are for job submission only (Ezra, 2026-12-04 and 2026-12-23: "don't compute on cluster login nodes").
Downloads, clones and small scripts count.

Preferred: put the command in a script and submit it to the queue, bundled into one job rather than many tiny ones:

    condor_submit job.sub

Otherwise, get an interactive session on a compute node and run the command inside it:

    condor_submit -interactive -append 'request_cpus=4' -append 'request_memory=8G'

Allowed on the head: `condor_*` and SLURM queue commands, common shell built-ins, viewing and editing files, light git (status, diff, commit, push, fetch), `ssh` and `scp` (the full list is in `scripts/lib/head_commands.py`).
