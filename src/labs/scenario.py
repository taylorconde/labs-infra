import json
import logging
import os
import signal
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from . import health, nodes
from .autoscaler import execute
from .autoscaler.decide import decide
from .autoscaler.model import Policy, ScaleDown, ScaleUp
from .config import BATCH_TENANT, LOGS, RUN, SAFE_TO_EVICT, TENANTS, WORKER_APP, Settings
from .health import Health
from .shell import CommandError, kubectl
from .slowdown import Slowdown

PID_FILE = RUN / "scenario.pid"
SUMMARY = LOGS / "scenario-01.json"
ALERT_SECONDS = 30
STEP_SECONDS = 5


@dataclass
class Progress:
    protected: bool
    burst_created: bool = False
    burst_present: bool = False
    base_removed: int = 0
    slowdown_finished: bool = False


@dataclass
class Summary:
    protected: bool
    started: str
    finished: str = ""
    completed: bool = False
    peak_down: int = 0
    symptoms: list[str] = field(default_factory=list)
    tenants_down: list[str] = field(default_factory=list)
    base_removed: int = 0


def done(progress: Progress, results: list[Health], base_nodes: int) -> bool:
    if not results or not all(h.ok for h in results):
        return False
    if progress.protected:
        return progress.burst_created and not progress.burst_present
    return progress.base_removed >= base_nodes and progress.slowdown_finished


class Watcher(threading.Thread):
    def __init__(self, summary: Summary):
        super().__init__(daemon=True)
        self.summary = summary
        self.results: list[Health] = []
        self.stopping = threading.Event()
        self._printed: list[Health] = []
        self._down_since: float | None = None
        self._alerted = False

    def run(self) -> None:
        while not self.stopping.wait(STEP_SECONDS):
            self.results = health.check_all()
            self._record([h for h in self.results if not h.ok])

    def _record(self, down: list[Health]) -> None:
        self.summary.peak_down = max(self.summary.peak_down, len(down))
        for h in down:
            if h.tenant not in self.summary.tenants_down:
                self.summary.tenants_down.append(h.tenant)
            if h.symptom not in self.summary.symptoms:
                self.summary.symptoms.append(h.symptom)
        if not down:
            self._down_since = None
        elif self._down_since is None:
            self._down_since = time.monotonic()
        elif not self._alerted and time.monotonic() - self._down_since >= ALERT_SECONDS:
            self._alerted = True
            say("AVISO: vários Dagsters fora do ar. Comece por docs/cenarios/01.md, em outro terminal.")
        if self._alerted and self.results != self._printed:
            self._printed = self.results
            say("situação agora:\n" + health.table(self.results))


def say(text: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {text}", flush=True)


def is_protected() -> bool:
    items = json.loads(kubectl("get", "deployment", "-n", BATCH_TENANT, "-o", "json"))["items"]
    return any(
        (d["spec"]["template"]["metadata"].get("annotations") or {}).get(SAFE_TO_EVICT) == "false" for d in items
    )


def preflight(settings: Settings) -> list[str]:
    problems = [f"{h.tenant}: {h.symptom}" for h in health.check_all() if not h.ok]
    base = nodes.names("base")
    if len(base) != settings.base_nodes:
        problems.append(f"há {len(base)} nós base, e deveriam ser {settings.base_nodes}")
    if nodes.names("burst"):
        problems.append("ainda existe um nó de rajada")
    return problems


def run_01(settings: Settings) -> bool:
    if running_pid():
        raise CommandError("já existe um cenário em andamento; use `make reset` para encerrar")
    if problems := preflight(settings):
        raise CommandError(
            "o laboratório não está no estado inicial:\n  " + "\n  ".join(problems) + "\nUse `make reset`."
        )
    LOGS.mkdir(exist_ok=True)
    RUN.mkdir(exist_ok=True)
    logging.basicConfig(
        filename=LOGS / "autoscaler.log",
        filemode="w",
        level=logging.INFO,
        format="%(asctime)s %(name)s %(message)s",
        force=True,
    )
    PID_FILE.write_text(str(os.getpid()))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))

    progress = Progress(protected=is_protected())
    summary = Summary(protected=progress.protected, started=datetime.now().isoformat(timespec="seconds"))
    watcher = Watcher(summary)
    slowdown: list[Slowdown] = []
    say("cenário iniciado. Deixe este terminal aberto; o aviso aparece aqui.")
    try:
        watcher.start()
        _launch_batch(settings.batch_runs)
        summary.completed = _loop(settings, progress, watcher, slowdown)
    finally:
        for item in slowdown:
            item.stop()
        watcher.stopping.set()
        summary.finished = datetime.now().isoformat(timespec="seconds")
        summary.base_removed = progress.base_removed
        SUMMARY.write_text(json.dumps(asdict(summary), ensure_ascii=False, indent=2) + "\n")
        PID_FILE.unlink(missing_ok=True)
    if summary.completed:
        say(f"fim do cenário: tudo no ar. Pico de {summary.peak_down} de {len(TENANTS)} Dagsters fora ao mesmo tempo.")
    else:
        say("o tempo limite acabou antes do fim esperado. Use `make reset`.")
    return summary.completed


def _launch_batch(runs: int) -> None:
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: health.launch(BATCH_TENANT, "batch_job"), range(runs)))


def _loop(settings: Settings, progress: Progress, watcher: Watcher, slowdown: list[Slowdown]) -> bool:
    policy = Policy(batch_namespace=BATCH_TENANT, worker_app=WORKER_APP)
    last_change = time.time()
    deadline = time.monotonic() + settings.limit_seconds
    while time.monotonic() < deadline:
        time.sleep(STEP_SECONDS)
        try:
            snapshot = execute.observe(last_change)
            action = decide(snapshot, policy)
            if isinstance(action, ScaleUp):
                execute.scale_up(action.pod, settings)
                progress.burst_created = progress.burst_present = True
                last_change = time.time()
            elif isinstance(action, ScaleDown):
                burst = [n.name for n in snapshot.nodes if n.pool == "burst"]
                if action.node.pool == "base" and burst and not slowdown:
                    slowdown.append(Slowdown(burst[0], settings))
                    slowdown[0].start()
                if execute.scale_down(action.node, snapshot.pods):
                    if action.node.pool == "base":
                        progress.base_removed += 1
                    else:
                        progress.burst_present = False
                last_change = time.time()
        except CommandError as error:
            execute.log.warning("tentando de novo: %s", error)
        progress.slowdown_finished = bool(slowdown) and slowdown[0].finished
        if done(progress, watcher.results, settings.base_nodes):
            return True
    return False


def running_pid() -> int | None:
    try:
        pid = int(PID_FILE.read_text())
        command = Path(f"/proc/{pid}/cmdline").read_text()
    except (OSError, ValueError):
        return None
    return pid if "labs" in command else None


def stop_running() -> None:
    pid = running_pid()
    if not pid:
        return
    os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + 90
    while running_pid() and time.monotonic() < deadline:
        time.sleep(1)
