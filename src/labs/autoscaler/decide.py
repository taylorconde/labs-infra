from .model import Action, Node, Pod, Policy, ScaleDown, ScaleUp, Snapshot

REMOVAL_ORDER = {"base": 0, "burst": 1}


def decide(snapshot: Snapshot, policy: Policy) -> Action:
    pending = [p for p in snapshot.pods if p.unschedulable_since is not None]
    if pending:
        return _scale_up(snapshot, policy, pending)
    if snapshot.now - snapshot.last_change < policy.cooldown_seconds:
        return None
    if _batch_workers(snapshot, policy) > 1:
        return None
    return _scale_down(snapshot)


def _scale_up(snapshot: Snapshot, policy: Policy, pending: list[Pod]) -> Action:
    if any(n.pool == "burst" for n in snapshot.nodes):
        return None
    oldest = min(pending, key=lambda p: p.unschedulable_since)
    if snapshot.now - oldest.unschedulable_since < policy.pending_seconds:
        return None
    return ScaleUp(oldest)


def _scale_down(snapshot: Snapshot) -> Action:
    if len(snapshot.nodes) < 2:
        return None
    for node in sorted(snapshot.nodes, key=lambda n: (REMOVAL_ORDER[n.pool], n.name)):
        if _removable(node, snapshot):
            return ScaleDown(node)
    return None


def _removable(node: Node, snapshot: Snapshot) -> bool:
    moving = [p for p in snapshot.pods if p.node == node.name and not p.daemonset]
    if not all(p.safe_to_evict for p in moving):
        return False
    free = {
        other.name: other.memory - sum(p.memory for p in snapshot.pods if p.node == other.name)
        for other in snapshot.nodes
        if other != node and other.schedulable
    }
    for pod in sorted(moving, key=lambda p: p.memory, reverse=True):
        target = next((name for name, room in free.items() if room >= pod.memory), None)
        if target is None:
            return False
        free[target] -= pod.memory
    return True


def _batch_workers(snapshot: Snapshot, policy: Policy) -> int:
    return sum(p.namespace == policy.batch_namespace and p.app == policy.worker_app for p in snapshot.pods)
