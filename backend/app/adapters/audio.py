from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from pydub import AudioSegment

from ..config import ffmpeg_binary


ATEMPO_MIN = 0.5
ATEMPO_MAX = 2.0
ATEMPO_EPSILON = 0.01
ALIGNMENT_POLICY = "fit_before_next_subtitle_v1"


def audio_duration_ms(path: Path) -> int:
    return len(AudioSegment.from_file(path))


def build_atempo_filter(tempo: float) -> str:
    if tempo <= 0:
        raise ValueError("Tempo must be positive.")
    factors: list[float] = []
    remaining = tempo
    while remaining > ATEMPO_MAX:
        factors.append(ATEMPO_MAX)
        remaining /= ATEMPO_MAX
    while remaining < ATEMPO_MIN:
        factors.append(ATEMPO_MIN)
        remaining /= ATEMPO_MIN
    if abs(remaining - 1.0) >= ATEMPO_EPSILON or not factors:
        factors.append(remaining)
    return ",".join(f"atempo={factor:.6g}" for factor in factors)


def subtitle_speech_window_ms(subtitles: list[dict], index: int) -> int:
    item = subtitles[index]
    start_ms = int(item["start_ms"])
    subtitle_ms = max(1, int(item["end_ms"]) - start_ms)
    if index + 1 >= len(subtitles):
        return subtitle_ms

    next_start_ms = int(subtitles[index + 1]["start_ms"])
    if next_start_ms <= start_ms:
        return subtitle_ms
    return max(1, next_start_ms - start_ms)


def build_alignment_plan(input_ms: int, available_ms: int) -> dict:
    input_ms = max(1, input_ms)
    available_ms = max(1, available_ms)
    if input_ms <= available_ms:
        return {
            "mode": "original",
            "input_ms": input_ms,
            "available_ms": available_ms,
            "target_ms": input_ms,
            "tempo": 1.0,
            "filter": None,
        }

    tempo = input_ms / available_ms
    filters = f"{build_atempo_filter(tempo)},apad,atrim=0:{available_ms / 1000.0:.3f}"
    return {
        "mode": "fit_window",
        "input_ms": input_ms,
        "available_ms": available_ms,
        "target_ms": available_ms,
        "tempo": tempo,
        "filter": filters,
    }


def _cached_alignment_is_current(metadata_file: Path) -> bool:
    if not metadata_file.exists() or metadata_file.stat().st_size <= 0:
        return False
    try:
        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return metadata.get("policy") == ALIGNMENT_POLICY


def _align_one(input_file: Path, output_file: Path, available_ms: int) -> dict:
    input_ms = max(1, audio_duration_ms(input_file))
    plan = build_alignment_plan(input_ms, available_ms)
    command = [
        ffmpeg_binary(),
        "-y",
        "-i",
        str(input_file),
    ]
    if plan["filter"]:
        command.extend(["-filter:a", plan["filter"]])
    command.extend(
        [
            "-ar",
            "24000",
            "-ac",
            "1",
            str(output_file),
        ]
    )
    output_file.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        command,
        check=True,
        capture_output=True,
    )
    return plan


def align_tts_to_subtitles(subtitles_file: Path, tts_dir: Path, session: Path) -> tuple[Path, Path]:
    aligned_dir = session / "segments" / "aligned"
    metadata_file = session / "metadata" / "alignment.json"
    aligned_dir.mkdir(parents=True, exist_ok=True)
    metadata_file.parent.mkdir(parents=True, exist_ok=True)
    if _cached_alignment_is_current(metadata_file):
        return aligned_dir, metadata_file

    subtitles = json.loads(subtitles_file.read_text(encoding="utf-8"))
    alignment: list[dict] = []
    for index, item in enumerate(subtitles):
        subtitle_id = item.get("id") or f"{index + 1:04d}"
        input_file = tts_dir / f"{subtitle_id}.wav"
        if not input_file.exists():
            raise FileNotFoundError(f"Missing TTS segment: {input_file}")
        output_file = aligned_dir / f"{subtitle_id}.wav"
        start_ms = int(item["start_ms"])
        end_ms = int(item["end_ms"])
        subtitle_ms = max(1, end_ms - start_ms)
        available_ms = subtitle_speech_window_ms(subtitles, index)
        info = _align_one(input_file, output_file, available_ms)
        alignment.append(
            {
                "id": subtitle_id,
                "start_ms": start_ms,
                "end_ms": end_ms,
                "subtitle_ms": subtitle_ms,
                "path": str(output_file),
                **info,
            }
        )
    metadata_file.write_text(
        json.dumps({"policy": ALIGNMENT_POLICY, "alignment": alignment}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return aligned_dir, metadata_file


def mix_voice_timeline(subtitles_file: Path, aligned_dir: Path, background_file: Path, session: Path) -> tuple[Path, Path]:
    tmp_dir = session / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    voice_file = tmp_dir / "generated_voice.wav"
    mixed_file = tmp_dir / "mixed_audio.wav"
    if voice_file.exists() and mixed_file.exists():
        return voice_file, mixed_file

    subtitles = json.loads(subtitles_file.read_text(encoding="utf-8"))
    background = AudioSegment.from_file(background_file)
    max_end = max([int(item["end_ms"]) for item in subtitles] + [len(background)])
    voice = AudioSegment.silent(duration=max_end + 500)
    for index, item in enumerate(subtitles, start=1):
        subtitle_id = item.get("id") or f"{index:04d}"
        clip_file = aligned_dir / f"{subtitle_id}.wav"
        if not clip_file.exists():
            raise FileNotFoundError(f"Missing aligned segment: {clip_file}")
        clip = AudioSegment.from_file(clip_file) + float(os.getenv("VOICE_GAIN_DB", "0"))
        voice = voice.overlay(clip, position=max(0, int(item["start_ms"])))

    background_gain = float(os.getenv("BACKGROUND_GAIN_DB", "-8"))
    mixed = (background + background_gain).overlay(voice)
    voice.export(voice_file, format="wav")
    mixed.export(mixed_file, format="wav")
    return voice_file, mixed_file
