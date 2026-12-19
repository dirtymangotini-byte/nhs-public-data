"""Read workflow artifacts through HTTP Range requests and download helpers."""

from __future__ import annotations

import hashlib
import io
import time
from pathlib import Path
from typing import Any, Callable

import requests

from .http import USER_AGENT
from .storage_core import API_URL, StorageError, _headers


def find_run_artifact(
    repository: str,
    token: str,
    run_id: str | int,
    name: str,
    *,
    api_url: str = API_URL,
) -> dict[str, Any]:
    session = requests.Session()
    page = 1
    try:
        while True:
            response = session.get(
                f"{api_url}/repos/{repository}/actions/runs/{run_id}/artifacts",
                headers=_headers(token),
                params={"per_page": 100, "page": page},
                timeout=60,
            )
            if response.status_code != 200:
                detail = response.text[:300]
                status = response.status_code
                response.close()
                raise StorageError(f"could not list artifacts: HTTP {status}: {detail}")
            payload = response.json()
            artifacts = payload.get("artifacts") or []
            for item in artifacts:
                if item.get("name") == name:
                    if item.get("expired"):
                        raise StorageError(f"artifact {name} has expired")
                    return item
            if len(artifacts) < 100:
                break
            page += 1
    finally:
        session.close()
    raise StorageError(f"artifact {name} was not found in run {run_id}")


def resolve_artifact_zip_url(artifact: dict[str, Any], token: str) -> tuple[str, dict[str, str]]:
    url = str(artifact.get("archive_download_url") or artifact.get("url") or "")
    if not url:
        raise StorageError(f"artifact has no download URL: {artifact.get('name')}")
    if not url.endswith("/zip"):
        url = url.rstrip("/") + "/zip"
    session = requests.Session()
    try:
        response = session.get(url, headers=_headers(token), allow_redirects=False, stream=True, timeout=60)
        if response.status_code in (301, 302, 303, 307, 308):
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise StorageError(f"artifact redirect has no Location for {artifact.get('name')}")
            return location, {}
        if response.status_code == 200:
            response.close()
            return url, _headers(token)
        status = response.status_code
        detail = response.text[:200] if status < 400 else f"HTTP {status}"
        response.close()
        raise StorageError(f"could not open artifact download for {artifact.get('name')}: {detail}")
    finally:
        session.close()


class RemoteRangeFile(io.RawIOBase):
    """Seekable read-only file backed by HTTP Range requests.

    Lets ``zipfile`` read one member of a multi-gigabyte Actions artifact
    without downloading the whole archive to local disk.
    """

    def __init__(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        block_size: int = 8 * 1024 * 1024,
        cache_blocks: int = 8,
        timeout: int = 300,
        url_refresh: Callable[[], tuple[str, dict[str, str]]] | None = None,
    ) -> None:
        super().__init__()
        self.url = url
        self.headers = dict(headers or {})
        self.url_refresh = url_refresh
        self.block_size = max(64 * 1024, int(block_size))
        self.cache_blocks = max(2, int(cache_blocks))
        self.timeout = timeout
        self.session = requests.Session()
        self.pos = 0
        self._cache: dict[int, bytes] = {}
        self._order: list[int] = []
        self._size = 0
        self._range_supported = True
        self._init_size()

    def _init_size(self) -> None:
        headers = {**self.headers, "Range": "bytes=0-0"}
        last_error = ""
        for attempt in range(1, 5):
            try:
                response = self.session.get(self.url, headers=headers, stream=True, timeout=self.timeout)
            except requests.RequestException as error:
                last_error = str(error)
                time.sleep(min(30, 2 ** attempt))
                continue
            if response.status_code == 206:
                content_range = response.headers.get("Content-Range") or ""
                response.close()
                if "/" not in content_range:
                    raise StorageError("artifact server returned 206 without a Content-Range total")
                self._size = int(content_range.rsplit("/", 1)[1])
                return
            if response.status_code == 200:
                length = response.headers.get("Content-Length")
                response.close()
                if length is None:
                    raise StorageError("artifact server did not report a size")
                self._size = int(length)
                self._range_supported = False
                return
            if response.status_code in (429, 500, 502, 503, 504):
                response.close()
                time.sleep(min(30, 2 ** attempt))
                continue
            status = response.status_code
            detail = response.text[:200] if status < 400 else f"HTTP {status}"
            response.close()
            raise StorageError(f"could not read artifact size: {detail}")
        raise StorageError(f"could not read artifact size: {last_error}")

    def _refresh_url(self) -> bool:
        """Refresh an expired signed artifact URL; keep existing blocks."""
        if self.url_refresh is None:
            return False
        try:
            url, headers = self.url_refresh()
        except Exception:
            return False
        if not url:
            return False
        self.url = url
        self.headers = dict(headers or {})
        return True

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            position = offset
        elif whence == io.SEEK_CUR:
            position = self.pos + offset
        elif whence == io.SEEK_END:
            position = self._size + offset
        else:
            raise ValueError(f"invalid whence {whence}")
        if position < 0:
            raise ValueError("negative seek position")
        self.pos = position
        return self.pos

    def _fetch_block(self, index: int) -> bytes:
        if index in self._cache:
            return self._cache[index]
        if not self._range_supported:
            raise StorageError("artifact server ignored Range requests; cannot stream single members")
        start = index * self.block_size
        end = min(self._size - 1, start + self.block_size - 1)
        last_error = ""
        data = b""
        for attempt in range(1, 6):
            try:
                response = self.session.get(
                    self.url,
                    headers={**self.headers, "Range": f"bytes={start}-{end}"},
                    timeout=self.timeout,
                )
            except requests.RequestException as error:
                last_error = str(error)
                time.sleep(min(30, 2 ** attempt))
                continue
            if response.status_code == 206:
                data = response.content
                response.close()
                if len(data) != end - start + 1:
                    last_error = f"short range response ({len(data)} bytes)"
                    time.sleep(min(30, 2 ** attempt))
                    continue
                break
            if response.status_code in (401, 403, 410) and self._refresh_url():
                response.close()
                continue
            if response.status_code in (429, 500, 502, 503, 504):
                last_error = f"HTTP {response.status_code}"
                response.close()
                time.sleep(min(30, 2 ** attempt))
                continue
            if response.status_code == 200:
                response.close()
                raise StorageError("artifact server ignored Range request for member stream")
            status = response.status_code
            detail = response.text[:200] if status < 400 else f"HTTP {status}"
            response.close()
            raise StorageError(f"artifact range request failed: {detail}")
        else:
            raise StorageError(f"artifact range request failed: {last_error or 'no response'}")
        self._cache[index] = data
        self._order.append(index)
        while len(self._order) > self.cache_blocks:
            old = self._order.pop(0)
            self._cache.pop(old, None)
        return data

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            size = self._size - self.pos
        size = int(size)
        if size <= 0 or self.pos >= self._size:
            return b""
        size = min(size, self._size - self.pos)
        output = bytearray()
        remaining = size
        while remaining > 0:
            index = self.pos // self.block_size
            offset = self.pos % self.block_size
            block = self._fetch_block(index)
            take = min(remaining, len(block) - offset)
            if take <= 0:
                break
            output.extend(block[offset:offset + take])
            self.pos += take
            remaining -= take
        return bytes(output)

    def readinto(self, buffer) -> int:
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)

    def close(self) -> None:
        try:
            self.session.close()
        finally:
            super().close()


def _download_stream_to_file(
    url: str,
    target: Path,
    *,
    expected_sha256: str | None = None,
    expected_bytes: int | None = None,
    session: requests.Session | None = None,
    attempts: int = 4,
    timeout: int = 600,
    log: Callable[[str], None] | None = None,
) -> tuple[str, int]:
    own_session = session is None
    active = session or requests.Session()
    if own_session:
        active.headers.update({"User-Agent": USER_AGENT})
    last_error = ""
    try:
        for attempt in range(1, attempts + 1):
            digest = hashlib.sha256()
            written = 0
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with active.get(url, stream=True, timeout=(30, timeout)) as response:
                    if response.status_code in (429, 500, 502, 503, 504):
                        last_error = f"HTTP {response.status_code}"
                        response.close()
                        time.sleep(min(60, 2 ** attempt))
                        continue
                    if response.status_code != 200:
                        detail = response.text[:200]
                        status = response.status_code
                        response.close()
                        raise StorageError(f"HTTP {status} for {url}: {detail}")
                    with target.open("wb") as handle:
                        for block in response.iter_content(chunk_size=1 << 20):
                            if not block:
                                continue
                            handle.write(block)
                            digest.update(block)
                            written += len(block)
            except requests.RequestException as error:
                last_error = str(error)
                target.unlink(missing_ok=True)
                time.sleep(min(60, 2 ** attempt))
                continue
            sha = digest.hexdigest()
            if expected_bytes is not None and written != int(expected_bytes):
                last_error = f"size mismatch {written} != {expected_bytes}"
                target.unlink(missing_ok=True)
                if log:
                    log(f"Download size mismatch for {url}; retrying")
                time.sleep(min(30, 2 ** attempt))
                continue
            if expected_sha256 and sha != expected_sha256:
                target.unlink(missing_ok=True)
                raise StorageError(f"sha256 mismatch for {url}: {sha} != {expected_sha256}")
            return sha, written
        raise StorageError(f"could not download {url}: {last_error or 'no response'}")
    finally:
        if own_session:
            active.close()


def _file_matches(path: Path, expected_sha256: str, expected_bytes: int | None) -> bool:
    if not path.exists() or not path.is_file():
        return False
    if expected_bytes and path.stat().st_size != int(expected_bytes):
        return False
    if expected_sha256:
        from .http import sha256_file

        if sha256_file(path) != expected_sha256:
            return False
    return True
