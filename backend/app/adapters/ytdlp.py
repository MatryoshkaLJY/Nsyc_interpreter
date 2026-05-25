from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import time

import requests
import yt_dlp

from ..sanitize import sanitize_text
from ..sources import SourceConfig
from ..youtube import extract_video_id


FORMAT_CANDIDATES = (
    "bestvideo[height<=1080]+bestaudio/best",
    "bestvideo+bestaudio/best",
    "bv*+ba/b",
    "best",
)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


def _bootstrap_bilibili_cookie(cookie_path: Path) -> None:
    response = requests.get(
        "https://www.bilibili.com/",
        headers={"User-Agent": DEFAULT_USER_AGENT, "Referer": "https://www.bilibili.com/"},
        timeout=10,
    )
    response.raise_for_status()
    expires = int(time.time()) + 3600 * 24 * 365
    lines = ["# Netscape HTTP Cookie File", ""]
    cookies = dict(response.cookies)
    cookies.setdefault("SESSDATA", "anonymous_for_webpage_playinfo")
    for name, value in cookies.items():
        lines.append("\t".join([".bilibili.com", "TRUE", "/", "FALSE", str(expires), name, value]))
    cookie_path.parent.mkdir(parents=True, exist_ok=True)
    cookie_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _proxy_url(proxy_port: str = "") -> str:
    if proxy_port.strip():
        return f"http://127.0.0.1:{proxy_port.strip()}"
    return os.getenv("HTTP_PROXY") or os.getenv("http_proxy") or ""


def _ensure_cookie(source: SourceConfig) -> None:
    cookie_path = source.cookie_path
    if not cookie_path or source.name != "bilibili":
        return
    if cookie_path.exists() and cookie_path.stat().st_size > 0:
        return
    _bootstrap_bilibili_cookie(cookie_path)


def _ydl_base(source: SourceConfig, proxy_port: str = "") -> dict[str, Any]:
    opts: dict[str, Any] = {
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "js_runtimes": {"node": {}},
        "http_headers": {"User-Agent": DEFAULT_USER_AGENT},
    }
    cookie_path = source.cookie_path
    if cookie_path and cookie_path.exists() and cookie_path.stat().st_size > 0:
        opts["cookiefile"] = str(cookie_path)
    if not source.use_proxy:
        opts["proxy"] = ""
        return opts
    proxy = _proxy_url(proxy_port)
    if proxy:
        opts["proxy"] = proxy
    return opts


def _session_path(workfolder: Path, info: dict[str, Any]) -> Path:
    uploader = sanitize_text(str(info.get("uploader") or "unknown"))
    title = sanitize_text(str(info.get("title") or "untitled"))
    video_id = str(info.get("id") or extract_video_id(str(info.get("webpage_url") or "")))
    return workfolder / uploader / f"{title}__{video_id}"


def _is_format_unavailable(exc: Exception) -> bool:
    return "Requested format is not available" in str(exc)


def _format_id(item: dict[str, Any]) -> str:
    return str(item.get("format_id") or "").strip()


def _number(item: dict[str, Any], key: str) -> float:
    value = item.get(key)
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _has_video(item: dict[str, Any]) -> bool:
    return bool(_format_id(item)) and item.get("vcodec") not in {None, "none"}


def _has_audio(item: dict[str, Any]) -> bool:
    return bool(_format_id(item)) and item.get("acodec") not in {None, "none"}


def _video_score(item: dict[str, Any]) -> tuple[float, float, float, float]:
    return (
        _number(item, "height"),
        _number(item, "tbr") or _number(item, "vbr"),
        _number(item, "fps"),
        _number(item, "filesize") or _number(item, "filesize_approx"),
    )


def _audio_score(item: dict[str, Any]) -> tuple[float, float]:
    return (
        _number(item, "abr") or _number(item, "tbr"),
        _number(item, "filesize") or _number(item, "filesize_approx"),
    )


def _explicit_format_selector(info: dict[str, Any], max_height: int = 1080) -> str | None:
    formats = [fmt for fmt in info.get("formats") or [] if _format_id(fmt)]
    video_only = [fmt for fmt in formats if _has_video(fmt) and not _has_audio(fmt)]
    audio_only = [fmt for fmt in formats if _has_audio(fmt) and not _has_video(fmt)]
    combined = [fmt for fmt in formats if _has_video(fmt) and _has_audio(fmt)]

    eligible_video = [fmt for fmt in video_only if 0 < _number(fmt, "height") <= max_height]
    if not eligible_video:
        eligible_video = video_only
    if eligible_video and audio_only:
        video = max(eligible_video, key=_video_score)
        audio = max(audio_only, key=_audio_score)
        return f"{_format_id(video)}+{_format_id(audio)}"

    eligible_combined = [fmt for fmt in combined if 0 < _number(fmt, "height") <= max_height]
    if not eligible_combined:
        eligible_combined = combined
    if eligible_combined:
        return _format_id(max(eligible_combined, key=_video_score))

    if eligible_video:
        return _format_id(max(eligible_video, key=_video_score))
    return None


def _remove_partial_outputs(video_file: Path) -> None:
    for candidate in video_file.parent.glob(f"{video_file.name}*"):
        if candidate == video_file:
            continue
        if candidate.is_file():
            candidate.unlink(missing_ok=True)


def _download_with_format_candidates(
    url: str, video_file: Path, source: SourceConfig, proxy_port: str, info: dict[str, Any]
) -> None:
    candidates: list[str] = []
    for candidate in (_explicit_format_selector(info), *FORMAT_CANDIDATES):
        if candidate and candidate not in candidates:
            candidates.append(candidate)

    last_error: Exception | None = None
    non_format_errors: list[Exception] = []
    for format_selector in candidates:
        download_opts = {
            **_ydl_base(source, proxy_port),
            "format": format_selector,
            "merge_output_format": "mp4",
            "outtmpl": str(video_file),
            "retries": 10,
            "fragment_retries": 10,
        }
        try:
            with yt_dlp.YoutubeDL(download_opts) as ydl:
                ydl.download([url])
            return
        except Exception as exc:
            last_error = exc
            _remove_partial_outputs(video_file)
            if _is_format_unavailable(exc):
                continue
            non_format_errors.append(exc)
            continue
    if non_format_errors:
        raise non_format_errors[0]
    if last_error:
        raise last_error


def download_video(
    url: str, workfolder: Path, source: SourceConfig, proxy_port: str = ""
) -> tuple[Path, dict[str, Any]]:
    video_id = extract_video_id(url)
    _ensure_cookie(source)
    info_opts = _ydl_base(source, proxy_port)
    with yt_dlp.YoutubeDL(info_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if str(info.get("id", video_id)) != video_id:
        raise ValueError("The resolved video id does not match the submitted URL.")

    session = _session_path(workfolder, info)
    media_dir = session / "media"
    metadata_dir = session / "metadata"
    media_dir.mkdir(parents=True, exist_ok=True)
    metadata_dir.mkdir(parents=True, exist_ok=True)

    video_file = media_dir / "video_source.mp4"
    metadata_file = metadata_dir / "ytdlp_info.json"
    metadata_file.write_text(json.dumps(ydl.sanitize_info(info), ensure_ascii=False, indent=2), encoding="utf-8")

    if video_file.exists() and video_file.stat().st_size > 0:
        return session, info

    _download_with_format_candidates(url, video_file, source, proxy_port, info)

    if not video_file.exists() or video_file.stat().st_size == 0:
        raise RuntimeError("yt-dlp finished without producing media/video_source.mp4")

    return session, info
