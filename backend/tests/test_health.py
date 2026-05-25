from __future__ import annotations

from backend.app import health


def _fake_vse_install(tmp_path):
    install_dir = tmp_path / "vse"
    backend_dir = install_dir / "backend"
    backend_dir.mkdir(parents=True)
    (backend_dir / "main.py").write_text("", encoding="utf-8")
    return install_dir


def test_vse_health_rejects_cpu_only_paddle(monkeypatch, tmp_path):
    install_dir = _fake_vse_install(tmp_path)
    python = tmp_path / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")

    monkeypatch.setattr(health, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(
        health.database,
        "get_vse_settings",
        lambda: {"install_dir": str(install_dir), "ocr_mode": "auto"},
    )
    monkeypatch.setattr(
        health,
        "_vse_python_probe",
        lambda _python: (False, "dependencies ok; paddle 3.3.1; cuda=False; device=cpu"),
    )

    info = health._vse()

    assert info["status"] == "error"
    assert "paddlepaddle-gpu" in info["message"]


def test_vse_health_reports_cuda_paddle(monkeypatch, tmp_path):
    install_dir = _fake_vse_install(tmp_path)
    python = tmp_path / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")

    monkeypatch.setattr(health, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(
        health.database,
        "get_vse_settings",
        lambda: {"install_dir": str(install_dir), "ocr_mode": "fast"},
    )
    monkeypatch.setattr(
        health,
        "_vse_python_probe",
        lambda _python: (True, "dependencies ok; paddle 3.3.1; cuda=True; device=gpu:0"),
    )

    info = health._vse()

    assert info["status"] == "ok"
    assert "OCR mode: fast" in info["message"]
    assert "cuda=True" in info["message"]
