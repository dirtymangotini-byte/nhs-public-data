"""Tidy archive packing and checksum helpers for big-file storage."""

from __future__ import annotations

import hashlib
import io
import tarfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

from .http import USER_AGENT, sha256_file
from .storage_core import (
    StorageError,
    TIDY_ARCHIVE_MAX_BYTES,
    _safe_slug,
    local_path_for,
    member_name,
)


def tidy_archive_specs(
    entries: list[dict[str, object]],
    max_bytes: int = TIDY_ARCHIVE_MAX_BYTES,
) -> list[dict[str, object]]:
    """Split tidy parts into deterministic per-area tar archives below max_bytes."""
    limit = max(1, int(max_bytes))
    groups: dict[tuple[str, str], list[dict[str, object]]] = {}
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("path"):
            continue
        key = (str(entry.get("source") or ""), str(entry.get("area") or ""))
        groups.setdefault(key, []).append(entry)
    used_bases: set[str] = set()
    specs: list[dict[str, object]] = []
    for source, area in sorted(groups):
        group = sorted(groups[(source, area)], key=lambda item: str(item.get("path") or ""))
        base = f"tidy-{_safe_slug(f'{source}--{area}', 90)}"
        if base in used_bases:
            base = f"{base}-{hashlib.sha1(f'{source}|{area}'.encode('utf-8')).hexdigest()[:8]}"
        used_bases.add(base)
        chunks: list[list[dict[str, object]]] = []
        current: list[dict[str, object]] = []
        current_bytes = 0
        for entry in group:
            size = max(0, int(entry.get("bytes") or 0))
            if current and current_bytes + size > limit:
                chunks.append(current)
                current = []
                current_bytes = 0
            current.append(entry)
            current_bytes += size
        if current:
            chunks.append(current)
        for index, members in enumerate(chunks):
            specs.append(
                {
                    "name": f"{base}-{index:03d}.tar",
                    "kind": "tidy_archive",
                    "source": source,
                    "area": area,
                    "members": members,
                    "members_count": len(members),
                    "bytes": sum(int(item.get("bytes") or 0) for item in members),
                    "rows": sum(int(item.get("rows") or 0) for item in members),
                }
            )
    return specs


def write_tidy_tar_local(entries: list[dict[str, object]], out_dir: Path | str, target: Path) -> tuple[str, int]:
    """Write an uncompressed tar from local tidy parts and verify each checksum."""
    target.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(entries, key=lambda item: str(item.get("path") or ""))
    with tarfile.open(target, "w") as tar:
        for entry in ordered:
            source = local_path_for(out_dir, str(entry.get("path") or ""))
            if not source.exists():
                raise StorageError(f"local tidy part is missing: {source}")
            size = source.stat().st_size
            expected_bytes = int(entry.get("bytes") or 0)
            if expected_bytes and size != expected_bytes:
                raise StorageError(f"size mismatch for {source}: {size} != {expected_bytes}")
            digest = sha256_file(source)
            expected_sha = str(entry.get("sha256") or "")
            if expected_sha and digest != expected_sha:
                raise StorageError(f"sha256 mismatch for {source}")
            info = tar.gettarinfo(str(source), arcname=member_name(str(entry.get("path") or "")))
            info.mtime = 0
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            with source.open("rb") as handle:
                tar.addfile(info, handle)
    return sha256_file(target), target.stat().st_size


_thread_local = threading.local()


def _thread_session() -> requests.Session:
    session = getattr(_thread_local, "session", None)
    if session is None:
        session = requests.Session()
        session.headers.update({"User-Agent": USER_AGENT})
        _thread_local.session = session
    return session


def _http_get_bytes(
    url: str,
    *,
    expected_bytes: int | None = None,
    expected_sha256: str | None = None,
    attempts: int = 4,
    timeout: int = 180,
) -> bytes:
    last_error = ""
    for attempt in range(1, attempts + 1):
        try:
            response = _thread_session().get(url, timeout=timeout)
            if response.status_code in (429, 500, 502, 503, 504):
                last_error = f"HTTP {response.status_code}"
                response.close()
                time.sleep(min(60, 2 ** attempt))
                continue
            if response.status_code != 200:
                detail = response.text[:200]
                response.close()
                raise StorageError(f"HTTP {response.status_code} for {url}: {detail}")
            payload = response.content
            response.close()
        except requests.RequestException as error:
            last_error = str(error)
            time.sleep(min(60, 2 ** attempt))
            continue
        if expected_bytes is not None and len(payload) != int(expected_bytes):
            raise StorageError(f"size mismatch for {url}: {len(payload)} != {expected_bytes}")
        if expected_sha256:
            digest = hashlib.sha256(payload).hexdigest()
            if digest != expected_sha256:
                raise StorageError(f"sha256 mismatch for {url}: {digest} != {expected_sha256}")
        return payload
    raise StorageError(f"could not download {url}: {last_error or 'no response'}")


def write_tidy_tar_http(
    entries: list[dict[str, object]],
    target: Path,
    base_url: str,
    *,
    max_workers: int = 12,
) -> tuple[str, int]:
    """Write an uncompressed tar by streaming tidy parts from a public URL base."""
    target.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(entries, key=lambda item: str(item.get("path") or ""))
    window = max(1, int(max_workers)) * 2
    try:
        with ThreadPoolExecutor(max_workers=max(1, int(max_workers))) as pool, tarfile.open(target, "w") as tar:
            futures: dict[int, Any] = {}
            next_index = 0

            def submit_more() -> None:
                nonlocal next_index
                while next_index < len(ordered) and len(futures) < window:
                    index = next_index
                    entry = ordered[index]
                    path = str(entry.get("path") or "")
                    url = base_url + quote(path, safe="/=,-._~")
                    futures[index] = pool.submit(
                        _http_get_bytes,
                        url,
                        expected_bytes=int(entry.get("bytes") or 0) or None,
                        expected_sha256=str(entry.get("sha256") or "") or None,
                    )
                    next_index += 1

            submit_more()
            for index in range(len(ordered)):
                payload = futures.pop(index).result()
                info = tarfile.TarInfo(member_name(str(ordered[index].get("path") or "")))
                info.size = len(payload)
                info.mtime = 0
                info.mode = 0o644
                tar.addfile(info, io.BytesIO(payload))
                submit_more()
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return sha256_file(target), target.stat().st_size
