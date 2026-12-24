"""GitHub Releases API upload client."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

import requests

from .http import sha256_file
from .storage_core import (
    API_URL,
    RELEASE_BODY,
    StorageError,
    _headers,
    asset_url,
    default_repository,
    default_token,
)


class GitHubReleaseClient:
    """Minimal GitHub Releases API client (public repository, token auth)."""

    def __init__(
        self,
        repository: str | None = None,
        token: str | None = None,
        *,
        api_url: str = API_URL,
        log: Callable[[str], None] = print,
    ) -> None:
        repo = repository or default_repository()
        if "/" not in repo:
            raise StorageError(f"repository must be owner/name, got {repo!r}")
        self.repository = repo
        self.owner, self.repo_name = repo.split("/", 1)
        self.token = token if token is not None else default_token()
        if not self.token:
            raise StorageError("a GitHub token is required for storage uploads (GITHUB_TOKEN)")
        self.api_url = api_url.rstrip("/")
        self.log = log
        self.session = requests.Session()
        self._assets: dict[int, dict[str, dict[str, Any]]] = {}

    def _request(self, method: str, url: str, **kwargs) -> requests.Response:
        timeout = kwargs.pop("timeout", 120)
        headers = _headers(self.token)
        headers.update(kwargs.pop("headers", {}) or {})
        attempts = 6
        for attempt in range(1, attempts + 1):
            try:
                response = self.session.request(method, url, headers=headers, timeout=timeout, **kwargs)
            except requests.RequestException as error:
                if attempt == attempts:
                    raise StorageError(f"GitHub API {method} {url} failed: {error}") from error
                time.sleep(min(60, 5 * attempt))
                continue
            rate_limited = response.status_code == 403 and (
                response.headers.get("X-RateLimit-Remaining") == "0"
                or "secondary rate limit" in response.text.lower()
                or response.headers.get("Retry-After")
            )
            if response.status_code in (429, 500, 502, 503, 504) or rate_limited:
                if attempt == attempts:
                    detail = response.text[:300]
                    status = response.status_code
                    response.close()
                    raise StorageError(f"GitHub API {method} {url} failed with HTTP {status}: {detail}")
                retry_after = response.headers.get("Retry-After")
                try:
                    wait = float(retry_after) if retry_after else min(120, 5 * attempt)
                except ValueError:
                    wait = min(120, 5 * attempt)
                if rate_limited:
                    wait = max(wait, 30)
                status = response.status_code
                response.close()
                self.log(f"GitHub API returned HTTP {status}; retrying in {wait:.0f}s")
                time.sleep(wait)
                continue
            return response
        raise StorageError(f"GitHub API {method} {url} did not return a response")

    def find_release(self, tag: str) -> dict[str, Any] | None:
        """Return a release by tag, or None when the tag has no release."""
        encoded = quote(tag, safe="")
        response = self._request("GET", f"{self.api_url}/repos/{self.repository}/releases/tags/{encoded}")
        if response.status_code == 200:
            return response.json()
        if response.status_code == 404:
            response.close()
            return None
        detail = response.text[:300]
        status = response.status_code
        response.close()
        raise StorageError(f"could not read release {tag}: HTTP {status}: {detail}")

    def ensure_release(self, tag: str, title: str | None = None, body: str | None = None) -> dict[str, Any]:
        for attempt in range(1, 5):
            existing = self.find_release(tag)
            if existing is not None:
                return existing
            payload = {
                "tag_name": tag,
                "name": title or tag,
                "body": body or RELEASE_BODY,
                "draft": False,
                "prerelease": False,
                "make_latest": "false",
            }
            created = self._request("POST", f"{self.api_url}/repos/{self.repository}/releases", json=payload)
            if created.status_code in (200, 201):
                release = created.json()
                self.log(f"Created release {tag} ({release.get('html_url')})")
                return release
            if created.status_code == 422:
                created.close()
                time.sleep(2 * attempt)
                continue
            detail = created.text[:300]
            status = created.status_code
            created.close()
            raise StorageError(f"could not create release {tag}: HTTP {status}: {detail}")
        raise StorageError(f"could not create or read release {tag}")

    def update_release(
        self,
        release_id: int,
        *,
        title: str | None = None,
        body: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if title is not None:
            payload["name"] = title
        if body is not None:
            payload["body"] = body
        if not payload:
            raise StorageError("no release fields to update")
        response = self._request(
            "PATCH",
            f"{self.api_url}/repos/{self.repository}/releases/{release_id}",
            json=payload,
        )
        if response.status_code == 200:
            return response.json()
        detail = response.text[:300]
        status = response.status_code
        response.close()
        raise StorageError(f"could not update release {release_id}: HTTP {status}: {detail}")

    def list_assets(self, release_id: int) -> list[dict[str, Any]]:
        assets: list[dict[str, Any]] = []
        page = 1
        while True:
            response = self._request(
                "GET",
                f"{self.api_url}/repos/{self.repository}/releases/{release_id}/assets",
                params={"per_page": 100, "page": page},
            )
            if response.status_code != 200:
                detail = response.text[:300]
                status = response.status_code
                response.close()
                raise StorageError(f"could not list release assets: HTTP {status}: {detail}")
            batch = response.json()
            if not isinstance(batch, list):
                break
            assets.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        self._assets[release_id] = {str(item.get("name")): item for item in assets}
        return assets

    def delete_asset(self, asset_id: int) -> None:
        response = self._request("DELETE", f"{self.api_url}/repos/{self.repository}/releases/assets/{asset_id}")
        if response.status_code not in (204, 404):
            detail = response.text[:300]
            status = response.status_code
            response.close()
            raise StorageError(f"could not delete asset {asset_id}: HTTP {status}: {detail}")
        response.close()
        for cache in self._assets.values():
            for name in [key for key, value in cache.items() if value.get("id") == asset_id]:
                cache.pop(name, None)

    def upload_asset(
        self,
        release: dict[str, Any],
        path: Path | str,
        *,
        name: str | None = None,
        sha256: str | None = None,
        content_type: str = "application/octet-stream",
    ) -> dict[str, Any]:
        path = Path(path)
        name = name or path.name
        size = path.stat().st_size
        digest = sha256 or sha256_file(path)
        release_id = int(release["id"])
        if release_id not in self._assets:
            self.list_assets(release_id)
        existing = self._assets[release_id].get(name)
        if existing:
            same_size = int(existing.get("size") or -1) == size
            existing_digest = str(existing.get("digest") or "")
            same_digest = existing_digest == f"sha256:{digest}" or (not existing_digest and same_size)
            if same_size and same_digest:
                self.log(f"Release asset already present: {name}")
                return existing
            self.log(f"Replacing existing release asset with different content: {name}")
            self.delete_asset(int(existing["id"]))
        upload_url = str(release.get("upload_url") or "").split("{", 1)[0]
        if not upload_url:
            raise StorageError("release has no upload_url")
        last_error = ""
        for attempt in range(1, 5):
            headers = _headers(self.token)
            headers["Content-Type"] = content_type
            headers["Content-Length"] = str(size)
            try:
                with path.open("rb") as handle:
                    response = self.session.post(
                        upload_url,
                        params={"name": name},
                        headers=headers,
                        data=handle,
                        timeout=(30, 1800),
                    )
            except requests.RequestException as error:
                last_error = str(error)
                time.sleep(min(60, 5 * attempt))
                continue
            if response.status_code in (200, 201):
                asset = response.json()
                self._assets[release_id][name] = asset
                self.log(f"Uploaded {name} ({size:,} bytes)")
                return asset
            if response.status_code == 422:
                response.close()
                self.list_assets(release_id)
                existing = self._assets[release_id].get(name)
                if existing and int(existing.get("size") or -1) == size:
                    if not existing.get("digest") or existing.get("digest") == f"sha256:{digest}":
                        return existing
                raise StorageError(f"GitHub rejected asset {name}: HTTP 422")
            if response.status_code in (429, 500, 502, 503, 504) or response.status_code == 403:
                last_error = f"HTTP {response.status_code}: {response.text[:200]}"
                retry_after = response.headers.get("Retry-After")
                status = response.status_code
                response.close()
                try:
                    wait = float(retry_after) if retry_after else min(120, 5 * attempt)
                except ValueError:
                    wait = min(120, 5 * attempt)
                time.sleep(max(wait, 5))
                continue
            detail = response.text[:300]
            status = response.status_code
            response.close()
            raise StorageError(f"could not upload asset {name}: HTTP {status}: {detail}")
        raise StorageError(f"could not upload asset {name}: {last_error or 'no response'}")

    def close(self) -> None:
        self.session.close()
