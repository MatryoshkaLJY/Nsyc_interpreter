from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import (
    DB_PATH,
    DEFAULT_REVIEW_MODE,
    REVIEW_MODES,
    ensure_runtime_dirs,
    ffmpeg_defaults,
    normalize_ocr_mode,
    normalize_subtitle_areas,
    subtitle_areas_json,
    vse_defaults,
    ytdlp_defaults,
)
from .stages import STAGES, STAGE_NAMES


ACTIVE_STATUSES = ("queued", "running")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    ensure_runtime_dirs()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_task_columns(conn: sqlite3.Connection) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
    if "title" not in existing:
        conn.execute("ALTER TABLE tasks ADD COLUMN title TEXT")
    if "review_mode" not in existing:
        conn.execute(
            "ALTER TABLE tasks ADD COLUMN review_mode TEXT NOT NULL DEFAULT 'auto'"
        )
    if "review_completed" not in existing:
        conn.execute(
            "ALTER TABLE tasks ADD COLUMN review_completed INTEGER NOT NULL DEFAULT 0"
        )
    if "roi_completed" not in existing:
        conn.execute(
            "ALTER TABLE tasks ADD COLUMN roi_completed INTEGER NOT NULL DEFAULT 0"
        )
    if "subtitle_areas" not in existing:
        conn.execute("ALTER TABLE tasks ADD COLUMN subtitle_areas TEXT")


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tasks (
              id TEXT PRIMARY KEY,
              url TEXT NOT NULL,
              title TEXT,
              review_mode TEXT NOT NULL DEFAULT 'auto',
              review_completed INTEGER NOT NULL DEFAULT 0,
              roi_completed INTEGER NOT NULL DEFAULT 0,
              subtitle_areas TEXT,
              status TEXT NOT NULL,
              current_stage TEXT,
              session_path TEXT,
              final_video_path TEXT,
              error_message TEXT,
              created_at TEXT NOT NULL,
              started_at TEXT,
              completed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS task_stages (
              task_id TEXT NOT NULL,
              name TEXT NOT NULL,
              label TEXT NOT NULL,
              status TEXT NOT NULL,
              started_at TEXT,
              completed_at TEXT,
              last_message TEXT,
              error_message TEXT,
              PRIMARY KEY (task_id, name),
              FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS settings (
              key TEXT PRIMARY KEY,
              value TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            """
        )
        _ensure_task_columns(conn)
        for namespace, defaults in (
            ("ytdlp", ytdlp_defaults()),
            ("ffmpeg", ffmpeg_defaults()),
            ("vse", vse_defaults()),
        ):
            for key, value in defaults.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (f"{namespace}.{key}", value, now_iso()),
                )


def backfill_titles_from_metadata() -> None:
    import json

    with connect() as conn:
        rows = conn.execute(
            "SELECT id, session_path FROM tasks WHERE (title IS NULL OR title = '') AND session_path IS NOT NULL"
        ).fetchall()
    for row in rows:
        info_path = Path(row["session_path"]) / "metadata" / "ytdlp_info.json"
        if not info_path.exists():
            continue
        title = (json.loads(info_path.read_text(encoding="utf-8")).get("title") or "").strip()
        if not title:
            continue
        with connect() as conn:
            conn.execute("UPDATE tasks SET title = ? WHERE id = ?", (title, row["id"]))


def fail_stale_active_tasks() -> None:
    message = "Backend restarted before the task completed."
    completed_at = now_iso()
    with connect() as conn:
        active_tasks = conn.execute(
            f"SELECT id, current_stage FROM tasks WHERE status IN ({','.join('?' for _ in ACTIVE_STATUSES)})",
            ACTIVE_STATUSES,
        ).fetchall()
        for task in active_tasks:
            conn.execute(
                """
                UPDATE tasks
                SET status = 'failed', error_message = ?, completed_at = ?
                WHERE id = ?
                """,
                (message, completed_at, task["id"]),
            )
            if task["current_stage"]:
                conn.execute(
                    """
                    UPDATE task_stages
                    SET status = 'failed', error_message = ?, completed_at = ?
                    WHERE task_id = ? AND name = ? AND status IN ('pending', 'running')
                    """,
                    (message, completed_at, task["id"], task["current_stage"]),
                )


def normalize_review_mode(value: str) -> str:
    mode = (value or "").strip().lower() or DEFAULT_REVIEW_MODE
    if mode not in REVIEW_MODES:
        raise ValueError(f"Unsupported review mode: {value}")
    return mode


def create_task(
    url: str,
    task_id: str | None = None,
    review_mode: str = DEFAULT_REVIEW_MODE,
) -> str:
    new_id = task_id or str(uuid.uuid4())
    mode = normalize_review_mode(review_mode)
    created_at = now_iso()
    subtitle_areas = subtitle_areas_json(get_vse_settings()["subtitle_areas"])
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO tasks (
              id, url, review_mode, review_completed, roi_completed,
              subtitle_areas, status, current_stage, created_at
            )
            VALUES (?, ?, ?, 0, 0, ?, 'queued', ?, ?)
            """,
            (new_id, url, mode, subtitle_areas, STAGES[0].name, created_at),
        )
        conn.executemany(
            """
            INSERT INTO task_stages (task_id, name, label, status)
            VALUES (?, ?, ?, 'pending')
            """,
            [(new_id, stage.name, stage.label) for stage in STAGES],
        )
    return new_id


def find_task_by_video_id(video_id: str, review_mode: str | None = None) -> str | None:
    with connect() as conn:
        if review_mode is not None:
            row = conn.execute(
                "SELECT id FROM tasks WHERE url LIKE ? AND review_mode = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (f"%{video_id}%", normalize_review_mode(review_mode)),
            ).fetchone()
            return row["id"] if row else None
        row = conn.execute(
            "SELECT id FROM tasks WHERE id = ? OR url LIKE ? "
            "ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (video_id, f"%{video_id}%"),
        ).fetchone()
    return row["id"] if row else None


def latest_task_id() -> str | None:
    with connect() as conn:
        row = conn.execute("SELECT id FROM tasks ORDER BY created_at DESC, rowid DESC LIMIT 1").fetchone()
    return row["id"] if row else None


def list_tasks(limit: int = 100) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, url, title, review_mode, review_completed, roi_completed, subtitle_areas, status, current_stage, "
            "final_video_path, error_message, created_at, started_at, completed_at FROM tasks "
            "ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
    tasks: list[dict[str, Any]] = []
    for row in rows:
        task = dict(row)
        task["review_completed"] = bool(task.get("review_completed"))
        task["roi_completed"] = bool(task.get("roi_completed"))
        task["subtitle_areas"] = normalize_subtitle_areas(task.get("subtitle_areas"))
        tasks.append(task)
    return tasks


def _sort_stages(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    order = {name: index for index, name in enumerate(STAGE_NAMES)}
    return sorted((dict(row) for row in rows), key=lambda row: order.get(row["name"], 999))


def get_task(task_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not task:
            return None
        stages = conn.execute(
            "SELECT * FROM task_stages WHERE task_id = ?",
            (task_id,),
        ).fetchall()
    result = dict(task)
    result["review_completed"] = bool(result.get("review_completed"))
    result["roi_completed"] = bool(result.get("roi_completed"))
    result["subtitle_areas"] = normalize_subtitle_areas(result.get("subtitle_areas"))
    result["stages"] = _sort_stages(stages)
    return result


def get_current_task() -> dict[str, Any] | None:
    task_id = latest_task_id()
    return get_task(task_id) if task_id else None


def delete_task(task_id: str) -> bool:
    with connect() as conn:
        cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        conn.execute("DELETE FROM task_stages WHERE task_id = ?", (task_id,))
        return cursor.rowcount > 0


def reset_failed_for_resume(task_id: str) -> None:
    with connect() as conn:
        conn.execute(
            """
            UPDATE task_stages
            SET status = 'pending', started_at = NULL, completed_at = NULL,
                last_message = NULL, error_message = NULL
            WHERE task_id = ? AND status IN ('failed', 'running')
            """,
            (task_id,),
        )
        conn.execute(
            """
            UPDATE tasks
            SET status = 'queued', error_message = NULL, completed_at = NULL,
                started_at = NULL
            WHERE id = ?
            """,
            (task_id,),
        )


def mark_review_completed(task_id: str) -> None:
    with connect() as conn:
        conn.execute(
            """
            UPDATE tasks
            SET status = 'queued', review_completed = 1, error_message = NULL, completed_at = NULL
            WHERE id = ?
            """,
            (task_id,),
        )


def mark_roi_completed(task_id: str, subtitle_areas) -> None:
    with connect() as conn:
        conn.execute(
            """
            UPDATE tasks
            SET status = 'queued', roi_completed = 1, subtitle_areas = ?,
                error_message = NULL, completed_at = NULL
            WHERE id = ?
            """,
            (subtitle_areas_json(subtitle_areas), task_id),
        )


def update_task(task_id: str, **fields: Any) -> None:
    if not fields:
        return
    cleaned = {
        key: (1 if value is True else 0 if value is False else value)
        for key, value in fields.items()
    }
    assignments = ", ".join(f"{key} = ?" for key in cleaned)
    values = list(cleaned.values()) + [task_id]
    with connect() as conn:
        conn.execute(f"UPDATE tasks SET {assignments} WHERE id = ?", values)


def update_stage(task_id: str, name: str, **fields: Any) -> None:
    if not fields:
        return
    assignments = ", ".join(f"{key} = ?" for key in fields)
    values = list(fields.values()) + [task_id, name]
    with connect() as conn:
        conn.execute(f"UPDATE task_stages SET {assignments} WHERE task_id = ? AND name = ?", values)


def set_setting(key: str, value: str) -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, now_iso()),
        )


def get_setting(key: str, default: str = "") -> str:
    with connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def get_ytdlp_settings() -> dict[str, str]:
    defaults = ytdlp_defaults()
    return {
        "proxy_port": get_setting("ytdlp.proxy_port", defaults["proxy_port"]),
    }


def save_ytdlp_settings(proxy_port: str) -> None:
    set_setting("ytdlp.proxy_port", proxy_port.strip())


def get_ffmpeg_settings() -> dict[str, str]:
    defaults = ffmpeg_defaults()
    return {
        "video_encoder": get_setting("ffmpeg.video_encoder", defaults["video_encoder"]),
    }


def save_ffmpeg_settings(video_encoder: str) -> None:
    set_setting("ffmpeg.video_encoder", video_encoder.strip())


def get_vse_settings() -> dict[str, Any]:
    defaults = vse_defaults()
    return {
        "install_dir": get_setting("vse.install_dir", defaults["install_dir"]),
        "ocr_mode": normalize_ocr_mode(get_setting("vse.ocr_mode", defaults["ocr_mode"])),
        "subtitle_areas": normalize_subtitle_areas(get_setting("vse.subtitle_areas", defaults["subtitle_areas"])),
    }


def save_vse_settings(install_dir: str, ocr_mode: str, subtitle_areas=None) -> None:
    set_setting("vse.install_dir", install_dir.strip())
    set_setting("vse.ocr_mode", normalize_ocr_mode(ocr_mode))
    if subtitle_areas is not None:
        set_setting("vse.subtitle_areas", subtitle_areas_json(subtitle_areas))


def save_vse_subtitle_areas(subtitle_areas) -> None:
    set_setting("vse.subtitle_areas", subtitle_areas_json(subtitle_areas))


def log_path(task_id: str) -> Path:
    from .config import LOG_DIR

    return LOG_DIR / f"{task_id}.log"
