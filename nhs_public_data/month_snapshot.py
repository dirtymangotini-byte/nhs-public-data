"""Build and restore complete monthly download snapshots in GitHub Releases.

A month release ``month-YYYY-MM`` is self-contained:

* ``monthly_index.json`` lists every asset, its release tag, size and SHA-256.
* ``manifest.json``, ``bigfiles_storage.json``, ``report.json``, ``report.md``
  and ``state.json`` are top-level metadata assets.
* Snapshot tar archives hold all small repository data files (small tidy parts,
  small raw files, reference files, base snapshot, bundle, queue and sidecars),
  split below the archive size limit.
* Big tidy archives and raw original parts are copied from the existing
  big-file releases into the month release, keeping their names and checksums.

If a month needs more than 1,000 assets, extra releases
``month-YYYY-MM-part-2``, ``month-YYYY-MM-part-3``, ... hold the overflow.  The
primary release always carries ``monthly_index.json``, which names the release
tag for every asset.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import tarfile
import tempfile
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

import requests

from .http import USER_AGENT, sha256_file, utc_now
from .storage_client import GitHubReleaseClient
from .storage_core import (
    API_URL,
    STORAGE_INDEX_NAME,
    StorageError,
    _headers,
    apply_storage_metadata,
    asset_url,
    default_repository,
    default_token,
    load_storage_index,
    member_name,
    save_storage_index,
    storage_summary,
)
from .storage_fetch import fetch_bigfiles
from .storage_remote import _download_stream_to_file, _file_matches

MONTH_INDEX_NAME = "monthly_index.json"
MONTH_TAG_PREFIX = "month-"
MONTH_MAX_ASSETS_PER_RELEASE = 1000
MONTH_MAX_ASSET_BYTES = 2 * 1024**3
MONTH_ARCHIVE_MAX_BYTES = 1_500_000_000
MONTH_METADATA_FILES = (
    ("manifest.json", "manifest"),
    (STORAGE_INDEX_NAME, "storage_index"),
    ("report.json", "report"),
    ("report.md", "report_markdown"),
    ("state.json", "state"),
)
MONTH_REQUIRED_METADATA = ("manifest.json", STORAGE_INDEX_NAME, "report.json")
SNAPSHOT_MEMBER_EXCLUDES = {
    MONTH_INDEX_NAME,
    "manifest.json",
    STORAGE_INDEX_NAME,
    "report.json",
    "report.md",
    "state.json",
}
_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def snapshot_data_fingerprint(out_dir: Path | str) -> str:
    """Stable fingerprint of the data content packaged in a month release.

    It ignores run dates and rewritten storage URLs, so a repeat check with no
    new data gives the same value, while a new tidy part, raw file or big asset
    changes it.
    """
    root = Path(out_dir)
    manifest: dict[str, Any] = {}
    manifest_path = root / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            manifest = {}
    storage_index: dict[str, Any] = {}
    index_path = root / STORAGE_INDEX_NAME
    if index_path.is_file():
        try:
            loaded = load_storage_index(index_path)
            storage_index = loaded if isinstance(loaded, dict) else {}
        except (StorageError, OSError):
            storage_index = {}
    dataset_files = sorted(
        (
            str(item.get("path") or ""),
            str(item.get("source") or ""),
            str(item.get("area") or ""),
            int(item.get("rows") or 0),
            int(item.get("bytes") or 0),
            str(item.get("sha256") or ""),
        )
        for item in manifest.get("dataset_files") or []
        if isinstance(item, dict)
    )
    raw_files = sorted(
        (
            str(item.get("raw_path") or item.get("path") or ""),
            str(item.get("url") or ""),
            str(item.get("sha256") or ""),
            int(item.get("bytes") or 0),
            str(item.get("kind") or ""),
        )
        for item in manifest.get("raw_files") or []
        if isinstance(item, dict)
    )
    assets = sorted(
        (
            str(item.get("name") or ""),
            int(item.get("size") or 0),
            str(item.get("sha256") or ""),
        )
        for item in storage_index.get("assets") or []
        if isinstance(item, dict)
    )
    raw_originals = sorted(
        (
            str(item.get("path") or ""),
            str(item.get("url") or ""),
            str(item.get("sha256") or ""),
            int(item.get("bytes") or 0),
            str(item.get("filename") or ""),
        )
        for item in storage_index.get("raw_originals") or []
        if isinstance(item, dict)
    )
    payload = {
        "dataset_sha256": str(manifest.get("dataset_sha256") or ""),
        "dataset_files": dataset_files,
        "raw_files": raw_files,
        "assets": assets,
        "raw_originals": raw_originals,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_month(month: str) -> str:
    text = str(month or "").strip()
    if not _MONTH_RE.match(text):
        raise StorageError(f"month must be YYYY-MM, got {month!r}")
    return text


def month_release_tag(month: str, part: int = 1) -> str:
    month = validate_month(month)
    if part <= 1:
        return f"{MONTH_TAG_PREFIX}{month}"
    return f"{MONTH_TAG_PREFIX}{month}-part-{part}"


def month_download_command(month: str) -> str:
    return f"python -m nhs_public_data.fetch_month --month {validate_month(month)} --out-dir data"


def _release_title(month: str, part: int, updated_at: str | None = None) -> str:
    suffix = "" if part <= 1 else f" (part {part})"
    stamp = f" - updated {updated_at[:10]}" if updated_at else ""
    return f"NHS public data monthly snapshot {month}{suffix}{stamp}"


def _release_body(month: str, part: int, updated_at: str | None = None) -> str:
    stamp = f" Last refreshed: {updated_at}." if updated_at else ""
    if part <= 1:
        return (
            f"Complete snapshot for {month}.{stamp} Download everything and rebuild the local layout with: "
            f"{month_download_command(month)}. See {MONTH_INDEX_NAME} for asset sizes, release parts and SHA-256 checksums."
        )
    return (
        f"Overflow assets (part {part}) for the {month} monthly snapshot.{stamp} "
        f"The primary release {month_release_tag(month)} holds {MONTH_INDEX_NAME}; download the month with "
        f"{month_download_command(month)}."
    )


def rewrite_storage_index_for_month(
    index: dict[str, Any],
    asset_tags: dict[str, str],
    repository: str,
    *,
    url_builder: Callable[[str, str], str] | None = None,
    month: str | None = None,
) -> dict[str, Any]:
    """Point every storage URL and release tag in the index at month assets."""
    builder = url_builder or (lambda tag, name: asset_url(repository, tag, name))
    result = copy.deepcopy(index)
    result["repository"] = repository
    result["assets"] = result.get("assets") or []
    result["dataset_files"] = result.get("dataset_files") or []
    result["raw_originals"] = result.get("raw_originals") or []

    def resolve_tag(name: str, fallback: str = "") -> str:
        return str(asset_tags.get(name) or fallback or "")

    for asset in result["assets"]:
        if not isinstance(asset, dict) or not asset.get("name"):
            continue
        name = str(asset["name"])
        tag = resolve_tag(name, str(asset.get("release_tag") or ""))
        if not tag:
            raise StorageError(f"no month release tag for asset {name}")
        asset["repository"] = repository
        asset["release_tag"] = tag
        asset["url"] = builder(tag, name)

    for entry in result["dataset_files"]:
        if not isinstance(entry, dict):
            continue
        storage = entry.get("storage")
        if not isinstance(storage, dict) or not storage.get("asset"):
            continue
        name = str(storage["asset"])
        tag = resolve_tag(name, str(storage.get("release_tag") or ""))
        if not tag:
            raise StorageError(f"no month release tag for tidy archive {name}")
        storage["repository"] = repository
        storage["release_tag"] = tag
        storage["url"] = builder(tag, name)
        entry["storage"] = storage

    for entry in result["raw_originals"]:
        if not isinstance(entry, dict):
            continue
        storage = entry.get("storage")
        if not isinstance(storage, dict):
            continue
        parts = storage.get("parts") or []
        for part in parts:
            if not isinstance(part, dict) or not part.get("name"):
                continue
            name = str(part["name"])
            tag = resolve_tag(name, str(part.get("release_tag") or storage.get("release_tag") or ""))
            if not tag:
                raise StorageError(f"no month release tag for raw part {name}")
            part["release_tag"] = tag
            part["url"] = builder(tag, name)
        if parts:
            storage["release_tag"] = str(parts[0].get("release_tag") or storage.get("release_tag") or "")
            storage["url"] = str(parts[0].get("url") or storage.get("url") or "")
        storage["repository"] = repository
        entry["storage"] = storage

    if month:
        result["download_command"] = month_download_command(month)
        result["month_snapshot"] = {
            "month": validate_month(month),
            "release_tag": month_release_tag(month),
            "index_asset": MONTH_INDEX_NAME,
        }
    return result


def _validate_storage_index_for_month(index: dict[str, Any]) -> None:
    assets = [item for item in index.get("assets") or [] if isinstance(item, dict)]
    names = {str(item.get("name") or "") for item in assets}
    referenced: set[str] = set()
    for entry in index.get("dataset_files") or []:
        if isinstance(entry, dict):
            storage = entry.get("storage") or {}
            if isinstance(storage, dict) and storage.get("asset"):
                referenced.add(str(storage["asset"]))
    for entry in index.get("raw_originals") or []:
        if isinstance(entry, dict):
            storage = entry.get("storage") or {}
            if isinstance(storage, dict):
                for part in storage.get("parts") or []:
                    if isinstance(part, dict) and part.get("name"):
                        referenced.add(str(part["name"]))
    missing = sorted(referenced - names)
    if missing:
        raise StorageError(f"storage index references assets that are not listed: {missing[:5]}")
    unreferenced = sorted(names - referenced)
    if unreferenced:
        raise StorageError(
            "storage index lists assets that are not referenced by tidy/raw entries "
            f"(cannot restore them into a layout): {unreferenced[:5]}"
        )
    # Every stored tidy file must have its own tar member path, and every tidy
    # archive must match the entries that point at it. Outside verifiers read
    # the published archives by member path, so duplicate member names would
    # hide files even when the storage index lists them.
    seen_members: dict[str, str] = {}
    duplicate_members: list[str] = []
    member_path_mismatch: list[str] = []
    tidy_refs: dict[str, list[int]] = {}
    for entry in index.get("dataset_files") or []:
        if not isinstance(entry, dict):
            continue
        storage = entry.get("storage") or {}
        if not isinstance(storage, dict):
            continue
        asset = str(storage.get("asset") or "")
        if not asset:
            continue
        member = str(storage.get("member") or "")
        path = str(entry.get("path") or "")
        if member:
            if member in seen_members:
                duplicate_members.append(member)
            else:
                seen_members[member] = asset
            if path and member != member_name(path):
                member_path_mismatch.append(f"{path} -> {member}")
        ref = tidy_refs.setdefault(asset, [0, 0, 0])
        ref[0] += 1
        ref[1] += int(entry.get("bytes") or 0)
        ref[2] += int(entry.get("rows") or 0)
    if duplicate_members:
        raise StorageError(
            "storage index has duplicate archive member paths: "
            + ", ".join(sorted(set(duplicate_members))[:5])
        )
    if member_path_mismatch:
        raise StorageError(
            "storage index archive member does not match its dataset path: "
            + "; ".join(member_path_mismatch[:5])
        )
    for item in assets:
        name = str(item.get("name") or "")
        if not name or "/" in name or name in (MONTH_INDEX_NAME, *SNAPSHOT_MEMBER_EXCLUDES):
            raise StorageError(f"unsupported big asset name in storage index: {name!r}")
        size = int(item.get("size") or 0)
        if size >= MONTH_MAX_ASSET_BYTES:
            raise StorageError(
                f"big asset {name} is {size} bytes, over the GitHub Release asset limit "
                f"({MONTH_MAX_ASSET_BYTES} bytes); split it into parts before building the month"
            )
        if not item.get("sha256"):
            raise StorageError(f"big asset {name} has no sha256 in the storage index")
        if str(item.get("kind") or "") == "tidy_archive":
            ref = tidy_refs.get(name) or [0, 0, 0]
            expected = (
                int(item.get("members_count") or 0),
                int(item.get("bytes") or 0),
                int(item.get("rows") or 0),
            )
            if expected != tuple(ref):
                raise StorageError(
                    f"tidy archive {name} metadata {expected} does not match its "
                    f"{ref[0]} index entries ({ref[1]} bytes, {ref[2]} rows)"
                )


def _staged_snapshot_files(out_dir: Path, storage_index: dict[str, Any]) -> list[dict[str, Any]]:
    excluded: set[str] = set(SNAPSHOT_MEMBER_EXCLUDES)
    for entry in storage_index.get("dataset_files") or []:
        if isinstance(entry, dict) and (entry.get("storage") or {}).get("asset") and entry.get("path"):
            excluded.add(member_name(str(entry["path"])))
    for entry in storage_index.get("raw_originals") or []:
        if isinstance(entry, dict) and entry.get("path") and (entry.get("storage") or {}).get("parts"):
            excluded.add(member_name(str(entry["path"])))
    items: list[dict[str, Any]] = []
    root = out_dir.resolve()
    for current, dirs, files in os.walk(out_dir):
        dirs[:] = sorted(
            name for name in dirs if name not in (".git", ".bigfiles-tmp", ".month-tmp")
        )
        for filename in sorted(files):
            if filename.endswith(".download"):
                continue
            path = Path(current) / filename
            if path.is_symlink() or not path.is_file():
                continue
            rel = path.resolve().relative_to(root).as_posix()
            if rel in excluded or rel.startswith(".month-tmp/") or rel.startswith(".bigfiles-tmp/"):
                continue
            items.append({"path": rel, "source": path, "bytes": path.stat().st_size})
    items.sort(key=lambda item: str(item["path"]))
    return items


def _file_tar_estimate(size: int, name: str = "file") -> int:
    info = tarfile.TarInfo(name)
    info.size = int(size)
    info.mode = 0o644
    info.mtime = 0
    info.uid = 0
    info.gid = 0
    info.uname = ""
    info.gname = ""
    header = len(info.tobuf(tarfile.PAX_FORMAT))
    return header + ((int(size) + 511) // 512) * 512


def _partition_snapshot_files(
    items: list[dict[str, Any]],
    archive_max_bytes: int,
) -> list[list[dict[str, Any]]]:
    limit = max(1, int(archive_max_bytes))
    # tarfile pads each archive to a 10 KiB record; reserve that plus the end blocks.
    overhead = 10 * 1024 + 1024
    if limit <= overhead:
        raise StorageError("month archive size limit is too small")
    chunks: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_size = overhead
    for item in items:
        estimate = _file_tar_estimate(int(item["bytes"]), str(item["path"]))
        if overhead + estimate > limit:
            raise StorageError(
                f"small file {item['path']} ({item['bytes']} bytes) is too large to fit in one "
                f"month snapshot archive of {limit} bytes; store it as a big release asset first"
            )
        if current and current_size + estimate > limit:
            chunks.append(current)
            current = []
            current_size = overhead
        current.append(item)
        current_size += estimate
    if current:
        chunks.append(current)
    return chunks


def _write_snapshot_archives(
    out_dir: Path,
    month: str,
    items: list[dict[str, Any]],
    stage_dir: Path,
    *,
    archive_max_bytes: int,
    log: Callable[[str], None],
) -> tuple[list[dict[str, Any]], int]:
    chunks = _partition_snapshot_files(items, archive_max_bytes)
    archives: list[dict[str, Any]] = []
    for index, chunk in enumerate(chunks):
        name = f"snapshot-{month}-{index:03d}.tar"
        target = stage_dir / name
        members: list[dict[str, Any]] = []
        with tarfile.open(target, "w", format=tarfile.PAX_FORMAT) as tar:
            for item in chunk:
                source = item["source"]
                rel = str(item["path"])
                size = source.stat().st_size
                digest = sha256_file(source)
                info = tar.gettarinfo(str(source), arcname=rel)
                info.size = size
                info.mode = 0o644
                info.mtime = 0
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                with source.open("rb") as handle:
                    tar.addfile(info, handle)
                members.append({"path": rel, "bytes": size, "sha256": digest})
        actual_size = target.stat().st_size
        if actual_size > archive_max_bytes:
            raise StorageError(
                f"snapshot archive {name} is {actual_size} bytes, over the configured limit "
                f"of {archive_max_bytes} bytes"
            )
        archives.append(
            {
                "name": name,
                "kind": "snapshot_archive",
                "path": target,
                "sha256": sha256_file(target),
                "bytes": actual_size,
                "members": members,
            }
        )
        log(f"Staged snapshot archive {name} ({actual_size:,} bytes, {len(members)} file(s))")
    return archives, len(items)


def _partition_month_assets(
    descriptors: list[dict[str, Any]],
    month: str,
    *,
    max_assets_per_release: int,
) -> list[list[dict[str, Any]]]:
    """Group descriptors into release bins, reserving one asset for the index."""
    max_assets = int(max_assets_per_release)
    if max_assets < 2:
        raise StorageError("max_assets_per_release must be at least 2")
    bins: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    capacity = max_assets - 1
    for descriptor in descriptors:
        if len(current) >= capacity:
            bins.append(current)
            current = []
            capacity = max_assets
        current.append(descriptor)
    if current or not bins:
        bins.append(current)
    for index, group in enumerate(bins):
        tag = month_release_tag(month, index + 1)
        for descriptor in group:
            descriptor["release_tag"] = tag
    return bins


def _target_asset_matches(
    existing: dict[str, Any] | None,
    size: int,
    sha256: str,
) -> bool:
    if not existing:
        return False
    if int(existing.get("size") or -1) != int(size):
        return False
    digest = str(existing.get("digest") or "")
    return not digest or digest == f"sha256:{sha256}"


def _release_has_index(client: GitHubReleaseClient, release: dict[str, Any]) -> bool:
    assets = client.list_assets(int(release["id"]))
    return any(str(item.get("name") or "") == MONTH_INDEX_NAME for item in assets)


def _discover_month_tags(
    client: GitHubReleaseClient,
    month: str,
    primary_release: dict[str, Any] | None,
) -> set[str]:
    tags: set[str] = set()
    if primary_release is not None:
        tags.add(month_release_tag(month))
    part = 2
    while part <= 1000:
        tag = month_release_tag(month, part)
        release = client.find_release(tag)
        if release is None:
            break
        tags.add(tag)
        part += 1
    return tags


def _preflight_big_sources(
    client: GitHubReleaseClient,
    big_descriptors: list[dict[str, Any]],
    *,
    log: Callable[[str], None],
) -> None:
    """Check source release asset metadata before changing the month release."""
    if not big_descriptors:
        return
    assets_by_tag: dict[str, dict[str, dict[str, Any]]] = {}
    for tag in sorted({str(item.get("source_release_tag") or "") for item in big_descriptors}):
        if not tag:
            raise StorageError("big asset descriptor has no source release tag")
        release = client.find_release(tag)
        if release is None:
            raise StorageError(f"source release {tag} was not found")
        assets_by_tag[tag] = {
            str(asset.get("name") or ""): asset
            for asset in client.list_assets(int(release["id"]))
            if isinstance(asset, dict)
        }
    problems: list[str] = []
    for descriptor in big_descriptors:
        name = str(descriptor.get("name") or "")
        tag = str(descriptor.get("source_release_tag") or "")
        asset = assets_by_tag.get(tag, {}).get(name)
        if asset is None:
            problems.append(f"{tag}/{name} is missing")
            continue
        expected_bytes = int(descriptor.get("bytes") or 0)
        actual_bytes = int(asset.get("size") or -1)
        if expected_bytes and actual_bytes != expected_bytes:
            problems.append(
                f"{tag}/{name} size {actual_bytes} != {expected_bytes} from {STORAGE_INDEX_NAME}"
            )
        expected_sha = str(descriptor.get("sha256") or "")
        digest = str(asset.get("digest") or "")
        if expected_sha and digest and digest != f"sha256:{expected_sha}":
            problems.append(
                f"{tag}/{name} sha256 {digest} != sha256:{expected_sha} from {STORAGE_INDEX_NAME}"
            )
    if problems:
        extra = f" (+{len(problems) - 8} more)" if len(problems) > 8 else ""
        raise StorageError(
            "source release assets do not match storage index before month update: "
            + "; ".join(problems[:8])
            + extra
        )
    log(f"Verified {len(big_descriptors)} big asset source(s) against {STORAGE_INDEX_NAME}")


def build_month_snapshot(
    out_dir: Path | str,
    month: str | None = None,
    *,
    repository: str | None = None,
    token: str | None = None,
    api_url: str = API_URL,
    if_missing: bool = False,
    replace: bool = False,
    log: Callable[[str], None] = print,
    timeout: int = 600,
    attempts: int = 4,
    archive_max_bytes: int = MONTH_ARCHIVE_MAX_BYTES,
    max_assets_per_release: int = MONTH_MAX_ASSETS_PER_RELEASE,
    client: GitHubReleaseClient | None = None,
) -> dict[str, Any]:
    """Create or update the complete monthly snapshot release for ``month``."""
    month = validate_month(month or utc_now()[:7])
    out_dir = Path(out_dir)
    repository = repository or default_repository()
    primary_tag = month_release_tag(month)
    if not out_dir.is_dir():
        raise StorageError(f"snapshot output folder not found: {out_dir}")
    active_client = client or GitHubReleaseClient(
        repository,
        token if token is not None else default_token(),
        api_url=api_url,
        log=log,
    )
    close_client = client is None
    try:
        existing = active_client.find_release(primary_tag)
        existing_has_index = bool(existing and _release_has_index(active_client, existing))
        if existing and if_missing and existing_has_index:
            log(f"Month release {primary_tag} already exists with {MONTH_INDEX_NAME}; skipping")
            return {
                "month": month,
                "release_tag": primary_tag,
                "release_tags": [primary_tag],
                "assets": 0,
                "bytes": 0,
                "skipped": True,
            }
        if existing and existing_has_index and not replace:
            raise StorageError(
                f"month release {primary_tag} already exists; use --replace to rebuild it "
                "or --if-missing to skip it"
            )
        old_tags = _discover_month_tags(active_client, month, existing) if replace else set()
        built_at = utc_now()
        data_fingerprint = snapshot_data_fingerprint(out_dir)

        manifest_path = out_dir / "manifest.json"
        report_path = out_dir / "report.json"
        for required in MONTH_REQUIRED_METADATA:
            if not (out_dir / required).is_file():
                raise StorageError(f"required monthly snapshot input is missing: {out_dir / required}")
        storage_index = load_storage_index(out_dir / STORAGE_INDEX_NAME)
        _validate_storage_index_for_month(storage_index)

        metadata_inputs: list[tuple[str, str, Path]] = []
        for name, kind in MONTH_METADATA_FILES:
            path = out_dir / name
            if path.is_file():
                metadata_inputs.append((name, kind, path))
        present_metadata = {name for name, _, _ in metadata_inputs}
        missing_required = [name for name in MONTH_REQUIRED_METADATA if name not in present_metadata]
        if missing_required:
            raise StorageError(f"required monthly metadata is missing: {missing_required}")

        stage_dir = Path(tempfile.mkdtemp(prefix=f"nhs-month-{month}-"))
        session = requests.Session()
        session.headers.update({"User-Agent": USER_AGENT})
        try:
            snapshot_items = _staged_snapshot_files(out_dir, storage_index)
            snapshot_descriptors, snapshot_file_count = _write_snapshot_archives(
                out_dir,
                month,
                snapshot_items,
                stage_dir,
                archive_max_bytes=archive_max_bytes,
                log=log,
            )
            big_descriptors: list[dict[str, Any]] = []
            for asset in storage_index.get("assets") or []:
                if not isinstance(asset, dict) or not asset.get("name"):
                    continue
                name = str(asset["name"])
                source_tag = str(asset.get("release_tag") or "")
                source_url = str(asset.get("url") or asset_url(repository, source_tag, name))
                big_descriptors.append(
                    {
                        "name": name,
                        "kind": str(asset.get("kind") or "big_asset"),
                        "source_release_tag": source_tag,
                        "source_url": source_url,
                        "sha256": str(asset.get("sha256") or ""),
                        "bytes": int(asset.get("size") or 0),
                    }
                )
            _preflight_big_sources(active_client, big_descriptors, log=log)
            metadata_placeholders = [
                {"name": name, "kind": kind, "sha256": "", "bytes": 0}
                for name, kind, _ in metadata_inputs
            ]
            all_descriptors = [*snapshot_descriptors, *metadata_placeholders, *big_descriptors]
            names = [str(item["name"]) for item in all_descriptors]
            if len(names) != len(set(names)):
                raise StorageError("duplicate asset names in the monthly snapshot plan")
            for item in all_descriptors:
                if item["name"] in (MONTH_INDEX_NAME,):
                    raise StorageError(f"reserved asset name collision: {item['name']}")
            bins = _partition_month_assets(
                all_descriptors,
                month,
                max_assets_per_release=max_assets_per_release,
            )
            release_tags = [month_release_tag(month, index + 1) for index in range(len(bins))]
            asset_tags = {str(item["name"]): str(item["release_tag"]) for item in big_descriptors}

            # Rewrite storage index and metadata to point at the month release.
            month_index = rewrite_storage_index_for_month(
                storage_index,
                asset_tags,
                repository,
                month=month,
            )
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            apply_storage_metadata(report, manifest, month_index)
            metadata_by_name: dict[str, dict[str, Any]] = {}
            for name, kind, source_path in metadata_inputs:
                if name == STORAGE_INDEX_NAME:
                    target = stage_dir / name
                    target.write_text(json.dumps(month_index, indent=1), encoding="utf-8")
                elif name == "manifest.json":
                    target = stage_dir / name
                    target.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
                elif name == "report.json":
                    target = stage_dir / name
                    target.write_text(json.dumps(report, indent=1), encoding="utf-8")
                else:
                    target = stage_dir / name
                    shutil.copyfile(source_path, target)
                metadata_by_name[name] = {
                    "name": name,
                    "kind": kind,
                    "path": target,
                    "sha256": sha256_file(target),
                    "bytes": target.stat().st_size,
                    "target": name,
                }
            for descriptor in metadata_placeholders:
                info = metadata_by_name[str(descriptor["name"])]
                descriptor["path"] = info["path"]
                descriptor["sha256"] = info["sha256"]
                descriptor["bytes"] = info["bytes"]
                descriptor["target"] = info["target"]
                descriptor["kind"] = info["kind"]

            # Ensure all needed month releases exist and carry the refresh date.
            releases: dict[str, dict[str, Any]] = {}
            for index, tag in enumerate(release_tags):
                part = index + 1
                title = _release_title(month, part, built_at)
                body = _release_body(month, part, built_at)
                release = active_client.ensure_release(tag, title=title, body=body)
                if str(release.get("name") or "") != title or str(release.get("body") or "") != body:
                    release = active_client.update_release(
                        int(release["id"]), title=title, body=body
                    )
                    log(f"Updated release {tag} date to {built_at[:10]}")
                releases[tag] = release
            existing_assets_by_tag: dict[str, dict[str, dict[str, Any]]] = {}
            for tag, release in releases.items():
                items = active_client.list_assets(int(release["id"]))
                existing_assets_by_tag[tag] = {
                    str(item.get("name")): item for item in items if isinstance(item, dict)
                }

            # Upload snapshot archives and generated metadata.
            for descriptor in [*snapshot_descriptors, *metadata_placeholders]:
                tag = str(descriptor["release_tag"])
                active_client.upload_asset(
                    releases[tag],
                    descriptor["path"],
                    name=str(descriptor["name"]),
                    sha256=str(descriptor["sha256"]),
                    content_type=(
                        "application/x-tar"
                        if descriptor["kind"] == "snapshot_archive"
                        else (
                            "application/json"
                            if str(descriptor["name"]).endswith(".json")
                            else "text/markdown"
                        )
                    ),
                )

            # Copy big tidy archives and raw original parts into the month release.
            big_copy_summary = {"copied": 0, "already_present": 0, "bytes": 0}
            tmp_file = stage_dir / "big-asset.download"
            for descriptor in big_descriptors:
                tag = str(descriptor["release_tag"])
                name = str(descriptor["name"])
                size = int(descriptor["bytes"])
                digest = str(descriptor["sha256"])
                existing_asset = existing_assets_by_tag.get(tag, {}).get(name)
                if _target_asset_matches(existing_asset, size, digest):
                    log(f"Big asset already present in {tag}: {name}")
                    big_copy_summary["already_present"] += 1
                    big_copy_summary["bytes"] += size
                    continue
                log(f"Copying big asset {name} ({size:,} bytes) to {tag}")
                tmp_file.unlink(missing_ok=True)
                try:
                    _download_stream_to_file(
                        str(descriptor["source_url"]),
                        tmp_file,
                        expected_sha256=digest or None,
                        expected_bytes=size or None,
                        session=session,
                        attempts=attempts,
                        timeout=timeout,
                        log=log,
                    )
                    active_client.upload_asset(
                        releases[tag],
                        tmp_file,
                        name=name,
                        sha256=digest,
                    )
                finally:
                    tmp_file.unlink(missing_ok=True)
                big_copy_summary["copied"] += 1
                big_copy_summary["bytes"] += size

            monthly_index: dict[str, Any] = {
                "version": 1,
                "month": month,
                "release_tag": primary_tag,
                "release_tags": release_tags,
                "repository": repository,
                "created_at": built_at,
                "updated_at": built_at,
                "snapshot_fingerprint": data_fingerprint,
                "download_command": month_download_command(month),
                "limits": {
                    "max_asset_bytes": MONTH_MAX_ASSET_BYTES,
                    "max_assets_per_release": int(max_assets_per_release),
                },
                "metadata": [
                    {
                        "name": item["name"],
                        "kind": item["kind"],
                        "target": item["target"],
                        "release_tag": item["release_tag"],
                        "sha256": item["sha256"],
                        "bytes": item["bytes"],
                    }
                    for item in metadata_placeholders
                ],
                "snapshot_archives": [
                    {
                        "name": item["name"],
                        "kind": item["kind"],
                        "release_tag": item["release_tag"],
                        "sha256": item["sha256"],
                        "bytes": item["bytes"],
                        "members": item["members"],
                    }
                    for item in snapshot_descriptors
                ],
                "big_assets": [
                    {
                        "name": item["name"],
                        "kind": item["kind"],
                        "release_tag": item["release_tag"],
                        "source_release_tag": item["source_release_tag"],
                        "sha256": item["sha256"],
                        "bytes": item["bytes"],
                    }
                    for item in big_descriptors
                ],
                "totals": {
                    "assets_including_index": len(all_descriptors) + 1,
                    "content_assets": len(all_descriptors),
                    "content_bytes": sum(int(item["bytes"]) for item in all_descriptors),
                    "metadata_files": len(metadata_placeholders),
                    "snapshot_archives": len(snapshot_descriptors),
                    "snapshot_files": snapshot_file_count,
                    "big_assets": len(big_descriptors),
                },
            }
            index_path = stage_dir / MONTH_INDEX_NAME
            index_path.write_text(json.dumps(monthly_index, indent=1), encoding="utf-8")
            index_sha = sha256_file(index_path)
            active_client.upload_asset(
                releases[primary_tag],
                index_path,
                name=MONTH_INDEX_NAME,
                sha256=index_sha,
                content_type="application/json",
            )

            # On replace, remove assets left over from an earlier build.
            if replace:
                desired: dict[str, set[str]] = {tag: set() for tag in release_tags}
                for item in all_descriptors:
                    desired.setdefault(str(item["release_tag"]), set()).add(str(item["name"]))
                desired.setdefault(primary_tag, set()).add(MONTH_INDEX_NAME)
                for tag in sorted(old_tags | set(release_tags)):
                    release = releases.get(tag) or active_client.find_release(tag)
                    if not release:
                        continue
                    keep = desired.get(tag, set())
                    for asset in active_client.list_assets(int(release["id"])):
                        asset_name = str(asset.get("name") or "")
                        if asset_name and asset_name not in keep:
                            log(f"Removing stale asset {asset_name} from {tag}")
                            active_client.delete_asset(int(asset["id"]))

            summary = {
                "month": month,
                "release_tag": primary_tag,
                "release_tags": release_tags,
                "assets": len(all_descriptors) + 1,
                "bytes": sum(int(item["bytes"]) for item in all_descriptors)
                + index_path.stat().st_size,
                "metadata_files": len(metadata_placeholders),
                "snapshot_archives": len(snapshot_descriptors),
                "snapshot_files": snapshot_file_count,
                "big_assets": len(big_descriptors),
                "big_copied": big_copy_summary["copied"],
                "big_already_present": big_copy_summary["already_present"],
                "skipped": False,
                "updated_at": built_at,
                "snapshot_fingerprint": data_fingerprint,
            }
            log(
                f"Month snapshot {month} ready: {summary['assets']} assets, "
                f"{summary['bytes'] / 1e9:.2f} GB, releases {', '.join(release_tags)}"
            )
            return summary
        finally:
            session.close()
            shutil.rmtree(stage_dir, ignore_errors=True)
    finally:
        if close_client:
            active_client.close()


def fetch_month(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Download one month release and rebuild the full local layout (lazy import)."""
    from .month_fetch import fetch_month as _fetch_month

    return _fetch_month(*args, **kwargs)
