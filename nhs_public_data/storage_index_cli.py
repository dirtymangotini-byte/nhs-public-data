"""Apply and merge the big-file storage index with snapshot outputs."""

from __future__ import annotations

import json
from pathlib import Path

from . import storage
from .http import utc_now


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1), encoding="utf-8")


def apply_storage_to_outputs(out_dir: Path | str, index_path: Path | str | None = None) -> dict[str, object]:
    """Attach the storage index to manifest.json, report.json and raw/index.json."""
    out_dir = Path(out_dir)
    index_file = Path(index_path) if index_path else out_dir / storage.STORAGE_INDEX_NAME
    if not index_file.exists():
        return {}
    index = storage.load_storage_index(index_file)
    manifest_path = out_dir / "manifest.json"
    report_path = out_dir / "report.json"
    if not manifest_path.exists() or not report_path.exists():
        return {}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    report = json.loads(report_path.read_text(encoding="utf-8"))
    storage.apply_storage_metadata(report, manifest, index)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    raw_index_path = out_dir / "raw" / "index.json"
    if raw_index_path.exists():
        try:
            raw_index = json.loads(raw_index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw_index = {}
        if isinstance(raw_index, dict):
            raw_index.setdefault("generated_at", utc_now())
            raw_index["summary"] = report.get("raw") or {}
            raw_index["files"] = report.get("raw_files") or []
            _write_json(raw_index_path, raw_index)
    summary = storage.storage_summary(index)
    print(
        f"Applied storage index {index_file}: {summary['asset_count']} assets, "
        f"{summary['tidy_files']} tidy files, {summary['raw_originals']} raw originals"
    )
    return summary


def merge_storage_chunks(out_dir: Path | str, chunk_dirs: list[Path | str]) -> dict[str, object]:
    """Merge storage_chunk.json records from big-file chunk folders into the index."""
    out_dir = Path(out_dir)
    index_path = out_dir / storage.STORAGE_INDEX_NAME
    existing = storage.load_storage_index(index_path)
    additions: dict[str, list[object]] = {"assets": [], "dataset_files": [], "raw_originals": []}
    for chunk_dir in chunk_dirs:
        payload_path = Path(chunk_dir) / "storage_chunk.json"
        if not payload_path.exists():
            continue
        try:
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        for key in additions:
            additions[key].extend(payload.get(key) or [])
    merged = storage.merge_storage_index(
        existing,
        additions,
        repository=str(existing.get("repository") or "") or None,
    )
    storage.save_storage_index(index_path, merged)
    summary = storage.storage_summary(merged)
    print(
        f"Merged chunk storage index {index_path}: {summary['asset_count']} assets, "
        f"{summary['tidy_files']} tidy files, {summary['raw_originals']} raw originals"
    )
    return summary
