#!/bin/bash
set -uo pipefail
k="kubectl --context k3d-labs-infra"
echo "=== $(date +%H:%M:%S) $1"
$k get nodes -L pool --no-headers
if [ "$1" = durante ]; then
  $k get pods -A -o wide --no-headers | awk '$1 ~ /^tenant/ && $2 !~ /postgresql/ {print $1, $2, $3, $4, $5, $0 ~ /ago\)/ ? $8 : $6, $0 ~ /ago\)/ ? $10 : $8}' | grep -vE ' 1/1 Running 0 '
  exit 0
fi
for motivo in TriggeredScaleUp ScaleDown Unhealthy BackOff NodeNotReady FailedScheduling Killing; do
  echo "--- $motivo"
  $k get events -A --field-selector "reason=$motivo" --sort-by=.lastTimestamp --no-headers \
    -o custom-columns='H:.lastTimestamp,NS:.involvedObject.namespace,O:.involvedObject.name,N:.count,M:.message' > /tmp/eventos.txt
  echo "total: $(wc -l < /tmp/eventos.txt)"
  tail -14 /tmp/eventos.txt | cut -c1-230
done
exit 0
