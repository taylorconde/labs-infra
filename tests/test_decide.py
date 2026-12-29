from dataclasses import replace

from labs.autoscaler.decide import decide
from labs.autoscaler.model import Node, Pod, Policy, ScaleDown, ScaleUp, Snapshot

MI = 2**20
GI = 2**30
POLICY = Policy()
BASE_1 = Node("base-1", "base", 6 * GI - 100 * MI)
BASE_2 = Node("base-2", "base", 6 * GI - 100 * MI)
BURST = Node("burst-1", "burst", 12 * GI - 100 * MI)
TENANTS = ("tenant-a", "tenant-b", "tenant-c", "tenant-d", "tenant-batch")
APPS = {
    "dagster-webserver": 400,
    "dagster-code": 400,
    "dagster-daemon": 400,
    "celery-worker": 512,
    "pgbouncer": 32,
    "redis": 32,
}


class Cluster:
    def __init__(self, protected: bool = False):
        self.now = 0.0
        self.last_change = 0.0
        self.nodes = [BASE_1, BASE_2]
        self.pods: list[Pod] = []
        for tenant in TENANTS:
            for app, memory in APPS.items():
                safe = not protected or app == "celery-worker"
                self.pods.append(Pod(tenant, f"{app}-0", app, memory * MI, safe_to_evict=safe))
        self.schedule()

    def free(self, node: Node) -> int:
        return node.memory - sum(p.memory for p in self.pods if p.node == node.name)

    def schedule(self) -> None:
        for index, pod in enumerate(self.pods):
            if pod.node:
                continue
            base = sorted((n for n in self.nodes if n.pool == "base"), key=self.free, reverse=True)
            burst = [n for n in self.nodes if n.pool == "burst"]
            target = next((n for n in base + burst if self.free(n) >= pod.memory), None)
            since = None if target else (pod.unschedulable_since or self.now)
            self.pods[index] = replace(pod, node=target and target.name, unschedulable_since=since)

    def scale_workers(self, replicas: int) -> None:
        self.pods = [p for p in self.pods if not (p.namespace == "tenant-batch" and p.app == "celery-worker")]
        for index in range(replicas):
            self.pods.append(Pod("tenant-batch", f"celery-worker-{index}", "celery-worker", 512 * MI))
        self.schedule()

    def step(self):
        action = decide(Snapshot(self.now, self.last_change, tuple(self.nodes), tuple(self.pods)), POLICY)
        if isinstance(action, ScaleUp):
            self.nodes.append(BURST)
        if isinstance(action, ScaleDown):
            self.nodes.remove(action.node)
            self.pods = [replace(p, node=None) if p.node == action.node.name else p for p in self.pods]
        if action:
            self.last_change = self.now
            self.schedule()
        return action

    def run(self, seconds: int) -> list[tuple[str, str]]:
        history = []
        for _ in range(seconds // 5):
            self.now += 5
            action = self.step()
            if isinstance(action, ScaleUp):
                history.append(("up", "burst"))
            if isinstance(action, ScaleDown):
                history.append(("down", action.node.name))
        return history


def test_idle_cluster_keeps_both_base_nodes():
    assert Cluster().run(1800) == []


def test_burst_creates_one_node_and_removes_nothing_while_it_lasts():
    cluster = Cluster()
    cluster.scale_workers(12)
    assert any(p.unschedulable_since is not None for p in cluster.pods)
    assert cluster.run(600) == [("up", "burst")]
    assert all(p.node for p in cluster.pods)


def test_after_the_burst_both_base_nodes_go_and_every_pod_ends_on_the_burst_node():
    cluster = Cluster()
    cluster.scale_workers(12)
    cluster.run(300)
    cluster.scale_workers(1)
    assert cluster.run(1200) == [("down", "base-1"), ("down", "base-2")]
    assert {p.node for p in cluster.pods} == {"burst-1"}


def test_with_protection_only_the_burst_node_goes():
    cluster = Cluster(protected=True)
    cluster.scale_workers(12)
    cluster.run(300)
    cluster.scale_workers(1)
    assert cluster.run(1200) == [("down", "burst-1")]
    assert {p.node for p in cluster.pods} == {"base-1", "base-2"}


def test_cooldown_blocks_removal():
    pods = (Pod("tenant-a", "redis-0", "redis", 32 * MI, node="base-1"),)
    nodes = (BASE_1, BASE_2)
    assert decide(Snapshot(119, 0, nodes, pods), POLICY) is None
    assert decide(Snapshot(120, 0, nodes, pods), POLICY) == ScaleDown(BASE_1)


def test_waits_before_reacting_to_a_pending_pod():
    pod = Pod("tenant-a", "redis-0", "redis", 32 * MI, unschedulable_since=100)
    assert decide(Snapshot(114, 0, (BASE_1,), (pod,)), POLICY) is None
    assert decide(Snapshot(115, 0, (BASE_1,), (pod,)), POLICY) == ScaleUp(pod)


def test_daemonset_pods_do_not_block_removal_but_use_memory():
    agent = Pod("kube-system", "agent-1", "agent", 32 * MI, node="base-1", daemonset=True, safe_to_evict=False)
    assert decide(Snapshot(500, 0, (BASE_1, BASE_2), (agent,)), POLICY) == ScaleDown(BASE_1)
    full = Pod("kube-system", "agent-2", "agent", BASE_2.memory, node="base-2", daemonset=True)
    pod = Pod("tenant-a", "redis-0", "redis", 32 * MI, node="base-1")
    assert decide(Snapshot(500, 0, (BASE_1, BASE_2), (full, pod)), POLICY) == ScaleDown(BASE_2)


def test_cordoned_node_does_not_receive_pods():
    pod = Pod("tenant-a", "redis-0", "redis", 32 * MI, node="base-1")
    nodes = (BASE_1, replace(BASE_2, schedulable=False))
    action = decide(Snapshot(500, 0, nodes, (pod,)), POLICY)
    assert action == ScaleDown(nodes[1])


def test_last_node_is_never_removed():
    assert decide(Snapshot(500, 0, (BURST,), ()), POLICY) is None
