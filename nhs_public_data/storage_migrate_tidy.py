"""Migrate existing big tidy files from GitHub into Release archives."""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable

from .storage_archive import tidy_archive_specs, write_tidy_tar_http
from .storage_client import GitHubReleaseClient
from .storage_core import (
    STORAGE_PROVIDER,
    _write_partial,
    asset_url,
    member_name,
    should_externalize,
)


def migrate_tidy_to_release(
    repository: str,
    token: str,
    commit: str,
    manifest_path: Path | str,
    bundle_path: Path | str,
    release_tag: str,
    output_path: Path | str,
    *,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Download existing big tidy parts from GitHub and upload release archives."""
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    bundle: dict[str, Any] = {}
    if Path(bundle_path).exists():
        bundle = json.loads(Path(bundle_path).read_text(encoding="utf-8"))
    entries = [
        entry
        for entry in manifest.get("dataset_files") or []
        if isinstance(entry, dict) and should_externalize(entry)
    ]
    datasets_by_area: dict[str, set[str]] = {}
    for item in bundle.get("datasets") or []:
        if isinstance(item, dict) and item.get("area"):
            if item.get("dataset"):
                datasets_by_area.setdefault(str(item["area"]), set()).add(str(item["dataset"]))
    specs = tidy_archive_specs(entries)
    log(f"Big tidy files: {len(entries)} in {len(specs)} archive(s)")
    client = GitHubReleaseClient(repository, token, log=log)
    release: dict[str, Any] | None = None
    base_url = f"https://raw.githubusercontent.com/{repository}/{commit}/"
    temp_dir = Path(tempfile.mkdtemp(prefix="nhs-tidy-"))
    assets_out: list[dict[str, Any]] = []
    dataset_out: list[dict[str, Any]] = []
    try:
        for number, spec in enumerate(specs, start=1):
            if release is None:
                release = client.ensure_release(release_tag)
            target = temp_dir / str(spec["name"])
            log(
                f"[{number}/{len(specs)}] {spec['name']}: "
                f"{spec['members_count']} file(s), {int(spec['bytes']) / 1e9:.2f} GB"
            )
            digest, size = write_tidy_tar_http(spec["members"], target, base_url)
            asset = client.upload_asset(
                release,
                target,
                name=str(spec["name"]),
                sha256=digest,
                content_type="application/x-tar",
            )
            url = asset.get("browser_download_url") or asset_url(repository, release_tag, str(spec["name"]))
            area = str(spec["area"])
            assets_out.append(
                {
                    "name": str(spec["name"]),
                    "kind": "tidy_archive",
                    "release_tag": release_tag,
                    "repository": repository,
                    "url": url,
                    "size": size,
                    "sha256": digest,
                    "members_count": spec["members_count"],
                    "bytes": spec["bytes"],
                    "rows": spec["rows"],
                    "source": spec["source"],
                    "area": area,
                    "datasets": sorted(datasets_by_area.get(area, set())),
                }
            )
            for entry in spec["members"]:
                dataset_out.append(
                    {
                        **entry,
                        "storage": {
                            "provider": STORAGE_PROVIDER,
                            "repository": repository,
                            "release_tag": release_tag,
                            "asset": str(spec["name"]),
                            "member": member_name(str(entry.get("path") or "")),
                            "url": url,
                            "archive_sha256": digest,
                            "archive_bytes": size,
                        },
                    }
                )
            target.unlink(missing_ok=True)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
        client.close()
    partial = {
        "version": 1,
        "provider": STORAGE_PROVIDER,
        "repository": repository,
        "release_tag": release_tag,
        "assets": assets_out,
        "dataset_files": dataset_out,
        "raw_originals": [],
    }
    _write_partial(output_path, partial)
    log(f"Wrote tidy storage index {output_path}: {len(assets_out)} asset(s), {len(dataset_out)} file(s)")
    return partial
