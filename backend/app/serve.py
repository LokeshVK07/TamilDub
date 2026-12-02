import uvicorn

from app.core.config import Settings


def main():
    config = Settings()
    uvicorn.run(
        "app.main:app",
        host=config.app_host,
        port=config.app_port,
        log_level=config.log_level.lower(),
    )


if __name__ == "__main__":
    main()
