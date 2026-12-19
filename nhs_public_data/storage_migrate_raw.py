"""Copy raw originals from Actions artifacts into Release assets."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any, Callable

from .storage_client import GitHubReleaseClient
from .storage_core import (
    BIG_SOURCE,
    STORAGE_PROVIDER,
    _write_partial,
    raw_full_path,
    raw_full_path_map,
)
from .storage_remote import RemoteRangeFile, find_run_artifact, resolve_artifact_zip_url
from .storage_upload import upload_raw_original_from_stream


def migrate_raw_artifact(
    repository: str,
    token: str,
    run_id: str | int,
    artifact_name: str,
    manifest_path: Path | str,
    bundle_path: Path | str,
    release_tag: str,
    output_path: Path | str,
    *,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Copy raw originals from one Actions artifact into Release assets."""
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    bundle: dict[str, Any] = {}
    if Path(bundle_path).exists():
        bundle = json.loads(Path(bundle_path).read_text(encoding="utf-8"))
    raw_entries = [
        entry
        for entry in manifest.get("raw_files") or []
        if isinstance(entry, dict) and entry.get("source") == BIG_SOURCE
    ]
    by_sha = {str(entry.get("sha256")): entry for entry in raw_entries if entry.get("sha256")}
    by_url = {str(entry.get("url")): entry for entry in raw_entries if entry.get("url")}
    file_by_sha = {
        str(item.get("sha256")): item
        for item in (bundle.get("report") or {}).get("files") or []
        if isinstance(item, dict) and item.get("sha256")
    }
    paths_by_sha = raw_full_path_map(raw_entries)
    artifact = find_run_artifact(repository, token, run_id, artifact_name)
    zip_url, headers = resolve_artifact_zip_url(artifact, token)
    client = GitHubReleaseClient(repository, token, log=log)
    assets_out: list[dict[str, Any]] = []
    raw_out: list[dict[str, Any]] = []
    release: dict[str, Any] | None = None
    try:
        with zipfile.ZipFile(
            RemoteRangeFile(
                zip_url,
                headers=headers,
                url_refresh=lambda: resolve_artifact_zip_url(artifact, token),
            )
        ) as archive:
            names = set(archive.namelist())
            meta_names = sorted(name for name in names if name.endswith(".meta.json"))
            log(f"{artifact_name}: {len(meta_names)} cached raw original(s) in artifact")
            for number, meta_name in enumerate(meta_names, start=1):
                member = meta_name[: -len(".meta.json")]
                if member not in names:
                    continue
                try:
                    meta = json.loads(archive.read(meta_name).decode("utf-8"))
                except Exception as error:  # noqa: BLE001 - one bad sidecar must not stop the rest
                    log(f"{artifact_name}: skipped {meta_name}: {error}")
                    continue
                sha = str(meta.get("sha256") or "")
                url = str(meta.get("url") or "")
                raw_entry = by_sha.get(sha) or by_url.get(url)
                if raw_entry is None:
                    log(f"{artifact_name}: skipped {member}: not in manifest raw_files")
                    continue
                expected_sha = str(raw_entry.get("sha256") or sha)
                expected_bytes = int(raw_entry.get("bytes") or meta.get("bytes") or 0)
                if release is None:
                    release = client.ensure_release(release_tag)
                log(
                    f"{artifact_name} [{number}/{len(meta_names)}] "
                    f"{raw_entry.get('filename') or member} ({expected_bytes / 1e9:.2f} GB)"
                )
                storage = upload_raw_original_from_stream(
                    client,
                    release,
                    repository,
                    release_tag,
                    expected_sha,
                    expected_bytes,
                    lambda name=member, zf=archive: zf.open(name),
                    log=log,
                )
                file_info = file_by_sha.get(expected_sha) or {}
                path = paths_by_sha.get(expected_sha) or raw_full_path(raw_entry)
                entry = {
                    "source": BIG_SOURCE,
                    "area": raw_entry.get("area") or "",
                    "period": raw_entry.get("period") or "",
                    "dataset": file_info.get("dataset") or Path(str(raw_entry.get("filename") or "file")).stem,
                    "rows": int(file_info.get("rows") or 0),
                    "url": raw_entry.get("url"),
                    "filename": raw_entry.get("filename"),
                    "sha256": expected_sha,
                    "bytes": expected_bytes,
                    "fetched_at": raw_entry.get("fetched_at") or meta.get("fetched_at") or "",
                    "path": path,
                    "storage": storage,
                }
                raw_out.append(entry)
                for part in storage["parts"]:
                    assets_out.append(
                        {
                            "name": part["name"],
                            "kind": "raw_original_part",
                            "release_tag": release_tag,
                            "repository": repository,
                            "url": part["url"],
                            "size": part["bytes"],
                            "sha256": part["sha256"],
                            "source": BIG_SOURCE,
                            "area": entry["area"],
                            "period": entry["period"],
                            "dataset": entry["dataset"],
                            "rows": entry["rows"],
                            "filename": entry["filename"],
                            "original_sha256": expected_sha,
                            "original_bytes": expected_bytes,
                        }
                    )
    finally:
        client.close()
    partial = {
        "version": 1,
        "provider": STORAGE_PROVIDER,
        "repository": repository,
        "release_tag": release_tag,
        "assets": assets_out,
        "dataset_files": [],
        "raw_originals": raw_out,
    }
    _write_partial(output_path, partial)
    log(f"Wrote raw storage index {output_path}: {len(raw_out)} original(s), {len(assets_out)} part(s)")
    return partial
