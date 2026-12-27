"""Store one big-file chunk's tidy parts and raw originals in Releases."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable

from .storage_archive import tidy_archive_specs, write_tidy_tar_local
from .storage_client import GitHubReleaseClient
from .storage_core import (
    BIG_SOURCE,
    STORAGE_INDEX_NAME,
    STORAGE_PROVIDER,
    _write_partial,
    asset_url,
    default_repository,
    default_storage_index,
    default_token,
    load_storage_index,
    local_path_for,
    member_name,
    raw_full_path,
    raw_full_path_map,
)
from .storage_upload import upload_raw_original_from_stream


def _scan_cache(cache_dir: Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    by_sha: dict[str, list[dict[str, Any]]] = {}
    by_url: dict[str, list[dict[str, Any]]] = {}
    if not cache_dir.exists():
        return by_sha, by_url
    for meta_path in cache_dir.rglob("*.meta.json"):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        target = meta_path.with_name(meta_path.name[: -len(".meta.json")])
        if not target.exists():
            continue
        info = {"path": target, "meta": meta}
        sha = str(meta.get("sha256") or "")
        url = str(meta.get("url") or "")
        if sha:
            by_sha.setdefault(sha, []).append(info)
        if url:
            by_url.setdefault(url, []).append(info)
    return by_sha, by_url


def store_chunk_outputs(
    out_dir: Path | str,
    cache_dir: Path | str,
    release_tag: str,
    storage_index_path: Path | str | None = None,
    *,
    repository: str | None = None,
    token: str | None = None,
    chunk_index: int | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Upload one big-file chunk's tidy parts and raw originals to Releases.

    Rewrites chunk.json with storage URLs and writes storage_chunk.json for the
    merge job.  Big binaries never need to enter git or workflow artifacts.
    """
    out_dir = Path(out_dir)
    chunk_path = out_dir / "chunk.json"
    if not chunk_path.exists():
        log("chunk.json not found; nothing to store from this chunk.")
        return {"uploaded_archives": 0, "uploaded_raw": 0}
    chunk = json.loads(chunk_path.read_text(encoding="utf-8"))
    existing = load_storage_index(storage_index_path) if storage_index_path else default_storage_index()
    repo = repository or default_repository()
    client = GitHubReleaseClient(repo, token if token is not None else default_token(), log=log)
    release: dict[str, Any] | None = None
    assets_out: list[dict[str, Any]] = []
    dataset_out: list[dict[str, Any]] = []
    raw_out: list[dict[str, Any]] = []
    temp_dir = Path(tempfile.mkdtemp(prefix="nhs-chunk-"))
    try:
        candidates = [
            entry
            for entry in chunk.get("dataset_files") or []
            if isinstance(entry, dict)
            and entry.get("path")
            and local_path_for(out_dir, str(entry["path"])).exists()
        ]
        match = re.search(r"(\d+)$", release_tag or "")
        token = match.group(1)[-12:] if match else hashlib.sha1((release_tag or "").encode("utf-8")).hexdigest()[:8]
        member_suffix = (
            f"-chunk-{chunk_index}-{token}" if chunk_index is not None else f"-run-{token}"
        )
        used_new_paths: set[str] = set()
        for entry in candidates:
            old_path = str(entry.get("path") or "")
            old_local = local_path_for(out_dir, old_path)
            path_obj = Path(old_path)
            candidate_name = f"{path_obj.stem}{member_suffix}{path_obj.suffix}"
            new_path = str(path_obj.with_name(candidate_name))
            n = 1
            while new_path in used_new_paths or (
                local_path_for(out_dir, new_path) != old_local
                and local_path_for(out_dir, new_path).exists()
            ):
                candidate_name = f"{path_obj.stem}{member_suffix}-{n}{path_obj.suffix}"
                new_path = str(path_obj.with_name(candidate_name))
                n += 1
            used_new_paths.add(new_path)
            if new_path != old_path:
                target_local = local_path_for(out_dir, new_path)
                target_local.parent.mkdir(parents=True, exist_ok=True)
                old_local.replace(target_local)
                entry["path"] = new_path
        specs = tidy_archive_specs(candidates)
        if chunk_index is not None:
            if chunk_index < 0:
                raise ValueError("chunk_index must be zero or greater")
            for spec in specs:
                archive_path = Path(str(spec["name"]))
                spec["name"] = f"{archive_path.stem}-chunk-{chunk_index}{archive_path.suffix}"
        log(f"Tidy files to store: {len(candidates)} in {len(specs)} archive(s)")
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
        storage_by_path = {str(item.get("path")): item.get("storage") for item in dataset_out}
        for entry in chunk.get("dataset_files") or []:
            if isinstance(entry, dict) and str(entry.get("path")) in storage_by_path:
                entry["storage"] = copy.deepcopy(storage_by_path[str(entry.get("path"))])

        cache_by_sha, cache_by_url = _scan_cache(Path(cache_dir))
        file_by_sha = {
            str(item.get("sha256")): item
            for item in ((chunk.get("source_report") or {}).get("files") or [])
            if isinstance(item, dict) and item.get("sha256")
        }
        existing_raw = {
            str(item.get("sha256")): item
            for item in existing.get("raw_originals") or []
            if isinstance(item, dict) and item.get("sha256")
        }
        used_paths = {
            str(item.get("path")): str(item.get("sha256") or "")
            for item in existing.get("raw_originals") or []
            if isinstance(item, dict) and item.get("path")
        }
        raw_entries = [
            entry
            for entry in chunk.get("raw_files") or []
            if isinstance(entry, dict) and entry.get("source") == BIG_SOURCE
        ]
        paths_by_sha = raw_full_path_map(raw_entries)
        for raw_entry in raw_entries:
            sha = str(raw_entry.get("sha256") or "")
            if not sha:
                continue
            prior = existing_raw.get(sha)
            storage: dict[str, Any] | None = None
            if prior and isinstance(prior.get("storage"), dict) and prior["storage"].get("parts"):
                storage = copy.deepcopy(prior["storage"])
            else:
                matches = cache_by_sha.get(sha) or cache_by_url.get(str(raw_entry.get("url") or "")) or []
                expected_bytes = int(raw_entry.get("bytes") or 0)
                cache_match = None
                for item in matches:
                    if item["path"].exists() and (
                        not expected_bytes or item["path"].stat().st_size == expected_bytes
                    ):
                        cache_match = item
                        break
                if cache_match is None and matches:
                    cache_match = next((item for item in matches if item["path"].exists()), None)
                if cache_match is None:
                    log(f"No cached original for {raw_entry.get('filename')}; keeping sample only")
                    continue
                if release is None:
                    release = client.ensure_release(release_tag)
                log(f"Uploading raw original {raw_entry.get('filename')} ({expected_bytes / 1e9:.2f} GB)")
                cache_path = cache_match["path"]
                storage = upload_raw_original_from_stream(
                    client,
                    release,
                    repo,
                    release_tag,
                    sha,
                    expected_bytes or None,
                    lambda p=cache_path: p.open("rb"),
                    log=log,
                )
                for part in storage["parts"]:
                    assets_out.append(
                        {
                            "name": part["name"],
                            "kind": "raw_original_part",
                            "release_tag": release_tag,
                            "repository": repo,
                            "url": part["url"],
                            "size": part["bytes"],
                            "sha256": part["sha256"],
                            "source": BIG_SOURCE,
                            "area": raw_entry.get("area") or "",
                            "period": raw_entry.get("period") or "",
                            "dataset": (file_by_sha.get(sha) or {}).get("dataset") or "",
                            "filename": raw_entry.get("filename") or "",
                            "original_sha256": sha,
                            "original_bytes": expected_bytes,
                        }
                    )
            raw_entry["storage"] = storage
            full_path = paths_by_sha.get(sha) or raw_full_path(raw_entry)
            if full_path in used_paths and used_paths[full_path] != sha:
                base = Path(full_path)
                full_path = str(base.with_name(f"{base.stem}-{sha[:8]}{base.suffix}"))
            used_paths[full_path] = sha
            raw_entry["full_original_path"] = full_path
            raw_entry["full_original_available"] = True
            file_info = file_by_sha.get(sha) or {}
            entry = {
                "source": BIG_SOURCE,
                "area": raw_entry.get("area") or "",
                "period": raw_entry.get("period") or "",
                "dataset": file_info.get("dataset") or Path(str(raw_entry.get("filename") or "file")).stem,
                "rows": int(file_info.get("rows") or 0),
                "url": raw_entry.get("url"),
                "filename": raw_entry.get("filename"),
                "sha256": sha,
                "bytes": int(raw_entry.get("bytes") or 0),
                "fetched_at": raw_entry.get("fetched_at") or "",
                "path": full_path,
                "storage": storage,
            }
            raw_out.append(entry)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
        client.close()
    chunk_path.write_text(json.dumps(chunk, indent=1), encoding="utf-8")
    partial = {
        "version": 1,
        "provider": STORAGE_PROVIDER,
        "repository": repo,
        "release_tag": release_tag,
        "assets": assets_out,
        "dataset_files": dataset_out,
        "raw_originals": raw_out,
    }
    _write_partial(out_dir / "storage_chunk.json", partial)
    log(
        f"Chunk storage: {len(dataset_out)} tidy file(s), {len(raw_out)} raw original(s), "
        f"{len(assets_out)} new asset(s)"
    )
    return {
        "uploaded_archives": len({item["storage"]["asset"] for item in dataset_out}),
        "uploaded_raw": len(raw_out),
    }
