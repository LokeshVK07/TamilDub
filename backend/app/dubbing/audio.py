import math
import re
import unicodedata
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.core.errors import AppError
from app.services import media
from app.services.transcript import timestamp

RATE = 48000
CHANNELS = 2
SILENCE_FLOOR = 0.001


def normalize_speech(text, hints):
    value = unicodedata.normalize("NFC", text)
    if not value.strip() or any(unicodedata.category(c) == "Cc" and not c.isspace() for c in value):
        raise AppError(
            "DUBBING_TEXT_INVALID", "The approved speech text contains invalid characters.", 422
        )
    for hint in sorted(hints, key=lambda item: -len(item["term"])):
        term, spoken = hint["term"].strip(), hint["spoken_as"].strip()
        if term and spoken and not any(unicodedata.category(c).startswith("C") for c in spoken):
            value = re.sub(
                r"(?<!\w)" + re.escape(term) + r"(?!\w)", lambda _: spoken, value, flags=re.I
            )
    return " ".join(value.split())


def graphemes(text):
    clusters = []
    for char in text:
        if clusters and (
            unicodedata.category(char).startswith("M")
            or char in "\u200c\u200d"
            or clusters[-1].endswith("\u200d")
        ):
            clusters[-1] += char
        else:
            clusters.append(char)
    return clusters


def chunks(text, limit):
    words = text.split()
    result, current, count = [], [], 0
    for word in words:
        letters = graphemes(word)
        length = len(letters)
        if length > limit:
            raise AppError(
                "DUBBING_WORD_TOO_LONG",
                "An unbroken speech token is too long. Review the approved speech text.",
                422,
            )
        if current and count + length + 1 > limit:
            result.append(" ".join(current))
            current, count = [], 0
        count += length + bool(current)
        current.append(word)
    if current:
        result.append(" ".join(current))
    return result


def read_pcm(path, *, max_seconds=900, required_rate=None, required_channels=None, audible=False):
    try:
        with wave.open(str(path), "rb") as source:
            channels, width, rate, frames = (
                source.getnchannels(),
                source.getsampwidth(),
                source.getframerate(),
                source.getnframes(),
            )
            if (
                channels not in (1, 2)
                or width != 2
                or not 8000 <= rate <= 192000
                or not 0 < frames <= rate * max_seconds
                or required_rate is not None
                and rate != required_rate
                or required_channels is not None
                and channels != required_channels
            ):
                raise ValueError("unsupported PCM")
            data = source.readframes(frames)
            if len(data) != frames * channels * width:
                raise ValueError("truncated PCM")
    except (OSError, EOFError, wave.Error, ValueError) as error:
        raise AppError(
            "DUBBING_AUDIO_INVALID", "A required speech or mix file is not valid PCM audio.", 422
        ) from error
    audio = np.frombuffer(data, dtype="<i2").reshape((-1, channels)).astype(np.float32) / 32768
    if audible and np.max(np.abs(audio)) < SILENCE_FLOOR:
        raise AppError("DUBBING_AUDIO_SILENT", "The synthesiser returned silent audio.", 422)
    return audio, rate


def write_pcm(path, samples, rate=RATE):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle, wave.open(handle, "wb") as target:
        target.setnchannels(samples.shape[1])
        target.setsampwidth(2)
        target.setframerate(rate)
        target.writeframes(np.clip(np.rint(samples * 32768), -32768, 32767).astype("<i2").tobytes())


def pcm_convert(
    settings, path, output, check, *, channels=1, rate=RATE, tempo=None, max_seconds=None
):
    args = ["-map", "0:a:0", "-vn", "-c:a", "pcm_s16le", "-ar", str(rate), "-ac", str(channels)]
    if tempo is not None and tempo != 1:
        args += ["-af", f"atempo={tempo:.7f}"]
    if max_seconds is not None:
        args += ["-t", str(max_seconds)]
    media.ffmpeg(settings, path, output, args, check, "DUBBING_CONVERT_FAILED")


@dataclass(frozen=True)
class Placement:
    segment_id: str
    start_ms: int
    available_ms: int
    measured_duration_ms: int | None
    speed: float
    issue: str | None

    def as_dict(self):
        return vars(self)


def placements(source, rows, max_speed):
    cues = source["script"]["segments"]
    starts = [
        row.start_override_ms if row.start_override_ms is not None else cue["start_ms"]
        for row, cue in zip(rows, cues, strict=True)
    ]
    result = []
    for index, (row, cue, start) in enumerate(zip(rows, cues, starts, strict=True)):
        next_start = (
            starts[index + 1] if index + 1 < len(starts) else source["script"]["duration_ms"]
        )
        available = min(cue["end_ms"], next_start) - start
        measured = row.measured_duration_ms
        speed = max(1, measured / available) if measured and available > 0 else 1
        # Reserve a small margin because FFmpeg atempo does not promise an exact frame count.
        speed = min(max_speed, speed * 1.025) if speed > 1 and speed <= max_speed else speed
        issue = (
            "speech_missing"
            if measured is None
            else "invalid_placement"
            if available <= 0
            else "speech_overrun"
            if speed > max_speed
            else None
        )
        result.append(Placement(row.id, start, max(0, available), measured, speed, issue))
    return result


def mask_dialogue(samples, intervals, rate=RATE, pad_ms=350, fade_ms=70, gain=0):
    # Keep the full region at the requested gain. Place fades outside it.
    fade = fade_ms * rate // 1000
    for start, end in intervals:
        a = max(0, min(len(samples), (start - pad_ms) * rate // 1000))
        b = max(a, min(len(samples), (end + pad_ms) * rate // 1000))
        before, after = max(0, a - fade), min(len(samples), b + fade)
        if a > before:
            samples[before:a] *= np.linspace(1, gain, a - before, dtype=np.float32)[:, None]
        samples[a:b] *= gain
        if after > b:
            samples[b:after] *= np.linspace(gain, 1, after - b, dtype=np.float32)[:, None]


def align_background(samples, length, offset_ms, rate=RATE):
    output = np.zeros((length, CHANNELS), dtype=np.float32)
    offset = round(offset_ms * rate / 1000)
    target, beginning = max(0, offset), max(0, -offset)
    count = min(length - target, len(samples) - beginning)
    if count > 0:
        output[target : target + count] = samples[beginning : beginning + count]
    return output


def mix_pcm(dialogue, background, config):
    result = dialogue * 10 ** (config["dialogue_gain_db"] / 20)
    if background is not None:
        result += background * 10 ** (config["background_gain_db"] / 20)
    peak = float(np.max(np.abs(result)))
    if not math.isfinite(peak) or peak < SILENCE_FLOOR:
        raise AppError("DUBBING_MIX_INVALID", "The combined audio is invalid or silent.", 422)
    # Keep the intermediate PCM unclipped before measured loudness normalisation.
    if peak >= 0.95:
        result *= 0.95 / peak
    return result


def captions(timeline, *, vtt):
    separator = "." if vtt else ","
    blocks = []
    for index, row in enumerate(timeline, 1):
        start, end = timestamp(row["start_ms"], separator), timestamp(row["end_ms"], separator)
        label = " ".join(row["subtitle_text"].split()).replace("-->", "→")
        if vtt:
            label = label.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        blocks.append(
            f"{start} --> {end}\n{label}" if vtt else f"{index}\n{start} --> {end}\n{label}"
        )
    return ("WEBVTT\n\n" if vtt else "") + "\n\n".join(blocks) + "\n"


def mono16(samples, rate):
    if rate == 16000:
        return samples[:, 0]
    size = max(1, round(len(samples) * 16000 / rate))
    return np.interp(np.arange(size) * rate / 16000, np.arange(len(samples)), samples[:, 0]).astype(
        np.float32
    )


def final_path(folder, name):
    path = Path(folder) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
