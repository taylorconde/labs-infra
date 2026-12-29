import pytest

from labs.autoscaler.snapshot import build, parse_memory


def pod(name, node=None, phase="Running", annotations=None, owner="ReplicaSet", conditions=(), init="0"):
    return {
        "metadata": {
            "namespace": "tenant-a",
            "name": name,
            "labels": {"app.kubernetes.io/name": "redis"},
            "annotations": annotations or {},
            "ownerReferences": [{"kind": owner}],
        },
        "spec": {
            "nodeName": node,
            "containers": [{"resources": {"requests": {"memory": "32Mi"}}}, {}],
            "initContainers": [{"resources": {"requests": {"memory": init}}}],
        },
        "status": {"phase": phase, "conditions": list(conditions)},
    }


def node(name, pool, **spec):
    return {
        "metadata": {"name": name, "labels": {"pool": pool}},
        "spec": spec,
        "status": {"allocatable": {"memory": "6188920Ki"}},
    }


@pytest.mark.parametrize(
    ("text", "expected"), [("0", 0), ("32Mi", 32 * 2**20), ("6188920Ki", 6188920 * 1024), ("1G", 10**9)]
)
def test_parse_memory(text, expected):
    assert parse_memory(text) == expected


def test_parse_memory_rejects_unknown_units():
    with pytest.raises(ValueError, match="desconhecida"):
        parse_memory("12Xi")


def test_build_keeps_only_what_the_decision_needs():
    unschedulable = {
        "type": "PodScheduled",
        "status": "False",
        "reason": "Unschedulable",
        "lastTransitionTime": "2026-01-01T00:00:10Z",
    }
    nodes = {"items": [node("server", "system"), node("base-1", "base"), node("burst-1", "burst", unschedulable=True)]}
    pods = {
        "items": [
            pod("on-server", "server"),
            pod("finished", "base-1", phase="Succeeded"),
            pod("plain", "base-1", init="64Mi"),
            pod(
                "protected",
                "base-1",
                annotations={"cluster-autoscaler.kubernetes.io/safe-to-evict": "false"},
                owner="DaemonSet",
            ),
            pod("waiting", None, phase="Pending", conditions=[unschedulable]),
        ]
    }
    snapshot = build(nodes, pods, now=100, last_change=0)
    assert [(n.name, n.schedulable) for n in snapshot.nodes] == [("base-1", True), ("burst-1", False)]
    found = {p.name: p for p in snapshot.pods}
    assert set(found) == {"plain", "protected", "waiting"}
    assert found["plain"].memory == 64 * 2**20
    assert found["protected"].daemonset and not found["protected"].safe_to_evict
    assert found["waiting"].unschedulable_since == 1767225610
