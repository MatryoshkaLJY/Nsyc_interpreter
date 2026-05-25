from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Callable

import soundfile as sf

from ..config import MODEL_CACHE_DIR

_MODEL = None


def _format_bytes(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{size} B"


def _directory_size(path: Path) -> int:
    total = 0
    if not path.exists():
        return total
    for child in path.rglob("*"):
        try:
            if child.is_file():
                total += child.stat().st_size
        except OSError:
            continue
    return total


def _start_cache_monitor(cache_dir: Path, log_callback: Callable[[str], None] | None) -> threading.Event | None:
    if not log_callback:
        return None

    stop_event = threading.Event()

    def monitor() -> None:
        last_size = -1
        while not stop_event.wait(15):
            size = _directory_size(cache_dir)
            if size != last_size:
                log_callback(f"Model cache size: {_format_bytes(size)}")
                last_size = size

    thread = threading.Thread(target=monitor, daemon=True)
    thread.start()
    return stop_event


def _model_path(log_callback: Callable[[str], None] | None = None) -> Path:
    configured_dir = os.getenv("VOXCPM_MODEL_DIR")
    if configured_dir:
        path = Path(configured_dir).expanduser()
        if not path.exists():
            raise RuntimeError(f"VOXCPM_MODEL_DIR does not exist: {path}")
        if log_callback:
            log_callback(f"Using VOXCPM_MODEL_DIR: {path}")
        return path

    model_id = os.getenv("VOXCPM_MODEL", "OpenBMB/VoxCPM2")
    local_dir = MODEL_CACHE_DIR / model_id.replace("/", "__")
    if log_callback:
        log_callback(f"VOXCPM_MODEL_DIR is not set; resolving {model_id} in {local_dir}")
        log_callback("First run may download several GB before TTS generation starts.")
    from modelscope import snapshot_download

    stop_monitor = _start_cache_monitor(local_dir, log_callback)
    try:
        downloaded = snapshot_download(model_id, local_dir=str(local_dir))
    finally:
        if stop_monitor:
            stop_monitor.set()
    if log_callback:
        log_callback(f"Model path resolved: {downloaded}")
    return Path(downloaded)


def _load_model(log_callback: Callable[[str], None] | None = None):
    global _MODEL
    if _MODEL is None:
        if log_callback:
            log_callback("Importing VoxCPM2")
        from voxcpm import VoxCPM

        model_path = _model_path(log_callback)
        if log_callback:
            log_callback("Loading VoxCPM2 model")
        started_at = time.monotonic()
        _MODEL = VoxCPM.from_pretrained(
            str(model_path),
            load_denoiser=os.getenv("VOXCPM_LOAD_DENOISER", "false").lower() == "true",
        )
        if log_callback:
            log_callback(f"VoxCPM2 model loaded in {time.monotonic() - started_at:.1f}s")
    elif log_callback:
        log_callback("Reusing loaded VoxCPM2 model")
    return _MODEL


def _log_every() -> int:
    value = os.getenv("VOXCPM_TTS_LOG_EVERY", "5").strip()
    try:
        parsed = int(value)
    except ValueError:
        return 5
    return max(1, parsed)


def generate_tts_from_subtitles(
    subtitles_file: Path,
    references_file: Path,
    session: Path,
    log_callback: Callable[[str], None] | None = None,
) -> Path:
    output_dir = session / "segments" / "tts"
    output_dir.mkdir(parents=True, exist_ok=True)
    subtitles = json.loads(subtitles_file.read_text(encoding="utf-8"))
    references = json.loads(references_file.read_text(encoding="utf-8"))["references"]
    if log_callback:
        log_callback(f"Preparing {len(subtitles)} subtitle lines with {len(references)} speaker reference(s)")
    model = _load_model(log_callback)

    log_every = _log_every()
    generated = 0
    skipped = 0
    for index, item in enumerate(subtitles, start=1):
        subtitle_id = item.get("id") or f"{index:04d}"
        output_file = output_dir / f"{subtitle_id}.wav"
        if output_file.exists():
            skipped += 1
            if log_callback and (index == 1 or index % log_every == 0 or index == len(subtitles)):
                log_callback(f"TTS progress {index}/{len(subtitles)} generated={generated} skipped={skipped}")
            continue
        speaker_id = item.get("speaker_id") or "speaker_1"
        reference = references.get(speaker_id) or next(iter(references.values()), None)
        if not reference:
            raise RuntimeError(f"No reference audio is available for {speaker_id}.")
        if log_callback:
            log_callback(f"Generating clip {index}/{len(subtitles)} ({subtitle_id}, {speaker_id})")
        wav = model.generate(
            text=item.get("text") or "",
            reference_wav_path=reference["path"],
            cfg_value=float(os.getenv("VOXCPM_CFG_VALUE", "2.0")),
            inference_timesteps=int(os.getenv("VOXCPM_INFERENCE_TIMESTEPS", "10")),
        )
        sf.write(output_file, wav, model.tts_model.sample_rate)
        generated += 1
        if log_callback and (index == 1 or index % log_every == 0 or index == len(subtitles)):
            log_callback(f"TTS progress {index}/{len(subtitles)} generated={generated} skipped={skipped}")

    return output_dir
