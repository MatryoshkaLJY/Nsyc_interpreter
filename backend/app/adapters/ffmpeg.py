from __future__ import annotations

import subprocess
from pathlib import Path
from typing import TypedDict

from ..config import ffmpeg_binary

DEFAULT_VIDEO_ENCODER = "copy"


class VideoEncoderSpec(TypedDict):
    label: str
    args: list[str]


VIDEO_ENCODERS: dict[str, VideoEncoderSpec] = {
    "copy": {
        "label": "copy (preserve original video)",
        "args": [],
    },
    "libx264": {
        "label": "libx264 (CPU)",
        "args": ["-preset", "fast", "-crf", "23"],
    },
    "h264_nvenc": {
        "label": "h264_nvenc (NVIDIA NVENC)",
        "args": ["-preset", "p4", "-cq", "23", "-b:v", "0"],
    },
}


def _ffmpeg_encoder_names() -> set[str]:
    try:
        result = subprocess.run(
            [ffmpeg_binary(), "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
        )
    except OSError:
        return set()
    if result.returncode != 0:
        return set()

    names: set[str] = set()
    for line in result.stdout.splitlines():
        parts = line.strip().split()
        if len(parts) < 2 or not parts[0].startswith("V"):
            continue
        names.add(parts[1])
    return names


def supported_video_encoders() -> list[dict[str, str]]:
    available = _ffmpeg_encoder_names()
    values = ["copy", *[name for name in VIDEO_ENCODERS if name != "copy" and name in available]]
    return [
        {"value": name, "label": str(VIDEO_ENCODERS[name]["label"])}
        for name in values
    ]


def is_supported_video_encoder(video_encoder: str) -> bool:
    encoder = video_encoder.strip() or DEFAULT_VIDEO_ENCODER
    return encoder in {item["value"] for item in supported_video_encoders()}


def resolve_supported_video_encoder(video_encoder: str) -> str:
    encoder = video_encoder.strip() or DEFAULT_VIDEO_ENCODER
    if encoder not in VIDEO_ENCODERS:
        return DEFAULT_VIDEO_ENCODER
    return encoder if is_supported_video_encoder(encoder) else DEFAULT_VIDEO_ENCODER


def video_encoder_args(video_encoder: str) -> list[str]:
    encoder = video_encoder.strip() or DEFAULT_VIDEO_ENCODER
    if encoder not in VIDEO_ENCODERS:
        encoder = DEFAULT_VIDEO_ENCODER
    if encoder == "copy":
        return ["-c:v", "copy"]
    return ["-c:v", encoder, *VIDEO_ENCODERS[encoder]["args"]]


def remux_video(
    video_file: Path,
    mixed_audio_file: Path,
    session: Path,
    video_encoder: str = DEFAULT_VIDEO_ENCODER,
) -> Path:
    media_dir = session / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    final_video = media_dir / "final.mp4"
    if final_video.exists():
        return final_video

    subprocess.run(
        [
            ffmpeg_binary(),
            "-y",
            "-i",
            str(video_file),
            "-i",
            str(mixed_audio_file),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            *video_encoder_args(video_encoder),
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            "-shortest",
            str(final_video),
        ],
        check=True,
        capture_output=True,
    )
    return final_video
