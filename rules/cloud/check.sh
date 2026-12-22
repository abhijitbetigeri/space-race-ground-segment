#!/usr/bin/env bash
# Runs inside a cloud job (see cloud/submit.sh), in a directory holding a copy of
# the Bend sources: install Bend, check every law, print the sample answers,
# and optionally break the code on purpose to see the laws catch it.
#
#   BREAKS=1   after the check, apply each entry of cloud/breaks.json to its own
#              copy of the sources (one deliberate bug per copy) and check that
#              copy. Every copy must print SOME PROOFS FAIL, and the first proof
#              to fail must be one the entry expects.
#   VERDICT=1  also install Lean in the job and recheck with `bend PROOF.bend --verdict`,
#              Bend's small kernel that has a proof in Lean (about a minute more).
#   SHOW=N     lines of checker output to print per run (default 40)
#
# Exit status: 0 only if the sources print ALL PROOFS CHECK, every law has a
# proof, the samples run, and (with BREAKS=1) every broken copy fails as expected.
set -uo pipefail
export BEND_NO_TELEMETRY=1 PATH="$HOME/.bend/bin:$PATH"
if ! command -v bend > /dev/null 2>&1; then
  curl -fsSL https://bend-lang.com/install.sh | sh > /dev/null 2>&1 || { echo "Bend install failed"; exit 2; }
fi
echo "--- $(bend version)"
plain() { sed 's/\x1b\[[0-9;]*m//g'; }
rc=0

out=$(bend PROOF.bend 2>&1 | plain); status=${PIPESTATUS[0]}
printf '%s\n' "$out" | head -n "${SHOW:-40}"
laws=$(grep -c '^law ' LAWS.bend); proofs=$(grep -c '^def Laws\.' PROOF.bend)
echo "--- bend PROOF.bend: exit $status; laws: $laws; proofs: $proofs"
[ "$status" = 0 ] && printf '%s\n' "$out" | grep -q '^ALL PROOFS CHECK' || rc=1
[ "$laws" = "$proofs" ] || rc=1
if grep -n -E '@unsafe|\?[A-Za-z_]+|^def [A-Za-z_.]+\?' gates.bend PROOF.bend LAWS.bend | grep -v '^[^:]*:[0-9]*:#'; then
  echo "--- an @unsafe def or an open goal is present"; rc=1
fi

if [ -f selfcheck.bend ]; then
  if bend selfcheck.bend > /tmp/samples.txt 2> /tmp/samples.err; then
    echo "--- bend selfcheck.bend: $(wc -l < /tmp/samples.txt | tr -d ' ') samples"
    cat /tmp/samples.txt
  else
    echo "--- bend selfcheck.bend failed"; plain < /tmp/samples.err | head -n 40; rc=1
  fi
fi

if [ "${VERDICT:-0}" = 1 ]; then
  # Second check, with Bend's small kernel that has a proof in Lean. Lean is
  # installed here, in the job, and nowhere else.
  export PATH="$HOME/.elan/bin:$PATH"
  asked=$(bend PROOF.bend --verdict 2>&1 | plain | grep -i 'lean' | grep -oE '[0-9]+\.[0-9]+\.[0-9]+(-rc[0-9]+)?' | head -n 1)
  lean_version="${LEAN_VERSION:-${asked:-4.34.0}}"
  if curl -sSf https://elan.lean-lang.org/elan-init.sh -o /tmp/elan-init.sh \
      && sh /tmp/elan-init.sh -y --default-toolchain "leanprover/lean4:v$lean_version" > /tmp/elan.log 2>&1 \
      && lean --version; then
    vout=$(bend PROOF.bend --verdict 2>&1 | plain); vstatus=${PIPESTATUS[0]}
    printf '%s\n' "$vout" | head -n "${SHOW:-40}"
    echo "--- bend PROOF.bend --verdict: exit $vstatus"
    [ "$vstatus" = 0 ] || rc=1
  else
    echo "--- bend PROOF.bend --verdict: NOT RUN (Lean $lean_version could not be installed)"; tail -n 5 /tmp/elan.log 2> /dev/null; rc=1
  fi
fi

if [ "${BREAKS:-0}" = 1 ]; then
  python3 - <<'PY' || { echo "could not prepare the broken copies"; exit 2; }
import json, pathlib, shutil, sys
here = pathlib.Path('.').resolve()
out = pathlib.Path('/tmp/breaks')
shutil.rmtree(out, ignore_errors=True)
out.mkdir()
names = []
for b in json.load(open('cloud/breaks.json')):
    d = out / b['name']
    shutil.copytree(here, d, ignore=shutil.ignore_patterns('build', '__pycache__'))
    f = d / b['file']
    text = f.read_text()
    if text.count(b['old']) != 1:
        sys.exit(f"{b['name']}: `old` occurs {text.count(b['old'])} times in {b['file']}, not once")
    f.write_text(text.replace(b['old'], b['new']))
    (d / 'EXPECT.txt').write_text('\n'.join(b['expect']) + '\n')
    names.append(b['name'])
(out / 'names.txt').write_text('\n'.join(names) + '\n')
PY
  n=0; caught=0
  while read -r name; do
    n=$((n + 1))
    bout=$(cd "/tmp/breaks/$name" && bend PROOF.bend 2>&1 | plain)
    # The checker prints the failing def's source line under "Location:".
    where=$(printf '%s\n' "$bout" | grep -m1 -o -E '(def|law) [A-Za-z_.]+' | sed -E 's/^(def|law) (Laws\.)?//')
    [ -n "$where" ] || where=$(cd "/tmp/breaks/$name" && line=$(printf '%s\n' "$bout" | grep -m1 -o -E '^ *[0-9]+>\|' | tr -dc '0-9') && [ -n "$line" ] && head -n "$line" PROOF.bend | grep -E '^def ' | tail -n 1 | sed -E 's/^def (Laws\.)?([A-Za-z_.]+).*/\2/')
    if printf '%s\n' "$bout" | grep -q '^SOME PROOFS FAIL' && ! printf '%s\n' "$bout" | grep -q '^ALL PROOFS CHECK'; then
      if grep -q -x -- "${where:-none}" "/tmp/breaks/$name/EXPECT.txt"; then
        echo "BREAK $name: SOME PROOFS FAIL at ${where} (expected)"; caught=$((caught + 1))
      else
        echo "BREAK $name: SOME PROOFS FAIL at ${where:-?} (expected one of: $(tr '\n' ' ' < "/tmp/breaks/$name/EXPECT.txt"))"
        printf '%s\n' "$bout" | head -n 14 | sed 's/^/    /'; rc=1
      fi
    else
      echo "BREAK $name: NOT CAUGHT"; printf '%s\n' "$bout" | head -n 6 | sed 's/^/    /'; rc=1
    fi
  done < /tmp/breaks/names.txt
  echo "--- breaks: $caught of $n caught where expected"
fi

[ "$rc" = 0 ] && echo "RESULT: PASS" || echo "RESULT: FAIL"
exit $rc
