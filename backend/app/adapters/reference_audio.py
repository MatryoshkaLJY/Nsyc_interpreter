from __future__ import annotations

import json
from pathlib import Path

from pydub import AudioSegment


def build_reference_audio(vocals_file: Path, subtitles_file: Path, session: Path, min_ms: int = 1200) -> Path:
    output_dir = session / "segments" / "references"
    candidate_dir = session / "segments" / "reference_candidates"
    metadata_file = session / "metadata" / "references.json"
    output_dir.mkdir(parents=True, exist_ok=True)
    candidate_dir.mkdir(parents=True, exist_ok=True)
    metadata_file.parent.mkdir(parents=True, exist_ok=True)
    if metadata_file.exists() and metadata_file.stat().st_size > 0:
        return metadata_file

    vocals = AudioSegment.from_file(vocals_file)
    subtitles = json.loads(subtitles_file.read_text(encoding="utf-8"))
    candidates: list[dict] = []
    for index, item in enumerate(subtitles, start=1):
        start = max(0, int(item["start_ms"]) - 80)
        end = min(len(vocals), int(item["end_ms"]) + 160)
        if end <= start:
            continue
        path = candidate_dir / f"{index:04d}_{item.get('speaker_id') or 'speaker_1'}.wav"
        if not path.exists():
            vocals[start:end].export(path, format="wav")
        candidates.append(
            {
                "path": path,
                "duration_ms": end - start,
                "speaker_id": item.get("speaker_id") or "speaker_1",
                "subtitle_id": item["id"],
            }
        )

    if not candidates:
        raise RuntimeError("No subtitle windows were available for reference audio.")

    global_best = max(candidates, key=lambda item: item["duration_ms"])
    speakers = sorted({item["speaker_id"] for item in candidates})
    references: dict[str, dict] = {}
    for speaker_id in speakers:
        speaker_candidates = [item for item in candidates if item["speaker_id"] == speaker_id]
        eligible = [item for item in speaker_candidates if item["duration_ms"] >= min_ms]
        chosen = max(eligible or [global_best], key=lambda item: item["duration_ms"])
        target = output_dir / f"{speaker_id}.wav"
        if not target.exists():
            AudioSegment.from_file(chosen["path"]).export(target, format="wav")
        references[speaker_id] = {
            "path": str(target),
            "source_subtitle_id": chosen["subtitle_id"],
            "duration_ms": chosen["duration_ms"],
            "fallback": chosen["speaker_id"] != speaker_id,
        }

    metadata_file.write_text(json.dumps({"references": references}, ensure_ascii=False, indent=2), encoding="utf-8")
    return metadata_file
