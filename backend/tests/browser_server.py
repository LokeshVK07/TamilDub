"""Playwright infrastructure that is never imported by the normal runtime."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from alembic import command
from alembic.config import Config

from app.core.config import ROOT, Settings
from app.main import create_app
from app.workers.runner import serve
from tests.conftest import FixtureEngine
from tests.dubbing_fixture import FixtureTamilVerifier, FixtureTamilVoice
from tests.translation_fixture import FixtureTranslationProvider


def main():
    if "--worker" in sys.argv:
        serve(
            Settings(),
            FixtureEngine(),
            FixtureTranslationProvider(),
            dubbing_synthesizer=FixtureTamilVoice(),
            dubbing_verifier=FixtureTamilVerifier(),
        )
        return
    with TemporaryDirectory(prefix="tamildub-browser-") as temp:
        os.environ.update(
            {
                "STORAGE_DIR": temp,
                "DATABASE_URL": f"sqlite:///{Path(temp).as_posix()}/browser.db",
                "MODEL_CACHE_DIR": str(Path(temp) / "model"),
                "DISK_RESERVE_MB": "0",
                "WORKER_POLL_INTERVAL": ".25",
                "APP_PORT": "8091",
                "FRONTEND_URL": "http://localhost:5191",
                "OPENAI_API_KEY": "offline-browser-fixture",
                "TRANSLATION_JOB_BUDGET_USD": "1",
                "TRANSLATION_DAILY_BUDGET_USD": "2",
            }
        )
        command.upgrade(Config(ROOT / "alembic.ini"), "head")
        worker = subprocess.Popen([sys.executable, "-m", "tests.browser_server", "--worker"])
        try:
            uvicorn.run(
                create_app(
                    Settings(),
                    dubbing_synthesizer=FixtureTamilVoice(),
                    dubbing_verifier=FixtureTamilVerifier(),
                ),
                host="127.0.0.1",
                port=8091,
            )
        finally:
            worker.terminate()
            worker.wait(timeout=10)


if __name__ == "__main__":
    main()
