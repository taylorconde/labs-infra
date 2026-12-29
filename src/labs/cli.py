import argparse
import sys

from . import cluster, health, scenario
from .config import HTTP_PORT, TENANTS, Settings
from .shell import CommandError, kubectl


def main() -> int:
    parser = argparse.ArgumentParser(prog="labs")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    up = commands.add_parser("up")
    up.add_argument("--tenants", nargs="+", choices=TENANTS, default=list(TENANTS))
    for name in ("status", "scenario-01", "protect", "unprotect", "reset", "down", "token"):
        commands.add_parser(name)
    args = parser.parse_args()
    try:
        return handle(args, Settings())
    except (CommandError, TimeoutError, RuntimeError) as error:
        print(f"erro: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ninterrompido; use `make reset` para voltar ao estado inicial", file=sys.stderr)
        return 130


def handle(args: argparse.Namespace, settings: Settings) -> int:
    match args.command:
        case "check":
            problems = cluster.check(settings)
            print("\n".join(problems) if problems else "tudo certo para subir o laboratório")
            return int(bool(problems))
        case "up":
            cluster.up(settings, tuple(args.tenants))
            for tenant in args.tenants:
                print(f"  http://{tenant}.localhost:{HTTP_PORT}")
            print(f"  http://headlamp.localhost:{HTTP_PORT}  (entre com o token de `make token`)")
        case "status":
            results = health.check_all()
            print(health.table(results))
            return int(not all(h.ok for h in results))
        case "scenario-01":
            return int(not scenario.run_01(settings))
        case "protect":
            cluster.protect(True)
        case "unprotect":
            cluster.protect(False)
        case "reset":
            cluster.reset(settings)
        case "down":
            cluster.down()
        case "token":
            print(kubectl("create", "token", "headlamp", "-n", "headlamp", "--duration=12h").strip())
    return 0
