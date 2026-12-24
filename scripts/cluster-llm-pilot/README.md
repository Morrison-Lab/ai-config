# Cluster LLM pilot

Pilot for [ai-config#6988](https://github.com/Morrison-Lab/ai-config/issues/6988):
one HTCondor job that triages labelled issues with an open-weight model.
Read [the cluster rules](../../memories/wwu-cs-it-instructions.md) first.

1. On your own machine: `python3 fetch_issues.py issues.jsonl`.
2. Copy this directory to a small directory on `csci-head`.
3. On the head, run only queue commands: `condor_submit probe.sub`.
4. Read `node_info.txt`, then `condor_submit triage.sub`.
5. Copy back `results.json` and `node_info.txt`.
   `node_info.txt` holds home usage before and after the job.
   It comes from `quota`, or from `df` where `quota` is missing.
   `df` reports the whole filesystem, so other writes to it show up too.

On the `csci-lab` pool, add `+CSCI_GrpDesktop = True` above `queue` in each submit file.
A held job shows its reason in `condor_q -hold`; remove it with `condor_rm`.
