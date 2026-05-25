#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import platform
import signal
import shutil
import subprocess
import sys
import time
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Non-interactive VSE wrapper.")
    parser.add_argument("--repo", required=True, help="video-subtitle-extractor checkout directory")
    parser.add_argument("--input", required=False, help="Input video path")
    parser.add_argument("--output", required=False, help="Directory where an SRT should be copied")
    parser.add_argument("--mode", choices=("fast", "auto", "accurate"), default="auto")
    parser.add_argument("--language", default="ch")
    parser.add_argument("--area", default="", help="Optional ymin,ymax,xmin,xmax subtitle crop in pixels")
    parser.add_argument("--check", action="store_true", help="Only verify imports")
    return parser.parse_args()


def configure_imports(repo: Path) -> None:
    repo = repo.resolve()
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
    os.chdir(repo)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "True")
    writable_cache = Path(os.environ.get("NSYC_VSE_CACHE_DIR", "") or repo / ".runtime-cache")
    writable_cache.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("PADDLE_PDX_CACHE_HOME", str(writable_cache / "paddlex"))
    os.environ.setdefault("PADDLEOCR_HOME", str(writable_cache / "paddleocr"))
    os.environ.setdefault("PADDLE_HOME", str(writable_cache / "paddle"))
    os.environ.setdefault("MPLCONFIGDIR", str(writable_cache / "matplotlib"))
    os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")


def set_config(config, qconfig, item, value) -> None:
    try:
        qconfig.set(item, value)
    except Exception:
        item.value = value


def terminate_managed_processes(pids: list[int]) -> None:
    for pid in reversed(pids):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            continue
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if not pids:
            return
        alive: list[int] = []
        for pid in pids:
            try:
                os.kill(pid, 0)
            except OSError:
                continue
            alive.append(pid)
        if not alive:
            return
        pids = alive
        time.sleep(0.2)
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def _run_vsf(extractor, config) -> None:
    base_dir = Path.cwd() / "backend"
    if platform.system() == "Windows":
        path_vsf = base_dir / "subfinder" / "windows" / "VideoSubFinderWXW.exe"
    elif platform.system() == "Darwin":
        path_vsf = base_dir / "subfinder" / "macos" / "VideoSubFinderCli"
    else:
        path_vsf = base_dir / "subfinder" / "linux" / "VideoSubFinderCli.run"
    path_vsf.chmod(0o775)

    top_end = 1 - extractor.sub_area.ymin / extractor.frame_height
    bottom_end = 1 - extractor.sub_area.ymax / extractor.frame_height
    left_end = extractor.sub_area.xmin / extractor.frame_width
    right_end = extractor.sub_area.xmax / extractor.frame_width
    cpu_count = max((os.cpu_count() or 2) - 2, 1)
    if config.videoSubFinderCpuCores.value > 0:
        cpu_count = config.videoSubFinderCpuCores.value

    command = [
        str(path_vsf),
        "-c",
        "-r",
        "-i",
        extractor.video_path,
        "-o",
        extractor.temp_output_dir,
        "-ces",
        extractor.vsf_subtitle,
        "-te",
        str(top_end),
        "-be",
        str(bottom_end),
        "-le",
        str(left_end),
        "-re",
        str(right_end),
        "-nthr",
        str(cpu_count),
        "-dsi",
        f"--open_video_{config.videoSubFinderDecoder.value.value.lower()}",
    ]
    if extractor.hardware_accelerator.has_accelerator():
        command.insert(1, "--use_cuda")

    print("[vse] running VideoSubFinder", flush=True)
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    assert process.stdout is not None
    for line in process.stdout:
        line = line.rstrip()
        if line:
            print(line, flush=True)
    returncode = process.wait()
    if returncode != 0:
        raise RuntimeError(f"VideoSubFinder exited with status {returncode}")
    if not Path(extractor.vsf_subtitle).exists():
        raise RuntimeError(f"VideoSubFinder did not produce {extractor.vsf_subtitle}")


def _sample_times(start_ms: int, end_ms: int) -> list[int]:
    duration = max(1, end_ms - start_ms)
    offsets = (0.5, 0.35, 0.65, 0.2, 0.8)
    return [start_ms + int(duration * offset) for offset in offsets]


def _is_near_white_pixel(r: int, g: int, b: int) -> bool:
    return min(r, g, b) >= 210 and max(r, g, b) - min(r, g, b) <= 36


def _dominant_box_color(crop, boxes: list) -> list[int]:
    buckets: dict[tuple[int, int, int], list[float]] = {}
    height, width = crop.shape[:2]
    for box in boxes:
        xs = [int(point[0]) for point in box]
        ys = [int(point[1]) for point in box]
        xmin = max(0, min(width - 1, min(xs)))
        xmax = max(xmin + 1, min(width, max(xs)))
        ymin = max(0, min(height - 1, min(ys)))
        ymax = max(ymin + 1, min(height, max(ys)))
        region = crop[ymin:ymax, xmin:xmax]
        if region.size == 0:
            continue
        for b, g, r in region.reshape(-1, 3):
            r = int(r)
            g = int(g)
            b = int(b)
            bright = max(r, g, b)
            if bright < 100:
                continue
            saturation = (bright - min(r, g, b)) / max(1, bright)
            if saturation < 0.22 or _is_near_white_pixel(r, g, b):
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


def _json_boxes(boxes: list) -> list[list[list[int]]]:
    return [
        [[int(point[0]), int(point[1])] for point in box]
        for box in boxes
    ]


def _default_subtitle_area(frame_width: int, frame_height: int) -> tuple[int, int, int, int]:
    configured = os.environ.get("NSYC_SUBTITLE_AREA", "").strip()
    if configured:
        try:
            ymin_ratio, ymax_ratio, xmin_ratio, xmax_ratio = (
                float(part) for part in configured.split(",", maxsplit=3)
            )
            if not (0 <= ymin_ratio < ymax_ratio <= 1 and 0 <= xmin_ratio < xmax_ratio <= 1):
                raise ValueError
        except ValueError:
            ymin_ratio, ymax_ratio, xmin_ratio, xmax_ratio = 0.72, 0.98, 0.08, 0.92
    else:
        ymin_ratio, ymax_ratio, xmin_ratio, xmax_ratio = 0.72, 0.98, 0.08, 0.92
    ymin = max(0, min(frame_height - 1, round(frame_height * ymin_ratio)))
    ymax = max(ymin + 1, min(frame_height, round(frame_height * ymax_ratio)))
    xmin = max(0, min(frame_width - 1, round(frame_width * xmin_ratio)))
    xmax = max(xmin + 1, min(frame_width, round(frame_width * xmax_ratio)))
    return ymin, ymax, xmin, xmax


def _recognize_window(cap, recognizer, sub_area, start_ms: int, end_ms: int, drop_score: float) -> dict:
    best: dict = {"text": "", "confidence": 0.0, "color_rgb": [255, 255, 255], "sample_ms": None, "boxes": []}
    best_score = -1.0
    for sample_ms in _sample_times(start_ms, end_ms):
        cap.set(0, sample_ms)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        crop = frame[sub_area.ymin : sub_area.ymax, sub_area.xmin : sub_area.xmax]
        if crop.size == 0:
            continue
        try:
            _dt_box, rec_res = recognizer.predict(crop)
        except Exception as exc:
            print(f"[vse] OCR sample failed at {sample_ms}ms: {exc}", flush=True)
            continue
        accepted = [
            (index, text.strip(), float(score))
            for index, (text, score) in enumerate(rec_res)
            if text.strip() and float(score) >= drop_score
        ]
        if not accepted:
            continue
        text = "".join(text for _index, text, _score in accepted)
        score = sum(score for _index, _text, score in accepted) / max(1, len(accepted))
        boxes = [_dt_box[index] for index, _text, _score in accepted if index < len(_dt_box)]
        result = {
            "text": text,
            "confidence": score,
            "color_rgb": _dominant_box_color(crop, boxes),
            "sample_ms": sample_ms,
            "boxes": _json_boxes(boxes),
        }
        if score >= 0.9:
            return result
        if len(text) > len(best["text"]) or (len(text) == len(best["text"]) and score > best_score):
            best = result
            best_score = score
    return best


def _ocr_vsf_timeline(video: Path, extractor, config) -> Path:
    import cv2
    import pysrt
    from backend.tools.ocr import OcrRecogniser

    subs = pysrt.open(extractor.vsf_subtitle, encoding="utf-8")
    if not subs:
        raise RuntimeError(f"VideoSubFinder produced no subtitle windows: {extractor.vsf_subtitle}")

    recognizer = OcrRecogniser()
    recognizer.hardware_accelerator = extractor.hardware_accelerator
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video for OCR: {video}")

    drop_score = config.dropScore.value / 100.0
    final_subs = pysrt.SubRipFile()
    metadata_entries: list[dict] = []
    started_at = time.monotonic()
    try:
        for index, sub in enumerate(subs, start=1):
            result = _recognize_window(
                cap,
                recognizer,
                extractor.sub_area,
                sub.start.ordinal,
                sub.end.ordinal,
                drop_score,
            )
            text = result["text"]
            if text:
                sub.index = len(final_subs) + 1
                sub.text = text
                final_subs.append(sub)
                metadata_entries.append(
                    {
                        "id": f"{sub.index:04d}",
                        "start_ms": sub.start.ordinal,
                        "end_ms": sub.end.ordinal,
                        "text": text,
                        "color_rgb": result["color_rgb"],
                        "speaker_id": None,
                        "confidence": result["confidence"],
                        "ocr_sample_ms": result["sample_ms"],
                        "ocr_boxes": result["boxes"],
                    }
                )
            if index == 1 or index == len(subs) or time.monotonic() - started_at >= 2:
                print(f"[vse] OCR windows {index}/{len(subs)} kept={len(final_subs)}", flush=True)
                started_at = time.monotonic()
    finally:
        cap.release()

    if not final_subs:
        raise RuntimeError("OCR produced no non-empty subtitle text from VideoSubFinder windows.")
    output_path = Path(extractor.subtitle_output_path)
    final_subs.save(str(output_path), encoding="utf-8")
    output_path.with_suffix(".json").write_text(
        json.dumps(metadata_entries, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[vse] subtitle output {output_path}", flush=True)
    return output_path


def main() -> int:
    args = parse_args()
    repo = Path(args.repo).expanduser()
    if not (repo / "backend" / "main.py").exists():
        raise SystemExit(f"VSE backend/main.py not found under {repo}")

    # Upstream's CLI sets spawn. Forking after Paddle/OpenCV imports can leave
    # the OCR worker stuck in inherited native-library thread state.
    multiprocessing.set_start_method("spawn", force=True)
    configure_imports(repo)

    from backend.config import config, qconfig
    from backend.main import SubtitleExtractor
    from backend.bean.subtitle_area import SubtitleArea

    set_config(config, qconfig, config.language, args.language)
    set_config(config, qconfig, config.mode, args.mode)
    set_config(config, qconfig, config.generateTxt, False)
    set_config(config, qconfig, config.wordSegmentation, False)

    if args.check:
        print("vse wrapper import ok")
        return 0

    if not args.input or not args.output:
        raise SystemExit("--input and --output are required unless --check is used")

    video = Path(args.input).expanduser().resolve()
    output_dir = Path(args.output).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    extractor = SubtitleExtractor(str(video))
    managed_pids: list[int] = []

    def remember_process(pid: int) -> None:
        managed_pids.append(int(pid))
        print(f"[vse] child pid {pid}", flush=True)

    last_progress_at = 0.0

    def report_progress(progress_ocr, progress_frame_extract, _progress_total, is_finished, progress_post=0):
        nonlocal last_progress_at
        now = time.monotonic()
        if is_finished or now - last_progress_at >= 2:
            print(
                "[vse] progress "
                f"frame={float(progress_frame_extract):.1f}% "
                f"ocr={float(progress_ocr):.1f}% "
                f"post={float(progress_post):.1f}%",
                flush=True,
            )
            last_progress_at = now

    extractor.append_output = lambda *message: print(*message, flush=True)
    extractor.manage_process = remember_process
    extractor.add_progress_listener(report_progress)
    if args.area:
        ymin, ymax, xmin, xmax = (int(part) for part in args.area.split(",", maxsplit=3))
    else:
        ymin, ymax, xmin, xmax = _default_subtitle_area(extractor.frame_width, extractor.frame_height)
    extractor.sub_area = SubtitleArea(ymin, ymax, xmin, xmax)
    try:
        if Path(extractor.temp_output_dir).exists():
            shutil.rmtree(extractor.temp_output_dir, True)
        Path(extractor.frame_output_dir).mkdir(parents=True, exist_ok=True)
        Path(extractor.subtitle_output_dir).mkdir(parents=True, exist_ok=True)
        extractor.capture_frame_with_subtitle_area()
        _run_vsf(extractor, config)
        produced = _ocr_vsf_timeline(video, extractor, config)
    except BaseException:
        terminate_managed_processes(managed_pids)
        raise

    if not produced.exists() or produced.stat().st_size == 0:
        raise SystemExit(f"VSE did not produce an SRT at {produced}")
    target = output_dir / produced.name
    shutil.copy2(produced, target)
    metadata_file = produced.with_suffix(".json")
    if metadata_file.exists():
        shutil.copy2(metadata_file, output_dir / metadata_file.name)
    print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
