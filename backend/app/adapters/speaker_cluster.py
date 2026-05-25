from __future__ import annotations

import colorsys
import json
import math
from pathlib import Path
from typing import Any


CLUSTER_DISTANCE_THRESHOLD = 72.0
WHITE_DISTANCE_THRESHOLD = 36.0


def _rgb(value: Any) -> tuple[int, int, int]:
    if not isinstance(value, list | tuple) or len(value) != 3:
        return (255, 255, 255)
    return tuple(max(0, min(255, int(part))) for part in value)


def _is_near_white(color: tuple[int, int, int]) -> bool:
    r, g, b = color
    return min(color) >= 210 and max(color) - min(color) <= WHITE_DISTANCE_THRESHOLD


def _distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    rgb_dist = math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))
    ah, asat, _ = colorsys.rgb_to_hsv(a[0] / 255, a[1] / 255, a[2] / 255)
    bh, bsat, _ = colorsys.rgb_to_hsv(b[0] / 255, b[1] / 255, b[2] / 255)
    hue_dist = min(abs(ah - bh), 1 - abs(ah - bh)) * 120
    sat_dist = abs(asat - bsat) * 40
    return rgb_dist * 0.75 + hue_dist + sat_dist


def _cluster_key(color: tuple[int, int, int], clusters: list[dict[str, Any]]) -> int | None:
    best_index = None
    best_distance = float("inf")
    for index, cluster in enumerate(clusters):
        dist = _distance(color, cluster["color"])
        if dist < best_distance:
            best_distance = dist
            best_index = index
    if best_index is not None and best_distance <= CLUSTER_DISTANCE_THRESHOLD:
        return best_index
    return None


def assign_speakers(entries: list[dict[str, Any]], preserve_existing: bool = True) -> list[dict[str, Any]]:
    clusters: list[dict[str, Any]] = []
    entry_cluster: dict[int, dict[str, Any]] = {}

    for index, entry in enumerate(entries):
        color = _rgb(entry.get("color_rgb"))
        if _is_near_white(color) or float(entry.get("confidence") or 0) < 0.2:
            continue
        cluster_index = _cluster_key(color, clusters)
        if cluster_index is None:
            cluster_index = len(clusters)
            clusters.append({"color": color, "first_index": index, "count": 0})
        cluster = clusters[cluster_index]
        count = cluster["count"] + 1
        cluster["color"] = tuple(
            round((cluster["color"][i] * cluster["count"] + color[i]) / count)
            for i in range(3)
        )
        cluster["count"] = count
        entry_cluster[index] = clusters[cluster_index]

    clusters.sort(key=lambda item: item["first_index"])
    cluster_names = {id(cluster): f"speaker_{i + 1}" for i, cluster in enumerate(clusters)}

    for index, entry in enumerate(entries):
        if preserve_existing and entry.get("speaker_id"):
            continue
        if index in entry_cluster:
            entry["speaker_id"] = cluster_names.get(id(entry_cluster[index]), "speaker_1")
            continue
        color = _rgb(entry.get("color_rgb"))
        if clusters:
            nearest = min(range(len(clusters)), key=lambda i: _distance(color, clusters[i]["color"]))
            entry["speaker_id"] = cluster_names.get(id(clusters[nearest]), "speaker_1")
        else:
            entry["speaker_id"] = "speaker_1"
    return entries


def cluster_subtitle_speakers(subtitles_file: Path) -> Path:
    entries = json.loads(subtitles_file.read_text(encoding="utf-8"))
    assign_speakers(entries)
    subtitles_file.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    return subtitles_file
