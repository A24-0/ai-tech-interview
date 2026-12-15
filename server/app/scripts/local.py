"""Start the local interview API and its queue worker as one supervised pair."""
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from dotenv import dotenv_values

SERVER = Path(__file__).resolve().parents[2]


def main() -> None:
    config = dotenv_values(SERVER / ".env")
    env = {**os.environ, **{k: v for k, v in config.items() if v is not None}}
    db = urlparse(config.get("DATABASE_URL") or "")
    if db.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit("Укажите локальную DATABASE_URL в server/.env")
    if config.get("SANDBOX_BACKEND") != "docker" or config.get("LLM_PROVIDER") != "openai_compatible":
        raise SystemExit("Нужны SANDBOX_BACKEND=docker и LLM_PROVIDER=openai_compatible в server/.env")
    if not config.get("LLM_MODEL") or not config.get("LLM_BASE_URL"):
        raise SystemExit("Заполните LLM_MODEL и LLM_BASE_URL в server/.env")
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 18761))

    def run(*args: str) -> None:
        subprocess.run(args, cwd=SERVER, env=env, check=True, timeout=90)

    run("docker", "image", "inspect", "--format", "{{.Id}}",
        env.get("SANDBOX_IMAGE", "interview-sandbox:latest"))
    run(sys.executable, "-m", "alembic", "upgrade", "head")
    run(sys.executable, "-m", "app.scripts.import_bank", "--seed",
        "../content/seed/python_basics.json", "../content/tasks/python_basics.json")

    children: list[subprocess.Popen] = []
    stopping = False

    def stop(*_: object) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        for args in (["app.worker"], ["uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "18761"]):
            children.append(subprocess.Popen([sys.executable, "-m", *args], env=env, cwd=SERVER))
        while not stopping:
            if any(child.poll() is not None for child in children):
                raise SystemExit("Остановился обработчик или сервер API. Проверьте журнал запуска.")
            time.sleep(0.5)
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=30)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    main()
