from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import database
from .config import MODEL_CACHE_DIR, REPO_ROOT, ffmpeg_binary


ToolInfo = dict[str, str]


def _run_version(command: list[str], timeout: int = 10) -> tuple[bool, str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except OSError as exc:
        return False, str(exc)
    except subprocess.SubprocessError as exc:
        return False, str(exc)
    output = (result.stdout or result.stderr).strip().splitlines()
    return result.returncode == 0, output[0] if output else ""


def _tool(status: str, path: str = "", version: str = "", message: str = "") -> ToolInfo:
    return {"status": status, "path": path, "version": version, "message": message}


def _vse_python_probe(python: Path) -> tuple[bool, str]:
    modules = "cv2 Levenshtein pysrt qfluentwidgets paddle paddleocr skimage lmdb pyclipper".split()
    code = f"""
import importlib.util
import sys

mods = {modules!r}
missing = [m for m in mods if importlib.util.find_spec(m) is None]
if missing:
    print("missing: " + ",".join(missing))
    sys.exit(1)

import paddle

try:
    device = paddle.device.get_device()
except Exception:
    device = "unknown"

cuda = bool(paddle.is_compiled_with_cuda())
print(f"dependencies ok; paddle {{paddle.__version__}}; cuda={{cuda}}; device={{device}}")
sys.exit(0 if cuda else 2)
"""
    return _run_version([str(python), "-c", code])


def _command_tool(binary: str, args: list[str], missing_message: str) -> ToolInfo:
    path = shutil.which(binary) if "/" not in binary else binary
    if not path:
        return _tool("missing", message=missing_message)
    ok, version = _run_version([path, *args])
    if not ok:
        return _tool("error", path=path, message=version or missing_message)
    return _tool("ok", path=path, version=version)


def _venv_python() -> ToolInfo:
    python = REPO_ROOT / ".venv" / "bin" / "python"
    if not python.exists():
        return _tool("missing", path=str(python), message="Create it with: uv venv --python 3.12 .venv")
    ok, version = _run_version([str(python), "--version"])
    if not ok:
        return _tool("error", path=str(python), message=version)
    status = "ok" if "Python 3.12" in version else "error"
    message = "" if status == "ok" else "The backend must run on Python 3.12."
    return _tool(status, path=str(python), version=version, message=message)


def _yt_dlp() -> ToolInfo:
    candidate = REPO_ROOT / ".venv" / "bin" / "yt-dlp"
    binary = str(candidate) if candidate.exists() else "yt-dlp"
    return _command_tool(binary, ["--version"], "Install yt-dlp in .venv.")


def _demucs() -> ToolInfo:
    api = REPO_ROOT / "submodule" / "demucs" / "demucs" / "api.py"
    if api.exists():
        return _tool("ok", path=str(api), message="Demucs source is present.")
    return _tool("missing", path=str(api), message="Demucs submodule is missing.")


def _voxcpm2() -> ToolInfo:
    model_dir = os.getenv("VOXCPM_MODEL_DIR", "").strip()
    if model_dir:
        path = Path(model_dir).expanduser()
        if path.exists():
            return _tool("ok", path=str(path), message="Using VOXCPM_MODEL_DIR.")
        return _tool("missing", path=str(path), message="VOXCPM_MODEL_DIR does not exist.")
    model_id = os.getenv("VOXCPM_MODEL", "OpenBMB/VoxCPM2")
    cache_dir = MODEL_CACHE_DIR / model_id.replace("/", "__")
    ok, version = _run_version([str(REPO_ROOT / ".venv" / "bin" / "python"), "-c", "import voxcpm; print('voxcpm import ok')"])
    if ok:
        if (cache_dir / "model.safetensors").exists():
            return _tool("ok", path=str(cache_dir), version=version, message="Using cached ModelScope model.")
        return _tool(
            "ok",
            path=str(cache_dir),
            version=version,
            message="Package import ok; model will download on first TTS run unless VOXCPM_MODEL_DIR is set.",
        )
    return _tool("missing", message="Install voxcpm or set VOXCPM_MODEL_DIR.")


def _vse() -> ToolInfo:
    settings = database.get_vse_settings()
    install_dir = Path(settings["install_dir"]).expanduser()
    env_command = os.getenv("VSE_COMMAND", "").strip()
    if env_command:
        return _tool("ok", path=env_command, message="Using VSE_COMMAND.")
    candidates = [
        install_dir / "video-subtitle-extractor",
        install_dir / "vse",
        install_dir / "backend" / "main.py",
        install_dir / "main.py",
    ]
    for candidate in candidates:
        if candidate.exists():
            python = REPO_ROOT / ".venv" / "bin" / "python"
            if not python.exists():
                return _tool("missing", path=str(candidate), message=f"{python} does not exist.")
            ok, output = _vse_python_probe(python)
            if not ok:
                status = "missing" if output.startswith("missing:") else "error"
                message = output or "VSE Python dependencies are missing."
                if "cuda=False" in output:
                    message = f"{output}. Install paddlepaddle-gpu for GPU OCR."
                return _tool(status, path=str(candidate), message=message)
            return _tool("ok", path=str(candidate), message=f"OCR mode: {settings['ocr_mode']}; {output}")
    return _tool(
        "missing",
        path=str(install_dir),
        message="Install YaoFANGUK/video-subtitle-extractor here or set VSE_COMMAND.",
    )


def _cuda() -> ToolInfo:
    path = shutil.which("nvidia-smi")
    if not path:
        return _tool("missing", message="nvidia-smi is not available.")
    ok, version = _run_version([path, "--query-gpu=name,driver_version", "--format=csv,noheader"], timeout=15)
    if not ok:
        return _tool("error", path=path, message=version or "NVIDIA driver is not responding.")
    return _tool("ok", path=path, version=version)


def tool_health() -> dict[str, ToolInfo]:
    return {
        "ffmpeg": _command_tool(ffmpeg_binary(), ["-version"], "Install FFmpeg and make it available on PATH."),
        "uv": _command_tool("uv", ["--version"], "Install uv."),
        "python": _venv_python(),
        "yt_dlp": _yt_dlp(),
        "demucs": _demucs(),
        "voxcpm2": _voxcpm2(),
        "vse": _vse(),
        "cuda": _cuda(),
    }


def runtime_blockers() -> list[str]:
    required = ("ffmpeg", "python", "yt_dlp", "demucs", "voxcpm2", "vse", "cuda")
    health = tool_health()
    blockers: list[str] = []
    for name in required:
        info = health[name]
        if info["status"] != "ok":
            blockers.append(f"{name}: {info['message'] or info['status']}")
    return blockers
