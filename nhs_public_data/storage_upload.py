"""Upload full raw originals and local large tidy parts to Releases."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable

from .storage_archive import tidy_archive_specs, write_tidy_tar_local
from .storage_client import GitHubReleaseClient
from .storage_core import (
    RAW_PART_MAX_BYTES,
    STORAGE_INDEX_NAME,
    STORAGE_PROVIDER,
    StorageError,
    asset_url,
    default_repository,
    default_token,
    load_storage_index,
    local_path_for,
    member_name,
    merge_storage_index,
    save_storage_index,
    should_externalize,
)


def upload_raw_original_from_stream(
    client: GitHubReleaseClient,
    release: dict[str, Any],
    repository: str,
    release_tag: str,
    expected_sha256: str,
    expected_bytes: int | None,
    stream_factory: Callable[[], Any],
    *,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Stream one raw original, split into <1.8 GB parts, upload and verify."""
    expected_sha256 = str(expected_sha256 or "")
    if not expected_sha256:
        raise StorageError("raw original needs an expected sha256")
    temp_dir = Path(tempfile.mkdtemp(prefix="nhs-raw-"))
    uploaded: list[dict[str, Any]] = []
    parts: list[dict[str, Any]] = []
    whole = hashlib.sha256()
    total = 0
    part_index = 0
    try:
        with stream_factory() as source:
            while True:
                part_path = temp_dir / f"part-{part_index:03d}"
                part_hash = hashlib.sha256()
                part_bytes = 0
                with part_path.open("wb") as target:
                    while part_bytes < RAW_PART_MAX_BYTES:
                        want = min(1 << 20, RAW_PART_MAX_BYTES - part_bytes)
                        block = source.read(want)
                        if not block:
                            break
                        target.write(block)
                        part_hash.update(block)
                        whole.update(block)
                        part_bytes += len(block)
                        total += len(block)
                if part_bytes == 0:
                    part_path.unlink(missing_ok=True)
                    break
                part_sha = part_hash.hexdigest()
                asset_name = f"raw-{expected_sha256[:24]}-part-{part_index:03d}"
                asset = client.upload_asset(
                    release,
                    part_path,
                    name=asset_name,
                    sha256=part_sha,
                    content_type="application/octet-stream",
                )
                part_path.unlink(missing_ok=True)
                uploaded.append(asset)
                parts.append(
                    {
                        "name": asset_name,
                        "url": asset.get("browser_download_url") or asset_url(repository, release_tag, asset_name),
                        "bytes": part_bytes,
                        "sha256": part_sha,
                    }
                )
                part_index += 1
                if part_bytes < RAW_PART_MAX_BYTES:
                    break
        whole_sha = whole.hexdigest()
        if expected_bytes is not None and int(expected_bytes) > 0 and total != int(expected_bytes):
            raise StorageError(f"raw original size mismatch: {total} != {expected_bytes}")
        if whole_sha != expected_sha256:
            raise StorageError(f"raw original sha256 mismatch: {whole_sha} != {expected_sha256}")
    except Exception:
        for asset in uploaded:
            try:
                client.delete_asset(int(asset["id"]))
            except Exception:
                pass
        raise
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    return {
        "provider": STORAGE_PROVIDER,
        "repository": repository,
        "release_tag": release_tag,
        "url": parts[0]["url"] if parts else "",
        "parts": parts,
        "sha256": whole_sha,
        "bytes": total,
    }


def store_large_tidy_local(
    out_dir: Path | str,
    release_tag: str,
    *,
    repository: str | None = None,
    token: str | None = None,
    threshold_mb: float = 50.0,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Upload local tidy parts at/above the guard (or from big source) and drop them."""
    out_dir = Path(out_dir)
    manifest_path = out_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    index_path = out_dir / STORAGE_INDEX_NAME
    index = load_storage_index(index_path)
    stored_paths = {str(item.get("path")) for item in index.get("dataset_files") or [] if isinstance(item, dict)}
    threshold = max(1, int(float(threshold_mb) * 1024 * 1024))
    candidates: list[dict[str, object]] = []
    for entry in manifest.get("dataset_files") or []:
        if not isinstance(entry, dict) or not entry.get("path"):
            continue
        path = str(entry["path"])
        if path in stored_paths:
            continue
        if not should_externalize(entry, threshold):
            continue
        if local_path_for(out_dir, path).exists():
            candidates.append(entry)
    if not candidates:
        log("No local large tidy parts need GitHub Releases storage.")
        return {"uploaded_archives": 0, "uploaded_files": 0}
    repo = repository or default_repository()
    client = GitHubReleaseClient(repo, token if token is not None else default_token(), log=log)
    specs = tidy_archive_specs(candidates)
    log(f"Uploading {len(candidates)} large tidy file(s) in {len(specs)} archive(s)")
    assets_out: list[dict[str, Any]] = []
    dataset_out: list[dict[str, Any]] = []
    temp_dir = Path(tempfile.mkdtemp(prefix="nhs-large-"))
    release: dict[str, Any] | None = None
    try:
        for spec in specs:
            if release is None:
                release = client.ensure_release(release_tag)
            target = temp_dir / str(spec["name"])
            digest, size = write_tidy_tar_local(spec["members"], out_dir, target)
            asset = client.upload_asset(
                release,
                target,
                name=str(spec["name"]),
                sha256=digest,
                content_type="application/x-tar",
            )
            url = asset.get("browser_download_url") or asset_url(repo, release_tag, str(spec["name"]))
            assets_out.append(
                {
                    "name": str(spec["name"]),
                    "kind": "tidy_archive",
                    "release_tag": release_tag,
                    "repository": repo,
                    "url": url,
                    "size": size,
                    "sha256": digest,
                    "members_count": spec["members_count"],
                    "bytes": spec["bytes"],
                    "rows": spec["rows"],
                    "source": spec["source"],
                    "area": spec["area"],
                }
            )
            for entry in spec["members"]:
                dataset_out.append(
                    {
                        **entry,
                        "storage": {
                            "provider": STORAGE_PROVIDER,
                            "repository": repo,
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
    merged = merge_storage_index(
        index,
        {"assets": assets_out, "dataset_files": dataset_out, "raw_originals": []},
        repository=repo,
    )
    save_storage_index(index_path, merged)
    for entry in dataset_out:
        local_path_for(out_dir, str(entry.get("path") or "")).unlink(missing_ok=True)
    log(
        f"Stored {len(dataset_out)} large tidy file(s) in {len(assets_out)} release archive(s); "
        "removed them from the local git tree"
    )
    return {"uploaded_archives": len(assets_out), "uploaded_files": len(dataset_out)}
