"""Collect the open and no-data F&D source pages with the shared crawler."""

from __future__ import annotations

from pathlib import Path

from ..core import Collector
from . import fad_england

OPEN_PAGES_PATH = Path(__file__).resolve().parent.parent / "fad_open_pages.json"


def collect(collector: Collector, *, pages_path: Path | None = None) -> dict[str, object]:
    return fad_england.collect(
        collector,
        pages_path=pages_path or OPEN_PAGES_PATH,
        source_name="fad-open",
    )
