#!/bin/bash
set -uo pipefail
k="kubectl --context k3d-labs-infra"
$k get nodes -o wide
$k get pods -A -o wide
$k get events -A --sort-by=.lastTimestamp | tail -60
for ns in $($k get ns -o name | grep tenant | cut -d/ -f2); do
  for app in pgbouncer redis dagster-code dagster-webserver dagster-daemon celery-worker; do
    echo "=== $ns $app"
    $k logs -n "$ns" "deployment/$app" --tail=15 --all-containers 2>&1
  done
done
