import json
import re
import secrets
import shutil
import socket
from pathlib import Path

from . import health, nodes, scenario, slowdown
from .config import (
    API_PORT,
    CLUSTER,
    CONTEXT,
    DAGSTER_IMAGE,
    HEADLAMP_CHART,
    HTTP_PORT,
    K3S_IMAGE,
    KEDA_CHART,
    MIRRORED_IMAGES,
    PROTECTED_APPS,
    REGISTRY,
    REGISTRY_PORT,
    ROOT,
    SAFE_TO_EVICT,
    TENANTS,
    Settings,
)
from .shell import CommandError, kubectl, run

TOOLS = ("docker", "k3d", "kubectl", "helm")
INOTIFY_INSTANCES = 512


def exists() -> bool:
    clusters = json.loads(run(["k3d", "cluster", "list", "-o", "json"]) or "[]")
    return any(c["name"] == CLUSTER for c in clusters)


def check(settings: Settings) -> list[str]:
    missing = [tool for tool in TOOLS if not shutil.which(tool)]
    if missing:
        return [f"instale: {', '.join(missing)}"]
    try:
        run(["docker", "info"])
    except CommandError:
        return ["o Docker não respondeu; confira se está ligado e se seu usuário está no grupo docker"]
    if exists():
        return []
    problems = []
    for port in (HTTP_PORT, API_PORT, REGISTRY_PORT):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                problems.append(f"a porta {port} já está em uso")
    free = free_gib()
    if free < settings.min_free_gib:
        problems.append(f"há {free:.0f} GB de memória livre, e o mínimo é {settings.min_free_gib} GB")
    instances = int(Path("/proc/sys/fs/inotify/max_user_instances").read_text())
    if instances < INOTIFY_INSTANCES:
        problems.append(
            f"limite do inotify baixo ({instances}); rode: "
            f"sudo sysctl fs.inotify.max_user_instances={INOTIFY_INSTANCES}"
        )
    return problems


def free_gib() -> float:
    match = re.search(r"MemAvailable:\s+(\d+) kB", Path("/proc/meminfo").read_text())
    return int(match[1]) / 2**20


def up(settings: Settings, tenants: tuple[str, ...] = TENANTS) -> None:
    if problems := check(settings):
        raise CommandError("antes de subir:\n  " + "\n  ".join(problems))
    if not exists():
        step("criando o cluster")
        _create_cluster(settings)
    step("preparando as imagens (a primeira vez demora alguns minutos)")
    _publish_images()
    step("instalando KEDA e Headlamp")
    _install_system()
    step("criando os nós base")
    while len(nodes.names("base")) < settings.base_nodes:
        nodes.create("base", settings)
    for tenant in tenants:
        step(f"subindo {tenant}")
        _apply_tenant(tenant)
    step("esperando os Dagsters responderem")
    health.wait_healthy(tenants)


def down() -> None:
    scenario.stop_running()
    if exists():
        run(["k3d", "cluster", "delete", CLUSTER], timeout=180, show=True)
    leftovers = run(["docker", "ps", "-aq", "--filter", f"label=k3d.cluster={CLUSTER}"]).split()
    if leftovers:
        raise CommandError(f"sobraram {len(leftovers)} contêineres do laboratório")


def reset(settings: Settings) -> None:
    step("encerrando o cenário, se houver")
    scenario.stop_running()
    nodes.discard_orphans()
    for name in nodes.names("base") + nodes.names("burst"):
        slowdown.undo(name)
        nodes.restore(name)
    step("recompondo os nós")
    while len(nodes.names("base")) < settings.base_nodes:
        nodes.create("base", settings)
    for name in nodes.names("burst"):
        nodes.remove(name, drain_seconds=300)
    step("esperando os Dagsters responderem")
    health.wait_healthy()


def protect(enabled: bool) -> None:
    value = "false" if enabled else None
    patch = json.dumps({"spec": {"template": {"metadata": {"annotations": {SAFE_TO_EVICT: value}}}}})
    for tenant in TENANTS:
        step(f"{'protegendo' if enabled else 'retirando a proteção de'} {tenant}")
        for app in PROTECTED_APPS:
            kubectl("patch", "deployment", app, "-n", tenant, "-p", patch)
        _wait_rollout(tenant)
    health.wait_healthy()


def step(text: str) -> None:
    scenario.say(text)


def _create_cluster(settings: Settings) -> None:
    args = [
        "k3d", "cluster", "create", CLUSTER,
        "--image", K3S_IMAGE,
        "--servers", "1",
        "--agents", "1",
        "--servers-memory", settings.server_memory,
        "--agents-memory", settings.stable_memory,
        "--api-port", f"127.0.0.1:{API_PORT}",
        "--port", f"127.0.0.1:{HTTP_PORT}:80@server:0",
        "--registry-create", f"{REGISTRY}:127.0.0.1:{REGISTRY_PORT}",
        "--k3s-node-label", "pool=system@server:0",
        "--k3s-node-label", "svccontroller.k3s.cattle.io/enablelb=true@server:0",
        "--k3s-arg", "--kube-apiserver-arg=event-ttl=6h@server:0",
        "--wait",
        "--timeout", "300s",
    ]  # fmt: skip
    root = run(["docker", "info", "--format", "{{.DockerRootDir}}"]).strip()
    if run(["stat", "--file-system", "--format", "%T", root]).strip() == "btrfs" and Path("/dev/mapper").exists():
        args += ["--volume", "/dev/mapper:/dev/mapper"]
    run(args, timeout=330, show=True)
    kubectl("label", "node", f"k3d-{CLUSTER}-agent-0", "pool=stable")


def _publish_images() -> None:
    local = f"localhost:{REGISTRY_PORT}"
    for image in MIRRORED_IMAGES:
        run(["docker", "pull", "--quiet", image], timeout=600)
        run(["docker", "tag", image, f"{local}/{image}"])
        run(["docker", "push", "--quiet", f"{local}/{image}"], timeout=600)
    run(["docker", "build", "--tag", f"{local}/{DAGSTER_IMAGE}", str(ROOT / "images/dagster")], timeout=1200, show=True)
    run(["docker", "push", "--quiet", f"{local}/{DAGSTER_IMAGE}"], timeout=600)


def _install_system() -> None:
    charts = (
        ("keda", "https://kedacore.github.io/charts", KEDA_CHART),
        ("headlamp", "https://kubernetes-sigs.github.io/headlamp/", HEADLAMP_CHART),
    )
    kubectl("apply", "-f", str(ROOT / "k8s/system/headlamp-read-only.yaml"))
    for name, repository, version in charts:
        run(
            [
                "helm", "upgrade", "--install", name, name,
                "--repo", repository,
                "--version", version,
                "--namespace", name,
                "--create-namespace",
                "--values", str(ROOT / f"k8s/system/{name}-values.yaml"),
                "--kube-context", CONTEXT,
                "--wait",
                "--timeout", "5m",
            ],
            timeout=330,
        )  # fmt: skip


def _apply_tenant(tenant: str) -> None:
    if not kubectl("get", "namespace", tenant, "--ignore-not-found", "-o", "name"):
        kubectl("create", "namespace", tenant)
    if not kubectl("get", "secret", "dagster", "-n", tenant, "--ignore-not-found", "-o", "name"):
        secret = {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {"name": "dagster", "namespace": tenant},
            "stringData": {"POSTGRES_PASSWORD": secrets.token_urlsafe(24)},
        }
        kubectl("create", "-f", "-", stdin=json.dumps(secret))
    kubectl("apply", "-k", str(ROOT / "k8s/tenants" / tenant))
    kubectl("rollout", "status", "statefulset/postgresql", "-n", tenant, "--timeout=300s", timeout=310)
    _wait_rollout(tenant)


def _wait_rollout(tenant: str) -> None:
    for app in (*PROTECTED_APPS, "celery-worker"):
        kubectl("rollout", "status", f"deployment/{app}", "-n", tenant, "--timeout=300s", timeout=310)
