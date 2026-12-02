import platform
import shutil
import subprocess
from pathlib import Path

from app.core.config import Settings


def main():
    settings = Settings()
    print(platform.platform(), "Python", platform.python_version())
    print("Workspace", Path.cwd())
    for command in ("git", "node", "npm", settings.ffmpeg_path, settings.ffprobe_path):
        path = shutil.which(command)
        print(f"{command}: {path or 'missing'}")
    print(f"Available disk: {shutil.disk_usage(Path.cwd()).free:,} bytes")
    gpu = shutil.which("nvidia-smi")
    if gpu:
        subprocess.run(
            [gpu, "--query-gpu=name,memory.total", "--format=csv,noheader"], check=False, timeout=10
        )


if __name__ == "__main__":
    main()
