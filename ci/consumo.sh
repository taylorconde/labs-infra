#!/bin/bash
set -uo pipefail
k="kubectl --context k3d-labs-infra"
free -m | awk '/Mem:/ {print "memória da máquina: usada " $3 " MB, disponível " $7 " MB"}'
$k get nodes -L pool --no-headers | awk '{print $1, $2, $NF}'
$k get pods -A --no-headers | awk '$1 ~ /^tenant/ {print $4}' | sort | uniq -c
[ "${1:-}" = resumo ] && exit 0
docker stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.CPUPerc}}'
$k top pods -A --sort-by=memory > /tmp/top.txt
head -20 /tmp/top.txt
exit 0
