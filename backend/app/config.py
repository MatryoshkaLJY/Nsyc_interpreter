from __future__ import annotations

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


def vse_defaults() -> dict[str, str]:
    return {
        "install_dir": str(DEFAULT_VSE_INSTALL_DIR),
        "ocr_mode": normalize_ocr_mode(os.getenv("OCR_MODE", DEFAULT_OCR_MODE)),
    }
