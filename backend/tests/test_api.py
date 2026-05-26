from __future__ import annotations

import json
import re

import pytest
from fastapi import HTTPException

from backend.app import config, database, main, worker


def configure_tmp_runtime(monkeypatch, tmp_path):
    workfolder = tmp_path / "workfolder"
    workfolder.mkdir()
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.sqlite")
    monkeypatch.setattr(main, "WORKFOLDER", workfolder)
    monkeypatch.setattr(config, "WORKFOLDER", workfolder)
    monkeypatch.setattr(config, "LOG_DIR", log_dir)
    monkeypatch.setattr(worker, "start", lambda runner: None)
    monkeypatch.setattr(worker, "enqueue", lambda task_id: None)
    monkeypatch.setattr(main.worker, "enqueue", lambda task_id: None)
    monkeypatch.setattr(main, "ensure_runtime_ready", lambda: None)
    database.init_db()


def test_create_task_uses_bilibili_id_and_review_mode(monkeypatch, tmp_path):
    configure_tmp_runtime(monkeypatch, tmp_path)
    enqueued: list[str] = []
    monkeypatch.setattr(main.worker, "enqueue", lambda task_id: enqueued.append(task_id))

    body = main.create_task(
        main.TaskCreate(url="https://www.bilibili.com/video/BV1xx411c7mD", review_mode="manual")
    )

    assert body["id"] == "BV1xx411c7mD__manual"
    assert body["review_mode"] == "manual"
    assert body["status"] == "queued"
    assert [stage["name"] for stage in body["stages"]] == [
        "download",
        "demucs",
        "subtitle_ocr",
        "speaker_cluster",
        "reference_audio",
        "tts",
        "align",
        "mix",
        "remux",
    ]
    assert enqueued == ["BV1xx411c7mD__manual"]


def test_create_task_rejects_non_bilibili(monkeypatch, tmp_path):
    configure_tmp_runtime(monkeypatch, tmp_path)

    with pytest.raises(HTTPException) as exc:
        main.create_task(main.TaskCreate(url="https://youtube.com/watch?v=abcdefghijk"))
    assert exc.value.status_code == 422


def test_runtime_blockers_stop_task_creation(monkeypatch, tmp_path):
    configure_tmp_runtime(monkeypatch, tmp_path)
    monkeypatch.setattr(main, "ensure_runtime_ready", lambda: (_ for _ in ()).throw(HTTPException(status_code=409, detail="blocked")))

    with pytest.raises(HTTPException) as exc:
        main.create_task(main.TaskCreate(url="https://www.bilibili.com/video/BV1xx411c7mD"))
    assert exc.value.status_code == 409
    assert database.list_tasks() == []


def test_subtitle_patch_and_continue(monkeypatch, tmp_path):
    configure_tmp_runtime(monkeypatch, tmp_path)
    enqueued: list[str] = []
    monkeypatch.setattr(main.worker, "enqueue", lambda task_id: enqueued.append(task_id))
    task_id = database.create_task("https://www.bilibili.com/video/BV1xx411c7mD", task_id="BV1xx411c7mD", review_mode="manual")
    session = config.WORKFOLDER / "uploader" / "title__BV1xx411c7mD"
    (session / "metadata").mkdir(parents=True)
    subtitles_file = session / "metadata" / "subtitles.json"
    subtitles_file.write_text(
        json.dumps(
            [
                {
                    "id": "0001",
                    "start_ms": 1000,
                    "end_ms": 2000,
                    "text": "原文",
                    "color_rgb": [250, 20, 20],
                    "speaker_id": None,
                    "confidence": 1.0,
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    database.update_task(task_id, session_path=str(session), status="waiting_review", current_stage="subtitle_ocr")

    patched = main.patch_subtitles(
        task_id,
        main.SubtitlePatch(
            subtitles=[
                main.SubtitlePatchItem(
                    id="0001",
                    start_ms=1100,
                    end_ms=2200,
                    text="修正文本",
                    speaker_id="speaker_2",
                )
            ]
        ),
    )
    continued = main.continue_task(task_id)

    assert patched["subtitles"][0]["text"] == "修正文本"
    assert continued["status"] == "queued"
    assert continued["review_completed"] is True
    assert enqueued == [task_id]


def test_task_roi_save_marks_ready_and_enqueues(monkeypatch, tmp_path):
    configure_tmp_runtime(monkeypatch, tmp_path)
    enqueued: list[str] = []
    monkeypatch.setattr(main.worker, "enqueue", lambda task_id: enqueued.append(task_id))
    task_id = database.create_task("https://www.bilibili.com/video/BV1xx411c7mD", task_id="BV1xx411c7mD")
    session = config.WORKFOLDER / "uploader" / "title__BV1xx411c7mD"
    (session / "media").mkdir(parents=True)
    (session / "media" / "video_source.mp4").write_bytes(b"video")
    database.update_task(task_id, session_path=str(session), status="waiting_roi", current_stage="download")

    result = main.save_task_roi(
        task_id,
        main.TaskRoiUpdate(subtitle_areas=[[0.7, 0.9, 0.1, 0.8], [0.4, 0.55, 0.2, 0.7]]),
    )

    assert result["status"] == "queued"
    assert result["roi_completed"] is True
    assert result["subtitle_areas"] == [[0.7, 0.9, 0.1, 0.8], [0.4, 0.55, 0.2, 0.7]]
    assert enqueued == [task_id]


def test_subtitle_debug_returns_recluster_preview_and_crop(monkeypatch, tmp_path):
    from backend.app.adapters import subtitle_ocr

    configure_tmp_runtime(monkeypatch, tmp_path)
    task_id = database.create_task("https://www.bilibili.com/video/BV1xx411c7mD", task_id="BV1xx411c7mD")
    session = config.WORKFOLDER / "uploader" / "title__BV1xx411c7mD"
    (session / "media").mkdir(parents=True)
    (session / "metadata").mkdir(parents=True)
    (session / "media" / "video_source.mp4").write_bytes(b"video")
    (session / "metadata" / "subtitles.json").write_text(
        json.dumps(
            [
                {
                    "id": "0001",
                    "start_ms": 1000,
                    "end_ms": 2000,
                    "text": "红色",
                    "color_rgb": [250, 20, 20],
                    "speaker_id": None,
                    "confidence": 1.0,
                },
                {
                    "id": "0002",
                    "start_ms": 3000,
                    "end_ms": 4000,
                    "text": "蓝色",
                    "color_rgb": [20, 120, 250],
                    "speaker_id": "speaker_9",
                    "confidence": 1.0,
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    database.update_task(task_id, session_path=str(session))
    monkeypatch.setattr(subtitle_ocr, "sample_subtitle_crop_image", lambda *args: b"jpeg-bytes")

    debug = main.subtitle_debug(task_id)
    crop = main.subtitle_debug_crop(task_id, "0001", width=640)

    assert debug["lines"][0]["clustered_speaker_id"] == "speaker_1"
    assert debug["lines"][1]["clustered_speaker_id"] == "speaker_2"
    assert debug["speakers"] == ["speaker_1", "speaker_2"]
    assert debug["subtitle_areas"] == [[0.72, 0.98, 0.08, 0.92]]
    assert crop.media_type == "image/jpeg"
    assert crop.body == b"jpeg-bytes"


def test_settings_vse_and_ytdlp(monkeypatch, tmp_path):
    configure_tmp_runtime(monkeypatch, tmp_path)

    ytdlp = main.save_ytdlp_settings(main.YtdlpSettingsUpdate(proxy_port="7890"))
    vse = main.save_vse_settings(
        main.VSESettingsUpdate(
            install_dir="/tmp/vse",
            ocr_mode="fast",
            subtitle_areas=[[0.7, 0.9, 0.1, 0.8], [0.4, 0.55, 0.2, 0.7]],
        )
    )
    areas = main.save_vse_subtitle_areas(main.VSESubtitleAreasUpdate(subtitle_areas=[[0.72, 0.98, 0.08, 0.92]]))

    assert ytdlp == {"proxy_port": "7890"}
    assert vse["install_dir"] == "/tmp/vse"
    assert vse["ocr_mode"] == "fast"
    assert vse["ocr_modes"] == ["fast", "auto", "accurate"]
    assert vse["subtitle_areas"] == [[0.7, 0.9, 0.1, 0.8], [0.4, 0.55, 0.2, 0.7]]
    assert areas["subtitle_areas"] == [[0.72, 0.98, 0.08, 0.92]]


def test_cors_origin_regex_allows_common_development_hosts(monkeypatch):
    monkeypatch.delenv("CORS_ALLOW_ORIGIN_REGEX", raising=False)

    regex = re.compile(main.cors_origin_regex())

    assert regex.fullmatch("http://0.0.0.0:3000")
    assert regex.fullmatch("http://192.168.1.2:3000")
    assert regex.fullmatch("http://10.0.0.5:3000")
    assert not regex.fullmatch("http://example.com:3000")


def test_ytdlp_proxy_port_rejects_invalid_value(monkeypatch, tmp_path):
    configure_tmp_runtime(monkeypatch, tmp_path)

    with pytest.raises(HTTPException) as exc:
        main.save_ytdlp_settings(main.YtdlpSettingsUpdate(proxy_port="70000"))
    assert exc.value.status_code == 422
