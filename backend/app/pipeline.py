from __future__ import annotations

import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import database
from .config import WORKFOLDER
from .sources import detect_source
from .stages import STAGES


@dataclass
class PipelineArtifacts:
    session: Path | None = None
    video_file: Path | None = None
    vocals_file: Path | None = None
    background_file: Path | None = None
    subtitles_file: Path | None = None
    references_file: Path | None = None
    tts_dir: Path | None = None
    aligned_dir: Path | None = None
    alignment_file: Path | None = None
    voice_file: Path | None = None
    mixed_audio_file: Path | None = None
    final_video: Path | None = None


def _write_log(task_id: str, message: str) -> None:
    path = database.log_path(task_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = database.now_iso()
    with path.open("a", encoding="utf-8") as handle:
        for line in message.rstrip().splitlines() or [""]:
            handle.write(f"[{timestamp}] {line}\n")


def _require(value, name: str):
    if value is None:
        raise RuntimeError(f"Missing pipeline artifact: {name}")
    return value


def _require_existing(path: Path, name: str) -> Path:
    if not path.exists():
        raise RuntimeError(f"Missing cached pipeline artifact: {name} ({path})")
    return path


class PipelineRunner:
    def __init__(self, task_id: str):
        self.task_id = task_id
        self.artifacts = PipelineArtifacts()
        self._stage_handlers: dict[str, Callable[[dict], None]] = {
            "download": self._download,
            "demucs": self._demucs,
            "subtitle_ocr": self._subtitle_ocr,
            "speaker_cluster": self._speaker_cluster,
            "reference_audio": self._reference_audio,
            "tts": self._tts,
            "align": self._align,
            "mix": self._mix,
            "remux": self._remux,
        }

    def run(self) -> None:
        task = database.get_task(self.task_id)
        if not task:
            return

        database.update_task(self.task_id, status="running", started_at=database.now_iso())
        self.log("Task started")

        try:
            for stage in STAGES:
                self._run_stage(stage.name)
                if stage.name == "download" and self._should_pause_for_roi():
                    database.update_task(
                        self.task_id,
                        status="waiting_roi",
                        current_stage="download",
                    )
                    self.log("[download] Waiting for subtitle ROI selection")
                    return
                if stage.name == "subtitle_ocr" and self._should_pause_for_review():
                    database.update_task(
                        self.task_id,
                        status="waiting_review",
                        current_stage="subtitle_ocr",
                    )
                    self.log("[subtitle_ocr] Waiting for manual review")
                    return
            database.update_task(
                self.task_id,
                status="succeeded",
                current_stage="done",
                final_video_path=str(_require(self.artifacts.final_video, "final_video")),
                completed_at=database.now_iso(),
            )
            self.log("Task succeeded")
        except Exception as exc:
            current = database.get_task(self.task_id)
            failed_stage = current["current_stage"] if current else None
            if failed_stage and failed_stage != "done":
                database.update_stage(
                    self.task_id,
                    failed_stage,
                    status="failed",
                    completed_at=database.now_iso(),
                    error_message=str(exc),
                    last_message="Failed",
                )
            database.update_task(
                self.task_id,
                status="failed",
                error_message=str(exc),
                completed_at=database.now_iso(),
            )
            self.log("Task failed")
            self.log(traceback.format_exc())

    def _should_pause_for_review(self) -> bool:
        task = database.get_task(self.task_id)
        if not task:
            return False
        return task.get("review_mode") == "manual" and not task.get("review_completed")

    def _should_pause_for_roi(self) -> bool:
        task = database.get_task(self.task_id)
        if not task:
            return False
        return not task.get("roi_completed")

    def log(self, message: str) -> None:
        _write_log(self.task_id, message)

    def stage_message(self, stage: str, message: str) -> None:
        database.update_stage(self.task_id, stage, last_message=message)
        self.log(f"[{stage}] {message}")

    def _stage_status(self, stage: str) -> str | None:
        task = database.get_task(self.task_id)
        for entry in task["stages"] if task else []:
            if entry["name"] == stage:
                return entry["status"]
        return None

    def _run_stage(self, stage: str) -> None:
        if self._stage_status(stage) == "succeeded":
            database.update_task(self.task_id, current_stage=stage)
            self._restore_cached_stage(stage, database.get_task(self.task_id))
            self.log(f"[{stage}] Reused cached output")
            return
        database.update_task(self.task_id, current_stage=stage)
        database.update_stage(
            self.task_id,
            stage,
            status="running",
            started_at=database.now_iso(),
            completed_at=None,
            error_message=None,
        )
        self.stage_message(stage, "Started")
        self._stage_handlers[stage](database.get_task(self.task_id))
        database.update_stage(
            self.task_id,
            stage,
            status="succeeded",
            completed_at=database.now_iso(),
            last_message="Completed",
        )
        self.log(f"[{stage}] Completed")

    def _restore_cached_stage(self, stage: str, task: dict | None) -> None:
        if not task:
            raise RuntimeError("Missing task while restoring cached pipeline artifacts.")
        session_path = task.get("session_path")
        if not session_path:
            raise RuntimeError("Missing cached pipeline artifact: session_path")

        session = _require_existing(Path(session_path), "session")
        self.artifacts.session = session

        if stage == "download":
            self.artifacts.video_file = _require_existing(session / "media" / "video_source.mp4", "video_file")
            return
        if stage == "demucs":
            self.artifacts.vocals_file = _require_existing(session / "media" / "vocals.wav", "vocals_file")
            self.artifacts.background_file = _require_existing(session / "media" / "background.wav", "background_file")
            return
        if stage in {"subtitle_ocr", "speaker_cluster"}:
            self.artifacts.subtitles_file = _require_existing(session / "metadata" / "subtitles.json", "subtitles_file")
            return
        if stage == "reference_audio":
            self.artifacts.references_file = _require_existing(session / "metadata" / "references.json", "references_file")
            return
        if stage == "tts":
            self.artifacts.tts_dir = _require_existing(session / "segments" / "tts", "tts_dir")
            return
        if stage == "align":
            self.artifacts.aligned_dir = _require_existing(session / "segments" / "aligned", "aligned_dir")
            self.artifacts.alignment_file = _require_existing(session / "metadata" / "alignment.json", "alignment_file")
            return
        if stage == "mix":
            self.artifacts.voice_file = _require_existing(session / "tmp" / "generated_voice.wav", "voice_file")
            self.artifacts.mixed_audio_file = _require_existing(session / "tmp" / "mixed_audio.wav", "mixed_audio_file")
            return
        if stage == "remux":
            self.artifacts.final_video = _require_existing(session / "media" / "final.mp4", "final_video")
            return
        raise RuntimeError(f"Unknown pipeline stage: {stage}")

    def _download(self, task: dict) -> None:
        from .adapters.ytdlp import download_video

        source = detect_source(task["url"])
        proxy_port = database.get_ytdlp_settings()["proxy_port"]
        session, info = download_video(task["url"], WORKFOLDER, source, proxy_port)
        self.artifacts.session = session
        self.artifacts.video_file = session / "media" / "video_source.mp4"
        title = (info.get("title") or "").strip() or None
        database.update_task(self.task_id, session_path=str(session), title=title)
        self.stage_message("download", f"[{source.name}] {title or 'Downloaded'} -> {session}")

    def _demucs(self, _: dict) -> None:
        from .adapters.demucs import separate_audio

        session = _require(self.artifacts.session, "session")
        video_file = _require(self.artifacts.video_file, "video_file")
        self.artifacts.vocals_file, self.artifacts.background_file = separate_audio(video_file, session)
        self.stage_message(
            "demucs",
            f"Vocals: {self.artifacts.vocals_file.name}, background: {self.artifacts.background_file.name}",
        )

    def _subtitle_ocr(self, task: dict) -> None:
        import json as _json

        from .adapters.subtitle_ocr import extract_subtitles

        session = _require(self.artifacts.session, "session")
        video_file = _require(self.artifacts.video_file, "video_file")
        settings = database.get_vse_settings()
        self.artifacts.subtitles_file = extract_subtitles(
            video_file,
            session,
            settings["ocr_mode"],
            settings["install_dir"],
            task.get("subtitle_areas") or settings["subtitle_areas"],
            lambda message: self.log(f"[subtitle_ocr] {message}"),
        )
        entries = _json.loads(self.artifacts.subtitles_file.read_text(encoding="utf-8"))
        self.stage_message("subtitle_ocr", f"OCR returned {len(entries)} subtitle lines")

    def _speaker_cluster(self, _: dict) -> None:
        import json as _json

        from .adapters.speaker_cluster import cluster_subtitle_speakers

        subtitles_file = _require(self.artifacts.subtitles_file, "subtitles_file")
        self.artifacts.subtitles_file = cluster_subtitle_speakers(subtitles_file)
        entries = _json.loads(subtitles_file.read_text(encoding="utf-8"))
        speakers = sorted({entry.get("speaker_id") or "speaker_1" for entry in entries})
        self.stage_message("speaker_cluster", f"Assigned {len(speakers)} speaker(s): {', '.join(speakers)}")

    def _reference_audio(self, _: dict) -> None:
        from .adapters.reference_audio import build_reference_audio

        session = _require(self.artifacts.session, "session")
        vocals_file = _require(self.artifacts.vocals_file, "vocals_file")
        subtitles_file = _require(self.artifacts.subtitles_file, "subtitles_file")
        self.artifacts.references_file = build_reference_audio(vocals_file, subtitles_file, session)
        self.stage_message("reference_audio", f"References -> {self.artifacts.references_file.name}")

    def _tts(self, _: dict) -> None:
        from .adapters.voxcpm import generate_tts_from_subtitles

        session = _require(self.artifacts.session, "session")
        subtitles_file = _require(self.artifacts.subtitles_file, "subtitles_file")
        references_file = _require(self.artifacts.references_file, "references_file")
        self.artifacts.tts_dir = generate_tts_from_subtitles(
            subtitles_file,
            references_file,
            session,
            lambda message: self.stage_message("tts", message),
        )
        wav_count = len(list(self.artifacts.tts_dir.glob("*.wav")))
        self.stage_message("tts", f"Generated {wav_count} TTS clips")

    def _align(self, _: dict) -> None:
        from .adapters.audio import align_tts_to_subtitles

        session = _require(self.artifacts.session, "session")
        subtitles_file = _require(self.artifacts.subtitles_file, "subtitles_file")
        tts_dir = _require(self.artifacts.tts_dir, "tts_dir")
        self.artifacts.aligned_dir, self.artifacts.alignment_file = align_tts_to_subtitles(
            subtitles_file,
            tts_dir,
            session,
        )
        self.stage_message("align", f"Aligned clips -> {self.artifacts.aligned_dir}")

    def _mix(self, _: dict) -> None:
        from .adapters.audio import mix_voice_timeline

        session = _require(self.artifacts.session, "session")
        subtitles_file = _require(self.artifacts.subtitles_file, "subtitles_file")
        aligned_dir = _require(self.artifacts.aligned_dir, "aligned_dir")
        background_file = _require(self.artifacts.background_file, "background_file")
        self.artifacts.voice_file, self.artifacts.mixed_audio_file = mix_voice_timeline(
            subtitles_file,
            aligned_dir,
            background_file,
            session,
        )
        self.stage_message("mix", f"Mixed audio -> {self.artifacts.mixed_audio_file.name}")

    def _remux(self, _: dict) -> None:
        from .adapters.ffmpeg import remux_video, resolve_supported_video_encoder

        session = _require(self.artifacts.session, "session")
        video_file = _require(self.artifacts.video_file, "video_file")
        mixed_audio_file = _require(self.artifacts.mixed_audio_file, "mixed_audio_file")
        video_encoder = resolve_supported_video_encoder(database.get_ffmpeg_settings()["video_encoder"])
        self.artifacts.final_video = remux_video(video_file, mixed_audio_file, session, video_encoder)
        size_mb = self.artifacts.final_video.stat().st_size / (1024 * 1024)
        self.stage_message("remux", f"Final video: {self.artifacts.final_video} ({size_mb:.1f} MB)")


def run_task(task_id: str) -> None:
    PipelineRunner(task_id).run()
