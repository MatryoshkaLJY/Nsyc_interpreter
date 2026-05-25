from pathlib import Path

from backend.app.adapters import ytdlp
from backend.app.sources import SourceConfig


def _make_source(*, use_proxy: bool, cookie_dir: Path, name: str = "bilibili") -> SourceConfig:
    cookie_filename = "missing-cookie.txt"

    class _Source(SourceConfig):
        @property
        def cookie_path(self):
            return cookie_dir / cookie_filename

    return _Source(
        name=name,
        matches=lambda url: True,
        use_proxy=use_proxy,
        cookie_filename=cookie_filename,
    )


def test_ytdlp_disables_proxy_when_source_opts_out(monkeypatch, tmp_path):
    monkeypatch.setenv("HTTP_PROXY", "http://env-proxy:8080")
    source = _make_source(use_proxy=False, cookie_dir=tmp_path)

    options = ytdlp._ydl_base(source, "7890")

    assert options["proxy"] == ""


def test_ytdlp_proxy_port_takes_priority(monkeypatch, tmp_path):
    monkeypatch.setenv("HTTP_PROXY", "http://env-proxy:8080")
    source = _make_source(use_proxy=True, cookie_dir=tmp_path)

    options = ytdlp._ydl_base(source, "7890")

    assert options["proxy"] == "http://127.0.0.1:7890"


def test_ytdlp_enables_node_js_runtime(tmp_path):
    source = _make_source(use_proxy=True, cookie_dir=tmp_path)

    options = ytdlp._ydl_base(source, "")

    assert options["js_runtimes"] == {"node": {}}


def test_explicit_format_selector_uses_best_available_bilibili_dash_pair():
    info = {
        "formats": [
            {"format_id": "30216", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 66},
            {"format_id": "30280", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 121},
            {"format_id": "30016", "height": 360, "vcodec": "avc1", "acodec": "none", "tbr": 176},
            {"format_id": "30032", "height": 480, "vcodec": "avc1", "acodec": "none", "tbr": 259},
        ]
    }

    assert ytdlp._explicit_format_selector(info) == "30032+30280"


def test_explicit_format_selector_respects_height_cap_when_higher_quality_exists():
    info = {
        "formats": [
            {"format_id": "30280", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 121},
            {"format_id": "30080", "height": 1080, "vcodec": "avc1", "acodec": "none", "tbr": 1000},
            {"format_id": "30120", "height": 2160, "vcodec": "avc1", "acodec": "none", "tbr": 2500},
        ]
    }

    assert ytdlp._explicit_format_selector(info) == "30080+30280"


def test_bilibili_cookie_bootstrap_writes_netscape(monkeypatch, tmp_path):
    class Response:
        cookies = {"buvid3": "anon"}

        def raise_for_status(self):
            return None

    monkeypatch.setattr(ytdlp.requests, "get", lambda *args, **kwargs: Response())
    cookie_path = tmp_path / "bilibili.txt"

    ytdlp._bootstrap_bilibili_cookie(cookie_path)

    content = cookie_path.read_text(encoding="utf-8")
    assert "# Netscape HTTP Cookie File" in content
    assert ".bilibili.com" in content
    assert "SESSDATA" in content
