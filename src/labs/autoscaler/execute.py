import json
import logging
import time
from datetime import UTC, datetime

from .. import nodes
from ..config import Settings
from ..shell import CommandError, kubectl
from . import snapshot
from .model import Node, Pod, Snapshot

log = logging.getLogger("autoscaler")


def observe(last_change: float) -> Snapshot:
    return snapshot.build(
        json.loads(kubectl("get", "nodes", "-o", "json")),
        json.loads(kubectl("get", "pods", "-A", "-o", "json")),
        now=time.time(),
        last_change=last_change,
    )


def scale_up(pod: Pod, settings: Settings) -> str:
    log.info("pod sem lugar: %s/%s; criando nó burst", pod.namespace, pod.name)
    _event("Pod", pod.name, pod.namespace, "TriggeredScaleUp", "pod triggered scale-up: [{burst 0->1 (max: 1)}]")
    name = nodes.create("burst", settings)
    log.info("nó criado: %s", name)
    return name


def scale_down(node: Node, pods: tuple[Pod, ...]) -> bool:
    log.info("os pods de %s cabem nos outros nós; removendo", node.name)
    _event("Node", node.name, "default", "ScaleDown", "marked the node as toBeDeleted/unschedulable")
    for pod in pods:
        if pod.node == node.name and not pod.daemonset:
            _event("Pod", pod.name, pod.namespace, "ScaleDown", "deleting pod for node scale down")
    try:
        nodes.remove(node.name)
    except CommandError as error:
        log.warning("remoção desfeita: %s", error)
        _event("Node", node.name, "default", "ScaleDownFailed", "failed to drain the node, aborting ScaleDown")
        return False
    _event("Node", node.name, "default", "ScaleDown", "node removed by cluster autoscaler")
    log.info("nó removido: %s", node.name)
    return True


def _event(kind: str, name: str, namespace: str, reason: str, message: str) -> None:
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    involved = {"kind": kind, "name": name, "apiVersion": "v1"}
    if kind == "Pod":
        involved["namespace"] = namespace
    uid = kubectl(
        "get", kind.lower(), name, "-n", namespace, "--ignore-not-found", "-o", "jsonpath={.metadata.uid}"
    )  # fmt: skip
    if uid:
        involved["uid"] = uid
    event = {
        "apiVersion": "v1",
        "kind": "Event",
        "metadata": {"generateName": "cluster-autoscaler-", "namespace": namespace},
        "involvedObject": involved,
        "reason": reason,
        "message": message,
        "type": "Warning" if reason.endswith("Failed") else "Normal",
        "source": {"component": "cluster-autoscaler"},
        "firstTimestamp": now,
        "lastTimestamp": now,
        "count": 1,
    }
    kubectl("create", "-f", "-", stdin=json.dumps(event))
