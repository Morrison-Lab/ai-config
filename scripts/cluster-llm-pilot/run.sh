#!/usr/bin/env bash
# HTCondor executable for the LLM pilot. Usage: run.sh probe|triage
# Everything large stays under the execute node's scratch directory.
set -euo pipefail

mode=${1:-}
# Anything else would fall through to triage, which downloads the model.
case $mode in
  probe | triage) ;;
  *) echo "usage: run.sh probe|triage" >&2; exit 2 ;;
esac
scratch=${_CONDOR_SCRATCH_DIR:?run this as an HTCondor job}

# A missing transfer_output_files entry puts the job on hold, so create them first.
: > node_info.txt
if [[ $mode == triage ]]; then
  # triage.py overwrites this, so a copied-back file with an error means it never finished.
  echo '{"error": "run did not finish; see triage.err"}' > results.json
fi

# Accept only a known local filesystem. A network one (NFS, Lustre, GPFS, CIFS)
# would put the weights on shared storage, against someone's quota.
fstype=$(df -P -T "$scratch" | awk 'NR==2 {print $2}')
case $fstype in
  ext2 | ext3 | ext4 | xfs | btrfs | zfs | tmpfs) ;;
  *) echo "scratch is on '$fstype', not a known local filesystem; stopping" >&2; exit 1 ;;
esac

# Read here because the head node runs queue commands only.
record_quota() {
  echo "home quota ($1):"
  # The time limits keep a stale home mount from hanging the job.
  timeout 60 quota -s || echo "quota command failed"
  # A node may have no quota command, and df of the home shows its size limit too.
  # HOME points at scratch by the second call, so look the real home up.
  timeout 60 df -P "$(getent passwd "$(id -un)" | cut -d: -f6)" || echo "df of the home failed"
} 2>&1
record_quota before >> node_info.txt

work=$scratch/work
server=
cleanup() {
  if [[ -n $server ]]; then
    kill "$server" 2>/dev/null || true
    wait "$server" 2>/dev/null || true
  fi
  # A leftover file must not cost the quota record; HTCondor removes scratch anyway.
  rm -rf "$work" || echo "cleanup of $work failed" >&2
  record_quota after >> "$scratch/node_info.txt"
}
trap cleanup EXIT
mkdir -p "$work/home" "$work/tmp" "$work/cache"
export HOME=$work/home TMPDIR=$work/tmp XDG_CACHE_HOME=$work/cache
export HF_HOME=$work/cache/hf
export APPTAINER_CACHEDIR=$work/cache/apptainer APPTAINER_TMPDIR=$work/tmp
export APPTAINER_CONFIGDIR=$work/home/.apptainer

revision=7c41481f57cb95916b40956ab2f0b139b296d974
model_url=${MODEL_URL:-https://huggingface.co/Qwen/Qwen3-8B-GGUF/resolve/$revision/Qwen3-8B-Q4_K_M.gguf}
# This tag moves, so each run records the server's version in node_info.txt.
image=${IMAGE:-docker://ghcr.io/ggml-org/llama.cpp:server-cuda}
port=${PORT:-$((20000 + RANDOM % 20000))}

{
  hostname
  df -h -T "$scratch"
  nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
  apptainer --version
  python3 --version
} >> node_info.txt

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
# The server finds its own libraries through its current directory, so it must start in /app.
# Docker starts there, but apptainer keeps the job's directory unless told.
# An IMAGE override must keep its server in /app too.
apptainer run --no-home --cwd /app "$work/llama.sif" --version >> node_info.txt 2>&1

# The key stops triage.py from talking to another job's server on a shared port.
# llama-server reads it from LLAMA_API_KEY (its --api-key variable), and apptainer
# passes the host environment through, so it stays off the command line.
LLAMA_API_KEY=$(head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n')
export LLAMA_API_KEY

# The server lives only as long as this job.
# Naming the device makes the server fail instead of falling back to the CPU.
apptainer run --nv --no-home --cwd /app --bind "$work" "$work/llama.sif" \
  -m "$work/model.gguf" --host 127.0.0.1 --port "$port" \
  --device CUDA0 -ngl 99 -c 4096 --jinja > "$work/server.log" 2>&1 &
server=$!

fail() {
  echo "$1" >&2
  tail -n 40 "$work/server.log" >&2
  exit 1
}

ready=
for _ in $(seq 120); do
  kill -0 "$server" 2>/dev/null || fail "model server exited early"
  # /health needs no key, so another job's server on this port would pass it.
  # /props needs ours (/v1/models does not on older servers). The header goes on
  # stdin to keep the key out of ps.
  if printf 'header = "Authorization: Bearer %s"\n' "$LLAMA_API_KEY" |
    curl -K - -sf -m 10 -o /dev/null "http://127.0.0.1:$port/props"; then
    ready=1
    break
  fi
  sleep 5
done
[[ -n $ready ]] || fail "model server did not become ready"

python3 triage.py "http://127.0.0.1:$port" issues.jsonl results.json || fail "triage failed"
