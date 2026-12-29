import logging
import threading
import time

from .config import Settings
from .shell import CommandError, run

log = logging.getLogger("slowdown")


class Slowdown:
    def __init__(self, node: str, settings: Settings):
        self.node = node
        self.settings = settings
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> None:
        log.info("lentidão em %s: %s CPU por %s s", self.node, self.settings.slow_cpus, self.settings.slow_seconds)
        run(["docker", "update", "--cpus", self.settings.slow_cpus, self.node])
        self._thread.start()

    @property
    def finished(self) -> bool:
        return not self._thread.is_alive()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=self.settings.pause_seconds + 30)

    def _loop(self) -> None:
        deadline = time.monotonic() + self.settings.slow_seconds
        pause = f"p=$(pidof containerd); kill -STOP $p; sleep {self.settings.pause_seconds}; kill -CONT $p"
        try:
            while time.monotonic() < deadline and not self._stop.is_set():
                try:
                    run(["docker", "exec", self.node, "sh", "-c", pause], timeout=60)
                except CommandError as error:
                    log.warning("pausa não aplicada: %s", error)
                self._stop.wait(self.settings.active_seconds)
        finally:
            undo(self.node)
            log.info("fim da lentidão em %s", self.node)


def undo(node: str) -> None:
    cpus = run(["docker", "info", "--format", "{{.NCPU}}"]).strip()
    run(["docker", "update", "--cpus", cpus, node])
    run(["docker", "exec", node, "sh", "-c", "kill -CONT $(pidof containerd)"])
