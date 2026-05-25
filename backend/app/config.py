from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
COOKIE_DIR = DATA_DIR / "cookies"
DB_PATH = DATA_DIR / "nsyc.sqlite"
BILIBILI_COOKIE_PATH = COOKIE_DIR / "bilibili.txt"
WORKFOLDER = Path(os.getenv("WORKFOLDER", str(REPO_ROOT / "workfolder"))).expanduser()
LOG_DIR = DATA_DIR / "logs"
MODEL_CACHE_DIR = Path(os.getenv("MODEL_CACHE_DIR", str(DATA_DIR / "modelscope"))).expanduser()
VSE_TOOLS_DIR = Path(os.getenv("VSE_TOOLS_DIR", str(DATA_DIR / "tools"))).expanduser()
DEFAULT_VSE_INSTALL_DIR = Path(
    os.getenv("VSE_INSTALL_DIR", str(VSE_TOOLS_DIR / "video-subtitle-extractor"))
).expanduser()

OCR_MODES = ("fast", "auto", "accurate")
DEFAULT_SUBTITLE_AREAS = ((0.72, 0.98, 0.08, 0.92),)
DEFAULT_OCR_MODE = os.getenv("OCR_MODE", "auto").strip().lower() or "auto"
if DEFAULT_OCR_MODE not in OCR_MODES:
    DEFAULT_OCR_MODE = "auto"

REVIEW_MODES = ("auto", "manual")
DEFAULT_REVIEW_MODE = "auto"


def ensure_runtime_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    COOKIE_DIR.mkdir(parents=True, exist_ok=True)
    WORKFOLDER.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    MODEL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    VSE_TOOLS_DIR.mkdir(parents=True, exist_ok=True)


def device() -> str:
    configured = os.getenv("DEVICE") or os.getenv("CUDA_DEVICE")
    return configured or "cuda"


def ffmpeg_binary() -> str:
    return os.getenv("FFMPEG_PATH", "").strip() or "ffmpeg"


def ffprobe_binary() -> str:
    return os.getenv("FFPROBE_PATH", "").strip() or "ffprobe"


def ytdlp_defaults() -> dict[str, str]:
    return {
        "proxy_port": os.getenv("YTDLP_PROXY_PORT", ""),
    }


def ffmpeg_defaults() -> dict[str, str]:
    return {
        "video_encoder": os.getenv("FFMPEG_VIDEO_ENCODER", "").strip() or "copy",
    }


def normalize_ocr_mode(value: str) -> str:
    mode = (value or "").strip().lower()
    return mode if mode in OCR_MODES else DEFAULT_OCR_MODE


def _parse_subtitle_area(value) -> list[float] | None:
    if not isinstance(value, list | tuple) or len(value) != 4:
        return None
    try:
        ymin, ymax, xmin, xmax = (float(part) for part in value)
    except (TypeError, ValueError):
        return None
    if not (0 <= ymin < ymax <= 1 and 0 <= xmin < xmax <= 1):
        return None
    if ymax - ymin < 0.02 or xmax - xmin < 0.02:
        return None
    return [round(ymin, 4), round(ymax, 4), round(xmin, 4), round(xmax, 4)]


def normalize_subtitle_areas(value=None) -> list[list[float]]:
    raw = value
    if raw is None:
        raw = os.getenv("NSYC_SUBTITLE_AREAS", "").strip() or os.getenv("NSYC_SUBTITLE_AREA", "").strip()
    if isinstance(raw, str):
        raw = raw.strip()
        if not raw:
            return [list(area) for area in DEFAULT_SUBTITLE_AREAS]
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = [item.split(",") for item in raw.split(";") if item.strip()]
    if isinstance(raw, list | tuple) and len(raw) == 4 and not isinstance(raw[0], list | tuple):
        raw = [raw]
    areas: list[list[float]] = []
    if isinstance(raw, list | tuple):
        for item in raw:
            area = _parse_subtitle_area(item)
            if area and area not in areas:
                areas.append(area)
            if len(areas) >= 8:
                break
    return areas or [list(area) for area in DEFAULT_SUBTITLE_AREAS]


def subtitle_areas_json(value=None) -> str:
    return json.dumps(normalize_subtitle_areas(value), separators=(",", ":"))


def vse_defaults() -> dict[str, str]:
    return {
        "install_dir": str(DEFAULT_VSE_INSTALL_DIR),
        "ocr_mode": normalize_ocr_mode(os.getenv("OCR_MODE", DEFAULT_OCR_MODE)),
        "subtitle_areas": subtitle_areas_json(),
    }
