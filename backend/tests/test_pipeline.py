from __future__ import annotations

from pathlib import Path

from backend.app import database
from backend.app.pipeline import PipelineRunner


def configure_db(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.sqlite")
    database.init_db()


def _noop_stage(self, task):
    return None


def _cached_session(tmp_path: Path) -> Path:
    session = tmp_path / "session"
    for directory in ("media", "metadata", "segments/tts", "segments/aligned", "tmp"):
        (session / directory).mkdir(parents=True, exist_ok=True)
    for file in (
        "media/video_source.mp4",
        "media/vocals.wav",
        "media/background.wav",
        "metadata/subtitles.json",
        "metadata/references.json",
        "metadata/alignment.json",
        "tmp/generated_voice.wav",
        "tmp/mixed_audio.wav",
        "media/final.mp4",
    ):
        (session / file).write_bytes(b"cached")
    return session


def test_pipeline_marks_all_stages_succeeded(monkeypatch, tmp_path):
    configure_db(monkeypatch, tmp_path)
    task_id = database.create_task("https://www.bilibili.com/video/BV1xx411c7mD")
    database.update_task(task_id, roi_completed=True)
    final_path = tmp_path / "final.mp4"
    final_path.write_bytes(b"mp4")

    for name in ("_download", "_demucs", "_subtitle_ocr", "_speaker_cluster", "_reference_audio", "_tts", "_align", "_mix"):
        monkeypatch.setattr(PipelineRunner, name, _noop_stage)

    def remux(self, task):
        self.artifacts.final_video = final_path

    monkeypatch.setattr(PipelineRunner, "_remux", remux)

    PipelineRunner(task_id).run()
    task = database.get_task(task_id)

    assert task["status"] == "succeeded"
    assert task["final_video_path"] == str(final_path)
    assert [stage["status"] for stage in task["stages"]] == ["succeeded"] * 9


def test_pipeline_pauses_after_download_for_roi(monkeypatch, tmp_path):
    configure_db(monkeypatch, tmp_path)
    task_id = database.create_task("https://www.bilibili.com/video/BV1xx411c7mD")

    monkeypatch.setattr(PipelineRunner, "_download", _noop_stage)

    visited: list[str] = []

    def demucs(self, task):
        visited.append("demucs")

    monkeypatch.setattr(PipelineRunner, "_demucs", demucs)

    PipelineRunner(task_id).run()
    task = database.get_task(task_id)
    stages = {stage["name"]: stage for stage in task["stages"]}

    assert task["status"] == "waiting_roi"
    assert stages["download"]["status"] == "succeeded"
    assert stages["demucs"]["status"] == "pending"
    assert visited == []


def test_manual_review_pauses_after_ocr(monkeypatch, tmp_path):
    configure_db(monkeypatch, tmp_path)
    task_id = database.create_task(
        "https://www.bilibili.com/video/BV1xx411c7mD",
        review_mode="manual",
    )
    database.update_task(task_id, roi_completed=True)

    for name in ("_download", "_demucs", "_subtitle_ocr"):
        monkeypatch.setattr(PipelineRunner, name, _noop_stage)

    visited: list[str] = []

    def speaker_cluster(self, task):
        visited.append("speaker_cluster")

    monkeypatch.setattr(PipelineRunner, "_speaker_cluster", speaker_cluster)

    PipelineRunner(task_id).run()
    task = database.get_task(task_id)
    stages = {stage["name"]: stage for stage in task["stages"]}

    assert task["status"] == "waiting_review"
    assert stages["subtitle_ocr"]["status"] == "succeeded"
    assert stages["speaker_cluster"]["status"] == "pending"
    assert visited == []


def test_pipeline_resumes_after_manual_review(monkeypatch, tmp_path):
    configure_db(monkeypatch, tmp_path)
    task_id = database.create_task(
        "https://www.bilibili.com/video/BV1xx411c7mD",
        review_mode="manual",
    )
    session = _cached_session(tmp_path)
    database.update_task(task_id, session_path=str(session), review_completed=True)
    database.update_task(task_id, roi_completed=True)
    for name in ("download", "demucs", "subtitle_ocr"):
        database.update_stage(task_id, name, status="succeeded", completed_at=database.now_iso())

    visited: list[str] = []
    for name in ("_speaker_cluster", "_reference_audio", "_tts", "_align", "_mix"):
        def make_handler(stage_name=name):
            def handler(self, task):
                visited.append(stage_name)
            return handler
        monkeypatch.setattr(PipelineRunner, name, make_handler())

    def remux(self, task):
        visited.append("_remux")
        self.artifacts.final_video = session / "media" / "final.mp4"

    monkeypatch.setattr(PipelineRunner, "_remux", remux)

    PipelineRunner(task_id).run()
    task = database.get_task(task_id)

    assert task["status"] == "succeeded"
    assert visited == ["_speaker_cluster", "_reference_audio", "_tts", "_align", "_mix", "_remux"]


def test_pipeline_fails_when_succeeded_stage_cache_is_missing(monkeypatch, tmp_path):
    configure_db(monkeypatch, tmp_path)
    task_id = database.create_task("https://www.bilibili.com/video/BV1xx411c7mD", task_id="BV1xx411c7mD")
    session = tmp_path / "session"
    session.mkdir()
    database.update_task(task_id, session_path=str(session))
    database.update_stage(task_id, "download", status="succeeded", completed_at=database.now_iso())

    monkeypatch.setattr(PipelineRunner, "_download", _noop_stage)

    PipelineRunner(task_id).run()
    task = database.get_task(task_id)
    stages = {stage["name"]: stage for stage in task["stages"]}

    assert task["status"] == "failed"
    assert task["error_message"].startswith("Missing cached pipeline artifact: video_file")
    assert stages["download"]["status"] == "failed"
    assert stages["demucs"]["status"] == "pending"
