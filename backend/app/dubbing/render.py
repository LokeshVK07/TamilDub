import json
import math
import os
import re
from pathlib import Path

import numpy as np

from app.core.config import ROOT
from app.core.errors import AppError
from app.dubbing import audio
from app.dubbing.config import DEMUCS_FILE, DEMUCS_SHA256
from app.dubbing.voice import local_path
from app.services import media
from app.services.storage import atomic_write, digest, json_bytes
from app.services.whisper_engine import model_ready


def ffmpeg(settings, arguments, stage, check, *, diagnostics=False):
    return media.run(
        settings.ffmpeg_path,
        [
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "info" if diagnostics else "error",
            "-y",
            *arguments,
        ],
        settings.ffmpeg_timeout_seconds,
        ("FFMPEG", stage, "FFmpeg could not complete this dubbing stage."),
        check,
        diagnostics=diagnostics,
    )


def local_input(path):
    return [
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,wav",
        "-i",
        str(path),
    ]


def loudness(settings, path, check):
    output = ffmpeg(
        settings,
        [
            *local_input(path),
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json",
            "-f",
            "null",
            "-",
        ],
        "DUBBING_LOUDNESS_FAILED",
        check,
        diagnostics=True,
    ).decode("utf-8", "replace")
    try:
        pieces = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", output)
        data = json.loads(pieces[-1])
        values = {
            key: float(data[key])
            for key in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
        }
        if not all(math.isfinite(val) for val in values.values()):
            raise ValueError("unmeasurable loudness")
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise AppError(
            "DUBBING_LOUDNESS_INVALID", "FFmpeg could not measure audio loudness.", 422
        ) from exc
    return values


def normalize(settings, source, target, check):
    stats = loudness(settings, source, check)
    parameters = {
        "measured_I": "input_i",
        "measured_TP": "input_tp",
        "measured_LRA": "input_lra",
        "measured_thresh": "input_thresh",
        "offset": "target_offset",
    }
    values = ":".join(f"{field}={stats[key]}" for field, key in parameters.items())
    ffmpeg(
        settings,
        [
            *local_input(source),
            "-af",
            f"loudnorm=I=-16:TP=-1.5:LRA=11:linear=true:{values}",
            "-ar",
            str(audio.RATE),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(target),
        ],
        "DUBBING_LOUDNESS_FAILED",
        check,
    )
    normalized = loudness(settings, target, check)
    if normalized["input_tp"] > -0.9:
        raise AppError("DUBBING_TRUE_PEAK", "The normalized mix exceeded the permitted peak.", 422)
    return {
        "integrated_lufs": normalized["input_i"],
        "true_peak_dbtp": normalized["input_tp"],
        "loudness_range_lu": normalized["input_lra"],
        "target_lufs": -16,
        "target_peak_dbtp": -1.5,
    }


class Demucs:
    def __init__(self, settings):
        self.settings = settings
        executable = "Scripts/python.exe" if os.name == "nt" else "bin/python"
        self.python = local_path(
            settings.dubbing_separator_python, ROOT.parent / ".tools/dub-demucs" / executable
        )
        self.cache = local_path(
            settings.dubbing_separator_cache, settings.model_cache_dir / "demucs"
        )

    def ready(self):
        return (
            self.python.is_file()
            and (self.cache / DEMUCS_FILE).is_file()
            and (self.cache / "htdemucs.yaml").is_file()
        )

    def separate(self, source, directory, check):
        if not self.ready():
            raise AppError(
                "DUBBING_SEPARATOR_NOT_PREPARED",
                "Prepare Demucs or explicitly choose a different background mode.",
                409,
            )
        model = self.cache / DEMUCS_FILE
        if (
            digest(model) != DEMUCS_SHA256
            or (self.cache / "htdemucs.yaml").read_text(encoding="utf-8").strip()
            != "models: ['955717e8']"
        ):
            raise AppError(
                "DUBBING_SEPARATOR_MODEL_INVALID",
                "The Demucs checkpoint or model manifest failed validation.",
                409,
            )
        media.run(
            str(self.python),
            [
                "-m",
                "demucs.separate",
                "--repo",
                str(self.cache),
                "-n",
                "htdemucs",
                "--two-stems",
                "vocals",
                "-d",
                "cpu",
                "--shifts",
                "0",
                "--jobs",
                "0",
                "-o",
                str(directory),
                str(source),
            ],
            self.settings.dubbing_separator_timeout_seconds,
            (
                "DEMUCS",
                "DUBBING_SEPARATION_FAILED",
                "Local background separation failed. Choose another mode explicitly to continue.",
            ),
            check,
        )
        result = directory / "htdemucs" / Path(source).stem / "no_vocals.wav"
        if not result.is_file():
            raise AppError(
                "DUBBING_SEPARATION_FAILED", "Demucs did not produce a background stem.", 422
            )
        return result


def encode_video(settings, video, mix, output, source, include_original, check):
    transformations = source["media"]
    video_index = int(transformations["video_stream"])
    codec = transformations["video_codec"]
    codecs = (
        ["copy", "libx264"]
        if codec == "h264" and transformations.get("browser_compatible")
        else ["libx264"]
    )
    for choice in codecs:
        try:
            options = ["-c:v", choice]
            if choice != "copy":
                options += [
                    "-preset",
                    "veryfast",
                    "-crf",
                    "19",
                    "-pix_fmt",
                    "yuv420p",
                    "-vf",
                    "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                ]
            maps = ["-map", f"0:{video_index}", "-map", "1:a:0"]
            tags = ["-metadata:s:a:0", "language=tam", "-disposition:a:0", "default"]
            if include_original:
                maps += ["-map", f"0:{int(transformations['selected_audio_stream'])}"]
                tags += ["-metadata:s:a:1", "language=eng", "-disposition:a:1", "0"]
            ffmpeg(
                settings,
                [
                    *local_input(video),
                    *local_input(mix),
                    *maps,
                    *options,
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    *tags,
                    "-map_metadata",
                    "-1",
                    "-map_chapters",
                    "-1",
                    "-movflags",
                    "+faststart",
                    str(output),
                ],
                "DUBBING_VIDEO_FAILED",
                check,
            )
            probe = media.probe_file(settings, output, check)
            duration = media.seconds(probe.format.get("duration"), 0)
            streams = [stream for stream in probe.streams if stream.codec_type == "audio"]
            if (
                abs(duration * 1000 - source["script"]["duration_ms"]) > 180
                or len(streams) != (2 if include_original else 1)
                or streams[0].tags.get("language") != "tam"
                or not streams[0].disposition.get("default")
                or not any(
                    stream.codec_type == "video" and stream.width and stream.height
                    for stream in probe.streams
                )
            ):
                raise AppError(
                    "DUBBING_VIDEO_INVALID",
                    "Video length or audio stream metadata failed validation.",
                    422,
                )
            ffmpeg(
                settings,
                [
                    "-xerror",
                    *local_input(output),
                    "-map",
                    "0:v:0",
                    "-map",
                    "0:a",
                    "-f",
                    "null",
                    "-",
                ],
                "DUBBING_VIDEO_DECODE_FAILED",
                check,
            )
            return {
                "duration_ms": round(duration * 1000),
                "video_encoding": choice,
                "audio_streams": len(streams),
            }
        except AppError:
            if choice == "libx264":
                raise
    raise AssertionError("Unreachable encoding state")


def residual_english(settings, engine, path, check):
    if engine is None or not model_ready(settings):
        return {"status": "not_available", "findings": []}
    try:
        normalized = path.with_name("background-review.wav")
        audio.pcm_convert(settings, path, normalized, check, channels=1, rate=16000)
        engine.prepare()
        evidence = engine.transcribe(normalized, lambda _: None, check)
    except AppError as error:
        if error.code not in {"MODEL_NOT_AVAILABLE", "TRANSCRIPTION_FAILED"}:
            raise
        return {"status": "not_available", "findings": []}
    findings = []
    for cue in evidence["segments"]:
        start, end = cue["start"], cue["end"]
        text = cue["text"].strip()
        if (
            start is not None
            and end is not None
            and end - start >= 0.45
            and cue["avg_logprob"] is not None
            and cue["avg_logprob"] >= -0.7
            and cue["no_speech_prob"] is not None
            and cue["no_speech_prob"] < 0.35
            and len(re.findall(r"[A-Za-z]+", text)) >= 2
        ):
            findings.append(
                {"start_ms": round(start * 1000), "end_ms": round(end * 1000), "text": text}
            )
    return {"status": "review" if findings else "none_detected", "findings": findings}


def build_render(
    settings,
    separator,
    source,
    mix,
    rows,
    speeches,
    video,
    original,
    folder,
    check,
    progress,
    *,
    english_engine=None,
):
    plan = audio.placements(source, rows, settings.dubbing_max_speed)
    if any(item.issue for item in plan):
        raise AppError(
            "DUBBING_TIMING_REVIEW", "Fix missing speech or timing overruns before rendering.", 409
        )
    duration = source["script"]["duration_ms"]
    frames = duration * audio.RATE // 1000
    dialogue = np.zeros((frames, 2), dtype=np.float32)
    timeline, warnings = [], []
    for index, (item, speech, cue) in enumerate(
        zip(plan, speeches, source["script"]["segments"], strict=True)
    ):
        check()
        converted = audio.final_path(folder, f"tmp/fit-{index}.wav")
        audio.pcm_convert(settings, speech, converted, check, tempo=item.speed)
        samples, _ = audio.read_pcm(
            converted, max_seconds=125, required_rate=audio.RATE, required_channels=1, audible=True
        )
        converted.unlink(missing_ok=True)
        start = item.start_ms * audio.RATE // 1000
        end = start + len(samples)
        if end > frames or len(samples) > item.available_ms * audio.RATE // 1000:
            raise AppError(
                "DUBBING_TIMING_REVIEW",
                "Measured fitted speech exceeded the cue window. Increase its synthesis pace or move its start.",
                409,
            )
        dialogue[start:end] = samples
        timeline.append(
            {
                **item.as_dict(),
                "source_segment_id": cue["segment_id"],
                "start_sample": start,
                "end_sample": end,
                "end_ms": math.ceil(end * 1000 / audio.RATE),
                "output_duration_ms": math.ceil(len(samples) * 1000 / audio.RATE),
                "subtitle_text": cue["subtitle_text"],
            }
        )
        progress("dubbing_timing", 10 + round(30 * (index + 1) / len(plan)))

    background = None
    background_file = None
    residual = {"status": "not_applicable", "findings": []}
    if mix["background"] != "dialogue_only":
        progress("dubbing_background", 43)
        path = original
        if mix["background"] == "separated":
            path = separator.separate(original, folder / "tmp" / "separation", check)
            warnings.append(
                "Demucs can leave residual English dialogue. Listen to the isolated background before approval."
            )
        else:
            warnings.append(
                "Original audio outside approved cues can contain uncaptioned English speech. Listen to the background before approval."
            )
        converted = audio.final_path(folder, "tmp/background.wav")
        audio.pcm_convert(settings, path, converted, check, channels=2)
        samples, _ = audio.read_pcm(
            converted, max_seconds=905, required_rate=audio.RATE, required_channels=2
        )
        if mix["background"] == "separated":
            source_info = media.probe_file(settings, original, check)
            original_seconds = media.seconds(source_info.format.get("duration"), 0)
            if abs(len(samples) / audio.RATE - original_seconds) > 0.25:
                raise AppError(
                    "DUBBING_BACKGROUND_LENGTH",
                    "The separated background has an unexpected duration.",
                    422,
                )
        background = audio.align_background(samples, frames, source["media"]["audio_offset_ms"])
        if mix["background"] == "separated":
            audio.mask_dialogue(
                background,
                [(row["start_ms"], row["end_ms"]) for row in timeline],
                pad_ms=0,
                gain=10 ** (mix.get("background_duck_db", -6) / 20),
            )
        else:
            audio.mask_dialogue(
                background,
                [
                    (min(cue["start_ms"], row["start_ms"]), max(cue["end_ms"], row["end_ms"]))
                    for cue, row in zip(source["script"]["segments"], timeline, strict=True)
                ],
            )
        if float(np.max(np.abs(background))) < audio.SILENCE_FLOOR:
            warnings.append("The selected background mode yielded no audible background.")
        background_file = folder / "background.wav"
        audio.write_pcm(background_file, background)
        residual = residual_english(settings, english_engine, background_file, check)
        (folder / "background-review.wav").unlink(missing_ok=True)
        if residual["status"] == "review":
            warnings.append(
                "English speech may remain in the background. Check the time ranges in the quality report."
            )
    dialogue_file, intermediate, mix_file = (
        folder / "dialogue.wav",
        folder / "tmp" / "mixed.wav",
        folder / "tamil.wav",
    )
    audio.write_pcm(dialogue_file, dialogue)
    audio.write_pcm(intermediate, audio.mix_pcm(dialogue, background, mix))
    progress("dubbing_loudness", 58)
    stats = normalize(settings, intermediate, mix_file, check)
    mixed, _ = audio.read_pcm(
        mix_file, max_seconds=905, required_rate=audio.RATE, required_channels=2, audible=True
    )
    if abs(len(mixed) - frames) > 2:
        raise AppError(
            "DUBBING_MIX_TIMELINE", "The normalized mix length changed unexpectedly.", 422
        )
    if abs(stats["integrated_lufs"] - stats["target_lufs"]) > 2:
        warnings.append("Measured loudness is outside the target range. Listen before approval.")
    srt, vtt = folder / "tamil.srt", folder / "tamil.vtt"
    atomic_write(srt, audio.captions(timeline, vtt=False).encode())
    atomic_write(vtt, audio.captions(timeline, vtt=True).encode())
    progress("dubbing_video", 75)
    output = folder / "dubbed.mp4"
    video_info = encode_video(
        settings, video, mix_file, output, source, mix["include_original_track"], check
    )
    progress("dubbing_validation", 95)
    report = {
        "timeline": timeline,
        "loudness": stats,
        "video": video_info,
        "background_mode": mix["background"],
        "residual_english": residual,
        "mix": mix,
        "warnings": warnings,
        "sample_rate": audio.RATE,
        "channels": audio.CHANNELS,
        "frame_count": frames,
        "translation_revision": source["script"]["approved_translation_revision"],
        "source_script_checksum": source["script_digest"],
        "speech_verification": [{"segment_id": row.id, **row.verification} for row in rows],
    }
    quality = folder / "quality.json"
    atomic_write(quality, json_bytes(report))
    files = {
        "VIDEO": (output, "video/mp4"),
        "TAMIL_AUDIO": (mix_file, "audio/wav"),
        "DIALOGUE": (dialogue_file, "audio/wav"),
        "SRT": (srt, "application/x-subrip"),
        "VTT": (vtt, "text/vtt"),
        "QUALITY": (quality, "application/json"),
    }
    if background_file:
        files["BACKGROUND"] = (background_file, "audio/wav")
    return report, files
