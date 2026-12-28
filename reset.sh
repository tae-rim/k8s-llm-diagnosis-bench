#!/usr/bin/env bash
# Restore the healthy baseline: delete namespace, re-apply base, wait until Ready.
set -euo pipefail
cd "$(dirname "$0")"
kubectl delete ns llm --wait=true --ignore-not-found >/dev/null
kubectl apply -f base/vllm.yaml >/dev/null
kubectl -n llm rollout status deploy/llm-server --timeout=600s
