#!/usr/bin/env bash
# Inject a scenario's fault: runs the "inject" commands in meta.json from the scenario dir.
# Usage: ./inject.sh s12-service-env-collision
set -euo pipefail
d="$(cd "$(dirname "$0")" && pwd)/scenarios/$1"
python3 -c "import json,sys;print('\n'.join(json.load(open(sys.argv[1]))['inject']))" "$d/meta.json" |
while read -r cmd; do echo "+ $cmd"; (cd "$d" && eval "$cmd"); done
