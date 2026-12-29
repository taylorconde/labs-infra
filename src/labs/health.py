import http.client
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from .config import HTTP_PORT, TENANTS

HEARTBEAT_LIMIT = 150
QUERY = """{
  workspaceOrError {
    __typename
    ... on Workspace { locationEntries { locationOrLoadError { __typename } } }
  }
  instance { daemonHealth { allDaemonStatuses { required lastHeartbeatTime } } }
}"""
LAUNCH = """mutation Launch($params: ExecutionParams!) {
  launchRun(executionParams: $params) {
    __typename
    ... on LaunchRunSuccess { run { runId } }
    ... on PythonError { message }
  }
}"""
RUN_STATUS = """query Run($id: ID!) { runOrError(runId: $id) { __typename ... on Run { status } } }"""


@dataclass(frozen=True)
class Health:
    tenant: str
    ok: bool
    symptom: str = ""


def graphql(tenant: str, query: str, variables: dict | None = None, timeout: int = 10) -> tuple[int, dict]:
    connection = http.client.HTTPConnection("127.0.0.1", HTTP_PORT, timeout=timeout)
    try:
        connection.request(
            "POST",
            "/graphql",
            body=json.dumps({"query": query, "variables": variables or {}}),
            headers={"Host": f"{tenant}.localhost", "Content-Type": "application/json"},
        )
        response = connection.getresponse()
        text = response.read().decode("utf-8", "replace")
    finally:
        connection.close()
    try:
        body = json.loads(text)
    except ValueError:
        body = {"errors": [{"message": text[:300]}]}
    return response.status, body


def classify(tenant: str, status: int, body: dict, now: float) -> Health:
    if "psycopg2" in json.dumps(body) or "OperationalError" in json.dumps(body):
        return Health(tenant, False, "erro de conexão com o banco")
    if status != 200:
        return Health(tenant, False, f"webserver fora (HTTP {status})")
    if body.get("errors"):
        return Health(tenant, False, "erro no webserver")
    workspace = body["data"]["workspaceOrError"]
    entries = workspace.get("locationEntries") or []
    if not entries or any((e["locationOrLoadError"] or {}).get("__typename") != "RepositoryLocation" for e in entries):
        return Health(tenant, False, "code location inacessível")
    beats = [
        d["lastHeartbeatTime"] or 0
        for d in body["data"]["instance"]["daemonHealth"]["allDaemonStatuses"]
        if d["required"]
    ]
    if not beats or now - min(beats) > HEARTBEAT_LIMIT:
        return Health(tenant, False, "daemon sem sinal")
    return Health(tenant, True)


def check(tenant: str) -> Health:
    try:
        status, body = graphql(tenant, QUERY)
    except OSError as error:
        return Health(tenant, False, f"sem resposta ({type(error).__name__})")
    except http.client.HTTPException as error:
        return Health(tenant, False, f"sem resposta ({type(error).__name__})")
    return classify(tenant, status, body, time.time())


def check_all(tenants: tuple[str, ...] = TENANTS) -> list[Health]:
    with ThreadPoolExecutor(len(tenants)) as pool:
        return list(pool.map(check, tenants))


def wait_healthy(tenants: tuple[str, ...] = TENANTS, timeout: int = 600) -> None:
    deadline = time.monotonic() + timeout
    while True:
        broken = [h for h in check_all(tenants) if not h.ok]
        if not broken:
            return
        if time.monotonic() > deadline:
            detail = ", ".join(f"{h.tenant}: {h.symptom}" for h in broken)
            raise TimeoutError(f"não ficaram saudáveis em {timeout} s: {detail}")
        time.sleep(5)


def launch(tenant: str, job: str) -> str:
    params = {
        "selector": {"repositoryLocationName": "lab", "repositoryName": "__repository__", "jobName": job},
        "runConfigData": {},
    }
    _, body = graphql(tenant, LAUNCH, {"params": params}, timeout=60)
    result = (body.get("data") or {}).get("launchRun") or {}
    if result.get("__typename") != "LaunchRunSuccess":
        raise RuntimeError(f"{tenant} não aceitou o run: {result or body.get('errors')}")
    return result["run"]["runId"]


def run_status(tenant: str, run_id: str) -> str:
    _, body = graphql(tenant, RUN_STATUS, {"id": run_id})
    return ((body.get("data") or {}).get("runOrError") or {}).get("status", "UNKNOWN")


def table(results: list[Health]) -> str:
    return "\n".join(f"  {'ok ' if h.ok else 'FORA'}  {h.tenant:<13} {h.symptom}".rstrip() for h in results)
