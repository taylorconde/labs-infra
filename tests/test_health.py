from labs.health import classify


def body(location="RepositoryLocation", beat=1000.0):
    return {
        "data": {
            "workspaceOrError": {
                "__typename": "Workspace",
                "locationEntries": [{"locationOrLoadError": {"__typename": location}}],
            },
            "instance": {
                "daemonHealth": {
                    "allDaemonStatuses": [
                        {"required": True, "lastHeartbeatTime": beat},
                        {"required": False, "lastHeartbeatTime": None},
                    ]
                }
            },
        }
    }


def symptom(status, payload, now=1010.0):
    return classify("tenant-a", status, payload, now).symptom


def test_healthy():
    assert classify("tenant-a", 200, body(), 1010.0).ok


def test_each_symptom_is_told_apart():
    assert symptom(503, {"errors": [{"message": "no available server"}]}) == "webserver fora (HTTP 503)"
    assert symptom(200, body(location="PythonError")) == "code location inacessível"
    assert symptom(200, body(beat=None)) == "daemon sem sinal"
    assert symptom(200, body(), now=1200.0) == "daemon sem sinal"
    assert (
        symptom(500, {"errors": [{"message": "(psycopg2.OperationalError) refused"}]}) == "erro de conexão com o banco"
    )
    assert symptom(200, {"errors": [{"message": "x"}], "data": None}) == "erro no webserver"


def test_empty_workspace_is_not_healthy():
    payload = body()
    payload["data"]["workspaceOrError"]["locationEntries"] = []
    assert symptom(200, payload) == "code location inacessível"
