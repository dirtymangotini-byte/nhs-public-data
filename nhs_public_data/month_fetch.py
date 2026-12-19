"""Download a complete monthly snapshot release and rebuild the full data layout."""

from __future__ import annotations

import hashlib
import json
import shutil
import tarfile
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

import requests

from .http import USER_AGENT
from .month_snapshot import (
    MONTH_INDEX_NAME,
    MONTH_REQUIRED_METADATA,
    STORAGE_INDEX_NAME,
    StorageError,
    _validate_storage_index_for_month,
    asset_url,
    default_repository,
    default_token,
    load_storage_index,
    month_release_tag,
    rewrite_storage_index_for_month,
    save_storage_index,
    validate_month,
)
from .storage_core import API_URL, _headers
from .storage_fetch import fetch_bigfiles
from .storage_remote import _download_stream_to_file, _file_matches


def _safe_relative(value: str) -> Path:
    path = Path(str(value or "").replace("\\", "/"))
    if path.is_absolute() or not path.parts or any(part in ("..", "") for part in path.parts):
        raise StorageError(f"unsafe relative path in month package: {value!r}")
    return path


def _download_url_factory(
    repository: str,
    asset_base_url: str | None = None,
) -> Callable[[str, str], str]:
    if asset_base_url:
        base = asset_base_url.rstrip("/")
        return lambda tag, name: f"{base}/{quote(tag, safe='')}/{quote(name, safe='')}"
    return lambda tag, name: asset_url(repository, tag, name)


def _find_month_release(
    repository: str,
    month: str,
    session: requests.Session,
    *,
    api_url: str = API_URL,
    token: str = "",
) -> dict[str, Any]:
    tag = month_release_tag(month)
    url = f"{api_url.rstrip('/')}/repos/{repository}/releases/tags/{quote(tag, safe='')}"
    last_error = ""
    for attempt in range(1, 5):
        try:
            response = session.get(url, headers=_headers(token), timeout=60)
        except requests.RequestException as error:
            last_error = str(error)
            time.sleep(min(30, 2 ** attempt))
            continue
        if response.status_code == 200:
            try:
                payload = response.json()
            finally:
                response.close()
            if not isinstance(payload, dict):
                raise StorageError(f"release {tag} response is not a JSON object")
            return payload
        if response.status_code == 404:
            response.close()
            raise StorageError(
                f"month release {tag} was not found in {repository}; "
                f"check that the monthly snapshot was built and the month is correct"
            )
        if response.status_code in (429, 500, 502, 503, 504):
            last_error = f"HTTP {response.status_code}"
            response.close()
            time.sleep(min(60, 2 ** attempt))
            continue
        detail = response.text[:300]
        status = response.status_code
        response.close()
        raise StorageError(f"could not read month release {tag}: HTTP {status}: {detail}")
    raise StorageError(f"could not read month release {tag}: {last_error or 'no response'}")


def _download_month_asset(
    entry: dict[str, Any],
    target: Path,
    download_url: Callable[[str, str], str],
    *,
    session: requests.Session,
    timeout: int,
    attempts: int,
    log: Callable[[str], None],
) -> bool:
    name = str(entry.get("name") or "")
    tag = str(entry.get("release_tag") or "")
    expected_sha = str(entry.get("sha256") or "")
    expected_bytes = int(entry.get("bytes") or 0) or None
    if not name or not tag or not expected_sha:
        raise StorageError(f"month asset entry is incomplete: {entry!r}")
    if _file_matches(target, expected_sha, expected_bytes):
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_target = target.with_name(target.name + ".download")
    try:
        _download_stream_to_file(
            download_url(tag, name),
            temp_target,
            expected_sha256=expected_sha,
            expected_bytes=expected_bytes,
            session=session,
            attempts=attempts,
            timeout=timeout,
            log=log,
        )
        temp_target.replace(target)
    finally:
        temp_target.unlink(missing_ok=True)
    return True


def _extract_snapshot_archive(
    archive_path: Path,
    out_dir: Path,
    entry: dict[str, Any],
    *,
    log: Callable[[str], None],
) -> tuple[int, int]:
    members_meta = entry.get("members")
    by_path: dict[str, dict[str, Any]] = {}
    if isinstance(members_meta, list):
        for item in members_meta:
            if isinstance(item, dict) and item.get("path"):
                by_path[_safe_relative(str(item["path"])).as_posix()] = item
    missing: set[str] = set()
    for rel, info in by_path.items():
        target = out_dir / Path(rel)
        if not _file_matches(target, str(info.get("sha256") or ""), int(info.get("bytes") or 0) or None):
            missing.add(rel)
    if by_path and not missing:
        log(f"Snapshot archive {entry.get('name')}: all {len(by_path)} file(s) already present and verified")
        return 0, 0
    extracted = 0
    extracted_bytes = 0
    with tarfile.open(archive_path, "r") as tar:
        for member in tar:
            if member.isdir():
                continue
            if not member.isfile():
                raise StorageError(f"unsupported tar member in month snapshot: {member.name}")
            rel_path = _safe_relative(member.name)
            rel = rel_path.as_posix()
            if by_path and rel not in missing:
                continue
            info = by_path.get(rel) or {}
            expected_sha = str(info.get("sha256") or "")
            expected_bytes = int(info.get("bytes") or 0) or None
            target = out_dir / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            handle = tar.extractfile(member)
            if handle is None:
                raise StorageError(f"could not read member {member.name} from {entry.get('name')}")
            temp_target = target.with_name(target.name + ".download")
            digest = hashlib.sha256()
            size = 0
            try:
                with handle, temp_target.open("wb") as output:
                    for block in iter(lambda: handle.read(1 << 20), b""):
                        output.write(block)
                        digest.update(block)
                        size += len(block)
                if expected_bytes is not None and size != expected_bytes:
                    raise StorageError(f"size mismatch for snapshot member {rel}: {size} != {expected_bytes}")
                if expected_sha and digest.hexdigest() != expected_sha:
                    raise StorageError(f"sha256 mismatch for snapshot member {rel}")
                temp_target.replace(target)
            finally:
                temp_target.unlink(missing_ok=True)
            extracted += 1
            extracted_bytes += size
    if by_path:
        # Verify every declared member that was missing now exists with the right checksum.
        for rel in missing:
            info = by_path.get(rel) or {}
            target = out_dir / Path(rel)
            if not _file_matches(
                target,
                str(info.get("sha256") or ""),
                int(info.get("bytes") or 0) or None,
            ):
                raise StorageError(f"snapshot archive {entry.get('name')} is missing member {rel}")
    log(
        f"Extracted {extracted} file(s) ({extracted_bytes / 1e6:.2f} MB) "
        f"from snapshot archive {entry.get('name')}"
    )
    return extracted, extracted_bytes


def fetch_month(
    month: str,
    out_dir: Path | str,
    *,
    repository: str | None = None,
    token: str | None = None,
    api_url: str = API_URL,
    asset_base_url: str | None = None,
    timeout: int = 600,
    attempts: int = 4,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Download one month release, verify every checksum and rebuild the full layout."""
    month = validate_month(month)
    repository = repository or default_repository()
    token = token if token is not None else default_token()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    temp_root = out_dir / ".month-tmp"
    temp_root.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    download_url = _download_url_factory(repository, asset_base_url)
    try:
        release = _find_month_release(
            repository,
            month,
            session,
            api_url=api_url,
            token=token,
        )
        primary_tag = month_release_tag(month)
        api_assets = {
            str(item.get("name")): item
            for item in release.get("assets") or []
            if isinstance(item, dict) and item.get("name")
        }
        index_expected_sha = ""
        if "assets" in release:
            index_asset = api_assets.get(MONTH_INDEX_NAME)
            if index_asset is None:
                raise StorageError(
                    f"month release {primary_tag} exists but has no {MONTH_INDEX_NAME} "
                    "(an incomplete build; run build-month --replace)"
                )
            digest = str(index_asset.get("digest") or "")
            if digest.startswith("sha256:"):
                index_expected_sha = digest.split(":", 1)[1]
            index_bytes = int(index_asset.get("size") or 0) or None
        else:
            index_bytes = None
        index_path = temp_root / MONTH_INDEX_NAME
        _download_stream_to_file(
            download_url(primary_tag, MONTH_INDEX_NAME),
            index_path,
            expected_sha256=index_expected_sha or None,
            expected_bytes=index_bytes,
            session=session,
            attempts=attempts,
            timeout=timeout,
            log=log,
        )
        try:
            monthly_index = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise StorageError(f"could not parse {MONTH_INDEX_NAME}: {error}") from error
        if not isinstance(monthly_index, dict) or monthly_index.get("month") != month:
            raise StorageError(f"{MONTH_INDEX_NAME} does not describe month {month}")
        if monthly_index.get("repository") not in (None, repository):
            raise StorageError(
                f"{MONTH_INDEX_NAME} belongs to {monthly_index.get('repository')}, not {repository}"
            )
        metadata_entries = monthly_index.get("metadata") or []
        snapshot_entries = monthly_index.get("snapshot_archives") or []
        big_entries = monthly_index.get("big_assets") or []
        if not all(isinstance(items, list) for items in (metadata_entries, snapshot_entries, big_entries)):
            raise StorageError(f"{MONTH_INDEX_NAME} has invalid asset sections")

        # Download and verify top-level metadata assets.
        metadata_files = 0
        metadata_bytes = 0
        for entry in metadata_entries:
            if not isinstance(entry, dict):
                raise StorageError(f"invalid metadata entry in {MONTH_INDEX_NAME}")
            target_rel = entry.get("target") or entry.get("name")
            target = out_dir / _safe_relative(str(target_rel))
            if _download_month_asset(
                entry,
                target,
                download_url,
                session=session,
                timeout=timeout,
                attempts=attempts,
                log=log,
            ):
                metadata_files += 1
                metadata_bytes += int(entry.get("bytes") or 0)
        for required in MONTH_REQUIRED_METADATA:
            if not (out_dir / required).is_file():
                raise StorageError(f"month snapshot did not restore required file {required}")
        if not (out_dir / STORAGE_INDEX_NAME).is_file():
            raise StorageError(f"month snapshot did not restore {STORAGE_INDEX_NAME}")

        # Download and extract small snapshot archives.
        snapshot_files = 0
        snapshot_bytes = 0
        snapshot_archives = 0
        for entry in snapshot_entries:
            if not isinstance(entry, dict):
                raise StorageError(f"invalid snapshot archive entry in {MONTH_INDEX_NAME}")
            members_meta = entry.get("members")
            all_present = False
            if isinstance(members_meta, list) and members_meta:
                all_present = True
                for member in members_meta:
                    if not isinstance(member, dict) or not member.get("path"):
                        all_present = False
                        break
                    target = out_dir / _safe_relative(str(member["path"]))
                    if not _file_matches(
                        target,
                        str(member.get("sha256") or ""),
                        int(member.get("bytes") or 0) or None,
                    ):
                        all_present = False
                        break
            if all_present:
                log(f"Snapshot archive {entry.get('name')}: all {len(members_meta)} file(s) already present and verified")
                continue
            archive_path = temp_root / _safe_relative(str(entry.get("name") or "snapshot.tar")).name
            _download_stream_to_file(
                download_url(str(entry.get("release_tag") or primary_tag), str(entry.get("name") or "")),
                archive_path,
                expected_sha256=str(entry.get("sha256") or "") or None,
                expected_bytes=int(entry.get("bytes") or 0) or None,
                session=session,
                attempts=attempts,
                timeout=timeout,
                log=log,
            )
            try:
                files, size = _extract_snapshot_archive(archive_path, out_dir, entry, log=log)
                snapshot_files += files
                snapshot_bytes += size
                snapshot_archives += 1
            finally:
                archive_path.unlink(missing_ok=True)

        # Rebase the storage index URLs to this repository / mirror and restore big files.
        storage_index = load_storage_index(out_dir / STORAGE_INDEX_NAME)
        index_big_names = {
            str(item.get("name"))
            for item in storage_index.get("assets") or []
            if isinstance(item, dict) and item.get("name")
        }
        monthly_big_tags = {
            str(item.get("name")): str(item.get("release_tag") or primary_tag)
            for item in big_entries
            if isinstance(item, dict) and item.get("name")
        }
        if set(index_big_names) != set(monthly_big_tags):
            raise StorageError(
                f"{MONTH_INDEX_NAME} big asset list does not match {STORAGE_INDEX_NAME}"
            )
        index_assets_by_name = {
            str(item.get("name")): item
            for item in storage_index.get("assets") or []
            if isinstance(item, dict) and item.get("name")
        }
        for entry in big_entries:
            if not isinstance(entry, dict) or not entry.get("name"):
                raise StorageError(f"invalid big asset entry in {MONTH_INDEX_NAME}")
            name = str(entry["name"])
            index_asset = index_assets_by_name.get(name) or {}
            if (
                str(index_asset.get("sha256") or "") != str(entry.get("sha256") or "")
                or int(index_asset.get("size") or 0) != int(entry.get("bytes") or 0)
            ):
                raise StorageError(
                    f"{MONTH_INDEX_NAME} checksum or size for big asset {name} does not match {STORAGE_INDEX_NAME}"
                )
        _validate_storage_index_for_month(storage_index)
        rebased_index = rewrite_storage_index_for_month(
            storage_index,
            monthly_big_tags,
            repository,
            url_builder=download_url,
            month=month,
        )
        # Keep the downloaded canonical index in the local layout; use a temporary
        # rebased copy when --asset-base-url points downloads at a mirror or test server.
        fetch_index_path = temp_root / "storage_index_for_fetch.json"
        save_storage_index(fetch_index_path, rebased_index)
        big_summary: dict[str, Any] = {
            "tidy_files": 0,
            "tidy_bytes": 0,
            "tidy_skipped": 0,
            "raw_originals": 0,
            "raw_bytes": 0,
            "raw_skipped": 0,
        }
        if monthly_big_tags:
            big_summary = fetch_bigfiles(
                fetch_index_path,
                out_dir,
                timeout=timeout,
                attempts=attempts,
                log=log,
            )
        summary = {
            "month": month,
            "release_tag": primary_tag,
            "release_tags": monthly_index.get("release_tags") or [primary_tag],
            "metadata_files": metadata_files,
            "metadata_bytes": metadata_bytes,
            "snapshot_archives": snapshot_archives,
            "snapshot_files": snapshot_files,
            "snapshot_bytes": snapshot_bytes,
            "big_assets": len(monthly_big_tags),
            "tidy_files": int(big_summary.get("tidy_files") or 0),
            "raw_originals": int(big_summary.get("raw_originals") or 0),
        }
        log(
            f"Month {month} ready in {out_dir}: {summary['metadata_files']} metadata file(s), "
            f"{summary['snapshot_files']} small file(s) from {summary['snapshot_archives']} archive(s), "
            f"{summary['tidy_files']} big tidy file(s) and {summary['raw_originals']} raw original(s) restored"
        )
        return summary
    finally:
        session.close()
        shutil.rmtree(temp_root, ignore_errors=True)
