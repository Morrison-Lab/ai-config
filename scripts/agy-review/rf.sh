#!/bin/bash
# usage: [MODEL=<agy model>] rf.sh owner/repo pr "extra prompt"
# A set MODEL replaces the chain below with that one model (ai-config#4815).
# Tries agy models in order (Gemini Argon, then Gemini 3.8 Flash, then Opus, then GPT-OSS).
# Argon and Flash 3.8 have separate quotas (Ezra, 2026-11-11, ai-config#5291), so an exhausted Argon falls to Flash.
# It posts the first read that is a real review: a verdict as last line, no agy error, not a plan.
d=$(cd "$(dirname "$0")" && pwd); cd "$d"
slug=$1; pr=$2; extra=$3
tail_note=" Do not write a plan, do not create artifacts, do not ask questions or request approval: answer in one pass with the review itself. List every finding, wording and style nits included, each in at most 3 lines with the quoted passage. Keep the answer under 3000 characters. Write in the active voice and name who acts. If an earlier review round left findings, mark each one fixed, rebutted, or still open against this head; never report a question as unsettled. The last line must be exactly VERDICT: FINDINGS if you list any finding at all, or exactly VERDICT: CLEAN if there is none (then write no Findings heading and say only that nothing was found)."
f="out-${slug//\//_}-$pr.txt"
real_read() {
  grep -q '^VERDICT: ' "$f" || return 1
  [ "$(grep -o '^VERDICT: [A-Z]*' "$f" | sort -u | wc -l)" -eq 1 ] || return 1
  body=$(awk 'NR>2' "$f")
  echo "$body" | grep -v -E '^[[:space:]]*([0-9]+\.|[-*>])' | grep -q -i -E -f "$d/error-patterns.txt" && return 1
  if grep -q '^VERDICT: FINDINGS' "$f"; then [ "${#body}" -ge 200 ] || return 1; else [ "${#body}" -ge 30 ] || return 1; fi
  echo "$body" | grep -q -i -E 'awaiting (your )?(approval|confirmation)|please (approve|confirm)|implementation plan|should I proceed|do you want me to|let me know (if|whether)' && return 1
  last=$(echo "$body" | grep -v '^\s*$' | grep -v -E '^\*\*(Stopping Point|Status)' | tail -1)
  case "$last" in "VERDICT: CLEAN"|"VERDICT: FINDINGS") return 0;; esac
  return 1
}
specs=("gemini-4-argon-medium|Argon: Gemini 4 Argon (Medium) via Antigravity \`agy\` 1.3.5" "gemini-3.8-flash-medium|Gemini 3.8 Flash (Medium) via Antigravity \`agy\` 1.3.5, standing in" "claude-opus-5-5-medium|Claude Opus 5.5 via Antigravity \`agy\` 1.3.5, standing in" "gpt-oss-120b-medium|GPT-OSS 120B via Antigravity \`agy\` 1.3.5")
[ -n "${MODEL:-}" ] && specs=("$MODEL|$MODEL via Antigravity \`agy\`")
for spec in "${specs[@]}"; do
  model=${spec%%|*}; name=${spec#*|}
  MODEL=$model bash argon.sh "$slug" "$pr" "$extra$tail_note" >/dev/null 2>&1
  if real_read; then
    post_out=$(MODEL_LABEL="$name" bash post.sh "$slug" "$pr"); post_rc=$?
    echo "$post_out"
    if [ "$post_rc" -eq 4 ]; then echo "model $model read refused by post.sh (CLEAN that lists notes); trying the next model"; continue; fi
    if [ "$post_rc" -eq 5 ]; then echo "diff was truncated, so no model can post a CLEAN here; use bigread.py"; exit 1; fi
    [ "$post_rc" -eq 0 ] || { echo "post.sh failed (exit $post_rc) for $slug#$pr; read not posted"; exit 1; }
    case "$post_out" in SKIP*) echo "read not posted for $slug#$pr"; exit 2;; esac
    echo "model=$model head=$(sed -n 1p $f | cut -c7-13) verdict=$(grep -o '^VERDICT: [A-Z]*' $f | tail -1)"
    exit 0
  fi
  echo "model $model gave no real review: $(grep -o 'short_error[^,]*' $f | head -1)"
done
echo "ALL MODELS FAILED for $slug#$pr"
exit 1
