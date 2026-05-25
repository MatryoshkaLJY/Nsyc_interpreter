from backend.app.adapters.subtitle_ocr import parse_srt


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

