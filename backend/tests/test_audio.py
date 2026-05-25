import pytest

from backend.app.adapters.audio import build_alignment_plan, build_atempo_filter, subtitle_speech_window_ms


def test_build_atempo_filter_chains_large_speedups():
    assert build_atempo_filter(8.0) == "atempo=2,atempo=2,atempo=2"


def test_build_atempo_filter_chains_large_slowdowns():
    assert build_atempo_filter(0.125) == "atempo=0.5,atempo=0.5,atempo=0.5"


def test_build_atempo_filter_rejects_non_positive():
    with pytest.raises(ValueError):
        build_atempo_filter(0)


def test_subtitle_speech_window_uses_next_subtitle_start():
    subtitles = [
        {"start_ms": 1000, "end_ms": 1800},
        {"start_ms": 4200, "end_ms": 5000},
    ]

    assert subtitle_speech_window_ms(subtitles, 0) == 3200
    assert subtitle_speech_window_ms(subtitles, 1) == 800


def test_alignment_plan_keeps_original_timing_when_clip_fits_window():
    plan = build_alignment_plan(input_ms=1800, available_ms=3200)

    assert plan["mode"] == "original"
    assert plan["target_ms"] == 1800
    assert plan["tempo"] == 1.0
    assert plan["filter"] is None


def test_alignment_plan_compresses_only_when_clip_reaches_next_subtitle():
    plan = build_alignment_plan(input_ms=3500, available_ms=2000)

    assert plan["mode"] == "fit_window"
    assert plan["target_ms"] == 2000
    assert plan["tempo"] == pytest.approx(1.75)
    assert plan["filter"] == "atempo=1.75,apad,atrim=0:2.000"
