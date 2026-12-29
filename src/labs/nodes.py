import json
import secrets
import string
import time

from .config import CLUSTER, SCALE_DOWN_TAINT, TAINT, Settings
from .shell import CommandError, kubectl, run

ALPHABET = string.ascii_lowercase + string.digits


def names(pool: str) -> list[str]:
    return sorted(kubectl("get", "nodes", "-l", f"pool={pool}", "-o", "name").replace("node/", "").split())


def create(pool: str, settings: Settings) -> str:
    short = f"{pool}-{''.join(secrets.choice(ALPHABET) for _ in range(4))}"
    run(
        [
            "k3d", "node", "create", short,
            "--cluster", CLUSTER,
            "--role", "agent",
            "--memory", settings.pool_memory(pool),
            "--k3s-node-label", f"pool={pool}",
            "--k3s-arg", f"--node-taint={TAINT}",
            "--timeout", "180s",
        ],
        timeout=200,
    )  # fmt: skip
    name = f"k3d-{short}-0"
    _wait_registered(name)
    kubectl("wait", "--for=condition=Ready", f"node/{name}", "--timeout=120s", timeout=130)
    return name


def remove(name: str, drain_seconds: int = 120) -> None:
    kubectl("taint", "node", name, f"{SCALE_DOWN_TAINT}=:NoSchedule", "--overwrite")
    try:
        kubectl(
            "drain", name,
            "--ignore-daemonsets",
            "--delete-emptydir-data",
            f"--timeout={drain_seconds}s",
            timeout=drain_seconds + 30,
        )  # fmt: skip
    except CommandError:
        restore(name)
        raise
    kubectl("delete", "node", name)
    run(["k3d", "node", "delete", name])


def restore(name: str) -> None:
    raw = json.loads(kubectl("get", "node", name, "-o", "json"))
    if any(t["key"] == SCALE_DOWN_TAINT for t in raw["spec"].get("taints", [])):
        kubectl("taint", "node", name, f"{SCALE_DOWN_TAINT}-")
    kubectl("uncordon", name)


def discard_orphans() -> None:
    containers = set(
        run(["docker", "ps", "-a", "--filter", f"label=k3d.cluster={CLUSTER}", "--format", "{{.Names}}"]).split()
    )
    registered = {name for pool in ("base", "burst") for name in names(pool)}
    for name in registered - containers:
        kubectl("delete", "node", name)
    for name in containers - registered:
        if name.startswith(("k3d-base-", "k3d-burst-")):
            run(["k3d", "node", "delete", name])


def _wait_registered(name: str) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if kubectl("get", "node", name, "--ignore-not-found", "-o", "name"):
            return
        time.sleep(2)
    raise CommandError(f"o nó {name} não apareceu no cluster em 60 s")
