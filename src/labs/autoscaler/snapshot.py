import re
from datetime import datetime

from ..config import SAFE_TO_EVICT
from .model import Node, Pod, Snapshot

UNITS = {
    "": 1,
    "k": 10**3,
    "M": 10**6,
    "G": 10**9,
    "Ki": 2**10,
    "Mi": 2**20,
    "Gi": 2**30,
}


def parse_memory(value: str) -> int:
    match = re.fullmatch(r"(\d+)([A-Za-z]*)", value)
    if not match or match[2] not in UNITS:
        raise ValueError(f"quantidade de memória desconhecida: {value!r}")
    return int(match[1]) * UNITS[match[2]]


def build(nodes: dict, pods: dict, now: float, last_change: float) -> Snapshot:
    managed = tuple(_node(n) for n in nodes["items"] if n["metadata"]["labels"].get("pool") in ("base", "burst"))
    names = {n.name for n in managed}
    parsed = (_pod(p) for p in pods["items"] if p["status"].get("phase") not in ("Succeeded", "Failed"))
    relevant = tuple(p for p in parsed if p.node in names or p.unschedulable_since is not None)
    return Snapshot(now=now, last_change=last_change, nodes=managed, pods=relevant)


def _node(raw: dict) -> Node:
    return Node(
        name=raw["metadata"]["name"],
        pool=raw["metadata"]["labels"]["pool"],
        memory=parse_memory(raw["status"]["allocatable"]["memory"]),
        schedulable=not raw["spec"].get("unschedulable", False),
    )


def _pod(raw: dict) -> Pod:
    meta, spec = raw["metadata"], raw["spec"]
    return Pod(
        namespace=meta["namespace"],
        name=meta["name"],
        app=meta.get("labels", {}).get("app.kubernetes.io/name", ""),
        memory=max(
            sum(_request(c) for c in spec["containers"]),
            max((_request(c) for c in spec.get("initContainers", [])), default=0),
        ),
        node=spec.get("nodeName"),
        unschedulable_since=_unschedulable_since(raw["status"]),
        daemonset=any(o["kind"] == "DaemonSet" for o in meta.get("ownerReferences", [])),
        safe_to_evict=meta.get("annotations", {}).get(SAFE_TO_EVICT) != "false",
    )


def _request(container: dict) -> int:
    return parse_memory(container.get("resources", {}).get("requests", {}).get("memory", "0"))


def _unschedulable_since(status: dict) -> float | None:
    for condition in status.get("conditions", []):
        if condition["type"] == "PodScheduled" and condition.get("reason") == "Unschedulable":
            return datetime.fromisoformat(condition["lastTransitionTime"]).timestamp()
    return None
