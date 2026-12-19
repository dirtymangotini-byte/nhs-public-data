"""Download indexed big files from Releases, verify checksums and rebuild layout."""

from __future__ import annotations

import hashlib
import json
import shutil
import tarfile
from pathlib import Path
from typing import Any, Callable

import requests

from .http import USER_AGENT
from .storage_core import StorageError, load_storage_index, local_path_for, member_name
from .storage_remote import _download_stream_to_file, _file_matches


def fetch_bigfiles(
    index_path: Path | str,
    out_dir: Path | str,
    *,
    tidy: bool = True,
    raw: bool = True,
    paths: list[str] | None = None,
    timeout: int = 600,
    attempts: int = 4,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Download indexed big files from Releases, verify SHA-256 and rebuild layout."""
    index = load_storage_index(index_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    filters = [str(item) for item in (paths or []) if str(item)]
    assets_by_name = {
        str(item.get("name")): item
        for item in index.get("assets") or []
        if isinstance(item, dict) and item.get("name")
    }
    summary = {
        "tidy_files": 0,
        "tidy_bytes": 0,
        "tidy_skipped": 0,
        "raw_originals": 0,
        "raw_bytes": 0,
        "raw_skipped": 0,
    }
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    temp_root = out_dir / ".bigfiles-tmp"
    temp_root.mkdir(parents=True, exist_ok=True)
    try:
        if tidy:
            by_asset: dict[str, list[dict[str, Any]]] = {}
            for entry in index.get("dataset_files") or []:
                if not isinstance(entry, dict) or not entry.get("path"):
                    continue
                path = str(entry["path"])
                if filters and not any(word in path for word in filters):
                    continue
                storage = entry.get("storage") or {}
                asset_name = str(storage.get("asset") or "")
                if not asset_name:
                    continue
                by_asset.setdefault(asset_name, []).append(entry)
            for asset_name in sorted(by_asset):
                needed = by_asset[asset_name]
                missing = [
                    entry
                    for entry in needed
                    if not _file_matches(
                        local_path_for(out_dir, str(entry["path"])),
                        str(entry.get("sha256") or ""),
                        int(entry.get("bytes") or 0) or None,
                    )
                ]
                summary["tidy_skipped"] += len(needed) - len(missing)
                if not missing:
                    log(f"Tidy archive {asset_name}: all {len(needed)} file(s) already present and verified")
                    continue
                asset_meta = assets_by_name.get(asset_name) or {}
                storage = missing[0].get("storage") or {}
                url = str(asset_meta.get("url") or storage.get("url") or "")
                if not url:
                    raise StorageError(f"no URL for archive {asset_name} in {index_path}")
                archive_sha = str(asset_meta.get("sha256") or storage.get("archive_sha256") or "")
                archive_size = int(asset_meta.get("size") or storage.get("archive_bytes") or 0) or None
                archive_path = temp_root / asset_name
                log(
                    f"Downloading tidy archive {asset_name} "
                    f"({asset_meta.get('size') or storage.get('archive_bytes') or 0} bytes)"
                )
                _download_stream_to_file(
                    url,
                    archive_path,
                    expected_sha256=archive_sha or None,
                    expected_bytes=archive_size,
                    session=session,
                    attempts=attempts,
                    timeout=timeout,
                    log=log,
                )
                try:
                    with tarfile.open(archive_path, "r") as tar:
                        members = {member.name: member for member in tar.getmembers() if member.isfile()}
                        for entry in missing:
                            path = str(entry["path"])
                            storage = entry.get("storage") or {}
                            member_key = str(storage.get("member") or member_name(path))
                            member = members.get(member_key)
                            if member is None:
                                raise StorageError(f"archive {asset_name} is missing member {member_key}")
                            target = local_path_for(out_dir, path)
                            target.parent.mkdir(parents=True, exist_ok=True)
                            handle = tar.extractfile(member)
                            if handle is None:
                                raise StorageError(f"could not read member {member_key} from {asset_name}")
                            temp_target = target.with_name(target.name + ".download")
                            digest = hashlib.sha256()
                            size = 0
                            with handle, temp_target.open("wb") as output:
                                for block in iter(lambda: handle.read(1 << 20), b""):
                                    output.write(block)
                                    digest.update(block)
                                    size += len(block)
                            if int(entry.get("bytes") or 0) and size != int(entry["bytes"]):
                                temp_target.unlink(missing_ok=True)
                                raise StorageError(f"size mismatch for {path}: {size} != {entry['bytes']}")
                            if entry.get("sha256") and digest.hexdigest() != str(entry["sha256"]):
                                temp_target.unlink(missing_ok=True)
                                raise StorageError(f"sha256 mismatch for {path}")
                            temp_target.replace(target)
                            summary["tidy_files"] += 1
                            summary["tidy_bytes"] += size
                finally:
                    archive_path.unlink(missing_ok=True)
                log(f"Extracted {len(missing)} tidy file(s) from {asset_name}")
        if raw:
            for entry in index.get("raw_originals") or []:
                if not isinstance(entry, dict) or not entry.get("path"):
                    continue
                path = str(entry["path"])
                filename = str(entry.get("filename") or "")
                if filters and not any(
                    word in path or (filename and word in filename) for word in filters
                ):
                    continue
                target = local_path_for(out_dir, path)
                expected_sha = str(entry.get("sha256") or "")
                expected_bytes = int(entry.get("bytes") or 0)
                if _file_matches(target, expected_sha, expected_bytes or None):
                    summary["raw_skipped"] += 1
                    log(f"Raw original already present and verified: {path}")
                    continue
                parts = (entry.get("storage") or {}).get("parts") or []
                if not parts:
                    raise StorageError(f"raw original {path} has no storage parts in {index_path}")
                target.parent.mkdir(parents=True, exist_ok=True)
                temp_output = target.with_name(target.name + ".download")
                whole = hashlib.sha256()
                total = 0
                log(
                    f"Downloading raw original {filename or path} "
                    f"({expected_bytes / 1e9:.2f} GB, {len(parts)} part(s))"
                )
                try:
                    if len(parts) == 1:
                        part = parts[0]
                        part_temp = temp_root / "raw-part-single.download"
                        part_sha, size = _download_stream_to_file(
                            str(part.get("url") or ""),
                            part_temp,
                            expected_sha256=str(part.get("sha256") or "") or None,
                            expected_bytes=int(part.get("bytes") or 0) or None,
                            session=session,
                            attempts=attempts,
                            timeout=timeout,
                            log=log,
                        )
                        total = size
                        if expected_sha and part_sha != expected_sha:
                            part_temp.unlink(missing_ok=True)
                            raise StorageError(f"sha256 mismatch for raw original {path}")
                        if expected_bytes and total != expected_bytes:
                            part_temp.unlink(missing_ok=True)
                            raise StorageError(f"size mismatch for raw original {path}")
                        part_temp.replace(target)
                    else:
                        with temp_output.open("wb") as output:
                            for part in parts:
                                part_temp = temp_root / "raw-part.download"
                                part_sha, part_size = _download_stream_to_file(
                                    str(part.get("url") or ""),
                                    part_temp,
                                    expected_sha256=str(part.get("sha256") or "") or None,
                                    expected_bytes=int(part.get("bytes") or 0) or None,
                                    session=session,
                                    attempts=attempts,
                                    timeout=timeout,
                                    log=log,
                                )
                                with part_temp.open("rb") as source:
                                    for block in iter(lambda: source.read(1 << 20), b""):
                                        output.write(block)
                                        whole.update(block)
                                        total += len(block)
                                part_temp.unlink(missing_ok=True)
                        if expected_sha and whole.hexdigest() != expected_sha:
                            temp_output.unlink(missing_ok=True)
                            raise StorageError(f"sha256 mismatch for raw original {path}")
                        if expected_bytes and total != expected_bytes:
                            temp_output.unlink(missing_ok=True)
                            raise StorageError(f"size mismatch for raw original {path}")
                        temp_output.replace(target)
                except Exception:
                    temp_output.unlink(missing_ok=True)
                    raise
                sidecar = {
                    "source": entry.get("source"),
                    "area": entry.get("area"),
                    "period": entry.get("period"),
                    "dataset": entry.get("dataset"),
                    "rows": entry.get("rows"),
                    "url": entry.get("url"),
                    "filename": entry.get("filename"),
                    "sha256": expected_sha,
                    "bytes": expected_bytes,
                    "fetched_at": entry.get("fetched_at"),
                    "storage": entry.get("storage"),
                }
                target.with_name(target.name + ".source.json").write_text(
                    json.dumps(sidecar, indent=2), encoding="utf-8"
                )
                summary["raw_originals"] += 1
                summary["raw_bytes"] += total
                log(f"Verified raw original {path}")
    finally:
        session.close()
        shutil.rmtree(temp_root, ignore_errors=True)
    log(
        f"Done: {summary['tidy_files']} tidy file(s) ({summary['tidy_bytes'] / 1e9:.2f} GB), "
        f"{summary['raw_originals']} raw original(s) ({summary['raw_bytes'] / 1e9:.2f} GB), "
        f"skipped {summary['tidy_skipped']} tidy and {summary['raw_skipped']} raw already verified"
    )
    return summary
