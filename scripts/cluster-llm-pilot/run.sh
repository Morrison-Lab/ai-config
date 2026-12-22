#!/usr/bin/env bash
# HTCondor executable for the LLM pilot. Usage: run.sh probe|triage
# Everything large stays under the execute node's scratch directory.
set -euo pipefail

mode=${1:?usage: run.sh probe|triage}
scratch=${_CONDOR_SCRATCH_DIR:?run this as an HTCondor job}

# Refuse a network filesystem: weights there would count against someone's quota.
fstype=$(df -P -T "$scratch" | awk 'NR==2 {print $2}')
case $fstype in
  nfs*) echo "scratch is on $fstype; stopping" >&2; exit 1 ;;
esac

work=$scratch/work
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/home" "$work/tmp" "$work/cache"
export HOME=$work/home TMPDIR=$work/tmp XDG_CACHE_HOME=$work/cache
export HF_HOME=$work/cache/hf
export APPTAINER_CACHEDIR=$work/cache/apptainer APPTAINER_TMPDIR=$work/tmp

model_url=${MODEL_URL:-https://huggingface.co/Qwen/Qwen3-8B-GGUF/resolve/main/Qwen3-8B-Q4_K_M.gguf}
image=${IMAGE:-docker://ghcr.io/ggml-org/llama.cpp:server-cuda}
port=${PORT:-$((20000 + RANDOM % 20000))}

{
  hostname
  df -h -T "$scratch"
  nvidia-smi --query-gpu=name,memory.total --format=csv
  apptainer --version
  python3 --version
} > node_info.txt

if [[ $mode == probe ]]; then
  for url in https://huggingface.co https://ghcr.io/v2/; do
    code=$(curl -s -o /dev/null -m 30 -w '%{http_code}' "$url") || code=unreachable
    echo "$url $code" >> node_info.txt
  done
  exit 0
fi

start=$SECONDS
curl -sSfL -o "$work/model.gguf" "$model_url"
apptainer pull "$work/llama.sif" "$image"
echo "setup_seconds $((SECONDS - start))" >> node_info.txt

# The server lives only as long as this job.
apptainer run --nv --no-home --bind "$work" "$work/llama.sif" \
  -m "$work/model.gguf" --host 127.0.0.1 --port "$port" \
  -ngl 99 -c 4096 --jinja > "$work/server.log" 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true; rm -rf "$work"' EXIT

if ! python3 triage.py "http://127.0.0.1:$port" issues.jsonl results.json; then
  tail -n 40 "$work/server.log" >&2
  exit 1
fi
