from dataclasses import dataclass


@dataclass(frozen=True)
class Node:
    name: str
    pool: str
    memory: int
    schedulable: bool = True


@dataclass(frozen=True)
class Pod:
    namespace: str
    name: str
    app: str
    memory: int
    node: str | None = None
    unschedulable_since: float | None = None
    daemonset: bool = False
    safe_to_evict: bool = True


@dataclass(frozen=True)
class Snapshot:
    now: float
    last_change: float
    nodes: tuple[Node, ...]
    pods: tuple[Pod, ...]


@dataclass(frozen=True)
class Policy:
    pending_seconds: int = 15
    cooldown_seconds: int = 120
    batch_namespace: str = "tenant-batch"
    worker_app: str = "celery-worker"


@dataclass(frozen=True)
class ScaleUp:
    pod: Pod


@dataclass(frozen=True)
class ScaleDown:
    node: Node


Action = ScaleUp | ScaleDown | None
