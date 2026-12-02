import numpy as np

from app.dubbing.audio import write_pcm


class FixtureTamilVoice:
    def __init__(self, duration=0.65):
        self.calls = 0
        self.duration = duration

    def ready(self):
        return True

    def identity(self):
        return {"provider": "test-tone", "duration": self.duration}

    def synthesize(self, text, rate, path, check):
        self.calls += 1
        check()
        grid = np.arange(round(22050 * self.duration / rate))
        data = (0.28 * np.sin(grid * 2 * np.pi * 400 / 22050)).astype(np.float32)
        write_pcm(path, data[:, None], 22050)


class FixtureTamilVerifier:
    def ready(self):
        return True

    def identity(self):
        return {"provider": "deterministic test review"}

    def verify(self, path, expected, check):
        check()
        return {"status": "matched", "recognized": expected, "warning": None}
