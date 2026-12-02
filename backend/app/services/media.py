import math
import shutil
import subprocess
import tempfile
import time
from fractions import Fraction

from pydantic import BaseModel, ValidationError

from app.core.errors import AppError


class ProbedStream(BaseModel):
    index: int
    codec_type: str = ""
    codec_name: str = ""
    width: int = 0
    height: int = 0
    channels: int = 0
    sample_rate: int = 0
    avg_frame_rate: str = ""
    start_time: str | None = None
    disposition: dict[str, int] = {}
    tags: dict[str, str] = {}
    side_data_list: list[dict] = []


class Probe(BaseModel):
    streams: list[ProbedStream]
    format: dict


def seconds(value, default=None):
    try:
        number = float(value)
        return number if math.isfinite(number) else default
    except (TypeError, ValueError):
        return default


def run(binary, args, timeout, error, check=lambda: None, *, diagnostics=False):
    if not shutil.which(binary):
        raise AppError(
            f"{error[0]}_NOT_AVAILABLE", f"Install {error[0]} and restart TamilDub.", 503
        )
    start = time.monotonic()
    try:
        with tempfile.TemporaryFile() as stderr, tempfile.TemporaryFile() as stdout:
            with subprocess.Popen(
                [binary, *args], stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr
            ) as process:
                try:
                    while process.poll() is None:
                        check()
                        if time.monotonic() - start >= timeout:
                            raise AppError(
                                error[1] + "_TIMEOUT",
                                "Media processing exceeded its time limit.",
                                422,
                                True,
                            )
                        time.sleep(0.12)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
                if process.returncode:
                    raise AppError(error[1], error[2], 422)
                output_stream = stderr if diagnostics else stdout
                output_stream.seek(0)
                output = output_stream.read(4 * 1024 * 1024 + 1)
                if len(output) > 4 * 1024 * 1024:
                    raise AppError(error[1], "The file contains excessive media metadata.", 422)
                return output
    except OSError as exc:
        raise AppError(error[1], error[2], 422, True) from exc


CONTAINERS = {
    "mp4": "video/mp4",
    "mov": "video/quicktime",
    "mkv": "video/x-matroska",
    "webm": "video/webm",
}


def format_of(probe, path):
    names = set(probe.format.get("format_name", "").split(","))
    if {"mov", "mp4"} <= names:
        brand = probe.format.get("tags", {}).get("major_brand", "").strip().lower()
        if brand == "qt":
            return "mov"
        if brand.startswith(("3gp", "3g2", "m4a")):
            return None
        return "mp4"
    if {"matroska", "webm"} <= names:
        with path.open("rb") as stream:
            header = stream.read(4096)
        if header.startswith(bytes.fromhex("1a45dfa3")):
            for document in (b"webm", b"matroska"):
                if bytes.fromhex("4282") + bytes([128 + len(document)]) + document in header:
                    return "webm" if document == b"webm" else "mkv"
    return None


def probe_file(settings, path, check=lambda: None):
    result = run(
        settings.ffprobe_path,
        [
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,wav",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(path),
        ],
        settings.ffprobe_timeout_seconds,
        ("FFPROBE", "MEDIA_PROBE_FAILED", "FFprobe could not inspect this media file."),
        check,
    )
    try:
        return Probe.model_validate_json(result)
    except (ValidationError, ValueError) as exc:
        raise AppError("MEDIA_PROBE_FAILED", "Media metadata could not be read.", 422) from exc


def inspect_video(settings, path, declared, requested_stream=None):
    probe = probe_file(settings, path)
    container = format_of(probe, path)
    if container != declared:
        raise AppError(
            "UNSUPPORTED_MEDIA", "The video container does not match its file extension.", 415
        )
    videos = [
        s
        for s in probe.streams
        if (
            s.codec_type == "video"
            and 0 < s.width <= 8192
            and 0 < s.height <= 8192
            and s.codec_name not in {"", "unknown"}
            and not s.disposition.get("attached_pic")
        )
    ]
    audio = [
        s
        for s in probe.streams
        if (
            s.codec_type == "audio"
            and 0 < s.channels <= 32
            and 0 < s.sample_rate <= 384000
            and s.codec_name not in {"", "unknown"}
        )
    ]
    if not videos:
        raise AppError("NO_VIDEO_STREAM", "The file contains no usable video stream.", 422)
    if not audio:
        raise AppError("NO_AUDIO_STREAM", "The video needs an audio stream.", 422)
    duration = seconds(probe.format.get("duration"))
    if duration is None or duration <= 0 or round(duration * 1000) <= 0:
        raise AppError("INVALID_VIDEO", "A positive video duration could not be established.", 422)
    if duration > settings.max_video_duration_seconds:
        raise AppError(
            "VIDEO_TOO_LONG",
            f"The maximum duration is {settings.max_video_duration_seconds} seconds.",
            422,
        )
    video = next((s for s in videos if s.disposition.get("default")), videos[0])
    if requested_stream is not None:
        selected = next((s for s in audio if s.index == requested_stream), None)
        if selected is None:
            raise AppError("INVALID_AUDIO_STREAM", "The selected audio stream is unavailable.", 422)
    else:
        selected = max(
            audio,
            key=lambda s: (
                s.tags.get("language", "").lower() in {"en", "eng"},
                bool(s.disposition.get("default")),
                -s.index,
            ),
        )
    try:
        frame_rate = float(Fraction(video.avg_frame_rate))
    except (ValueError, ZeroDivisionError, OverflowError):
        frame_rate = None
    media_start = seconds(probe.format.get("start_time"), 0)
    audio_start = seconds(selected.start_time)
    video_start = seconds(video.start_time)
    offset = round(((audio_start if audio_start is not None else media_start) - media_start) * 1000)
    rotation = next(
        (entry["rotation"] for entry in video.side_data_list if "rotation" in entry),
        video.tags.get("rotate"),
    )
    return {
        "container_format": container,
        "duration_ms": round(duration * 1000),
        "video_stream": video.index,
        "width": video.width,
        "height": video.height,
        "video_codec": video.codec_name,
        "audio_codec": selected.codec_name,
        "selected_audio_stream": selected.index,
        "audio_streams": [s.model_dump() for s in audio],
        "frame_rate": frame_rate,
        "rotation": rotation,
        "media_start_seconds": media_start,
        "audio_start_seconds": audio_start,
        "video_start_seconds": video_start,
        "audio_offset_ms": offset,
        "offset_verified": audio_start is not None,
        "file_size_bytes": path.stat().st_size,
        "browser_compatible": (
            container == "mp4"
            and video.codec_name == "h264"
            and selected.codec_name == "aac"
            and len(audio) == 1
        )
        or (
            container == "webm"
            and video.codec_name in {"vp8", "vp9", "av1"}
            and selected.codec_name in {"opus", "vorbis"}
            and len(audio) == 1
        ),
    }


def ffmpeg(settings, source, output, options, check, stage):
    output.parent.mkdir(parents=True, exist_ok=True)
    run(
        settings.ffmpeg_path,
        [
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,wav",
            "-i",
            str(source),
            *options,
            str(output),
        ],
        settings.ffmpeg_timeout_seconds,
        ("FFMPEG", stage, "FFmpeg could not generate the requested media output."),
        check,
    )


def extract(settings, source, output, metadata, speech, check):
    if speech:
        options = ["-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le"]
        channels, rate, codec = 1, 16000, "pcm_s16le"
    else:
        index = metadata["selected_audio_stream"]
        selected = next(s for s in metadata["audio_streams"] if s["index"] == index)
        options = ["-map", f"0:{index}", "-vn", "-c:a", "pcm_s24le"]
        channels, rate, codec = selected["channels"], selected["sample_rate"], "pcm_s24le"
    limit = metadata["duration_ms"] / 1000 + 2
    options += ["-t", str(limit)]
    ffmpeg(settings, source, output, options, check, "AUDIO_EXTRACTION_FAILED")
    probe = probe_file(settings, output, check)
    duration = seconds(probe.format.get("duration"), 0)
    if not probe.streams or duration <= 0 or output.stat().st_size <= 44:
        raise AppError("ARTIFACT_INVALID", "The extracted audio is empty or invalid.", 422)
    stream = probe.streams[0]
    if (stream.channels, stream.sample_rate, stream.codec_name) != (channels, rate, codec):
        raise AppError("ARTIFACT_INVALID", "Extracted audio has an unexpected format.", 422)
    if duration >= limit - 0.05:
        raise AppError(
            "AUDIO_TIMELINE_MISMATCH", "Decoded audio exceeds the validated media timeline.", 422
        )
    return duration


def preview(settings, source, output, meta, check):
    ffmpeg(
        settings,
        source,
        output,
        [
            "-map",
            f"0:{meta['video_stream']}",
            "-map",
            f"0:{meta['selected_audio_stream']}",
            "-c:v",
            "libx264",
            "-vf",
            "pad=ceil(iw/2)*2:ceil(ih/2)*2",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "veryfast",
            "-c:a",
            "aac",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
        ],
        check,
        "PREVIEW_FAILED",
    )
    result = probe_file(settings, output, check)
    actual = seconds(result.format.get("duration"))
    if actual is None or abs(actual * 1000 - meta["duration_ms"]) > 500:
        raise AppError(
            "PREVIEW_FAILED", "The generated preview did not preserve source duration.", 422
        )
