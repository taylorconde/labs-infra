import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOGS = ROOT / "logs"
RUN = ROOT / ".run"

CLUSTER = "labs-infra"
CONTEXT = f"k3d-{CLUSTER}"
REGISTRY = "labs-registry"
REGISTRY_PORT = 5111
HTTP_PORT = 8080
API_PORT = 6550

K3S_IMAGE = "rancher/k3s:v1.35.12-k3s1"
KEDA_CHART = "2.21.2"
HEADLAMP_CHART = "0.47.0"
MIRRORED_IMAGES = (
    "postgres:17.12-alpine3.25",
    "redis:8.8.6",
    "edoburu/pgbouncer:v1.26.2-p0",
    "busybox:1.37",
)
DAGSTER_IMAGE = "dagster-lab:dev"

TENANTS = ("tenant-a", "tenant-b", "tenant-c", "tenant-d", "tenant-batch")
BATCH_TENANT = "tenant-batch"
WORKER_APP = "celery-worker"
PROTECTED_APPS = ("dagster-webserver", "dagster-code", "dagster-daemon", "pgbouncer", "redis")

TAINT = "dedicated=dagster:NoSchedule"
SCALE_DOWN_TAINT = "ToBeDeletedByClusterAutoscaler"
SAFE_TO_EVICT = "cluster-autoscaler.kubernetes.io/safe-to-evict"


def _env(name: str, default: str) -> str:
    return os.environ.get(f"LABS_{name}", default)


@dataclass(frozen=True)
class Settings:
    server_memory: str = field(default_factory=lambda: _env("SERVER_MEMORY", "6g"))
    stable_memory: str = field(default_factory=lambda: _env("STABLE_MEMORY", "6g"))
    base_memory: str = field(default_factory=lambda: _env("BASE_MEMORY", "6g"))
    burst_memory: str = field(default_factory=lambda: _env("BURST_MEMORY", "12g"))
    base_nodes: int = field(default_factory=lambda: int(_env("BASE_NODES", "2")))
    min_free_gib: int = field(default_factory=lambda: int(_env("MIN_FREE_GIB", "10")))
    batch_runs: int = field(default_factory=lambda: int(_env("BATCH_RUNS", "200")))
    slow_cpus: str = field(default_factory=lambda: _env("SLOW_CPUS", "0.3"))
    slow_seconds: int = field(default_factory=lambda: int(_env("SLOW_SECONDS", "900")))
    pause_seconds: int = field(default_factory=lambda: int(_env("PAUSE_SECONDS", "10")))
    active_seconds: int = field(default_factory=lambda: int(_env("ACTIVE_SECONDS", "5")))
    limit_seconds: int = field(default_factory=lambda: int(_env("LIMIT_SECONDS", "2400")))

    def pool_memory(self, pool: str) -> str:
        return {"base": self.base_memory, "burst": self.burst_memory}[pool]
