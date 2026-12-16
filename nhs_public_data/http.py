"""Polite HTTP client and SHA-256 download cache."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

USER_AGENT = (
    "nhs-public-data/1.0 (open-data collection; OGL v3.0; "
    "+https://github.com/dirtymangotini-byte/nhs-public-data)"
)
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
CHUNK = 1 << 18


class FetchError(RuntimeError):
    """A URL could not be read."""


class FileTooLarge(FetchError):
    """A file is larger than the configured download guard."""

    def __init__(self, url: str, size: int | None, limit: int) -> None:
        self.url = url
        self.size = size
        self.limit = limit
        super().__init__(
            f"file is {size} bytes, over the {limit} byte limit"
            if size is not None
            else f"file is over the {limit} byte limit"
        )


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def url_filename(url: str) -> str:
    """A usable file name, including ONS /file?uri=... URLs."""
    parsed = urlparse(url)
    name = Path(parsed.path).name
    if "." not in name:
        uri = (parse_qs(parsed.query).get("uri") or [""])[0]
        candidate = Path(uri).name
        if "." in candidate:
            name = candidate
    return name or "file"


@dataclass
class FetchPolicy:
    delay: float = 0.5
    timeout: int = 60
    attempts: int = 4
    backoff: float = 2.0


class Fetcher:
    """One request at a time, a pause between requests, retry with backoff."""

    def __init__(self, policy: FetchPolicy | None = None, *, sleep=time.sleep, log=None) -> None:
        self.policy = policy or FetchPolicy()
        self.sleep = sleep
        self.log = log or (lambda message: None)
        self.session = requests.Session()
        self.requests_made = 0
        self._last_request = 0.0

    def _pause(self) -> None:
        if self.policy.delay <= 0:
            return
        wait = self._last_request + self.policy.delay - time.monotonic()
        if wait > 0:
            self.sleep(wait)
        self._last_request = time.monotonic()

    def _backoff(self, attempt: int, retry_after: str | None = None) -> None:
        seconds = self.policy.backoff ** attempt
        if retry_after:
            try:
                seconds = max(seconds, float(retry_after))
            except ValueError:
                pass
        seconds = min(seconds, 120.0)
        self.log(f"  retrying in {seconds:.0f}s")
        self.sleep(seconds)

    def _request(self, method: str, url: str, *, headers: dict | None = None, params: dict | None = None, **kwargs):
        last_error = "no response"
        for attempt in range(1, self.policy.attempts + 1):
            self._pause()
            self.requests_made += 1
            request_headers = {"User-Agent": USER_AGENT}
            if headers:
                request_headers.update(headers)
            try:
                response = self.session.request(
                    method,
                    url,
                    headers=request_headers,
                    params=params,
                    timeout=self.policy.timeout,
                    **kwargs,
                )
            except requests.RequestException as error:
                last_error = str(error)
                if attempt < self.policy.attempts:
                    self._backoff(attempt)
                    continue
                break
            if response.status_code == 202 or "x-amzn-waf-action" in response.headers:
                raise FetchError(
                    f"HTTP {response.status_code}: browser challenge (WAF), not the page, for {url}"
                )
            if response.status_code in RETRY_STATUS and attempt < self.policy.attempts:
                last_error = f"HTTP {response.status_code}"
                self._backoff(attempt, response.headers.get("Retry-After"))
                response.close()
                continue
            if response.status_code not in (200, 304):
                status = response.status_code
                response.close()
                raise FetchError(f"HTTP {status} for {url}")
            return response
        raise FetchError(f"{url}: {last_error}")

    def get(self, url: str, *, accept: str = "*/*", params: dict | None = None) -> bytes:
        response = self._request("GET", url, headers={"Accept": accept}, params=params)
        try:
            return response.content
        finally:
            response.close()

    def get_text(self, url: str, *, accept: str = "text/html,application/xhtml+xml") -> str:
        return self.get(url, accept=accept).decode("utf-8", errors="replace")

    def get_json(self, url: str, params: dict | None = None):
        payload = self.get(url, accept="application/json", params=params)
        return json.loads(payload.decode("utf-8"))

    def _check_size(self, url: str, response, max_bytes: int | None) -> None:
        if not max_bytes:
            return
        length = response.headers.get("Content-Length")
        try:
            size = int(length) if length is not None else None
        except ValueError:
            size = None
        if size is not None and size > max_bytes:
            response.close()
            raise FileTooLarge(url, size, max_bytes)

    def download(self, url: str, target: Path, *, max_bytes: int | None = None) -> dict[str, object]:
        """Stream a URL into ``target`` atomically. Returns checksum and headers."""
        target.parent.mkdir(parents=True, exist_ok=True)
        response = self._request("GET", url, stream=True)
        self._check_size(url, response, max_bytes)
        part = target.with_name(target.name + ".part")
        digest = hashlib.sha256()
        size = 0
        try:
            with part.open("wb") as handle:
                for block in response.iter_content(CHUNK):
                    if not block:
                        continue
                    handle.write(block)
                    digest.update(block)
                    size += len(block)
                    if max_bytes and size > max_bytes:
                        raise FileTooLarge(url, size, max_bytes)
            if size == 0:
                raise FetchError(f"empty response for {url}")
            os.replace(part, target)
        except Exception:
            part.unlink(missing_ok=True)
            raise
        finally:
            response.close()
        return {
            "sha256": digest.hexdigest(),
            "bytes": size,
            "etag": response.headers.get("ETag"),
            "last_modified": response.headers.get("Last-Modified"),
        }

    def download_conditional(
        self,
        url: str,
        target: Path,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
        max_bytes: int | None = None,
    ) -> tuple[int, dict[str, object] | None]:
        """Download with If-None-Match / If-Modified-Since.

        Returns (304, None) when the cached copy is unchanged. Otherwise writes
        ``target`` and returns (200, metadata).
        """
        headers: dict[str, str] = {"Accept": "*/*"}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        response = self._request("GET", url, headers=headers, stream=True)
        if response.status_code == 304:
            response.close()
            return 304, None
        self._check_size(url, response, max_bytes)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        digest = hashlib.sha256()
        size = 0
        try:
            with part.open("wb") as handle:
                for block in response.iter_content(CHUNK):
                    if not block:
                        continue
                    handle.write(block)
                    digest.update(block)
                    size += len(block)
                    if max_bytes and size > max_bytes:
                        raise FileTooLarge(url, size, max_bytes)
            if size == 0:
                raise FetchError(f"empty response for {url}")
            os.replace(part, target)
        except Exception:
            part.unlink(missing_ok=True)
            raise
        finally:
            response.close()
        return 200, {
            "sha256": digest.hexdigest(),
            "bytes": size,
            "etag": response.headers.get("ETag"),
            "last_modified": response.headers.get("Last-Modified"),
        }


@dataclass
class CachedFile:
    url: str
    path: Path
    sha256: str
    bytes: int
    fetched_at: str
    from_cache: bool
    changed: bool = False


class FileCache:
    """Cache downloads by URL with a SHA-256 sidecar.

    A cached URL with a validator (ETag or Last-Modified) is revalidated with a
    conditional GET, so only changed files are downloaded. A URL without a
    validator is treated as immutable; publishers that change content give the
    file a new URL.
    """

    def __init__(self, root: Path, *, revalidate: bool = True) -> None:
        self.root = root
        self.revalidate = revalidate

    def path_for(self, source: str, url: str) -> Path:
        name = url_filename(url)
        name = re.sub(r"[^A-Za-z0-9._-]+", "-", name)[-120:] or "file"
        folder = self.root / re.sub(r"[^a-z0-9-]+", "-", source.lower()) / hashlib.sha1(
            url.encode("utf-8")
        ).hexdigest()[:12]
        return folder / name

    def _meta_path(self, target: Path) -> Path:
        return target.with_name(target.name + ".meta.json")

    def fetch(
        self,
        fetcher: Fetcher,
        *,
        source: str,
        url: str,
        refresh: bool = False,
        max_bytes: int | None = None,
    ) -> CachedFile:
        target = self.path_for(source, url)
        meta_path = self._meta_path(target)
        meta: dict[str, object] = {}
        if target.exists() and meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                meta = {}
        cached_ok = (
            target.exists()
            and meta.get("url") == url
            and meta.get("sha256") == sha256_file(target)
        )
        if cached_ok and not refresh:
            etag = meta.get("etag") or None
            last_modified = meta.get("last_modified") or None
            if not self.revalidate or not (etag or last_modified):
                return CachedFile(
                    url=url,
                    path=target,
                    sha256=str(meta["sha256"]),
                    bytes=target.stat().st_size,
                    fetched_at=str(meta.get("fetched_at") or utc_now()),
                    from_cache=True,
                )
            status, info = fetcher.download_conditional(
                url, target, etag=etag, last_modified=last_modified, max_bytes=max_bytes
            )
            if status == 304:
                return CachedFile(
                    url=url,
                    path=target,
                    sha256=str(meta["sha256"]),
                    bytes=target.stat().st_size,
                    fetched_at=str(meta.get("fetched_at") or utc_now()),
                    from_cache=True,
                )
            assert info is not None
            fetched_at = utc_now()
            changed = info["sha256"] != meta.get("sha256")
            meta = {
                "url": url,
                "sha256": info["sha256"],
                "bytes": info["bytes"],
                "fetched_at": fetched_at if changed else meta.get("fetched_at") or fetched_at,
                "checked_at": fetched_at,
                "etag": info.get("etag"),
                "last_modified": info.get("last_modified"),
                "source": source,
            }
            meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            return CachedFile(
                url=url,
                path=target,
                sha256=str(info["sha256"]),
                bytes=int(info["bytes"]),
                fetched_at=str(meta["fetched_at"]),
                from_cache=True,
                changed=changed,
            )

        info = fetcher.download(url, target, max_bytes=max_bytes)
        fetched_at = utc_now()
        meta = {
            "url": url,
            "sha256": info["sha256"],
            "bytes": info["bytes"],
            "fetched_at": fetched_at,
            "checked_at": fetched_at,
            "etag": info.get("etag"),
            "last_modified": info.get("last_modified"),
            "source": source,
        }
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return CachedFile(
            url=url,
            path=target,
            sha256=str(info["sha256"]),
            bytes=int(info["bytes"]),
            fetched_at=fetched_at,
            from_cache=False,
        )
