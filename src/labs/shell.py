import subprocess

from .config import CONTEXT


class CommandError(RuntimeError):
    pass


def run(args: list[str], *, stdin: str | None = None, timeout: int = 120, show: bool = False) -> str:
    try:
        result = subprocess.run(
            args,
            input=stdin,
            text=True,
            timeout=timeout,
            stdout=None if show else subprocess.PIPE,
            stderr=None if show else subprocess.PIPE,
        )
    except FileNotFoundError as error:
        raise CommandError(f"programa não encontrado: {args[0]}") from error
    except subprocess.TimeoutExpired as error:
        raise CommandError(f"passou de {timeout} s: {' '.join(args[:6])}") from error
    if result.returncode:
        detail = (result.stderr or "").strip().splitlines()[-3:]
        raise CommandError(f"falhou: {' '.join(args[:6])}\n" + "\n".join(detail))
    return result.stdout or ""


def kubectl(*args: str, **options) -> str:
    return run(["kubectl", "--context", CONTEXT, *args], **options)
