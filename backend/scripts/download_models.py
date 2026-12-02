import logging
import os

from app.core.config import Settings
from app.services.whisper_engine import configured_model, model_ready


def main():
    settings = Settings()
    settings.initialize()
    if model_ready(settings):
        print(f"{configured_model(settings).name} is already prepared.")
        return
    target = configured_model(settings)
    if target.is_absolute() and target.name != settings.whisper_model:
        raise SystemExit("An absolute WHISPER_MODEL must point to an existing converted model.")
    try:
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        from faster_whisper import download_model

        download_model(settings.whisper_model, output_dir=str(target))
    except Exception as error:
        logging.error(
            "MODEL_DOWNLOAD_FAILED (%s). Check connectivity or provide an offline model directory.",
            type(error).__name__,
        )
        raise SystemExit(1) from None
    if not model_ready(settings):
        raise SystemExit("MODEL_DOWNLOAD_FAILED. The required model files are incomplete.")
    print(
        f"Prepared {target.name}. Model weights are {(target / 'model.bin').stat().st_size:,} bytes."
    )


if __name__ == "__main__":
    main()
