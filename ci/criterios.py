import json
import sys

from labs.scenario import SUMMARY

summary = json.loads(SUMMARY.read_text())
if sys.argv[1] == "sem-protecao":
    checks = {
        "o cenário chegou ao fim": summary["completed"],
        "os dois nós base saíram": summary["base_removed"] == 2,
        "pelo menos três tenants fora ao mesmo tempo": summary["peak_down"] >= 3,
        "pelo menos dois sintomas diferentes": len(summary["symptoms"]) >= 2,
    }
else:
    checks = {
        "o cenário chegou ao fim": summary["completed"],
        "a proteção estava aplicada": summary["protected"],
        "nenhum nó base saiu": summary["base_removed"] == 0,
        "nenhum tenant caiu": summary["peak_down"] == 0,
    }
for text, passed in checks.items():
    print(f"{'ok   ' if passed else 'FALHA'} {text}")
sys.exit(not all(checks.values()))
