"""Shared constants, storage index and manifest metadata for big-file storage."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

from .http import USER_AGENT, url_filename, utc_now

BIG_SOURCE = "fad-bigfiles"
STORAGE_PROVIDER = "github_releases"
DEFAULT_REPOSITORY = "dirtymangotini-byte/nhs-public-data"
STORAGE_INDEX_NAME = "bigfiles_storage.json"
DOWNLOAD_COMMAND = "python -m nhs_public_data.fetch_bigfiles --out-dir data"
TIDY_ARCHIVE_MAX_BYTES = 1_500_000_000
RAW_PART_MAX_BYTES = 1_800_000_000
BIG_TIDY_PART_MIN_BYTES = 50 * 1024 * 1024
API_URL = "https://api.github.com"
RELEASE_TITLE = "NHS public data big files"
RELEASE_BODY = (
    "Big tidy Parquet parts and full raw originals for nhs-public-data. "
    "See data/bigfiles_storage.json in the repository for the index (URL, "
    "size, SHA-256, dataset, rows) and the download command."
)


class StorageError(RuntimeError):
    """A storage upload, download or checksum check failed."""


def default_repository() -> str:
    return os.environ.get("GITHUB_REPOSITORY") or DEFAULT_REPOSITORY


def default_token() -> str:
    return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""


def _headers(token: str = "", accept: str = "application/vnd.github+json") -> dict[str, str]:
    headers = {
        "Accept": accept,
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _safe_slug(value: str, limit: int = 80) -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "-", value or "").strip("-._") or "x"
    return text[:limit].rstrip("-._") or "x"


def _safe_filename(value: str, fallback: str = "file") -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "-", value or "").strip("-._")
    return text[:150] or fallback


def should_externalize(entry: dict[str, object], threshold_bytes: int = BIG_TIDY_PART_MIN_BYTES) -> bool:
    """Any big-source tidy part, or any tidy part at or above the size guard."""
    if str(entry.get("source") or "") == BIG_SOURCE:
        return True
    return int(entry.get("bytes") or 0) >= max(1, int(threshold_bytes))


def member_name(manifest_path: str) -> str:
    """Tar member name relative to the output root (for example tidy/source=...)."""
    text = str(manifest_path or "").replace("\\", "/")
    if text.startswith("data/"):
        return text[len("data/"):]
    return text


def local_path_for(out_dir: Path | str, manifest_path: str) -> Path:
    return Path(out_dir) / member_name(manifest_path)


def asset_url(repository: str, release_tag: str, name: str) -> str:
    return (
        f"https://github.com/{repository}/releases/download/"
        f"{quote(release_tag, safe='')}/{quote(name, safe='')}"
    )


def default_storage_index(repository: str | None = None) -> dict[str, Any]:
    return {
        "version": 1,
        "provider": STORAGE_PROVIDER,
        "repository": repository or default_repository(),
        "download_command": DOWNLOAD_COMMAND,
        "updated_at": "",
        "policy": {
            "tidy_archive_max_bytes": TIDY_ARCHIVE_MAX_BYTES,
            "raw_part_max_bytes": RAW_PART_MAX_BYTES,
            "externalize_big_source": BIG_SOURCE,
            "externalize_tidy_part_min_bytes": BIG_TIDY_PART_MIN_BYTES,
        },
        "assets": [],
        "dataset_files": [],
        "raw_originals": [],
    }


def load_storage_index(path: Path | str) -> dict[str, Any]:
    path = Path(path)
    if not path.exists():
        return default_storage_index()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default_storage_index()
    if not isinstance(payload, dict):
        return default_storage_index()
    base = default_storage_index(str(payload.get("repository") or default_repository()))
    base.update(payload)
    for key in ("assets", "dataset_files", "raw_originals"):
        if not isinstance(base.get(key), list):
            base[key] = []
    return base


def save_storage_index(path: Path | str, index: dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(index, indent=1), encoding="utf-8")


def merge_storage_index(
    existing: dict[str, Any] | None,
    additions: dict[str, Any] | list[dict[str, Any]],
    repository: str | None = None,
) -> dict[str, Any]:
    """Merge asset and file records by name/path/sha256, keeping one record each."""
    merged = copy.deepcopy(existing) if isinstance(existing, dict) and existing else default_storage_index(repository)
    if repository:
        merged["repository"] = repository
    merged["version"] = 1
    merged["provider"] = STORAGE_PROVIDER
    merged["download_command"] = DOWNLOAD_COMMAND
    additions = additions if isinstance(additions, dict) else {"assets": additions}
    for key, ident_key in (("assets", "name"), ("dataset_files", "path"), ("raw_originals", "sha256")):
        items = merged.get(key)
        if not isinstance(items, list):
            items = []
        positions: dict[str, int] = {}
        for position, item in enumerate(items):
            if isinstance(item, dict) and item.get(ident_key):
                positions[str(item[ident_key])] = position
        for item in additions.get(key) or []:
            if not isinstance(item, dict):
                continue
            ident = str(item.get(ident_key) or "")
            if not ident:
                continue
            clone = copy.deepcopy(item)
            if ident in positions:
                items[positions[ident]] = clone
            else:
                positions[ident] = len(items)
                items.append(clone)
        merged[key] = items
    merged["updated_at"] = utc_now()
    return merged


def storage_summary(index: dict[str, Any]) -> dict[str, Any]:
    assets = index.get("assets") or []
    dataset_files = index.get("dataset_files") or []
    raw_originals = index.get("raw_originals") or []
    releases = sorted(
        {
            str(item.get("release_tag"))
            for item in [*assets, *dataset_files, *raw_originals]
            if isinstance(item, dict) and item.get("release_tag")
        }
    )
    return {
        "provider": index.get("provider") or STORAGE_PROVIDER,
        "repository": index.get("repository") or default_repository(),
        "index_path": "data/bigfiles_storage.json",
        "download_command": index.get("download_command") or DOWNLOAD_COMMAND,
        "releases": releases,
        "asset_count": len(assets),
        "asset_bytes": sum(int(item.get("size") or 0) for item in assets),
        "tidy_files": len(dataset_files),
        "tidy_bytes": sum(int(item.get("bytes") or 0) for item in dataset_files),
        "tidy_rows": sum(int(item.get("rows") or 0) for item in dataset_files),
        "raw_originals": len(raw_originals),
        "raw_bytes": sum(int(item.get("bytes") or 0) for item in raw_originals),
    }


def _enrich_raw_entries(entries: list[dict[str, object]], raw_map: dict[str, dict[str, Any]]) -> None:
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        sha = str(entry.get("sha256") or "")
        stored = raw_map.get(sha)
        if not stored:
            continue
        storage = copy.deepcopy(stored.get("storage") or {})
        if storage:
            entry["storage"] = storage
        if stored.get("path"):
            entry["full_original_path"] = stored.get("path")
            entry["full_original_available"] = True
        if stored.get("dataset"):
            entry["dataset"] = stored.get("dataset")
        if stored.get("rows"):
            entry["dataset_rows"] = int(stored.get("rows") or 0)
        note = str(entry.get("note") or "")
        if "GitHub Releases" not in note:
            suffix = "full original is stored in GitHub Releases (see data/bigfiles_storage.json)"
            entry["note"] = f"{note}; {suffix}" if note else suffix


def apply_storage_metadata(
    report: dict[str, object],
    manifest: dict[str, object],
    storage_index: dict[str, Any] | None,
) -> None:
    """Attach storage URLs, checksums and summary to report and manifest."""
    if not isinstance(storage_index, dict):
        return
    assets = storage_index.get("assets") or []
    dataset_files = storage_index.get("dataset_files") or []
    raw_originals = storage_index.get("raw_originals") or []
    if not (assets or dataset_files or raw_originals):
        return
    summary = storage_summary(storage_index)
    manifest["bigfile_storage"] = summary
    report["bigfile_storage"] = summary
    by_path = {
        str(item.get("path")): item
        for item in dataset_files
        if isinstance(item, dict) and item.get("path")
    }
    deduped: list[dict[str, object]] = []
    seen_paths: set[str] = set()
    for entry in manifest.get("dataset_files") or []:
        if not isinstance(entry, dict):
            continue
        path = str(entry.get("path") or "")
        key = path or f"__entry_{len(deduped)}"
        if key in seen_paths:
            continue
        seen_paths.add(key)
        clone = dict(entry)
        stored = by_path.get(path)
        if stored:
            for field in ("source", "area", "rows", "bytes", "sha256"):
                if field in stored:
                    clone[field] = copy.deepcopy(stored[field])
            if isinstance(stored.get("storage"), dict):
                clone["storage"] = copy.deepcopy(stored["storage"])
        deduped.append(clone)
    # Keep stored files that exist in the storage index even if an older
    # manifest or bundle dropped them during a merge.
    for path, stored in by_path.items():
        if path in seen_paths:
            continue
        seen_paths.add(path)
        clone = {key: copy.deepcopy(value) for key, value in stored.items()}
        deduped.append(clone)
    manifest["dataset_files"] = deduped
    if "dataset_files" in report:
        report["dataset_files"] = deduped
    total_rows = sum(int(item.get("rows") or 0) for item in deduped)
    total_bytes = sum(int(item.get("bytes") or 0) for item in deduped)
    fingerprint = "\n".join(
        f"{item.get('path')}:{item.get('sha256')}"
        for item in sorted(deduped, key=lambda item: str(item.get("path") or ""))
    )
    digest = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest() if deduped else ""
    for target in (manifest, report):
        target["dataset_bytes"] = total_bytes
        target["dataset_sha256"] = digest
        target["rows"] = total_rows
    manifest["dataset_file_count"] = len(deduped)
    big_rows = sum(
        int(item.get("rows") or 0)
        for item in deduped
        if str(item.get("source") or "") == BIG_SOURCE
    )
    for item in report.get("sources") or []:
        if isinstance(item, dict) and str(item.get("source") or "") == BIG_SOURCE:
            item["rows"] = big_rows
    manifest_sources = manifest.get("sources")
    if isinstance(manifest_sources, dict) and isinstance(manifest_sources.get(BIG_SOURCE), dict):
        manifest_sources[BIG_SOURCE]["rows"] = big_rows
    by_sha = {
        str(item.get("sha256")): item
        for item in raw_originals
        if isinstance(item, dict) and item.get("sha256")
    }
    _enrich_raw_entries([item for item in manifest.get("raw_files") or [] if isinstance(item, dict)], by_sha)
    if report.get("raw_files") is not manifest.get("raw_files"):
        _enrich_raw_entries([item for item in report.get("raw_files") or [] if isinstance(item, dict)], by_sha)
    raw_summary = report.get("raw")
    if isinstance(raw_summary, dict):
        raw_summary["stored_originals"] = len(raw_originals)
        raw_summary["stored_original_bytes"] = sum(int(item.get("bytes") or 0) for item in raw_originals)
        raw_summary["storage_index_path"] = "data/bigfiles_storage.json"
    manifest_raw = manifest.get("raw_summary")
    if isinstance(manifest_raw, dict) and manifest_raw is not raw_summary:
        manifest_raw["stored_originals"] = len(raw_originals)
        manifest_raw["stored_original_bytes"] = sum(int(item.get("bytes") or 0) for item in raw_originals)
        manifest_raw["storage_index_path"] = "data/bigfiles_storage.json"


def raw_full_path(entry: dict[str, object], used_paths: dict[str, str] | None = None) -> str:
    period = _safe_filename(str(entry.get("period") or "undated"), "undated")
    filename = _safe_filename(
        str(entry.get("filename") or url_filename(str(entry.get("url") or "file"))),
        "file",
    )
    sha = str(entry.get("sha256") or "")
    path = f"data/raw/{BIG_SOURCE}/full/{period}/{filename}"
    if used_paths is not None:
        if path in used_paths and used_paths[path] != sha:
            stem = Path(filename).stem
            suffix = Path(filename).suffix or ".bin"
            path = f"data/raw/{BIG_SOURCE}/full/{period}/{stem}-{sha[:8]}{suffix}"
        used_paths[path] = sha
    return path


def raw_full_path_map(entries: list[dict[str, object]]) -> dict[str, str]:
    used: dict[str, str] = {}
    mapping: dict[str, str] = {}
    ordered = sorted(
        entries,
        key=lambda item: (
            str(item.get("period") or ""),
            str(item.get("filename") or ""),
            str(item.get("sha256") or ""),
        ),
    )
    for entry in ordered:
        path = raw_full_path(entry, used_paths=used)
        key = str(entry.get("sha256") or entry.get("url") or "")
        if key:
            mapping[key] = path
    return mapping


def _write_partial(path: Path | str, payload: dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1), encoding="utf-8")


def finalize_storage_index(
    out_dir: Path | str,
    repository: str,
    release_tag: str,
    *,
    tidy_paths: list[Path | str] | None = None,
    raw_paths: list[Path | str] | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    index_path = Path(out_dir) / STORAGE_INDEX_NAME
    index = load_storage_index(index_path)
    additions: dict[str, Any] = {"assets": [], "dataset_files": [], "raw_originals": []}
    for path in [*(tidy_paths or []), *(raw_paths or [])]:
        if not path or not Path(path).exists():
            continue
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        for key in additions:
            additions[key].extend(payload.get(key) or [])
    merged = merge_storage_index(index, additions, repository=repository)
    merged["release_tag"] = release_tag
    save_storage_index(index_path, merged)
    summary = storage_summary(merged)
    log(
        f"Storage index {index_path}: {summary['asset_count']} assets "
        f"({summary['asset_bytes'] / 1e9:.2f} GB), {summary['tidy_files']} tidy files, "
        f"{summary['raw_originals']} raw originals ({summary['raw_bytes'] / 1e9:.2f} GB)"
    )
    return merged
