#!/usr/bin/env bash
# reset -> inject -> wait for the failure to settle -> capture snapshot.
# Usage: ./reproduce.sh <scenario-dir> [settle_seconds=150]
set -uo pipefail
cd "$(dirname "$0")"
S=$1; SETTLE=${2:-150}
echo "== $S $(date +%T) reset"; ./reset.sh >/dev/null || { echo "reset failed"; exit 1; }
[ "$S" != "s00-healthy" ] && ./inject.sh "$S"
t0=$(date +%s)
while [ $(( $(date +%s) - t0 )) -lt "$SETTLE" ]; do
  # stop early once the newest pod has restarted twice (CrashLoop established)
  r=$(kubectl -n llm get pods --sort-by=.metadata.creationTimestamp -o jsonpath='{range .items[*]}{.status.containerStatuses[0].restartCount}{"\n"}{end}' 2>/dev/null | tail -1)
  [ "${r:-0}" -ge 2 ] && break
  sleep 5
done
./capture.sh "$S"
