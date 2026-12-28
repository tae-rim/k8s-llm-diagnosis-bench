#!/usr/bin/env bash
# Start the load generator inside the cluster. Usage: tools/loadgen-pod.sh [THREADS] [MAX_TOKENS] [DURATION]
set -e; cd "$(dirname "$0")"
kubectl -n llm delete pod loadgen --ignore-not-found --wait=true >/dev/null
kubectl -n llm create configmap loadgen --from-file=loadgen.py --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n llm run loadgen --image=python:3.12-slim --restart=Never \
  --env="THREADS=${1:-4}" --env="MAX_TOKENS=${2:-32}" --env="DURATION=${3:-300}" \
  --overrides='{"spec":{"containers":[{"name":"loadgen","image":"python:3.12-slim","command":["python","-u","/app/loadgen.py"],"env":[{"name":"THREADS","value":"'"${1:-4}"'"},{"name":"MAX_TOKENS","value":"'"${2:-32}"'"},{"name":"DURATION","value":"'"${3:-300}"'"},{"name":"PROMPT_REPEAT","value":"'"${4:-0}"'"}],"volumeMounts":[{"name":"app","mountPath":"/app"}]}],"volumes":[{"name":"app","configMap":{"name":"loadgen"}}]}}' >/dev/null
kubectl -n llm wait --for=condition=Ready pod/loadgen --timeout=180s >/dev/null && echo "loadgen running"
