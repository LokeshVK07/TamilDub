import signal

import uvicorn

from app.core.config import Settings


def main():
    config = Settings()
    server = uvicorn.Server(
        uvicorn.Config(
            "app.main:app",
            host=config.app_host,
            port=config.app_port,
            log_level=config.log_level.lower(),
        )
    )
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, server.handle_exit)
    server.run()


if __name__ == "__main__":
    main()
