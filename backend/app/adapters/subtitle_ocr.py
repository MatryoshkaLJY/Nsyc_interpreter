from __future__ import annotations

import json
import os
import re
import select
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from ..config import REPO_ROOT, ffmpeg_binary, ffprobe_binary, normalize_subtitle_areas


SRT_TIME_RE = re.compile(
    r"(?P<sh>\d{2}):(?P<sm>\d{2}):(?P<ss>\d{2}),(?P<sms>\d{3})\s*-->\s*"
    r"(?P<eh>\d{2}):(?P<em>\d{2}):(?P<es>\d{2}),(?P<ems>\d{3})"
)
SUBTITLE_COLOR_SAMPLE_WIDTH = 192
SUBTITLE_DEBUG_IMAGE_WIDTH = 640
MIN_COLORED_SATURATION = 0.22
NEAR_WHITE_MIN = 210
NEAR_WHITE_DISTANCE = 36
SubtitleArea = tuple[float, float, float, float]


def subtitles_path(session: Path) -> Path:
    return session / "metadata" / "subtitles.json"


def _ms(match: re.Match[str], prefix: str) -> int:
    hours = int(match.group(f"{prefix}h"))
    minutes = int(match.group(f"{prefix}m"))
    seconds = int(match.group(f"{prefix}s"))
    millis = int(match.group(f"{prefix}ms"))
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + millis


def parse_srt(content: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    blocks = re.split(r"\n\s*\n", content.replace("\r\n", "\n").strip())
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        time_index = next((i for i, line in enumerate(lines) if SRT_TIME_RE.search(line)), -1)
        if time_index < 0:
            continue
        match = SRT_TIME_RE.search(lines[time_index])
        if not match:
            continue
        text = re.sub(r"<[^>]+>", "", " ".join(lines[time_index + 1 :])).strip()
        if not text:
            continue
        index = len(entries) + 1
        entries.append(
            {
                "id": f"{index:04d}",
                "start_ms": _ms(match, "s"),
                "end_ms": _ms(match, "e"),
                "text": text,
                "color_rgb": [255, 255, 255],
                "speaker_id": None,
                "confidence": 1.0,
            }
        )
    return entries


def subtitle_areas_ratios(subtitle_areas=None) -> list[SubtitleArea]:
    return [tuple(area) for area in normalize_subtitle_areas(subtitle_areas)]


def subtitle_area_ratios(subtitle_areas=None) -> SubtitleArea:
    return subtitle_areas_ratios(subtitle_areas)[0]


def combined_subtitle_area(subtitle_areas=None) -> SubtitleArea:
    areas = subtitle_areas_ratios(subtitle_areas)
    return (
        min(area[0] for area in areas),
        max(area[1] for area in areas),
        min(area[2] for area in areas),
        max(area[3] for area in areas),
    )


def subtitle_crop_filter(area: SubtitleArea | None = None) -> str:
    ymin, ymax, xmin, xmax = area or combined_subtitle_area()
    return f"crop=iw*{xmax - xmin:.6f}:ih*{ymax - ymin:.6f}:iw*{xmin:.6f}:ih*{ymin:.6f}"


def _probe_video_size(video_file: Path) -> tuple[int, int] | None:
    try:
        result = subprocess.run(
            [
                ffprobe_binary(),
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height",
                "-of",
                "csv=p=0",
                str(video_file),
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    first = result.stdout.strip().splitlines()[0:1]
    if not first:
        return None
    parts = first[0].split(",", maxsplit=1)
    if len(parts) != 2:
        return None
    try:
        return int(parts[0]), int(parts[1])
    except ValueError:
        return None


def _subtitle_area_pixels(width: int, height: int, area: SubtitleArea | None = None) -> tuple[int, int, int, int]:
    ymin_ratio, ymax_ratio, xmin_ratio, xmax_ratio = area or combined_subtitle_area()
    ymin = max(0, min(height - 1, round(height * ymin_ratio)))
    ymax = max(ymin + 1, min(height, round(height * ymax_ratio)))
    xmin = max(0, min(width - 1, round(width * xmin_ratio)))
    xmax = max(xmin + 1, min(width, round(width * xmax_ratio)))
    return ymin, ymax, xmin, xmax


def subtitle_area_pixels(video_file: Path, subtitle_areas=None) -> tuple[int, int, int, int] | None:
    size = _probe_video_size(video_file)
    if size is None:
        return None
    width, height = size
    return _subtitle_area_pixels(width, height, combined_subtitle_area(subtitle_areas))


def _is_near_white_pixel(r: int, g: int, b: int) -> bool:
    return min(r, g, b) >= NEAR_WHITE_MIN and max(r, g, b) - min(r, g, b) <= NEAR_WHITE_DISTANCE


def _dominant_subtitle_color(raw: bytes) -> list[int]:
    buckets: dict[tuple[int, int, int], list[float]] = {}
    for i in range(0, len(raw) - 2, 3):
        r, g, b = raw[i], raw[i + 1], raw[i + 2]
        bright = max(r, g, b)
        if bright < 100:
            continue
        saturation = (bright - min(r, g, b)) / max(1, bright)
        if saturation < MIN_COLORED_SATURATION or _is_near_white_pixel(r, g, b):
            continue
        key = (r // 16, g // 16, b // 16)
        bucket = buckets.setdefault(key, [0.0, 0.0, 0.0, 0.0])
        weight = 1.0 + saturation
        bucket[0] += weight
        bucket[1] += r * weight
        bucket[2] += g * weight
        bucket[3] += b * weight
    if not buckets:
        return [255, 255, 255]
    _, values = max(buckets.items(), key=lambda item: item[1][0])
    count = max(1.0, values[0])
    return [round(values[1] / count), round(values[2] / count), round(values[3] / count)]


def sample_subtitle_color(video_file: Path, start_ms: int, end_ms: int, subtitle_areas=None) -> list[int]:
    size = _probe_video_size(video_file)
    if size is None:
        return [255, 255, 255]
    midpoint = max(0.0, (start_ms + end_ms) / 2000.0)
    try:
        result = subprocess.run(
            [
                ffmpeg_binary(),
                "-v",
                "error",
                "-ss",
                f"{midpoint:.3f}",
                "-i",
                str(video_file),
                "-frames:v",
                "1",
                "-vf",
                f"{subtitle_crop_filter(combined_subtitle_area(subtitle_areas))},scale={SUBTITLE_COLOR_SAMPLE_WIDTH}:-1",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-",
            ],
            capture_output=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return [255, 255, 255]
    if result.returncode != 0 or not result.stdout:
        return [255, 255, 255]
    return _dominant_subtitle_color(result.stdout)


def sample_subtitle_colors(video_file: Path, entries: list[dict[str, Any]], subtitle_areas=None) -> list[list[int]]:
    areas = subtitle_areas_ratios(subtitle_areas)
    if not entries:
        return []
    try:
        import cv2
    except ImportError:
        return [
            sample_subtitle_color(video_file, int(entry["start_ms"]), int(entry["end_ms"]), areas)
            for entry in entries
        ]

    cap = cv2.VideoCapture(str(video_file))
    if not cap.isOpened():
        return [
            sample_subtitle_color(video_file, int(entry["start_ms"]), int(entry["end_ms"]), areas)
            for entry in entries
        ]

    colors: list[list[int]] = []
    try:
        for entry in entries:
            midpoint_ms = max(0.0, (int(entry["start_ms"]) + int(entry["end_ms"])) / 2.0)
            cap.set(cv2.CAP_PROP_POS_MSEC, midpoint_ms)
            ok, frame = cap.read()
            if not ok or frame is None:
                colors.append([255, 255, 255])
                continue
            height, width = frame.shape[:2]
            chunks: list[bytes] = []
            for area in areas:
                ymin, ymax, xmin, xmax = _subtitle_area_pixels(width, height, area)
                crop = frame[ymin:ymax, xmin:xmax]
                if crop.size == 0:
                    continue
                scale = SUBTITLE_COLOR_SAMPLE_WIDTH / max(1, crop.shape[1])
                target_height = max(1, round(crop.shape[0] * scale))
                resized = cv2.resize(crop, (SUBTITLE_COLOR_SAMPLE_WIDTH, target_height), interpolation=cv2.INTER_AREA)
                rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
                chunks.append(rgb.tobytes())
            if not chunks:
                colors.append([255, 255, 255])
                continue
            colors.append(_dominant_subtitle_color(b"".join(chunks)))
    finally:
        cap.release()
    return colors


def sample_subtitle_crop_image(
    video_file: Path,
    start_ms: int,
    end_ms: int,
    width: int = SUBTITLE_DEBUG_IMAGE_WIDTH,
    area: SubtitleArea | None = None,
) -> bytes:
    width = max(160, min(1280, int(width)))
    midpoint = max(0.0, (start_ms + end_ms) / 2000.0)
    try:
        result = subprocess.run(
            [
                ffmpeg_binary(),
                "-v",
                "error",
                "-ss",
                f"{midpoint:.3f}",
                "-i",
                str(video_file),
                "-frames:v",
                "1",
                "-vf",
                f"{subtitle_crop_filter(area)},scale={width}:-1",
                "-f",
                "image2pipe",
                "-vcodec",
                "mjpeg",
                "-",
            ],
            capture_output=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return b""
    if result.returncode != 0:
        return b""
    return result.stdout


def sample_video_frame_image(video_file: Path, start_ms: int, end_ms: int, width: int = 960) -> bytes:
    width = max(240, min(1920, int(width)))
    midpoint = max(0.0, (start_ms + end_ms) / 2000.0)
    try:
        result = subprocess.run(
            [
                ffmpeg_binary(),
                "-v",
                "error",
                "-ss",
                f"{midpoint:.3f}",
                "-i",
                str(video_file),
                "-frames:v",
                "1",
                "-vf",
                f"scale={width}:-1",
                "-f",
                "image2pipe",
                "-vcodec",
                "mjpeg",
                "-",
            ],
            capture_output=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return b""
    if result.returncode != 0:
        return b""
    return result.stdout


def _load_vse_subtitle_metadata(srt_file: Path, expected_count: int) -> list[dict[str, Any]] | None:
    metadata_file = srt_file.with_suffix(".json")
    if not metadata_file.exists():
        return None
    try:
        data = json.loads(metadata_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, list) or len(data) != expected_count:
        return None
    return [item for item in data if isinstance(item, dict)]


def _apply_vse_subtitle_metadata(entries: list[dict[str, Any]], metadata: list[dict[str, Any]]) -> bool:
    if len(entries) != len(metadata):
        return False
    applied = False
    for entry, item in zip(entries, metadata, strict=True):
        color = item.get("color_rgb")
        if isinstance(color, list | tuple) and len(color) == 3:
            entry["color_rgb"] = [max(0, min(255, int(part))) for part in color]
            applied = True
        confidence = item.get("confidence")
        if isinstance(confidence, int | float):
            entry["confidence"] = max(0.0, min(1.0, float(confidence)))
    return applied


def _format_command(args: list[str], video_file: Path, output_dir: Path, mode: str) -> list[str]:
    return [
        arg.format(video=str(video_file), output=str(output_dir), mode=mode)
        for arg in args
    ]


def _command_candidates(video_file: Path, output_dir: Path, mode: str, install_dir: Path, subtitle_areas=None) -> list[list[str]]:
    env_command = os.getenv("VSE_COMMAND", "").strip()
    candidates: list[list[str]] = []
    if env_command:
        candidates.append(_format_command(shlex.split(env_command), video_file, output_dir, mode))

    for executable in (
        install_dir / "video-subtitle-extractor",
        install_dir / "vse",
        install_dir / "VSE",
    ):
        if executable.exists():
            candidates.append([str(executable), "--input", str(video_file), "--output", str(output_dir), "--mode", mode])

    wrapper = REPO_ROOT / "scripts" / "vse_cli.py"
    if wrapper.exists() and (install_dir / "backend" / "main.py").exists():
        command = [
            sys.executable,
            str(wrapper),
            "--repo",
            str(install_dir),
            "--input",
            str(video_file),
            "--output",
            str(output_dir),
            "--mode",
            mode,
        ]
        area = subtitle_area_pixels(video_file, subtitle_areas)
        if area is not None:
            command.extend(["--area", ",".join(str(value) for value in area)])
        candidates.append(command)

    for script in (install_dir / "backend" / "main.py", install_dir / "main.py"):
        if script.exists():
            candidates.append([sys.executable, str(script), "--input", str(video_file), "--output", str(output_dir), "--mode", mode])
            candidates.append([sys.executable, str(script), "-i", str(video_file), "-o", str(output_dir), "-m", mode])
    return candidates


def _find_srt(output_dir: Path) -> Path | None:
    files = sorted(
        output_dir.rglob("*.srt"),
        key=lambda path: (path.stat().st_size, path.stat().st_mtime),
        reverse=True,
    )
    return files[0] if files else None


def _env_timeout(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    if not value:
        return default
    try:
        parsed = int(value)
    except ValueError:
        return default
    return max(0, parsed)


def _terminate_process_tree(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except OSError:
        process.terminate()
    try:
        process.wait(timeout=5)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except OSError:
        process.kill()
    process.wait(timeout=5)


def _run_streaming_command(
    command: list[str],
    log_callback: Callable[[str], None] | None,
) -> tuple[int, str]:
    total_timeout = _env_timeout("VSE_TIMEOUT_SECONDS", 7200)
    idle_timeout = _env_timeout("VSE_IDLE_TIMEOUT_SECONDS", 600)
    started_at = time.monotonic()
    last_output_at = started_at
    output_lines: list[str] = []
    if log_callback:
        log_callback(f"Running: {shlex.join(command)}")
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        start_new_session=True,
    )
    assert process.stdout is not None
    try:
        while True:
            ready, _, _ = select.select([process.stdout], [], [], 1.0)
            if ready:
                line = process.stdout.readline()
                if line:
                    stripped = line.rstrip()
                    if stripped:
                        output_lines.append(stripped)
                        if log_callback:
                            log_callback(stripped)
                    last_output_at = time.monotonic()
                    continue
            if process.poll() is not None:
                for line in process.stdout:
                    stripped = line.rstrip()
                    if stripped:
                        output_lines.append(stripped)
                        if log_callback:
                            log_callback(stripped)
                return process.returncode or 0, "\n".join(output_lines)
            now = time.monotonic()
            if total_timeout and now - started_at > total_timeout:
                _terminate_process_tree(process)
                raise TimeoutError(f"VSE exceeded timeout of {total_timeout}s")
            if idle_timeout and now - last_output_at > idle_timeout:
                _terminate_process_tree(process)
                raise TimeoutError(f"VSE produced no output for {idle_timeout}s")
    finally:
        if process.poll() is None:
            _terminate_process_tree(process)


def _run_vse(
    video_file: Path,
    session: Path,
    mode: str,
    install_dir: Path,
    subtitle_areas=None,
    log_callback: Callable[[str], None] | None = None,
) -> Path:
    output_dir = session / "metadata" / "vse"
    output_dir.mkdir(parents=True, exist_ok=True)
    mock_srt = os.getenv("NSYC_MOCK_OCR_SRT", "").strip()
    if mock_srt:
        return Path(mock_srt)

    errors: list[str] = []
    for command in _command_candidates(video_file, output_dir, mode, install_dir, subtitle_areas):
        try:
            returncode, output = _run_streaming_command(command, log_callback)
        except OSError as exc:
            errors.append(f"{command[0]}: {exc}")
            continue
        except TimeoutError as exc:
            errors.append(f"{Path(command[0]).name}: {exc}")
            continue
        if returncode != 0:
            errors.append(f"{Path(command[0]).name}: {output[-500:]}")
            continue
        srt = _find_srt(output_dir)
        if srt:
            return srt

    hint = (
        "Video Subtitle Extractor was not found or did not produce an SRT. "
        "Set VSE_INSTALL_DIR in settings or VSE_COMMAND with {video}, {output}, {mode} placeholders."
    )
    if errors:
        hint = f"{hint} Tried: {'; '.join(errors)}"
    raise RuntimeError(hint)


def extract_subtitles(
    video_file: Path,
    session: Path,
    mode: str,
    install_dir: str,
    subtitle_areas=None,
    log_callback: Callable[[str], None] | None = None,
) -> Path:
    output_file = subtitles_path(session)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    if output_file.exists() and output_file.stat().st_size > 0:
        return output_file

    srt_file = _run_vse(video_file, session, mode, Path(install_dir).expanduser(), subtitle_areas, log_callback)
    entries = parse_srt(srt_file.read_text(encoding="utf-8", errors="ignore"))
    if not entries:
        raise RuntimeError(f"OCR produced no subtitle entries: {srt_file}")
    metadata = _load_vse_subtitle_metadata(srt_file, len(entries))
    if not metadata or not _apply_vse_subtitle_metadata(entries, metadata):
        for entry, color in zip(entries, sample_subtitle_colors(video_file, entries, subtitle_areas), strict=True):
            entry["color_rgb"] = color
    output_file.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_file
