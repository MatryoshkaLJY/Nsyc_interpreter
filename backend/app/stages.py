from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StageSpec:
    name: str
    label: str


STAGES: tuple[StageSpec, ...] = (
    StageSpec("download", "Download"),
    StageSpec("demucs", "Demucs"),
    StageSpec("subtitle_ocr", "Subtitle OCR"),
    StageSpec("speaker_cluster", "Speaker cluster"),
    StageSpec("reference_audio", "Reference audio"),
    StageSpec("tts", "VoxCPM2 TTS"),
    StageSpec("align", "Align"),
    StageSpec("mix", "Mix"),
    StageSpec("remux", "Remux"),
)


STAGE_NAMES = tuple(stage.name for stage in STAGES)
