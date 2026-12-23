#!/usr/bin/env bash
# Which exact rules were proved. submit.sh writes the stamp after a passing check; deploy and the tests compare it.
#
#   stamp.sh digest    print the digest of the sources as they are now
#   stamp.sh check     exit 0 only if these sources are the proved ones
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
now=$(cat gates.bend cli.bend LAWS.bend PROOF.bend | openssl dgst -sha256 -r | cut -d' ' -f1)
case "${1:-check}" in
  digest) echo "$now" ;;
  check) [ "$now" = "$(cat PROVED 2>/dev/null)" ] || { echo "the rules changed since they were last proved: run rules/cloud/submit.sh" >&2; exit 1; } ;;
esac
