#!/usr/bin/env bash
# Freeze the observable cluster state into scenarios/<id>/snapshot/ so agents can be
# evaluated offline (deterministic replay of read-only kubectl commands).
# Usage: ./capture.sh <scenario-dir-name> [namespace=llm]
set -uo pipefail
cd "$(dirname "$0")"
NS=${2:-llm}; OUT="scenarios/$1/snapshot"; rm -rf "$OUT"; mkdir -p "$OUT"
save() { local key="$1"; shift; local f="$OUT/$(echo "$key" | tr ' /' '__').txt"
         { echo "\$ kubectl $key"; "$@" 2>&1; } > "$f"; }
K="kubectl -n $NS"
save "get pods -o wide"            $K get pods -o wide
save "get all"                     $K get all
save "get events"                  $K get events --sort-by=.lastTimestamp
save "get pvc"                     $K get pvc
save "get svc"                     $K get svc
save "get endpoints"               $K get endpointslices
save "get configmaps"              $K get configmaps
save "get secrets"                 $K get secrets
save "get nodes -o wide"           kubectl get nodes -o wide
save "get storageclass"            kubectl get storageclass
save "get storageclass -o yaml"    kubectl get storageclass -o yaml
for n in $(kubectl get nodes -o name); do save "describe $n" kubectl describe $n; done
for kind in deployment replicaset statefulset job pvc service pod leaderworkerset; do
  for o in $($K get $kind -o name 2>/dev/null); do
    save "describe $o" $K describe $o
    save "get $o -o yaml" $K get $o -o yaml
  done
done
for p in $($K get pods -o name); do
  for c in $($K get $p -o jsonpath='{.spec.initContainers[*].name} {.spec.containers[*].name}'); do
    save "logs $p -c $c"            $K logs $p -c $c --tail=300
    save "logs $p -c $c --previous" $K logs $p -c $c --previous --tail=300
  done
done
# controllers in other namespaces (e.g., LWS) that agents may inspect
for ns in lws-system; do
  kubectl get ns $ns >/dev/null 2>&1 || continue
  save "get pods -o wide -n $ns" kubectl -n $ns get pods -o wide
  for p in $(kubectl -n $ns get pods -o name); do
    save "describe $p" kubectl -n $ns describe $p
    for c in $(kubectl -n $ns get $p -o jsonpath='{.spec.containers[*].name}'); do
      save "logs $p -c $c" kubectl -n $ns logs $p -c $c --tail=300
    done
  done
done
date -u +%FT%TZ > "$OUT/_captured_at"
echo "captured $(ls "$OUT" | wc -l | tr -d ' ') files -> $OUT"
