from backend.app.adapters.subtitle_ocr import (
    _apply_vse_subtitle_metadata,
    _dominant_subtitle_color,
    _subtitle_area_pixels,
    parse_srt,
    subtitle_crop_filter,
)


def test_parse_srt_outputs_mvp_schema():
    entries = parse_srt(
        """1
00:00:01,200 --> 00:00:03,400
你好，世界

2
00:00:04,000 --> 00:00:05,000
<font color="#ff0">第二句</font>
"""
    )

    assert entries == [
        {
            "id": "0001",
            "start_ms": 1200,
            "end_ms": 3400,
            "text": "你好，世界",
            "color_rgb": [255, 255, 255],
            "speaker_id": None,
            "confidence": 1.0,
        },
        {
            "id": "0002",
            "start_ms": 4000,
            "end_ms": 5000,
            "text": "第二句",
            "color_rgb": [255, 255, 255],
            "speaker_id": None,
            "confidence": 1.0,
        },
    ]


def test_dominant_subtitle_color_ignores_near_white_background():
    raw = bytes([250, 250, 250] * 1000 + [245, 210, 40] * 80)

    assert _dominant_subtitle_color(raw) == [245, 210, 40]


def test_subtitle_area_can_be_configured(monkeypatch):
    monkeypatch.setenv("NSYC_SUBTITLE_AREA", "0.70,0.90,0.10,0.80")

    assert _subtitle_area_pixels(1000, 500) == (350, 450, 100, 800)
    assert subtitle_crop_filter() == "crop=iw*0.700000:ih*0.200000:iw*0.100000:ih*0.700000"


def test_vse_metadata_supplies_color_and_confidence():
    entries = [{"id": "0001", "color_rgb": [255, 255, 255], "confidence": 1.0}]
    metadata = [{"color_rgb": [250, 210, 40], "confidence": 0.83}]

    assert _apply_vse_subtitle_metadata(entries, metadata) is True
    assert entries[0]["color_rgb"] == [250, 210, 40]
    assert entries[0]["confidence"] == 0.83
