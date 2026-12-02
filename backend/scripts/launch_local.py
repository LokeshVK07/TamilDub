"""Run the local API, worker and browser application in one terminal."""

import argparse
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

from alembic.config import Config
from alembic.script import ScriptDirectory

from app.core.config import ROOT, Settings
from app.dubbing.voice import Piper, voice_options
from app.services.whisper_engine import model_ready


def occupied(host, port):
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def diagnostics(settings):
    database = Path(settings.database_url.removeprefix("sqlite:///"))
    revision = None
    if database.is_file():
        try:
            with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as connection:
                cursor = connection.execute("SELECT version_num FROM alembic_version")
                revision = next(cursor, (None,))[0]
        except sqlite3.Error:
            pass
    head = ScriptDirectory.from_config(Config(ROOT / "alembic.ini")).get_current_head()
    return {
        "Python": sys.version.split()[0],
        "Node": shutil.which("node"),
        "FFmpeg": shutil.which(settings.ffmpeg_path),
        "FFprobe": shutil.which(settings.ffprobe_path),
        "Database": f"migration {revision}" if revision == head else None,
        "English model": "ready" if model_ready(settings) else None,
        "Tamil voices": ", ".join(item["name"] for item in voice_options(Piper(settings))) or None,
        "OpenAI key configured": settings.has_openai_key(),
    }


def shutdown(children):
    for _, process in reversed(children):
        if process.poll() is None:
            try:
                if os.name == "nt":
                    process.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    process.terminate()
            except OSError:
                process.terminate()
    deadline = time.monotonic() + 10
    for _, process in reversed(children):
        try:
            process.wait(timeout=max(0.1, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                )
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)


def interrupt(_signum, _frame):
    raise KeyboardInterrupt


def check_children(children):
    for name, process in children:
        if process.poll() is not None:
            raise SystemExit(
                f"{name} stopped with exit code {process.returncode}. Check the output above."
            )


def wait_until_serving(frontend, children):
    opener = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        check_children(children)
        try:
            with opener.open(frontend.rstrip("/") + "/api/v1/health", timeout=1.5) as response:
                if response.status != 200:
                    continue
            with opener.open(frontend, timeout=5) as page:
                if page.status == 200 and page.headers.get_content_type() == "text/html":
                    return
        except OSError:
            pass
        time.sleep(0.5)
    raise SystemExit("The local frontend could not reach the API. Check the service output above.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Print setup readiness without starting services."
    )
    parser.add_argument(
        "--preview", action="store_true", help="Serve the prebuilt frontend from frontend/dist."
    )
    args = parser.parse_args()
    settings = Settings()
    checks = diagnostics(settings)
    if args.check:
        for name, result in checks.items():
            print(f"{name}: {result if result is not None else 'requires setup'}")
        return
    if not all(checks[key] for key in ("Node", "FFmpeg", "FFprobe", "Database")):
        parser.error(
            "Run the launcher with --check, then run scripts/setup.ps1 to fix prerequisites or migrations."
        )
    frontend = ROOT.parent / "frontend"
    vite = frontend / "node_modules/vite/bin/vite.js"
    if not vite.is_file() or args.preview and not (frontend / "dist/index.html").is_file():
        parser.error(
            "Install the frontend with scripts/setup.ps1 and build it before using --preview."
        )
    origin = urlsplit(settings.frontend_url)
    host, port = origin.hostname, origin.port
    if (
        origin.scheme != "http"
        or host not in {"localhost", "127.0.0.1", "::1"}
        or not port
        or origin.username
        or origin.password
        or origin.path not in {"", "/"}
        or origin.query
        or origin.fragment
    ):
        parser.error("FRONTEND_URL must be a local HTTP origin with an explicit port.")
    if (
        port == settings.app_port
        or occupied(host, port)
        or occupied(settings.app_host, settings.app_port)
    ):
        parser.error(
            "The frontend or backend port is already in use. Stop the active instance before starting another."
        )
    api_host = "[::1]" if settings.app_host == "::1" else settings.app_host
    vite_arguments = [
        str(vite),
        *(["preview"] if args.preview else []),
        "--host",
        host,
        "--port",
        str(port),
        "--strictPort",
    ]
    definitions = (
        ("API", [sys.executable, "-m", "app.serve"], ROOT),
        ("Worker", [sys.executable, "-m", "app.workers.runner"], ROOT),
        ("Frontend", [checks["Node"], *vite_arguments], frontend),
    )
    children = []
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, interrupt)
    env = {**os.environ, "TAMIL_DUB_API_TARGET": f"http://{api_host}:{settings.app_port}"}
    try:
        for name, command, directory in definitions:
            children.append(
                (
                    name,
                    subprocess.Popen(
                        command,
                        cwd=directory,
                        env=env,
                        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
                    ),
                )
            )
        print("Starting TamilDub. Press Ctrl+C to stop all services.", flush=True)
        wait_until_serving(settings.frontend_url, children)
        print(f"TamilDub is ready. Open {settings.frontend_url}.", flush=True)
        while True:
            check_children(children)
            time.sleep(0.4)
    except KeyboardInterrupt:
        print("Stopping TamilDub.", flush=True)
    finally:
        shutdown(children)


if __name__ == "__main__":
    main()
