from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import COOKIE_DIR
from .youtube import is_bilibili_url


@dataclass(frozen=True)
class SourceConfig:
    name: str
    matches: Callable[[str], bool]
    use_proxy: bool
    cookie_filename: str | None

    @property
    def cookie_path(self) -> Path | None:
        if not self.cookie_filename:
            return None
        return COOKIE_DIR / self.cookie_filename


SOURCES: list[SourceConfig] = [
    SourceConfig(
        name="bilibili",
        matches=is_bilibili_url,
        use_proxy=False,
        cookie_filename="bilibili.txt",
    ),
]


def detect_source(url: str) -> SourceConfig:
    for source in SOURCES:
        if source.matches(url):
            return source
    raise ValueError(f"No source matches URL: {url}")
