from __future__ import annotations

import json
import os
import shutil
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from . import database, worker
from .adapters.ffmpeg import DEFAULT_VIDEO_ENCODER, supported_video_encoders
from .config import (
    DEFAULT_OCR_MODE,
    DEFAULT_REVIEW_MODE,
    OCR_MODES,
    REVIEW_MODES,
    WORKFOLDER,
    ensure_runtime_dirs,
    normalize_ocr_mode,
    normalize_subtitle_areas,
)
from .health import runtime_blockers, tool_health
from .pipeline import run_task
from .youtube import extract_video_id


class TaskCreate(BaseModel):
    url: str
    review_mode: str = DEFAULT_REVIEW_MODE


class SubtitlePatchItem(BaseModel):
    id: str
    start_ms: int
    end_ms: int
    text: str
    speaker_id: str | None = None


class SubtitlePatch(BaseModel):
    subtitles: list[SubtitlePatchItem]


class YtdlpSettingsUpdate(BaseModel):
    proxy_port: str = ""


class FFmpegSettingsUpdate(BaseModel):
    video_encoder: str = DEFAULT_VIDEO_ENCODER


class VSESettingsUpdate(BaseModel):
    install_dir: str = ""
    ocr_mode: str = DEFAULT_OCR_MODE
    subtitle_areas: list[list[float]] | None = None


class VSESubtitleAreasUpdate(BaseModel):
    subtitle_areas: list[list[float]]


class TaskRoiUpdate(BaseModel):
    subtitle_areas: list[list[float]]


def normalize_proxy_port(value: str) -> str:
    proxy_port = value.strip()
    if not proxy_port:
        return ""
    if not proxy_port.isdigit():
        raise HTTPException(status_code=422, detail="Proxy port must be numeric.")
    port = int(proxy_port)
    if port < 1 or port > 65535:
        raise HTTPException(status_code=422, detail="Proxy port must be between 1 and 65535.")
    return str(port)


def normalize_review_mode(value: str) -> str:
    mode = (value or "").strip().lower() or DEFAULT_REVIEW_MODE
    if mode not in REVIEW_MODES:
        raise HTTPException(status_code=422, detail="Unsupported review mode.")
    return mode


def normalize_video_encoder(value: str) -> str:
    video_encoder = value.strip() or DEFAULT_VIDEO_ENCODER
    allowed = {encoder["value"] for encoder in supported_video_encoders()}
    if video_encoder not in allowed:
        raise HTTPException(status_code=422, detail="Unsupported video encoder.")
    return video_encoder


def task_id_for_video(video_id: str, review_mode: str) -> str:
    if review_mode == DEFAULT_REVIEW_MODE:
        return video_id
    return f"{video_id}__{review_mode}"


def ensure_runtime_ready() -> None:
    if os.getenv("NSYC_SKIP_TOOL_CHECK", "").strip() == "1":
        return
    blockers = runtime_blockers()
    if blockers:
        raise HTTPException(status_code=409, detail="Runtime blockers: " + "; ".join(blockers))


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_runtime_dirs()
    database.init_db()
    database.backfill_titles_from_metadata()
    database.fail_stale_active_tasks()
    worker.start(run_task)
    yield


app = FastAPI(title="NSYC Interpreter API", lifespan=lifespan)


DEFAULT_CORS_ORIGIN_REGEX = (
    r"^https?://("
    r"localhost|"
    r"127(?:\.\d{1,3}){3}|"
    r"0\.0\.0\.0|"
    r"10(?:\.\d{1,3}){3}|"
    r"192\.168(?:\.\d{1,3}){2}|"
    r"172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}|"
    r"100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])(?:\.\d{1,3}){2}|"
    r"\[::1\]"
    r"):3000$"
)


def cors_origins() -> list[str]:
    defaults = ["http://localhost:3000", "http://127.0.0.1:3000"]
    configured = os.getenv("CORS_ALLOW_ORIGINS", "")
    extra = [origin.strip() for origin in configured.split(",") if origin.strip()]
    return [*defaults, *extra]


def cors_origin_regex() -> str:
    configured = os.getenv("CORS_ALLOW_ORIGIN_REGEX", "").strip()
    return configured or DEFAULT_CORS_ORIGIN_REGEX


app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_origin_regex=cors_origin_regex(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/health/tools")
def health_tools() -> dict:
    return {"tools": tool_health()}


@app.post("/api/tasks", status_code=201)
def create_task(payload: TaskCreate) -> dict:
    try:
        video_id = extract_video_id(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    review_mode = normalize_review_mode(payload.review_mode)
    existing_id = database.find_task_by_video_id(video_id, review_mode)
    if existing_id:
        return database.get_task(existing_id)

    ensure_runtime_ready()
    task_id = database.create_task(
        payload.url.strip(),
        task_id=task_id_for_video(video_id, review_mode),
        review_mode=review_mode,
    )
    worker.enqueue(task_id)
    return database.get_task(task_id)


@app.get("/api/tasks/current")
def current_task() -> dict | None:
    return database.get_current_task()


@app.get("/api/tasks")
def list_tasks(limit: int = 100) -> dict:
    return {"tasks": database.list_tasks(limit=limit)}


@app.get("/api/tasks/{task_id}")
def task_detail(task_id: str) -> dict:
    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    return task


def _is_inside_workfolder(path: Path) -> bool:
    workfolder = WORKFOLDER.resolve()
    try:
        path.resolve().relative_to(workfolder)
    except ValueError:
        return False
    return True


def _purge_task(task: dict) -> None:
    session_path = task.get("session_path")
    if session_path:
        session_dir = Path(session_path)
        if session_dir.exists() and _is_inside_workfolder(session_dir):
            shutil.rmtree(session_dir)
    log_file = database.log_path(task["id"])
    if log_file.exists():
        log_file.unlink()
    database.delete_task(task["id"])


@app.delete("/api/tasks/{task_id}", status_code=204)
def delete_task(task_id: str) -> Response:
    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    if task["status"] == "running":
        raise HTTPException(status_code=409, detail="Cannot delete a running task.")
    _purge_task(task)
    return Response(status_code=204)


@app.post("/api/tasks/{task_id}/rerun")
def rerun_task(task_id: str) -> dict:
    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    if task["status"] == "running":
        raise HTTPException(status_code=409, detail="Cannot rerun a running task.")

    ensure_runtime_ready()
    url = task["url"]
    review_mode = task.get("review_mode") or DEFAULT_REVIEW_MODE
    _purge_task(task)
    new_id = database.create_task(url, task_id=task_id, review_mode=review_mode)
    worker.enqueue(new_id)
    return database.get_task(new_id)


@app.post("/api/tasks/{task_id}/resume")
def resume_task(task_id: str) -> dict:
    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    if task["status"] != "failed":
        raise HTTPException(status_code=409, detail="Only failed tasks can be resumed.")
    ensure_runtime_ready()
    database.reset_failed_for_resume(task_id)
    worker.enqueue(task_id)
    return database.get_task(task_id)


@app.get("/api/tasks/{task_id}/log", response_class=PlainTextResponse)
def task_log(task_id: str) -> str:
    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    path = database.log_path(task_id)
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _subtitles_path(task: dict) -> Path:
    session_path = task.get("session_path")
    if not session_path:
        raise HTTPException(status_code=404, detail="Subtitles are not available yet.")
    path = Path(session_path) / "metadata" / "subtitles.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Subtitles are not available yet.")
    return path


def _video_source_path(task: dict) -> Path:
    session_path = task.get("session_path")
    if not session_path:
        raise HTTPException(status_code=404, detail="Source video is not available yet.")
    path = Path(session_path) / "media" / "video_source.mp4"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Source video is not available yet.")
    return path


def _task_subtitle_areas(task: dict) -> list[list[float]]:
    return normalize_subtitle_areas(task.get("subtitle_areas") or database.get_vse_settings()["subtitle_areas"])


@app.get("/api/tasks/{task_id}/roi")
def task_roi(task_id: str) -> dict:
    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    video_file = _video_source_path(task)
    return {
        "task_id": task_id,
        "video_file": str(video_file),
        "subtitle_areas": _task_subtitle_areas(task),
        "roi_completed": bool(task.get("roi_completed")),
    }


@app.get("/api/tasks/{task_id}/roi/frame")
def task_roi_frame(task_id: str, width: int = 960, time_ms: int = 3000) -> Response:
    from .adapters.subtitle_ocr import sample_video_frame_image

    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    video_file = _video_source_path(task)
    time_ms = max(0, int(time_ms))
    image = sample_video_frame_image(video_file, time_ms, time_ms, width)
    if not image:
        raise HTTPException(status_code=500, detail="Failed to render video frame.")
    return Response(content=image, media_type="image/jpeg")


@app.post("/api/tasks/{task_id}/roi")
def save_task_roi(task_id: str, payload: TaskRoiUpdate) -> dict:
    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    if task["status"] == "running":
        raise HTTPException(status_code=409, detail="Cannot edit ROI while the task is running.")
    if not task.get("session_path"):
        raise HTTPException(status_code=404, detail="Source video is not available yet.")
    ensure_runtime_ready()
    database.mark_roi_completed(task_id, normalize_subtitle_areas(payload.subtitle_areas))
    worker.enqueue(task_id)
    return database.get_task(task_id)


@app.get("/api/tasks/{task_id}/subtitles")
def get_subtitles(task_id: str) -> dict:
    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    path = _subtitles_path(task)
    return {"subtitles": json.loads(path.read_text(encoding="utf-8"))}


@app.patch("/api/tasks/{task_id}/subtitles")
def patch_subtitles(task_id: str, payload: SubtitlePatch) -> dict:
    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    if task["status"] == "running":
        raise HTTPException(status_code=409, detail="Cannot edit subtitles while the task is running.")
    path = _subtitles_path(task)
    current = {item["id"]: item for item in json.loads(path.read_text(encoding="utf-8"))}
    for update in payload.subtitles:
        if update.end_ms <= update.start_ms:
            raise HTTPException(status_code=422, detail=f"Invalid time range for subtitle {update.id}.")
        if update.id not in current:
            raise HTTPException(status_code=422, detail=f"Unknown subtitle id: {update.id}.")
        item = current[update.id]
        item["start_ms"] = update.start_ms
        item["end_ms"] = update.end_ms
        item["text"] = update.text.strip()
        item["speaker_id"] = (update.speaker_id or "").strip() or None
    subtitles = list(current.values())
    path.write_text(json.dumps(subtitles, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"subtitles": subtitles}


@app.get("/api/tasks/{task_id}/debug/subtitles")
def subtitle_debug(task_id: str) -> dict:
    from .adapters.speaker_cluster import assign_speakers
    from .adapters.subtitle_ocr import SUBTITLE_COLOR_SAMPLE_WIDTH, combined_subtitle_area, subtitle_crop_filter

    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    subtitles_file = _subtitles_path(task)
    video_file = _video_source_path(task)
    subtitle_areas = _task_subtitle_areas(task)
    entries = json.loads(subtitles_file.read_text(encoding="utf-8"))
    preview_entries = [dict(entry) for entry in entries]
    assign_speakers(preview_entries, preserve_existing=False)
    preview_by_id = {
        str(entry.get("id")): entry.get("speaker_id") or "speaker_1"
        for entry in preview_entries
    }
    lines = [
        {
            **entry,
            "clustered_speaker_id": preview_by_id.get(str(entry.get("id")), "speaker_1"),
        }
        for entry in entries
    ]
    speakers = sorted(
        {line["clustered_speaker_id"] for line in lines},
        key=lambda value: (len(value), value),
    )
    return {
        "task_id": task_id,
        "video_file": str(video_file),
        "subtitles_file": str(subtitles_file),
        "crop_filter": subtitle_crop_filter(combined_subtitle_area(subtitle_areas)),
        "crop_filters": [subtitle_crop_filter(tuple(area)) for area in subtitle_areas],
        "subtitle_area": combined_subtitle_area(subtitle_areas),
        "subtitle_areas": subtitle_areas,
        "color_sample_width": SUBTITLE_COLOR_SAMPLE_WIDTH,
        "speakers": speakers,
        "lines": lines,
    }


@app.get("/api/tasks/{task_id}/debug/subtitles/{subtitle_id}/crop")
def subtitle_debug_crop(task_id: str, subtitle_id: str, width: int = 640, area_index: int | None = None) -> Response:
    from .adapters.subtitle_ocr import combined_subtitle_area, sample_subtitle_crop_image

    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    subtitles_file = _subtitles_path(task)
    video_file = _video_source_path(task)
    entries = json.loads(subtitles_file.read_text(encoding="utf-8"))
    entry = next((item for item in entries if str(item.get("id")) == subtitle_id), None)
    if not entry:
        raise HTTPException(status_code=404, detail="Subtitle not found.")
    subtitle_areas = _task_subtitle_areas(task)
    if area_index is not None and 0 <= area_index < len(subtitle_areas):
        area = tuple(subtitle_areas[area_index])
    else:
        area = combined_subtitle_area(subtitle_areas)
    image = sample_subtitle_crop_image(video_file, int(entry["start_ms"]), int(entry["end_ms"]), width, area)
    if not image:
        raise HTTPException(status_code=500, detail="Failed to render subtitle crop.")
    return Response(content=image, media_type="image/jpeg")


@app.get("/api/tasks/{task_id}/debug/frame")
def subtitle_debug_frame(task_id: str, subtitle_id: str | None = None, width: int = 960) -> Response:
    from .adapters.subtitle_ocr import sample_video_frame_image

    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    subtitles_file = _subtitles_path(task)
    video_file = _video_source_path(task)
    entries = json.loads(subtitles_file.read_text(encoding="utf-8"))
    if not entries:
        raise HTTPException(status_code=404, detail="Subtitles are not available yet.")
    entry = next((item for item in entries if str(item.get("id")) == subtitle_id), entries[0])
    image = sample_video_frame_image(video_file, int(entry["start_ms"]), int(entry["end_ms"]), width)
    if not image:
        raise HTTPException(status_code=500, detail="Failed to render video frame.")
    return Response(content=image, media_type="image/jpeg")


@app.post("/api/tasks/{task_id}/continue")
def continue_task(task_id: str) -> dict:
    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    if task["status"] != "waiting_review":
        raise HTTPException(status_code=409, detail="Only tasks waiting for subtitle review can continue.")
    ensure_runtime_ready()
    database.mark_review_completed(task_id)
    worker.enqueue(task_id)
    return database.get_task(task_id)


@app.get("/api/tasks/{task_id}/artifact/final-video")
def final_video(task_id: str, download: bool = False) -> FileResponse:
    task = database.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    final_path = task.get("final_video_path")
    if not final_path or not Path(final_path).exists():
        raise HTTPException(status_code=404, detail="Final video is not available.")
    name = Path(final_path).name
    if download:
        return FileResponse(final_path, media_type="video/mp4", filename=name)
    headers = {"Content-Disposition": f'inline; filename="{name}"'}
    return FileResponse(final_path, media_type="video/mp4", headers=headers)


@app.get("/api/settings/ytdlp")
def get_ytdlp_settings() -> dict:
    return database.get_ytdlp_settings()


@app.post("/api/settings/ytdlp")
def save_ytdlp_settings(payload: YtdlpSettingsUpdate) -> dict:
    database.save_ytdlp_settings(normalize_proxy_port(payload.proxy_port))
    return get_ytdlp_settings()


@app.get("/api/settings/ffmpeg")
def get_ffmpeg_settings() -> dict:
    settings = database.get_ffmpeg_settings()
    encoders = supported_video_encoders()
    allowed = {encoder["value"] for encoder in encoders}
    video_encoder = settings["video_encoder"] if settings["video_encoder"] in allowed else DEFAULT_VIDEO_ENCODER
    return {"video_encoder": video_encoder, "video_encoders": encoders}


@app.post("/api/settings/ffmpeg")
def save_ffmpeg_settings(payload: FFmpegSettingsUpdate) -> dict:
    database.save_ffmpeg_settings(normalize_video_encoder(payload.video_encoder))
    return get_ffmpeg_settings()


@app.get("/api/settings/vse")
def get_vse_settings() -> dict:
    settings = database.get_vse_settings()
    return {**settings, "ocr_modes": list(OCR_MODES)}


@app.post("/api/settings/vse")
def save_vse_settings(payload: VSESettingsUpdate) -> dict:
    subtitle_areas = None
    if payload.subtitle_areas is not None:
        subtitle_areas = normalize_subtitle_areas(payload.subtitle_areas)
    database.save_vse_settings(payload.install_dir, normalize_ocr_mode(payload.ocr_mode), subtitle_areas)
    return get_vse_settings()


@app.post("/api/settings/vse/subtitle-areas")
def save_vse_subtitle_areas(payload: VSESubtitleAreasUpdate) -> dict:
    database.save_vse_subtitle_areas(normalize_subtitle_areas(payload.subtitle_areas))
    return get_vse_settings()
