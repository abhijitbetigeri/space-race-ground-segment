#!/usr/bin/env bash
# Check the proofs on Hugging Face Jobs (cloud CPU) instead of on this machine.
#
#   rules/cloud/submit.sh              # bend PROOF.bend + the sample answers
#   BREAKS=1 rules/cloud/submit.sh     # the same, then break each rule on purpose
#   VERDICT=1 rules/cloud/submit.sh    # the same, then recheck with the Lean-proven kernel
#
#   FLAVOR=cpu-basic   job hardware (cpu-basic is enough: the check takes seconds)
#   TIMEOUT=10m        hard cap on the job
#   SRC=<dir>          send the sources from this directory instead of rules/
#   HF=<path>          the Hugging Face CLI, if `hf` is not on PATH
#
# The Bend sources and cloud/check.sh travel as a tarball in the job's
# environment and are unpacked in /work, where check.sh runs. Nothing else is
# sent: no limits, no Python, no data. Needs `hf auth login` once.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
HF="${HF:-$(command -v hf || true)}"
[ -n "$HF" ] || { echo "the Hugging Face CLI (hf) is not on PATH: pip install -U huggingface_hub, or set HF=<path to hf>" >&2; exit 2; }
payload=$(cd "${SRC:-.}" && COPYFILE_DISABLE=1 tar czf - --no-xattrs gates.bend cli.bend selfcheck.bend LAWS.bend PROOF.bend cloud/check.sh cloud/breaks.json | base64 | tr -d '\n')
envs=(); i=0
while [ -n "$payload" ]; do envs+=(-e "P$i=${payload:0:60000}"); payload="${payload:60000}"; i=$((i + 1)); done
envs+=(-e "PN=$i" -e "BREAKS=${BREAKS:-0}" -e "VERDICT=${VERDICT:-0}" -e "SHOW=${SHOW:-40}")
digest=$(cloud/stamp.sh digest); OUT=$(mktemp)
"$HF" jobs run --flavor "${FLAVOR:-cpu-basic}" --timeout "${TIMEOUT:-10m}" "${envs[@]}" "${IMAGE:-python:3.12}" \
  bash -c 'mkdir -p /work && cd /work && for i in $(seq 0 $((PN - 1))); do eval "printf %s \"\$P$i\""; done | base64 -d | tar xzf - && bash cloud/check.sh' | tee "$OUT"
# Stamp the sources that were sent, if they passed and have not changed since.
if [ -z "${SRC:-}" ] && grep -q '^RESULT: PASS' "$OUT" && [ "$digest" = "$(cloud/stamp.sh digest)" ]; then
  echo "$digest" > PROVED; echo "stamped rules/PROVED"
fi
