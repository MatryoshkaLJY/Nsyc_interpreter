from backend.app.adapters.speaker_cluster import assign_speakers


def test_assign_speakers_clusters_colored_subtitles_and_falls_back_white():
    entries = [
        {"id": "1", "color_rgb": [245, 40, 80], "confidence": 1.0},
        {"id": "2", "color_rgb": [250, 48, 82], "confidence": 1.0},
        {"id": "3", "color_rgb": [60, 180, 250], "confidence": 1.0},
        {"id": "4", "color_rgb": [255, 255, 255], "confidence": 1.0},
    ]

    assign_speakers(entries)

    assert entries[0]["speaker_id"] == "speaker_1"
    assert entries[1]["speaker_id"] == "speaker_1"
    assert entries[2]["speaker_id"] == "speaker_2"
    assert entries[3]["speaker_id"] in {"speaker_1", "speaker_2"}


def test_assign_speakers_preserves_manual_ids():
    entries = [
        {"id": "1", "color_rgb": [245, 40, 80], "confidence": 1.0, "speaker_id": "speaker_9"},
        {"id": "2", "color_rgb": [245, 42, 80], "confidence": 1.0, "speaker_id": None},
    ]

    assign_speakers(entries)

    assert entries[0]["speaker_id"] == "speaker_9"
    assert entries[1]["speaker_id"] == "speaker_1"

